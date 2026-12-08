/* kernel32 on Mercury, files and folders: create and delete, attributes, listing, full paths, temporary files, times. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "mnw.h"

#define ATTR_READONLY 0x1
#define ATTR_HIDDEN 0x2
#define ATTR_DIRECTORY 0x10
#define ATTR_NORMAL 0x80
#define INVALID_ATTRIBUTES 0xFFFFFFFFu

static DWORD err_of(int e) {
    switch (e) {
    case ENOENT: return ERROR_FILE_NOT_FOUND;
    case ENOTDIR: return ERROR_PATH_NOT_FOUND;
    case EACCES: case EPERM: case EROFS: return ERROR_ACCESS_DENIED;
    case EEXIST: return ERROR_ALREADY_EXISTS;
    case ENOTEMPTY: return 145;   /* ERROR_DIR_NOT_EMPTY */
    default: return ERROR_INVALID_PARAMETER;
    }
}
static int fail(int e) { mnw_set_last_error(err_of(e)); return 0; }

/* ---------- times: Windows counts 100 ns steps from 1601-01-01 ---------- */

#define EPOCH_DIFF 116444736000000000ULL
static uint64_t ft_from_ts(struct timespec t) { return (uint64_t)t.tv_sec * 10000000ULL + (uint64_t)t.tv_nsec / 100 + EPOCH_DIFF; }
static struct timespec ts_from_ft(uint64_t f) { f -= EPOCH_DIFF; return (struct timespec){ (time_t)(f / 10000000ULL), (long)(f % 10000000ULL) * 100 }; }
static void put_ft(void *p, uint64_t f) { memcpy(p, &f, 8); }
#ifdef MNW_SELFTEST
int mnw_wild_test(const WCHAR *p, const WCHAR *s);
#endif
static uint64_t get_ft(const void *p) { uint64_t f; memcpy(&f, p, 8); return f; }

static void WINAPI GetSystemTimeAsFileTime(void *ft) { struct timespec t; clock_gettime(CLOCK_REALTIME, &t); put_ft(ft, ft_from_ts(t)); }

/* DOS dates and times carry no time zone; they convert as written. */
static BOOL WINAPI DosDateTimeToFileTime(uint16_t date, uint16_t tm, void *ft) {
    struct tm b = { .tm_year = (date >> 9) + 80, .tm_mon = ((date >> 5) & 15) - 1, .tm_mday = date & 31,
                    .tm_hour = tm >> 11, .tm_min = (tm >> 5) & 63, .tm_sec = (tm & 31) * 2 };
    if (b.tm_mon < 0 || b.tm_mon > 11 || !b.tm_mday || b.tm_hour > 23 || b.tm_min > 59 || b.tm_sec > 59) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    put_ft(ft, ft_from_ts((struct timespec){ timegm(&b), 0 })); return 1;
}
static BOOL WINAPI FileTimeToDosDateTime(const void *ft, uint16_t *date, uint16_t *tm) {
    struct timespec t = ts_from_ft(get_ft(ft)); struct tm b;
    if (!gmtime_r(&t.tv_sec, &b) || b.tm_year < 80 || b.tm_year > 207) { mnw_set_last_error(ERROR_INVALID_PARAMETER); return 0; }
    *date = (uint16_t)(((b.tm_year - 80) << 9) | ((b.tm_mon + 1) << 5) | b.tm_mday);
    *tm = (uint16_t)((b.tm_hour << 11) | (b.tm_min << 5) | (b.tm_sec / 2));
    return 1;
}
static long offset_at(time_t t) { struct tm b; localtime_r(&t, &b); return b.tm_gmtoff; }
static BOOL WINAPI LocalFileTimeToFileTime(const void *local, void *utc) {
    uint64_t f = get_ft(local); put_ft(utc, f - (uint64_t)((int64_t)offset_at(ts_from_ft(f).tv_sec) * 10000000LL)); return 1;
}
static BOOL WINAPI FileTimeToLocalFileTime(const void *utc, void *local) {
    uint64_t f = get_ft(utc); put_ft(local, f + (uint64_t)((int64_t)offset_at(ts_from_ft(f).tv_sec) * 10000000LL)); return 1;
}
static BOOL WINAPI FileTimeToSystemTime(const void *ft, uint16_t *st) {
    uint64_t f = get_ft(ft); struct timespec t = ts_from_ft(f); struct tm b;
    if (!gmtime_r(&t.tv_sec, &b)) return 0;
    st[0] = (uint16_t)(b.tm_year + 1900); st[1] = (uint16_t)(b.tm_mon + 1); st[2] = (uint16_t)b.tm_wday; st[3] = (uint16_t)b.tm_mday;
    st[4] = (uint16_t)b.tm_hour; st[5] = (uint16_t)b.tm_min; st[6] = (uint16_t)b.tm_sec; st[7] = (uint16_t)(t.tv_nsec / 1000000);
    return 1;
}
static void WINAPI GetSystemTime(uint16_t *st) { uint8_t ft[8]; GetSystemTimeAsFileTime(ft); FileTimeToSystemTime(ft, st); }
static void WINAPI GetLocalTime(uint16_t *st) { uint8_t ft[8], lf[8]; GetSystemTimeAsFileTime(ft); FileTimeToLocalFileTime(ft, lf); FileTimeToSystemTime(lf, st); }

static int fd_of(HANDLE h) { struct mnw_handle *e = mnw_handle_get(h); return e && e->kind == H_FILE ? e->fd : -1; }
static BOOL WINAPI SetFileTime(HANDLE h, const void *create, const void *access, const void *write) {
    (void)create;   /* Mercury's files have no settable creation time */
    int fd = fd_of(h);
    if (fd < 0) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    struct timespec ts[2] = { { 0, UTIME_OMIT }, { 0, UTIME_OMIT } };
    if (access && get_ft(access)) ts[0] = ts_from_ft(get_ft(access));
    if (write && get_ft(write)) ts[1] = ts_from_ft(get_ft(write));
    return futimens(fd, ts) ? fail(errno) : 1;
}
static BOOL WINAPI GetFileTime(HANDLE h, void *create, void *access, void *write) {
    int fd = fd_of(h); struct stat st;
    if (fd < 0 || fstat(fd, &st)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (create) put_ft(create, ft_from_ts(st.st_mtim));
    if (access) put_ft(access, ft_from_ts(st.st_atim));
    if (write) put_ft(write, ft_from_ts(st.st_mtim));
    return 1;
}

/* ---------- attributes ---------- */

static DWORD attrs_of(const char *path, const struct stat *st) {
    const char *b = strrchr(path, '/'); b = b ? b + 1 : path;
    DWORD a = 0;
    if (S_ISDIR(st->st_mode)) a |= ATTR_DIRECTORY;
    if (!(st->st_mode & 0222)) a |= ATTR_READONLY;
    if (b[0] == '.' && strcmp(b, ".") && strcmp(b, "..")) a |= ATTR_HIDDEN;   /* dot files are Mercury's hidden files */
    return a ? a : ATTR_NORMAL;
}
static DWORD WINAPI GetFileAttributesW(const WCHAR *name) {
    char *p = mnw_unix_path(name); struct stat st;
    if (!p) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return INVALID_ATTRIBUTES; }
    if (stat(p, &st)) { fail(errno); free(p); return INVALID_ATTRIBUTES; }
    DWORD a = attrs_of(p, &st); free(p); return a;
}
static DWORD WINAPI GetFileAttributesA(const char *name) { WCHAR *w = mnw_utf8_to_w(name, -1, NULL); DWORD a = GetFileAttributesW(w); free(w); return a; }
static BOOL WINAPI SetFileAttributesW(const WCHAR *name, DWORD a) {
    char *p = mnw_unix_path(name); struct stat st;
    if (!p || stat(p, &st)) { free(p); return fail(p ? errno : ENOENT); }
    mode_t m = a & ATTR_READONLY ? st.st_mode & ~0222 : st.st_mode | 0200;
    int r = chmod(p, m); free(p); return r ? fail(errno) : 1;
}

static BOOL WINAPI GetFileInformationByHandle(HANDLE h, uint8_t *info) {
    int fd = fd_of(h); struct stat st;
    if (fd < 0 || fstat(fd, &st)) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    memset(info, 0, 52);
    *(DWORD *)info = attrs_of("", &st);
    put_ft(info + 4, ft_from_ts(st.st_mtim)); put_ft(info + 12, ft_from_ts(st.st_atim)); put_ft(info + 20, ft_from_ts(st.st_mtim));
    *(DWORD *)(info + 28) = (DWORD)st.st_dev;
    *(DWORD *)(info + 32) = (DWORD)((uint64_t)st.st_size >> 32); *(DWORD *)(info + 36) = (DWORD)st.st_size;
    *(DWORD *)(info + 40) = (DWORD)st.st_nlink;
    *(DWORD *)(info + 44) = (DWORD)((uint64_t)st.st_ino >> 32); *(DWORD *)(info + 48) = (DWORD)st.st_ino;
    return 1;
}

/* ---------- create, delete, move ---------- */

static BOOL WINAPI CreateDirectoryW(const WCHAR *name, void *sa) {
    (void)sa; char *p = mnw_unix_path(name);
    if (!p) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return 0; }
    int r = mkdir(p, 0755), e = errno; free(p);
    return r ? fail(e == ENOENT ? ENOTDIR : e) : 1;
}
static BOOL WINAPI CreateDirectoryA(const char *name, void *sa) { WCHAR *w = mnw_utf8_to_w(name, -1, NULL); BOOL r = CreateDirectoryW(w, sa); free(w); return r; }
static BOOL WINAPI RemoveDirectoryW(const WCHAR *name) { char *p = mnw_unix_path(name); int r = p ? rmdir(p) : -1, e = p ? errno : ENOENT; free(p); return r ? fail(e) : 1; }
static BOOL WINAPI DeleteFileW(const WCHAR *name) {
    char *p = mnw_unix_path(name); struct stat st;
    if (!p) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return 0; }
    if (!stat(p, &st) && S_ISDIR(st.st_mode)) { free(p); mnw_set_last_error(ERROR_ACCESS_DENIED); return 0; }   /* as on Windows */
    int r = unlink(p), e = errno; free(p); return r ? fail(e) : 1;
}
static BOOL WINAPI DeleteFileA(const char *name) { WCHAR *w = mnw_utf8_to_w(name, -1, NULL); BOOL r = DeleteFileW(w); free(w); return r; }
static BOOL WINAPI MoveFileExW(const WCHAR *from, const WCHAR *to, DWORD flags) {
    char *a = mnw_unix_path(from), *b = to ? mnw_unix_path(to) : NULL; struct stat st; int r;
    if (!a || (to && !b)) { free(a); free(b); mnw_set_last_error(ERROR_PATH_NOT_FOUND); return 0; }
    if (!to) r = unlink(a);
    else if (!(flags & 1) && !stat(b, &st)) { free(a); free(b); mnw_set_last_error(ERROR_ALREADY_EXISTS); return 0; }   /* MOVEFILE_REPLACE_EXISTING */
    else r = rename(a, b);
    int e = errno; free(a); free(b); return r ? fail(e) : 1;
}
static BOOL WINAPI MoveFileW(const WCHAR *from, const WCHAR *to) { return MoveFileExW(from, to, 0); }

/* ---------- listing: FindFirstFile ---------- */

struct finder { DIR *dir; char *folder; WCHAR *pattern; };

static WCHAR fold(WCHAR c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
static int glob_w(const WCHAR *p, const WCHAR *s, size_t pn) {
    for (size_t i = 0; i < pn; i++, s++) {
        if (p[i] == '*') { for (; ; s++) { if (glob_w(p + i + 1, s, pn - i - 1)) return 1; if (!*s) return 0; } }
        if (!*s || (p[i] != '?' && fold(p[i]) != fold(*s))) return 0;
    }
    return !*s;
}
/* Windows wildcards: * and ?, ignoring case. "*.*" matches every name, and "x.*" also matches "x" with no dot. */
static int wild(const WCHAR *p, const WCHAR *s) {
    size_t pn = mnw_wcslen(p);
    if (glob_w(p, s, pn)) return 1;
    int dotless = 1; for (const WCHAR *q = s; *q; q++) if (*q == '.') dotless = 0;
    return dotless && pn >= 2 && p[pn - 2] == '.' && p[pn - 1] == '*' && glob_w(p, s, pn - 2);
}

static int fill_find(struct finder *f, uint8_t *data) {
    struct dirent *e;
    while ((e = readdir(f->dir))) {
        WCHAR *name = mnw_utf8_to_w(e->d_name, -1, NULL);
        if (!wild(f->pattern, name)) { free(name); continue; }
        char *full; struct stat st;
        if (asprintf(&full, "%s/%s", f->folder, e->d_name) < 0 || stat(full, &st)) { if (full) free(full); free(name); continue; }
        memset(data, 0, 592);
        *(DWORD *)data = attrs_of(full, &st); free(full);
        put_ft(data + 4, ft_from_ts(st.st_mtim)); put_ft(data + 12, ft_from_ts(st.st_atim)); put_ft(data + 20, ft_from_ts(st.st_mtim));
        *(DWORD *)(data + 28) = (DWORD)((uint64_t)st.st_size >> 32); *(DWORD *)(data + 32) = (DWORD)st.st_size;
        size_t n = mnw_wcslen(name); if (n > 259) n = 259;
        memcpy(data + 44, name, n * 2); free(name);
        return 1;
    }
    return 0;
}

static HANDLE WINAPI FindFirstFileW(const WCHAR *spec, uint8_t *data) {
    char *p = mnw_unix_path(spec);
    if (!p) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return INVALID_HANDLE; }
    char *slash = strrchr(p, '/'); struct finder *f = calloc(1, sizeof *f);
    f->folder = strdup(slash ? (slash == p ? "/" : (*slash = 0, p)) : ".");
    f->pattern = mnw_utf8_to_w(slash ? slash + 1 : p, -1, NULL); free(p);
    f->dir = opendir(f->folder);
    if (!f->dir) { int e = errno; free(f->folder); free(f->pattern); free(f); mnw_set_last_error(e == ENOENT ? ERROR_PATH_NOT_FOUND : err_of(e)); return INVALID_HANDLE; }
    if (!fill_find(f, data)) { closedir(f->dir); free(f->folder); free(f->pattern); free(f); mnw_set_last_error(ERROR_FILE_NOT_FOUND); return INVALID_HANDLE; }
    HANDLE h = mnw_handle_new(H_FIND, -1, 0);
    mnw_handle_get(h)->data = f;
    return h;
}
static BOOL WINAPI FindNextFileW(HANDLE h, uint8_t *data) {
    struct mnw_handle *e = mnw_handle_get(h);
    if (!e || e->kind != H_FIND) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    if (!fill_find(e->data, data)) { mnw_set_last_error(18); return 0; }   /* ERROR_NO_MORE_FILES */
    return 1;
}
static BOOL WINAPI FindClose(HANDLE h) {
    struct mnw_handle *e = mnw_handle_get(h);
    if (!e || e->kind != H_FIND) { mnw_set_last_error(ERROR_INVALID_HANDLE); return 0; }
    struct finder *f = e->data; closedir(f->dir); free(f->folder); free(f->pattern); free(f);
    e->data = NULL; mnw_handle_close(h); return 1;
}

/* ---------- full paths and temporary files ---------- */

/* Windows rules: relative names join the current folder; . and .. collapse; the result keeps its drive letter. */
static char *full_path(const char *in) {
    char *s = strdup(in), *out;
    for (char *p = s; *p; p++) if (*p == '/') *p = '\\';
    char drive[3] = "Z:"; const char *rest;
    if (((s[0] | 32) >= 'a' && (s[0] | 32) <= 'z') && s[1] == ':') { drive[0] = (char)(s[0] & ~32); rest = s + 2; }
    else rest = s;
    char *joined;
    if (rest[0] == '\\') joined = strdup(rest);
    else {
        char *cwd = getcwd(NULL, 0);
        for (char *p = cwd; p && *p; p++) if (*p == '/') *p = '\\';
        if (asprintf(&joined, "%s\\%s", cwd ? cwd : "", rest) < 0) joined = NULL;
        free(cwd);
    }
    free(s);
    if (!joined) return NULL;
    char **parts = calloc(strlen(joined) + 1, sizeof *parts); int n = 0;
    int trailing = joined[0] && joined[strlen(joined) - 1] == '\\';
    char *save = NULL;
    for (char *t = strtok_r(joined, "\\", &save); t; t = strtok_r(NULL, "\\", &save)) {
        if (!strcmp(t, ".")) continue;
        if (!strcmp(t, "..")) { if (n) n--; continue; }
        parts[n++] = t;
    }
    size_t len = 3 + strlen(in) + 4096; out = malloc(len); snprintf(out, len, "%s", drive);
    for (int i = 0; i < n; i++) { strcat(out, "\\"); strcat(out, parts[i]); }
    if (!n || trailing) strcat(out, "\\");
    free(parts); free(joined);
    return out;
}
static DWORD WINAPI GetFullPathNameW(const WCHAR *name, DWORD size, WCHAR *buf, WCHAR **filepart) {
    char *u = mnw_w_to_utf8(name, -1, NULL), *f = full_path(u); free(u);
    if (!f) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return 0; }
    size_t n; WCHAR *w = mnw_utf8_to_w(f, -1, &n); free(f);
    if (!buf || size <= n) { free(w); return (DWORD)n + 1; }
    memcpy(buf, w, (n + 1) * 2); free(w);
    if (filepart) { WCHAR *last = NULL; for (WCHAR *p = buf; *p; p++) if (*p == '\\') last = p; *filepart = last && last[1] ? last + 1 : NULL; }
    return (DWORD)n;
}
static DWORD WINAPI GetFullPathNameA(const char *name, DWORD size, char *buf, char **filepart) {
    char *f = full_path(name);
    if (!f) { mnw_set_last_error(ERROR_PATH_NOT_FOUND); return 0; }
    size_t n = strlen(f);
    if (!buf || size <= n) { free(f); return (DWORD)n + 1; }
    memcpy(buf, f, n + 1); free(f);
    if (filepart) { char *last = strrchr(buf, '\\'); *filepart = last && last[1] ? last + 1 : NULL; }
    return (DWORD)n;
}

static char *temp_dir(void) {
    const char *t = getenv("TMP"); if (!t || !*t) t = getenv("TEMP"); if (!t || !*t) t = getenv("TMPDIR"); if (!t || !*t) t = "/tmp";
    char *w = mnw_windows_path(t), *r;
    if (asprintf(&r, "%s%s", w, w[strlen(w) - 1] == '\\' ? "" : "\\") < 0) r = NULL;
    free(w); return r;
}
static DWORD WINAPI GetTempPathA(DWORD size, char *buf) {
    char *t = temp_dir(); size_t n = strlen(t);
    if (!buf || size <= n) { free(t); return (DWORD)n + 1; }
    memcpy(buf, t, n + 1); free(t); return (DWORD)n;
}
static DWORD WINAPI GetTempPathW(DWORD size, WCHAR *buf) {
    char *t = temp_dir(); size_t n; WCHAR *w = mnw_utf8_to_w(t, -1, &n); free(t);
    if (!buf || size <= n) { free(w); return (DWORD)n + 1; }
    memcpy(buf, w, (n + 1) * 2); free(w); return (DWORD)n;
}
/* With unique 0, Windows picks a number and creates the empty file so nobody else takes the name. */
static unsigned WINAPI GetTempFileNameA(const char *dir, const char *prefix, unsigned unique, char *out) {
    char pre[4] = ""; snprintf(pre, sizeof pre, "%s", prefix ? prefix : "");
    unsigned start = unique ? unique : ((unsigned)getpid() ^ (unsigned)time(NULL)) & 0xFFFF;
    for (unsigned i = 0; i < 0x10000; i++) {
        unsigned n = (start + i) & 0xFFFF; if (!n) continue;
        snprintf(out, 260, "%s%s%s%X.tmp", dir, dir[0] && dir[strlen(dir) - 1] != '\\' ? "\\" : "", pre, n);
        if (unique) return n;
        char *p = mnw_unix_path_a(out);
        int fd = p ? open(p, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0644) : -1; int e = errno; free(p);
        if (fd >= 0) { close(fd); return n; }
        if (e != EEXIST) { fail(e); return 0; }
    }
    mnw_set_last_error(80); return 0;
}
static unsigned WINAPI GetTempFileNameW(const WCHAR *dir, const WCHAR *prefix, unsigned unique, WCHAR *out) {
    char *d = mnw_w_to_utf8(dir, -1, NULL), *p = prefix ? mnw_w_to_utf8(prefix, -1, NULL) : NULL, o[260];
    unsigned r = GetTempFileNameA(d, p, unique, o); free(d); free(p);
    if (r) { size_t n; WCHAR *w = mnw_utf8_to_w(o, -1, &n); memcpy(out, w, (n + 1) * 2); free(w); }
    return r;
}

const struct mnw_export mnw_k32_files[] = {
    EXPORT("GetSystemTimeAsFileTime", GetSystemTimeAsFileTime), EXPORT("GetSystemTime", GetSystemTime), EXPORT("GetLocalTime", GetLocalTime),
    EXPORT("DosDateTimeToFileTime", DosDateTimeToFileTime), EXPORT("FileTimeToDosDateTime", FileTimeToDosDateTime),
    EXPORT("LocalFileTimeToFileTime", LocalFileTimeToFileTime), EXPORT("FileTimeToLocalFileTime", FileTimeToLocalFileTime),
    EXPORT("FileTimeToSystemTime", FileTimeToSystemTime), EXPORT("SetFileTime", SetFileTime), EXPORT("GetFileTime", GetFileTime),
    EXPORT("GetFileAttributesW", GetFileAttributesW), EXPORT("GetFileAttributesA", GetFileAttributesA), EXPORT("SetFileAttributesW", SetFileAttributesW),
    EXPORT("GetFileInformationByHandle", GetFileInformationByHandle),
    EXPORT("CreateDirectoryW", CreateDirectoryW), EXPORT("CreateDirectoryA", CreateDirectoryA), EXPORT("RemoveDirectoryW", RemoveDirectoryW),
    EXPORT("DeleteFileW", DeleteFileW), EXPORT("DeleteFileA", DeleteFileA), EXPORT("MoveFileW", MoveFileW), EXPORT("MoveFileExW", MoveFileExW),
    EXPORT("FindFirstFileW", FindFirstFileW), EXPORT("FindNextFileW", FindNextFileW), EXPORT("FindClose", FindClose),
    EXPORT("GetFullPathNameW", GetFullPathNameW), EXPORT("GetFullPathNameA", GetFullPathNameA),
    EXPORT("GetTempPathA", GetTempPathA), EXPORT("GetTempPathW", GetTempPathW), EXPORT("GetTempFileNameA", GetTempFileNameA), EXPORT("GetTempFileNameW", GetTempFileNameW),
    { NULL, NULL } };

#ifdef MNW_SELFTEST
int mnw_wild_test(const WCHAR *p, const WCHAR *s) { return wild(p, s); }
#endif
