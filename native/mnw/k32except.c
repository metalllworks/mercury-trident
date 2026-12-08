/* Structured exception handling on Mercury, the Windows x64 way.

   Unwinding follows the .pdata/.xdata unwind information of the .exe and its DLLs (and tables registered at run
   time for JIT code), exactly as ntdll's RtlVirtualUnwind does. Mercury's own code is ELF and carries DWARF call
   frame information instead, so frames of Mercury's DLL functions are unwound from that: an exception thrown in a
   callback can travel through the Mercury function that called it, as it travels through ntdll or user32 on Windows.

   Dispatch is two-pass, as on Windows: vectored handlers, then every frame's language handler from the fault
   upwards; a handler that takes the exception calls RtlUnwindEx, which calls the termination handlers of every frame
   between and restores the target frame's context. A few frames of Mercury's own are recognised by their return
   address and given the meaning their Windows counterparts have: the fault trampoline (KiUserExceptionDispatcher),
   the handler calls (nested exceptions and collided unwinds), the consolidation call (catch blocks running above
   the frames they unwound) and guarded calls (frames with a handler written in C).

   Hardware faults arrive as signals on an alternate signal stack. The handler copies the CONTEXT and EXCEPTION_RECORD
   onto the faulting thread's stack and returns into the fault trampoline there, so dispatch runs as ordinary code
   on the faulting thread, never inside the signal handler. */
#define _GNU_SOURCE
#include <asm/prctl.h>
#include <elf.h>
#include <errno.h>
#include <link.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/random.h>
#include <sys/syscall.h>
#include <ucontext.h>
#include <unistd.h>
#include "seh.h"

#define U64(p) (*(uint64_t *)(p))

/* ---------- assembly: context capture and restore, the entry points that capture their caller, trampolines ----------
   Every trampoline that calls out keeps one pointer at 0x30(%rsp), which the unwinder reads (see step()). */
__asm__(
    ".text\n"
    /* void RtlCaptureContext(CONTEXT *rcx): the caller's registers as at the call, Rip its return address */
    ".globl mnw_RtlCaptureContext\n.type mnw_RtlCaptureContext,@function\nmnw_RtlCaptureContext:\n.cfi_startproc\n"
    "pushfq\n.cfi_adjust_cfa_offset 8\n"
    "movq %rax,0x78(%rcx); movq %rcx,0x80(%rcx); movq %rdx,0x88(%rcx); movq %rbx,0x90(%rcx)\n"
    "leaq 16(%rsp),%rax; movq %rax,0x98(%rcx)\n"
    "movq %rbp,0xa0(%rcx); movq %rsi,0xa8(%rcx); movq %rdi,0xb0(%rcx)\n"
    "movq %r8,0xb8(%rcx); movq %r9,0xc0(%rcx); movq %r10,0xc8(%rcx); movq %r11,0xd0(%rcx)\n"
    "movq %r12,0xd8(%rcx); movq %r13,0xe0(%rcx); movq %r14,0xe8(%rcx); movq %r15,0xf0(%rcx)\n"
    "movq 8(%rsp),%rax; movq %rax,0xf8(%rcx)\n"
    "popq %rax\n.cfi_adjust_cfa_offset -8\n"
    "movl %eax,0x44(%rcx)\n"
    "movw %cs,0x38(%rcx); movw %ds,0x3a(%rcx); movw %es,0x3c(%rcx); movw %fs,0x3e(%rcx); movw %gs,0x40(%rcx); movw %ss,0x42(%rcx)\n"
    "fxsaveq 0x100(%rcx)\n"
    "stmxcsr 0x34(%rcx)\n"
    "movl $0x10000f,0x30(%rcx)\n"
    "movq 0x78(%rcx),%rax\n"
    "ret\n.cfi_endproc\n.size mnw_RtlCaptureContext,.-mnw_RtlCaptureContext\n"

    /* void mnw_restore_regs(CONTEXT *rdi): loads everything and returns into the context with iretq, so the
       flags and the stack switch happen in one instruction and nothing is read from the old stack afterwards */
    ".globl mnw_restore_regs\n.type mnw_restore_regs,@function\nmnw_restore_regs:\n"
    "movq %rdi,%rcx\n"
    "testl $8,0x30(%rcx)\n"
    "jz 1f\n"
    "fxrstorq 0x100(%rcx)\n"
    "ldmxcsr 0x34(%rcx)\n"
    "1:\n"
    "movl %ss,%eax; pushq %rax\n"
    "pushq 0x98(%rcx)\n"
    "movl 0x44(%rcx),%eax; andl $0x0dd5,%eax; orl $0x202,%eax; pushq %rax\n"
    "movl %cs,%eax; pushq %rax\n"
    "pushq 0xf8(%rcx)\n"
    "movq 0x78(%rcx),%rax; movq 0x88(%rcx),%rdx; movq 0x90(%rcx),%rbx; movq 0xa0(%rcx),%rbp\n"
    "movq 0xa8(%rcx),%rsi; movq 0xb0(%rcx),%rdi\n"
    "movq 0xb8(%rcx),%r8; movq 0xc0(%rcx),%r9; movq 0xc8(%rcx),%r10; movq 0xd0(%rcx),%r11\n"
    "movq 0xd8(%rcx),%r12; movq 0xe0(%rcx),%r13; movq 0xe8(%rcx),%r14; movq 0xf0(%rcx),%r15\n"
    "movq 0x80(%rcx),%rcx\n"
    "iretq\n.size mnw_restore_regs,.-mnw_restore_regs\n"

    /* Entry points that capture their caller's context at the call, then hand it to C (System V):
       RaiseException(code, flags, n, args) -> mnw_raise(code, flags, n, args, ctx);
       RtlRaiseException(rec) -> mnw_raise_record(rec, ctx). */
#define CAPTURE_ENTRY(name, target, setup) \
    ".globl " name "\n.type " name ",@function\n" name ":\n.cfi_startproc\n" \
    "subq $0x4f8,%rsp\n.cfi_adjust_cfa_offset 0x4f8\n" \
    "movq %rax,0x98(%rsp); movq %rcx,0xa0(%rsp); movq %rdx,0xa8(%rsp); movq %rbx,0xb0(%rsp)\n" \
    "movq %rbp,0xc0(%rsp); movq %rsi,0xc8(%rsp); movq %rdi,0xd0(%rsp)\n" \
    "movq %r8,0xd8(%rsp); movq %r9,0xe0(%rsp); movq %r10,0xe8(%rsp); movq %r11,0xf0(%rsp)\n" \
    "movq %r12,0xf8(%rsp); movq %r13,0x100(%rsp); movq %r14,0x108(%rsp); movq %r15,0x110(%rsp)\n" \
    "leaq 0x500(%rsp),%rax; movq %rax,0xb8(%rsp)\n" \
    "movq 0x4f8(%rsp),%rax; movq %rax,0x118(%rsp)\n" \
    "pushfq\n.cfi_adjust_cfa_offset 8\npopq %rax\n.cfi_adjust_cfa_offset -8\nmovl %eax,0x64(%rsp)\n" \
    "movw %cs,0x58(%rsp); movw %ds,0x5a(%rsp); movw %es,0x5c(%rsp); movw %fs,0x5e(%rsp); movw %gs,0x60(%rsp); movw %ss,0x62(%rsp)\n" \
    "fxsaveq 0x120(%rsp)\n" \
    "stmxcsr 0x54(%rsp)\n" \
    "movl $0x10000f,0x50(%rsp)\n" \
    setup \
    "call " target "\n" \
    "ud2\n.cfi_endproc\n.size " name ",.-" name "\n"
    CAPTURE_ENTRY("mnw_RaiseException", "mnw_raise",
                  "movl %ecx,%edi; movl %edx,%esi; movl %r8d,%edx; movq %r9,%rcx; leaq 0x20(%rsp),%r8\n")
    CAPTURE_ENTRY("mnw_RtlRaiseException", "mnw_raise_record", "movq %rcx,%rdi; leaq 0x20(%rsp),%rsi\n")

    /* int call_handler(rec, frame, ctx, dispatch, handler): one for dispatch, one for unwinding */
#define CALL_HANDLER(name, ret) \
    ".globl " name "\n.type " name ",@function\n" name ":\n.cfi_startproc\n" \
    "subq $0x38,%rsp\n.cfi_adjust_cfa_offset 0x38\n" \
    "movq %r9,0x30(%rsp)\n" \
    "call *0x60(%rsp)\n" \
    ".globl " ret "\n" ret ":\n" \
    "addq $0x38,%rsp\n.cfi_adjust_cfa_offset -0x38\n" \
    "ret\n.cfi_endproc\n.size " name ",.-" name "\n"
    CALL_HANDLER("mnw_call_handler_d", "mnw_ret_d")
    CALL_HANDLER("mnw_call_handler_u", "mnw_ret_u")

    /* uint64_t call_consolidate(CONTEXT *target, callback, rec): the catch block runs here, above the target frame */
    ".globl mnw_call_consolidate\n.type mnw_call_consolidate,@function\nmnw_call_consolidate:\n.cfi_startproc\n"
    "subq $0x38,%rsp\n.cfi_adjust_cfa_offset 0x38\n"
    "movq %rcx,0x30(%rsp)\n"
    "movq %r8,%rcx\n"
    "call *%rdx\n"
    ".globl mnw_ret_c\nmnw_ret_c:\n"
    "addq $0x38,%rsp\n.cfi_adjust_cfa_offset -0x38\n"
    "ret\n.cfi_endproc\n.size mnw_call_consolidate,.-mnw_call_consolidate\n"

    /* uint64_t mnw_guarded_call(fn, a, b, guard) */
    ".globl mnw_guarded_call\n.type mnw_guarded_call,@function\nmnw_guarded_call:\n.cfi_startproc\n"
    "subq $0x38,%rsp\n.cfi_adjust_cfa_offset 0x38\n"
    "movq %r9,0x30(%rsp)\n"
    "movq %rcx,%rax; movq %rdx,%rcx; movq %r8,%rdx\n"
    "call *%rax\n"
    ".globl mnw_ret_g\nmnw_ret_g:\n"
    "addq $0x38,%rsp\n.cfi_adjust_cfa_offset -0x38\n"
    "ret\n.cfi_endproc\n.size mnw_guarded_call,.-mnw_guarded_call\n"

    /* where a fault resumes: %rsp points at the CONTEXT, the EXCEPTION_RECORD follows it */
    ".globl mnw_fault_tramp\n.type mnw_fault_tramp,@function\nmnw_fault_tramp:\n"
    "movq %rsp,%rdi\n"
    "leaq 0x4d0(%rsp),%rsi\n"
    "call mnw_fault_dispatch\n"
    ".globl mnw_ret_f\nmnw_ret_f:\n"
    "ud2\n.size mnw_fault_tramp,.-mnw_fault_tramp\n"

    ".globl mnw_DebugBreak\n.type mnw_DebugBreak,@function\nmnw_DebugBreak:\nint3\nret\n.size mnw_DebugBreak,.-mnw_DebugBreak\n"
);

void mnw_restore_regs(const CONTEXT *c) __attribute__((noreturn));
void WINAPI mnw_RtlRaiseException(EXCEPTION_RECORD *rec);
int WINAPI mnw_call_handler_d(EXCEPTION_RECORD *, void *, CONTEXT *, DISPATCHER_CONTEXT *, EXCEPTION_ROUTINE);
int WINAPI mnw_call_handler_u(EXCEPTION_RECORD *, void *, CONTEXT *, DISPATCHER_CONTEXT *, EXCEPTION_ROUTINE);
uint64_t WINAPI mnw_call_consolidate(CONTEXT *, void *, EXCEPTION_RECORD *);
void mnw_fault_tramp(void);
void WINAPI mnw_DebugBreak(void);
extern const char mnw_ret_d[], mnw_ret_u[], mnw_ret_c[], mnw_ret_g[], mnw_ret_f[];

/* ---------- finding a function's unwind information ---------- */

struct dyn_table { RUNTIME_FUNCTION *fn; DWORD count; uint64_t base, lo, hi; struct dyn_table *next; };
static pthread_mutex_t dyn_lock = PTHREAD_MUTEX_INITIALIZER;
static struct dyn_table *dyn_tables;

static RUNTIME_FUNCTION *search(RUNTIME_FUNCTION *t, DWORD n, uint64_t rva) {
    long lo = 0, hi = (long)n - 1;
    while (lo <= hi) {
        long mid = (lo + hi) / 2;
        if (rva < t[mid].BeginAddress) hi = mid - 1;
        else if (rva >= t[mid].EndAddress) lo = mid + 1;
        else return &t[mid];
    }
    return NULL;
}

RUNTIME_FUNCTION *WINAPI mnw_RtlLookupFunctionEntry(uint64_t pc, uint64_t *base, void *history) {
    const void *pdata; uint32_t size; RUNTIME_FUNCTION *f = NULL;
    *base = 0;
    if (mnw_module_pdata(pc, base, &pdata, &size)) f = pdata ? search((RUNTIME_FUNCTION *)pdata, size / sizeof *f, pc - *base) : NULL;
    else {
        pthread_mutex_lock(&dyn_lock);
        for (struct dyn_table *t = dyn_tables; t && !f; t = t->next)
            if (pc >= t->lo && pc < t->hi && (f = search(t->fn, t->count, pc - t->base))) *base = t->base;
        pthread_mutex_unlock(&dyn_lock);
    }
    if (f && (f->UnwindData & 1)) f = (RUNTIME_FUNCTION *)(*base + (f->UnwindData & ~1u));   /* RUNTIME_FUNCTION_INDIRECT */
    return f;
}

static uint8_t WINAPI RtlAddFunctionTable(RUNTIME_FUNCTION *fn, DWORD count, uint64_t base) {
    struct dyn_table *t = calloc(1, sizeof *t);
    if (!t || !count) { free(t); return 0; }
    t->fn = fn; t->count = count; t->base = base; t->lo = UINT64_MAX;
    for (DWORD i = 0; i < count; i++) {
        if (base + fn[i].BeginAddress < t->lo) t->lo = base + fn[i].BeginAddress;
        if (base + fn[i].EndAddress > t->hi) t->hi = base + fn[i].EndAddress;
    }
    pthread_mutex_lock(&dyn_lock); t->next = dyn_tables; dyn_tables = t; pthread_mutex_unlock(&dyn_lock);
    return 1;
}
static uint8_t WINAPI RtlDeleteFunctionTable(RUNTIME_FUNCTION *fn) {
    struct dyn_table *found = NULL;
    pthread_mutex_lock(&dyn_lock);
    for (struct dyn_table **p = &dyn_tables; *p; p = &(*p)->next) if ((*p)->fn == fn) { found = *p; *p = found->next; break; }
    pthread_mutex_unlock(&dyn_lock);
    free(found);
    return found != NULL;
}

void *WINAPI mnw_RtlPcToFileHeader(void *pc, void **base) {
    const void *pdata; uint32_t size; uint64_t b = 0;
    *base = mnw_module_pdata((uint64_t)pc, &b, &pdata, &size) ? (void *)b : NULL;
    return *base;
}

/* ---------- RtlVirtualUnwind: one frame of .pdata/.xdata unwinding ---------- */

enum { UWOP_PUSH_NONVOL, UWOP_ALLOC_LARGE, UWOP_ALLOC_SMALL, UWOP_SET_FPREG, UWOP_SAVE_NONVOL, UWOP_SAVE_NONVOL_FAR,
       UWOP_EPILOG, UWOP_SPARE_CODE, UWOP_SAVE_XMM128, UWOP_SAVE_XMM128_FAR, UWOP_PUSH_MACHFRAME };
struct unwind_info { uint8_t version_flags, prolog, count, frame; uint16_t codes[]; };
#define CODE_OFFSET(c) ((c) & 0xFF)
#define CODE_OP(c) (((c) >> 8) & 0xF)
#define CODE_INFO(c) ((c) >> 12)

static int code_slots(uint16_t c) {
    switch (CODE_OP(c)) {
    case UWOP_ALLOC_LARGE: return CODE_INFO(c) ? 3 : 2;
    case UWOP_SAVE_NONVOL: case UWOP_SAVE_XMM128: case UWOP_EPILOG: return 2;
    case UWOP_SAVE_NONVOL_FAR: case UWOP_SAVE_XMM128_FAR: case UWOP_SPARE_CODE: return 3;
    default: return 1;
    }
}

static void set_gpr(CONTEXT *c, KNONVOLATILE_CONTEXT_POINTERS *p, int reg, uint64_t *where) {
    GPR(c)[reg] = *where;
    if (p) p->IntegerContext[reg] = where;
}
static void set_xmm(CONTEXT *c, KNONVOLATILE_CONTEXT_POINTERS *p, int reg, M128A *where) {
    memcpy(&c->FltSave.Xmm[reg], where, 16);
    if (p) p->FloatingContext[reg] = where;
}

/* An epilogue is: optionally add $n,%rsp or lea n(reg),%rsp, then pops, then ret, or a jmp out of the function
   (a tail call). Windows decides by these instructions, and so does this. */
static int jmp_leaves(const uint8_t *target, uint64_t base, const RUNTIME_FUNCTION *f) {
    uint64_t rva = (uint64_t)target - base;
    return rva < f->BeginAddress || rva >= f->EndAddress;
}
static int in_epilog(const uint8_t *pc, uint64_t base, const RUNTIME_FUNCTION *f) {
    if ((pc[0] & 0xF8) == 0x48) {
        if (pc[1] == 0x81 && pc[0] == 0x48 && pc[2] == 0xC4) pc += 7;          /* add $imm32,%rsp */
        else if (pc[1] == 0x83 && pc[0] == 0x48 && pc[2] == 0xC4) pc += 4;     /* add $imm8,%rsp */
        else if (pc[1] == 0x8D) {                                              /* lea disp(reg),%rsp */
            if ((pc[0] & 0x06) || ((pc[2] >> 3) & 7) != 4 || (pc[2] & 7) == 4) return 0;
            if ((pc[2] >> 6) == 1) pc += 4; else if ((pc[2] >> 6) == 2) pc += 7; else return 0;
        }
    }
    for (int guard = 0; guard < 64; guard++) {
        const uint8_t *insn = pc;
        if ((*pc & 0xF0) == 0x40) pc++;
        switch (*pc) {
        case 0x58: case 0x59: case 0x5A: case 0x5B: case 0x5C: case 0x5D: case 0x5E: case 0x5F: pc++; continue;
        case 0xC2: case 0xC3: return 1;
        case 0xF3: return pc[1] == 0xC3;
        case 0xE9: pc += 5 + *(int32_t *)(pc + 1); if (jmp_leaves(pc, base, f)) return 1; continue;
        case 0xEB: pc += 2 + (int8_t)pc[1]; if (jmp_leaves(pc, base, f)) return 1; continue;
        case 0xFF: return insn[0] == 0x48 && ((pc[1] >> 3) & 7) == 4;          /* rex.W jmp indirect: a tail call */
        }
        return 0;
    }
    return 0;
}
static void run_epilog(const uint8_t *pc, uint64_t base, const RUNTIME_FUNCTION *f, CONTEXT *c, KNONVOLATILE_CONTEXT_POINTERS *p) {
    for (int guard = 0; guard < 64; guard++) {
        uint8_t rex = 0;
        if ((*pc & 0xF0) == 0x40) rex = *pc++ & 0x0F;
        switch (*pc) {
        case 0x58: case 0x59: case 0x5A: case 0x5B: case 0x5C: case 0x5D: case 0x5E: case 0x5F:
            set_gpr(c, p, *pc - 0x58 + (rex & 1) * 8, (uint64_t *)c->Rsp); c->Rsp += 8; pc++; continue;
        case 0x81: c->Rsp += *(int32_t *)(pc + 2); pc += 6; continue;
        case 0x83: c->Rsp += (int8_t)pc[2]; pc += 3; continue;
        case 0x8D:
            if ((pc[1] >> 6) == 1) { c->Rsp = GPR(c)[(pc[1] & 7) + (rex & 1) * 8] + (int8_t)pc[2]; pc += 3; }
            else { c->Rsp = GPR(c)[(pc[1] & 7) + (rex & 1) * 8] + *(int32_t *)(pc + 2); pc += 6; }
            continue;
        case 0xC2: c->Rip = U64(c->Rsp); c->Rsp += 8 + *(uint16_t *)(pc + 1); return;
        case 0xE9: { const uint8_t *t = pc + 5 + *(int32_t *)(pc + 1); if (!jmp_leaves(t, base, f)) { pc = t; continue; } break; }
        case 0xEB: { const uint8_t *t = pc + 2 + (int8_t)pc[1]; if (!jmp_leaves(t, base, f)) { pc = t; continue; } break; }
        }
        break;   /* ret, rep ret, or a jmp leaving the function: return to the caller */
    }
    c->Rip = U64(c->Rsp); c->Rsp += 8;
}

static void *WINAPI RtlVirtualUnwind(DWORD type, uint64_t base, uint64_t pc, RUNTIME_FUNCTION *fn, CONTEXT *c,
                                     void **data, uint64_t *frame_out, KNONVOLATILE_CONTEXT_POINTERS *ptrs) {
    struct unwind_info *info = NULL;
    uint64_t frame = c->Rsp; int machframe = 0, first = 1; uint32_t in_prolog = 0;
    for (int chain = 0; chain < 32; chain++) {
        info = (struct unwind_info *)(base + fn->UnwindData);
        int version = info->version_flags & 7;
        if (version != 1 && version != 2) break;
        uint32_t offset = (uint32_t)(pc - base - fn->BeginAddress);
        in_prolog = pc >= base + fn->BeginAddress && offset < info->prolog;
        if (!in_prolog && first && in_epilog((const uint8_t *)pc, base, fn)) {
            if ((info->frame & 0xF)) frame = GPR(c)[info->frame & 0xF] - (info->frame >> 4) * 16;
            run_epilog((const uint8_t *)pc, base, fn, c, ptrs);
            *frame_out = frame; *data = NULL;
            return NULL;
        }
        /* the establisher frame: the frame register once the prologue has set it, otherwise rsp */
        if (info->frame & 0xF) {
            int set = !in_prolog;
            for (int i = 0; i < info->count && !set; i += code_slots(info->codes[i]))
                if (CODE_OP(info->codes[i]) == UWOP_SET_FPREG && offset >= CODE_OFFSET(info->codes[i])) set = 1;
            if (set) frame = GPR(c)[info->frame & 0xF] - (info->frame >> 4) * 16;
        }
        for (int i = 0; i < info->count; i += code_slots(info->codes[i])) {
            uint16_t code = info->codes[i];
            if (in_prolog && offset < CODE_OFFSET(code)) continue;   /* not executed yet */
            int reg = CODE_INFO(code);
            switch (CODE_OP(code)) {
            case UWOP_PUSH_NONVOL: set_gpr(c, ptrs, reg, (uint64_t *)c->Rsp); c->Rsp += 8; break;
            case UWOP_ALLOC_LARGE: c->Rsp += reg ? *(uint32_t *)&info->codes[i + 1] : info->codes[i + 1] * 8u; break;
            case UWOP_ALLOC_SMALL: c->Rsp += reg * 8 + 8; break;
            case UWOP_SET_FPREG: c->Rsp = GPR(c)[info->frame & 0xF] - (info->frame >> 4) * 16; break;
            case UWOP_SAVE_NONVOL: set_gpr(c, ptrs, reg, (uint64_t *)(frame + info->codes[i + 1] * 8u)); break;
            case UWOP_SAVE_NONVOL_FAR: set_gpr(c, ptrs, reg, (uint64_t *)(frame + *(uint32_t *)&info->codes[i + 1])); break;
            case UWOP_SAVE_XMM128: set_xmm(c, ptrs, reg, (M128A *)(frame + info->codes[i + 1] * 16u)); break;
            case UWOP_SAVE_XMM128_FAR: set_xmm(c, ptrs, reg, (M128A *)(frame + *(uint32_t *)&info->codes[i + 1])); break;
            case UWOP_PUSH_MACHFRAME:
                if (reg) c->Rsp += 8;   /* an error code was pushed too */
                c->Rip = U64(c->Rsp); c->Rsp = U64(c->Rsp + 24);
                machframe = 1;
                break;
            default: break;              /* UWOP_EPILOG and the spare code describe epilogues; nothing to undo */
            }
        }
        if (!((info->version_flags >> 3) & UNW_FLAG_CHAININFO)) break;
        fn = (RUNTIME_FUNCTION *)&info->codes[(info->count + 1) & ~1];
        first = 0;
    }
    if (!machframe) { c->Rip = U64(c->Rsp); c->Rsp += 8; }
    *frame_out = frame;
    *data = NULL;
    if (!info) return NULL;
    DWORD flags = info->version_flags >> 3;
    if (!(flags & type) || in_prolog) return NULL;
    uint32_t *handler = (uint32_t *)&info->codes[(info->count + 1) & ~1];
    *data = handler + 1;
    return (void *)(base + *handler);
}

/* ---------- unwinding Mercury's own frames from their DWARF call frame information ---------- */

static uint64_t uleb(const uint8_t **p) { uint64_t v = 0; int s = 0; uint8_t b; do { b = *(*p)++; v |= (uint64_t)(b & 0x7F) << s; s += 7; } while (b & 0x80); return v; }
static int64_t sleb(const uint8_t **p) {
    int64_t v = 0; int s = 0; uint8_t b;
    do { b = *(*p)++; v |= (int64_t)(b & 0x7F) << s; s += 7; } while (b & 0x80);
    if (s < 64 && (b & 0x40)) v |= -((int64_t)1 << s);
    return v;
}
/* a DW_EH_PE-encoded pointer; *bad is set for encodings that don't occur on x86-64 */
static uint64_t read_enc(const uint8_t **p, uint8_t enc, uint64_t datarel, int *bad) {
    if (enc == 0xFF) return 0;
    const uint8_t *at = *p; uint64_t v = 0;
    switch (enc & 0x0F) {
    case 0x00: case 0x04: memcpy(&v, at, 8); *p += 8; break;
    case 0x01: v = uleb(p); break;
    case 0x02: { uint16_t x; memcpy(&x, at, 2); v = x; *p += 2; break; }
    case 0x03: { uint32_t x; memcpy(&x, at, 4); v = x; *p += 4; break; }
    case 0x09: v = (uint64_t)sleb(p); break;
    case 0x0A: { int16_t x; memcpy(&x, at, 2); v = (uint64_t)(int64_t)x; *p += 2; break; }
    case 0x0B: { int32_t x; memcpy(&x, at, 4); v = (uint64_t)(int64_t)x; *p += 4; break; }
    case 0x0C: memcpy(&v, at, 8); *p += 8; break;
    default: *bad = 1; return 0;
    }
    if (v) switch (enc & 0x70) {
        case 0x00: break;
        case 0x10: v += (uint64_t)at; break;
        case 0x30: v += datarel; break;
        default: *bad = 1; return 0;
    }
    if (enc & 0x80) v = U64(v);
    return v;
}

struct dlq { uint64_t pc; const uint8_t *hdr; int found; };
static int dl_cb(struct dl_phdr_info *i, size_t size, void *d) {
    struct dlq *q = d; const ElfW(Phdr) *eh = NULL; int hit = 0;
    for (int k = 0; k < i->dlpi_phnum; k++) {
        const ElfW(Phdr) *ph = &i->dlpi_phdr[k];
        uint64_t lo = i->dlpi_addr + ph->p_vaddr;
        if (ph->p_type == PT_LOAD && q->pc >= lo && q->pc < lo + ph->p_memsz) hit = 1;
        if (ph->p_type == PT_GNU_EH_FRAME) eh = ph;
    }
    if (!hit) return 0;
    q->found = 1;
    q->hdr = eh ? (const uint8_t *)(i->dlpi_addr + eh->p_vaddr) : NULL;
    return 1;
}

enum { R_SAME, R_OFFSET, R_VAL_OFFSET, R_REGISTER, R_UNDEFINED, R_UNSUPPORTED };
struct rule { int how; int64_t v; };
struct cfi_state { uint64_t cfa_reg; int64_t cfa_off; int cfa_bad; struct rule r[33]; };
#define DW_REGS 33

static int run_cfi(const uint8_t *p, const uint8_t *end, uint64_t loc, uint64_t pc, struct cfi_state *s,
                   const struct cfi_state *init, uint64_t caf, int64_t daf, uint8_t enc) {
    struct cfi_state stack[8]; int depth = 0, bad = 0;
    while (p < end) {
        uint8_t op = *p++, low = op & 0x3F; uint64_t reg, delta = 0;
        switch (op >> 6) {
        case 1: delta = low * caf; goto advance;
        case 2: reg = low; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_OFFSET, (int64_t)uleb(&p) * daf }; else uleb(&p); continue;
        case 3: if (low < DW_REGS) s->r[low] = init->r[low]; continue;
        }
        switch (op) {
        case 0x00: break;
        case 0x01: loc = read_enc(&p, enc, 0, &bad); if (bad) return 0; if (loc > pc) return 1; break;
        case 0x02: delta = *p++ * caf; goto advance;
        case 0x03: { uint16_t x; memcpy(&x, p, 2); p += 2; delta = x * caf; goto advance; }
        case 0x04: { uint32_t x; memcpy(&x, p, 4); p += 4; delta = x * caf; goto advance; }
        case 0x05: reg = uleb(&p); { int64_t o = (int64_t)uleb(&p) * daf; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_OFFSET, o }; } break;
        case 0x06: reg = uleb(&p); if (reg < DW_REGS) s->r[reg] = init->r[reg]; break;
        case 0x07: reg = uleb(&p); if (reg < DW_REGS) s->r[reg] = (struct rule){ R_UNDEFINED, 0 }; break;
        case 0x08: reg = uleb(&p); if (reg < DW_REGS) s->r[reg] = (struct rule){ R_SAME, 0 }; break;
        case 0x09: reg = uleb(&p); { uint64_t r2 = uleb(&p); if (reg < DW_REGS) s->r[reg] = (struct rule){ R_REGISTER, (int64_t)r2 }; } break;
        case 0x0A: if (depth < 8) stack[depth++] = *s; break;
        case 0x0B: if (depth) { uint64_t cr = s->cfa_reg; int64_t co = s->cfa_off; *s = stack[--depth]; (void)cr; (void)co; } break;
        case 0x0C: s->cfa_reg = uleb(&p); s->cfa_off = (int64_t)uleb(&p); s->cfa_bad = 0; break;
        case 0x0D: s->cfa_reg = uleb(&p); s->cfa_bad = 0; break;
        case 0x0E: s->cfa_off = (int64_t)uleb(&p); break;
        case 0x0F: { uint64_t n = uleb(&p); p += n; s->cfa_bad = 1; break; }
        case 0x10: case 0x16: reg = uleb(&p); { uint64_t n = uleb(&p); p += n; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_UNSUPPORTED, 0 }; } break;
        case 0x11: reg = uleb(&p); { int64_t o = sleb(&p) * daf; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_OFFSET, o }; } break;
        case 0x12: s->cfa_reg = uleb(&p); s->cfa_off = sleb(&p) * daf; s->cfa_bad = 0; break;
        case 0x13: s->cfa_off = sleb(&p) * daf; break;
        case 0x14: reg = uleb(&p); { int64_t o = (int64_t)uleb(&p) * daf; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_VAL_OFFSET, o }; } break;
        case 0x15: reg = uleb(&p); { int64_t o = sleb(&p) * daf; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_VAL_OFFSET, o }; } break;
        case 0x2E: uleb(&p); break;
        case 0x2F: reg = uleb(&p); { int64_t o = -(int64_t)uleb(&p) * daf; if (reg < DW_REGS) s->r[reg] = (struct rule){ R_OFFSET, o }; } break;
        default: return 0;
        }
        continue;
    advance:
        loc += delta;
        if (loc > pc) return 1;
    }
    return 1;
}

/* DWARF register numbers 0-16 to Windows' (rax rdx rcx rbx rsi rdi rbp rsp r8-r15; 16 is the return address) */
static const int dw_to_win[16] = { 0, 2, 1, 3, 6, 7, 5, 4, 8, 9, 10, 11, 12, 13, 14, 15 };

/* 1: unwound; 0: the outermost frame; -1: no call frame information for pc */
static int dwarf_step(const CONTEXT *c, CONTEXT *next, int exact) {
    uint64_t pc = c->Rip, look = exact ? pc : pc - 1;
    struct dlq q = { look, NULL, 0 };
    dl_iterate_phdr(dl_cb, &q);
    if (!q.found || !q.hdr || q.hdr[0] != 1) return -1;
    const uint8_t *hdr = q.hdr, *p = hdr + 4; int bad = 0;
    read_enc(&p, hdr[1], (uint64_t)hdr, &bad);
    uint64_t count = read_enc(&p, hdr[2], (uint64_t)hdr, &bad);
    if (bad || hdr[3] != 0x3B || !count) return -1;
    const int32_t *table = (const int32_t *)p;
    long lo = 0, hi = (long)count - 1, best = -1;
    while (lo <= hi) {
        long mid = (lo + hi) / 2;
        if ((uint64_t)hdr + table[2 * mid] <= look) { best = mid; lo = mid + 1; } else hi = mid - 1;
    }
    if (best < 0) return -1;
    const uint8_t *fde = hdr + table[2 * best + 1];
    uint32_t flen; memcpy(&flen, fde, 4);
    if (flen == 0 || flen == 0xFFFFFFFF) return -1;
    const uint8_t *fend = fde + 4 + flen;
    uint32_t cie_off; memcpy(&cie_off, fde + 4, 4);
    const uint8_t *cie = fde + 4 - cie_off;
    uint32_t clen; memcpy(&clen, cie, 4);
    const uint8_t *cend = cie + 4 + clen, *cp = cie + 8;
    uint8_t version = *cp++;
    const char *aug = (const char *)cp; cp += strlen(aug) + 1;
    if (aug[0] && aug[0] != 'z') return -1;
    uint64_t caf = uleb(&cp); int64_t daf = sleb(&cp);
    uint64_t ra = version == 1 ? *cp++ : uleb(&cp);
    uint8_t fde_enc = 0;
    if (aug[0] == 'z') {
        uint64_t alen = uleb(&cp); const uint8_t *aend = cp + alen;
        for (const char *a = aug + 1; *a; a++) {
            if (*a == 'R') fde_enc = *cp++;
            else if (*a == 'P') { uint8_t e = *cp++; read_enc(&cp, e & 0x7F, 0, &bad); }
            else if (*a == 'L') cp++;
            else if (*a == 'S' || *a == 'B') {}
            else break;
        }
        cp = aend;
    }
    if (ra >= DW_REGS) return -1;
    const uint8_t *fp = fde + 8;
    uint64_t start = read_enc(&fp, fde_enc, 0, &bad), range = read_enc(&fp, fde_enc & 0x0F, 0, &bad);
    if (bad || look < start || look >= start + range) return -1;
    if (aug[0] == 'z') { uint64_t alen = uleb(&fp); fp += alen; }
    struct cfi_state init = { 0 }, s;
    if (!run_cfi(cp, cend, start, UINT64_MAX, &init, &init, caf, daf, fde_enc)) return -1;
    s = init;
    if (!run_cfi(fp, fend, start, look, &s, &init, caf, daf, fde_enc)) return -1;
    if (s.r[ra].how == R_UNDEFINED) return 0;
    if (s.cfa_bad || s.cfa_reg >= 16) return -1;
    uint64_t old[16];
    for (int r = 0; r < 16; r++) old[r] = GPR(c)[dw_to_win[r]];
    uint64_t cfa = old[s.cfa_reg] + (uint64_t)s.cfa_off, val[17];
    for (int r = 0; r < 17; r++) {
        struct rule *x = &s.r[r];
        uint64_t same = r < 16 ? old[r] : pc;
        switch (x->how) {
        case R_SAME: val[r] = same; break;
        case R_OFFSET: val[r] = U64(cfa + (uint64_t)x->v); break;
        case R_VAL_OFFSET: val[r] = cfa + (uint64_t)x->v; break;
        case R_REGISTER: val[r] = x->v < 16 ? old[x->v] : same; break;
        case R_UNDEFINED: val[r] = same; break;
        default: if (r == (int)ra || r == 7) return -1; val[r] = same; break;
        }
    }
    *next = *c;
    for (int r = 0; r < 16; r++) GPR(next)[dw_to_win[r]] = val[r];
    next->Rsp = cfa;
    next->Rip = val[ra];
    for (int r = 17; r < DW_REGS; r++) if (s.r[r].how == R_OFFSET) memcpy(&next->FltSave.Xmm[r - 17], (void *)(cfa + (uint64_t)s.r[r].v), 16);
    return 1;
}

/* ---------- walking the stack ---------- */

enum { W_PE, W_LEAF, W_ELF, W_FAULT, W_CONSOLIDATE, W_DISPATCH, W_UNWIND, W_GUARD };
struct walk {
    int kind;
    uint64_t base, frame;
    RUNTIME_FUNCTION *fn;
    EXCEPTION_ROUTINE handler; void *data;
    DISPATCHER_CONTEXT *outer;   /* W_DISPATCH, W_UNWIND: the dispatch or unwind that frame belongs to */
};

/* Unwinds the frame whose state is *c into *next, its caller's. *exact says whether c->Rip is where the frame
   stopped (a fault) rather than a return address, and is updated for the next frame. 0 at the end of the stack. */
static int step(DWORD type, const CONTEXT *c, CONTEXT *next, struct walk *w, int *exact) {
    uint64_t pc = c->Rip;
    memset(w, 0, sizeof *w);
    w->frame = c->Rsp;
    *next = *c;
    if (!pc) return 0;
    w->fn = mnw_RtlLookupFunctionEntry(pc, &w->base, NULL);
    if (w->fn) {
        void *data;
        w->kind = W_PE;
        w->handler = RtlVirtualUnwind(type, w->base, pc, w->fn, next, &data, &w->frame, NULL);
        w->data = data;
        *exact = 0;
        return 1;
    }
    if (!w->base) {
        if (pc == (uint64_t)mnw_ret_f) { *next = *(CONTEXT *)c->Rsp; w->kind = W_FAULT; *exact = 1; return 1; }
        if (pc == (uint64_t)mnw_ret_c) { *next = **(CONTEXT **)(c->Rsp + 0x30); w->kind = W_CONSOLIDATE; *exact = 0; return 1; }
        if (pc == (uint64_t)mnw_ret_d || pc == (uint64_t)mnw_ret_u || pc == (uint64_t)mnw_ret_g) {
            void *slot = *(void **)(c->Rsp + 0x30);
            if (pc == (uint64_t)mnw_ret_g) { w->kind = W_GUARD; w->handler = ((struct mnw_guard *)slot)->handler; w->data = slot; }
            else { w->kind = pc == (uint64_t)mnw_ret_d ? W_DISPATCH : W_UNWIND; w->outer = slot; }
            next->Rsp = c->Rsp + 0x40; next->Rip = U64(c->Rsp + 0x38);
            *exact = 0;
            return 1;
        }
        int r = dwarf_step(c, next, *exact);
        if (r >= 0) { w->kind = W_ELF; *exact = 0; return r; }
    }
    w->kind = W_LEAF;   /* no unwind information: a leaf function, its return address on top of the stack */
    next->Rip = U64(c->Rsp); next->Rsp = c->Rsp + 8;
    *exact = 0;
    return 1;
}

static void stack_range(uint64_t *lo, uint64_t *hi) {
    uint8_t *teb = mnw_teb();
    *hi = U64(teb + 0x08);
    *lo = U64(teb + 0x1478) ? U64(teb + 0x1478) : U64(teb + 0x10);
}
static int frame_ok(uint64_t f) {
    uint64_t lo, hi; stack_range(&lo, &hi);
    return !(f & 7) && f >= lo && f <= hi;
}

/* ---------- raising ---------- */

static int32_t WINAPI UnhandledExceptionFilter(EXCEPTION_POINTERS *ep);
static __thread int fault_signal;        /* the signal behind the record being dispatched, for the crash report */
static __thread EXCEPTION_RECORD *fault_record;

static void __attribute__((noreturn)) terminate_unhandled(EXCEPTION_RECORD *rec, CONTEXT *ctx) {
    int sig = rec == fault_record ? fault_signal : 0;
    fflush(NULL);
    _exit(sig ? 128 + sig : (rec->ExceptionCode & 0xFF) ? (int)(rec->ExceptionCode & 0xFF) : 255);
}

/* What RtlUserThreadStart's own __except does for an exception no frame handled: ask UnhandledExceptionFilter. */
static void __attribute__((noreturn)) unhandled(EXCEPTION_RECORD *rec, CONTEXT *ctx) {
    EXCEPTION_POINTERS ep = { rec, ctx };
    int32_t r = UnhandledExceptionFilter(&ep);
    if (r == EXCEPTION_CONTINUE_EXECUTION) mnw_RtlRestoreContext(ctx, NULL);
    terminate_unhandled(rec, ctx);
}

/* vectored handlers: a list each call walks with a reference held, so handlers may add or remove handlers */
struct veh { int32_t (WINAPI *fn)(EXCEPTION_POINTERS *); int refs, removed; struct veh *prev, *next; };
static pthread_mutex_t veh_lock = PTHREAD_MUTEX_INITIALIZER;
static struct veh *veh_list[2];   /* exception handlers, continue handlers */

static int call_vectored(int which, EXCEPTION_RECORD *rec, CONTEXT *ctx) {
    EXCEPTION_POINTERS ep = { rec, ctx };
    pthread_mutex_lock(&veh_lock);
    struct veh *v = veh_list[which];
    while (v && v->removed) v = v->next;
    if (v) v->refs++;
    while (v) {
        pthread_mutex_unlock(&veh_lock);
        int32_t r = v->fn(&ep);
        pthread_mutex_lock(&veh_lock);
        struct veh *n = v->next;
        while (n && n->removed) n = n->next;
        if (n && r != EXCEPTION_CONTINUE_EXECUTION) n->refs++;
        if (!--v->refs && v->removed) free(v);
        if (r == EXCEPTION_CONTINUE_EXECUTION) { pthread_mutex_unlock(&veh_lock); return 1; }
        v = n;
    }
    pthread_mutex_unlock(&veh_lock);
    return 0;
}
static void *add_vectored(int which, DWORD first, void *fn) {
    struct veh *v = calloc(1, sizeof *v);
    if (!v) return NULL;
    v->fn = fn; v->refs = 1;
    pthread_mutex_lock(&veh_lock);
    struct veh **head = &veh_list[which];
    if (first || !*head) { v->next = *head; if (*head) (*head)->prev = v; *head = v; }
    else { struct veh *t = *head; while (t->next) t = t->next; t->next = v; v->prev = t; }
    pthread_mutex_unlock(&veh_lock);
    return v;
}
static DWORD remove_vectored(int which, void *h) {
    int found = 0;
    pthread_mutex_lock(&veh_lock);
    for (struct veh *v = veh_list[which]; v; v = v->next) if (v == h && !v->removed) {
        found = 1; v->removed = 1;
        if (v->prev) v->prev->next = v->next; else veh_list[which] = v->next;
        if (v->next) v->next->prev = v->prev;
        if (!--v->refs) free(v);   /* a walk holding it still reaches the rest of the list through v->next */
        break;
    }
    pthread_mutex_unlock(&veh_lock);
    return (DWORD)found;
}
static void *WINAPI AddVectoredExceptionHandler(DWORD first, void *fn) { return add_vectored(0, first, fn); }
static DWORD WINAPI RemoveVectoredExceptionHandler(void *h) { return remove_vectored(0, h); }
static void *WINAPI AddVectoredContinueHandler(DWORD first, void *fn) { return add_vectored(1, first, fn); }
static DWORD WINAPI RemoveVectoredContinueHandler(void *h) { return remove_vectored(1, h); }

/* The first pass: vectored handlers, then each frame's language handler, innermost first. 1: resume *ctx. */
static int dispatch(EXCEPTION_RECORD *rec, CONTEXT *ctx, int exact) {
    if (call_vectored(0, rec, ctx)) { call_vectored(1, rec, ctx); return 1; }
    CONTEXT cur = *ctx, next; struct walk w; DISPATCHER_CONTEXT dc; uint64_t nested = 0;
    for (int frames = 0; frames < 100000; frames++) {
        if (!step(UNW_FLAG_EHANDLER, &cur, &next, &w, &exact)) break;
        if (!frame_ok(w.frame)) { rec->ExceptionFlags |= EXCEPTION_STACK_INVALID; break; }
        if (w.kind == W_DISPATCH) {   /* raised inside another exception's handler */
            rec->ExceptionFlags |= EXCEPTION_NESTED_CALL;
            if (w.outer->EstablisherFrame > nested) nested = w.outer->EstablisherFrame;
        }
        if (w.handler) {
            dc = (DISPATCHER_CONTEXT){ cur.Rip, w.base, w.fn, w.frame, 0, &cur, w.handler, w.data, NULL, 0, 0 };
            int r = mnw_call_handler_d(rec, (void *)w.frame, ctx, &dc, w.handler);
            if (w.frame == nested) { rec->ExceptionFlags &= ~EXCEPTION_NESTED_CALL; nested = 0; }
            switch (r) {
            case ExceptionContinueExecution:
                if (rec->ExceptionFlags & EXCEPTION_NONCONTINUABLE) mnw_raise_status(STATUS_NONCONTINUABLE_EXCEPTION, rec);
                call_vectored(1, rec, ctx);
                return 1;
            case ExceptionContinueSearch: break;
            case ExceptionNestedException:
                rec->ExceptionFlags |= EXCEPTION_NESTED_CALL;
                if (dc.EstablisherFrame > nested) nested = dc.EstablisherFrame;
                break;
            default: mnw_raise_status(STATUS_INVALID_DISPOSITION, rec);
            }
        }
        cur = next;
    }
    return 0;
}

static void __attribute__((noreturn)) raise_record(EXCEPTION_RECORD *rec, CONTEXT *ctx, int exact) {
    if (dispatch(rec, ctx, exact)) mnw_RtlRestoreContext(ctx, NULL);
    unhandled(rec, ctx);
}

void __attribute__((used, noreturn)) mnw_raise(DWORD code, DWORD flags, DWORD n, const uint64_t *args, CONTEXT *ctx) {
    EXCEPTION_RECORD rec = { code, flags & EXCEPTION_NONCONTINUABLE, NULL, (void *)ctx->Rip, 0, { 0 } };
    if (args) { rec.NumberParameters = n > 15 ? 15 : n; memcpy(rec.ExceptionInformation, args, rec.NumberParameters * 8); }
    raise_record(&rec, ctx, 0);
}
void __attribute__((used, noreturn)) mnw_raise_record(EXCEPTION_RECORD *rec, CONTEXT *ctx) {
    rec->ExceptionAddress = (void *)ctx->Rip;
    raise_record(rec, ctx, 0);
}
void mnw_raise_status(DWORD code, EXCEPTION_RECORD *nested) {
    EXCEPTION_RECORD rec = { code, EXCEPTION_NONCONTINUABLE, nested, NULL, 0, { 0 } };
    CONTEXT ctx;
    mnw_RtlCaptureContext(&ctx);
    rec.ExceptionAddress = (void *)ctx.Rip;
    raise_record(&rec, &ctx, 0);
}

/* ---------- the second pass ---------- */

void WINAPI mnw_RtlUnwindEx(void *target, void *target_ip, EXCEPTION_RECORD *rec, void *retval, CONTEXT *ctx, void *history) {
    EXCEPTION_RECORD local; CONTEXT own, next; struct walk w; DISPATCHER_CONTEXT dc; int exact = 0;
    if (!ctx) ctx = &own;
    mnw_RtlCaptureContext(ctx);
    if (!rec) { local = (EXCEPTION_RECORD){ STATUS_UNWIND, 0, NULL, (void *)ctx->Rip, 0, { 0 } }; rec = &local; }
    DWORD base_flags = EXCEPTION_UNWINDING | (target ? 0 : EXCEPTION_EXIT_UNWIND);
    for (int frames = 0; frames < 100000; frames++) {
        if (!step(UNW_FLAG_UHANDLER, ctx, &next, &w, &exact)) {
            if (target) mnw_raise_status(STATUS_INVALID_UNWIND_TARGET, rec);
            break;
        }
        if (!frame_ok(w.frame)) mnw_raise_status(STATUS_BAD_STACK, rec);
        if (target && w.frame > (uint64_t)target) mnw_raise_status(STATUS_INVALID_UNWIND_TARGET, rec);   /* stepped past it */
        DWORD collided = 0, scope = 0;
        if (w.kind == W_UNWIND) {   /* an unwind started from a termination handler meets the unwind that called it */
            DISPATCHER_CONTEXT *o = w.outer;
            *ctx = *o->ContextRecord;
            struct walk again;
            if (!step(UNW_FLAG_UHANDLER, ctx, &next, &again, &exact)) mnw_raise_status(STATUS_BAD_STACK, rec);
            w = again;
            w.base = o->ImageBase; w.fn = o->FunctionEntry; w.frame = o->EstablisherFrame;
            w.handler = o->LanguageHandler; w.data = o->HandlerData; scope = o->ScopeIndex;
            collided = EXCEPTION_COLLIDED_UNWIND;
        }
        while (w.handler) {
            if (target && w.frame > (uint64_t)target) mnw_raise_status(STATUS_INVALID_UNWIND_TARGET, rec);
            rec->ExceptionFlags = base_flags | collided | (w.frame == (uint64_t)target ? EXCEPTION_TARGET_UNWIND : 0);
            dc = (DISPATCHER_CONTEXT){ ctx->Rip, w.base, w.fn, w.frame, (uint64_t)target_ip, ctx, w.handler, w.data, history, scope, 0 };
            int r = mnw_call_handler_u(rec, (void *)w.frame, ctx, &dc, w.handler);
            if (r == ExceptionContinueSearch) break;
            if (r != ExceptionCollidedUnwind) mnw_raise_status(STATUS_INVALID_DISPOSITION, rec);
            /* a handler reporting a collision hands over the other unwind's state for this frame */
            *ctx = *dc.ContextRecord;
            struct walk again;
            if (!step(UNW_FLAG_UHANDLER, ctx, &next, &again, &exact)) mnw_raise_status(STATUS_BAD_STACK, rec);
            w.base = dc.ImageBase; w.fn = dc.FunctionEntry; w.frame = dc.EstablisherFrame;
            w.handler = dc.LanguageHandler; w.data = dc.HandlerData; scope = dc.ScopeIndex;
            collided = EXCEPTION_COLLIDED_UNWIND;
        }
        if (target && w.frame == (uint64_t)target) break;
        *ctx = next;
    }
    ctx->Rax = (uint64_t)retval;
    if (rec->ExceptionCode != STATUS_UNWIND_CONSOLIDATE) ctx->Rip = (uint64_t)target_ip;
    mnw_RtlRestoreContext(ctx, rec);
}

static void WINAPI RtlUnwind(void *target, void *target_ip, EXCEPTION_RECORD *rec, void *retval) {
    CONTEXT ctx;
    mnw_RtlUnwindEx(target, target_ip, rec, retval, &ctx, NULL);
}


void WINAPI mnw_RtlRestoreContext(CONTEXT *c, EXCEPTION_RECORD *rec) {
    if (rec && rec->ExceptionCode == STATUS_LONGJUMP && rec->NumberParameters >= 1) {
        struct mnw_jmpbuf *j = (struct mnw_jmpbuf *)rec->ExceptionInformation[0];
        c->Rbx = j->Rbx; c->Rsp = j->Rsp; c->Rbp = j->Rbp; c->Rsi = j->Rsi; c->Rdi = j->Rdi;
        c->R12 = j->R12; c->R13 = j->R13; c->R14 = j->R14; c->R15 = j->R15; c->Rip = j->Rip;
        memcpy(&c->FltSave.Xmm[6], j->Xmm, sizeof j->Xmm);
        c->MxCsr = c->FltSave.MxCsr = j->MxCsr; c->FltSave.ControlWord = j->FpCsr;
    }
    else if (rec && rec->ExceptionCode == STATUS_UNWIND_CONSOLIDATE && rec->NumberParameters >= 1)
        c->Rip = mnw_call_consolidate(c, (void *)rec->ExceptionInformation[0], rec);
    mnw_restore_regs(c);
}

/* ---------- the top-level filter ---------- */

static void *unhandled_filter;
static void *WINAPI SetUnhandledExceptionFilter(void *f) { return __atomic_exchange_n(&unhandled_filter, f, __ATOMIC_ACQ_REL); }

static int32_t WINAPI UnhandledExceptionFilter(EXCEPTION_POINTERS *ep) {
    int32_t (WINAPI *f)(EXCEPTION_POINTERS *) = __atomic_load_n(&unhandled_filter, __ATOMIC_ACQUIRE);
    if (f) {
        int32_t r = f(ep);
        if (r != EXCEPTION_CONTINUE_SEARCH) return r;
    }
    EXCEPTION_RECORD *rec = ep->ExceptionRecord;
    mnw_crash_report(rec->ExceptionCode, rec->ExceptionAddress, rec->NumberParameters >= 2 ? (void *)rec->ExceptionInformation[1] : NULL,
                     rec == fault_record ? fault_signal : 0);
    return EXCEPTION_EXECUTE_HANDLER;
}
int32_t WINAPI mnw_UnhandledExceptionFilter(EXCEPTION_POINTERS *ep) { return UnhandledExceptionFilter(ep); }

/* ---------- hardware faults ---------- */

struct fault_frame { CONTEXT ctx; EXCEPTION_RECORD rec; uint8_t pad[8]; };
_Static_assert(offsetof(struct fault_frame, rec) == 0x4D0, "fault frame");

void mnw_ucontext_to_context(const void *ucv, CONTEXT *c, DWORD flags) {
    const ucontext_t *uc = ucv; const greg_t *g = uc->uc_mcontext.gregs;
    if ((flags & CONTEXT_CONTROL) == CONTEXT_CONTROL) {
        c->Rip = (uint64_t)g[REG_RIP]; c->Rsp = (uint64_t)g[REG_RSP]; c->EFlags = (DWORD)g[REG_EFL];
        c->SegCs = (uint16_t)g[REG_CSGSFS]; c->SegSs = 0x2B;
    }
    if ((flags & CONTEXT_INTEGER) == CONTEXT_INTEGER) {
        c->Rax = (uint64_t)g[REG_RAX]; c->Rcx = (uint64_t)g[REG_RCX]; c->Rdx = (uint64_t)g[REG_RDX]; c->Rbx = (uint64_t)g[REG_RBX];
        c->Rbp = (uint64_t)g[REG_RBP]; c->Rsi = (uint64_t)g[REG_RSI]; c->Rdi = (uint64_t)g[REG_RDI];
        c->R8 = (uint64_t)g[REG_R8]; c->R9 = (uint64_t)g[REG_R9]; c->R10 = (uint64_t)g[REG_R10]; c->R11 = (uint64_t)g[REG_R11];
        c->R12 = (uint64_t)g[REG_R12]; c->R13 = (uint64_t)g[REG_R13]; c->R14 = (uint64_t)g[REG_R14]; c->R15 = (uint64_t)g[REG_R15];
    }
    if ((flags & CONTEXT_SEGMENTS) == CONTEXT_SEGMENTS) { c->SegDs = c->SegEs = c->SegSs; c->SegFs = (uint16_t)(g[REG_CSGSFS] >> 32); c->SegGs = (uint16_t)(g[REG_CSGSFS] >> 16); }
    if ((flags & CONTEXT_FLOATING_POINT) == CONTEXT_FLOATING_POINT && uc->uc_mcontext.fpregs) {
        memcpy(&c->FltSave, uc->uc_mcontext.fpregs, 512);
        c->MxCsr = c->FltSave.MxCsr;
    }
    if ((flags & CONTEXT_DEBUG_REGISTERS) == CONTEXT_DEBUG_REGISTERS) c->Dr0 = c->Dr1 = c->Dr2 = c->Dr3 = c->Dr6 = c->Dr7 = 0;
    c->ContextFlags = flags;
}
void mnw_context_to_ucontext(const CONTEXT *c, void *ucv) {
    ucontext_t *uc = ucv; greg_t *g = uc->uc_mcontext.gregs; DWORD flags = c->ContextFlags;
    if ((flags & CONTEXT_CONTROL) == CONTEXT_CONTROL) {
        g[REG_RIP] = (greg_t)c->Rip; g[REG_RSP] = (greg_t)c->Rsp;
        g[REG_EFL] = (greg_t)((g[REG_EFL] & ~0x0DD5L) | (c->EFlags & 0x0DD5));
    }
    if ((flags & CONTEXT_INTEGER) == CONTEXT_INTEGER) {
        g[REG_RAX] = (greg_t)c->Rax; g[REG_RCX] = (greg_t)c->Rcx; g[REG_RDX] = (greg_t)c->Rdx; g[REG_RBX] = (greg_t)c->Rbx;
        g[REG_RBP] = (greg_t)c->Rbp; g[REG_RSI] = (greg_t)c->Rsi; g[REG_RDI] = (greg_t)c->Rdi;
        g[REG_R8] = (greg_t)c->R8; g[REG_R9] = (greg_t)c->R9; g[REG_R10] = (greg_t)c->R10; g[REG_R11] = (greg_t)c->R11;
        g[REG_R12] = (greg_t)c->R12; g[REG_R13] = (greg_t)c->R13; g[REG_R14] = (greg_t)c->R14; g[REG_R15] = (greg_t)c->R15;
    }
    if ((flags & CONTEXT_FLOATING_POINT) == CONTEXT_FLOATING_POINT && uc->uc_mcontext.fpregs) {
        uint8_t *fp = (uint8_t *)uc->uc_mcontext.fpregs;
        memcpy(fp, &c->FltSave, 24);                  /* control, status, tag, opcode, pointers */
        memcpy(fp + 24, &c->MxCsr, 4);
        memcpy(fp + 32, c->FltSave.FloatRegisters, 8 * 16 + 16 * 16);
    }
}

static int code_byte(uint64_t at, int i) { return ((const uint8_t *)at)[i]; }

/* the Windows exception for a fault, from the signal and the CPU's trap number and error code */
static void fault_record_of(int sig, siginfo_t *si, ucontext_t *uc, EXCEPTION_RECORD *rec, CONTEXT *ctx) {
    greg_t *g = uc->uc_mcontext.gregs;
    uint64_t rip = (uint64_t)g[REG_RIP], trap = (uint64_t)g[REG_TRAPNO], err = (uint64_t)g[REG_ERR];
    memset(rec, 0, sizeof *rec);
    rec->ExceptionAddress = (void *)rip;
    switch (sig) {
    case SIGSEGV: case SIGBUS:
        if (trap == 14) {
            rec->ExceptionCode = sig == SIGBUS ? STATUS_IN_PAGE_ERROR : STATUS_ACCESS_VIOLATION;
            rec->NumberParameters = sig == SIGBUS ? 3 : 2;
            rec->ExceptionInformation[0] = (err & 0x10) ? 8 : (err & 2) ? 1 : 0;
            rec->ExceptionInformation[1] = (uint64_t)si->si_addr;
            rec->ExceptionInformation[2] = 0xC000009C;   /* STATUS_DEVICE_DATA_ERROR */
        }
        else if (trap == 17) rec->ExceptionCode = STATUS_DATATYPE_MISALIGNMENT;
        else {
            int b0 = code_byte(rip, 0), b1 = code_byte(rip, 1);
            if (b0 == 0xCD && (b1 == 0x03 || b1 == 0x2D)) { rec->ExceptionCode = STATUS_BREAKPOINT; rec->NumberParameters = 1; }
            else if (b0 == 0xCD && b1 == 0x2C) rec->ExceptionCode = STATUS_ASSERTION_FAILURE;
            else if (b0 == 0xF4 || b0 == 0xFA || b0 == 0xFB || (b0 >= 0xE4 && b0 <= 0xE7) || (b0 >= 0xEC && b0 <= 0xEF) ||
                     (b0 >= 0x6C && b0 <= 0x6F) || (b0 == 0x0F && (b1 == 0x01 || b1 == 0x06 || b1 == 0x20 || b1 == 0x22 || b1 == 0x30 || b1 == 0x32)))
                rec->ExceptionCode = STATUS_PRIVILEGED_INSTRUCTION;
            else {   /* a general protection fault on a memory access: Windows reports an unknown address */
                rec->ExceptionCode = STATUS_ACCESS_VIOLATION; rec->NumberParameters = 2;
                rec->ExceptionInformation[1] = UINT64_MAX;
            }
        }
        break;
    case SIGILL: rec->ExceptionCode = STATUS_ILLEGAL_INSTRUCTION; break;
    case SIGFPE:
        if (trap == 0) rec->ExceptionCode = STATUS_INTEGER_DIVIDE_BY_ZERO;
        else if (trap == 19) { rec->ExceptionCode = STATUS_FLOAT_MULTIPLE_TRAPS; rec->NumberParameters = 2; rec->ExceptionInformation[1] = ctx->MxCsr; }
        else switch (si->si_code) {
            case FPE_INTDIV: rec->ExceptionCode = STATUS_INTEGER_DIVIDE_BY_ZERO; break;
            case FPE_INTOVF: rec->ExceptionCode = 0xC0000095; break;
            case FPE_FLTDIV: rec->ExceptionCode = 0xC000008E; break;
            case FPE_FLTOVF: rec->ExceptionCode = 0xC0000091; break;
            case FPE_FLTUND: rec->ExceptionCode = 0xC0000093; break;
            case FPE_FLTRES: rec->ExceptionCode = 0xC000008F; break;
            case FPE_FLTSUB: rec->ExceptionCode = 0xC000008C; break;
            default: rec->ExceptionCode = 0xC0000090; break;
        }
        break;
    case SIGTRAP:
        if (si->si_code == TRAP_TRACE || si->si_code == TRAP_HWBKPT) rec->ExceptionCode = STATUS_SINGLE_STEP;
        else {
            rec->ExceptionCode = STATUS_BREAKPOINT; rec->NumberParameters = 1;
            if (code_byte(rip - 1, 0) == 0xCC) { ctx->Rip = rip - 1; rec->ExceptionAddress = (void *)(rip - 1); }   /* both point at the int3, as on Windows */
        }
        break;
    }
}

static void __attribute__((noreturn)) last_resort(int sig, siginfo_t *si, ucontext_t *uc, const char *why) {
    uint64_t rip = (uint64_t)uc->uc_mcontext.gregs[REG_RIP];
    if (why) { char m[160]; int n = snprintf(m, sizeof m, "mnw: %s\n", why); if (write(2, m, (size_t)n) < 0) {} }
    mnw_crash_report(0, (void *)rip, si->si_addr, sig);
    _exit(128 + sig);
}

static void on_fault(int sig, siginfo_t *si, void *ucv) {
    ucontext_t *uc = ucv; greg_t *g = uc->uc_mcontext.gregs;
    uint64_t gs = 0;
    syscall(SYS_arch_prctl, ARCH_GET_GS, &gs);
    if (!gs) last_resort(sig, si, uc, NULL);   /* not a Windows thread */
    uint8_t *teb = (uint8_t *)gs;
    uint64_t lo = U64(teb + 0x1478) ? U64(teb + 0x1478) : U64(teb + 0x10), rsp = (uint64_t)g[REG_RSP];
    uint64_t at = ((rsp - 128 - sizeof(struct fault_frame)) & ~15ULL);
    if (rsp > U64(teb + 0x08) || at < lo + 0x1000) last_resort(sig, si, uc, "the program ran out of stack.");
    if (sig == SIGSEGV && (uint64_t)g[REG_TRAPNO] == 13 && code_byte((uint64_t)g[REG_RIP], 0) == 0xCD && code_byte((uint64_t)g[REG_RIP], 1) == 0x29) {
        char m[160]; int n = snprintf(m, sizeof m, "mnw: the program stopped itself with __fastfail(%llu).\n", (unsigned long long)g[REG_RCX]);
        if (write(2, m, (size_t)n) < 0) {}
        _exit(0xC0000409 & 0xFF);   /* STATUS_STACK_BUFFER_OVERRUN: no handler runs, as on Windows */
    }
    struct fault_frame *f = (struct fault_frame *)at;
    mnw_ucontext_to_context(uc, &f->ctx, CONTEXT_FULL | CONTEXT_SEGMENTS);
    fault_record_of(sig, si, uc, &f->rec, &f->ctx);
    fault_signal = sig; fault_record = &f->rec;
    g[REG_RSP] = (greg_t)at;
    g[REG_RIP] = (greg_t)mnw_fault_tramp;
    g[REG_EFL] &= ~0x500L;   /* direction and trap flags clear for the dispatcher */
}

void __attribute__((used, noreturn)) mnw_fault_dispatch(CONTEXT *ctx, EXCEPTION_RECORD *rec) {
    raise_record(rec, ctx, 1);
}

#define ALTSTACK (64 << 10)
static __thread void *altstack;
void mnw_seh_thread_init(void) {
    if (altstack) return;
    altstack = mmap(NULL, ALTSTACK, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (altstack == MAP_FAILED) { altstack = NULL; return; }
    stack_t ss = { .ss_sp = altstack, .ss_size = ALTSTACK };
    sigaltstack(&ss, NULL);
}
void mnw_seh_thread_done(void) {
    if (!altstack) return;
    stack_t ss = { .ss_flags = SS_DISABLE };
    sigaltstack(&ss, NULL);
    munmap(altstack, ALTSTACK); altstack = NULL;
}

static uint64_t pointer_cookie;
void mnw_seh_init(void) {
    struct sigaction sa = { .sa_sigaction = on_fault, .sa_flags = SA_SIGINFO | SA_ONSTACK };
    sigemptyset(&sa.sa_mask);
    sigaction(SIGSEGV, &sa, NULL); sigaction(SIGBUS, &sa, NULL); sigaction(SIGILL, &sa, NULL);
    sigaction(SIGFPE, &sa, NULL); sigaction(SIGTRAP, &sa, NULL);
    mnw_seh_thread_init();
    while (!pointer_cookie) if (getrandom(&pointer_cookie, sizeof pointer_cookie, 0) != sizeof pointer_cookie) pointer_cookie = (uint64_t)getpid() * 0x9E3779B97F4A7C15ULL;
}

/* ---------- the rest ---------- */

/* Windows' scheme: XOR with a per-process secret, then rotate by its low six bits. */
static void *WINAPI EncodePointer(void *p) {
    uint64_t v = (uint64_t)p ^ pointer_cookie; unsigned r = pointer_cookie & 63;
    return (void *)(r ? (v >> r) | (v << (64 - r)) : v);
}
static void *WINAPI DecodePointer(void *p) {
    uint64_t v = (uint64_t)p; unsigned r = pointer_cookie & 63;
    return (void *)((r ? (v << r) | (v >> (64 - r)) : v) ^ pointer_cookie);
}

static uint16_t WINAPI RtlCaptureStackBackTrace(DWORD skip, DWORD want, void **out, DWORD *hash) {
    CONTEXT c, next; struct walk w; int exact = 0; DWORD n = 0; uint64_t sum = 0;
    mnw_RtlCaptureContext(&c);
    if (!step(UNW_FLAG_NHANDLER, &c, &next, &w, &exact)) return 0;   /* this function's own frame */
    c = next;
    for (DWORD i = 0; n < want && i < 4096 && c.Rip && frame_ok(c.Rsp); i++) {
        if (i >= skip) { out[n++] = (void *)c.Rip; sum += c.Rip; }
        if (!step(UNW_FLAG_NHANDLER, &c, &next, &w, &exact)) break;
        c = next;
    }
    if (hash) *hash = (DWORD)sum;
    return (uint16_t)n;
}

static BOOL WINAPI TerminateProcess(HANDLE h, unsigned code) {
    if (h != (HANDLE)(intptr_t)-1) { mnw_set_last_error(ERROR_ACCESS_DENIED); return 0; }   /* other programs: with process creation */
    fflush(NULL);
    _exit((int)code);
}

const struct mnw_export mnw_k32_except[] = {
    EXPORT("RaiseException", mnw_RaiseException), EXPORT("RtlCaptureContext", mnw_RtlCaptureContext),
    EXPORT("RtlLookupFunctionEntry", mnw_RtlLookupFunctionEntry), EXPORT("RtlPcToFileHeader", mnw_RtlPcToFileHeader),
    EXPORT("RtlVirtualUnwind", RtlVirtualUnwind), EXPORT("RtlUnwindEx", mnw_RtlUnwindEx), EXPORT("RtlUnwind", RtlUnwind),
    EXPORT("RtlRestoreContext", mnw_RtlRestoreContext), EXPORT("RtlAddFunctionTable", RtlAddFunctionTable),
    EXPORT("RtlDeleteFunctionTable", RtlDeleteFunctionTable), EXPORT("RtlCaptureStackBackTrace", RtlCaptureStackBackTrace),
    EXPORT("AddVectoredExceptionHandler", AddVectoredExceptionHandler), EXPORT("RemoveVectoredExceptionHandler", RemoveVectoredExceptionHandler),
    EXPORT("AddVectoredContinueHandler", AddVectoredContinueHandler), EXPORT("RemoveVectoredContinueHandler", RemoveVectoredContinueHandler),
    EXPORT("SetUnhandledExceptionFilter", SetUnhandledExceptionFilter), EXPORT("UnhandledExceptionFilter", UnhandledExceptionFilter),
    EXPORT("EncodePointer", EncodePointer), EXPORT("DecodePointer", DecodePointer), EXPORT("DebugBreak", mnw_DebugBreak),
    EXPORT("TerminateProcess", TerminateProcess),
    { NULL, NULL } };
const struct mnw_export mnw_nt_except[] = {
    EXPORT("RtlRaiseException", mnw_RtlRaiseException), EXPORT("RtlCaptureContext", mnw_RtlCaptureContext),
    EXPORT("RtlLookupFunctionEntry", mnw_RtlLookupFunctionEntry), EXPORT("RtlPcToFileHeader", mnw_RtlPcToFileHeader),
    EXPORT("RtlVirtualUnwind", RtlVirtualUnwind), EXPORT("RtlUnwindEx", mnw_RtlUnwindEx), EXPORT("RtlUnwind", RtlUnwind),
    EXPORT("RtlRestoreContext", mnw_RtlRestoreContext), EXPORT("RtlAddFunctionTable", RtlAddFunctionTable),
    EXPORT("RtlDeleteFunctionTable", RtlDeleteFunctionTable), EXPORT("RtlCaptureStackBackTrace", RtlCaptureStackBackTrace),
    EXPORT("RtlAddVectoredExceptionHandler", AddVectoredExceptionHandler), EXPORT("RtlRemoveVectoredExceptionHandler", RemoveVectoredExceptionHandler),
    EXPORT("RtlAddVectoredContinueHandler", AddVectoredContinueHandler), EXPORT("RtlRemoveVectoredContinueHandler", RemoveVectoredContinueHandler),
    EXPORT("RtlEncodePointer", EncodePointer), EXPORT("RtlDecodePointer", DecodePointer), EXPORT("DbgBreakPoint", mnw_DebugBreak),
    { NULL, NULL } };
