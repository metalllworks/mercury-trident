/* The C runtime on Mercury, continued: low-level file numbers, locale queries, wide conversions, assertions. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/random.h>
#include "mnw.h"

/* ---------- file numbers: the C runtime's fds are Mercury's fds ---------- */

#define O_RDONLY_ 0x0
#define O_WRONLY_ 0x1
#define O_RDWR_ 0x2
#define O_APPEND_ 0x8
#define O_CREAT_ 0x100
#define O_TRUNC_ 0x200
#define O_EXCL_ 0x400

static int seterr(void) { mnw_errno = mnw_crt_errno(errno); return -1; }
static int open_unix(const char *p, int flags, int mode) {
    if (!p) { mnw_errno = 2; return -1; }
    int f = (flags & 3) == O_WRONLY_ ? O_WRONLY : (flags & 3) == O_RDWR_ ? O_RDWR : O_RDONLY;
    if (flags & O_APPEND_) f |= O_APPEND;
    if (flags & O_CREAT_) f |= O_CREAT;
    if (flags & O_TRUNC_) f |= O_TRUNC;
    if (flags & O_EXCL_) f |= O_EXCL;
    /* text mode (CR LF translation) isn't applied yet; every file is opened as binary */
    int fd = open(p, f | O_CLOEXEC, (mode & 0200) ? 0644 : 0444);
    return fd < 0 ? seterr() : fd;
}
static int WINAPI c_open(const char *path, int flags, int mode) { char *p = mnw_unix_path_a(path); int r = open_unix(p, flags, mode); free(p); return r; }
static int WINAPI c_wopen(const WCHAR *path, int flags, int mode) { char *p = mnw_unix_path(path); int r = open_unix(p, flags, mode); free(p); return r; }
static int WINAPI c_close(int fd) { return fd > 2 && close(fd) ? seterr() : 0; }
static int WINAPI c_read(int fd, void *buf, unsigned n) { ssize_t k; do k = read(fd, buf, n); while (k < 0 && errno == EINTR); return k < 0 ? seterr() : (int)k; }
static int WINAPI c_write(int fd, const void *buf, unsigned n) {
    size_t o = 0;
    while (o < n) { ssize_t k = write(fd, (const char *)buf + o, n - o); if (k < 0) { if (errno == EINTR) continue; return seterr(); } o += (size_t)k; }
    return (int)o;
}
static int64_t WINAPI c_lseeki64(int fd, int64_t off, int how) { off_t r = lseek(fd, off, how); return r < 0 ? seterr() : r; }
static int32_t WINAPI c_lseek(int fd, int32_t off, int how) { off_t r = lseek(fd, off, how); return r < 0 ? seterr() : (int32_t)r; }

/* ---------- locale ---------- */

static unsigned WINAPI lc_codepage(void) { return 65001; }
static int WINAPI mb_cur_max(void) { return 4; }   /* UTF-8: up to 4 bytes a character */
struct lconv_win { char *decimal_point, *thousands_sep, *grouping, *int_curr_symbol, *currency_symbol, *mon_decimal_point,
                   *mon_thousands_sep, *mon_grouping, *positive_sign, *negative_sign;
                   char int_frac_digits, frac_digits, p_cs_precedes, p_sep_by_space, n_cs_precedes, n_sep_by_space, p_sign_posn, n_sign_posn;
                   WCHAR *w_decimal_point, *w_thousands_sep, *w_int_curr_symbol, *w_currency_symbol, *w_mon_decimal_point,
                   *w_mon_thousands_sep, *w_positive_sign, *w_negative_sign; };
static struct lconv_win *WINAPI c_localeconv(void) {
    static struct lconv_win l = { ".", "", "", "", "", "", "", "", "", "", 127, 127, 127, 127, 127, 127, 127, 127,
                                  u".", u"", u"", u"", u"", u"", u"", u"" };
    return &l;
}
static char *WINAPI c_strerror(int e) { return strerror(e); }

/* ---------- locks the old C runtime takes around its own data ---------- */

static pthread_mutex_t crt_lock = PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP;
static void WINAPI c_lock(int n) { (void)n; pthread_mutex_lock(&crt_lock); }
static void WINAPI c_unlock(int n) { (void)n; pthread_mutex_unlock(&crt_lock); }

/* ---------- wide conversions ---------- */

static size_t WINAPI c_wcstombs(char *dst, const WCHAR *src, size_t n) {
    size_t len; char *u = mnw_w_to_utf8(src, -1, &len);
    if (dst) { size_t k = len < n ? len : n; memcpy(dst, u, k); if (k < n) dst[k] = 0; len = k; }
    free(u); return len;
}
static size_t WINAPI c_mbstowcs(WCHAR *dst, const char *src, size_t n) {
    size_t len; WCHAR *w = mnw_utf8_to_w(src, -1, &len);
    if (dst) { size_t k = len < n ? len : n; memcpy(dst, w, k * 2); if (k < n) dst[k] = 0; len = k; }
    free(w); return len;
}
/* one recursive lock for every stream: a FILE held by _lock_file is held by no other thread */
static pthread_mutex_t file_lock = PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP;
static void WINAPI c_lock_file(void *f) { (void)f; pthread_mutex_lock(&file_lock); }
static void WINAPI c_unlock_file(void *f) { (void)f; pthread_mutex_unlock(&file_lock); }

/* Windows mbstate_t: { uint32 code point so far, uint16 bytes still to come (sequence length in the high byte), uint16 low surrogate still to hand out } */
struct mbstate { uint32_t cp; uint16_t need, low; };
static struct mbstate mbr_state, wcr_state;
static size_t WINAPI c_mbrtowc(WCHAR *out, const char *s, size_t n, struct mbstate *st) {
    if (!st) st = &mbr_state;
    if (st->low) { if (out) *out = st->low; st->low = 0; return (size_t)-3; }
    if (!s) { s = ""; n = 1; out = NULL; }
    if (!n) return (size_t)-2;
    static const uint32_t least[] = { 0, 0, 0x80, 0x800, 0x10000 };
    uint32_t cp = st->cp; unsigned need = st->need & 0xFF, len = st->need >> 8; size_t i = 0;
    while (i < n) {
        uint8_t b = (uint8_t)s[i++];
        if (!need) {
            if (b < 0x80) { cp = b; break; }
            if (b >= 0xC2 && b < 0xE0) { cp = b & 0x1F; need = 1; }
            else if (b >= 0xE0 && b < 0xF0) { cp = b & 0x0F; need = 2; }
            else if (b >= 0xF0 && b < 0xF5) { cp = b & 0x07; need = 3; }
            else goto bad;
            len = need + 1; continue;
        }
        if ((b & 0xC0) != 0x80) goto bad;
        cp = cp << 6 | (b & 0x3F);
        if (--need) continue;
        if (cp < least[len]) goto bad;
        if ((cp >= 0xD800 && cp < 0xE000) || cp > 0x10FFFF) goto bad;
        break;
    }
    if (need) { st->cp = cp; st->need = (uint16_t)(need | len << 8); return (size_t)-2; }
    st->cp = 0; st->need = 0;
    if (cp > 0xFFFF) { cp -= 0x10000; if (out) *out = (WCHAR)(0xD800 + (cp >> 10)); st->low = (uint16_t)(0xDC00 + (cp & 0x3FF)); }
    else if (out) *out = (WCHAR)cp;
    return cp ? i : 0;
bad:
    st->cp = 0; st->need = 0; mnw_errno = 42; return (size_t)-1;   /* EILSEQ */
}
static size_t WINAPI c_wcrtomb(char *s, WCHAR wc, struct mbstate *st) {
    if (!st) st = &wcr_state;
    char tmp[4]; if (!s) { s = tmp; wc = 0; }
    uint32_t cp = wc;
    if (wc >= 0xD800 && wc < 0xDC00) { if (st->low) goto bad; st->low = wc; return 0; }
    if (wc >= 0xDC00 && wc < 0xE000) { if (!st->low) goto bad; cp = 0x10000 + ((uint32_t)(st->low - 0xD800) << 10) + (wc - 0xDC00); }
    else if (st->low) goto bad;
    st->low = 0;
    if (cp < 0x80) { s[0] = (char)cp; return 1; }
    if (cp < 0x800) { s[0] = (char)(0xC0 | cp >> 6); s[1] = (char)(0x80 | (cp & 0x3F)); return 2; }
    if (cp < 0x10000) { s[0] = (char)(0xE0 | cp >> 12); s[1] = (char)(0x80 | (cp >> 6 & 0x3F)); s[2] = (char)(0x80 | (cp & 0x3F)); return 3; }
    s[0] = (char)(0xF0 | cp >> 18); s[1] = (char)(0x80 | (cp >> 12 & 0x3F)); s[2] = (char)(0x80 | (cp >> 6 & 0x3F)); s[3] = (char)(0x80 | (cp & 0x3F)); return 4;
bad:
    st->low = 0; mnw_errno = 42; return (size_t)-1;
}
static int WINAPI c_rand_s(unsigned *r) {
    if (!r) { mnw_errno = 22; return 22; }
    while (getrandom(r, sizeof *r, 0) != sizeof *r) {}
    return 0;
}
/* long is 32 bits on Windows */
static int32_t WINAPI c_wcstol(const WCHAR *s, WCHAR **end, int base) {
    const WCHAR *p = s; int neg = 0; int64_t v = 0; int any = 0, over = 0;
    while (*p == ' ' || (*p >= 9 && *p <= 13)) p++;
    if (*p == '+' || *p == '-') neg = *p++ == '-';
    if ((base == 0 || base == 16) && p[0] == '0' && (p[1] | 32) == 'x') { p += 2; base = 16; }
    else if (base == 0) base = p[0] == '0' ? 8 : 10;
    for (;; p++) {
        int d = *p >= '0' && *p <= '9' ? *p - '0' : (*p | 32) >= 'a' && (*p | 32) <= 'z' ? (*p | 32) - 'a' + 10 : 99;
        if (d >= base) break;
        any = 1; v = v * base + d; if (v > (int64_t)INT_MAX + 1) over = 1;
    }
    if (end) *end = (WCHAR *)(any ? p : s);
    if (over || (!neg && v > INT_MAX) || (neg && v > (int64_t)INT_MAX + 1)) { mnw_errno = 34; return neg ? INT_MIN : INT_MAX; }   /* ERANGE */
    return (int32_t)(neg ? -v : v);
}
static int32_t WINAPI c_wtoi(const WCHAR *s) { return c_wcstol(s, NULL, 10); }

/* ---------- failures ---------- */

static void WINAPI c_assert(const char *msg, const char *file, unsigned line) {
    fprintf(stderr, "Assertion failed: %s, file %s, line %u\n", msg, file, line); fflush(NULL); _exit(3);
}
static void WINAPI c_wassert(const WCHAR *msg, const WCHAR *file, unsigned line) {
    char *m = mnw_w_to_utf8(msg, -1, NULL), *f = mnw_w_to_utf8(file, -1, NULL); c_assert(m, f, line);
}
static void WINAPI c_amsg_exit(int n) { fprintf(stderr, "runtime error R60%02d\n", n); fflush(NULL); _exit(255); }

const struct mnw_export mnw_crt_io[] = {
    EXPORT("_open", c_open), EXPORT("_wopen", c_wopen), EXPORT("_close", c_close), EXPORT("_read", c_read), EXPORT("_write", c_write),
    EXPORT("_lseeki64", c_lseeki64), EXPORT("_lseek", c_lseek),
    EXPORT("___lc_codepage_func", lc_codepage), EXPORT("___mb_cur_max_func", mb_cur_max), EXPORT("localeconv", c_localeconv), EXPORT("strerror", c_strerror),
    EXPORT("_lock", c_lock), EXPORT("_unlock", c_unlock), EXPORT("_lock_file", c_lock_file), EXPORT("_unlock_file", c_unlock_file),
    EXPORT("mbrtowc", c_mbrtowc), EXPORT("wcrtomb", c_wcrtomb), EXPORT("rand_s", c_rand_s),
    EXPORT("wcstombs", c_wcstombs), EXPORT("mbstowcs", c_mbstowcs), EXPORT("wcstol", c_wcstol), EXPORT("_wtoi", c_wtoi),
    EXPORT("_assert", c_assert), EXPORT("_wassert", c_wassert), EXPORT("_amsg_exit", c_amsg_exit),
    { NULL, NULL } };
