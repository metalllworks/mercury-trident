/* ntdll.dll and user32.dll on Mercury: the pieces console programs use. */
#include <stdlib.h>
#include <string.h>
#include "mnw.h"
#include "seh.h"

static int WINAPI nt_vsnprintf(char *buf, size_t count, const char *fmt, char *ap) {
    void *r; size_t n; mnw_format(0, 0, 0, fmt, ap, &r, &n);
    if (n < count) { memcpy(buf, r, n + 1); free(r); return (int)n; }
    memcpy(buf, r, count); free(r); return n == count ? (int)n : -1;   /* the legacy rule: full buffer, no terminator */
}

const struct mnw_dll mnw_ntdll = { "ntdll.dll", (const struct mnw_export[]){
    EXPORT("_vsnprintf", nt_vsnprintf), { NULL, NULL } }, (const struct mnw_export *const[]){ mnw_nt_thread, mnw_nt_except, mnw_nt_crt_except, NULL } };

/* LoadString reads the program's own string table: strings live in blocks of 16, each a length then UTF-16 text. */
static int WINAPI LoadStringW(void *inst, unsigned id, WCHAR *buf, int max) {
    uint32_t size; const WCHAR *p = mnw_resource(inst && mnw_is_module(inst) ? inst : mnw_image, 6, id / 16 + 1, &size);
    if (p) for (unsigned i = 0; i < id % 16; i++) p += 1 + *p;
    unsigned len = p ? *p : 0;
    if (!len) { if (buf && max > 0) *buf = 0; mnw_set_last_error(1814); return 0; }   /* ERROR_RESOURCE_NAME_NOT_FOUND */
    if (!max) { *(const WCHAR **)buf = p + 1; return (int)len; }
    unsigned n = len < (unsigned)max - 1 ? len : (unsigned)max - 1;
    memcpy(buf, p + 1, n * 2); buf[n] = 0; return (int)n;
}

static int wvsprintf_(WCHAR *buf, const WCHAR *fmt, char *ap) {
    void *r; size_t n; mnw_format(1, 1, 4, fmt, ap, &r, &n);
    if (n > 1023) n = 1023;   /* wsprintf never writes more than 1024 characters */
    memcpy(buf, r, n * 2); buf[n] = 0; free(r); return (int)n;
}
static int WINAPI wvsprintfW(WCHAR *buf, const WCHAR *fmt, char *ap) { return wvsprintf_(buf, fmt, ap); }
static int WINAPI wsprintfW(WCHAR *buf, const WCHAR *fmt, ...) {
    __builtin_ms_va_list ap; __builtin_ms_va_start(ap, fmt);
    int n = wvsprintf_(buf, fmt, (char *)ap);
    __builtin_ms_va_end(ap); return n;
}

const struct mnw_dll mnw_user32 = { "user32.dll", (const struct mnw_export[]){
    EXPORT("LoadStringW", LoadStringW), EXPORT("wsprintfW", wsprintfW), EXPORT("wvsprintfW", wvsprintfW), { NULL, NULL } }, NULL };
