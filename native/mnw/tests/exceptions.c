/* Exception dispatch in C: vectored and continue handlers, hardware faults turned into exceptions, RaiseException's
   parameters, the unhandled-exception filter, and the unwinding helpers.
   "exceptions.exe filter" ends with an exception nothing handles; its exit status is the exception code's low byte. */
#include <windows.h>
#include <stdio.h>
#include <string.h>

static int failed;
static void check(int ok, const char *what) { printf("%s %s\n", ok ? "ok  " : "FAIL", what); if (!ok) failed = 1; }

static volatile int target;
static EXCEPTION_RECORD seen; static int calls, continue_calls, order[4], norder;

static LONG WINAPI fix_av(EXCEPTION_POINTERS *ep) {
    if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION) return EXCEPTION_CONTINUE_SEARCH;
    seen = *ep->ExceptionRecord; calls++;
    ep->ContextRecord->Rax = (DWORD64)&target;   /* the faulting store runs again, at a good address */
    return EXCEPTION_CONTINUE_EXECUTION;
}
static LONG WINAPI fix_div(EXCEPTION_POINTERS *ep) {
    if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_INT_DIVIDE_BY_ZERO) return EXCEPTION_CONTINUE_SEARCH;
    seen = *ep->ExceptionRecord; calls++;
    ep->ContextRecord->Rcx = 2;
    return EXCEPTION_CONTINUE_EXECUTION;
}
static LONG WINAPI take_raise(EXCEPTION_POINTERS *ep) {
    if (ep->ExceptionRecord->ExceptionCode != 0xE0001234) return EXCEPTION_CONTINUE_SEARCH;
    seen = *ep->ExceptionRecord; calls++; order[norder++] = 1;
    return EXCEPTION_CONTINUE_EXECUTION;
}
static LONG WINAPI pass_first(EXCEPTION_POINTERS *ep) {
    if (ep->ExceptionRecord->ExceptionCode == 0xE0001234) order[norder++] = 0;
    return EXCEPTION_CONTINUE_SEARCH;
}
static LONG WINAPI after(EXCEPTION_POINTERS *ep) {
    if (ep->ExceptionRecord->ExceptionCode == 0xE0001234) { continue_calls++; order[norder++] = 2; }
    return EXCEPTION_CONTINUE_SEARCH;
}
static LONG WINAPI breakpoint(EXCEPTION_POINTERS *ep) {
    if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_BREAKPOINT) return EXCEPTION_CONTINUE_SEARCH;
    seen = *ep->ExceptionRecord; calls++;
    ep->ContextRecord->Rip++;   /* past the int3, which Windows reports at the int3 itself */
    return EXCEPTION_CONTINUE_EXECUTION;
}

static LONG WINAPI last_chance(EXCEPTION_POINTERS *ep) {
    printf("%s the unhandled filter sees 0x%08lX with %lu parameters\n",
           ep->ExceptionRecord->ExceptionCode == 0xE0000001 && ep->ExceptionRecord->NumberParameters == 2 &&
           ep->ExceptionRecord->ExceptionInformation[1] == 99 ? "ok  " : "FAIL",
           ep->ExceptionRecord->ExceptionCode, ep->ExceptionRecord->NumberParameters);
    fflush(stdout);
    return EXCEPTION_EXECUTE_HANDLER;
}
static LONG WINAPI resume_once(EXCEPTION_POINTERS *ep) {
    return ep->ExceptionRecord->ExceptionCode == 0xE0000002 ? EXCEPTION_CONTINUE_EXECUTION : EXCEPTION_CONTINUE_SEARCH;
}

/* spins until something else changes its r12 */
static DWORD WINAPI spin(void *p) {
    unsigned long long out;
    __asm__ volatile("movabs $0x1122334455667788, %%r12\n"
                     "1: pause\n"
                     "cmpq $0x0BADF00D, %%r12\n"
                     "jne 1b\n"
                     "movq %%r12, %0" : "=r"(out) : : "r12", "memory");
    return (DWORD)out;
}

static __attribute__((noinline)) void here(CONTEXT *c) { RtlCaptureContext(c); __asm__ volatile("" ::: "memory"); }

int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "filter")) {
        SetUnhandledExceptionFilter(resume_once);
        RaiseException(0xE0000002, 0, 0, NULL);
        printf("ok   an unhandled filter that says continue resumes the program\n");
        SetUnhandledExceptionFilter(last_chance);
        ULONG_PTR p[2] = { 7, 99 };
        RaiseException(0xE0000001, EXCEPTION_NONCONTINUABLE, 2, p);
        printf("FAIL the program went on after its unhandled exception\n");
        return 0;
    }

    void *v = AddVectoredExceptionHandler(1, fix_av);
    check(v != NULL, "a vectored handler is added");
    __asm__ volatile("movl %1, (%0)" : : "a"((int *)0), "c"(42) : "memory");
    check(calls == 1 && target == 42, "an access violation is caught and the store resumes elsewhere");
    check(seen.ExceptionCode == EXCEPTION_ACCESS_VIOLATION && seen.NumberParameters == 2 &&
          seen.ExceptionInformation[0] == 1 && seen.ExceptionInformation[1] == 0, "the record says it was a write to address 0");
    calls = 0; target = 0;
    __asm__ volatile("movl (%0), %%ecx; movl %%ecx, %1" : : "a"((int *)16), "m"(target) : "ecx", "memory");
    check(calls == 1 && seen.ExceptionInformation[0] == 0 && seen.ExceptionInformation[1] == 16, "a read fault says read, and where");
    check(RemoveVectoredExceptionHandler(v), "the handler is removed");

    v = AddVectoredExceptionHandler(0, fix_div); calls = 0;
    unsigned q, d = 0;
    __asm__ volatile("xorl %%edx, %%edx; divl %%ecx" : "=a"(q), "+c"(d) : "a"(10) : "edx", "memory");
    check(calls == 1 && seen.ExceptionCode == EXCEPTION_INT_DIVIDE_BY_ZERO && q == 5, "dividing by zero is EXCEPTION_INT_DIVIDE_BY_ZERO, and resumable");
    RemoveVectoredExceptionHandler(v);

    void *a = AddVectoredExceptionHandler(0, take_raise), *b = AddVectoredExceptionHandler(1, pass_first);
    void *c = AddVectoredContinueHandler(0, after);
    ULONG_PTR args[3] = { 1, 0x1122334455667788ull, 3 }; calls = 0;
    RaiseException(0xE0001234, 0, 3, args);
    check(calls == 1 && seen.NumberParameters == 3 && seen.ExceptionInformation[1] == 0x1122334455667788ull &&
          seen.ExceptionInformation[2] == 3 && seen.ExceptionFlags == 0, "RaiseException delivers its code, flags and parameters");
    check(seen.ExceptionAddress != NULL, "the exception address is set");
    int wine = GetProcAddress(GetModuleHandleA("ntdll.dll"), "wine_get_version") != NULL;   /* Wine 10 never calls continue handlers */
    if (wine) printf("skip the continue handlers (Wine doesn't call them)\n");
    check(norder >= 2 && order[0] == 0 && order[1] == 1, "the first-added vectored handler runs first");
    if (!wine) check(norder == 3 && order[2] == 2, "the continue handlers run after a handler says continue");
    norder = 0;
    ULONG_PTR many[20] = { 0 }; many[14] = 14; many[15] = 15;
    RaiseException(0xE0001234, 0, 20, many);
    check(seen.NumberParameters == 15 && seen.ExceptionInformation[14] == 14, "more than 15 parameters are cut to 15");
    RemoveVectoredExceptionHandler(a); RemoveVectoredExceptionHandler(b); RemoveVectoredContinueHandler(c);
    if (!wine) check(continue_calls == 2, "the continue handler ran each time");

    v = AddVectoredExceptionHandler(0, breakpoint); calls = 0;
    DebugBreak();
    check(calls == 1 && seen.ExceptionCode == EXCEPTION_BREAKPOINT, "DebugBreak raises EXCEPTION_BREAKPOINT");
    RemoveVectoredExceptionHandler(v);

    void *e = EncodePointer((void *)main);
    check(DecodePointer(e) == (void *)main, "DecodePointer undoes EncodePointer");

    DWORD64 base = 0;
    PRUNTIME_FUNCTION f = RtlLookupFunctionEntry((DWORD64)here, &base, NULL);
    check(f && base == (DWORD64)GetModuleHandleA(NULL) && base + f->BeginAddress == (DWORD64)here, "RtlLookupFunctionEntry finds a function by its address");
    void *img = NULL;
    check(RtlPcToFileHeader((void *)here, &img) == GetModuleHandleA(NULL) && img == GetModuleHandleA(NULL), "RtlPcToFileHeader names the module");
    CONTEXT ctx; here(&ctx);
    DWORD64 at = ctx.Rip;
    f = RtlLookupFunctionEntry(ctx.Rip, &base, NULL);
    void *data; DWORD64 frame;
    RtlVirtualUnwind(0, base, ctx.Rip, f, &ctx, &data, &frame, NULL);
    f = RtlLookupFunctionEntry(ctx.Rip, &base, NULL);
    check(f && base + f->BeginAddress == (DWORD64)main && ctx.Rip != at, "RtlVirtualUnwind steps from a function back into main");
    void *bt[8]; USHORT n = RtlCaptureStackBackTrace(0, 8, bt, NULL);
    f = n ? RtlLookupFunctionEntry((DWORD64)bt[0], &base, NULL) : NULL;
    check(n >= 2 && f && base + f->BeginAddress == (DWORD64)main, "RtlCaptureStackBackTrace starts in its caller");

    HANDLE th = CreateThread(NULL, 0, spin, NULL, 0, NULL);
    Sleep(100);
    check(SuspendThread(th) == 0, "a spinning thread is suspended");
    CONTEXT tc; memset(&tc, 0, sizeof tc); tc.ContextFlags = CONTEXT_FULL;
    check(GetThreadContext(th, &tc) && tc.R12 == 0x1122334455667788ull, "GetThreadContext reads a suspended thread's registers");
    f = RtlLookupFunctionEntry(tc.Rip, &base, NULL);
    check(f && base + f->BeginAddress == (DWORD64)spin, "its Rip is in the loop it was stopped in");
    CONTEXT nc; memset(&nc, 0, sizeof nc); nc.ContextFlags = CONTEXT_INTEGER;
    GetThreadContext(th, &nc); nc.R12 = 0x0BADF00D;
    check(SetThreadContext(th, &nc), "SetThreadContext writes it");
    ResumeThread(th);
    DWORD code = 0;
    check(WaitForSingleObject(th, 5000) == WAIT_OBJECT_0 && GetExitCodeThread(th, &code) && code == 0x0BADF00D,
          "the thread resumes with the register it was given");
    CloseHandle(th);
    memset(&tc, 0, sizeof tc); tc.ContextFlags = CONTEXT_CONTROL;
    char near_;
    check(GetThreadContext(GetCurrentThread(), &tc) && tc.Rsp < (DWORD64)&near_ && (DWORD64)&near_ - tc.Rsp < 0x10000,
          "GetThreadContext on the calling thread gives its own stack");
    return failed;
}
