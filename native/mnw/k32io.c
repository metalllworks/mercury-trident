/* kernel32 IO on Mercury: I/O completion ports, overlapped results and cancellation, and the monitor thread that
   drives overlapped and event-selected IO on Mercury descriptors.

   A completion port is a handle (H_PORT) around a FIFO of packets and a kernel32 semaphore that counts them, so
   GetQueuedCompletionStatus waits with kernel32's own WaitForSingleObjectEx: timeouts, alertable waits and APCs
   behave as everywhere else in mnw. Every overlapped operation finishes through mnw_io_complete, which fills the
   OVERLAPPED and then runs the completion routine, or sets the event and queues the port packet. */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/epoll.h>
#include "k32io.h"

#define WAIT_TIMEOUT 258
#define WAIT_IO_COMPLETION 0xC0
#define ERROR_IO_INCOMPLETE 996
#define ERROR_NOT_FOUND 1168
#define ERROR_ABANDONED_WAIT_0 735
#define INFINITE 0xFFFFFFFF
#define SKIP_PORT_ON_SUCCESS 1

/* ---------- Mercury's kernel32 ---------- */

void *mnw_io_k32(const char *name) { return mnw_lookup("kernel32.dll", name); }
static HANDLE (WINAPI *k_CreateSemaphoreW)(void *, int32_t, int32_t, const WCHAR *);
static BOOL (WINAPI *k_ReleaseSemaphore)(HANDLE, int32_t, int32_t *);
static HANDLE (WINAPI *k_CreateEventW)(void *, BOOL, BOOL, const WCHAR *);
static BOOL (WINAPI *k_SetEvent)(HANDLE), (WINAPI *k_CloseHandle)(HANDLE);
static DWORD (WINAPI *k_WaitForSingleObjectEx)(HANDLE, DWORD, BOOL);
static DWORD (WINAPI *k_QueueUserAPC)(void (WINAPI *)(uintptr_t), HANDLE, uintptr_t);
static HANDLE (WINAPI *k_CreateThread)(void *, size_t, DWORD (WINAPI *)(void *), void *, DWORD, DWORD *);
static pthread_once_t k32_once = PTHREAD_ONCE_INIT;
static void k32_load(void) {
    k_CreateSemaphoreW = mnw_io_k32("CreateSemaphoreW"); k_ReleaseSemaphore = mnw_io_k32("ReleaseSemaphore");
    k_CreateEventW = mnw_io_k32("CreateEventW"); k_SetEvent = mnw_io_k32("SetEvent"); k_CloseHandle = mnw_io_k32("CloseHandle");
    k_WaitForSingleObjectEx = mnw_io_k32("WaitForSingleObjectEx"); k_QueueUserAPC = mnw_io_k32("QueueUserAPC");
    k_CreateThread = mnw_io_k32("CreateThread");
}
static void k32(void) { pthread_once(&k32_once, k32_load); }

/* NTSTATUS -> the Win32 error GetLastError reports, as RtlNtStatusToDosError does for IO results */
static DWORD dos_error(uint32_t st) {
    static const struct { uint32_t st; DWORD err; } M[] = {
        { STATUS_CANCELLED, 995 }, { 0xC0000011, 38 }, { 0x80000005, 234 }, { 0xC000014B, 109 }, { 0xC000020D, 64 },
        { 0xC0000236, 1225 }, { 0xC0000241, 1236 }, { 0xC00000B5, 121 }, { 0xC000023C, 1231 }, { 0xC000023D, 1232 },
        { 0xC0000140, 1229 }, { 0xC000020A, 52 }, { 0xC000009A, 1450 }, { 0xC000000D, 87 }, { 0xC0000022, 5 },
        { 0xC000013B, 64 }, { 0xC000020B, 1214 }, { 0xC0000001, 31 },
    };
    for (size_t i = 0; i < sizeof M / sizeof *M; i++) if (M[i].st == st) return M[i].err;
    return 317;   /* ERROR_MR_MID_NOT_FOUND, Windows' answer for a status it has no error for */
}

/* ---------- state ---------- */

struct packet { struct packet *next; uintptr_t key; struct ovl *ov; uint32_t status; DWORD bytes; };
struct port { struct packet *head, *tail; HANDLE sem; int refs, waiters, closed; DWORD concurrency; };
struct waiter { HANDLE evt; int users; };
struct pend {
    struct pend *next; HANDLE h; struct ovl *ov; pid_t tid;
    void (*cancel)(void *, struct ovl *); void *ctx;
    struct waiter *w;
};
#define NA 1024
static struct { struct port *p; uintptr_t key; uint32_t modes; } assoc[NA];
static struct pend *pending;
static pthread_mutex_t iolk = PTHREAD_MUTEX_INITIALIZER;

static int assoc_index(HANDLE h) { uintptr_t v = (uintptr_t)h; return v && v % 4 == 0 && v / 4 - 1 < NA ? (int)(v / 4 - 1) : -1; }

/* drops a reference; returns the semaphore to close (after unlocking) when the port is gone */
static HANDLE port_unref(struct port *p) {   /* iolk held */
    if (--p->refs) return NULL;
    while (p->head) { struct packet *k = p->head; p->head = k->next; free(k); }
    HANDLE sem = p->sem; free(p);
    return sem;
}
static void close_later(HANDLE h) { if (h) k_CloseHandle(h); }

static struct port *port_of(HANDLE h) {   /* iolk held */
    struct mnw_handle *e = mnw_handle_get(h);
    return e && e->kind == H_PORT ? e->data : NULL;
}

/* ---------- completion ---------- */

struct apc_call { io_routine fn; DWORD err, bytes, flags; struct ovl *ov; };
static void WINAPI apc_tramp(uintptr_t p) { struct apc_call *c = (void *)p; c->fn(c->err, c->bytes, c->ov, c->flags); free(c); }

static void post(struct port *p, uintptr_t key, struct ovl *ov, uint32_t status, DWORD bytes) {   /* iolk held */
    if (p->closed) return;
    struct packet *k = malloc(sizeof *k);
    *k = (struct packet){ NULL, key, ov, status, bytes };
    if (p->tail) p->tail->next = k; else p->head = k;
    p->tail = k;
    k_ReleaseSemaphore(p->sem, 1, NULL);
}

void mnw_io_complete(HANDLE h, struct ovl *ov, uint32_t status, DWORD bytes, DWORD routine_err, DWORD flags,
                     io_routine routine, HANDLE thread, int immediate) {
    k32();
    ov->InternalHigh = bytes;
    __atomic_store_n(&ov->Internal, (uintptr_t)status, __ATOMIC_RELEASE);
    pthread_mutex_lock(&iolk);
    struct waiter *w = NULL;
    for (struct pend **q = &pending; *q; q = &(*q)->next) if ((*q)->ov == ov) {
        struct pend *e = *q; *q = e->next; w = e->w; free(e); break;
    }
    if (routine) {
        struct apc_call *c = malloc(sizeof *c); *c = (struct apc_call){ routine, routine_err, bytes, flags, ov };
        if (!thread || !k_QueueUserAPC(apc_tramp, thread, (uintptr_t)c)) free(c);
    }
    else {
        uintptr_t ev = (uintptr_t)ov->hEvent;
        if (ev & ~(uintptr_t)1) k_SetEvent((HANDLE)(ev & ~(uintptr_t)1));
        int i = assoc_index(h);
        if (i >= 0 && assoc[i].p && !(ev & 1) && !(immediate && !status && (assoc[i].modes & SKIP_PORT_ON_SUCCESS)))
            post(assoc[i].p, assoc[i].key, ov, status, bytes);
    }
    if (w) k_SetEvent(w->evt);
    pthread_mutex_unlock(&iolk);
    if (thread) k_CloseHandle(thread);
}

void mnw_io_pending(HANDLE h, struct ovl *ov, void (*cancel)(void *, struct ovl *), void *ctx) {
    struct pend *e = calloc(1, sizeof *e);
    e->h = h; e->ov = ov; e->tid = (pid_t)gettid(); e->cancel = cancel; e->ctx = ctx;
    pthread_mutex_lock(&iolk);
    if (__atomic_load_n(&ov->Internal, __ATOMIC_ACQUIRE) == STATUS_PENDING) { e->next = pending; pending = e; e = NULL; }
    pthread_mutex_unlock(&iolk);
    free(e);   /* it finished before it could be listed */
}

/* cancels h's pending operations: all of them, one OVERLAPPED, or only this thread's; returns how many */
static int cancel_matching(HANDLE h, struct ovl *ov, int this_thread) {
    struct todo { void (*fn)(void *, struct ovl *); void *ctx; struct ovl *ov; } *t = NULL;
    int n = 0, cap = 0; pid_t me = (pid_t)gettid();
    pthread_mutex_lock(&iolk);
    for (struct pend *e = pending; e; e = e->next) {
        if (e->h != h || (ov && e->ov != ov) || (this_thread && e->tid != me)) continue;
        if (n == cap) t = realloc(t, sizeof *t * (size_t)(cap = cap ? cap * 2 : 8));
        t[n++] = (struct todo){ e->cancel, e->ctx, e->ov };
    }
    pthread_mutex_unlock(&iolk);
    for (int i = 0; i < n; i++) t[i].fn(t[i].ctx, t[i].ov);
    free(t);
    return n;
}

/* Closing a handle cancels its IO and ends its association, as on Windows. Called for every handle that closes. */
void mnw_io_handle_closed(HANDLE h) {
    int i = assoc_index(h);
    int any = 0;
    pthread_mutex_lock(&iolk);
    for (struct pend *e = pending; e && !any; e = e->next) if (e->h == h) any = 1;
    pthread_mutex_unlock(&iolk);
    if (any) cancel_matching(h, NULL, 0);
    if (i < 0) return;
    HANDLE sem = NULL;
    pthread_mutex_lock(&iolk);
    if (assoc[i].p) sem = port_unref(assoc[i].p);
    assoc[i].p = NULL; assoc[i].key = 0; assoc[i].modes = 0;
    pthread_mutex_unlock(&iolk);
    close_later(sem);
}

void mnw_port_close(void *data) {
    struct port *p = data;
    if (!p) return;
    k32();
    pthread_mutex_lock(&iolk);
    p->closed = 1;
    if (p->waiters) k_ReleaseSemaphore(p->sem, p->waiters, NULL);   /* every waiter wakes and sees the port gone */
    HANDLE sem = port_unref(p);
    pthread_mutex_unlock(&iolk);
    close_later(sem);
}

/* ---------- completion ports ---------- */

static HANDLE WINAPI CreateIoCompletionPort(HANDLE file, HANDLE existing, uintptr_t key, DWORD concurrency) {
    k32();
    if (file == INVALID_HANDLE && existing) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    int i = -1;
    if (file != INVALID_HANDLE) {
        struct mnw_handle *e = mnw_handle_get(file);
        if (!e || e->kind != H_FILE || (i = assoc_index(file)) < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return NULL; }
    }
    HANDLE ph = existing; struct port *p;
    if (!existing) {
        p = calloc(1, sizeof *p);
        p->refs = 1;
        /* NumberOfConcurrentThreads is kept but not enforced; it changes which waiting thread runs, never what completes */
        p->concurrency = concurrency ? concurrency : (DWORD)sysconf(_SC_NPROCESSORS_ONLN);
        p->sem = k_CreateSemaphoreW(NULL, 0, 0x7FFFFFFF, NULL);
        ph = p->sem ? mnw_handle_new(H_PORT, -1, 0) : INVALID_HANDLE;
        if (ph == INVALID_HANDLE) { if (p->sem) k_CloseHandle(p->sem); free(p); mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return NULL; }
        mnw_handle_get(ph)->data = p;
    }
    if (i < 0) return ph;
    pthread_mutex_lock(&iolk);
    p = port_of(ph);
    if (!p) { pthread_mutex_unlock(&iolk); mnw_set_last_error(ERROR_INVALID_HANDLE); return NULL; }
    if (assoc[i].p) {
        pthread_mutex_unlock(&iolk);
        if (!existing) mnw_handle_close(ph);
        mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL;
    }
    p->refs++; assoc[i].p = p; assoc[i].key = key;
    pthread_mutex_unlock(&iolk);
    return ph;
}

static BOOL WINAPI PostQueuedCompletionStatus(HANDLE port, DWORD bytes, uintptr_t key, struct ovl *ov) {
    k32();
    pthread_mutex_lock(&iolk);
    struct port *p = port_of(port);
    if (p) post(p, key, ov, 0, bytes);
    pthread_mutex_unlock(&iolk);
    if (!p) mnw_set_last_error(ERROR_INVALID_HANDLE);
    return p != NULL;
}

/* Waits for one packet. Returns 0 with *out filled, or the wait's error (WAIT_TIMEOUT, WAIT_IO_COMPLETION,
   ERROR_ABANDONED_WAIT_0, ERROR_INVALID_HANDLE). */
static DWORD take(HANDLE port, DWORD ms, BOOL alertable, struct packet *out) {
    k32();
    pthread_mutex_lock(&iolk);
    struct port *p = port_of(port);
    if (!p) { pthread_mutex_unlock(&iolk); return ERROR_INVALID_HANDLE; }
    p->refs++; p->waiters++;
    HANDLE sem = p->sem;
    pthread_mutex_unlock(&iolk);
    DWORD r = k_WaitForSingleObjectEx(sem, ms, alertable);
    pthread_mutex_lock(&iolk);
    p->waiters--;
    DWORD err = 0;
    if (p->closed) err = ERROR_ABANDONED_WAIT_0;
    else if (r == WAIT_TIMEOUT || r == WAIT_IO_COMPLETION) err = r;
    else if (r != 0 || !p->head) err = ERROR_INVALID_HANDLE;
    else { struct packet *k = p->head; p->head = k->next; if (!p->head) p->tail = NULL; *out = *k; free(k); }
    HANDLE gone = port_unref(p);
    pthread_mutex_unlock(&iolk);
    close_later(gone);
    return err;
}

static BOOL WINAPI GetQueuedCompletionStatus(HANDLE port, DWORD *bytes, uintptr_t *key, struct ovl **ov, DWORD ms) {
    struct packet k;
    DWORD err = take(port, ms, 0, &k);
    if (err) { if (ov) *ov = NULL; mnw_set_last_error(err); return 0; }
    if (bytes) *bytes = k.bytes;
    if (key) *key = k.key;
    if (ov) *ov = k.ov;
    if (k.status) { mnw_set_last_error(dos_error(k.status)); return 0; }
    return 1;
}

struct entry { uintptr_t key; struct ovl *ov; uintptr_t internal; DWORD bytes; };
static BOOL WINAPI GetQueuedCompletionStatusEx(HANDLE port, struct entry *e, uint32_t count, uint32_t *removed, DWORD ms, BOOL alertable) {
    if (removed) *removed = 0;
    if (!e || !count || !removed) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    struct packet k;
    DWORD err = take(port, ms, alertable, &k);
    if (err) { mnw_set_last_error(err); return 0; }
    uint32_t n = 0;
    for (;;) {
        e[n] = (struct entry){ k.key, k.ov, k.status, k.bytes }; n++;
        if (n == count || take(port, 0, 0, &k)) break;
    }
    *removed = n;
    return 1;
}

static BOOL WINAPI SetFileCompletionNotificationModes(HANDLE h, uint8_t modes) {
    int i = assoc_index(h);
    if (!mnw_handle_get(h) || i < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (modes & ~3) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    pthread_mutex_lock(&iolk); assoc[i].modes = modes; pthread_mutex_unlock(&iolk);
    return 1;
}

/* ---------- results and cancellation ---------- */

static BOOL overlapped_result(HANDLE h, struct ovl *ov, DWORD *bytes, DWORD ms, BOOL alertable) {
    k32();
    if (!ov) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    while (__atomic_load_n(&ov->Internal, __ATOMIC_ACQUIRE) == STATUS_PENDING) {
        if (!ms) { mnw_set_last_error(ERROR_IO_INCOMPLETE); return 0; }
        HANDLE ev = (HANDLE)((uintptr_t)ov->hEvent & ~(uintptr_t)1);
        struct waiter *w = NULL;
        if (!ev) {
            pthread_mutex_lock(&iolk);
            struct pend *e = pending;
            while (e && e->ov != ov) e = e->next;
            if (e) {
                if (!e->w) { e->w = calloc(1, sizeof *e->w); e->w->evt = k_CreateEventW(NULL, 1, 0, NULL); }
                w = e->w; w->users++;
            }
            pthread_mutex_unlock(&iolk);
            if (!w) { sched_yield(); continue; }   /* between being started and being listed */
            ev = w->evt;
        }
        DWORD r = k_WaitForSingleObjectEx(ev, ms, alertable);
        if (w) {
            pthread_mutex_lock(&iolk); int last = !--w->users; pthread_mutex_unlock(&iolk);
            if (last) { k_CloseHandle(w->evt); free(w); }
        }
        if (r == WAIT_TIMEOUT || r == WAIT_IO_COMPLETION) { mnw_set_last_error(r); return 0; }
        if (r) return 0;
        if (ov->hEvent && __atomic_load_n(&ov->Internal, __ATOMIC_ACQUIRE) == STATUS_PENDING) {
            mnw_set_last_error(ERROR_IO_INCOMPLETE); return 0;   /* the event was set by something else */
        }
    }
    if (bytes) *bytes = (DWORD)ov->InternalHigh;
    uint32_t st = (uint32_t)ov->Internal;
    if (st && st != 0x80000005) { mnw_set_last_error(dos_error(st)); return 0; }
    if (st) { mnw_set_last_error(234); return 0; }   /* ERROR_MORE_DATA: the data arrived, but not all of it fitted */
    return 1;
}
static BOOL WINAPI GetOverlappedResult(HANDLE h, struct ovl *ov, DWORD *bytes, BOOL wait) { return overlapped_result(h, ov, bytes, wait ? INFINITE : 0, 0); }
static BOOL WINAPI GetOverlappedResultEx(HANDLE h, struct ovl *ov, DWORD *bytes, DWORD ms, BOOL alertable) { return overlapped_result(h, ov, bytes, ms, alertable); }

static BOOL WINAPI CancelIo(HANDLE h) {
    if (!mnw_handle_get(h)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    cancel_matching(h, NULL, 1);
    return 1;
}
static BOOL WINAPI CancelIoEx(HANDLE h, struct ovl *ov) {
    if (!mnw_handle_get(h)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (!cancel_matching(h, ov, 0)) { mnw_set_last_error(ERROR_NOT_FOUND); return 0; }
    return 1;
}

/* ---------- the monitor ---------- */

static int ep = -1;
static void (*handlers[4])(uint32_t, uint32_t);
static pthread_once_t mon_once = PTHREAD_ONCE_INIT;

static DWORD WINAPI monitor(void *unused) {
    struct epoll_event evs[64];
    for (;;) {
        int n = epoll_wait(ep, evs, 64, -1);
        for (int i = 0; i < n; i++) {
            unsigned tag = (unsigned)(evs[i].data.u64 >> 32);
            if (tag < 4 && handlers[tag]) handlers[tag]((uint32_t)evs[i].data.u64, evs[i].events);
        }
    }
    return 0;
}
static void mon_start(void) {
    k32();
    ep = epoll_create1(EPOLL_CLOEXEC);
    HANDLE t = k_CreateThread(NULL, 256 << 10, monitor, NULL, 0, NULL);
    if (t) k_CloseHandle(t);
}
int mnw_io_epoll(void) { pthread_once(&mon_once, mon_start); return ep; }
void mnw_io_handler(int tag, void (*fn)(uint32_t, uint32_t)) { if (tag >= 0 && tag < 4) handlers[tag] = fn; }

const struct mnw_export mnw_k32_io[] = {
    EXPORT("CreateIoCompletionPort", CreateIoCompletionPort), EXPORT("PostQueuedCompletionStatus", PostQueuedCompletionStatus),
    EXPORT("GetQueuedCompletionStatus", GetQueuedCompletionStatus), EXPORT("GetQueuedCompletionStatusEx", GetQueuedCompletionStatusEx),
    EXPORT("SetFileCompletionNotificationModes", SetFileCompletionNotificationModes),
    EXPORT("GetOverlappedResult", GetOverlappedResult), EXPORT("GetOverlappedResultEx", GetOverlappedResultEx),
    EXPORT("CancelIo", CancelIo), EXPORT("CancelIoEx", CancelIoEx),
    { NULL, NULL } };
