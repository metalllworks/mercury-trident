/* mnw: loads a Windows x86-64 .exe, and the DLLs it ships, into this process and runs them on Mercury's own DLLs.
     mnw program.exe [args]          run it
     mnw --check [--json] program.exe   list every import, the program's own DLLs' included, and whether it is covered
   System DLLs (Windows' KnownDLLs: kernel32, user32, advapi32 ...) are always Mercury's own code. Any other DLL is
   looked for next to the program, then in the current folder, then in MNW_DLL_PATH, and loaded as a Windows DLL. */
#define _GNU_SOURCE
#include <asm/prctl.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <libgen.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <pthread.h>
#include <ucontext.h>
#include <unistd.h>
#include "mnw.h"
#include "seh.h"

#define U16(p) (*(uint16_t *)(p))
#define U32(p) (*(uint32_t *)(p))
#define U64(p) (*(uint64_t *)(p))

uint8_t *mnw_image;
int mnw_argc;
char **mnw_argv;
char *mnw_exe;
static int missing_count, import_count, check_only, check_json, process_ready;

static void die(const char *m) { fprintf(stderr, "mnw: %s\n", m); exit(121); }

/* ---------- Mercury's own DLLs ---------- */

static const struct mnw_dll *DLLS[] = { &mnw_kernel32, &mnw_ucrtbase, &mnw_ntdll, &mnw_user32, &mnw_ws2_32, &mnw_iphlpapi, &mnw_mswsock, NULL };

/* Windows always takes these from the system folder, never from the program's; on Mercury that means Mercury's code. */
static const char *KNOWN[] = { "advapi32.dll", "clbcatq.dll", "combase.dll", "comdlg32.dll", "coml2.dll", "difxapi.dll", "gdi32.dll",
    "gdiplus.dll", "imagehlp.dll", "imm32.dll", "kernel32.dll", "kernelbase.dll", "msctf.dll", "msvcrt.dll", "normaliz.dll", "nsi.dll",
    "ntdll.dll", "ole32.dll", "oleaut32.dll", "psapi.dll", "rpcrt4.dll", "sechost.dll", "setupapi.dll", "shcore.dll", "shell32.dll",
    "shlwapi.dll", "user32.dll", "wldap32.dll", "ws2_32.dll", "ucrtbase.dll", "comctl32.dll", "winmm.dll", "version.dll", "dbghelp.dll",
    "bcrypt.dll", "crypt32.dll", "secur32.dll", "iphlpapi.dll", "dwmapi.dll", "uxtheme.dll", "winhttp.dll", "wininet.dll", "opengl32.dll",
    "d3d11.dll", "dxgi.dll", "d3d12.dll", "d3d9.dll", "dsound.dll", "xinput1_4.dll", "mfplat.dll", "powrprof.dll", "userenv.dll",
    "mswsock.dll", "dnsapi.dll", "netapi32.dll", "mpr.dll", "msacm32.dll", "bcryptprimitives.dll", "evr.dll", "msdmo.dll", NULL };

static void lower_name(const char *in, char *out, size_t cap) {
    const char *b = in;
    for (const char *p = in; *p; p++) if (*p == '\\' || *p == '/') b = p + 1;
    size_t i = 0;
    for (; b[i] && i < cap - 5; i++) out[i] = (char)(b[i] >= 'A' && b[i] <= 'Z' ? b[i] + 32 : b[i]);
    out[i] = 0;
    if (!strchr(out, '.')) strcat(out, ".dll");
}

static void canonical(char *n) {
    /* the C runtime goes by many names; Mercury answers them all with one implementation */
    if (!strncmp(n, "api-ms-win-crt-", 15) || !strcmp(n, "msvcrt.dll") || !strncmp(n, "vcruntime140", 12)) strcpy(n, "ucrtbase.dll");
    if (!strncmp(n, "api-ms-win-core-", 16) || !strcmp(n, "kernelbase.dll")) strcpy(n, "kernel32.dll");
}

const struct mnw_dll *mnw_find_dll(const char *name) {
    char n[128]; lower_name(name, n, sizeof n); canonical(n);
    for (int d = 0; DLLS[d]; d++) if (!strcmp(DLLS[d]->name, n)) return DLLS[d];
    return NULL;
}

static int is_system(const char *name) {
    char n[128]; lower_name(name, n, sizeof n);
    if (!strncmp(n, "api-ms-win-", 11) || !strncmp(n, "ext-ms-win-", 11) || !strncmp(n, "vcruntime140", 12)) return 1;
    for (int i = 0; KNOWN[i]; i++) if (!strcmp(KNOWN[i], n)) return 1;
    return mnw_find_dll(n) != NULL;
}

void *mnw_lookup(const char *dll, const char *fn) {
    const struct mnw_dll *d = mnw_find_dll(dll);
    if (!d) return NULL;
    for (const struct mnw_export *e = d->exports; e->name; e++) if (!strcmp(e->name, fn)) return e->fn;
    for (const struct mnw_export *const *t = d->more; t && *t; t++)
        for (const struct mnw_export *e = *t; e->name; e++) if (!strcmp(e->name, fn)) return e->fn;
    /* an api set may also forward to ntdll */
    if (d == &mnw_kernel32) for (const struct mnw_export *e = mnw_ntdll.exports; e->name; e++) if (!strcmp(e->name, fn)) return e->fn;
    return NULL;
}

/* ---------- calls to functions Mercury doesn't implement yet ---------- */

static void __attribute__((noreturn, used)) missing(const char *what) {
    fprintf(stderr, "mnw: %s called %s, which Mercury doesn't implement yet.\n", mnw_argv ? mnw_argv[0] : "the program", what);
    _exit(120);
}

static uint8_t *stubs; static size_t stub_used;
static void *missing_stub(const char *dll, const char *fn) {
    if (!stubs) { stubs = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0); if (stubs == MAP_FAILED) die("out of memory"); }
    if (stub_used + 32 > (1 << 20)) die("too many missing functions");
    char *what; if (asprintf(&what, "%s!%s", dll, fn) < 0) die("out of memory");
    uint8_t *s = stubs + stub_used; stub_used += 32;
    /* mov rdi, what ; mov rax, missing ; jmp rax */
    s[0] = 0x48; s[1] = 0xBF; memcpy(s + 2, &what, 8);
    s[10] = 0x48; s[11] = 0xB8; void *m = (void *)missing; memcpy(s + 12, &m, 8);
    s[20] = 0xFF; s[21] = 0xE0;
    return s;
}

/* ---------- modules ---------- */

struct module {
    struct module *next;
    char name[128];          /* lower-case file name, e.g. qt5core.dll */
    char *path;              /* Mercury path */
    uint8_t *base, *nt, *opt;
    size_t size;
    int dll, tls_index, state, refs;   /* state: 1 mapped, 2 imports bound, 3 initialised */
    int quiet;                         /* DisableThreadLibraryCalls */
    struct module **deps; int ndeps;
};
static struct module *modules, *exe_mod;
static struct module *init_order[512]; static int ninit;
static void **tls_slots;
static int next_tls = 0;

static uint32_t dir_rva(struct module *m, int i, uint32_t *size) {
    if (U32(m->opt + 108) <= (uint32_t)i) { if (size) *size = 0; return 0; }
    if (size) *size = U32(m->opt + 112 + 8 * i + 4);
    return U32(m->opt + 112 + 8 * i);
}

static struct module *module_by_name(const char *name) {
    char n[128]; lower_name(name, n, sizeof n);
    for (struct module *m = modules; m; m = m->next) if (!strcmp(m->name, n)) return m;
    return NULL;
}
static struct module *module_by_base(const void *h) {
    for (struct module *m = modules; m; m = m->next) if (m->base == h) return m;
    return NULL;
}
static struct module *module_at(uint64_t addr) {
    for (struct module *m = __atomic_load_n(&modules, __ATOMIC_ACQUIRE); m; m = m->next) if (addr >= (uint64_t)m->base && addr < (uint64_t)m->base + m->size) return m;
    return NULL;
}
int mnw_is_module(const void *h) { return module_by_base(h) != NULL; }
int mnw_module_pdata(uint64_t pc, uint64_t *base, const void **pdata, uint32_t *size) {
    struct module *m = module_at(pc);
    if (!m) return 0;
    uint32_t n = 0, rva = dir_rva(m, 3, &n);
    *base = (uint64_t)m->base; *pdata = rva ? m->base + rva : NULL; *size = rva ? n : 0;
    return 1;
}

/* Windows file names ignore case; Mercury's don't, so the folder is searched for a matching name. */
static char *find_in(const char *dir, const char *name) {
    DIR *d = opendir(dir); struct dirent *e; char *r = NULL;
    while (d && (e = readdir(d)))
        if (!strcasecmp(e->d_name, name)) { if (asprintf(&r, "%s/%s", dir, e->d_name) < 0) r = NULL; break; }
    if (d) closedir(d);
    return r;
}
static char *search(const char *name, struct module *from) {
    char n[128]; lower_name(name, n, sizeof n); char *r = NULL;
    if (exe_mod) { char *p = strdup(exe_mod->path); r = find_in(dirname(p), n); free(p); }
    if (!r && from) { char *p = strdup(from->path); r = find_in(dirname(p), n); free(p); }
    if (!r) r = find_in(".", n);
    const char *extra = getenv("MNW_DLL_PATH");
    if (!r && extra) {
        char *copy = strdup(extra), *save = NULL;
        for (char *dir = strtok_r(copy, ":", &save); dir && !r; dir = strtok_r(NULL, ":", &save)) r = find_in(dir, n);
        free(copy);
    }
    return r;
}

static void relocate(struct module *m, int64_t delta) {
    uint32_t size, rva = dir_rva(m, 5, &size);
    if (!delta) return;
    if (!rva || (U16(m->nt + 22) & 1)) die("a program part can't be moved, and its preferred address is taken");
    for (uint8_t *b = m->base + rva, *end = b + size; b < end && U32(b + 4); b += U32(b + 4)) {
        uint32_t page = U32(b), n = (U32(b + 4) - 8) / 2;
        for (uint32_t i = 0; i < n; i++) {
            uint16_t e = U16(b + 8 + 2 * i); uint8_t *p = m->base + page + (e & 0xFFF);
            switch (e >> 12) {
            case 0: break;
            case 3: *(uint32_t *)p += (uint32_t)delta; break;
            case 10: *(uint64_t *)p += delta; break;
            default: die("unsupported relocation type");
            }
        }
    }
}

static int prot(uint32_t ch) {
    return (ch & 0x40000000 ? PROT_READ : 0) | (ch & 0x80000000 ? PROT_WRITE : 0) | (ch & 0x20000000 ? PROT_EXEC : 0);
}

static struct module *map_image(const char *path, char *why, size_t whylen) {
    int fd = open(path, O_RDONLY | O_CLOEXEC); struct stat st;
    if (fd < 0 || fstat(fd, &st)) { snprintf(why, whylen, "%s: %s", path, strerror(errno)); if (fd >= 0) close(fd); return NULL; }
    uint8_t *file = st.st_size >= 0x100 ? mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0) : MAP_FAILED; close(fd);
    if (file == MAP_FAILED || U16(file) != 0x5A4D) { snprintf(why, whylen, "%s isn't a Windows program file", path); return NULL; }
    uint8_t *nt = file + U32(file + 0x3C), *opt = nt + 24;
    if ((size_t)(nt - file) > (size_t)st.st_size - 256 || U32(nt) != 0x4550) { snprintf(why, whylen, "%s isn't a Windows program file", path); munmap(file, st.st_size); return NULL; }
    if (U16(nt + 4) != 0x8664 || U16(opt) != 0x20B) { snprintf(why, whylen, "%s isn't 64-bit x86; only those run so far", path); munmap(file, st.st_size); return NULL; }
    uint64_t pref = U64(opt + 24); size_t size = U32(opt + 56); uint32_t hdrs = U32(opt + 60), salign = U32(opt + 32);
    unsigned nsec = U16(nt + 6); uint8_t *sec = opt + U16(nt + 20);
    uint8_t *base = mmap((void *)pref, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (base == MAP_FAILED) base = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (base == MAP_FAILED) { snprintf(why, whylen, "not enough memory for %s", path); munmap(file, st.st_size); return NULL; }
    memcpy(base, file, hdrs < (size_t)st.st_size ? hdrs : (size_t)st.st_size);
    for (unsigned i = 0; i < nsec; i++) {
        uint8_t *s = sec + 40 * i; uint32_t va = U32(s + 12), raw = U32(s + 16), ptr = U32(s + 20), vsz = U32(s + 8);
        if (raw > vsz && vsz) raw = vsz;
        if ((uint64_t)ptr + raw > (uint64_t)st.st_size || (uint64_t)va + raw > size) { snprintf(why, whylen, "%s is cut short", path); munmap(file, st.st_size); munmap(base, size); return NULL; }
        memcpy(base + va, file + ptr, raw);
    }
    munmap(file, st.st_size);
    struct module *m = calloc(1, sizeof *m);
    lower_name(path, m->name, sizeof m->name);
    m->path = realpath(path, NULL); if (!m->path) m->path = strdup(path);
    m->base = base; m->size = size; m->nt = base + U32(base + 0x3C); m->opt = m->nt + 24;
    m->dll = (U16(m->nt + 22) & 0x2000) != 0; m->tls_index = -1; m->state = 1; m->refs = 1;
    relocate(m, (int64_t)((uint64_t)base - pref));
    (void)salign;
    m->next = modules; __atomic_store_n(&modules, m, __ATOMIC_RELEASE);   /* exception dispatch reads the list on any thread */
    return m;
}

static void protect(struct module *m) {
    uint32_t hdrs = U32(m->opt + 60), salign = U32(m->opt + 32);
    unsigned nsec = U16(m->nt + 6); uint8_t *sec = m->opt + U16(m->nt + 20);
    mprotect(m->base, (hdrs + 4095) & ~4095u, PROT_READ);
    if (salign >= 4096)
        for (unsigned i = 0; i < nsec; i++) {
            uint8_t *s = sec + 40 * i; uint32_t va = U32(s + 12), vsz = U32(s + 8) ? U32(s + 8) : U32(s + 16);
            mprotect(m->base + va, (vsz + 4095) & ~4095u, prot(U32(s + 36)));
        }
    else mprotect(m->base, m->size, PROT_READ | PROT_WRITE | PROT_EXEC);
}

/* ---------- exports ---------- */

static void *resolve(const char *dll, const char *fn, struct module *from);

/* fn is a name, or "#n" for an ordinal. Forwarded exports ("OTHER.Function") are followed. */
static void *pe_export(struct module *m, const char *fn) {
    uint32_t size, rva = dir_rva(m, 0, &size);
    if (!rva) return NULL;
    uint8_t *e = m->base + rva;
    uint32_t ordbase = U32(e + 16), nfun = U32(e + 20), nnames = U32(e + 24);
    uint32_t *funs = (uint32_t *)(m->base + U32(e + 28)), *names = (uint32_t *)(m->base + U32(e + 32));
    uint16_t *ords = (uint16_t *)(m->base + U32(e + 36));
    long idx = -1;
    if (fn[0] == '#') { long o = strtol(fn + 1, NULL, 10) - ordbase; if (o >= 0 && o < nfun) idx = o; }
    else {
        long lo = 0, hi = (long)nnames - 1;   /* export names are sorted */
        while (lo <= hi) {
            long mid = (lo + hi) / 2; int c = strcmp(fn, (const char *)m->base + names[mid]);
            if (!c) { idx = ords[mid]; break; }
            if (c < 0) hi = mid - 1; else lo = mid + 1;
        }
    }
    if (idx < 0 || !funs[idx]) return NULL;
    uint32_t f = funs[idx];
    if (f >= rva && f < rva + size) {
        const char *fw = (const char *)m->base + f, *dot = strrchr(fw, '.');
        if (!dot) return NULL;
        char dll[128], name[256]; snprintf(dll, sizeof dll, "%.*s", (int)(dot - fw), fw);
        snprintf(name, sizeof name, "%s", dot + 1);
        return resolve(dll, name, m);
    }
    return m->base + f;
}

static struct module *load_dll(const char *name, struct module *from, char *why, size_t whylen);

/* Where an import's code lives: Mercury's own DLL for system names, otherwise the program's own DLL. */
static void *resolve(const char *dll, const char *fn, struct module *from) {
    if (is_system(dll)) return mnw_lookup(dll, fn);
    char why[512]; struct module *m = load_dll(dll, from, why, sizeof why);
    return m ? pe_export(m, fn) : NULL;
}

/* ---------- imports ---------- */

static const char *thunk_name(struct module *m, uint64_t v, char *buf) {
    if (v & (1ULL << 63)) { sprintf(buf, "#%u", (unsigned)(v & 0xFFFF)); return buf; }
    return (const char *)(m->base + (uint32_t)v + 2);
}

static void add_dep(struct module *m, const char *dll) {
    if (is_system(dll)) return;
    struct module *d = module_by_name(dll);
    if (!d || d == m) return;
    for (int i = 0; i < m->ndeps; i++) if (m->deps[i] == d) return;
    m->deps = realloc(m->deps, sizeof *m->deps * (size_t)(m->ndeps + 1)); m->deps[m->ndeps++] = d;
}

static void bind(struct module *m, const char *dll, const char *fn, uint64_t *slot) {
    import_count++;
    void *f = resolve(dll, fn, m);
    if (check_only) {
        static int printed;
        if (check_json) printf("%s{\"module\":\"%s\",\"dll\":\"%s\",\"fn\":\"%s\",\"native\":%s,\"from\":\"%s\"}", printed++ ? "," : "",
                               m->name, dll, fn, f ? "true" : "false", is_system(dll) ? "mercury" : "program");
        else printf("%s %s: %s!%s\n", f ? "yes" : " no", m->name, dll, fn);
    }
    if (!f) { missing_count++; f = missing_stub(dll, fn); }
    *slot = (uint64_t)f;
}

static void bind_imports(struct module *m) {
    char ord[16];
    uint32_t rva = dir_rva(m, 1, NULL);
    for (uint8_t *d = rva ? m->base + rva : NULL; d && (U32(d) || U32(d + 12) || U32(d + 16)); d += 20) {
        const char *dll = (const char *)m->base + U32(d + 12);
        uint64_t *names = (uint64_t *)(m->base + (U32(d) ? U32(d) : U32(d + 16))), *iat = (uint64_t *)(m->base + U32(d + 16));
        for (int i = 0; names[i]; i++) bind(m, dll, thunk_name(m, names[i], ord), &iat[i]);
        add_dep(m, dll);
    }
    /* delay-loaded imports are bound now too, so they never need resolving mid-run */
    rva = dir_rva(m, 13, NULL);
    for (uint8_t *d = rva ? m->base + rva : NULL; d && U32(d + 4); d += 32) {
        const char *dll = (const char *)m->base + U32(d + 4);
        uint64_t *names = (uint64_t *)(m->base + U32(d + 16)), *iat = (uint64_t *)(m->base + U32(d + 12));
        for (int i = 0; names[i]; i++) bind(m, dll, thunk_name(m, names[i], ord), &iat[i]);
        if (U32(d + 8)) {
            struct module *dm = is_system(dll) ? NULL : module_by_name(dll);
            *(void **)(m->base + U32(d + 8)) = dm ? (void *)dm->base : (void *)mnw_find_dll(dll);
        }
        add_dep(m, dll);
    }
    m->state = 2;
}

void *mnw_resolve_delay(uint8_t *image, const void *desc, void **thunk) {
    const uint8_t *d = desc; char ord[16];
    struct module *m = module_by_base(image);
    if (!m) return NULL;
    uint64_t *iat = (uint64_t *)(image + U32(d + 12)), *names = (uint64_t *)(image + U32(d + 16));
    size_t i = (uint64_t *)thunk - iat;
    const char *dll = (const char *)image + U32(d + 4), *fn = thunk_name(m, names[i], ord);
    void *f = resolve(dll, fn, m);
    if (!f) f = missing_stub(dll, fn);
    *thunk = f; return f;
}

static struct module *load_dll(const char *name, struct module *from, char *why, size_t whylen) {
    struct module *m = module_by_name(name);
    if (m) return m;
    char *path = search(name, from);
    if (!path) { snprintf(why, whylen, "%s wasn't found next to the program", name); return NULL; }
    m = map_image(path, why, whylen); free(path);
    if (!m) return NULL;
    bind_imports(m);
    protect(m);
    return m;
}

/* ---------- start-up: TLS, DllMain ---------- */

/* One recursive lock around loading, unloading and DllMain calls, like Windows' loader lock. */
static pthread_mutex_t loader_lock = PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP;
#define LOCK() pthread_mutex_lock(&loader_lock)
#define UNLOCK() pthread_mutex_unlock(&loader_lock)

static void *tls_block(struct module *m) {
    uint8_t *t = m->base + dir_rva(m, 9, NULL);
    uint64_t start = U64(t), end = U64(t + 8); uint32_t zero = U32(t + 32);
    uint8_t *block = calloc(1, end - start + zero + 16);
    memcpy(block, (void *)start, end - start);
    return block;
}

static void tls_setup(struct module *m) {
    uint32_t rva = dir_rva(m, 9, NULL);
    if (!rva || m->tls_index >= 0) return;
    uint64_t index = U64(m->base + rva + 16);
    if (next_tls >= 64) die("too many program parts with thread-local data");
    m->tls_index = next_tls++;
    tls_slots[m->tls_index] = tls_block(m);
    if (index) *(uint32_t *)index = (uint32_t)m->tls_index;
    mnw_threads_tls_refresh();   /* threads already running get a block for a DLL loaded later, as on Windows */
}

/* Every thread has its own copy of each module's thread-local data. */
void mnw_tls_fill(void **slots) {
    LOCK();
    for (struct module *m = modules; m; m = m->next) if (m->tls_index >= 0 && !slots[m->tls_index]) slots[m->tls_index] = tls_block(m);
    UNLOCK();
}
void mnw_tls_release(void **slots) { for (int i = 0; i < 64; i++) free(slots[i]); free(slots); }
void **mnw_main_tls(void) { return tls_slots; }

static void tls_callbacks(struct module *m, DWORD reason) {
    uint32_t rva = dir_rva(m, 9, NULL);
    if (!rva) return;
    uint64_t cb = U64(m->base + rva + 24);
    for (uint64_t *f = cb ? (uint64_t *)cb : NULL; f && *f; f++) ((void (WINAPI *)(void *, DWORD, void *))*f)(m->base, reason, NULL);
}

/* Dependencies first, as Windows does; static loads pass a non-NULL reserved pointer to DllMain. */
static int initialise(struct module *m, int is_static) {
    if (m->state >= 3) return 1;
    m->state = 3;
    for (int i = 0; i < m->ndeps; i++) if (!initialise(m->deps[i], is_static)) return 0;
    tls_setup(m);
    if (!m->dll) return 1;
    tls_callbacks(m, 1);
    uint32_t entry = U32(m->opt + 16);
    if (entry && !((BOOL (WINAPI *)(void *, DWORD, void *))(m->base + entry))(m->base, 1, is_static ? (void *)1 : NULL)) {
        fprintf(stderr, "mnw: %s failed to start (its DllMain returned FALSE).\n", m->name);
        return 0;
    }
    if (ninit < 512) init_order[ninit++] = m;
    return 1;
}

/* DLL_THREAD_ATTACH (2) in start-up order, DLL_THREAD_DETACH (3) in reverse; the .exe's TLS callbacks too. */
void mnw_thread_notify(DWORD reason) {
    LOCK();
    if (reason == 3 && exe_mod) tls_callbacks(exe_mod, reason);
    for (int k = 0; k < ninit; k++) {
        struct module *m = init_order[reason == 2 ? k : ninit - 1 - k];
        if (m->quiet) continue;
        uint32_t entry = U32(m->opt + 16);
        tls_callbacks(m, reason);
        if (entry) ((BOOL (WINAPI *)(void *, DWORD, void *))(m->base + entry))(m->base, reason, NULL);
    }
    if (reason == 2 && exe_mod) tls_callbacks(exe_mod, reason);
    UNLOCK();
}
/* As on Windows, a DLL with static thread-local data keeps its thread notifications: they set that data up. */
int mnw_disable_thread_calls(void *h) { struct module *m = module_by_base(h); if (!m) return 0; if (m->tls_index < 0) m->quiet = 1; return 1; }
uint64_t mnw_stack_reserve(void) { return exe_mod ? U64(exe_mod->opt + 72) : 1 << 20; }

void mnw_detach_all(void) {
    static int done;
    LOCK();
    if (done) { UNLOCK(); return; }
    done = 1;
    while (ninit) {
        struct module *m = init_order[--ninit]; uint32_t entry = U32(m->opt + 16);
        tls_callbacks(m, 0);
        if (entry) ((BOOL (WINAPI *)(void *, DWORD, void *))(m->base + entry))(m->base, 0, (void *)1);
    }
    UNLOCK();
}

/* ---------- what kernel32 needs from the loader ---------- */

void *mnw_module_handle(const char *name) {
    if (!name) return mnw_image;
    if (is_system(name)) return (void *)mnw_find_dll(name);
    struct module *m = module_by_name(name);
    return m ? m->base : NULL;
}

static void *load_library(const char *name, int is_path);
void *mnw_load_library(const char *name, int is_path) { LOCK(); void *h = load_library(name, is_path); UNLOCK(); return h; }
static void *load_library(const char *name, int is_path) {
    if (!is_path && is_system(name)) { void *h = (void *)mnw_find_dll(name); if (!h) mnw_set_last_error(ERROR_MOD_NOT_FOUND); return h; }
    struct module *m = module_by_name(name);
    if (m) { m->refs++; return m->base; }
    char why[512];
    if (is_path) {
        m = map_image(name, why, sizeof why);
        if (m) { bind_imports(m); protect(m); }
    }
    else m = load_dll(name, exe_mod, why, sizeof why);
    if (!m) { mnw_set_last_error(ERROR_MOD_NOT_FOUND); return NULL; }
    if (!initialise(m, 0)) { mnw_set_last_error(1114); return NULL; }   /* ERROR_DLL_INIT_FAILED */
    return m->base;
}

int mnw_free_library(void *h) {
    LOCK();
    struct module *m = module_by_base(h);
    if (m && m->refs > 0) m->refs--;
    UNLOCK();   /* kept mapped: unloading code a program may still point into is the riskier choice */
    return 1;
}

void *mnw_proc_address(void *h, const char *name) {
    char ord[16];
    if ((uintptr_t)name < 0x10000) { snprintf(ord, sizeof ord, "#%u", (unsigned)(uintptr_t)name); name = ord; }
    struct module *m = module_by_base(h);
    if (m) return pe_export(m, name);
    for (int d = 0; DLLS[d]; d++) if ((void *)DLLS[d] == h) return mnw_lookup(DLLS[d]->name, name);
    return NULL;
}

/* The Windows path of a module: Z: plus its Mercury path, or the system folder for Mercury's own DLLs. */
char *mnw_module_path(void *h) {
    struct module *m = h ? module_by_base(h) : exe_mod; char *r = NULL;
    if (m) { if (asprintf(&r, "Z:%s", m->path) < 0) return NULL; }
    else for (int d = 0; DLLS[d]; d++) if ((void *)DLLS[d] == h && asprintf(&r, "C:/windows/system32/%s", DLLS[d]->name) < 0) return NULL;
    if (r) for (char *p = r; *p; p++) if (*p == '/') *p = '\\';
    return r;
}

/* ---------- resources and language ---------- */

/* Windows primary language ids for the languages Mercury ships */
unsigned mnw_language(void) {
    static const struct { const char *code; unsigned id; } L[] = {
        {"ar", 0x01}, {"bg", 0x02}, {"ca", 0x03}, {"zh", 0x04}, {"cs", 0x05}, {"da", 0x06}, {"de", 0x07}, {"el", 0x08}, {"en", 0x09},
        {"es", 0x0A}, {"fi", 0x0B}, {"fr", 0x0C}, {"he", 0x0D}, {"hu", 0x0E}, {"it", 0x10}, {"ja", 0x11}, {"ko", 0x12}, {"nl", 0x13},
        {"nb", 0x14}, {"no", 0x14}, {"pl", 0x15}, {"pt", 0x16}, {"ro", 0x18}, {"ru", 0x19}, {"hr", 0x1A}, {"sk", 0x1B}, {"sv", 0x1D},
        {"th", 0x1E}, {"tr", 0x1F}, {"uk", 0x22}, {"vi", 0x2A}, {NULL, 0} };
    const char *v = getenv("LC_ALL");
    if (!v || !*v) v = getenv("LC_MESSAGES");
    if (!v || !*v) v = getenv("LANG");
    if (!v || !*v) return 0x09;
    for (int i = 0; L[i].code; i++) if (!strncmp(v, L[i].code, 2)) return L[i].id;
    return 0x09;
}

const void *mnw_resource(uint8_t *image, unsigned type, unsigned id, uint32_t *size) {
    uint8_t *o = image + U32(image + U32(image + 0x3C) + 24 + 112 + 8 * 2);
    if (o == image) return NULL;
    uint8_t *dir = o; unsigned want[3] = { type, id, 0 };
    for (int level = 0; level < 3; level++) {
        unsigned named = U16(dir + 12), ids = U16(dir + 14); uint8_t *e = dir + 16, *hit = NULL;
        if (level == 2) {   /* the person's language, else English, else the first one the program ships */
            unsigned want_lang = mnw_language(), best = 0;
            for (unsigned i = 0; i < named + ids; i++, e += 8) {
                unsigned l = U32(e) & 0x3FF, score = l == want_lang ? 3 : l == 0x09 ? 2 : !hit ? 1 : 0;
                if (score > best) { best = score; hit = e; }
            }
        }
        else for (unsigned i = 0; i < named + ids; i++, e += 8)
            if (!(U32(e) & 0x80000000) && U32(e) == want[level]) { hit = e; break; }
        if (!hit) return NULL;
        uint32_t off = U32(hit + 4);
        if (level < 2) { if (!(off & 0x80000000)) return NULL; dir = o + (off & 0x7FFFFFFF); }
        else { while (off & 0x80000000) { uint8_t *sub = o + (off & 0x7FFFFFFF); off = U32(sub + 16 + 4); } uint8_t *data = o + off; *size = U32(data + 4); return image + U32(data); }
    }
    return NULL;
}

/* ---------- the process: TEB, PEB, crash reports ---------- */

/* What the user sees when nothing in the program handled an exception. */
void mnw_crash_report(DWORD code, void *addr, void *touch, int sig) {
    uint64_t rip = (uint64_t)addr;
    struct module *m = module_at(rip);
    char msg[512], what[64]; int n;
    if (sig) snprintf(what, sizeof what, "crashed (signal %d)", sig);
    else snprintf(what, sizeof what, "raised exception 0x%08X", code);
    if (m) n = snprintf(msg, sizeof msg, "mnw: the program %s in %s at offset 0x%lx", what, m->name, (unsigned long)(rip - (uint64_t)m->base));
    else n = snprintf(msg, sizeof msg, "mnw: the program %s at %p, outside its own code", what, addr);
    if (sig) n += snprintf(msg + n, sizeof msg - (size_t)n, ", touching %p.\n", touch);
    else n += snprintf(msg + n, sizeof msg - (size_t)n, ", and nothing handled it.\n");
    if (write(2, msg, (size_t)n) < 0) {}
}

static void process(void) {
    uint8_t *teb = calloc(1, 0x2000), *peb = calloc(1, 0x1000), *params = calloc(1, 0x400);
    pthread_attr_t at; void *lo = NULL; size_t sz = 0;
    if (!pthread_getattr_np(pthread_self(), &at)) { pthread_attr_getstack(&at, &lo, &sz); pthread_attr_destroy(&at); }
    if (!lo) { char here; uint64_t top = ((uint64_t)&here + 0xFFFF) & ~0xFFFFULL; sz = 8 << 20; lo = (void *)(top - sz); }
    *(uint64_t *)(teb + 0x08) = (uint64_t)lo + sz;   /* stack base */
    *(uint64_t *)(teb + 0x10) = (uint64_t)lo;        /* stack limit */
    *(uint64_t *)(teb + 0x30) = (uint64_t)teb;
    *(uint64_t *)(teb + 0x40) = (uint64_t)getpid();
    *(uint64_t *)(teb + 0x48) = (uint64_t)gettid();
    *(uint64_t *)(teb + 0x58) = (uint64_t)tls_slots;
    *(uint64_t *)(teb + 0x60) = (uint64_t)peb;
    *(uint64_t *)(peb + 0x10) = (uint64_t)mnw_image;
    *(uint64_t *)(peb + 0x20) = (uint64_t)params;
    *(uint64_t *)(peb + 0x30) = 1;   /* the process heap handle */
    if (syscall(SYS_arch_prctl, ARCH_SET_GS, teb)) die("couldn't set up the thread block");
    mnw_seh_init();
    process_ready = 1;
}

int main(int argc, char **argv) {
    int a = 1;
    if (a < argc && !strcmp(argv[a], "--check")) { check_only = 1; a++; if (a < argc && !strcmp(argv[a], "--json")) { check_json = 1; a++; } }
    if (a >= argc) { fprintf(stderr, "usage: mnw [--check [--json]] program.exe [arguments]\n       mnw --load dll [function|#ordinal] [--call-string]\n"); return 2; }
    tls_slots = calloc(64, sizeof(void *));
    if (!strcmp(argv[a], "--load")) {   /* developers: load a DLL the way LoadLibrary does, and look up one export */
        if (a + 1 >= argc) return 2;
        mnw_argc = argc - a - 1; mnw_argv = argv + a + 1;
        process();
        void *h = mnw_load_library(argv[a + 1], strchr(argv[a + 1], '/') != NULL);
        if (!h) die("couldn't load it (it isn't there, isn't 64-bit, or its DllMain failed)");
        char *p = mnw_module_path(h); printf("loaded %s\n", p); free(p);
        if (a + 2 < argc) {
            const char *fn = argv[a + 2];
            void *f = mnw_proc_address(h, fn[0] == '#' ? (const char *)(uintptr_t)strtoul(fn + 1, NULL, 10) : fn);
            if (!f) die("no such export");
            struct module *m = module_at((uint64_t)f);
            printf("%s is at %s+0x%lx\n", fn, m ? m->name : "?", m ? (unsigned long)((uint8_t *)f - m->base) : 0UL);
            if (a + 3 < argc && !strcmp(argv[a + 3], "--call-string")) printf("it returns \"%s\"\n", ((const char *(WINAPI *)(void))f)());
        }
        mnw_detach_all();
        return 0;
    }
    char why[512];
    exe_mod = map_image(argv[a], why, sizeof why);
    if (!exe_mod) die(why);
    mnw_image = exe_mod->base;
    if (check_json) printf("{\"imports\":[");
    bind_imports(exe_mod);
    if (check_only) {
        int own = 0; for (struct module *m = modules; m; m = m->next) own += m != exe_mod;
        if (check_json) {
            printf("],\"dlls\":[");
            int first = 1; for (struct module *m = modules; m; m = m->next) if (m != exe_mod) { printf("%s\"%s\"", first ? "" : ",", m->name); first = 0; }
            printf("],\"total\":%d,\"missing\":%d}\n", import_count, missing_count);
        }
        else printf("%d of %d imported functions are implemented by Mercury%s.\n", import_count - missing_count, import_count,
                    own ? " or the program's own DLLs" : "");
        return missing_count ? 1 : 0;
    }
    protect(exe_mod);

    mnw_argc = argc - a; mnw_argv = argv + a;
    mnw_exe = exe_mod->path;
    if (asprintf(&mnw_argv[0], "Z:%s", mnw_exe) < 0) die("out of memory");   /* programs see their own Windows path */
    for (char *p = mnw_argv[0]; *p; p++) if (*p == '/') *p = '\\';
    process();
    if (!initialise(exe_mod, 1)) { fprintf(stderr, "mnw: a DLL the program needs failed to start.\n"); return 121; }
    tls_callbacks(exe_mod, 1);
    int rc = ((int (WINAPI *)(void))(exe_mod->base + U32(exe_mod->opt + 16)))();
    mnw_detach_all();
    fflush(NULL);
    return rc;
}
