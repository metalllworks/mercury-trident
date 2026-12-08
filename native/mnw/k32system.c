/* kernel32 on Mercury, system pieces: critical sections, thread-local slots, virtual memory, exceptions. */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "mnw.h"

/* ---------- critical sections ----------
   The 40-byte CRITICAL_SECTION keeps Windows' field layout (DebugInfo, LockCount, RecursionCount, OwningThread,
   LockSemaphore, SpinCount); a Mercury recursive mutex lives behind LockSemaphore. */
struct cs { void *debug; int32_t lock_count, recursion; uint64_t owner; pthread_mutex_t *mutex; uint64_t spin; };

static pthread_mutex_t *cs_mutex(struct cs *c) {
    static pthread_mutex_t guard = PTHREAD_MUTEX_INITIALIZER;
    if (__atomic_load_n(&c->mutex, __ATOMIC_ACQUIRE)) return c->mutex;
    pthread_mutex_lock(&guard);   /* a zeroed critical section is made on first use, as some programs expect */
    if (!c->mutex) {
        pthread_mutex_t *m = malloc(sizeof *m); pthread_mutexattr_t a;
        pthread_mutexattr_init(&a); pthread_mutexattr_settype(&a, PTHREAD_MUTEX_RECURSIVE); pthread_mutex_init(m, &a); pthread_mutexattr_destroy(&a);
        __atomic_store_n(&c->mutex, m, __ATOMIC_RELEASE);
    }
    pthread_mutex_unlock(&guard);
    return c->mutex;
}
static void WINAPI InitializeCriticalSection(struct cs *c) { memset(c, 0, sizeof *c); c->lock_count = -1; c->debug = (void *)-1; cs_mutex(c); }
static BOOL WINAPI InitializeCriticalSectionAndSpinCount(struct cs *c, DWORD spin) { InitializeCriticalSection(c); c->spin = spin; return 1; }
static BOOL WINAPI InitializeCriticalSectionEx(struct cs *c, DWORD spin, DWORD flags) { (void)flags; return InitializeCriticalSectionAndSpinCount(c, spin); }
static void WINAPI EnterCriticalSection(struct cs *c) {
    pthread_mutex_lock(cs_mutex(c));
    c->owner = (uint64_t)gettid(); c->recursion++; __atomic_add_fetch(&c->lock_count, 1, __ATOMIC_RELAXED);
}
static BOOL WINAPI TryEnterCriticalSection(struct cs *c) {
    if (pthread_mutex_trylock(cs_mutex(c))) return 0;
    c->owner = (uint64_t)gettid(); c->recursion++; __atomic_add_fetch(&c->lock_count, 1, __ATOMIC_RELAXED);
    return 1;
}
static void WINAPI LeaveCriticalSection(struct cs *c) {
    if (--c->recursion == 0) c->owner = 0;
    __atomic_sub_fetch(&c->lock_count, 1, __ATOMIC_RELAXED);
    pthread_mutex_unlock(cs_mutex(c));
}
void mnw_cs_enter(void *c) { EnterCriticalSection(c); }
void mnw_cs_leave(void *c) { LeaveCriticalSection(c); }
static void WINAPI DeleteCriticalSection(struct cs *c) {
    if (c->mutex) { pthread_mutex_destroy(c->mutex); free(c->mutex); }
    memset(c, 0, sizeof *c);
}

/* ---------- thread-local slots: TEB TlsSlots at 0x1480, 64 of them ---------- */

static uint64_t tls_used; static pthread_mutex_t tls_lock = PTHREAD_MUTEX_INITIALIZER;
static DWORD WINAPI TlsAlloc(void) {
    pthread_mutex_lock(&tls_lock);
    for (DWORD i = 0; i < 64; i++) if (!(tls_used & (1ULL << i))) { tls_used |= 1ULL << i; pthread_mutex_unlock(&tls_lock); mnw_tls_slot_clear(i); return i; }
    pthread_mutex_unlock(&tls_lock);
    mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return 0xFFFFFFFF;   /* TLS_OUT_OF_INDEXES */
}
static BOOL WINAPI TlsFree(DWORD i) {
    if (i >= 64 || !(tls_used & (1ULL << i))) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    pthread_mutex_lock(&tls_lock); tls_used &= ~(1ULL << i); pthread_mutex_unlock(&tls_lock); return 1;
}
static void *WINAPI TlsGetValue(DWORD i) {
    if (i >= 64) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    mnw_set_last_error(0);   /* so callers can tell a stored NULL from a failure, as on Windows */
    return ((void **)(mnw_teb() + 0x1480))[i];
}
static BOOL WINAPI TlsSetValue(DWORD i, void *v) {
    if (i >= 64) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    ((void **)(mnw_teb() + 0x1480))[i] = v; return 1;
}

/* ---------- virtual memory ---------- */

#define MEM_COMMIT 0x1000
#define MEM_RESERVE 0x2000
#define MEM_DECOMMIT 0x4000
#define MEM_RELEASE 0x8000

static int to_prot(DWORD p) {
    switch (p & 0xFF) {
    case 0x01: return PROT_NONE;
    case 0x02: return PROT_READ;
    case 0x04: case 0x08: return PROT_READ | PROT_WRITE;
    case 0x10: return PROT_EXEC;
    case 0x20: return PROT_READ | PROT_EXEC;
    case 0x40: case 0x80: return PROT_READ | PROT_WRITE | PROT_EXEC;
    default: return -1;
    }
}
static DWORD from_prot(int p) {
    if (p & PROT_EXEC) return p & PROT_WRITE ? 0x40 : p & PROT_READ ? 0x20 : 0x10;
    return p & PROT_WRITE ? 0x04 : p & PROT_READ ? 0x02 : 0x01;
}

/* What the kernel says about addr: the mapping it falls in, or the gap before the next one. */
struct region { uint64_t start, end; int prot, mapped, image; };
static int find_region(uint64_t addr, struct region *r) {
    FILE *f = fopen("/proc/self/maps", "r"); char line[512]; uint64_t prev_end = 0; int found = 0;
    while (f && fgets(line, sizeof line, f)) {
        unsigned long a, b; char perm[5] = "", path[256] = "";
        if (sscanf(line, "%lx-%lx %4s %*s %*s %*s %255s", &a, &b, perm, path) < 3) continue;
        if (addr < a) { *r = (struct region){ prev_end, a, 0, 0, 0 }; found = 1; break; }
        if (addr < b) {
            *r = (struct region){ a, b, (perm[0] == 'r' ? PROT_READ : 0) | (perm[1] == 'w' ? PROT_WRITE : 0) | (perm[2] == 'x' ? PROT_EXEC : 0), 1, 0 };
            r->image = mnw_is_module((void *)a) || 0;
            found = 1; break;
        }
        prev_end = b;
    }
    if (f) fclose(f);
    if (!found) *r = (struct region){ prev_end, 0x7FFFFFFF0000ULL, 0, 0, 0 };
    return 1;
}

static BOOL WINAPI VirtualProtect(void *addr, size_t size, DWORD newp, DWORD *oldp) {
    int p = to_prot(newp); struct region r;
    if (p < 0) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    uint64_t start = (uint64_t)addr & ~4095ULL, end = ((uint64_t)addr + size + 4095) & ~4095ULL;
    find_region(start, &r);
    if (!r.mapped) { mnw_set_last_error(487); return 0; }   /* ERROR_INVALID_ADDRESS */
    if (mprotect((void *)start, end - start, p)) { mnw_set_last_error(errno == ENOMEM ? 487 : ERROR_ACCESS_DENIED); return 0; }
    if (oldp) *oldp = from_prot(r.prot);
    return 1;
}

static size_t WINAPI VirtualQuery(const void *addr, uint8_t *mbi, size_t len) {
    if (len < 48) { mnw_set_last_error(ERROR_INSUFFICIENT_BUFFER); return 0; }
    struct region r; uint64_t page = (uint64_t)addr & ~4095ULL;
    find_region(page, &r);
    memset(mbi, 0, 48);
    *(uint64_t *)mbi = page;                                         /* BaseAddress */
    *(uint64_t *)(mbi + 8) = r.mapped ? r.start : 0;                 /* AllocationBase */
    *(DWORD *)(mbi + 16) = r.mapped ? from_prot(r.prot) : 0;         /* AllocationProtect */
    *(uint64_t *)(mbi + 24) = (r.mapped ? r.end : r.end) - page;     /* RegionSize */
    *(DWORD *)(mbi + 32) = r.mapped ? MEM_COMMIT : 0x10000;          /* State: MEM_COMMIT or MEM_FREE */
    *(DWORD *)(mbi + 36) = r.mapped ? from_prot(r.prot) : 0x01;      /* Protect */
    *(DWORD *)(mbi + 40) = r.mapped ? (r.image ? 0x1000000 : 0x20000) : 0;   /* Type: MEM_IMAGE or MEM_PRIVATE */
    return 48;
}

static void *WINAPI VirtualAlloc(void *addr, size_t size, DWORD type, DWORD protect) {
    int p = to_prot(protect);
    if (p < 0 || !size) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    size = (size + 4095) & ~4095ULL;
    if (addr && (type & MEM_COMMIT) && !(type & MEM_RESERVE)) {   /* commit part of an earlier reservation */
        void *page = (void *)((uint64_t)addr & ~4095ULL);
        if (mprotect(page, size, p)) { mnw_set_last_error(487); return NULL; }
        return page;
    }
    int fl = MAP_PRIVATE | MAP_ANONYMOUS | (addr ? MAP_FIXED_NOREPLACE : 0) | (type & MEM_COMMIT ? 0 : MAP_NORESERVE);
    void *r = mmap(addr, size, type & MEM_COMMIT ? p : PROT_NONE, fl, -1, 0);
    if (r == MAP_FAILED) { mnw_set_last_error(errno == EEXIST ? 487 : ERROR_NOT_ENOUGH_MEMORY); return NULL; }
    return r;
}
static BOOL WINAPI VirtualFree(void *addr, size_t size, DWORD type) {
    struct region r;
    if (type & MEM_RELEASE) {
        if (size) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }   /* Windows releases the whole allocation */
        find_region((uint64_t)addr, &r);
        if (!r.mapped || r.start != (uint64_t)addr) { mnw_set_last_error(487); return 0; }
        return munmap(addr, r.end - r.start) == 0;
    }
    if (type & MEM_DECOMMIT) {
        void *page = (void *)((uint64_t)addr & ~4095ULL); size = (size + 4095) & ~4095ULL;
        madvise(page, size, MADV_DONTNEED); return mprotect(page, size, PROT_NONE) == 0;
    }
    mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0;
}

/* ---------- exceptions and the rest ---------- */

static BOOL WINAPI DisableThreadLibraryCalls(HANDLE mod) { mnw_disable_thread_calls(mod); return 1; }
static BOOL WINAPI IsDBCSLeadByteEx(unsigned cp, uint8_t c) { (void)cp; (void)c; return 0; }   /* UTF-8 is not a double-byte code page */
static BOOL WINAPI IsDBCSLeadByte(uint8_t c) { (void)c; return 0; }
static BOOL WINAPI IsDebuggerPresent(void) { return 0; }
static void WINAPI OutputDebugStringA(const char *s) { if (getenv("MNW_DEBUG")) fprintf(stderr, "%s", s); }
static void WINAPI OutputDebugStringW(const WCHAR *s) { if (getenv("MNW_DEBUG")) { char *u = mnw_w_to_utf8(s, -1, NULL); fprintf(stderr, "%s", u); free(u); } }
static void WINAPI GetSystemInfo(uint8_t *si) {
    memset(si, 0, 48);
    *(uint16_t *)si = 9;                                             /* PROCESSOR_ARCHITECTURE_AMD64 */
    *(DWORD *)(si + 4) = 4096;                                       /* page size */
    *(uint64_t *)(si + 8) = 0x10000; *(uint64_t *)(si + 16) = 0x7FFFFFFEFFFFULL;
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    *(uint64_t *)(si + 24) = n >= 64 ? ~0ULL : (1ULL << n) - 1;
    *(DWORD *)(si + 32) = (DWORD)n;
    *(DWORD *)(si + 36) = 8664;                                      /* PROCESSOR_AMD_X8664 */
    *(DWORD *)(si + 40) = 0x10000;                                   /* allocation granularity */
    *(uint16_t *)(si + 44) = 6;
}

const struct mnw_export mnw_k32_system[] = {
    EXPORT("InitializeCriticalSection", InitializeCriticalSection), EXPORT("InitializeCriticalSectionAndSpinCount", InitializeCriticalSectionAndSpinCount),
    EXPORT("InitializeCriticalSectionEx", InitializeCriticalSectionEx), EXPORT("EnterCriticalSection", EnterCriticalSection),
    EXPORT("TryEnterCriticalSection", TryEnterCriticalSection), EXPORT("LeaveCriticalSection", LeaveCriticalSection), EXPORT("DeleteCriticalSection", DeleteCriticalSection),
    EXPORT("TlsAlloc", TlsAlloc), EXPORT("TlsFree", TlsFree), EXPORT("TlsGetValue", TlsGetValue), EXPORT("TlsSetValue", TlsSetValue),
    EXPORT("VirtualProtect", VirtualProtect), EXPORT("VirtualQuery", VirtualQuery), EXPORT("VirtualAlloc", VirtualAlloc), EXPORT("VirtualFree", VirtualFree),
    EXPORT("DisableThreadLibraryCalls", DisableThreadLibraryCalls),
    EXPORT("IsDBCSLeadByteEx", IsDBCSLeadByteEx), EXPORT("IsDBCSLeadByte", IsDBCSLeadByte), EXPORT("IsDebuggerPresent", IsDebuggerPresent),
    EXPORT("OutputDebugStringA", OutputDebugStringA), EXPORT("OutputDebugStringW", OutputDebugStringW), EXPORT("GetSystemInfo", GetSystemInfo),
    { NULL, NULL } };
