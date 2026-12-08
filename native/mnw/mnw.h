/* Mercury Native Windows: runs Windows x86-64 programs directly on Mercury. The loader maps the .exe itself;
   each Windows DLL it imports is answered by Mercury's own code here, compiled with the Windows calling convention. */
#pragma once
#include <stdint.h>
#include <stddef.h>

#define WINAPI __attribute__((ms_abi))
typedef uint16_t WCHAR;
typedef uint32_t DWORD;
typedef int32_t BOOL;
typedef void *HANDLE;
#define INVALID_HANDLE ((HANDLE)(intptr_t)-1)

struct mnw_export { const char *name; void *fn; };
struct mnw_dll { const char *name; const struct mnw_export *exports; const struct mnw_export *const *more; };   /* more: further tables, NULL-ended */
extern const struct mnw_dll mnw_kernel32, mnw_ucrtbase, mnw_ntdll, mnw_user32, mnw_ws2_32, mnw_iphlpapi, mnw_mswsock;
#define EXPORT(n, f) { n, (void *)(f) }
extern const struct mnw_export mnw_k32_files[], mnw_k32_system[], mnw_crt_io[];

/* loader.c */
extern uint8_t *mnw_image;               /* where the program is mapped */
extern int mnw_argc;
extern char **mnw_argv;
extern char *mnw_exe;                    /* the .exe's Mercury path */                  /* the program's own arguments; argv[0] is the .exe */
void *mnw_lookup(const char *dll, const char *fn);
const struct mnw_dll *mnw_find_dll(const char *name);
unsigned mnw_language(void);
const void *mnw_resource(uint8_t *image, unsigned type, unsigned id, uint32_t *size);
void *mnw_resolve_delay(uint8_t *image, const void *desc, void **thunk);
void *mnw_module_handle(const char *name);           /* GetModuleHandle: NULL means the .exe */
void *mnw_load_library(const char *name, int is_path);
int mnw_free_library(void *h);
void *mnw_proc_address(void *h, const char *name);   /* name may be an ordinal below 0x10000 */
char *mnw_module_path(void *h);                      /* Windows path, malloc'd */
int mnw_is_module(const void *h);                    /* a Windows DLL or the .exe, as opposed to Mercury's own DLLs */
void mnw_detach_all(void);                           /* DLL_PROCESS_DETACH, newest first */
void mnw_thread_notify(DWORD reason);                /* DLL_THREAD_ATTACH / DETACH to every DLL */
int mnw_disable_thread_calls(void *h);
uint64_t mnw_stack_reserve(void);                    /* the .exe's default thread stack size */
void mnw_tls_fill(void **slots);                     /* give a thread its copy of every module's thread-local data */
void mnw_tls_release(void **slots);
void **mnw_main_tls(void);

/* k32thread.c */
void mnw_threads_tls_refresh(void);
void mnw_tls_slot_clear(DWORD index);                /* TlsAlloc: the new slot reads NULL in every thread */
void mnw_obj_release(void *obj);                     /* the last handle to an event, mutex, thread ... closed */
extern const struct mnw_export mnw_k32_thread[], mnw_crt_thread[], mnw_nt_thread[];

/* teb access: the TEB sits at gs:0, like on Windows */
static inline uint8_t *mnw_teb(void) { uint8_t *t; __asm__ volatile("mov %%gs:0x30, %0" : "=r"(t)); return t; }
static inline void mnw_set_last_error(DWORD e) { *(DWORD *)(mnw_teb() + 0x68) = e; }
static inline DWORD mnw_get_last_error(void) { return *(DWORD *)(mnw_teb() + 0x68); }

/* text.c */
size_t mnw_wcslen(const WCHAR *s);
WCHAR *mnw_utf8_to_w(const char *s, long n, size_t *outlen);     /* n < 0: until the NUL */
char *mnw_w_to_utf8(const WCHAR *s, long n, size_t *outlen);
int mnw_format(int wide_out, int wide_fmt, uint64_t opts, const void *fmt, char *ap, void **out, size_t *len);
char *mnw_unix_path(const WCHAR *p);
char *mnw_unix_path_a(const char *p);
char *mnw_windows_path(const char *unix_path);       /* Z:\\... for a Mercury path, malloc'd */
int mnw_crt_errno(int e);                            /* Mercury errno -> the C runtime's numbering */
extern __thread int mnw_errno;

/* handles: Windows HANDLE values map to Mercury files, mappings and the console */
enum { H_FREE, H_FILE, H_MAPPING, H_FIND, H_OBJECT, H_PORT };
struct mnw_handle { int kind; int fd; uint64_t size; void *data; };
HANDLE mnw_handle_new(int kind, int fd, uint64_t size);
struct mnw_handle *mnw_handle_get(HANDLE h);
void mnw_handle_close(HANDLE h);
void mnw_cs_enter(void *cs);
void mnw_cs_leave(void *cs);

/* k32io.c: completion ports and overlapped IO */
extern const struct mnw_export mnw_k32_io[];
void mnw_io_handle_closed(HANDLE h);                 /* cancels the handle's IO and ends its port association */
void mnw_port_close(void *port);                     /* the last handle to a completion port closed */

/* loader.c, for exception dispatch */
int mnw_module_pdata(uint64_t pc, uint64_t *base, const void **pdata, uint32_t *size);   /* 1 if pc is in a PE module */
void mnw_crash_report(DWORD code, void *addr, void *touch, int sig);
void WINAPI mnw_abort(void) __attribute__((noreturn));   /* ucrtbase.c */
extern const struct mnw_export mnw_k32_except[], mnw_nt_except[];

#define ERROR_FILE_NOT_FOUND 2
#define ERROR_PATH_NOT_FOUND 3
#define ERROR_ACCESS_DENIED 5
#define ERROR_INVALID_HANDLE 6
#define ERROR_HANDLE_EOF 38
#define ERROR_NOT_ENOUGH_MEMORY 8
#define ERROR_INVALID_PARAMETER 87
#define ERROR_INSUFFICIENT_BUFFER 122
#define ERROR_NEGATIVE_SEEK 131
#define ERROR_ALREADY_EXISTS 183
#define ERROR_FILE_EXISTS 80
#define ERROR_BUFFER_OVERFLOW 111
#define ERROR_PROC_NOT_FOUND 127
#define ERROR_MOD_NOT_FOUND 126
