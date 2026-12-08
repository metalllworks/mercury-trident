/* A DLL that counts the notifications Windows sends it, with thread-local data of its own. */
#include <windows.h>
static volatile LONG attaches, detaches, process_attach;
/* Thread-local data the way MSVC builds it: a variable in the image's TLS template, found through the TEB's
   ThreadLocalStoragePointer (gs:0x58) and this module's _tls_index. */
extern const IMAGE_TLS_DIRECTORY _tls_used;
extern ULONG _tls_index;
__attribute__((section(".tls$B"))) int mine_template = 3;
static int *mine_ptr(void) {
    char **slots; __asm__("mov %%gs:0x58, %0" : "=r"(slots));
    return (int *)(slots[_tls_index] + ((char *)&mine_template - (char *)_tls_used.StartAddressOfRawData));
}
#define mine (*mine_ptr())
BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, void *reserved) {
    if (reason == DLL_PROCESS_ATTACH) process_attach++;
    if (reason == DLL_THREAD_ATTACH) InterlockedIncrement(&attaches);
    if (reason == DLL_THREAD_DETACH) InterlockedIncrement(&detaches);
    return TRUE;
}
__declspec(dllexport) void counts(LONG *p, LONG *a, LONG *d) { *p = process_attach; *a = attaches; *d = detaches; }
__declspec(dllexport) int bump(int by) { mine += by; return mine; }
__declspec(dllexport) void quiet(void) { DisableThreadLibraryCalls(GetModuleHandleA("attach.dll")); }
