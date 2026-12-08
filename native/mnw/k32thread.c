/* kernel32 on Mercury: threads and what they wait on and share. Every Windows thread is a Mercury thread with its
   own TEB (reached through gs, as on Windows), its own copy of each module's thread-local data, and the
   DLL_THREAD_ATTACH / DETACH calls Windows makes. Events, mutexes, semaphores, waitable timers and threads are
   handle objects; one lock and one condition variable cover every wait, so waiting on several at once is exact.
   SRW locks, condition variables, WaitOnAddress and one-time initialisation are futex-based, like Windows' own,
   and keep their pointer-sized, zero-initialised layout. */
#define _GNU_SOURCE
#include <asm/prctl.h>
#include <errno.h>
#include <limits.h>
#include <linux/futex.h>
#include <linux/membarrier.h>
#include <pthread.h>
#include <sched.h>
#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#include "mnw.h"
#include "seh.h"

#define U64(p) (*(uint64_t *)(p))
#define INFINITE 0xFFFFFFFFu
#define WAIT_TIMEOUT 0x102
#define WAIT_IO_COMPLETION 0xC0
#define WAIT_ABANDONED_0 0x80
#define WAIT_FAILED 0xFFFFFFFFu
#define STILL_ACTIVE 259
#define ERROR_GEN_FAILURE 31
#define ERROR_NOT_OWNER 288
#define ERROR_TOO_MANY_POSTS 298
#define ERROR_TIMEOUT 1460
#define FLS_SLOTS 256
#define EPOCH_DIFF 116444736000000000ULL

enum { O_EVENT = 1, O_MUTEX, O_SEMAPHORE, O_THREAD, O_TIMER, O_PROCESS };
struct thread;
struct obj {
    int type, refs, signaled, manual;
    int32_t count, max;                 /* semaphore */
    pid_t owner; int recursion, abandoned;   /* mutex */
    int64_t due, period;                /* timer: when it next fires (monotonic ns, 0 = not set) and its period */
    void *routine, *routine_arg; struct thread *routine_thread;
    struct thread *thread; pid_t tid; DWORD code;   /* thread */
    WCHAR *name;
    struct obj *next;
};
struct apc { void (WINAPI *fn)(void *, uintptr_t, uintptr_t); void *a; uintptr_t b, c; struct apc *next; };
struct thread {
    uint8_t *teb; void **tls; pid_t tid; pthread_t pt;
    DWORD (WINAPI *start)(void *); void *arg;
    DWORD exit_code; int own, started, suspend, stopped, in_lock, term_pending;
    int priority;
    void *uc;                          /* while stopped by SuspendThread: the registers it stopped with */
    struct obj *obj; struct apc *apcs;
    jmp_buf out;
    void *fls[FLS_SLOTS];
    struct thread *next;
};

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed;
static struct obj *objects;
static struct thread *threads;
static __thread struct thread *me;
static struct obj process_obj = { .type = O_PROCESS, .refs = 1 << 30 };
static struct obj file_obj = { .type = O_EVENT, .refs = 1 << 30, .signaled = 1, .manual = 1 };   /* file handles count as signalled */
static int sig_suspend, sig_terminate;

static void L(void) { pthread_mutex_lock(&lock); if (me) me->in_lock++; }
static void terminate_now(struct thread *t);
static void U(void) {
    pthread_mutex_unlock(&lock);
    if (me && !--me->in_lock && me->term_pending) terminate_now(me);
}
static void broadcast(void) { pthread_cond_broadcast(&changed); }

static int64_t now_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000000LL + t.tv_nsec; }
static uint64_t filetime_now(void) { struct timespec t; clock_gettime(CLOCK_REALTIME, &t); return (uint64_t)t.tv_sec * 10000000ULL + (uint64_t)t.tv_nsec / 100 + EPOCH_DIFF; }
static long futex(void *a, int op, uint32_t v, const struct timespec *t) { return syscall(SYS_futex, a, op, v, t, NULL, 0); }
static struct timespec rel(int64_t ns) { return (struct timespec){ ns / 1000000000LL, ns % 1000000000LL }; }

static void on_suspend(int sig, siginfo_t *si, void *uc);
static void on_terminate(int sig, siginfo_t *si, void *uc);
__attribute__((constructor)) static void init(void) {
    pthread_condattr_t a; pthread_condattr_init(&a); pthread_condattr_setclock(&a, CLOCK_MONOTONIC); pthread_cond_init(&changed, &a);
    sig_suspend = SIGRTMIN + 3; sig_terminate = SIGRTMIN + 4;
    struct sigaction s = { .sa_sigaction = on_suspend, .sa_flags = SA_SIGINFO | SA_RESTART };
    sigaction(sig_suspend, &s, NULL);
    s.sa_sigaction = on_terminate; sigaction(sig_terminate, &s, NULL);
    syscall(SYS_membarrier, MEMBARRIER_CMD_REGISTER_PRIVATE_EXPEDITED, 0, 0);
}

/* ---------- objects and handles ---------- */

static struct obj *new_obj(int type) {   /* lock held */
    struct obj *o = calloc(1, sizeof *o);
    o->type = type; o->refs = 1; o->next = objects; objects = o;
    return o;
}
static void unref(struct obj *o) {   /* lock held */
    if (o == &process_obj || o == &file_obj || --o->refs) return;
    for (struct obj **p = &objects; *p; p = &(*p)->next) if (*p == o) { *p = o->next; break; }
    free(o->name); free(o);
}
void mnw_obj_release(void *o) { L(); unref(o); U(); }

static struct thread *self(void);
static HANDLE handle_for(struct obj *o) {   /* takes over one reference */
    HANDLE h = mnw_handle_new(H_OBJECT, -1, 0);
    if (h == INVALID_HANDLE) { mnw_obj_release(o); mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return NULL; }
    mnw_handle_get(h)->data = o;
    return h;
}
/* The object behind a handle, with a reference taken; NULL if it isn't one (or isn't of that type). Lock held. */
static struct obj *get(HANDLE h, int type) {
    struct obj *o = NULL;
    if (h == (HANDLE)(intptr_t)-1) o = &process_obj;
    else if (h == (HANDLE)(intptr_t)-2) o = self()->obj;
    else {
        struct mnw_handle *e = mnw_handle_get(h);
        if (!e) return NULL;
        o = e->kind == H_OBJECT ? e->data : &file_obj;
    }
    if (type && o->type != type) return NULL;
    o->refs++;
    return o;
}
static struct obj *get_unlocked(HANDLE h, int type) {
    L(); struct obj *o = get(h, type); U();
    if (!o) mnw_set_last_error(ERROR_INVALID_HANDLE);
    return o;
}
static void put(struct obj *o) { L(); unref(o); U(); }

static int name_eq(const WCHAR *a, const WCHAR *b) {
    for (;; a++, b++) {
        WCHAR x = *a >= 'A' && *a <= 'Z' ? *a + 32 : *a, y = *b >= 'A' && *b <= 'Z' ? *b + 32 : *b;
        if (x != y) return 0;
        if (!x) return 1;
    }
}
/* A named object is shared by everyone who creates or opens that name (within this program for now). */
static struct obj *named(int type, const WCHAR *name, int create, int *existed) {   /* lock held */
    *existed = 0;
    if (name && *name) for (struct obj *o = objects; o; o = o->next) if (o->name && name_eq(o->name, name)) {
        if (o->type != type) { mnw_set_last_error(ERROR_INVALID_HANDLE); return NULL; }
        o->refs++; *existed = 1; return o;
    }
    if (!create) { mnw_set_last_error(ERROR_FILE_NOT_FOUND); return NULL; }
    struct obj *o = new_obj(type);
    if (name && *name) { size_t n = mnw_wcslen(name); o->name = malloc((n + 1) * 2); memcpy(o->name, name, (n + 1) * 2); }
    return o;
}
static HANDLE finish_create(struct obj *o, int existed) {
    if (!o) return NULL;
    HANDLE h = handle_for(o);
    if (h) mnw_set_last_error(existed ? ERROR_ALREADY_EXISTS : 0);
    return h;
}
static WCHAR *wname(const char *n) { return n ? mnw_utf8_to_w(n, -1, NULL) : NULL; }

/* ---------- threads ---------- */

static struct thread *self(void) {
    if (me) return me;
    struct thread *t = calloc(1, sizeof *t);
    t->teb = mnw_teb(); t->tls = *(void ***)(t->teb + 0x58); t->tid = (pid_t)gettid(); t->pt = pthread_self();
    pthread_mutex_lock(&lock);
    t->obj = new_obj(O_THREAD); t->obj->thread = t; t->obj->tid = t->tid;
    t->next = threads; threads = t;
    pthread_mutex_unlock(&lock);
    return me = t;
}

void mnw_threads_tls_refresh(void) {
    L();
    for (struct thread *t = threads; t; t = t->next) if (t->tls != mnw_main_tls()) mnw_tls_fill(t->tls);
    U();
}
void mnw_tls_slot_clear(DWORD i) {
    L();
    for (struct thread *t = threads; t; t = t->next) ((void **)(t->teb + 0x1480))[i] = NULL;
    U();
    ((void **)(mnw_teb() + 0x1480))[i] = NULL;
}

static void (WINAPI *fls_callbacks[FLS_SLOTS])(void *);
static uint8_t fls_used[FLS_SLOTS];

/* What every ending thread does, in Windows' order: fiber-local callbacks, DLL_THREAD_DETACH, then it is signalled.
   A terminated thread skips the first two, as TerminateThread does on Windows. */
static void finish(struct thread *t, int clean) {
    if (clean) {
        for (int i = 0; i < FLS_SLOTS; i++) if (t->fls[i]) {
            void *v = t->fls[i]; t->fls[i] = NULL;
            if (fls_used[i] && fls_callbacks[i]) fls_callbacks[i](v);
        }
        mnw_thread_notify(3);
    }
    L();
    for (struct thread **p = &threads; *p; p = &(*p)->next) if (*p == t) { *p = t->next; break; }
    struct obj *o = t->obj;
    o->signaled = 1; o->code = t->exit_code; o->thread = NULL;
    for (struct obj *m = objects; m; m = m->next) if (m->type == O_MUTEX && m->owner == t->tid) { m->owner = 0; m->recursion = 0; m->abandoned = 1; }
    while (t->apcs) { struct apc *a = t->apcs; t->apcs = a->next; free(a); }
    unref(o);
    broadcast();
    t->in_lock--;
    pthread_mutex_unlock(&lock);
}

static void *thread_main(void *p) {
    struct thread *t = p;
    pthread_attr_t a; void *lo; size_t sz;
    pthread_getattr_np(pthread_self(), &a); pthread_attr_getstack(&a, &lo, &sz); pthread_attr_destroy(&a);
    U64(t->teb + 0x08) = (uint64_t)lo + sz;      /* stack base */
    U64(t->teb + 0x10) = (uint64_t)lo + 0x2000;  /* stack limit, above the guard */
    U64(t->teb + 0x1478) = (uint64_t)lo;         /* where the stack was allocated */
    t->tid = (pid_t)gettid(); U64(t->teb + 0x48) = (uint64_t)t->tid;
    if (syscall(SYS_arch_prctl, ARCH_SET_GS, t->teb)) { fprintf(stderr, "mnw: couldn't set up a thread block\n"); _exit(121); }
    me = t;
    mnw_seh_thread_init();
    pthread_mutex_lock(&lock);
    t->obj->tid = t->tid; t->started = 1; broadcast();
    while (__atomic_load_n(&t->suspend, __ATOMIC_ACQUIRE) > 0) pthread_cond_wait(&changed, &lock);   /* CREATE_SUSPENDED */
    pthread_mutex_unlock(&lock);
    int how = setjmp(t->out);
    if (!how) { mnw_thread_notify(2); t->exit_code = t->start(t->arg); }
    finish(t, how != 2);
    mnw_seh_thread_done();
    syscall(SYS_arch_prctl, ARCH_SET_GS, 0);
    me = NULL;
    mnw_tls_release(t->tls); free(t->teb); free(t);
    return NULL;
}

static HANDLE WINAPI CreateThread(void *sa, size_t stack, DWORD (WINAPI *start)(void *), void *arg, DWORD flags, DWORD *tid) {
    struct thread *creator = self(), *t = calloc(1, sizeof *t);
    t->start = start; t->arg = arg; t->own = 1;
    t->teb = calloc(1, 0x2000); t->tls = calloc(64, sizeof(void *));
    mnw_tls_fill(t->tls);
    U64(t->teb + 0x30) = (uint64_t)t->teb;
    U64(t->teb + 0x40) = (uint64_t)getpid();
    U64(t->teb + 0x58) = (uint64_t)t->tls;
    U64(t->teb + 0x60) = U64(creator->teb + 0x60);
    t->suspend = flags & 4 ? 1 : 0;   /* CREATE_SUSPENDED */
    if (!stack) stack = mnw_stack_reserve();
    if (stack < (256 << 10)) stack = 256 << 10;
    stack = (stack + 0xFFFF) & ~(size_t)0xFFFF;
    L();
    struct obj *o = t->obj = new_obj(O_THREAD); o->thread = t; o->refs = 2;   /* the handle and the thread itself */
    t->next = threads; threads = t;
    U();
    pthread_attr_t a; pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, stack); pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    int e = pthread_create(&t->pt, &a, thread_main, t);
    pthread_attr_destroy(&a);
    if (e) {
        L();
        for (struct thread **p = &threads; *p; p = &(*p)->next) if (*p == t) { *p = t->next; break; }
        t->obj->refs = 1; unref(t->obj);
        U();
        mnw_tls_release(t->tls); free(t->teb); free(t);
        mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return NULL;
    }
    L();
    while (!o->tid) pthread_cond_wait(&changed, &lock);   /* the thread may already have ended and freed t */
    pid_t id = o->tid;
    U();
    if (tid) *tid = (DWORD)id;
    return handle_for(o);
}

static void WINAPI ExitThread(DWORD code) {
    struct thread *t = self();
    t->exit_code = code;
    if (t->own) longjmp(t->out, 1);
    /* The first thread: Windows keeps the program running until its last thread ends. */
    finish(t, 1);
    pthread_mutex_lock(&lock);
    while (threads) pthread_cond_wait(&changed, &lock);
    pthread_mutex_unlock(&lock);
    mnw_detach_all(); fflush(NULL); _exit((int)code);
}

static void terminate_now(struct thread *t) { t->term_pending = 0; longjmp(t->out, 2); }
static void on_terminate(int sig, siginfo_t *si, void *uc) {
    struct thread *t = me;
    if (!t || !t->own) return;
    if (t->in_lock) { t->term_pending = 1; return; }   /* never die holding the lock every wait needs */
    terminate_now(t);
}
static BOOL WINAPI TerminateThread(HANDLE h, DWORD code) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    L();
    struct thread *t = o->thread; int ok = 0;
    if (t && t->own) {
        t->exit_code = code; ok = 1;
        if (t == me) { unref(o); U(); terminate_now(t); }
        pthread_kill(t->pt, sig_terminate);
    }
    unref(o); U();
    if (!ok) mnw_set_last_error(ERROR_ACCESS_DENIED);
    return ok;
}

/* SuspendThread stops a running thread in a signal handler that waits on a futex until ResumeThread. */
static void on_suspend(int sig, siginfo_t *si, void *uc) {
    struct thread *t = me;
    if (!t) return;
    int saved = errno;
    t->uc = uc;
    __atomic_store_n(&t->stopped, 1, __ATOMIC_RELEASE); futex(&t->stopped, FUTEX_WAKE_PRIVATE, INT_MAX, NULL);
    int s;
    while ((s = __atomic_load_n(&t->suspend, __ATOMIC_ACQUIRE)) > 0) futex(&t->suspend, FUTEX_WAIT_PRIVATE, (uint32_t)s, NULL);
    __atomic_store_n(&t->stopped, 0, __ATOMIC_RELEASE);
    t->uc = NULL;
    errno = saved;
}
static DWORD WINAPI SuspendThread(HANDLE h) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0xFFFFFFFF;
    L();
    struct thread *t = o->thread; int prev = -1;
    if (t) {
        prev = __atomic_fetch_add(&t->suspend, 1, __ATOMIC_ACQ_REL);
        if (!prev && t->started) {
            if (t == me) { unref(o); U(); raise(sig_suspend); return 0; }
            pthread_kill(t->pt, sig_suspend);
            U();
            while (!__atomic_load_n(&t->stopped, __ATOMIC_ACQUIRE)) futex(&t->stopped, FUTEX_WAIT_PRIVATE, 0, NULL);
            L();
        }
    }
    unref(o); U();
    if (prev < 0) mnw_set_last_error(ERROR_INVALID_HANDLE);
    return (DWORD)prev;
}
static DWORD WINAPI ResumeThread(HANDLE h) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0xFFFFFFFF;
    L();
    struct thread *t = o->thread; int prev = 0;
    if (t) {
        prev = __atomic_load_n(&t->suspend, __ATOMIC_ACQUIRE);
        if (prev > 0) __atomic_sub_fetch(&t->suspend, 1, __ATOMIC_ACQ_REL);
        futex(&t->suspend, FUTEX_WAKE_PRIVATE, INT_MAX, NULL);
        broadcast();
    }
    unref(o); U();
    return (DWORD)prev;
}

/* the parts of a CONTEXT that ContextFlags selects */
static void context_parts(CONTEXT *to, const CONTEXT *from, DWORD flags) {
    if ((flags & CONTEXT_CONTROL) == CONTEXT_CONTROL) {
        to->Rip = from->Rip; to->Rsp = from->Rsp; to->EFlags = from->EFlags; to->SegCs = from->SegCs; to->SegSs = from->SegSs;
    }
    if ((flags & CONTEXT_INTEGER) == CONTEXT_INTEGER) {
        uint64_t rsp = to->Rsp;
        memcpy(&to->Rax, &from->Rax, 16 * 8);
        to->Rsp = rsp;
    }
    if ((flags & CONTEXT_SEGMENTS) == CONTEXT_SEGMENTS) { to->SegDs = from->SegDs; to->SegEs = from->SegEs; to->SegFs = from->SegFs; to->SegGs = from->SegGs; }
    if ((flags & CONTEXT_FLOATING_POINT) == CONTEXT_FLOATING_POINT) { to->FltSave = from->FltSave; to->MxCsr = from->MxCsr; }
    if ((flags & CONTEXT_DEBUG_REGISTERS) == CONTEXT_DEBUG_REGISTERS) {
        to->Dr0 = from->Dr0; to->Dr1 = from->Dr1; to->Dr2 = from->Dr2; to->Dr3 = from->Dr3; to->Dr6 = from->Dr6; to->Dr7 = from->Dr7;
    }
}

/* Another thread's registers are read or written while it is stopped: one SuspendThread left stopped stays that
   way, a running one is stopped for the moment it takes. The calling thread's own are its registers right now. */
static BOOL thread_context(HANDLE h, CONTEXT *c, int set) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    L(); struct thread *t = o->thread; int self_ = t && t == me, started = t && t->started; U();
    DWORD flags = c->ContextFlags;
    BOOL ok = 0;
    if (self_) {
        CONTEXT now; mnw_RtlCaptureContext(&now);
        put(o);
        if (!set) { context_parts(c, &now, flags); c->ContextFlags = flags; return 1; }
        context_parts(&now, c, flags);
        mnw_RtlRestoreContext(&now, NULL);
    }
    if (started && SuspendThread(h) != 0xFFFFFFFF) {
        L();
        if (o->thread == t && __atomic_load_n(&t->stopped, __ATOMIC_ACQUIRE) && t->uc) {
            if (set) mnw_context_to_ucontext(c, t->uc); else mnw_ucontext_to_context(t->uc, c, flags);
            ok = 1;
        }
        U();
        ResumeThread(h);
    }
    put(o);
    if (!ok) mnw_set_last_error(ERROR_ACCESS_DENIED);   /* not running yet, or already gone */
    return ok;
}
static BOOL WINAPI GetThreadContext(HANDLE h, CONTEXT *c) { return thread_context(h, c, 0); }
static BOOL WINAPI SetThreadContext(HANDLE h, const CONTEXT *c) { return thread_context(h, (CONTEXT *)c, 1); }

static HANDLE WINAPI GetCurrentThread(void) { return (HANDLE)(intptr_t)-2; }
static DWORD WINAPI GetThreadId(HANDLE h) { struct obj *o = get_unlocked(h, O_THREAD); if (!o) return 0; DWORD r = (DWORD)o->tid; put(o); return r; }
static DWORD WINAPI GetProcessId(HANDLE h) { struct obj *o = get_unlocked(h, O_PROCESS); if (!o) return 0; put(o); return (DWORD)getpid(); }
static BOOL WINAPI GetExitCodeThread(HANDLE h, DWORD *code) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    L(); *code = o->signaled ? o->code : STILL_ACTIVE; unref(o); U();
    return 1;
}
static HANDLE WINAPI OpenThread(DWORD access, BOOL inherit, DWORD tid) {
    self();
    L();
    struct obj *o = NULL;
    for (struct thread *t = threads; t; t = t->next) if ((DWORD)t->tid == tid) { o = t->obj; o->refs++; break; }
    U();
    if (!o) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    return handle_for(o);
}
static BOOL WINAPI DuplicateHandle(HANDLE sp, HANDLE src, HANDLE dp, HANDLE *dst, DWORD access, BOOL inherit, DWORD options) {
    if (sp != (HANDLE)(intptr_t)-1 || dp != (HANDLE)(intptr_t)-1) { mnw_set_last_error(ERROR_ACCESS_DENIED); return 0; }   /* other programs' handles: not yet */
    struct mnw_handle *e = mnw_handle_get(src);
    HANDLE h;
    if (e && e->kind != H_OBJECT) {
        int fd = e->fd >= 0 ? dup(e->fd) : -1;
        h = mnw_handle_new(e->kind, fd, e->size);
        if (h == INVALID_HANDLE) { if (fd >= 0) close(fd); mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return 0; }
    }
    else {
        struct obj *o = get_unlocked(src, 0);
        if (!o) return 0;
        if (!(h = handle_for(o))) return 0;
    }
    if (options & 1) mnw_handle_close(src);   /* DUPLICATE_CLOSE_SOURCE */
    if (dst) *dst = h;
    return 1;
}

/* Priorities map onto Mercury's nice levels; raising one needs privileges Mercury may not give, and then the
   thread simply keeps its level, which Windows programs can't tell apart from a busy machine. */
static int nice_of(int p) { return p <= -15 ? 19 : p == -2 ? 10 : p == -1 ? 5 : p == 0 ? 0 : p == 1 ? -5 : p == 2 ? -10 : -20; }
static BOOL WINAPI SetThreadPriority(HANDLE h, int p) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    L(); if (o->thread) o->thread->priority = p; pid_t tid = o->tid; unref(o); U();
    setpriority(PRIO_PROCESS, (id_t)tid, nice_of(p));
    return 1;
}
static int WINAPI GetThreadPriority(HANDLE h) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0x7FFFFFFF;   /* THREAD_PRIORITY_ERROR_RETURN */
    L(); int p = o->thread ? o->thread->priority : 0; unref(o); U();
    return p;
}
static uint64_t mask_of(cpu_set_t *s) { uint64_t m = 0; for (int i = 0; i < 64; i++) if (CPU_ISSET(i, s)) m |= 1ULL << i; return m; }
static uint64_t WINAPI SetThreadAffinityMask(HANDLE h, uint64_t mask) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    pid_t tid = o->tid; put(o);
    cpu_set_t old, s; CPU_ZERO(&s);
    for (int i = 0; i < 64; i++) if (mask & (1ULL << i)) CPU_SET(i, &s);
    if (sched_getaffinity(tid, sizeof old, &old) || sched_setaffinity(tid, sizeof s, &s)) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    return mask_of(&old);
}
static BOOL WINAPI GetProcessAffinityMask(HANDLE h, uint64_t *proc, uint64_t *sys) {
    cpu_set_t s; if (sched_getaffinity(0, sizeof s, &s)) return 0;
    long n = sysconf(_SC_NPROCESSORS_CONF);
    *proc = mask_of(&s); *sys = n >= 64 ? ~0ULL : (1ULL << n) - 1;
    return 1;
}
static DWORD WINAPI GetCurrentProcessorNumber(void) { int c = sched_getcpu(); return c < 0 ? 0 : (DWORD)c; }
static DWORD WINAPI GetActiveProcessorCount(uint16_t group) { return (DWORD)sysconf(_SC_NPROCESSORS_ONLN); }
static BOOL WINAPI SwitchToThread(void) { sched_yield(); return 1; }
static void WINAPI FlushProcessWriteBuffers(void) {
    if (syscall(SYS_membarrier, MEMBARRIER_CMD_PRIVATE_EXPEDITED, 0, 0)) syscall(SYS_membarrier, MEMBARRIER_CMD_GLOBAL, 0, 0);
}
static void WINAPI GetCurrentThreadStackLimits(uint64_t *lo, uint64_t *hi) {
    uint8_t *teb = mnw_teb();
    *lo = U64(teb + 0x1478) ? U64(teb + 0x1478) : U64(teb + 0x10); *hi = U64(teb + 0x08);
}

/* Times from /proc: clock ticks since boot for the start, and user and kernel time. */
static int proc_times(pid_t tid, uint64_t *create, uint64_t *kernel, uint64_t *user) {
    char path[64], buf[1024]; FILE *f;
    if (tid) snprintf(path, sizeof path, "/proc/self/task/%d/stat", tid); else snprintf(path, sizeof path, "/proc/self/stat");
    if (!(f = fopen(path, "r"))) return 0;
    size_t n = fread(buf, 1, sizeof buf - 1, f); fclose(f); buf[n] = 0;
    char *p = strrchr(buf, ')'); if (!p) return 0;
    unsigned long long ut = 0, st = 0, start = 0; int field = 2;
    for (char *tok = strtok(p + 1, " "); tok; tok = strtok(NULL, " ")) {
        field++;
        if (field == 14) ut = strtoull(tok, NULL, 10); else if (field == 15) st = strtoull(tok, NULL, 10);
        else if (field == 22) { start = strtoull(tok, NULL, 10); break; }
    }
    uint64_t hz = (uint64_t)sysconf(_SC_CLK_TCK), boot = 0;
    if ((f = fopen("/proc/stat", "r"))) { char line[256]; while (fgets(line, sizeof line, f)) if (!strncmp(line, "btime ", 6)) boot = strtoull(line + 6, NULL, 10); fclose(f); }
    *user = ut * 10000000ULL / hz; *kernel = st * 10000000ULL / hz;
    *create = boot * 10000000ULL + EPOCH_DIFF + start * 10000000ULL / hz;
    return 1;
}
static BOOL WINAPI GetThreadTimes(HANDLE h, uint64_t *create, uint64_t *exit, uint64_t *kernel, uint64_t *user) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    pid_t tid = o->tid; int done = o->signaled; put(o);
    if (done || !proc_times(tid, create, kernel, user)) { *create = *kernel = *user = 0; }
    *exit = 0;
    return 1;
}
static BOOL WINAPI GetProcessTimes(HANDLE h, uint64_t *create, uint64_t *exit, uint64_t *kernel, uint64_t *user) {
    *exit = 0;
    return proc_times(0, create, kernel, user);
}

/* ---------- waiting ---------- */

static void queue_apc(struct thread *t, void *fn, void *a, uintptr_t b, uintptr_t c) {   /* lock held */
    struct apc *x = calloc(1, sizeof *x), **p = &t->apcs;
    x->fn = fn; x->a = a; x->b = b; x->c = c;
    while (*p) p = &(*p)->next;
    *p = x; broadcast();
}
static int64_t fire_timers(int64_t now) {   /* lock held; returns when the next timer is due, 0 if none */
    int64_t next = 0;
    for (struct obj *o = objects; o; o = o->next) if (o->type == O_TIMER && o->due) {
        if (o->due <= now) {
            o->signaled = 1;
            if (o->routine && o->routine_thread) { uint64_t ft = filetime_now(); queue_apc(o->routine_thread, o->routine, o->routine_arg, (uint32_t)ft, ft >> 32); }
            if (o->period) while (o->due <= now) o->due += o->period; else o->due = 0;
            broadcast();
        }
        if (o->due && (!next || o->due < next)) next = o->due;
    }
    return next;
}
static int ready(struct obj *o, pid_t tid) {
    return o->type == O_SEMAPHORE ? o->count > 0 : o->type == O_MUTEX ? !o->owner || o->owner == tid : o->signaled;
}
static int take(struct obj *o, pid_t tid) {   /* returns 1 for a mutex its last owner abandoned */
    switch (o->type) {
    case O_EVENT: case O_TIMER: if (!o->manual) o->signaled = 0; break;
    case O_SEMAPHORE: o->count--; break;
    case O_MUTEX: { o->owner = tid; o->recursion++; int a = o->abandoned; o->abandoned = 0; return a; }
    }
    return 0;
}

static DWORD wait_for(DWORD n, const HANDLE *hs, int all, DWORD ms, int alertable) {
    struct thread *t = self();
    struct obj *o[64];
    if (n > 64) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return WAIT_FAILED; }
    L();
    for (DWORD i = 0; i < n; i++) if (!(o[i] = get(hs[i], 0))) {
        while (i--) unref(o[i]);
        U(); mnw_set_last_error(ERROR_INVALID_HANDLE); return WAIT_FAILED;
    }
    int64_t start = now_ns(), deadline = ms == INFINITE ? INT64_MAX : start + (int64_t)ms * 1000000;
    DWORD r;
    for (;;) {
        int64_t now = now_ns(), next = fire_timers(now);
        if (alertable && t->apcs) {
            while (t->apcs) {
                struct apc *a = t->apcs; t->apcs = a->next;
                U(); a->fn(a->a, a->b, a->c); free(a); L();
            }
            r = WAIT_IO_COMPLETION; break;
        }
        if (n && all) {
            DWORD i = 0; while (i < n && ready(o[i], t->tid)) i++;
            if (i == n) { int ab = 0; for (i = 0; i < n; i++) ab |= take(o[i], t->tid); r = ab ? WAIT_ABANDONED_0 : 0; break; }
        }
        else if (n) {
            DWORD i = 0; while (i < n && !ready(o[i], t->tid)) i++;
            if (i < n) { r = take(o[i], t->tid) ? WAIT_ABANDONED_0 + i : i; break; }
        }
        if (now >= deadline) { r = WAIT_TIMEOUT; break; }
        int64_t until = next && next < deadline ? next : deadline;
        if (until == INT64_MAX) pthread_cond_wait(&changed, &lock);
        else { struct timespec ts = rel(until); pthread_cond_timedwait(&changed, &lock, &ts); }
    }
    for (DWORD i = 0; i < n; i++) unref(o[i]);
    U();
    return r;
}
static DWORD WINAPI WaitForSingleObject(HANDLE h, DWORD ms) { return wait_for(1, &h, 0, ms, 0); }
static DWORD WINAPI WaitForSingleObjectEx(HANDLE h, DWORD ms, BOOL alertable) { return wait_for(1, &h, 0, ms, alertable); }
static DWORD WINAPI WaitForMultipleObjects(DWORD n, const HANDLE *h, BOOL all, DWORD ms) {
    if (!n) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return WAIT_FAILED; }
    return wait_for(n, h, all, ms, 0);
}
static DWORD WINAPI WaitForMultipleObjectsEx(DWORD n, const HANDLE *h, BOOL all, DWORD ms, BOOL alertable) {
    if (!n) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return WAIT_FAILED; }
    return wait_for(n, h, all, ms, alertable);
}
static DWORD WINAPI SleepEx(DWORD ms, BOOL alertable) {
    if (!alertable) {
        if (!ms) { sched_yield(); return 0; }
        struct timespec t = rel((int64_t)ms * 1000000);
        while (nanosleep(&t, &t) && errno == EINTR) {}
        return 0;
    }
    return wait_for(0, NULL, 0, ms, 1) == WAIT_IO_COMPLETION ? WAIT_IO_COMPLETION : 0;
}
static DWORD WINAPI QueueUserAPC(void (WINAPI *fn)(uintptr_t), HANDLE h, uintptr_t data) {
    struct obj *o = get_unlocked(h, O_THREAD);
    if (!o) return 0;
    L(); int ok = o->thread != NULL; if (ok) queue_apc(o->thread, (void *)fn, (void *)data, 0, 0); unref(o); U();
    if (!ok) mnw_set_last_error(ERROR_INVALID_HANDLE);
    return (DWORD)ok;
}

/* ---------- events, mutexes, semaphores, waitable timers ---------- */

static HANDLE make_event(const WCHAR *name, int manual, int initial) {
    L(); int existed; struct obj *o = named(O_EVENT, name, 1, &existed);
    if (o && !existed) { o->manual = manual; o->signaled = initial; }
    U(); return finish_create(o, existed);
}
static HANDLE WINAPI CreateEventW(void *sa, BOOL manual, BOOL initial, const WCHAR *name) { return make_event(name, manual, initial); }
static HANDLE WINAPI CreateEventA(void *sa, BOOL manual, BOOL initial, const char *name) { WCHAR *w = wname(name); HANDLE h = make_event(w, manual, initial); free(w); return h; }
static HANDLE WINAPI CreateEventExW(void *sa, const WCHAR *name, DWORD flags, DWORD access) { return make_event(name, flags & 1, (flags & 2) != 0); }
static HANDLE WINAPI CreateEventExA(void *sa, const char *name, DWORD flags, DWORD access) { WCHAR *w = wname(name); HANDLE h = make_event(w, flags & 1, (flags & 2) != 0); free(w); return h; }
static HANDLE open_named(int type, const WCHAR *name) {
    if (!name) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    L(); int existed; struct obj *o = named(type, name, 0, &existed); U();
    return o ? handle_for(o) : NULL;
}
static HANDLE WINAPI OpenEventW(DWORD access, BOOL inherit, const WCHAR *name) { return open_named(O_EVENT, name); }
static HANDLE WINAPI OpenEventA(DWORD access, BOOL inherit, const char *name) { WCHAR *w = wname(name); HANDLE h = open_named(O_EVENT, w); free(w); return h; }
static BOOL set_event(HANDLE h, int state, int pulse) {
    struct obj *o = get_unlocked(h, O_EVENT);
    if (!o) return 0;
    L(); o->signaled = state; if (state) broadcast(); U();
    if (pulse) { sched_yield(); L(); o->signaled = 0; U(); }
    put(o);
    return 1;
}
static BOOL WINAPI SetEvent(HANDLE h) { return set_event(h, 1, 0); }
static BOOL WINAPI ResetEvent(HANDLE h) { return set_event(h, 0, 0); }
static BOOL WINAPI PulseEvent(HANDLE h) { return set_event(h, 1, 1); }

static HANDLE make_mutex(const WCHAR *name, int own) {
    struct thread *t = self();
    L(); int existed; struct obj *o = named(O_MUTEX, name, 1, &existed);
    if (o && !existed && own) { o->owner = t->tid; o->recursion = 1; }
    U(); return finish_create(o, existed);
}
static HANDLE WINAPI CreateMutexW(void *sa, BOOL own, const WCHAR *name) { return make_mutex(name, own); }
static HANDLE WINAPI CreateMutexA(void *sa, BOOL own, const char *name) { WCHAR *w = wname(name); HANDLE h = make_mutex(w, own); free(w); return h; }
static HANDLE WINAPI CreateMutexExW(void *sa, const WCHAR *name, DWORD flags, DWORD access) { return make_mutex(name, flags & 1); }
static HANDLE WINAPI OpenMutexW(DWORD access, BOOL inherit, const WCHAR *name) { return open_named(O_MUTEX, name); }
static BOOL WINAPI ReleaseMutex(HANDLE h) {
    struct thread *t = self();
    struct obj *o = get_unlocked(h, O_MUTEX);
    if (!o) return 0;
    L();
    int ok = o->owner == t->tid;
    if (ok && !--o->recursion) { o->owner = 0; broadcast(); }
    unref(o); U();
    if (!ok) mnw_set_last_error(ERROR_NOT_OWNER);
    return ok;
}

static HANDLE make_semaphore(const WCHAR *name, int32_t initial, int32_t max) {
    if (max <= 0 || initial < 0 || initial > max) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    L(); int existed; struct obj *o = named(O_SEMAPHORE, name, 1, &existed);
    if (o && !existed) { o->count = initial; o->max = max; }
    U(); return finish_create(o, existed);
}
static HANDLE WINAPI CreateSemaphoreW(void *sa, int32_t init, int32_t max, const WCHAR *name) { return make_semaphore(name, init, max); }
static HANDLE WINAPI CreateSemaphoreA(void *sa, int32_t init, int32_t max, const char *name) { WCHAR *w = wname(name); HANDLE h = make_semaphore(w, init, max); free(w); return h; }
static HANDLE WINAPI CreateSemaphoreExW(void *sa, int32_t init, int32_t max, const WCHAR *name, DWORD flags, DWORD access) { return make_semaphore(name, init, max); }
static HANDLE WINAPI OpenSemaphoreW(DWORD access, BOOL inherit, const WCHAR *name) { return open_named(O_SEMAPHORE, name); }
static BOOL WINAPI ReleaseSemaphore(HANDLE h, int32_t n, int32_t *prev) {
    struct obj *o = get_unlocked(h, O_SEMAPHORE);
    if (!o) return 0;
    L();
    int ok = n > 0 && o->count <= o->max - n;
    if (ok) { if (prev) *prev = o->count; o->count += n; broadcast(); }
    unref(o); U();
    if (!ok) mnw_set_last_error(n > 0 ? ERROR_TOO_MANY_POSTS : ERROR_INVALID_PARAMETER);
    return ok;
}

static HANDLE make_timer(const WCHAR *name, int manual) {
    L(); int existed; struct obj *o = named(O_TIMER, name, 1, &existed);
    if (o && !existed) o->manual = manual;
    U(); return finish_create(o, existed);
}
static HANDLE WINAPI CreateWaitableTimerW(void *sa, BOOL manual, const WCHAR *name) { return make_timer(name, manual); }
static HANDLE WINAPI CreateWaitableTimerA(void *sa, BOOL manual, const char *name) { WCHAR *w = wname(name); HANDLE h = make_timer(w, manual); free(w); return h; }
static HANDLE WINAPI CreateWaitableTimerExW(void *sa, const WCHAR *name, DWORD flags, DWORD access) { return make_timer(name, flags & 1); }
/* due: negative is relative, in 100 ns units; positive is an absolute UTC FILETIME. */
static BOOL WINAPI SetWaitableTimer(HANDLE h, const int64_t *due, int32_t period, void *routine, void *arg, BOOL resume) {
    struct thread *t = self();
    struct obj *o = get_unlocked(h, O_TIMER);
    if (!o) return 0;
    int64_t now = now_ns(), d = *due < 0 ? -*due * 100 : (*due - (int64_t)filetime_now()) * 100;
    L();
    o->signaled = 0; o->due = now + (d > 0 ? d : 0) + 1; o->period = (int64_t)period * 1000000;
    o->routine = routine; o->routine_arg = arg; o->routine_thread = routine ? t : NULL;
    broadcast(); unref(o); U();
    return 1;
}
static BOOL WINAPI SetWaitableTimerEx(HANDLE h, const int64_t *due, int32_t period, void *routine, void *arg, void *wake, DWORD tolerable) {
    return SetWaitableTimer(h, due, period, routine, arg, 0);
}
static BOOL WINAPI CancelWaitableTimer(HANDLE h) {
    struct obj *o = get_unlocked(h, O_TIMER);
    if (!o) return 0;
    L(); o->due = 0; unref(o); U();
    return 1;
}

/* ---------- SRW locks: one 32-bit futex word inside the pointer-sized SRWLOCK ---------- */

#define SRW_W 0x80000000u
#define SRW_WAITING 0x40000000u
static void srw_sleep(uint32_t *s, uint32_t v) { futex(s, FUTEX_WAIT_PRIVATE, v, NULL); }
static void srw_wake(uint32_t *s) { futex(s, FUTEX_WAKE_PRIVATE, INT_MAX, NULL); }
static void WINAPI InitializeSRWLock(void **l) { *l = NULL; }
static void WINAPI AcquireSRWLockExclusive(void **l) {
    uint32_t *s = (uint32_t *)l;
    for (;;) {
        uint32_t v = __atomic_load_n(s, __ATOMIC_RELAXED);
        if (!(v & ~SRW_WAITING)) { if (__atomic_compare_exchange_n(s, &v, v | SRW_W, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) return; continue; }
        if (!(v & SRW_WAITING) && !__atomic_compare_exchange_n(s, &v, v | SRW_WAITING, 0, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) continue;
        srw_sleep(s, v | SRW_WAITING);
    }
}
static void WINAPI AcquireSRWLockShared(void **l) {
    uint32_t *s = (uint32_t *)l;
    for (;;) {
        uint32_t v = __atomic_load_n(s, __ATOMIC_RELAXED);
        if (!(v & SRW_W)) { if (__atomic_compare_exchange_n(s, &v, v + 1, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) return; continue; }
        if (!(v & SRW_WAITING) && !__atomic_compare_exchange_n(s, &v, v | SRW_WAITING, 0, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) continue;
        srw_sleep(s, v | SRW_WAITING);
    }
}
static void WINAPI ReleaseSRWLockExclusive(void **l) {
    uint32_t *s = (uint32_t *)l;
    if (__atomic_fetch_and(s, ~(SRW_W | SRW_WAITING), __ATOMIC_RELEASE) & SRW_WAITING) srw_wake(s);
}
static void WINAPI ReleaseSRWLockShared(void **l) {
    uint32_t *s = (uint32_t *)l, v = __atomic_sub_fetch(s, 1, __ATOMIC_RELEASE), w = SRW_WAITING;
    if (v == SRW_WAITING && __atomic_compare_exchange_n(s, &w, 0, 0, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) srw_wake(s);
}
static uint8_t WINAPI TryAcquireSRWLockExclusive(void **l) {
    uint32_t *s = (uint32_t *)l, v = __atomic_load_n(s, __ATOMIC_RELAXED);
    return !(v & ~SRW_WAITING) && __atomic_compare_exchange_n(s, &v, v | SRW_W, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED);
}
static uint8_t WINAPI TryAcquireSRWLockShared(void **l) {
    uint32_t *s = (uint32_t *)l, v = __atomic_load_n(s, __ATOMIC_RELAXED);
    return !(v & SRW_W) && __atomic_compare_exchange_n(s, &v, v + 1, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED);
}

/* ---------- condition variables: a sequence number; a sleeper reads it before letting go of its lock ---------- */

static void WINAPI InitializeConditionVariable(void **c) { *c = NULL; }
static uint32_t cv_seq(void **c) { return __atomic_load_n((uint32_t *)c, __ATOMIC_ACQUIRE); }
static BOOL cv_wait(void **c, uint32_t seq, DWORD ms) {
    struct timespec t = rel((int64_t)ms * 1000000);
    long r = futex(c, FUTEX_WAIT_PRIVATE, seq, ms == INFINITE ? NULL : &t);
    if (r && errno == ETIMEDOUT) { mnw_set_last_error(ERROR_TIMEOUT); return 0; }
    return 1;
}
static BOOL WINAPI SleepConditionVariableSRW(void **c, void **l, DWORD ms, DWORD flags) {
    uint32_t seq = cv_seq(c); int shared = flags & 1;   /* CONDITION_VARIABLE_LOCKMODE_SHARED */
    if (shared) ReleaseSRWLockShared(l); else ReleaseSRWLockExclusive(l);
    BOOL ok = cv_wait(c, seq, ms);
    if (shared) AcquireSRWLockShared(l); else AcquireSRWLockExclusive(l);
    if (ok) mnw_set_last_error(0);
    return ok;
}
static BOOL WINAPI SleepConditionVariableCS(void **c, void *cs, DWORD ms) {
    uint32_t seq = cv_seq(c);
    mnw_cs_leave(cs);
    BOOL ok = cv_wait(c, seq, ms);
    mnw_cs_enter(cs);
    return ok;
}
static void WINAPI WakeConditionVariable(void **c) { __atomic_add_fetch((uint32_t *)c, 1, __ATOMIC_RELEASE); futex(c, FUTEX_WAKE_PRIVATE, 1, NULL); }
static void WINAPI WakeAllConditionVariable(void **c) { __atomic_add_fetch((uint32_t *)c, 1, __ATOMIC_RELEASE); futex(c, FUTEX_WAKE_PRIVATE, INT_MAX, NULL); }

/* ---------- WaitOnAddress: any 1, 2, 4 or 8-byte value; sleepers share hashed futex words ---------- */

static uint32_t buckets[256];
static uint32_t *bucket(const void *a) { return &buckets[((uintptr_t)a >> 3) * 2654435761u >> 24 & 255]; }
static BOOL WINAPI WaitOnAddress(volatile void *a, const void *cmp, size_t size, DWORD ms) {
    uint32_t *b = bucket((const void *)a), seq = __atomic_load_n(b, __ATOMIC_ACQUIRE);
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    if (memcmp((const void *)a, cmp, size)) return 1;
    struct timespec t = rel((int64_t)ms * 1000000);
    long r = futex(b, FUTEX_WAIT_PRIVATE, seq, ms == INFINITE ? NULL : &t);
    if (r && errno == ETIMEDOUT) { mnw_set_last_error(ERROR_TIMEOUT); return 0; }
    return 1;
}
static void WINAPI WakeByAddressAll(void *a) { uint32_t *b = bucket(a); __atomic_add_fetch(b, 1, __ATOMIC_SEQ_CST); futex(b, FUTEX_WAKE_PRIVATE, INT_MAX, NULL); }
static void WINAPI WakeByAddressSingle(void *a) { WakeByAddressAll(a); }   /* sleepers on a shared word re-check their own value */

/* ---------- one-time initialisation: INIT_ONCE keeps its context in the upper bits, its state in the low two ---------- */

enum { ONCE_NEW, ONCE_BUSY, ONCE_DONE, ONCE_ASYNC };
static int once_claim(uintptr_t *o, int async, BOOL *pending, void **ctx) {   /* 1 done or claimed, 0 failed */
    for (;;) {
        uintptr_t v = __atomic_load_n(o, __ATOMIC_ACQUIRE);
        if ((v & 3) == ONCE_DONE) { *pending = 0; if (ctx) *ctx = (void *)(v & ~(uintptr_t)3); return 1; }
        if (async) {
            if (v == ONCE_BUSY) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
            uintptr_t want = ONCE_ASYNC;
            if (v == ONCE_ASYNC || __atomic_compare_exchange_n(o, &v, want, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) { *pending = 1; return 1; }
            continue;
        }
        if (v == ONCE_NEW && __atomic_compare_exchange_n(o, &v, ONCE_BUSY, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) { *pending = 1; return 1; }
        if (v == ONCE_ASYNC) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
        futex(o, FUTEX_WAIT_PRIVATE, ONCE_BUSY, NULL);
    }
}
static BOOL WINAPI InitOnceBeginInitialize(uintptr_t *o, DWORD flags, BOOL *pending, void **ctx) {
    if (flags & 1) {   /* INIT_ONCE_CHECK_ONLY */
        uintptr_t v = __atomic_load_n(o, __ATOMIC_ACQUIRE);
        if ((v & 3) != ONCE_DONE) { mnw_set_last_error(ERROR_GEN_FAILURE); return 0; }
        *pending = 0; if (ctx) *ctx = (void *)(v & ~(uintptr_t)3); return 1;
    }
    return once_claim(o, (flags & 2) != 0, pending, ctx);
}
static BOOL WINAPI InitOnceComplete(uintptr_t *o, DWORD flags, void *ctx) {
    uintptr_t v = __atomic_load_n(o, __ATOMIC_ACQUIRE), done = ((uintptr_t)ctx & ~(uintptr_t)3) | ONCE_DONE;
    if (flags & 4) {   /* INIT_ONCE_INIT_FAILED */
        if (v != ONCE_BUSY && v != ONCE_ASYNC) { mnw_set_last_error(ERROR_GEN_FAILURE); return 0; }
        if (v == ONCE_BUSY) { __atomic_store_n(o, ONCE_NEW, __ATOMIC_RELEASE); futex(o, FUTEX_WAKE_PRIVATE, INT_MAX, NULL); }
        return 1;
    }
    if (flags & 2) {   /* INIT_ONCE_ASYNC: the first to finish wins */
        if (v != ONCE_ASYNC || !__atomic_compare_exchange_n(o, &v, done, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) { mnw_set_last_error(ERROR_GEN_FAILURE); return 0; }
        return 1;
    }
    if (v != ONCE_BUSY) { mnw_set_last_error(ERROR_GEN_FAILURE); return 0; }
    __atomic_store_n(o, done, __ATOMIC_RELEASE); futex(o, FUTEX_WAKE_PRIVATE, INT_MAX, NULL);
    return 1;
}
static BOOL WINAPI InitOnceExecuteOnce(uintptr_t *o, BOOL (WINAPI *fn)(uintptr_t *, void *, void **), void *param, void **ctx) {
    BOOL pending; void *c = NULL;
    if (!once_claim(o, 0, &pending, ctx)) return 0;
    if (!pending) return 1;
    if (!fn(o, param, &c)) { InitOnceComplete(o, 4, NULL); return 0; }
    InitOnceComplete(o, 0, c);
    if (ctx) *ctx = c;
    return 1;
}
static void WINAPI InitOnceInitialize(uintptr_t *o) { *o = 0; }

/* ---------- fiber-local storage (one fiber per thread until fibers exist) ---------- */

static DWORD WINAPI FlsAlloc(void (WINAPI *cb)(void *)) {
    self();
    L();
    for (DWORD i = 0; i < FLS_SLOTS; i++) if (!fls_used[i]) {
        fls_used[i] = 1; fls_callbacks[i] = cb;
        for (struct thread *t = threads; t; t = t->next) t->fls[i] = NULL;
        U(); return i;
    }
    U(); mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return 0xFFFFFFFF;   /* FLS_OUT_OF_INDEXES */
}
static BOOL WINAPI FlsFree(DWORD i) {
    if (i >= FLS_SLOTS || !fls_used[i]) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    void (WINAPI *cb)(void *) = fls_callbacks[i];
    L();
    fls_used[i] = 0;
    for (struct thread *t = threads; t; t = t->next) if (t->fls[i]) {   /* Windows runs the callback for every thread's value */
        void *v = t->fls[i]; t->fls[i] = NULL;
        if (cb) { U(); cb(v); L(); }
    }
    U();
    return 1;
}
static void *WINAPI FlsGetValue(DWORD i) {
    if (i >= FLS_SLOTS || !fls_used[i]) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    mnw_set_last_error(0); return self()->fls[i];
}
static BOOL WINAPI FlsSetValue(DWORD i, void *v) {
    if (i >= FLS_SLOTS || !fls_used[i]) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    self()->fls[i] = v; return 1;
}

/* ---------- interlocked singly-linked lists: Windows' 16-byte x64 header, changed with cmpxchg16b ---------- */

static int cas16(volatile uint64_t *p, uint64_t o0, uint64_t o1, uint64_t n0, uint64_t n1) {
    char ok;
    __asm__ volatile("lock cmpxchg16b %1; sete %0" : "=q"(ok), "+m"(*(volatile __int128 *)p), "+a"(o0), "+d"(o1) : "b"(n0), "c"(n1) : "memory", "cc");
    return ok;
}
#define NEXT(h1) ((h1) & ~0xFULL)
static void WINAPI InitializeSListHead(volatile uint64_t *h) { h[0] = 0; h[1] = 1; }   /* HeaderType 1: the x64 layout */
static void *WINAPI InterlockedPushEntrySList(volatile uint64_t *h, uint64_t *e) {
    uint64_t o0, o1;
    do { o0 = h[0]; o1 = h[1]; *e = NEXT(o1); }
    while (!cas16(h, o0, o1, ((o0 + 1) & 0xFFFF) | ((o0 >> 16) + 1) << 16, (uint64_t)e | (o1 & 0xF)));
    return (void *)NEXT(o1);
}
static void *WINAPI InterlockedPopEntrySList(volatile uint64_t *h) {
    uint64_t o0, o1, top;
    do { o0 = h[0]; o1 = h[1]; top = NEXT(o1); if (!top) return NULL; }
    while (!cas16(h, o0, o1, ((o0 - 1) & 0xFFFF) | ((o0 >> 16) + 1) << 16, *(volatile uint64_t *)top | (o1 & 0xF)));
    return (void *)top;
}
static void *WINAPI InterlockedFlushSList(volatile uint64_t *h) {
    uint64_t o0, o1;
    do { o0 = h[0]; o1 = h[1]; if (!NEXT(o1)) return NULL; }
    while (!cas16(h, o0, o1, ((o0 >> 16) + 1) << 16, o1 & 0xF));
    return (void *)NEXT(o1);
}
static uint16_t WINAPI QueryDepthSList(volatile uint64_t *h) { return (uint16_t)h[0]; }
static void *WINAPI RtlFirstEntrySList(volatile uint64_t *h) { return (void *)NEXT(h[1]); }

/* ---------- the C runtime's thread functions ---------- */

static uintptr_t WINAPI c_beginthreadex(void *sec, unsigned stack, DWORD (WINAPI *start)(void *), void *arg, unsigned flags, unsigned *tid) {
    DWORD id; HANDLE h = CreateThread(sec, stack, start, arg, flags, &id);
    if (!h) { mnw_errno = 11; return 0; }   /* EAGAIN */
    if (tid) *tid = id;
    return (uintptr_t)h;
}
static void WINAPI c_endthreadex(unsigned code) { ExitThread(code); }
struct simple { void (WINAPI *fn)(void *); void *arg; };
static DWORD WINAPI simple_start(void *p) { struct simple s = *(struct simple *)p; free(p); s.fn(s.arg); return 0; }
static uintptr_t WINAPI c_beginthread(void (WINAPI *fn)(void *), unsigned stack, void *arg) {
    struct simple *s = malloc(sizeof *s); s->fn = fn; s->arg = arg;
    HANDLE h = CreateThread(NULL, stack, simple_start, s, 0, NULL);
    if (!h) { free(s); mnw_errno = 11; return (uintptr_t)-1; }
    return (uintptr_t)h;
}
static void WINAPI c_endthread(void) { ExitThread(0); }

const struct mnw_export mnw_k32_thread[] = {
    EXPORT("CreateThread", CreateThread), EXPORT("ExitThread", ExitThread), EXPORT("TerminateThread", TerminateThread),
    EXPORT("SuspendThread", SuspendThread), EXPORT("ResumeThread", ResumeThread), EXPORT("GetThreadContext", GetThreadContext), EXPORT("SetThreadContext", SetThreadContext), EXPORT("GetCurrentThread", GetCurrentThread),
    EXPORT("GetThreadId", GetThreadId), EXPORT("GetProcessId", GetProcessId), EXPORT("GetExitCodeThread", GetExitCodeThread),
    EXPORT("OpenThread", OpenThread), EXPORT("DuplicateHandle", DuplicateHandle),
    EXPORT("SetThreadPriority", SetThreadPriority), EXPORT("GetThreadPriority", GetThreadPriority),
    EXPORT("SetThreadAffinityMask", SetThreadAffinityMask), EXPORT("GetProcessAffinityMask", GetProcessAffinityMask),
    EXPORT("GetCurrentProcessorNumber", GetCurrentProcessorNumber), EXPORT("GetActiveProcessorCount", GetActiveProcessorCount),
    EXPORT("SwitchToThread", SwitchToThread), EXPORT("FlushProcessWriteBuffers", FlushProcessWriteBuffers),
    EXPORT("GetCurrentThreadStackLimits", GetCurrentThreadStackLimits), EXPORT("GetThreadTimes", GetThreadTimes), EXPORT("GetProcessTimes", GetProcessTimes),
    EXPORT("WaitForSingleObject", WaitForSingleObject), EXPORT("WaitForSingleObjectEx", WaitForSingleObjectEx),
    EXPORT("WaitForMultipleObjects", WaitForMultipleObjects), EXPORT("WaitForMultipleObjectsEx", WaitForMultipleObjectsEx),
    EXPORT("SleepEx", SleepEx), EXPORT("QueueUserAPC", QueueUserAPC),
    EXPORT("CreateEventW", CreateEventW), EXPORT("CreateEventA", CreateEventA), EXPORT("CreateEventExW", CreateEventExW), EXPORT("CreateEventExA", CreateEventExA),
    EXPORT("OpenEventW", OpenEventW), EXPORT("OpenEventA", OpenEventA), EXPORT("SetEvent", SetEvent), EXPORT("ResetEvent", ResetEvent), EXPORT("PulseEvent", PulseEvent),
    EXPORT("CreateMutexW", CreateMutexW), EXPORT("CreateMutexA", CreateMutexA), EXPORT("CreateMutexExW", CreateMutexExW), EXPORT("OpenMutexW", OpenMutexW), EXPORT("ReleaseMutex", ReleaseMutex),
    EXPORT("CreateSemaphoreW", CreateSemaphoreW), EXPORT("CreateSemaphoreA", CreateSemaphoreA), EXPORT("CreateSemaphoreExW", CreateSemaphoreExW),
    EXPORT("OpenSemaphoreW", OpenSemaphoreW), EXPORT("ReleaseSemaphore", ReleaseSemaphore),
    EXPORT("CreateWaitableTimerW", CreateWaitableTimerW), EXPORT("CreateWaitableTimerA", CreateWaitableTimerA), EXPORT("CreateWaitableTimerExW", CreateWaitableTimerExW),
    EXPORT("SetWaitableTimer", SetWaitableTimer), EXPORT("SetWaitableTimerEx", SetWaitableTimerEx), EXPORT("CancelWaitableTimer", CancelWaitableTimer),
    EXPORT("InitializeSRWLock", InitializeSRWLock), EXPORT("AcquireSRWLockExclusive", AcquireSRWLockExclusive), EXPORT("AcquireSRWLockShared", AcquireSRWLockShared),
    EXPORT("ReleaseSRWLockExclusive", ReleaseSRWLockExclusive), EXPORT("ReleaseSRWLockShared", ReleaseSRWLockShared),
    EXPORT("TryAcquireSRWLockExclusive", TryAcquireSRWLockExclusive), EXPORT("TryAcquireSRWLockShared", TryAcquireSRWLockShared),
    EXPORT("InitializeConditionVariable", InitializeConditionVariable), EXPORT("SleepConditionVariableSRW", SleepConditionVariableSRW),
    EXPORT("SleepConditionVariableCS", SleepConditionVariableCS), EXPORT("WakeConditionVariable", WakeConditionVariable), EXPORT("WakeAllConditionVariable", WakeAllConditionVariable),
    EXPORT("WaitOnAddress", WaitOnAddress), EXPORT("WakeByAddressAll", WakeByAddressAll), EXPORT("WakeByAddressSingle", WakeByAddressSingle),
    EXPORT("InitOnceInitialize", InitOnceInitialize), EXPORT("InitOnceBeginInitialize", InitOnceBeginInitialize), EXPORT("InitOnceComplete", InitOnceComplete),
    EXPORT("InitOnceExecuteOnce", InitOnceExecuteOnce),
    EXPORT("FlsAlloc", FlsAlloc), EXPORT("FlsFree", FlsFree), EXPORT("FlsGetValue", FlsGetValue), EXPORT("FlsSetValue", FlsSetValue),
    EXPORT("InitializeSListHead", InitializeSListHead), EXPORT("InterlockedPushEntrySList", InterlockedPushEntrySList),
    EXPORT("InterlockedPopEntrySList", InterlockedPopEntrySList), EXPORT("InterlockedFlushSList", InterlockedFlushSList), EXPORT("QueryDepthSList", QueryDepthSList),
    { NULL, NULL } };
const struct mnw_export mnw_nt_thread[] = {
    EXPORT("RtlInitializeSListHead", InitializeSListHead), EXPORT("RtlInterlockedPushEntrySList", InterlockedPushEntrySList),
    EXPORT("RtlInterlockedPopEntrySList", InterlockedPopEntrySList), EXPORT("RtlInterlockedFlushSList", InterlockedFlushSList),
    EXPORT("RtlQueryDepthSList", QueryDepthSList), EXPORT("RtlFirstEntrySList", RtlFirstEntrySList),
    EXPORT("RtlAcquireSRWLockExclusive", AcquireSRWLockExclusive), EXPORT("RtlAcquireSRWLockShared", AcquireSRWLockShared),
    EXPORT("RtlReleaseSRWLockExclusive", ReleaseSRWLockExclusive), EXPORT("RtlReleaseSRWLockShared", ReleaseSRWLockShared),
    EXPORT("RtlInitializeSRWLock", InitializeSRWLock), EXPORT("RtlWaitOnAddress", WaitOnAddress),
    EXPORT("RtlWakeAddressAll", WakeByAddressAll), EXPORT("RtlWakeAddressSingle", WakeByAddressSingle),
    { NULL, NULL } };
const struct mnw_export mnw_crt_thread[] = {
    EXPORT("_beginthreadex", c_beginthreadex), EXPORT("_endthreadex", c_endthreadex),
    EXPORT("_beginthread", c_beginthread), EXPORT("_endthread", c_endthread),
    { NULL, NULL } };
