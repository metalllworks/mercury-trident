/* A DLL with no C runtime and no thread-local data, so DisableThreadLibraryCalls takes effect. */
#include <windows.h>
static volatile LONG attaches;
BOOL WINAPI entry(HINSTANCE h, DWORD reason, void *reserved) {
    if (reason == DLL_PROCESS_ATTACH) DisableThreadLibraryCalls(h);
    if (reason == DLL_THREAD_ATTACH) InterlockedIncrement(&attaches);
    return TRUE;
}
__declspec(dllexport) LONG quiet_attaches(void) { return attaches; }
