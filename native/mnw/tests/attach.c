/* Checks that DLLs hear about threads starting and ending, and keep thread-local data per thread. */
#include <windows.h>
#include <stdio.h>
__declspec(dllimport) void counts(LONG *, LONG *, LONG *);
__declspec(dllimport) int bump(int);
__declspec(dllimport) void quiet(void);
__declspec(dllimport) LONG quiet_attaches(void);
static int fails;
#define CHECK(name, cond, ...) do { if (cond) printf("ok %s\n", name); else { printf("FAIL %s: ", name); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)
static DWORD WINAPI worker(void *p) { return (DWORD)bump((int)(INT_PTR)p); }
int main(void) {
    LONG p, a, d; HANDLE h[4]; DWORD code;
    counts(&p, &a, &d);
    CHECK("DLL_PROCESS_ATTACH came once, before main", p == 1 && a == 0 && d == 0, "%ld %ld %ld", p, a, d);
    for (int i = 0; i < 4; i++) h[i] = CreateThread(NULL, 0, worker, (void *)(INT_PTR)(i + 1), 0, NULL);
    WaitForMultipleObjects(4, h, TRUE, INFINITE);
    counts(&p, &a, &d);
    CHECK("each thread brings DLL_THREAD_ATTACH and DLL_THREAD_DETACH", a == 4 && d == 4, "%ld %ld", a, d);
    int ok = 1; for (int i = 0; i < 4; i++) { GetExitCodeThread(h[i], &code); ok &= code == (DWORD)(4 + i); CloseHandle(h[i]); }
    CHECK("the DLL's thread-local data is per thread", ok && bump(0) == 3, "");
    quiet();
    h[0] = CreateThread(NULL, 0, worker, (void *)1, 0, NULL); WaitForSingleObject(h[0], INFINITE); CloseHandle(h[0]);
    counts(&p, &a, &d);
    CHECK("a DLL with thread-local data keeps its notifications, as on Windows", a == 5 && d == 5, "%ld %ld", a, d);
    CHECK("DisableThreadLibraryCalls stops them for a DLL without", quiet_attaches() == 0, "%ld", quiet_attaches());
    printf("%d failed\n", fails);
    return fails;
}
