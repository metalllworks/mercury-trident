/* Text, paths and handles shared by every DLL. Windows text is UTF-16; Mercury's is UTF-8, and Mercury reports
   UTF-8 (code page 65001) as the program's "ANSI" code page, as Windows 10 and later can. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <pthread.h>
#include "mnw.h"

size_t mnw_wcslen(const WCHAR *s) { size_t n = 0; while (s[n]) n++; return n; }

WCHAR *mnw_utf8_to_w(const char *s, long n, size_t *outlen) {
    size_t len = n < 0 ? strlen(s) : (size_t)n, o = 0;
    WCHAR *w = malloc((len + 1) * sizeof(WCHAR));
    const uint8_t *p = (const uint8_t *)s, *e = p + len;
    while (p < e) {
        uint32_t c = *p++;
        int more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : c >= 0xC0 ? 1 : 0;
        if (c >= 0x80 && c < 0xC0) c = 0xFFFD;
        else if (more) {
            c &= 0x3F >> more;
            for (int i = 0; i < more; i++) { if (p >= e || (*p & 0xC0) != 0x80) { c = 0xFFFD; break; } c = (c << 6) | (*p++ & 0x3F); }
        }
        if (c >= 0x10000) { c -= 0x10000; w[o++] = (WCHAR)(0xD800 | (c >> 10)); w[o++] = (WCHAR)(0xDC00 | (c & 0x3FF)); }
        else w[o++] = (WCHAR)c;
    }
    w[o] = 0; if (outlen) *outlen = o; return w;
}

char *mnw_w_to_utf8(const WCHAR *s, long n, size_t *outlen) {
    size_t len = n < 0 ? mnw_wcslen(s) : (size_t)n, o = 0;
    char *u = malloc(len * 3 + 1);
    for (size_t i = 0; i < len; i++) {
        uint32_t c = s[i];
        if (c >= 0xD800 && c < 0xDC00 && i + 1 < len && s[i + 1] >= 0xDC00 && s[i + 1] < 0xE000) c = 0x10000 + ((c - 0xD800) << 10) + (s[++i] - 0xDC00);
        else if (c >= 0xD800 && c < 0xE000) c = 0xFFFD;
        if (c < 0x80) u[o++] = (char)c;
        else if (c < 0x800) { u[o++] = (char)(0xC0 | c >> 6); u[o++] = (char)(0x80 | (c & 0x3F)); }
        else if (c < 0x10000) { u[o++] = (char)(0xE0 | c >> 12); u[o++] = (char)(0x80 | ((c >> 6) & 0x3F)); u[o++] = (char)(0x80 | (c & 0x3F)); }
        else { u = realloc(u, len * 3 + 8 + o); u[o++] = (char)(0xF0 | c >> 18); u[o++] = (char)(0x80 | ((c >> 12) & 0x3F)); u[o++] = (char)(0x80 | ((c >> 6) & 0x3F)); u[o++] = (char)(0x80 | (c & 0x3F)); }
    }
    u[o] = 0; if (outlen) *outlen = o; return u;
}

/* ---------- printf ---------- */

struct out { uint32_t *u; size_t n, cap; int wide; };
static void put(struct out *o, uint32_t c) {
    if (o->n == o->cap) { o->cap = o->cap ? o->cap * 2 : 128; o->u = realloc(o->u, o->cap * sizeof *o->u); }
    o->u[o->n++] = c;
}
static void put_narrow(struct out *o, const char *s, size_t n) {
    if (!o->wide) { for (size_t i = 0; i < n; i++) put(o, (uint8_t)s[i]); return; }
    size_t m; WCHAR *w = mnw_utf8_to_w(s, (long)n, &m); for (size_t i = 0; i < m; i++) put(o, w[i]); free(w);
}
static void put_wide(struct out *o, const WCHAR *s, size_t n) {
    if (o->wide) { for (size_t i = 0; i < n; i++) put(o, s[i]); return; }
    size_t m; char *u = mnw_w_to_utf8(s, (long)n, &m); for (size_t i = 0; i < m; i++) put(o, (uint8_t)u[i]); free(u);
}
static void pad(struct out *o, int n, uint32_t c) { while (n-- > 0) put(o, c); }

/* opts are the C runtime's printf options; bit 2 (legacy wide specifiers) makes %s mean a UTF-16 string in wide functions */
int mnw_format(int wide_out, int wide_fmt, uint64_t opts, const void *fmt, char *ap, void **result, size_t *len) {
    struct out o = { 0 }; o.wide = wide_out;
    const WCHAR *wf = fmt; const uint8_t *nf = fmt;
#define AT(i) (wide_fmt ? (uint32_t)wf[i] : (uint32_t)nf[i])
#define ARG() (ap += 8, *(uint64_t *)(ap - 8))
#define CALL(buf, spec, val) (width >= 0 && prec >= 0 ? snprintf(buf, sizeof buf, spec, width, prec, val) : width >= 0 ? snprintf(buf, sizeof buf, spec, width, val) \
                              : prec >= 0 ? snprintf(buf, sizeof buf, spec, prec, val) : snprintf(buf, sizeof buf, spec, val))
    for (size_t i = 0; AT(i); i++) {
        if (AT(i) != '%') { put(&o, AT(i)); continue; }
        i++;
        char flags[8] = ""; int fl = 0, width = -1, prec = -1, left = 0;
        while (strchr("-+ 0#", (int)AT(i)) && AT(i)) { if (AT(i) == '-') left = 1; if (fl < 6) flags[fl++] = (char)AT(i); i++; }
        if (AT(i) == '*') { width = (int)ARG(); if (width < 0) { left = 1; width = -width; if (fl < 6) flags[fl++] = '-'; } i++; }
        else if (AT(i) >= '0' && AT(i) <= '9') { width = 0; while (AT(i) >= '0' && AT(i) <= '9') width = width * 10 + (int)(AT(i++) - '0'); }
        if (AT(i) == '.') { i++; prec = 0; if (AT(i) == '*') { prec = (int)ARG(); i++; } else while (AT(i) >= '0' && AT(i) <= '9') prec = prec * 10 + (int)(AT(i++) - '0'); }
        int size = 0;   /* 0 default, 1 hh, 2 h, 4 l (32-bit on Windows), 8 64-bit; 'w' marks wide */
        int w_mod = 0, h_mod = 0;
        for (;;) {
            uint32_t c = AT(i);
            if (c == 'h') { h_mod = 1; size = size == 2 ? 1 : 2; i++; }
            else if (c == 'l') { w_mod = 1; size = size == 4 ? 8 : 4; i++; }
            else if (c == 'w') { w_mod = 1; i++; }
            else if (c == 'L' || c == 'q' || c == 'j' || c == 'z' || c == 't') { size = 8; i++; }
            else if (c == 'I') {
                i++;
                if (AT(i) == '6' && AT(i + 1) == '4') { size = 8; i += 2; }
                else if (AT(i) == '3' && AT(i + 1) == '2') { size = 4; i += 2; }
                else size = 8;
            }
            else break;
        }
        uint32_t c = AT(i);
        if (!c) break;
        char spec[32], num[512]; int k;
        if (c == '%') { put(&o, '%'); continue; }
        if (c == 'd' || c == 'i' || c == 'u' || c == 'o' || c == 'x' || c == 'X') {
            uint64_t v = ARG(); int64_t sv;
            if (size == 8) sv = (int64_t)v; else if (size == 2) sv = (int16_t)v; else if (size == 1) sv = (int8_t)v; else sv = (int32_t)v;
            if (c != 'd' && c != 'i') { if (size == 2) v &= 0xFFFF; else if (size == 1) v &= 0xFF; else if (size != 8) v &= 0xFFFFFFFF; }
            snprintf(spec, sizeof spec, "%%%s%s%sll%c", flags, width >= 0 ? "*" : "", prec >= 0 ? ".*" : "", (char)c);
            long long arg = (c == 'd' || c == 'i') ? (long long)sv : (long long)v;
            k = CALL(num, spec, arg);
            put_narrow(&o, num, k < (int)sizeof num ? (size_t)k : sizeof num - 1); continue;
        }
        if (c == 'e' || c == 'E' || c == 'f' || c == 'F' || c == 'g' || c == 'G' || c == 'a' || c == 'A') {
            uint64_t bits = ARG(); double d; memcpy(&d, &bits, 8);
            snprintf(spec, sizeof spec, "%%%s%s%s%c", flags, width >= 0 ? "*" : "", prec >= 0 ? ".*" : "", (char)c);
            k = CALL(num, spec, d);
            put_narrow(&o, num, k < (int)sizeof num ? (size_t)k : sizeof num - 1); continue;
        }
        if (c == 'p') { k = snprintf(num, sizeof num, "%016llX", (unsigned long long)ARG()); pad(&o, left ? 0 : width - k, ' '); put_narrow(&o, num, (size_t)k); pad(&o, left ? width - k : 0, ' '); continue; }
        if (c == 'n') { (void)ARG(); continue; }   /* %n is off by default in the Windows C runtime too */
        if (c == 's' || c == 'S' || c == 'c' || c == 'C') {
            /* h always means 8-bit and l/w always 16-bit. Unmarked, a narrow function's %s is 8-bit and %S 16-bit; a wide
               function's %s is 16-bit only in legacy mode (option bit 2), and %S is the opposite of %s. */
            int lower = c == 's' || c == 'c', wide;
            if (h_mod) wide = 0;
            else if (w_mod) wide = 1;
            else if (!wide_out) wide = !lower;
            else wide = lower ? (opts & 4) != 0 : !(opts & 4);
            if (c == 'c' || c == 'C') {
                uint64_t v = ARG(); WCHAR wc = (WCHAR)v; char nc = (char)v;
                pad(&o, left ? 0 : width - 1, ' ');
                if (wide) put_wide(&o, &wc, 1); else put_narrow(&o, &nc, 1);
                pad(&o, left ? width - 1 : 0, ' '); continue;
            }
            void *p = (void *)ARG(); size_t n;
            if (!p) { p = wide ? (void *)u"(null)" : (void *)"(null)"; }
            if (wide) { n = mnw_wcslen(p); if (prec >= 0 && (size_t)prec < n) n = (size_t)prec; }
            else { n = strlen(p); if (prec >= 0 && (size_t)prec < n) n = (size_t)prec; }
            pad(&o, left ? 0 : width - (int)n, ' ');
            if (wide) put_wide(&o, p, n); else put_narrow(&o, p, n);
            pad(&o, left ? width - (int)n : 0, ' ');
            continue;
        }
        put(&o, '%'); put(&o, c);   /* not a conversion Windows knows: printed as written */
    }
#undef AT
#undef ARG
#undef CALL
    *len = o.n;
    if (wide_out) { WCHAR *w = malloc((o.n + 1) * 2); for (size_t i = 0; i < o.n; i++) w[i] = (WCHAR)o.u[i]; w[o.n] = 0; *result = w; }
    else { char *s = malloc(o.n + 1); for (size_t i = 0; i < o.n; i++) s[i] = (char)o.u[i]; s[o.n] = 0; *result = s; }
    free(o.u);
    return (int)o.n;
}

/* ---------- paths ---------- */

/* Z: is the whole Mercury file system (as Wine does); C: is this program's own Windows drive. */
char *mnw_unix_path(const WCHAR *p) {
    char *u = mnw_w_to_utf8(p, -1, NULL), *s = u, *r;
    if (!strncmp(s, "\\\\?\\", 4)) s += 4;
    for (char *q = s; *q; q++) if (*q == '\\') *q = '/';
    if (((s[0] | 32) >= 'a' && (s[0] | 32) <= 'z') && s[1] == ':') {
        char d = (char)(s[0] | 32); s += 2;
        if (d == 'z') r = strdup(*s ? s : "/");
        else if (d == 'c') {
            const char *home = getenv("HOME");
            if (asprintf(&r, "%s/.local/share/mercury/mnw/drive_c%s", home ? home : "", s) < 0) r = NULL;
        }
        else r = NULL;
    }
    else r = strdup(s);
    free(u); return r;
}

/* ---------- handles ---------- */

#define NH 1024
static struct mnw_handle table[NH] = { [0] = { H_FILE, 0, 0, NULL }, [1] = { H_FILE, 1, 0, NULL }, [2] = { H_FILE, 2, 0, NULL } };
static pthread_mutex_t table_lock = PTHREAD_MUTEX_INITIALIZER;
HANDLE mnw_handle_new(int kind, int fd, uint64_t size) {
    pthread_mutex_lock(&table_lock);
    for (int i = 3; i < NH; i++) if (table[i].kind == H_FREE) {
        table[i] = (struct mnw_handle){ kind, fd, size, NULL };
        pthread_mutex_unlock(&table_lock);
        return (HANDLE)(uintptr_t)((i + 1) * 4);
    }
    pthread_mutex_unlock(&table_lock);
    return INVALID_HANDLE;
}
struct mnw_handle *mnw_handle_get(HANDLE h) {
    uintptr_t v = (uintptr_t)h;
    if (v % 4 || v < 4 || v / 4 > NH) return NULL;
    struct mnw_handle *e = &table[v / 4 - 1];
    return e->kind == H_FREE ? NULL : e;
}
void mnw_handle_close(HANDLE h) {
    struct mnw_handle *e = mnw_handle_get(h);
    if (e) mnw_io_handle_closed(h);
    pthread_mutex_lock(&table_lock);
    if (!e || e->kind == H_FREE) { pthread_mutex_unlock(&table_lock); return; }
    int kind = e->kind, fd = e->fd; void *data = e->data;
    e->kind = H_FREE; e->data = NULL;
    pthread_mutex_unlock(&table_lock);
    if (fd > 2) close(fd);
    if (kind == H_OBJECT) mnw_obj_release(data);
    if (kind == H_PORT) mnw_port_close(data);
}

char *mnw_unix_path_a(const char *p) { WCHAR *w = mnw_utf8_to_w(p, -1, NULL); char *r = mnw_unix_path(w); free(w); return r; }

char *mnw_windows_path(const char *u) {
    char *r; if (asprintf(&r, "Z:%s", u) < 0) return NULL;
    for (char *p = r; *p; p++) if (*p == '/') *p = '\\';
    return r;
}

/* Windows' C runtime uses the same numbers as Mercury for the classic errors; anything else becomes EINVAL. */
__thread int mnw_errno;
int mnw_crt_errno(int e) { return e > 0 && e <= 34 ? e : 22; }
