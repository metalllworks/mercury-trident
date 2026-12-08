/* Windows thread and synchronisation checks, built with MinGW and run under mnw (and, to compare, Wine or Windows).
   Prints one line per check: "ok name" or "FAIL name: detail". Exit code is the number of failures. */
#include <windows.h>
#include <process.h>
#include <stdio.h>

static int fails;
#define CHECK(name, cond, ...) do { if (cond) printf("ok %s\n", name); else { printf("FAIL %s: ", name); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)

static volatile LONG counter;
static CRITICAL_SECTION cs;
static SRWLOCK srw = SRWLOCK_INIT;
static CONDITION_VARIABLE cv = CONDITION_VARIABLE_INIT;
static int queue_items, produced, consumed;
static long long srw_total;

static DWORD WINAPI add_many(void *p) { for (int i = 0; i < 100000; i++) InterlockedIncrement(&counter); return (DWORD)(INT_PTR)p; }
static DWORD WINAPI cs_many(void *p) { for (int i = 0; i < 50000; i++) { EnterCriticalSection(&cs); counter++; LeaveCriticalSection(&cs); } return 0; }
static DWORD WINAPI srw_many(void *p) {
    for (int i = 0; i < 20000; i++) {
        if (i % 4) { AcquireSRWLockShared(&srw); volatile long long x = srw_total; (void)x; ReleaseSRWLockShared(&srw); }
        else { AcquireSRWLockExclusive(&srw); srw_total++; ReleaseSRWLockExclusive(&srw); }
    }
    return 0;
}
static DWORD WINAPI producer(void *p) {
    for (int i = 0; i < 10000; i++) { AcquireSRWLockExclusive(&srw); queue_items++; produced++; ReleaseSRWLockExclusive(&srw); WakeConditionVariable(&cv); }
    return 0;
}
static DWORD WINAPI consumer(void *p) {
    for (int i = 0; i < 10000; i++) {
        AcquireSRWLockExclusive(&srw);
        while (!queue_items) SleepConditionVariableSRW(&cv, &srw, INFINITE, 0);
        queue_items--; consumed++;
        ReleaseSRWLockExclusive(&srw);
    }
    return 0;
}
static HANDLE ev_go, ev_done, sem, mtx;
static DWORD WINAPI wait_go(void *p) { WaitForSingleObject(ev_go, INFINITE); InterlockedIncrement(&counter); SetEvent(ev_done); return 0; }
static DWORD WINAPI sem_worker(void *p) { WaitForSingleObject(sem, INFINITE); InterlockedIncrement(&counter); return 0; }
static DWORD WINAPI hold_mutex_and_quit(void *p) { WaitForSingleObject(mtx, INFINITE); return 0; }
static DWORD WINAPI spin(void *p) { for (;;) { InterlockedIncrement(&counter); } return 0; }
static DWORD WINAPI quit_early(void *p) { ExitThread(42); return 1; }
static unsigned __stdcall crt_thread(void *p) { return 7; }
static INIT_ONCE once = INIT_ONCE_STATIC_INIT; static volatile LONG once_runs;
static BOOL CALLBACK once_fn(PINIT_ONCE o, void *param, void **ctx) { InterlockedIncrement(&once_runs); Sleep(20); *ctx = (void *)0x1230; return TRUE; }
static DWORD WINAPI once_user(void *p) { void *c; InitOnceExecuteOnce(&once, once_fn, NULL, &c); return c == (void *)0x1230; }
static volatile LONG addr_value;
static DWORD WINAPI addr_waker(void *p) { Sleep(30); InterlockedExchange(&addr_value, 1); WakeByAddressAll((void *)&addr_value); return 0; }
static DWORD fls_index; static volatile LONG fls_freed;
static void WINAPI fls_cb(void *v) { if (v == (void *)0x55) InterlockedIncrement(&fls_freed); }
static DWORD WINAPI fls_user(void *p) { FlsSetValue(fls_index, (void *)0x55); return 0; }
static DWORD tls_index;
static DWORD WINAPI tls_user(void *p) { if (TlsGetValue(tls_index)) return 1; TlsSetValue(tls_index, p); Sleep(10); return TlsGetValue(tls_index) == p ? 0 : 2; }
static volatile LONG apc_ran;
static void CALLBACK apc_fn(ULONG_PTR v) { apc_ran = (LONG)v; }
static __thread int per_thread = 5;
static DWORD WINAPI thread_local_user(void *p) { per_thread += (int)(INT_PTR)p; Sleep(10); return per_thread; }
typedef struct { SLIST_ENTRY e; int v; } __attribute__((aligned(16))) node;
static SLIST_HEADER slist;
static DWORD WINAPI slist_pusher(void *p) {
    for (int i = 0; i < 1000; i++) { node *n = _aligned_malloc(sizeof *n, 16); n->v = 1; InterlockedPushEntrySList(&slist, &n->e); }
    return 0;
}

int main(void) {
    HANDLE h[8]; DWORD code;
    InitializeCriticalSection(&cs);

    counter = 0;
    for (int i = 0; i < 8; i++) h[i] = CreateThread(NULL, 0, add_many, (void *)(INT_PTR)i, 0, NULL);
    CHECK("8 threads run and are waited for together", WaitForMultipleObjects(8, h, TRUE, 10000) == WAIT_OBJECT_0, "wait failed");
    CHECK("interlocked increments from 8 threads add up", counter == 800000, "%ld", counter);
    GetExitCodeThread(h[5], &code);
    CHECK("a thread's return value is its exit code", code == 5, "%lu", code);
    for (int i = 0; i < 8; i++) CloseHandle(h[i]);

    counter = 0;
    for (int i = 0; i < 4; i++) h[i] = CreateThread(NULL, 0, cs_many, NULL, 0, NULL);
    WaitForMultipleObjects(4, h, TRUE, INFINITE);
    CHECK("a critical section keeps 4 threads apart", counter == 200000, "%ld", counter);
    for (int i = 0; i < 4; i++) CloseHandle(h[i]);

    for (int i = 0; i < 6; i++) h[i] = CreateThread(NULL, 0, srw_many, NULL, 0, NULL);
    WaitForMultipleObjects(6, h, TRUE, INFINITE);
    CHECK("an SRW lock with readers and writers", srw_total == 6 * 5000, "%lld", srw_total);
    for (int i = 0; i < 6; i++) CloseHandle(h[i]);

    h[0] = CreateThread(NULL, 0, consumer, NULL, 0, NULL); h[1] = CreateThread(NULL, 0, producer, NULL, 0, NULL);
    CHECK("a condition variable hands over 10000 items", WaitForMultipleObjects(2, h, TRUE, 20000) == WAIT_OBJECT_0 && consumed == 10000 && produced == 10000, "%d/%d", consumed, produced);
    CloseHandle(h[0]); CloseHandle(h[1]);

    counter = 0;
    ev_go = CreateEventW(NULL, TRUE, FALSE, NULL); ev_done = CreateEventW(NULL, FALSE, FALSE, NULL);
    for (int i = 0; i < 3; i++) h[i] = CreateThread(NULL, 0, wait_go, NULL, 0, NULL);
    Sleep(30);
    CHECK("threads wait on an unset event", counter == 0, "%ld", counter);
    SetEvent(ev_go);
    WaitForMultipleObjects(3, h, TRUE, INFINITE);
    CHECK("a manual-reset event releases every waiter", counter == 3, "%ld", counter);
    CHECK("an auto-reset event is consumed by one wait", WaitForSingleObject(ev_done, 0) == WAIT_OBJECT_0 && WaitForSingleObject(ev_done, 0) == WAIT_TIMEOUT, "");
    for (int i = 0; i < 3; i++) CloseHandle(h[i]);

    DWORD t0 = GetTickCount();
    DWORD r = WaitForSingleObject(ev_done, 100);
    DWORD took = GetTickCount() - t0;
    CHECK("a wait times out on time", r == WAIT_TIMEOUT && took >= 90 && took < 400, "r=%lu took=%lu", r, took);

    counter = 0;
    sem = CreateSemaphoreW(NULL, 0, 10, NULL);
    for (int i = 0; i < 5; i++) h[i] = CreateThread(NULL, 0, sem_worker, NULL, 0, NULL);
    LONG prev = -1;
    ReleaseSemaphore(sem, 3, &prev); Sleep(50);
    CHECK("a semaphore lets exactly 3 through", counter == 3 && prev == 0, "%ld prev=%ld", counter, prev);
    ReleaseSemaphore(sem, 2, NULL);
    WaitForMultipleObjects(5, h, TRUE, INFINITE);
    CHECK("a semaphore refuses to pass its maximum", !ReleaseSemaphore(sem, 11, NULL) && GetLastError() == ERROR_TOO_MANY_POSTS, "%lu", GetLastError());
    for (int i = 0; i < 5; i++) CloseHandle(h[i]);

    mtx = CreateMutexW(NULL, FALSE, NULL);
    h[0] = CreateThread(NULL, 0, hold_mutex_and_quit, NULL, 0, NULL); WaitForSingleObject(h[0], INFINITE); CloseHandle(h[0]);
    CHECK("a mutex whose owner ended comes back abandoned", WaitForSingleObject(mtx, 0) == WAIT_ABANDONED, "");
    CHECK("its new owner can take it again", WaitForSingleObject(mtx, 0) == WAIT_OBJECT_0 && ReleaseMutex(mtx) && ReleaseMutex(mtx), "");
    CHECK("only the owner can release a mutex", !ReleaseMutex(mtx) && GetLastError() == ERROR_NOT_OWNER, "%lu", GetLastError());
    HANDLE named1 = CreateEventW(NULL, TRUE, FALSE, L"MercuryTestEvent"); HANDLE named2 = CreateEventW(NULL, TRUE, FALSE, L"MercuryTestEvent");
    CHECK("a second create of a named event finds the first", named2 && GetLastError() == ERROR_ALREADY_EXISTS, "%lu", GetLastError());
    SetEvent(named1);
    CHECK("both handles are the same event", WaitForSingleObject(named2, 0) == WAIT_OBJECT_0, "");
    HANDLE opened = OpenEventW(EVENT_ALL_ACCESS, FALSE, L"MercuryTestEvent");
    CHECK("OpenEvent finds it by name", opened != NULL, "%lu", GetLastError());
    CHECK("OpenEvent fails for an unknown name", !OpenEventW(EVENT_ALL_ACCESS, FALSE, L"NoSuchMercuryEvent") && GetLastError() == ERROR_FILE_NOT_FOUND, "%lu", GetLastError());

    HANDLE any[2] = { CreateEventW(NULL, FALSE, FALSE, NULL), CreateEventW(NULL, FALSE, TRUE, NULL) };
    CHECK("WaitForMultipleObjects names the one that is set", WaitForMultipleObjects(2, any, FALSE, 0) == WAIT_OBJECT_0 + 1, "");

    h[0] = CreateThread(NULL, 0, quit_early, NULL, 0, NULL); WaitForSingleObject(h[0], INFINITE); GetExitCodeThread(h[0], &code);
    CHECK("ExitThread ends a thread with its code", code == 42, "%lu", code); CloseHandle(h[0]);
    unsigned ctid; uintptr_t ch = _beginthreadex(NULL, 0, crt_thread, NULL, 0, &ctid);
    WaitForSingleObject((HANDLE)ch, INFINITE); GetExitCodeThread((HANDLE)ch, &code);
    CHECK("_beginthreadex", code == 7 && ctid != 0 && ctid != GetCurrentThreadId(), "code %lu id %u main %lu", code, ctid, GetCurrentThreadId()); CloseHandle((HANDLE)ch);

    DWORD stid; h[0] = CreateThread(NULL, 0, add_many, (void *)9, CREATE_SUSPENDED, &stid);
    Sleep(30); GetExitCodeThread(h[0], &code);
    CHECK("CREATE_SUSPENDED holds a thread", code == STILL_ACTIVE, "%lu", code);
    CHECK("GetThreadId matches the id CreateThread gave", GetThreadId(h[0]) == stid, "%lu vs %lu", GetThreadId(h[0]), stid);
    ResumeThread(h[0]); WaitForSingleObject(h[0], INFINITE); GetExitCodeThread(h[0], &code);
    CHECK("ResumeThread lets it run", code == 9, "%lu", code); CloseHandle(h[0]);

    counter = 0;
    h[0] = CreateThread(NULL, 0, spin, NULL, 0, NULL); Sleep(20);
    SuspendThread(h[0]); LONG a = counter; Sleep(50); LONG b = counter;
    CHECK("SuspendThread stops a running thread", a == b && a > 0, "%ld %ld", a, b);
    ResumeThread(h[0]); Sleep(20);
    CHECK("ResumeThread starts it again", counter > b, "%ld", counter);
    TerminateThread(h[0], 77); WaitForSingleObject(h[0], 5000); GetExitCodeThread(h[0], &code);
    CHECK("TerminateThread ends it with the given code", code == 77, "%lu", code); CloseHandle(h[0]);

    for (int i = 0; i < 6; i++) h[i] = CreateThread(NULL, 0, once_user, NULL, 0, NULL);
    WaitForMultipleObjects(6, h, TRUE, INFINITE);
    int all_ctx = 1; for (int i = 0; i < 6; i++) { GetExitCodeThread(h[i], &code); all_ctx &= code == 1; CloseHandle(h[i]); }
    CHECK("InitOnceExecuteOnce runs once for 6 threads and shares its context", once_runs == 1 && all_ctx, "runs=%ld", once_runs);

    h[0] = CreateThread(NULL, 0, addr_waker, NULL, 0, NULL);
    LONG zero = 0; while (addr_value == 0) WaitOnAddress(&addr_value, &zero, sizeof zero, INFINITE);
    CHECK("WaitOnAddress wakes when the value changes", addr_value == 1, ""); WaitForSingleObject(h[0], INFINITE); CloseHandle(h[0]);
    LONG one = 1; t0 = GetTickCount();
    CHECK("WaitOnAddress times out", !WaitOnAddress(&addr_value, &one, sizeof one, 50) && GetLastError() == ERROR_TIMEOUT && GetTickCount() - t0 >= 40, "%lu", GetLastError());

    fls_index = FlsAlloc(fls_cb);
    h[0] = CreateThread(NULL, 0, fls_user, NULL, 0, NULL); WaitForSingleObject(h[0], INFINITE); CloseHandle(h[0]);
    CHECK("a fiber-local callback runs when its thread ends", fls_freed == 1, "%ld", fls_freed);
    tls_index = TlsAlloc(); TlsSetValue(tls_index, (void *)1);
    for (int i = 0; i < 4; i++) h[i] = CreateThread(NULL, 0, tls_user, (void *)(INT_PTR)(i + 10), 0, NULL);
    WaitForMultipleObjects(4, h, TRUE, INFINITE);
    int tls_ok = 1; for (int i = 0; i < 4; i++) { GetExitCodeThread(h[i], &code); tls_ok &= code == 0; CloseHandle(h[i]); }
    CHECK("each thread has its own TLS slot value", tls_ok && TlsGetValue(tls_index) == (void *)1, "");
    for (int i = 0; i < 3; i++) h[i] = CreateThread(NULL, 0, thread_local_user, (void *)(INT_PTR)(i + 1), 0, NULL);
    WaitForMultipleObjects(3, h, TRUE, INFINITE);
    int tl_ok = 1; for (int i = 0; i < 3; i++) { GetExitCodeThread(h[i], &code); tl_ok &= code == (DWORD)(6 + i); CloseHandle(h[i]); }
    CHECK("__thread variables start fresh in each thread", tl_ok && per_thread == 5, "");

    QueueUserAPC(apc_fn, GetCurrentThread(), 99);
    CHECK("an APC runs at the next alertable sleep", SleepEx(1000, TRUE) == WAIT_IO_COMPLETION && apc_ran == 99, "%ld", apc_ran);
    HANDLE tm = CreateWaitableTimerW(NULL, TRUE, NULL); LARGE_INTEGER due; due.QuadPart = -500000;   /* 50 ms */
    SetWaitableTimer(tm, &due, 0, NULL, NULL, FALSE); t0 = GetTickCount();
    CHECK("a waitable timer goes off when due", WaitForSingleObject(tm, 2000) == WAIT_OBJECT_0 && GetTickCount() - t0 >= 40, "");

    HANDLE dup = NULL;
    CHECK("DuplicateHandle turns the current-thread pseudo handle into a real one",
          DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &dup, 0, FALSE, DUPLICATE_SAME_ACCESS) && GetThreadId(dup) == GetCurrentThreadId(), "");

    InitializeSListHead(&slist);
    for (int i = 0; i < 4; i++) h[i] = CreateThread(NULL, 0, slist_pusher, NULL, 0, NULL);
    WaitForMultipleObjects(4, h, TRUE, INFINITE);
    int depth = QueryDepthSList(&slist), popped = 0; PSLIST_ENTRY e;
    while ((e = InterlockedPopEntrySList(&slist))) { popped++; _aligned_free(e); }
    CHECK("an interlocked list takes 4000 pushes from 4 threads", depth == 4000 && popped == 4000, "%d %d", depth, popped);

    printf("%d failed\n", fails);
    return fails;
}
