/* ucrtbase.dll on Mercury (also answers msvcrt, vcruntime140 and the api-ms-win-crt-* sets): program start-up,
   exit, memory, strings in both widths, and printf. */
#define _GNU_SOURCE
#include <ctype.h>
#include <signal.h>
#include <stdio.h>
#include <time.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
#include "mnw.h"
#include "seh.h"

extern char **environ;

/* ---------- start-up and exit ---------- */

static int argc_; static WCHAR **wargv; static char **nargv; static WCHAR **wenv; static char **nenv;
static int WINAPI configure_wide_argv(int mode) {
    (void)mode; argc_ = mnw_argc; wargv = calloc((size_t)argc_ + 1, sizeof *wargv);
    for (int i = 0; i < argc_; i++) wargv[i] = mnw_utf8_to_w(mnw_argv[i], -1, NULL);
    return 0;
}
static int WINAPI configure_narrow_argv(int mode) { (void)mode; argc_ = mnw_argc; nargv = mnw_argv; return 0; }
static int *WINAPI p_argc(void) { return &argc_; }
static WCHAR ***WINAPI p_wargv(void) { return &wargv; }
static char ***WINAPI p_argv(void) { return &nargv; }
static int WINAPI initialize_wide_environment(void) {
    int n = 0; while (environ[n]) n++;
    wenv = calloc((size_t)n + 1, sizeof *wenv);
    for (int i = 0; i < n; i++) wenv[i] = mnw_utf8_to_w(environ[i], -1, NULL);
    return 0;
}
static int WINAPI initialize_narrow_environment(void) { nenv = environ; return 0; }
static WCHAR **WINAPI get_initial_wide_environment(void) { if (!wenv) initialize_wide_environment(); return wenv; }
static char **WINAPI get_initial_narrow_environment(void) { return environ; }
static void WINAPI set_app_type(int t) { (void)t; }
static int WINAPI set_fmode(int m) { (void)m; return 0; }
static int commode; static int *WINAPI p_commode(void) { return &commode; }
static int WINAPI set_new_mode(int m) { (void)m; return 0; }
static void WINAPI setusermatherr(void *f) { (void)f; }
static int *WINAPI errno_(void) { return &mnw_errno; }

typedef void (WINAPI *vfn)(void);
typedef int (WINAPI *ifn)(void);
static vfn atexits[64]; static int natexit;
static int WINAPI crt_atexit(vfn f) { if (natexit == 64) return -1; atexits[natexit++] = f; return 0; }
static int WINAPI register_onexit(void *table, vfn f) { (void)table; return crt_atexit(f); }
static int WINAPI initialize_onexit_table(void *table) { (void)table; return 0; }
static void run_atexit(void) { while (natexit) atexits[--natexit](); }
static int WINAPI execute_onexit_table(void *table) { (void)table; run_atexit(); return 0; }
static void WINAPI initterm(vfn *a, vfn *b) { for (; a < b; a++) if (*a) (*a)(); }
static int WINAPI initterm_e(ifn *a, ifn *b) { for (; a < b; a++) if (*a) { int r = (*a)(); if (r) return r; } return 0; }
static void WINAPI c_exit(int code) { run_atexit(); mnw_detach_all(); fflush(NULL); _exit(code); }
static void WINAPI c__exit(int code) { mnw_detach_all(); fflush(NULL); _exit(code); }
static void WINAPI c_cexit(void) { run_atexit(); fflush(NULL); }

/* ---------- memory and 8-bit strings: Mercury's own C library, called the Windows way ---------- */

static void *WINAPI c_malloc(size_t n) { return malloc(n); }
static void *WINAPI c_calloc(size_t a, size_t b) { return calloc(a, b); }
static void *WINAPI c_realloc(void *p, size_t n) { return realloc(p, n); }
static void WINAPI c_free(void *p) { free(p); }
static int WINAPI c_memcmp(const void *a, const void *b, size_t n) { return memcmp(a, b, n); }
static void *WINAPI c_memmove(void *a, const void *b, size_t n) { return memmove(a, b, n); }
static void *WINAPI c_memcpy(void *a, const void *b, size_t n) { return memmove(a, b, n); }
static void *WINAPI c_memset(void *a, int c, size_t n) { return memset(a, c, n); }
static void *WINAPI c_memchr(const void *a, int c, size_t n) { return memchr(a, c, n); }
static int WINAPI c_memicmp(const void *a, const void *b, size_t n) {
    const uint8_t *x = a, *y = b;
    for (size_t i = 0; i < n; i++) { int d = tolower(x[i]) - tolower(y[i]); if (d) return d; }
    return 0;
}
static size_t WINAPI c_strlen(const char *s) { return strlen(s); }
static size_t WINAPI c_strnlen(const char *s, size_t n) { return strnlen(s, n); }
static int WINAPI c_strcmp(const char *a, const char *b) { return strcmp(a, b); }
static int WINAPI c_strncmp(const char *a, const char *b, size_t n) { return strncmp(a, b, n); }
static int WINAPI c_stricmp(const char *a, const char *b) { return strcasecmp(a, b); }
static int WINAPI c_strnicmp(const char *a, const char *b, size_t n) { return strncasecmp(a, b, n); }
static char *WINAPI c_strchr(const char *s, int c) { return strchr(s, c); }
static char *WINAPI c_strrchr(const char *s, int c) { return strrchr(s, c); }
static char *WINAPI c_strstr(const char *a, const char *b) { return strstr(a, b); }
static size_t WINAPI c_strcspn(const char *a, const char *b) { return strcspn(a, b); }
static size_t WINAPI c_strspn(const char *a, const char *b) { return strspn(a, b); }
static char *WINAPI c_strcpy(char *a, const char *b) { return strcpy(a, b); }
static char *WINAPI c_strncpy(char *a, const char *b, size_t n) { return strncpy(a, b, n); }
static char *WINAPI c_strcat(char *a, const char *b) { return strcat(a, b); }
static char *WINAPI c_strdup(const char *s) { return s ? strdup(s) : NULL; }
static char *WINAPI c_getenv(const char *n) { return getenv(n); }
static int WINAPI c_toupper(int c) { return toupper(c); }
static int WINAPI c_tolower(int c) { return tolower(c); }
static int WINAPI c_isdigit(int c) { return isdigit(c); }
static int WINAPI c_isspace(int c) { return isspace(c); }
static int WINAPI c_isalpha(int c) { return isalpha(c); }
static int WINAPI c_isalnum(int c) { return isalnum(c); }
static int WINAPI c_atoi(const char *s) { return atoi(s); }
static int32_t WINAPI c_strtol(const char *s, char **e, int b) { return (int32_t)strtol(s, e, b); }      /* long is 32-bit on Windows */
static uint32_t WINAPI c_strtoul(const char *s, char **e, int b) { return (uint32_t)strtoul(s, e, b); }

/* ---------- 16-bit strings (Windows wchar_t is UTF-16, not Mercury's 32-bit wchar_t) ---------- */

static WCHAR wup(WCHAR c) { return c >= 'a' && c <= 'z' ? c - 32 : c >= 0xE0 && c <= 0xFE && c != 0xF7 ? c - 32 : c; }
static WCHAR wlo(WCHAR c) { return c >= 'A' && c <= 'Z' ? c + 32 : c >= 0xC0 && c <= 0xDE && c != 0xD7 ? c + 32 : c; }
static size_t WINAPI w_len(const WCHAR *s) { return mnw_wcslen(s); }
static size_t WINAPI w_nlen(const WCHAR *s, size_t n) { size_t i = 0; while (i < n && s[i]) i++; return i; }
static WCHAR *WINAPI w_cpy(WCHAR *a, const WCHAR *b) { WCHAR *r = a; while ((*a++ = *b++)) {} return r; }
static WCHAR *WINAPI w_ncpy(WCHAR *a, const WCHAR *b, size_t n) { size_t i = 0; for (; i < n && b[i]; i++) a[i] = b[i]; for (; i < n; i++) a[i] = 0; return a; }
static WCHAR *WINAPI w_cat(WCHAR *a, const WCHAR *b) { w_cpy(a + mnw_wcslen(a), b); return a; }
static int WINAPI w_cmp(const WCHAR *a, const WCHAR *b) { while (*a && *a == *b) { a++; b++; } return (int)*a - (int)*b; }
static int WINAPI w_ncmp(const WCHAR *a, const WCHAR *b, size_t n) { for (size_t i = 0; i < n; i++) { if (a[i] != b[i] || !a[i]) return (int)a[i] - (int)b[i]; } return 0; }
static int WINAPI w_icmp(const WCHAR *a, const WCHAR *b) { while (*a && wlo(*a) == wlo(*b)) { a++; b++; } return (int)wlo(*a) - (int)wlo(*b); }
static int WINAPI w_nicmp(const WCHAR *a, const WCHAR *b, size_t n) { for (size_t i = 0; i < n; i++) { WCHAR x = wlo(a[i]), y = wlo(b[i]); if (x != y || !x) return (int)x - (int)y; } return 0; }
static WCHAR *WINAPI w_chr(const WCHAR *s, WCHAR c) { for (;; s++) { if (*s == c) return (WCHAR *)s; if (!*s) return NULL; } }
static WCHAR *WINAPI w_rchr(const WCHAR *s, WCHAR c) { const WCHAR *r = NULL; for (;; s++) { if (*s == c) r = s; if (!*s) return (WCHAR *)r; } }
static WCHAR *WINAPI w_str(const WCHAR *h, const WCHAR *n) {
    size_t k = mnw_wcslen(n);
    for (; *h; h++) if (!w_ncmp(h, n, k)) return (WCHAR *)h;
    return k ? NULL : (WCHAR *)h;
}
static WCHAR *WINAPI w_upr(WCHAR *s) { for (WCHAR *p = s; *p; p++) *p = wup(*p); return s; }
static WCHAR *WINAPI w_lwr(WCHAR *s) { for (WCHAR *p = s; *p; p++) *p = wlo(*p); return s; }
static WCHAR *WINAPI w_dup(const WCHAR *s) { if (!s) return NULL; size_t n = (mnw_wcslen(s) + 1) * 2; WCHAR *d = malloc(n); memcpy(d, s, n); return d; }
static WCHAR WINAPI w_toupper(WCHAR c) { return wup(c); }
static WCHAR WINAPI w_tolower(WCHAR c) { return wlo(c); }
static int WINAPI w_isspace(WCHAR c) { return c == ' ' || (c >= 9 && c <= 13) || c == 0xA0 || c == 0x3000; }

/* ---------- stdio: the three standard streams ---------- */

/* The old msvcrt FILE is 48 bytes and programs index __iob_func()'s array directly, so the layout is kept; _file is the fd. */
struct wfile { void *ptr; int cnt, pad0; void *base; int flag, file, charbuf, bufsiz; void *tmpfname; };
static struct wfile streams[3] = { { .file = 0 }, { .file = 1 }, { .file = 2 } };
static struct wfile *WINAPI iob_func(unsigned i) { return i < 3 ? &streams[i] : NULL; }
static struct wfile *WINAPI old_iob_func(void) { return streams; }
static int put_bytes(struct wfile *f, const void *p, size_t n) {
    size_t o = 0;
    while (o < n) { ssize_t k = write(f->file, (const char *)p + o, n - o); if (k <= 0) return -1; o += (size_t)k; }
    return 0;
}
static size_t WINAPI c_fwrite(const void *p, size_t size, size_t n, struct wfile *f) { return size && n && !put_bytes(f, p, size * n) ? n : 0; }
static int WINAPI c_fputs(const char *s, struct wfile *f) { return put_bytes(f, s, strlen(s)) ? -1 : 0; }
static int WINAPI c_fputc(int c, struct wfile *f) { char b = (char)c; return put_bytes(f, &b, 1) ? -1 : (uint8_t)c; }
static int WINAPI c_puts(const char *s) { return put_bytes(&streams[1], s, strlen(s)) || put_bytes(&streams[1], "\n", 1) ? -1 : 0; }
static int WINAPI c_putchar(int c) { return c_fputc(c, &streams[1]); }
static int WINAPI c_fflush(struct wfile *f) { (void)f; return 0; }   /* writes go straight to the file */
static int WINAPI w_fputws(const WCHAR *s, struct wfile *f) { size_t n; char *u = mnw_w_to_utf8(s, -1, &n); int r = put_bytes(f, u, n); free(u); return r ? -1 : 0; }

/* Copies a formatted result into the caller's buffer with the C runtime's truncation rules:
   bit 1: standard snprintf (always terminated, returns the full length); bit 0: legacy _vsnprintf (not terminated, -1). */
static int deliver(uint64_t opts, int wide, void *buf, size_t count, void *res, size_t len) {
    size_t u = wide ? 2 : 1;
    if (!buf || !count) { free(res); return (int)len; }
    if (len < count) { memcpy(buf, res, (len + 1) * u); free(res); return (int)len; }
    if (opts & 2) { memcpy(buf, res, (count - 1) * u); memset((char *)buf + (count - 1) * u, 0, u); free(res); return (int)len; }
    if (opts & 1) { memcpy(buf, res, count * u); free(res); return len == count ? (int)len : -1; }
    memcpy(buf, res, (count - 1) * u); memset((char *)buf + (count - 1) * u, 0, u); free(res); return -1;
}
static int WINAPI common_vsprintf(uint64_t opts, char *buf, size_t count, const char *fmt, void *loc, char *ap) {
    (void)loc; void *r; size_t n; mnw_format(0, 0, opts, fmt, ap, &r, &n); return deliver(opts, 0, buf, count, r, n);
}
static int WINAPI common_vswprintf(uint64_t opts, WCHAR *buf, size_t count, const WCHAR *fmt, void *loc, char *ap) {
    (void)loc; void *r; size_t n; mnw_format(1, 1, opts, fmt, ap, &r, &n); return deliver(opts, 1, buf, count, r, n);
}
static int WINAPI common_vfprintf(uint64_t opts, struct wfile *f, const char *fmt, void *loc, char *ap) {
    (void)loc; void *r; size_t n; mnw_format(0, 0, opts, fmt, ap, &r, &n); int e = put_bytes(f, r, n); free(r); return e ? -1 : (int)n;
}
static int WINAPI old_vfprintf(struct wfile *f, const char *fmt, char *ap) { return common_vfprintf(0, f, fmt, NULL, ap); }
static int WINAPI old_fprintf(struct wfile *f, const char *fmt, ...) {
    __builtin_ms_va_list ap; __builtin_ms_va_start(ap, fmt); int r = common_vfprintf(0, f, fmt, NULL, (char *)ap); __builtin_ms_va_end(ap); return r;
}
static int WINAPI old_printf(const char *fmt, ...) {
    __builtin_ms_va_list ap; __builtin_ms_va_start(ap, fmt); int r = common_vfprintf(0, &streams[1], fmt, NULL, (char *)ap); __builtin_ms_va_end(ap); return r;
}
static int WINAPI common_vfwprintf(uint64_t opts, struct wfile *f, const WCHAR *fmt, void *loc, char *ap) {
    (void)loc; void *r; size_t n, b; mnw_format(1, 1, opts, fmt, ap, &r, &n);
    char *u = mnw_w_to_utf8(r, (long)n, &b); int e = put_bytes(f, u, b); free(u); free(r); return e ? -1 : (int)n;
}

/* ---------- run-time state the start-up code sets: environment pointers, handlers, time zone ---------- */

static char ***WINAPI p_environ(void) { if (!nenv) nenv = environ; return &nenv; }
static WCHAR ***WINAPI p_wenviron(void) { if (!wenv) initialize_wide_environment(); return &wenv; }
static int fmode; static int *WINAPI p_fmode(void) { return &fmode; }

static void *WINAPI aligned_malloc(size_t n, size_t align) {
    void *p;
    if (align & (align - 1)) { mnw_errno = 22; return NULL; }   /* EINVAL: not a power of two */
    if (align < sizeof(void *)) align = sizeof(void *);
    if (posix_memalign(&p, align, n ? n : 1)) { mnw_errno = 12; return NULL; }
    return p;
}
static void WINAPI aligned_free(void *p) { free(p); }

static vfn quick_exits[32]; static int nquick;
static int WINAPI crt_at_quick_exit(vfn f) { if (nquick == 32) return -1; quick_exits[nquick++] = f; return 0; }
static void WINAPI c_quick_exit(int code) { while (nquick) quick_exits[--nquick](); fflush(NULL); _exit(code); }

typedef void (WINAPI *ipfn)(const WCHAR *, const WCHAR *, const WCHAR *, unsigned, uintptr_t);
static ipfn invalid_parameter;
static ipfn WINAPI set_invalid_parameter_handler(ipfn f) { ipfn o = invalid_parameter; invalid_parameter = f; return o; }
static ipfn WINAPI get_invalid_parameter_handler(void) { return invalid_parameter; }
static void WINAPI invalid_parameter_noinfo(void) { if (invalid_parameter) invalid_parameter(NULL, NULL, NULL, 0, 0); }
static void WINAPI invalid_parameter_noinfo_noreturn(void) { invalid_parameter_noinfo(); fflush(NULL); _exit(0xC0000417); }   /* STATUS_INVALID_CRUNTIME_PARAMETER */

/* signal(): Windows numbers SIGINT 2, SIGILL 4, SIGFPE 8, SIGSEGV 11, SIGTERM 15, SIGBREAK 21, SIGABRT 22.
   Ctrl+C and termination reach the program's handler now; the crash signals come with exception handling. */
typedef void (WINAPI *sigfn)(int);
static sigfn handlers[23];
static int linux_signal(int s) { return s == 2 ? SIGINT : s == 15 ? SIGTERM : s == 21 ? SIGQUIT : 0; }
static void on_signal(int lsig) {
    int w = lsig == SIGINT ? 2 : lsig == SIGTERM ? 15 : 21;
    sigfn f = handlers[w];
    if ((uintptr_t)f > 1) { handlers[w] = NULL; f(w); }   /* Windows resets a handler to the default before calling it */
    else if (!f) { signal(lsig, SIG_DFL); raise(lsig); }
}
static sigfn WINAPI c_signal(int s, sigfn f) {
    if (s < 0 || s > 22 || s == 0) { mnw_errno = 22; return (sigfn)(intptr_t)-1; }   /* SIG_ERR */
    sigfn old = handlers[s]; handlers[s] = f;
    int l = linux_signal(s);
    if (l) signal(l, (uintptr_t)f == 1 ? SIG_IGN : on_signal);
    return old;
}
static int WINAPI c_raise(int s) {
    if (s < 0 || s > 22) return -1;
    sigfn f = handlers[s];
    if ((uintptr_t)f == 1) return 0;
    if (f) { handlers[s] = NULL; f(s); return 0; }
    fflush(NULL); _exit(3);
}

/* Windows' abort(): SIGABRT's handler runs, and if it returns the program ends with 3 */
void WINAPI mnw_abort(void) { c_raise(22); fflush(NULL); _exit(3); }
static void WINAPI c_abort(void) { mnw_abort(); }

/* Time zone: Windows keeps _timezone in seconds west of UTC as a 32-bit long, as Mercury does in seconds. */
static int32_t tz_seconds; static int tz_daylight; static char *tz_names[2] = { "UTC", "UTC" };
static void WINAPI c_tzset(void) {
    tzset();
    tz_seconds = (int32_t)timezone; tz_daylight = daylight; tz_names[0] = tzname[0]; tz_names[1] = tzname[1];
}
static int32_t *WINAPI p_timezone(void) { return &tz_seconds; }
static int *WINAPI p_daylight(void) { return &tz_daylight; }
static char **WINAPI p_tzname(void) { return tz_names; }

const struct mnw_dll mnw_ucrtbase = { "ucrtbase.dll", (const struct mnw_export[]){
    EXPORT("_configure_wide_argv", configure_wide_argv), EXPORT("_configure_narrow_argv", configure_narrow_argv),
    EXPORT("__p___argc", p_argc), EXPORT("__p___wargv", p_wargv), EXPORT("__p___argv", p_argv),
    EXPORT("_initialize_wide_environment", initialize_wide_environment), EXPORT("_initialize_narrow_environment", initialize_narrow_environment),
    EXPORT("_get_initial_wide_environment", get_initial_wide_environment), EXPORT("_get_initial_narrow_environment", get_initial_narrow_environment),
    EXPORT("_set_app_type", set_app_type), EXPORT("__set_app_type", set_app_type), EXPORT("_set_fmode", set_fmode), EXPORT("__p__commode", p_commode),
    EXPORT("_set_new_mode", set_new_mode), EXPORT("__setusermatherr", setusermatherr), EXPORT("_errno", errno_),
    EXPORT("_crt_atexit", crt_atexit), EXPORT("atexit", crt_atexit), EXPORT("_register_onexit_function", register_onexit),
    EXPORT("_initialize_onexit_table", initialize_onexit_table), EXPORT("_execute_onexit_table", execute_onexit_table),
    EXPORT("_initterm", initterm), EXPORT("_initterm_e", initterm_e),
    EXPORT("exit", c_exit), EXPORT("_exit", c__exit), EXPORT("_cexit", c_cexit), EXPORT("abort", c_abort),
    EXPORT("malloc", c_malloc), EXPORT("calloc", c_calloc), EXPORT("realloc", c_realloc), EXPORT("free", c_free),
    EXPORT("memcmp", c_memcmp), EXPORT("memmove", c_memmove), EXPORT("memcpy", c_memcpy), EXPORT("memset", c_memset), EXPORT("memchr", c_memchr), EXPORT("_memicmp", c_memicmp),
    EXPORT("strlen", c_strlen), EXPORT("strnlen", c_strnlen), EXPORT("strcmp", c_strcmp), EXPORT("strncmp", c_strncmp), EXPORT("_stricmp", c_stricmp), EXPORT("_strnicmp", c_strnicmp),
    EXPORT("strchr", c_strchr), EXPORT("strrchr", c_strrchr), EXPORT("strstr", c_strstr), EXPORT("strcspn", c_strcspn), EXPORT("strspn", c_strspn),
    EXPORT("strcpy", c_strcpy), EXPORT("strncpy", c_strncpy), EXPORT("strcat", c_strcat), EXPORT("_strdup", c_strdup), EXPORT("getenv", c_getenv),
    EXPORT("toupper", c_toupper), EXPORT("tolower", c_tolower), EXPORT("isdigit", c_isdigit), EXPORT("isspace", c_isspace), EXPORT("isalpha", c_isalpha), EXPORT("isalnum", c_isalnum),
    EXPORT("atoi", c_atoi), EXPORT("strtol", c_strtol), EXPORT("strtoul", c_strtoul),
    EXPORT("wcslen", w_len), EXPORT("wcsnlen", w_nlen), EXPORT("wcscpy", w_cpy), EXPORT("wcsncpy", w_ncpy), EXPORT("wcscat", w_cat),
    EXPORT("wcscmp", w_cmp), EXPORT("wcsncmp", w_ncmp), EXPORT("_wcsicmp", w_icmp), EXPORT("_wcsnicmp", w_nicmp),
    EXPORT("wcschr", w_chr), EXPORT("wcsrchr", w_rchr), EXPORT("wcsstr", w_str), EXPORT("_wcsupr", w_upr), EXPORT("_wcslwr", w_lwr), EXPORT("_wcsdup", w_dup),
    EXPORT("towupper", w_toupper), EXPORT("towlower", w_tolower), EXPORT("iswspace", w_isspace),
    EXPORT("__acrt_iob_func", iob_func), EXPORT("fwrite", c_fwrite), EXPORT("fputs", c_fputs), EXPORT("fputc", c_fputc), EXPORT("puts", c_puts),
    EXPORT("putchar", c_putchar), EXPORT("fflush", c_fflush), EXPORT("fputws", w_fputws),
    EXPORT("__stdio_common_vsprintf", common_vsprintf), EXPORT("__stdio_common_vswprintf", common_vswprintf),
    EXPORT("__stdio_common_vfprintf", common_vfprintf), EXPORT("__stdio_common_vfwprintf", common_vfwprintf),
    EXPORT("__p__environ", p_environ), EXPORT("__p__wenviron", p_wenviron), EXPORT("__p__fmode", p_fmode),
    EXPORT("_aligned_malloc", aligned_malloc), EXPORT("_aligned_free", aligned_free),
    EXPORT("_crt_at_quick_exit", crt_at_quick_exit), EXPORT("at_quick_exit", crt_at_quick_exit), EXPORT("quick_exit", c_quick_exit),
    EXPORT("_set_invalid_parameter_handler", set_invalid_parameter_handler), EXPORT("_get_invalid_parameter_handler", get_invalid_parameter_handler),
    EXPORT("_invalid_parameter_noinfo", invalid_parameter_noinfo), EXPORT("_invalid_parameter_noinfo_noreturn", invalid_parameter_noinfo_noreturn),
    EXPORT("signal", c_signal), EXPORT("raise", c_raise),
    EXPORT("_tzset", c_tzset), EXPORT("__timezone", p_timezone), EXPORT("__daylight", p_daylight), EXPORT("__tzname", p_tzname),
    EXPORT("__iob_func", old_iob_func), EXPORT("vfprintf", old_vfprintf), EXPORT("fprintf", old_fprintf), EXPORT("printf", old_printf),
    { NULL, NULL } }, (const struct mnw_export *const[]){ mnw_crt_io, mnw_crt_thread, mnw_crt_except, NULL } };
