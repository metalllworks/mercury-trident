/* Windows x64 structured exception handling: the structures exactly as Windows lays them out, and what
   k32except.c (dispatch, unwinding) and crtexcept.c (the C and C++ language handlers) share. */
#pragma once
#include <stddef.h>
#include "mnw.h"

typedef struct { uint64_t Low; int64_t High; } M128A;

typedef struct __attribute__((aligned(16))) CONTEXT {
    uint64_t P1Home, P2Home, P3Home, P4Home, P5Home, P6Home;
    DWORD ContextFlags, MxCsr;
    uint16_t SegCs, SegDs, SegEs, SegFs, SegGs, SegSs;
    DWORD EFlags;
    uint64_t Dr0, Dr1, Dr2, Dr3, Dr6, Dr7;
    uint64_t Rax, Rcx, Rdx, Rbx, Rsp, Rbp, Rsi, Rdi, R8, R9, R10, R11, R12, R13, R14, R15;   /* Windows register numbers 0-15 */
    uint64_t Rip;
    struct {   /* XMM_SAVE_AREA32: the fxsave layout */
        uint16_t ControlWord, StatusWord; uint8_t TagWord, Reserved1; uint16_t ErrorOpcode;
        DWORD ErrorOffset; uint16_t ErrorSelector, Reserved2; DWORD DataOffset; uint16_t DataSelector, Reserved3;
        DWORD MxCsr, MxCsr_Mask;
        M128A FloatRegisters[8], Xmm[16];
        uint8_t Reserved4[96];
    } FltSave;
    M128A VectorRegister[26];
    uint64_t VectorControl, DebugControl, LastBranchToRip, LastBranchFromRip, LastExceptionToRip, LastExceptionFromRip;
} CONTEXT;
_Static_assert(sizeof(CONTEXT) == 1232, "CONTEXT");
_Static_assert(offsetof(CONTEXT, Rax) == 0x78 && offsetof(CONTEXT, Rip) == 0xF8 && offsetof(CONTEXT, FltSave) == 0x100, "CONTEXT");
#define GPR(c) (&(c)->Rax)

#define CONTEXT_AMD64 0x100000
#define CONTEXT_CONTROL (CONTEXT_AMD64 | 1)
#define CONTEXT_INTEGER (CONTEXT_AMD64 | 2)
#define CONTEXT_SEGMENTS (CONTEXT_AMD64 | 4)
#define CONTEXT_FLOATING_POINT (CONTEXT_AMD64 | 8)
#define CONTEXT_DEBUG_REGISTERS (CONTEXT_AMD64 | 0x10)
#define CONTEXT_FULL (CONTEXT_CONTROL | CONTEXT_INTEGER | CONTEXT_FLOATING_POINT)

typedef struct EXCEPTION_RECORD {
    DWORD ExceptionCode, ExceptionFlags;
    struct EXCEPTION_RECORD *ExceptionRecord;
    void *ExceptionAddress;
    DWORD NumberParameters;
    uint64_t ExceptionInformation[15];
} EXCEPTION_RECORD;
_Static_assert(sizeof(EXCEPTION_RECORD) == 0x98, "EXCEPTION_RECORD");

typedef struct { EXCEPTION_RECORD *ExceptionRecord; CONTEXT *ContextRecord; } EXCEPTION_POINTERS;
typedef struct { DWORD BeginAddress, EndAddress, UnwindData; } RUNTIME_FUNCTION;

struct DISPATCHER_CONTEXT;
typedef int (WINAPI *EXCEPTION_ROUTINE)(EXCEPTION_RECORD *, void *frame, CONTEXT *, struct DISPATCHER_CONTEXT *);
typedef struct DISPATCHER_CONTEXT {
    uint64_t ControlPc, ImageBase;
    RUNTIME_FUNCTION *FunctionEntry;
    uint64_t EstablisherFrame, TargetIp;
    CONTEXT *ContextRecord;
    EXCEPTION_ROUTINE LanguageHandler;
    void *HandlerData, *HistoryTable;
    DWORD ScopeIndex, Fill0;
} DISPATCHER_CONTEXT;

typedef struct { M128A *FloatingContext[16]; uint64_t *IntegerContext[16]; } KNONVOLATILE_CONTEXT_POINTERS;

/* ExceptionFlags */
#define EXCEPTION_NONCONTINUABLE 0x01
#define EXCEPTION_UNWINDING 0x02
#define EXCEPTION_EXIT_UNWIND 0x04
#define EXCEPTION_STACK_INVALID 0x08
#define EXCEPTION_NESTED_CALL 0x10
#define EXCEPTION_TARGET_UNWIND 0x20
#define EXCEPTION_COLLIDED_UNWIND 0x40
#define EXCEPTION_UNWIND (EXCEPTION_UNWINDING | EXCEPTION_EXIT_UNWIND)

/* handler results */
enum { ExceptionContinueExecution, ExceptionContinueSearch, ExceptionNestedException, ExceptionCollidedUnwind };
#define EXCEPTION_EXECUTE_HANDLER 1
#define EXCEPTION_CONTINUE_SEARCH 0
#define EXCEPTION_CONTINUE_EXECUTION (-1)

#define UNW_FLAG_NHANDLER 0
#define UNW_FLAG_EHANDLER 1
#define UNW_FLAG_UHANDLER 2
#define UNW_FLAG_CHAININFO 4

#define STATUS_ACCESS_VIOLATION 0xC0000005u
#define STATUS_IN_PAGE_ERROR 0xC0000006u
#define STATUS_INVALID_HANDLE 0xC0000008u
#define STATUS_NONCONTINUABLE_EXCEPTION 0xC0000025u
#define STATUS_INVALID_DISPOSITION 0xC0000026u
#define STATUS_UNWIND 0xC0000027u
#define STATUS_BAD_STACK 0xC0000028u
#define STATUS_INVALID_UNWIND_TARGET 0xC0000029u
#define STATUS_ILLEGAL_INSTRUCTION 0xC000001Du
#define STATUS_INTEGER_DIVIDE_BY_ZERO 0xC0000094u
#define STATUS_PRIVILEGED_INSTRUCTION 0xC0000096u
#define STATUS_STACK_OVERFLOW 0xC00000FDu
#define STATUS_DATATYPE_MISALIGNMENT 0x80000002u
#define STATUS_BREAKPOINT 0x80000003u
#define STATUS_SINGLE_STEP 0x80000004u
#define STATUS_LONGJUMP 0x80000026u
#define STATUS_UNWIND_CONSOLIDATE 0x80000029u
#define STATUS_STACK_BUFFER_OVERRUN 0xC0000409u
#define STATUS_ASSERTION_FAILURE 0xC0000420u
#define STATUS_FLOAT_MULTIPLE_TRAPS 0xC00002B5u

/* MSVC's jmp_buf on x64 */
struct mnw_jmpbuf { uint64_t Frame, Rbx, Rsp, Rbp, Rsi, Rdi, R12, R13, R14, R15, Rip; DWORD MxCsr; uint16_t FpCsr, Spare; M128A Xmm[10]; };
_Static_assert(sizeof(struct mnw_jmpbuf) == 256 && offsetof(struct mnw_jmpbuf, Xmm) == 0x60, "jmp_buf");

/* k32except.c */
void WINAPI mnw_RtlCaptureContext(CONTEXT *c);
void WINAPI mnw_RtlRestoreContext(CONTEXT *c, EXCEPTION_RECORD *rec);
void WINAPI mnw_RaiseException(DWORD code, DWORD flags, DWORD n, const uint64_t *args);
void WINAPI mnw_RtlUnwindEx(void *frame, void *ip, EXCEPTION_RECORD *rec, void *retval, CONTEXT *ctx, void *history);
RUNTIME_FUNCTION *WINAPI mnw_RtlLookupFunctionEntry(uint64_t pc, uint64_t *base, void *history);
void *WINAPI mnw_RtlPcToFileHeader(void *pc, void **base);
int32_t WINAPI mnw_UnhandledExceptionFilter(EXCEPTION_POINTERS *ep);
void __attribute__((noreturn)) mnw_raise_status(DWORD code, EXCEPTION_RECORD *nested);   /* a noncontinuable exception, raised from the caller */
void mnw_seh_init(void);                                 /* the fault handlers, once the first thread block exists */
void mnw_seh_thread_init(void);                          /* every thread: its own signal stack */
void mnw_seh_thread_done(void);
void mnw_ucontext_to_context(const void *uc, CONTEXT *c, DWORD flags);
void mnw_context_to_ucontext(const CONTEXT *c, void *uc);

/* A call whose frame has a handler written in C, the way ntdll's own helpers have one: fn(a, b) runs, and while it
   is on the stack, g->handler is that frame's language handler (HandlerData is g, EstablisherFrame the call's frame). */
struct mnw_guard { EXCEPTION_ROUTINE handler; };
uint64_t WINAPI mnw_guarded_call(void *fn, uint64_t a, uint64_t b, struct mnw_guard *g);

/* crtexcept.c */
extern const struct mnw_export mnw_crt_except[], mnw_nt_crt_except[];
