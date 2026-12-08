/* kernel32.dll on Mercury: files, the console, memory, text conversion, modules and process information. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <malloc.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <sched.h>
#include "mnw.h"
#include "k32io.h"

#define CP_UTF8 65001
#define HEAP_ZERO_MEMORY 0x8

static DWORD from_errno(int e) {
    switch (e) {
    case ENOENT: return ERROR_FILE_NOT_FOUND;
    case ENOTDIR: return ERROR_PATH_NOT_FOUND;
    case EACCES: case EPERM: case EROFS: return ERROR_ACCESS_DENIED;
    case EEXIST: return ERROR_FILE_EXISTS;
    case ENOMEM: return ERROR_NOT_ENOUGH_MEMORY;
    case EBADF: return ERROR_INVALID_HANDLE;
    default: return ERROR_INVALID_PARAMETER;
    }
}

static int fd_of(HANDLE h) { struct mnw_handle *e = mnw_handle_get(h); return e && e->kind == H_FILE ? e->fd : -1; }

/* ---------- errors and process ---------- */

static DWORD WINAPI GetLastError(void) { return mnw_get_last_error(); }
static void WINAPI SetLastError(DWORD e) { mnw_set_last_error(e); }
static DWORD WINAPI GetCurrentProcessId(void) { return (DWORD)getpid(); }
static DWORD WINAPI GetCurrentThreadId(void) { return (DWORD)gettid(); }
static HANDLE WINAPI GetCurrentProcess(void) { return (HANDLE)(intptr_t)-1; }
static void WINAPI ExitProcess(unsigned code) { mnw_detach_all(); fflush(NULL); _exit((int)code); }
static DWORD WINAPI GetTickCount(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (DWORD)(t.tv_sec * 1000 + t.tv_nsec / 1000000); }
static uint64_t WINAPI GetTickCount64(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000 + (uint64_t)t.tv_nsec / 1000000; }
static void WINAPI Sleep(DWORD ms) {
    if (!ms) { sched_yield(); return; }
    struct timespec t = { ms / 1000, (long)(ms % 1000) * 1000000 };
    while (nanosleep(&t, &t) && errno == EINTR) {}   /* SuspendThread's signal must not cut a sleep short */
}
static BOOL WINAPI QueryPerformanceCounter(int64_t *c) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); *c = (int64_t)t.tv_sec * 1000000000 + t.tv_nsec; return 1; }
static BOOL WINAPI QueryPerformanceFrequency(int64_t *f) { *f = 1000000000; return 1; }

static WCHAR *cmdline;
static WCHAR *WINAPI GetCommandLineW(void) {
    if (cmdline) return cmdline;
    size_t cap = 1; for (int i = 0; i < mnw_argc; i++) cap += strlen(mnw_argv[i]) * 2 + 3;
    char *u = calloc(1, cap), *p = u;
    for (int i = 0; i < mnw_argc; i++) {
        int q = !*mnw_argv[i] || strpbrk(mnw_argv[i], " \t\"");
        if (i) *p++ = ' ';
        if (q) *p++ = '"';
        for (const char *s = mnw_argv[i]; *s; s++) { if (*s == '"') *p++ = '\\'; *p++ = *s; }
        if (q) *p++ = '"';
    }
    cmdline = mnw_utf8_to_w(u, -1, NULL); free(u); return cmdline;
}

static BOOL WINAPI GetComputerNameW(WCHAR *buf, DWORD *size) {
    char h[256] = "";
    gethostname(h, sizeof h - 1);
    for (char *p = h; *p; p++) if (*p >= 'a' && *p <= 'z') *p -= 32;   /* Windows shows computer names in capitals */
    size_t n; WCHAR *w = mnw_utf8_to_w(h, -1, &n);
    if (!buf || *size < n + 1) { *size = (DWORD)n + 1; free(w); mnw_set_last_error(ERROR_BUFFER_OVERFLOW); return 0; }
    memcpy(buf, w, (n + 1) * 2); *size = (DWORD)n; free(w); return 1;
}

/* ---------- modules ---------- */

static HANDLE WINAPI GetModuleHandleA(const char *name) {
    HANDLE h = mnw_module_handle(name);
    if (!h) mnw_set_last_error(ERROR_MOD_NOT_FOUND);
    return h;
}
static HANDLE WINAPI GetModuleHandleW(const WCHAR *name) {
    if (!name) return mnw_image;
    char *u = mnw_w_to_utf8(name, -1, NULL); HANDLE h = GetModuleHandleA(u); free(u); return h;
}
/* A name with a folder in it is a path; a bare name is searched for the way Windows does. */
static HANDLE WINAPI LoadLibraryA(const char *name) {
    if (!name) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    if (strpbrk(name, "\\/")) {
        WCHAR *w = mnw_utf8_to_w(name, -1, NULL); char *p = mnw_unix_path(w); free(w);
        HANDLE h = p ? mnw_load_library(p, 1) : NULL; free(p); return h;
    }
    return mnw_load_library(name, 0);
}
static HANDLE WINAPI LoadLibraryW(const WCHAR *name) {
    if (!name) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return NULL; }
    char *u = mnw_w_to_utf8(name, -1, NULL); HANDLE h = LoadLibraryA(u); free(u); return h;
}
static HANDLE WINAPI LoadLibraryExW(const WCHAR *name, HANDLE file, DWORD flags) { (void)file; (void)flags; return LoadLibraryW(name); }
static HANDLE WINAPI LoadLibraryExA(const char *name, HANDLE file, DWORD flags) { (void)file; (void)flags; return LoadLibraryA(name); }
static BOOL WINAPI FreeLibrary(HANDLE h) { return mnw_free_library(h); }

static void *WINAPI GetProcAddress(HANDLE mod, const char *name) {
    void *f = mnw_proc_address(mod ? mod : mnw_image, name);
    if (!f) mnw_set_last_error(ERROR_PROC_NOT_FOUND);
    return f;
}

static DWORD WINAPI GetModuleFileNameW(HANDLE mod, WCHAR *buf, DWORD size) {
    char *p = mnw_module_path(mod);
    if (!p) { mnw_set_last_error(ERROR_MOD_NOT_FOUND); return 0; }
    size_t n; WCHAR *w = mnw_utf8_to_w(p, -1, &n); free(p);
    DWORD c = n < size ? (DWORD)n : size ? size - 1 : 0;
    if (size) { memcpy(buf, w, c * 2); buf[c] = 0; }
    free(w);
    if (n >= size) { mnw_set_last_error(ERROR_INSUFFICIENT_BUFFER); return size; }
    return c;
}
static DWORD WINAPI GetModuleFileNameA(HANDLE mod, char *buf, DWORD size) {
    char *p = mnw_module_path(mod);
    if (!p) { mnw_set_last_error(ERROR_MOD_NOT_FOUND); return 0; }
    size_t n = strlen(p); DWORD c = n < size ? (DWORD)n : size ? size - 1 : 0;
    if (size) { memcpy(buf, p, c); buf[c] = 0; }
    free(p);
    if (n >= size) { mnw_set_last_error(ERROR_INSUFFICIENT_BUFFER); return size; }
    return c;
}

static void *WINAPI ResolveDelayLoadedAPI(void *base, const void *desc, void *dll_cb, void *sys_cb, void **thunk, DWORD flags) {
    (void)dll_cb; (void)sys_cb; (void)flags; return mnw_resolve_delay(base, desc, thunk);
}

/* ---------- heap ---------- */

static HANDLE WINAPI GetProcessHeap(void) { return (HANDLE)1; }
static void *WINAPI HeapAlloc(HANDLE heap, DWORD flags, size_t n) { (void)heap; void *p = flags & HEAP_ZERO_MEMORY ? calloc(1, n ? n : 1) : malloc(n ? n : 1); if (!p) mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return p; }
static void *WINAPI HeapReAlloc(HANDLE heap, DWORD flags, void *p, size_t n) {
    (void)heap;
    size_t old = p ? malloc_usable_size(p) : 0;
    void *q = realloc(p, n ? n : 1);
    if (q && (flags & HEAP_ZERO_MEMORY) && n > old) memset((char *)q + old, 0, n - old);
    if (!q) mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY);
    return q;
}
static BOOL WINAPI HeapFree(HANDLE heap, DWORD flags, void *p) { (void)heap; (void)flags; free(p); return 1; }
static size_t WINAPI HeapSize(HANDLE heap, DWORD flags, const void *p) { (void)heap; (void)flags; return malloc_usable_size((void *)p); }
static void *WINAPI LocalAlloc(unsigned flags, size_t n) { return flags & 0x40 ? calloc(1, n ? n : 1) : malloc(n ? n : 1); }
static void *WINAPI LocalFree(void *p) { free(p); return NULL; }

/* ---------- text ---------- */

static unsigned WINAPI GetACP(void) { return CP_UTF8; }
static unsigned WINAPI GetOEMCP(void) { return CP_UTF8; }
static BOOL WINAPI IsBadStringPtrW(const WCHAR *s, uintptr_t max) { (void)max; return s == NULL; }
static BOOL WINAPI IsBadStringPtrA(const char *s, uintptr_t max) { (void)max; return s == NULL; }

/* Every code page is treated as UTF-8: Mercury's text is UTF-8, and Windows programs ask for the ANSI/OEM page. */
static int WINAPI MultiByteToWideChar(unsigned cp, DWORD flags, const char *s, int n, WCHAR *w, int wn) {
    (void)cp; (void)flags;
    size_t len; WCHAR *t = mnw_utf8_to_w(s, n < 0 ? (long)strlen(s) + 1 : n, &len);
    if (!wn) { free(t); return (int)len; }
    if ((size_t)wn < len) { memcpy(w, t, (size_t)wn * 2); free(t); mnw_set_last_error(ERROR_INSUFFICIENT_BUFFER); return 0; }
    memcpy(w, t, len * 2); free(t); return (int)len;
}
static int WINAPI WideCharToMultiByte(unsigned cp, DWORD flags, const WCHAR *w, int n, char *s, int sn, const char *def, BOOL *used) {
    (void)cp; (void)flags; (void)def; if (used) *used = 0;
    size_t len; char *t = mnw_w_to_utf8(w, n < 0 ? (long)mnw_wcslen(w) + 1 : n, &len);
    if (!sn) { free(t); return (int)len; }
    if ((size_t)sn < len) { memcpy(s, t, (size_t)sn); free(t); mnw_set_last_error(ERROR_INSUFFICIENT_BUFFER); return 0; }
    memcpy(s, t, len); free(t); return (int)len;
}

/* ---------- console and files ---------- */

static HANDLE WINAPI GetStdHandle(DWORD which) {
    switch ((int32_t)which) { case -10: return (HANDLE)4; case -11: return (HANDLE)8; case -12: return (HANDLE)12; }
    mnw_set_last_error(ERROR_INVALID_HANDLE); return INVALID_HANDLE;
}

/* An OVERLAPPED on a handle opened for synchronous IO: the transfer happens at Offset/OffsetHigh before the call
   returns, the file pointer ends just past it, and the OVERLAPPED, its event and any completion port get the result.
   Pipes and consoles have no position, so the offset doesn't apply to them. */
#define STATUS_END_OF_FILE 0xC0000011u
#define STATUS_DISK_FULL 0xC000007Fu
#define STATUS_UNSUCCESSFUL 0xC0000001u
static BOOL ov_transfer(HANDLE h, int fd, void *buf, DWORD n, DWORD *done, struct ovl *ov, int writing) {
    static BOOL (WINAPI *reset)(HANDLE);
    if (!reset) reset = mnw_io_k32("ResetEvent");
    HANDLE ev = (HANDLE)((uintptr_t)ov->hEvent & ~(uintptr_t)1);
    if (ev) reset(ev);
    ov->Internal = STATUS_PENDING;
    int append = writing && ov->Offset == 0xFFFFFFFF && ov->OffsetHigh == 0xFFFFFFFF;
    off_t off = (off_t)((uint64_t)ov->OffsetHigh << 32 | ov->Offset);
    int seekable = lseek(fd, 0, SEEK_CUR) >= 0;
    if (append && seekable) off = lseek(fd, 0, SEEK_END);
    size_t o = 0; int err = 0;
    while (o < n) {
        ssize_t k = !seekable ? (writing ? write(fd, (char *)buf + o, n - o) : read(fd, (char *)buf + o, n - o))
                  : writing ? pwrite(fd, (char *)buf + o, n - o, off + (off_t)o) : pread(fd, (char *)buf + o, n - o, off + (off_t)o);
        if (k < 0) { if (errno == EINTR) continue; err = errno; break; }
        o += (size_t)k;
        if (!writing && (k == 0 || !seekable)) break;
    }
    if (seekable && !err) lseek(fd, off + (off_t)o, SEEK_SET);
    uint32_t status = err ? (err == ENOSPC ? STATUS_DISK_FULL : STATUS_UNSUCCESSFUL)
                    : !writing && n && !o ? STATUS_END_OF_FILE : 0;
    if (done) *done = (DWORD)o;
    mnw_io_complete(h, ov, status, (DWORD)o, 0, 0, NULL, NULL, 1);
    if (!status) return 1;
    mnw_set_last_error(err ? from_errno(err) : ERROR_HANDLE_EOF);
    return 0;
}

static BOOL WINAPI WriteFile(HANDLE h, const void *buf, DWORD n, DWORD *done, void *ov) {
    int fd = fd_of(h);
    if (done) *done = 0;
    if (fd < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (ov) return ov_transfer(h, fd, (void *)buf, n, done, ov, 1);
    size_t o = 0;
    while (o < n) { ssize_t k = write(fd, (const char *)buf + o, n - o); if (k < 0) { if (errno == EINTR) continue; mnw_set_last_error(from_errno(errno)); return 0; } o += (size_t)k; }
    if (done) *done = (DWORD)o;
    return 1;
}
static BOOL WINAPI ReadFile(HANDLE h, void *buf, DWORD n, DWORD *done, void *ov) {
    int fd = fd_of(h); ssize_t k;
    if (done) *done = 0;
    if (fd < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (ov) return ov_transfer(h, fd, buf, n, done, ov, 0);
    do k = read(fd, buf, n); while (k < 0 && errno == EINTR);
    if (k < 0) { mnw_set_last_error(from_errno(errno)); return 0; }
    if (done) *done = (DWORD)k;
    return 1;
}

/* A console handle is one attached to a terminal; redirected output is a file, as on Windows, so programs fall back to WriteFile. */
static BOOL WINAPI WriteConsoleW(HANDLE h, const WCHAR *w, DWORD n, DWORD *done, void *r) {
    (void)r; int fd = fd_of(h);
    if (fd < 0 || !isatty(fd)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    size_t len; char *u = mnw_w_to_utf8(w, n, &len); DWORD dummy;
    BOOL ok = WriteFile(h, u, (DWORD)len, &dummy, NULL); free(u);
    if (done) *done = ok ? n : 0;
    return ok;
}
static BOOL WINAPI WriteConsoleA(HANDLE h, const char *s, DWORD n, DWORD *done, void *r) {
    (void)r; int fd = fd_of(h);
    if (fd < 0 || !isatty(fd)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    return WriteFile(h, s, n, done, NULL);
}
static BOOL WINAPI GetConsoleMode(HANDLE h, DWORD *mode) {
    int fd = fd_of(h);
    if (fd < 0 || !isatty(fd)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    *mode = fd == 0 ? 0x1F7 : 0x3; return 1;
}
static BOOL WINAPI SetConsoleMode(HANDLE h, DWORD mode) { (void)mode; return fd_of(h) >= 0 && isatty(fd_of(h)); }
static DWORD WINAPI GetFileType(HANDLE h) {
    int fd = fd_of(h); struct stat st;
    if (fd < 0 || fstat(fd, &st)) return 0;
    return isatty(fd) ? 2 : S_ISFIFO(st.st_mode) || S_ISSOCK(st.st_mode) ? 3 : 1;   /* char, pipe, disk */
}

#define GENERIC_READ 0x80000000u
#define GENERIC_WRITE 0x40000000u
static HANDLE WINAPI CreateFileW(const WCHAR *name, DWORD access, DWORD share, void *sa, DWORD disp, DWORD attrs, HANDLE tmpl) {
    (void)share; (void)sa; (void)attrs; (void)tmpl;
    char *p = mnw_unix_path(name);
    if (!p) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return INVALID_HANDLE; }
    int fl = (access & GENERIC_WRITE) ? ((access & GENERIC_READ) ? O_RDWR : O_WRONLY) : O_RDONLY;
    switch (disp) {
    case 1: fl |= O_CREAT | O_EXCL; break;    /* CREATE_NEW */
    case 2: fl |= O_CREAT | O_TRUNC; break;   /* CREATE_ALWAYS */
    case 3: break;                            /* OPEN_EXISTING */
    case 4: fl |= O_CREAT; break;             /* OPEN_ALWAYS */
    case 5: fl |= O_TRUNC; break;             /* TRUNCATE_EXISTING */
    default: free(p); mnw_set_last_error(ERROR_INVALID_PARAMETER); return INVALID_HANDLE;
    }
    struct stat st; int existed = stat(p, &st) == 0;
    int fd = open(p, fl | O_CLOEXEC, 0644); free(p);
    if (fd < 0) { mnw_set_last_error(from_errno(errno)); return INVALID_HANDLE; }
    HANDLE h = mnw_handle_new(H_FILE, fd, 0);
    if (h == INVALID_HANDLE) { close(fd); mnw_set_last_error(ERROR_NOT_ENOUGH_MEMORY); return h; }
    mnw_set_last_error((disp == 2 || disp == 4) && existed ? ERROR_ALREADY_EXISTS : 0);
    return h;
}
static HANDLE WINAPI CreateFileA(const char *name, DWORD access, DWORD share, void *sa, DWORD disp, DWORD attrs, HANDLE tmpl) {
    WCHAR *w = mnw_utf8_to_w(name, -1, NULL); HANDLE h = CreateFileW(w, access, share, sa, disp, attrs, tmpl); free(w); return h;
}
static BOOL WINAPI CloseHandle(HANDLE h) {
    if (!mnw_handle_get(h)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if ((uintptr_t)h <= 12) return 1;   /* the standard handles stay open */
    mnw_handle_close(h); return 1;
}
static DWORD WINAPI GetFileSize(HANDLE h, DWORD *high) {
    int fd = fd_of(h); struct stat st;
    if (fd < 0 || fstat(fd, &st)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0xFFFFFFFF; }
    if (high) *high = (DWORD)((uint64_t)st.st_size >> 32);
    return (DWORD)st.st_size;
}
static BOOL WINAPI GetFileSizeEx(HANDLE h, int64_t *size) {
    int fd = fd_of(h); struct stat st;
    if (fd < 0 || fstat(fd, &st)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    *size = st.st_size; return 1;
}
static DWORD WINAPI SetFilePointer(HANDLE h, int32_t lo, int32_t *hi, DWORD how) {
    int fd = fd_of(h);
    if (fd < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0xFFFFFFFF; }
    int64_t off = hi ? ((int64_t)*hi << 32) | (uint32_t)lo : lo;
    off_t r = lseek(fd, off, how == 0 ? SEEK_SET : how == 1 ? SEEK_CUR : SEEK_END);
    if (r < 0) { mnw_set_last_error(from_errno(errno)); return 0xFFFFFFFF; }
    if (hi) *hi = (int32_t)(r >> 32);
    return (DWORD)r;
}

static BOOL WINAPI SetFilePointerEx(HANDLE h, int64_t dist, int64_t *pos, DWORD how) {
    int fd = fd_of(h);
    if (fd < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (how > 2) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    off_t r = lseek(fd, dist, how == 0 ? SEEK_SET : how == 1 ? SEEK_CUR : SEEK_END);
    if (r < 0) { mnw_set_last_error(errno == EINVAL ? ERROR_NEGATIVE_SEEK : from_errno(errno)); return 0; }
    if (pos) *pos = r;
    return 1;
}

/* File mappings: the mapping object remembers the file; each view is an mmap of it. */
static HANDLE WINAPI CreateFileMappingW(HANDLE file, void *sa, DWORD protect, DWORD hi, DWORD lo, const WCHAR *name) {
    (void)sa; (void)name;
    int fd = fd_of(file); struct stat st;
    if (fd < 0 || fstat(fd, &st)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return NULL; }
    uint64_t size = ((uint64_t)hi << 32) | lo;
    if (!size) size = (uint64_t)st.st_size;
    if (!size) { mnw_set_last_error(1006); return NULL; }   /* ERROR_FILE_INVALID: Windows refuses to map an empty file */
    int dupfd = dup(fd);
    HANDLE h = mnw_handle_new(H_MAPPING, dupfd, size);
    if (h == INVALID_HANDLE) { close(dupfd); return NULL; }
    mnw_handle_get(h)->kind = H_MAPPING | (protect == 0x04 || protect == 0x40 ? 0x100 : 0);   /* PAGE_READWRITE / EXECUTE_READWRITE */
    return h;
}
static struct mnw_handle *mapping(HANDLE h) {
    struct mnw_handle *e = mnw_handle_get(h);
    return e && (e->kind & 0xFF) == H_MAPPING ? e : NULL;
}
static void *WINAPI MapViewOfFile(HANDLE m, DWORD access, DWORD hi, DWORD lo, size_t n) {
    struct mnw_handle *e = mapping(m);
    if (!e) { mnw_set_last_error(ERROR_INVALID_HANDLE); return NULL; }
    uint64_t off = ((uint64_t)hi << 32) | lo;
    if (!n) n = (size_t)(e->size - off);
    int writable = (access & 0x2) && (e->kind & 0x100);   /* FILE_MAP_WRITE */
    void *p = mmap(NULL, n, PROT_READ | (writable ? PROT_WRITE : 0), access & 0x1 ? MAP_PRIVATE : MAP_SHARED, e->fd, (off_t)off);   /* FILE_MAP_COPY */
    if (p == MAP_FAILED) { mnw_set_last_error(from_errno(errno)); return NULL; }
    return p;
}
static BOOL WINAPI UnmapViewOfFile(const void *p) {
    /* Windows unmaps the whole view from its start address; the kernel finds its length, so ask for the largest one. */
    if (!p) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    FILE *f = fopen("/proc/self/maps", "r"); char line[512]; unsigned long a, b; int ok = 0;
    while (f && fgets(line, sizeof line, f))
        if (sscanf(line, "%lx-%lx", &a, &b) == 2 && a == (unsigned long)p) { munmap((void *)a, b - a); ok = 1; break; }
    if (f) fclose(f);
    if (!ok) mnw_set_last_error(ERROR_INVALID_PARAMETER);
    return ok;
}

/* ---------- strings, start-up info, environment, current folder ---------- */

/* Ordinal comparison for now; Windows orders these by the user's locale through CompareStringW. */
static int sign(int v) { return v < 0 ? -1 : v > 0; }
static WCHAR lw(WCHAR c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
static int WINAPI lstrcmpW(const WCHAR *a, const WCHAR *b) { if (!a || !b) return a ? 1 : b ? -1 : 0; while (*a && *a == *b) { a++; b++; } return sign((int)*a - (int)*b); }
static int WINAPI lstrcmpiW(const WCHAR *a, const WCHAR *b) { if (!a || !b) return a ? 1 : b ? -1 : 0; while (*a && lw(*a) == lw(*b)) { a++; b++; } return sign((int)lw(*a) - (int)lw(*b)); }
static int WINAPI lstrlenW(const WCHAR *s) { return s ? (int)mnw_wcslen(s) : 0; }
static WCHAR *WINAPI lstrcpyW(WCHAR *a, const WCHAR *b) { memmove(a, b, (mnw_wcslen(b) + 1) * 2); return a; }
static int WINAPI lstrcmpA(const char *a, const char *b) { return sign(strcmp(a ? a : "", b ? b : "")); }
static int WINAPI lstrcmpiA(const char *a, const char *b) { return sign(strcasecmp(a ? a : "", b ? b : "")); }
static int WINAPI lstrlenA(const char *s) { return s ? (int)strlen(s) : 0; }

static void startup_info(uint8_t *si) {
    memset(si, 0, 104); *(DWORD *)si = 104;
    *(DWORD *)(si + 60) = 0x100;                         /* STARTF_USESTDHANDLES */
    *(HANDLE *)(si + 80) = (HANDLE)4; *(HANDLE *)(si + 88) = (HANDLE)8; *(HANDLE *)(si + 96) = (HANDLE)12;
}
static void WINAPI GetStartupInfoW(void *si) { startup_info(si); }
static void WINAPI GetStartupInfoA(void *si) { startup_info(si); }

static char *cmdline_a;
static char *WINAPI GetCommandLineA(void) { if (!cmdline_a) cmdline_a = mnw_w_to_utf8(GetCommandLineW(), -1, NULL); return cmdline_a; }

static void *WINAPI DelayLoadFailureHook(const char *dll, const char *proc) { (void)dll; (void)proc; mnw_set_last_error(ERROR_PROC_NOT_FOUND); return NULL; }

static DWORD WINAPI GetEnvironmentVariableW(const WCHAR *name, WCHAR *buf, DWORD size) {
    char *n = mnw_w_to_utf8(name, -1, NULL); const char *v = getenv(n); free(n);
    if (!v) { mnw_set_last_error(203); return 0; }   /* ERROR_ENVVAR_NOT_FOUND */
    size_t len; WCHAR *w = mnw_utf8_to_w(v, -1, &len);
    if (!buf || size <= len) { free(w); return (DWORD)len + 1; }
    memcpy(buf, w, (len + 1) * 2); free(w); return (DWORD)len;
}
static BOOL WINAPI SetEnvironmentVariableW(const WCHAR *name, const WCHAR *value) {
    char *n = mnw_w_to_utf8(name, -1, NULL); int r;
    if (value) { char *v = mnw_w_to_utf8(value, -1, NULL); r = setenv(n, v, 1); free(v); } else r = unsetenv(n);
    free(n); return r == 0;
}
static DWORD WINAPI GetCurrentDirectoryW(DWORD size, WCHAR *buf) {
    char *cwd = getcwd(NULL, 0), *z; size_t len;
    if (!cwd || asprintf(&z, "Z:%s", cwd) < 0) { free(cwd); return 0; }
    for (char *p = z; *p; p++) if (*p == '/') *p = '\\';
    WCHAR *w = mnw_utf8_to_w(z, -1, &len); free(z); free(cwd);
    if (!buf || size <= len) { free(w); return (DWORD)len + 1; }
    memcpy(buf, w, (len + 1) * 2); free(w); return (DWORD)len;
}
static BOOL WINAPI SetCurrentDirectoryW(const WCHAR *dir) {
    char *p = mnw_unix_path(dir); int r = p ? chdir(p) : -1; free(p);
    if (r) mnw_set_last_error(ERROR_PATH_NOT_FOUND);
    return r == 0;
}

const struct mnw_dll mnw_kernel32 = { "kernel32.dll", (const struct mnw_export[]){
    EXPORT("GetLastError", GetLastError), EXPORT("SetLastError", SetLastError),
    EXPORT("GetCurrentProcessId", GetCurrentProcessId), EXPORT("GetCurrentThreadId", GetCurrentThreadId), EXPORT("GetCurrentProcess", GetCurrentProcess),
    EXPORT("ExitProcess", ExitProcess), EXPORT("GetTickCount", GetTickCount), EXPORT("GetTickCount64", GetTickCount64), EXPORT("Sleep", Sleep),
    EXPORT("QueryPerformanceCounter", QueryPerformanceCounter), EXPORT("QueryPerformanceFrequency", QueryPerformanceFrequency),
    EXPORT("GetCommandLineW", GetCommandLineW), EXPORT("GetComputerNameW", GetComputerNameW),
    EXPORT("GetModuleHandleW", GetModuleHandleW), EXPORT("GetModuleHandleA", GetModuleHandleA), EXPORT("LoadLibraryW", LoadLibraryW), EXPORT("LoadLibraryA", LoadLibraryA),
    EXPORT("FreeLibrary", FreeLibrary), EXPORT("GetProcAddress", GetProcAddress), EXPORT("GetModuleFileNameW", GetModuleFileNameW), EXPORT("GetModuleFileNameA", GetModuleFileNameA),
    EXPORT("LoadLibraryExW", LoadLibraryExW), EXPORT("LoadLibraryExA", LoadLibraryExA),
    EXPORT("ResolveDelayLoadedAPI", ResolveDelayLoadedAPI),
    EXPORT("GetProcessHeap", GetProcessHeap), EXPORT("HeapAlloc", HeapAlloc), EXPORT("HeapReAlloc", HeapReAlloc), EXPORT("HeapFree", HeapFree), EXPORT("HeapSize", HeapSize),
    EXPORT("LocalAlloc", LocalAlloc), EXPORT("LocalFree", LocalFree),
    EXPORT("GetACP", GetACP), EXPORT("GetOEMCP", GetOEMCP), EXPORT("IsBadStringPtrW", IsBadStringPtrW), EXPORT("IsBadStringPtrA", IsBadStringPtrA),
    EXPORT("MultiByteToWideChar", MultiByteToWideChar), EXPORT("WideCharToMultiByte", WideCharToMultiByte),
    EXPORT("GetStdHandle", GetStdHandle), EXPORT("WriteFile", WriteFile), EXPORT("ReadFile", ReadFile),
    EXPORT("WriteConsoleW", WriteConsoleW), EXPORT("WriteConsoleA", WriteConsoleA), EXPORT("GetConsoleMode", GetConsoleMode), EXPORT("SetConsoleMode", SetConsoleMode),
    EXPORT("GetFileType", GetFileType), EXPORT("CreateFileW", CreateFileW), EXPORT("CreateFileA", CreateFileA), EXPORT("CloseHandle", CloseHandle),
    EXPORT("GetFileSize", GetFileSize), EXPORT("GetFileSizeEx", GetFileSizeEx), EXPORT("SetFilePointer", SetFilePointer), EXPORT("SetFilePointerEx", SetFilePointerEx),
    EXPORT("CreateFileMappingW", CreateFileMappingW), EXPORT("MapViewOfFile", MapViewOfFile), EXPORT("UnmapViewOfFile", UnmapViewOfFile),
    EXPORT("lstrcmpW", lstrcmpW), EXPORT("lstrcmpiW", lstrcmpiW), EXPORT("lstrlenW", lstrlenW), EXPORT("lstrcpyW", lstrcpyW),
    EXPORT("lstrcmpA", lstrcmpA), EXPORT("lstrcmpiA", lstrcmpiA), EXPORT("lstrlenA", lstrlenA),
    EXPORT("GetStartupInfoW", GetStartupInfoW), EXPORT("GetStartupInfoA", GetStartupInfoA), EXPORT("GetCommandLineA", GetCommandLineA),
    EXPORT("DelayLoadFailureHook", DelayLoadFailureHook),
    EXPORT("GetEnvironmentVariableW", GetEnvironmentVariableW), EXPORT("SetEnvironmentVariableW", SetEnvironmentVariableW),
    EXPORT("GetCurrentDirectoryW", GetCurrentDirectoryW), EXPORT("SetCurrentDirectoryW", SetCurrentDirectoryW),
    { NULL, NULL } }, (const struct mnw_export *const[]){ mnw_k32_files, mnw_k32_system, mnw_k32_thread, mnw_k32_io, mnw_k32_except, NULL } };
