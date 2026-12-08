/* The language handlers of MSVC-built code and the C++ runtime around them, as vcruntime140 provides them:
   __C_specific_handler for __try, __except and __finally; __CxxFrameHandler3 and 4 with _CxxThrowException for C++
   exceptions; terminate; the std::exception and type_info helpers; RTTI casts; setjmp and longjmp. */
#define _GNU_SOURCE
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include "seh.h"

#define RVA(base, r) ((void *)((uint64_t)(base) + (uint32_t)(r)))
#define CONTAINER(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
extern const char mnw_ret_g[];   /* where mnw_guarded_call's call returns */

struct scope_table { DWORD count; struct { DWORD begin, end, handler, target; } rec[]; };
typedef int32_t (WINAPI *seh_filter)(EXCEPTION_POINTERS *, void *frame);
typedef void (WINAPI *seh_finally)(uint8_t abnormal, void *frame);

static int WINAPI C_specific_handler(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) {
    const struct scope_table *t = dc->HandlerData;
    uint64_t base = dc->ImageBase, pc = dc->ControlPc - base;
    if (!(rec->ExceptionFlags & EXCEPTION_UNWIND)) {
        EXCEPTION_POINTERS ep = { rec, ctx };
        for (DWORD i = dc->ScopeIndex; i < t->count; i++) {
            if (pc < t->rec[i].begin || pc >= t->rec[i].end || !t->rec[i].target) continue;
            int32_t f = t->rec[i].handler == 1 ? EXCEPTION_EXECUTE_HANDLER : ((seh_filter)RVA(base, t->rec[i].handler))(&ep, frame);
            if (f < 0) return ExceptionContinueExecution;
            if (f > 0) mnw_RtlUnwindEx(frame, RVA(base, t->rec[i].target), rec, (void *)(uint64_t)rec->ExceptionCode,
                                       dc->ContextRecord, dc->HistoryTable);
        }
        return ExceptionContinueSearch;
    }
    uint64_t target = dc->TargetIp - base;
    int at_target = (rec->ExceptionFlags & EXCEPTION_TARGET_UNWIND) != 0;
    for (DWORD i = dc->ScopeIndex; i < t->count; i++) {
        if (pc < t->rec[i].begin || pc >= t->rec[i].end) continue;
        if (at_target) {   /* scopes that also enclose the target stay */
            DWORD j;
            for (j = 0; j < t->count; j++)
                if (target >= t->rec[j].begin && target < t->rec[j].end &&
                    t->rec[j].handler == t->rec[i].handler && t->rec[j].target == t->rec[i].target) break;
            if (j < t->count) break;
        }
        if (t->rec[i].target) {
            if (at_target && target == t->rec[i].target) break;
        }
        else {
            dc->ScopeIndex = i + 1;
            ((seh_finally)RVA(base, t->rec[i].handler))(1, frame);
        }
    }
    return ExceptionContinueSearch;
}

/* a return or goto out of a __try: the __finally blocks between run first */
static void WINAPI local_unwind(void *frame, void *target) {
    CONTEXT ctx;
    mnw_RtlUnwindEx(frame, target, NULL, NULL, &ctx, NULL);
}


/* ---------- the thread's exception state ---------- */

struct active;
static __thread struct {
    EXCEPTION_RECORD *cur; CONTEXT *cur_ctx;   /* the exception the innermost running catch block caught */
    int uncaught;                              /* thrown and not caught yet */
    struct active *catches;                    /* running catch blocks, innermost first */
    void (WINAPI *terminate_fn)(void);         /* set_terminate's, one per thread as in the UCRT */
} ts;

static int WINAPI abort_on_exception(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) {
    if (!(rec->ExceptionFlags & EXCEPTION_UNWIND)) mnw_abort();
    return ExceptionContinueSearch;
}
static __attribute__((noreturn)) void WINAPI cxx_terminate(void) {
    void (WINAPI *f)(void) = ts.terminate_fn;
    if (f) { struct mnw_guard g = { abort_on_exception }; mnw_guarded_call((void *)f, 0, 0, &g); }
    mnw_abort();
}

#define CXX_EXCEPTION 0xE06D7363u
#define CXX_MAGIC 0x19930520u
#define CXX_MAGIC_PURE 0x01994000u

/* Destructors, copy constructors and unwind funclets run with a C++ exception not allowed out of them. */
static int WINAPI no_cxx_escape(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) {
    if (!(rec->ExceptionFlags & EXCEPTION_UNWIND) && rec->ExceptionCode == CXX_EXCEPTION) cxx_terminate();
    return ExceptionContinueSearch;
}
static struct mnw_guard no_cxx = { no_cxx_escape };
struct call3 { void *fn; uint64_t a, b, c; };
static uint64_t WINAPI call3_thunk(uint64_t k, uint64_t unused) {
    struct call3 *c = (struct call3 *)k;
    return ((uint64_t (WINAPI *)(uint64_t, uint64_t, uint64_t))c->fn)(c->a, c->b, c->c);
}
static uint64_t call_nothrow(void *fn, uint64_t a, uint64_t b) { return mnw_guarded_call(fn, a, b, &no_cxx); }
static uint64_t call_nothrow3(void *fn, uint64_t a, uint64_t b, uint64_t c) {
    struct call3 k = { fn, a, b, c };
    return mnw_guarded_call((void *)call3_thunk, (uint64_t)&k, 0, &no_cxx);
}

/* ---------- what the compiler emits ---------- */

typedef struct { const void *vtable; void *spare; char name[]; } type_descriptor;
typedef struct { int mdisp, pdisp, vdisp; } pmd;
typedef struct { DWORD flags; int type; pmd off; int size; int copy; } catchable_type;
typedef struct { int count; int types[]; } catchable_array;
typedef struct { DWORD attrs; int dtor; int forward; int catchables; } throw_info;
enum { CT_SIMPLE = 1, CT_BYREF_ONLY = 2, CT_HAS_VBASE = 4 };
enum { TI_CONST = 1, TI_VOLATILE = 2, TI_UNALIGNED = 4, TI_PURE = 8 };
enum { HT_CONST = 1, HT_VOLATILE = 2, HT_UNALIGNED = 4, HT_REFERENCE = 8, HT_STD_DOTDOT = 0x40 };

typedef struct { DWORD magic; int max_state, unwind_map; DWORD ntry; int try_map; DWORD nip; int ip_map, unwind_help, es_types, flags; } func_info3;
typedef struct { int to_state, action; } unwind3;
typedef struct { int low, high, catch_high, ncatch, handlers; } try3;
typedef struct { DWORD adj; int type, disp_obj, handler, disp_frame; } handler3;
typedef struct { int ip, state; } ip3;

static int is_cxx(const EXCEPTION_RECORD *r) {
    return r && r->ExceptionCode == CXX_EXCEPTION && r->NumberParameters == 4 &&
           (r->ExceptionInformation[0] - CXX_MAGIC <= 2 || r->ExceptionInformation[0] == CXX_MAGIC_PURE);
}
#define OBJ(r) ((void *)(r)->ExceptionInformation[1])
#define TI(r) ((const throw_info *)(r)->ExceptionInformation[2])
#define TI_BASE(r) ((r)->ExceptionInformation[3])

static void *adjust(void *obj, const pmd *p) {   /* a base class subobject, through the vbtable if it is virtual */
    char *r = (char *)obj + p->mdisp;
    if (p->pdisp >= 0) r += *(const int *)(*(const char **)((char *)obj + p->pdisp) + p->vdisp) + p->pdisp;
    return r;
}

/* FH4 packs its tables: unsigned numbers in 1 to 5 bytes, the low bits saying how many */
static uint32_t rd_u(const uint8_t **pp) {
    const uint8_t *p = *pp; uint32_t v;
    if (!(p[0] & 1)) { v = p[0] >> 1; *pp = p + 1; }
    else if (!(p[0] & 2)) { v = (uint32_t)(p[0] >> 2) | (uint32_t)p[1] << 6; *pp = p + 2; }
    else if (!(p[0] & 4)) { v = (uint32_t)(p[0] >> 3) | (uint32_t)p[1] << 5 | (uint32_t)p[2] << 13; *pp = p + 3; }
    else if (!(p[0] & 8)) { v = (uint32_t)(p[0] >> 4) | (uint32_t)p[1] << 4 | (uint32_t)p[2] << 12 | (uint32_t)p[3] << 20; *pp = p + 4; }
    else { memcpy(&v, p + 1, 4); *pp = p + 5; }
    return v;
}
static int32_t rd_i(const uint8_t **pp) { int32_t v; memcpy(&v, *pp, 4); *pp += 4; return v; }

/* One function's (or catch funclet's) tables, FH3 or FH4, behind one set of accessors. */
struct tryblock { int low, high, catch_high, ncatch; const void *catches; };
struct catchinfo { DWORD adj; const type_descriptor *type; int disp_obj, disp_frame; uint64_t handler, cont[2]; int ncont; };
struct fninfo {
    int fh4; uint64_t base; DISPATCHER_CONTEXT *dc; const void *info;
    const func_info3 *f3;
    uint8_t header; uint32_t unwind_rva, try_rva, ip_rva, disp_frame;
    int ehs, noexcept;
    uint32_t start;              /* the dispatched code's own start, FH4's origin for offsets */
    uint64_t frame, parent;      /* this frame; the function's own, which a catch funclet reaches through a slot */
    int funclet, ftb_known; struct tryblock ftb;   /* a catch funclet: the try block it is a catch of */
};
struct active {
    struct active *next;
    uint64_t target, parent, handler;   /* the frame whose try block caught it, the function's frame, the funclet */
    int low, high, catch_high, live, cxx;
    EXCEPTION_RECORD *rec, *prev_rec; CONTEXT *ctx, *prev_ctx;
};

static int ntry(const struct fninfo *f) {
    if (!f->fh4) return (int)f->f3->ntry;
    if (!f->try_rva) return 0;
    const uint8_t *p = RVA(f->base, f->try_rva);
    return (int)rd_u(&p);
}
static void get_try(const struct fninfo *f, int i, struct tryblock *t) {
    if (!f->fh4) {
        const try3 *e = (const try3 *)RVA(f->base, f->f3->try_map) + i;
        *t = (struct tryblock){ e->low, e->high, e->catch_high, e->ncatch, RVA(f->base, e->handlers) };
        return;
    }
    const uint8_t *p = RVA(f->base, f->try_rva);
    rd_u(&p);
    for (int k = 0;; k++) {
        t->low = (int)rd_u(&p); t->high = (int)rd_u(&p); t->catch_high = (int)rd_u(&p);
        uint32_t h = (uint32_t)rd_i(&p);
        if (k == i) { const uint8_t *q = RVA(f->base, h); t->ncatch = (int)rd_u(&q); t->catches = q; return; }
    }
}
static void get_catch(const struct fninfo *f, const struct tryblock *t, int j, struct catchinfo *c) {
    memset(c, 0, sizeof *c);
    if (!f->fh4) {
        const handler3 *h = (const handler3 *)t->catches + j;
        c->adj = h->adj; c->type = h->type ? RVA(f->base, h->type) : NULL;
        c->disp_obj = h->disp_obj; c->disp_frame = h->disp_frame; c->handler = f->base + (uint32_t)h->handler;
        return;
    }
    const uint8_t *p = t->catches;
    for (int k = 0; k <= j; k++) {
        memset(c, 0, sizeof *c);
        uint8_t hdr = *p++;
        if (hdr & 1) c->adj = rd_u(&p);
        if (hdr & 2) { int32_t r = rd_i(&p); c->type = r ? RVA(f->base, r) : NULL; }
        if (hdr & 4) c->disp_obj = (int)rd_u(&p);
        c->handler = f->base + (uint32_t)rd_i(&p);
        c->ncont = (hdr >> 4) & 3;
        if (c->ncont > 2) c->ncont = 2;
        for (int n = 0; n < c->ncont; n++) c->cont[n] = f->base + (hdr & 8 ? (uint32_t)rd_i(&p) : f->start + rd_u(&p));
    }
}
static int ip_state(const struct fninfo *f, uint64_t pc) {
    int state = -1;
    if (!f->fh4) {
        const ip3 *m = RVA(f->base, f->f3->ip_map);
        for (DWORD i = 0; i < f->f3->nip; i++) { if (pc < f->base + (uint32_t)m[i].ip) break; state = m[i].state; }
        return state;
    }
    const uint8_t *p = RVA(f->base, f->ip_rva);
    if (f->header & 2) {   /* separated code: one map per piece */
        uint32_t n = rd_u(&p); const uint8_t *map = NULL;
        for (uint32_t i = 0; i < n; i++) { uint32_t at = (uint32_t)rd_i(&p), m = (uint32_t)rd_i(&p); if (at == f->start) map = RVA(f->base, m); }
        if (!map) return -1;
        p = map;
    }
    uint32_t n = rd_u(&p); uint64_t ip = f->base + f->start;
    for (uint32_t i = 0; i < n; i++) { ip += rd_u(&p); if (pc < ip) break; state = (int)rd_u(&p) - 1; }
    return state;
}
static void skip_uw4(const uint8_t **p) {
    uint32_t v = rd_u(p);
    if ((v & 3) == 1 || (v & 3) == 2) { rd_i(p); rd_u(p); }
    else if ((v & 3) == 3) rd_i(p);
}
/* What leaving `state` takes (kind 1: destructor on an object in the frame, 2: on a pointer in the frame,
   3: an unwind funclet), and the state it leaves for. */
static int unwind_entry(const struct fninfo *f, int state, int *next, int *kind, uint64_t *fn, uint32_t *obj) {
    *kind = 0; *fn = 0; *obj = 0; *next = -1;
    if (!f->fh4) {
        if (state < 0 || state >= f->f3->max_state) return 0;
        const unwind3 *u = (const unwind3 *)RVA(f->base, f->f3->unwind_map) + state;
        *next = u->to_state;
        if (u->action) { *kind = 3; *fn = f->base + (uint32_t)u->action; }
        return 1;
    }
    if (!f->unwind_rva) return 0;
    const uint8_t *p = RVA(f->base, f->unwind_rva);
    uint32_t n = rd_u(&p);
    if (state < 0 || (uint32_t)state >= n) return 0;
    const uint8_t *first = p;
    for (int i = 0; i < state; i++) skip_uw4(&p);
    const uint8_t *e = p;
    uint32_t v = rd_u(&p);
    *kind = (int)(v & 3);
    if (*kind == 1 || *kind == 2) { *fn = f->base + (uint32_t)rd_i(&p); *obj = rd_u(&p); }
    else if (*kind == 3) *fn = f->base + (uint32_t)rd_i(&p);
    const uint8_t *prev = e - (v >> 2), *q = first;   /* the next state's entry, counted back from this one */
    if (prev != e) for (int i = 0; i < state && q <= prev; i++) { if (q == prev) { *next = i; break; } skip_uw4(&q); }
    return 1;
}
static void unwind_to(const struct fninfo *f, int state, int target) {
    while (state > target) {
        int next, kind; uint64_t fn; uint32_t obj;
        if (!unwind_entry(f, state, &next, &kind, &fn, &obj)) cxx_terminate();
        if (fn) {
            if (kind == 1) call_nothrow((void *)fn, f->parent + obj, 0);
            else if (kind == 2) call_nothrow((void *)fn, *(uint64_t *)(f->parent + obj), 0);
            else call_nothrow((void *)fn, f->parent, f->parent);
        }
        state = next;
    }
}

static uint32_t primary_start(uint64_t base, const RUNTIME_FUNCTION *rf) {   /* past chained unwind information */
    for (int i = 0; i < 32; i++) {
        if (rf->UnwindData & 1) { rf = RVA(base, rf->UnwindData & ~1u); continue; }
        const uint8_t *ui = RVA(base, rf->UnwindData);
        if (!((ui[0] >> 3) & UNW_FLAG_CHAININFO)) break;
        rf = (const RUNTIME_FUNCTION *)(ui + 4 + ((ui[2] + 1u) & ~1u) * 2);
    }
    return rf->BeginAddress;
}
static int fn_init(struct fninfo *f, DISPATCHER_CONTEXT *dc, int fh4) {
    memset(f, 0, sizeof *f);
    f->fh4 = fh4; f->base = dc->ImageBase; f->dc = dc; f->frame = f->parent = dc->EstablisherFrame;
    f->start = dc->FunctionEntry->BeginAddress;
    f->info = RVA(f->base, *(const uint32_t *)dc->HandlerData);
    if (!fh4) {
        f->f3 = f->info;
        DWORD m = f->f3->magic & 0x1FFFFFFF;
        if (m < CXX_MAGIC || m > CXX_MAGIC + 2) return 0;
        if (m == CXX_MAGIC + 2) { f->ehs = f->f3->flags & 1; f->noexcept = (f->f3->flags & 4) != 0; }
    }
    else {
        const uint8_t *p = f->info;
        f->header = *p++;
        if (f->header & 0x80) return 0;
        if (f->header & 4) rd_u(&p);
        if (f->header & 8) f->unwind_rva = (uint32_t)rd_i(&p);
        if (f->header & 0x10) f->try_rva = (uint32_t)rd_i(&p);
        f->ip_rva = (uint32_t)rd_i(&p);
        if (f->header & 1) f->disp_frame = rd_u(&p);
        f->ehs = (f->header & 0x20) != 0; f->noexcept = (f->header & 0x40) != 0;
    }
    uint64_t begin = f->base + primary_start(f->base, dc->FunctionEntry);
    for (int i = 0, n = ntry(f); i < n && !f->funclet; i++) {
        struct tryblock t; get_try(f, i, &t);
        for (int j = 0; j < t.ncatch; j++) {
            struct catchinfo c; get_catch(f, &t, j, &c);
            if (c.handler != begin) continue;
            f->funclet = f->ftb_known = 1; f->ftb = t;
            f->parent = *(uint64_t *)(f->frame + (fh4 ? f->disp_frame : (uint32_t)c.disp_frame));
            break;
        }
    }
    if (!f->funclet && fh4 && (f->header & 1)) {   /* a catch funclet whose tables don't list its try block */
        f->funclet = 1; f->parent = *(uint64_t *)(f->frame + f->disp_frame);
        for (struct active *a = ts.catches; a; a = a->next)
            if (a->handler == begin && a->parent == f->parent) { f->ftb = (struct tryblock){ a->low, a->high, a->catch_high, 0, NULL }; f->ftb_known = 1; break; }
    }
    return 1;
}

/* ---------- running catch blocks ---------- */

/* Entries live in call_catch_block's frame; any below the caller's frame belong to stack that is gone. */
static void __attribute__((noinline)) prune(void) {
    uint64_t here = (uint64_t)__builtin_frame_address(0);
    while (ts.catches && (uint64_t)ts.catches < here) {
        struct active *a = ts.catches;
        if (a->live) { ts.cur = a->prev_rec; ts.cur_ctx = a->prev_ctx; }
        ts.catches = a->next;
    }
}
static void unlink_active(struct active *a) {
    for (struct active **p = &ts.catches; *p; p = &(*p)->next) if (*p == a) { *p = a->next; return; }
}
static void destroy_object(const EXCEPTION_RECORD *x) {
    const throw_info *ti = TI(x);
    if (ti && ti->dtor && OBJ(x)) call_nothrow(RVA(TI_BASE(x), ti->dtor), (uint64_t)OBJ(x), 0);
}
static void end_catch(struct active *a, int keep) {
    ts.cur = a->prev_rec; ts.cur_ctx = a->prev_ctx;
    if (!a->cxx || keep) return;
    for (struct active *o = ts.catches; o; o = o->next)
        if (o != a && o->live && o->cxx && OBJ(o->rec) == OBJ(a->rec)) return;   /* an outer catch still has it */
    destroy_object(a->rec);
}

/* A frame inside a try block whose catch is running searches as if past the catch: never that try block again. */
static int search_state(const struct fninfo *f, int s) {
    for (int again = 1; again;) {
        again = 0;
        for (struct active *a = ts.catches; a; a = a->next)
            if (a->live && a->target == f->frame && s >= a->low && s <= a->high) { s = a->catch_high; again = 1; }
    }
    return s;
}
static int in_scope(const struct fninfo *f, const struct tryblock *t) {   /* a funclet searches only its own nested tries */
    if (!f->funclet) return 1;
    return f->ftb_known && t->low > f->ftb.high && t->catch_high <= f->ftb.catch_high;
}

struct catch_guard { struct mnw_guard g; struct active a; };

/* The catch block leaves by an exception: its own exception is destroyed unless that is what leaves with it. */
static int WINAPI leaving_catch(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) {
    struct active *a = &CONTAINER(dc->HandlerData, struct catch_guard, g)->a;
    if (!(rec->ExceptionFlags & EXCEPTION_UNWIND) || !a->live) return ExceptionContinueSearch;
    a->live = 0;
    const EXCEPTION_RECORD *x = rec;
    if (rec->ExceptionCode == STATUS_UNWIND_CONSOLIDATE && rec->NumberParameters > 8 && rec->ExceptionInformation[8] == CXX_MAGIC)
        x = (const EXCEPTION_RECORD *)rec->ExceptionInformation[6];
    end_catch(a, a->cxx && is_cxx(x) && OBJ(x) == OBJ(a->rec));
    return ExceptionContinueSearch;
}

/* The consolidation callback: the catch funclet runs here, below the frames already unwound; its return value
   (or, for FH4, the continuation it names) is where the function goes on. */
static uint64_t WINAPI call_catch_block(EXCEPTION_RECORD *r) {
    prune();
    const uint64_t *i = r->ExceptionInformation;
    struct catch_guard g; memset(&g, 0, sizeof g);
    g.g.handler = leaving_catch;
    struct active *a = &g.a;
    a->target = i[9]; a->parent = i[1]; a->handler = i[2];
    a->low = (int)i[3]; a->high = (int)i[11]; a->catch_high = (int)i[10];
    a->live = 1; a->rec = (EXCEPTION_RECORD *)i[6]; a->ctx = (CONTEXT *)i[4]; a->cxx = is_cxx(a->rec);
    a->prev_rec = ts.cur; a->prev_ctx = ts.cur_ctx;
    a->next = ts.catches; ts.catches = a;
    ts.cur = a->rec; ts.cur_ctx = a->ctx;
    if (a->cxx && ts.uncaught > 0) ts.uncaught--;
    uint64_t cont = mnw_guarded_call((void *)a->handler, a->parent, a->parent, &g.g);
    if (i[14] && cont < i[14]) cont = i[12 + cont];
    a->live = 0;
    end_catch(a, 0);
    unlink_active(a);
    return cont;
}

static void build_catch_object(const struct fninfo *f, const struct catchinfo *c, const catchable_type *ct, const EXCEPTION_RECORD *x) {
    if (!c->type || !c->type->name[0] || !c->disp_obj) return;
    void *dst = (void *)(f->parent + (int64_t)c->disp_obj), *obj = OBJ(x);
    if (c->adj & HT_REFERENCE) { *(void **)dst = adjust(obj, &ct->off); return; }
    if (ct->flags & CT_SIMPLE) {
        memcpy(dst, obj, (size_t)ct->size);
        if (ct->size == 8 && *(void **)dst) *(void **)dst = adjust(*(void **)dst, &ct->off);
        return;
    }
    void *src = adjust(obj, &ct->off);
    if (!ct->copy) { memcpy(dst, src, (size_t)ct->size); return; }
    void *copy = RVA(TI_BASE(x), ct->copy);
    if (ct->flags & CT_HAS_VBASE) call_nothrow3(copy, (uint64_t)dst, (uint64_t)src, 1);
    else call_nothrow(copy, (uint64_t)dst, (uint64_t)src);
}

static __attribute__((noreturn)) void catch_it(const struct fninfo *f, EXCEPTION_RECORD *x, CONTEXT *xctx,
                                               const struct tryblock *t, const struct catchinfo *c, const catchable_type *ct) {
    if (ct) build_catch_object(f, c, ct, x);
    EXCEPTION_RECORD r = { STATUS_UNWIND_CONSOLIDATE, EXCEPTION_NONCONTINUABLE, NULL, NULL, 15, { 0 } };
    uint64_t *i = r.ExceptionInformation;
    i[0] = (uint64_t)call_catch_block; i[1] = f->parent; i[2] = c->handler; i[3] = (uint64_t)t->low;
    i[4] = (uint64_t)xctx; i[5] = (uint64_t)f->info; i[6] = (uint64_t)x; i[8] = CXX_MAGIC;
    i[9] = f->frame; i[10] = (uint64_t)t->catch_high; i[11] = (uint64_t)t->high;
    i[12] = c->cont[0]; i[13] = c->cont[1]; i[14] = (uint64_t)c->ncont;
    CONTEXT scratch;
    mnw_RtlUnwindEx((void *)f->frame, (void *)f->dc->ControlPc, &r, NULL, &scratch, f->dc->HistoryTable);
    cxx_terminate();
}

static int type_match(const struct catchinfo *c, const catchable_type *ct, const throw_info *ti, uint64_t tib) {
    if (!c->type || !c->type->name[0]) return 1;   /* catch (...) */
    const type_descriptor *t = RVA(tib, ct->type);
    if (t != c->type && strcmp(t->name, c->type->name)) return 0;
    if ((ct->flags & CT_BYREF_ONLY) && !(c->adj & HT_REFERENCE)) return 0;
    if ((ti->attrs & TI_CONST) && !(c->adj & HT_CONST)) return 0;
    if ((ti->attrs & TI_UNALIGNED) && !(c->adj & HT_UNALIGNED)) return 0;
    if ((ti->attrs & TI_VOLATILE) && !(c->adj & HT_VOLATILE)) return 0;
    return 1;
}

static int cxx_search(struct fninfo *f, EXCEPTION_RECORD *rec, CONTEXT *ctx) {
    EXCEPTION_RECORD *x = rec; CONTEXT *xctx = ctx;
    if (is_cxx(rec) && !TI(rec)) {   /* throw; : the exception being handled, again */
        if (!ts.cur) return ExceptionContinueSearch;
        x = ts.cur; xctx = ts.cur_ctx;
    }
    int s = search_state(f, ip_state(f, f->dc->ControlPc)), n = ntry(f);
    if (!is_cxx(x)) {   /* other exceptions reach catch (...) only in code built with /EHa */
        if (f->ehs) return ExceptionContinueSearch;
        for (int i = 0; i < n; i++) {
            struct tryblock t; get_try(f, i, &t);
            if (!in_scope(f, &t) || s < t.low || s > t.high) continue;
            for (int j = 0; j < t.ncatch; j++) {
                struct catchinfo c; get_catch(f, &t, j, &c);
                if ((!c.type || !c.type->name[0]) && !(c.adj & HT_STD_DOTDOT)) catch_it(f, x, xctx, &t, &c, NULL);
            }
        }
        return ExceptionContinueSearch;
    }
    const throw_info *ti = TI(x); uint64_t tib = TI_BASE(x);
    const catchable_array *ca = RVA(tib, ti->catchables);
    for (int i = 0; i < n; i++) {
        struct tryblock t; get_try(f, i, &t);
        if (!in_scope(f, &t) || s < t.low || s > t.high) continue;
        for (int j = 0; j < t.ncatch; j++) {
            struct catchinfo c; get_catch(f, &t, j, &c);
            for (int k = 0; k < ca->count; k++) {
                const catchable_type *ct = RVA(tib, ca->types[k]);
                if (type_match(&c, ct, ti, tib)) catch_it(f, x, xctx, &t, &c, ct);
            }
        }
    }
    if (f->noexcept) cxx_terminate();
    return ExceptionContinueSearch;
}

static int cxx_unwind(struct fninfo *f, EXCEPTION_RECORD *rec) {
    struct active *left = NULL;   /* a catch block of this frame that an exception has just left */
    for (struct active *a = ts.catches; a; a = a->next) if (!a->live && a->target == f->frame) { left = a; break; }
    int cur = left ? left->low : ip_state(f, f->dc->ControlPc), to;
    if (rec->ExceptionFlags & EXCEPTION_TARGET_UNWIND) {
        if (rec->ExceptionCode == STATUS_UNWIND_CONSOLIDATE && rec->NumberParameters > 9 &&
            rec->ExceptionInformation[0] == (uint64_t)call_catch_block) to = (int)rec->ExceptionInformation[3];
        else to = ip_state(f, f->dc->TargetIp);
    }
    else to = !f->funclet ? -1 : f->ftb_known ? f->ftb.high : cur;
    unwind_to(f, cur, to);
    if (left) unlink_active(left);
    return ExceptionContinueSearch;
}

static int cxx_frame_handler(EXCEPTION_RECORD *rec, CONTEXT *ctx, DISPATCHER_CONTEXT *dc, int fh4) {
    struct fninfo f;
    prune();
    if (!fn_init(&f, dc, fh4)) return ExceptionContinueSearch;
    if (rec->ExceptionFlags & EXCEPTION_UNWIND) return cxx_unwind(&f, rec);
    return cxx_search(&f, rec, ctx);
}
static int WINAPI CxxFrameHandler3(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) { return cxx_frame_handler(rec, ctx, dc, 0); }
static int WINAPI CxxFrameHandler4(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) { return cxx_frame_handler(rec, ctx, dc, 1); }

static void WINAPI CxxThrowException(void *obj, const throw_info *ti) {
    uint64_t args[4] = { CXX_MAGIC, (uint64_t)obj, (uint64_t)ti, 0 };
    if (ti) {
        void *img = NULL;
        mnw_RtlPcToFileHeader((void *)ti, &img);
        args[3] = (uint64_t)img;
        if (ti->attrs & TI_PURE) args[0] = CXX_MAGIC_PURE;
    }
    ts.uncaught++;
    mnw_RaiseException(CXX_EXCEPTION, EXCEPTION_NONCONTINUABLE, 4, args);
}

static void **WINAPI current_exception(void) { return (void **)&ts.cur; }
static void **WINAPI current_exception_context(void) { return (void **)&ts.cur_ctx; }
static int WINAPI uncaught_exceptions(void) { return ts.uncaught; }
static int WINAPI uncaught_exception(void) { return ts.uncaught > 0; }
static void *WINAPI set_terminate(void *f) { void *old = (void *)ts.terminate_fn; ts.terminate_fn = (void (WINAPI *)(void))f; return old; }
static void *WINAPI get_terminate(void) { return (void *)ts.terminate_fn; }
static void WINAPI purecall(void) { mnw_abort(); }
static void *WINAPI AdjustPointer(void *obj, const pmd *p) { return adjust(obj, p); }
static void WINAPI DestructExceptionObject(EXCEPTION_RECORD *x) { if (is_cxx(x)) destroy_object(x); }
static int WINAPI is_exception_typeof(const type_descriptor *t, EXCEPTION_POINTERS *ep) {
    const EXCEPTION_RECORD *x = ep ? ep->ExceptionRecord : NULL;
    if (!is_cxx(x) || !TI(x)) return 0;
    const catchable_array *ca = RVA(TI_BASE(x), TI(x)->catchables);
    for (int k = 0; k < ca->count; k++) {
        const catchable_type *ct = RVA(TI_BASE(x), ca->types[k]);
        if (!strcmp(((const type_descriptor *)RVA(TI_BASE(x), ct->type))->name, t->name)) return 1;
    }
    return 0;
}

/* ---------- std::exception and type_info ---------- */

struct std_exception_data { const char *what; uint8_t do_free; };
static void WINAPI std_exception_copy(const struct std_exception_data *from, struct std_exception_data *to) {
    if (!from->do_free || !from->what) { to->what = from->what; to->do_free = 0; return; }
    char *s = strdup(from->what);
    if (s) { to->what = s; to->do_free = 1; }
}
static void WINAPI std_exception_destroy(struct std_exception_data *d) {
    if (d->do_free) free((void *)d->what);
    d->what = NULL; d->do_free = 0;
}

struct ti_data { const char *undecorated; char decorated[]; };   /* a type_info past its vtable pointer */
static int WINAPI type_info_compare(const struct ti_data *a, const struct ti_data *b) {
    return a == b ? 0 : strcmp(a->decorated + 1, b->decorated + 1);
}
static uint64_t WINAPI type_info_hash(const struct ti_data *d) {   /* FNV-1a, as vcruntime hashes */
    uint64_t h = 14695981039346656037ull;
    for (const unsigned char *p = (const unsigned char *)d->decorated + 1; *p; p++) { h ^= *p; h *= 1099511628211ull; }
    return h;
}
static void WINAPI type_info_destroy_list(void *root) {   /* the names __std_type_info_name kept, on an SList */
    static void *(WINAPI *flush)(void *);
    if (!flush) flush = mnw_lookup("ntdll.dll", "RtlInterlockedFlushSList");
    for (void **e = flush(root); e;) { void **n = *e; free(e); e = n; }
}

/* ---------- run-time type information ---------- */

typedef struct { DWORD sig, offset, cd_offset; int type, hierarchy, self; } col_t;
typedef struct { DWORD sig, attrs, nbases; int bases; } chd_t;
typedef struct { int type; DWORD ncontained; pmd where; DWORD attrs; int hierarchy; } bcd_t;
enum { BCD_NOTVISIBLE = 1, BCD_AMBIGUOUS = 2, BCD_PRIVORPROT = 4, BCD_HASPCHD = 0x40 };

/* The exceptions vcruntime itself throws, with their vtables, RTTI and throw information laid out the MSVC way,
   image-relative to Mercury's own image. */
extern char __executable_start[];
struct std_exception { const void *vtable; struct std_exception_data data; };
enum { X_EXCEPTION, X_BAD_CAST, X_BAD_TYPEID, X_NON_RTTI, X_TYPE_INFO, NCLASS };
static const char *const own_names[NCLASS] = { ".?AVexception@std@@", ".?AVbad_cast@std@@", ".?AVbad_typeid@std@@",
                                               ".?AV__non_rtti_object@std@@", ".?AVtype_info@@" };
static const int own_bases[NCLASS][4] = { { X_EXCEPTION, -1 }, { X_BAD_CAST, X_EXCEPTION, -1 }, { X_BAD_TYPEID, X_EXCEPTION, -1 },
                                          { X_NON_RTTI, X_BAD_TYPEID, X_EXCEPTION, -1 }, { X_TYPE_INFO, -1 } };

static void *WINAPI exception_scalar_dtor(struct std_exception *e, unsigned flags) { std_exception_destroy(&e->data); if (flags & 1) free(e); return e; }
static const char *WINAPI exception_what(const struct std_exception *e) { return e->data.what ? e->data.what : "Unknown exception"; }
static void WINAPI exception_dtor(struct std_exception *e) { std_exception_destroy(&e->data); }
static void *WINAPI type_info_scalar_dtor(void *t, unsigned flags) { if (flags & 1) free(t); return t; }

static struct {
    struct { const void *vtable; void *spare; char name[32]; } td[NCLASS];
    col_t col[NCLASS]; chd_t chd[NCLASS]; bcd_t bcd[NCLASS]; int bca[NCLASS][4];
    catchable_type ct[NCLASS]; struct { int count; int types[4]; } cta[NCLASS];
    throw_info ti[NCLASS];
} own;
static struct { const void *col; void *fn[2]; } own_vt[NCLASS] = {
    [X_EXCEPTION] = { &own.col[X_EXCEPTION], { (void *)exception_scalar_dtor, (void *)exception_what } },
    [X_BAD_CAST] = { &own.col[X_BAD_CAST], { (void *)exception_scalar_dtor, (void *)exception_what } },
    [X_BAD_TYPEID] = { &own.col[X_BAD_TYPEID], { (void *)exception_scalar_dtor, (void *)exception_what } },
    [X_NON_RTTI] = { &own.col[X_NON_RTTI], { (void *)exception_scalar_dtor, (void *)exception_what } },
    [X_TYPE_INFO] = { &own.col[X_TYPE_INFO], { (void *)type_info_scalar_dtor, NULL } },
};
#define COPY_AS(k) \
    static struct std_exception *WINAPI copy_##k(struct std_exception *to, const struct std_exception *from) { \
        to->vtable = own_vt[k].fn; to->data.what = NULL; to->data.do_free = 0; std_exception_copy(&from->data, &to->data); return to; }
COPY_AS(X_EXCEPTION) COPY_AS(X_BAD_CAST) COPY_AS(X_BAD_TYPEID) COPY_AS(X_NON_RTTI)
static void *const own_copy[NCLASS] = { (void *)copy_X_EXCEPTION, (void *)copy_X_BAD_CAST, (void *)copy_X_BAD_TYPEID, (void *)copy_X_NON_RTTI, NULL };

static int own_rva(const void *p) { return (int)((const char *)p - __executable_start); }
__attribute__((constructor)) static void own_init(void) {
    for (int k = 0; k < NCLASS; k++) {
        own.td[k].vtable = own_vt[X_TYPE_INFO].fn; strcpy(own.td[k].name, own_names[k]);
        int n = 0;
        while (own_bases[k][n] >= 0) { own.bca[k][n] = own_rva(&own.bcd[own_bases[k][n]]); n++; }
        own.chd[k] = (chd_t){ 0, 0, (DWORD)n, own_rva(own.bca[k]) };
        own.bcd[k] = (bcd_t){ own_rva(&own.td[k]), (DWORD)n - 1, { 0, -1, 0 }, BCD_HASPCHD, own_rva(&own.chd[k]) };
        own.col[k] = (col_t){ 1, 0, 0, own_rva(&own.td[k]), own_rva(&own.chd[k]), own_rva(&own.col[k]) };
        if (k == X_TYPE_INFO) continue;
        own.ct[k] = (catchable_type){ 0, own_rva(&own.td[k]), { 0, -1, 0 }, (int)sizeof(struct std_exception), own_rva(own_copy[k]) };
        own.cta[k].count = n;
        for (int i = 0; i < n; i++) own.cta[k].types[i] = own_rva(&own.ct[own_bases[k][i]]);
        own.ti[k] = (throw_info){ 0, own_rva((void *)exception_dtor), 0, own_rva(&own.cta[k]) };
    }
}
static __attribute__((noreturn)) void throw_own(int k, const char *what) {
    struct std_exception e = { own_vt[k].fn, { what, 0 } };
    uint64_t args[4] = { CXX_MAGIC, (uint64_t)&e, (uint64_t)&own.ti[k], (uint64_t)__executable_start };
    ts.uncaught++;
    mnw_RaiseException(CXX_EXCEPTION, EXCEPTION_NONCONTINUABLE, 4, args);
    __builtin_unreachable();
}

static const col_t *col_of(void *in) { return (const col_t *)((*(void ***)in)[-1]); }
static uint64_t col_base(const col_t *c) { return (uint64_t)c - (uint32_t)c->self; }
static char *complete_object(void *in, const col_t *c) {
    char *o = (char *)in - c->offset;
    if (c->cd_offset) o += *(int *)((char *)in - c->cd_offset);
    return o;
}
static ptrdiff_t pmd_offset(char *complete, const pmd *p) {
    ptrdiff_t off = 0;
    if (p->pdisp >= 0) { off = p->pdisp; off += *(int *)(*(char **)(complete + off) + p->vdisp); }
    return off + p->mdisp;
}
static int same_type(const type_descriptor *a, const type_descriptor *b) { return a == b || !strcmp(a->name, b->name); }

static void *dynamic_cast_in(void *in, int32_t vfdelta, const type_descriptor *src, const type_descriptor *dst) {
    const col_t *c = col_of(in);
    uint64_t b = col_base(c);
    char *obj = complete_object(in, c);
    ptrdiff_t src_off = (char *)in - vfdelta - obj;
    const chd_t *h = RVA(b, c->hierarchy);
    const int *bca = RVA(b, h->bases);
    int n = (int)h->nbases;
#define BCD(i) ((const bcd_t *)RVA(b, bca[i]))
#define TD(i) ((const type_descriptor *)RVA(b, BCD(i)->type))
    /* down: a dst subobject that holds the source subobject, reached from it through public bases only */
    for (int t = 0; t < n; t++) {
        if (!same_type(TD(t), dst)) continue;
        int end = t + (int)BCD(t)->ncontained;
        for (int s = t; s <= end && s < n; s++) {
            if (!same_type(TD(s), src) || pmd_offset(obj, &BCD(s)->where) != src_off) continue;
            int ok = 1;
            for (int k = t + 1; k <= s; k++) if (k + (int)BCD(k)->ncontained >= s && (BCD(k)->attrs & BCD_PRIVORPROT)) ok = 0;
            if (ok) return obj + pmd_offset(obj, &BCD(t)->where);
        }
    }
    /* across: dst is a public base found once in the complete object, and the source is public there too */
    int src_public = 0;
    for (int s = 0; s < n; s++)
        if (same_type(TD(s), src) && pmd_offset(obj, &BCD(s)->where) == src_off && !(BCD(s)->attrs & BCD_NOTVISIBLE)) src_public = 1;
    if (!src_public) return NULL;
    ptrdiff_t found = 0; int count = 0;
    for (int t = 0; t < n; t++) {
        if (!same_type(TD(t), dst) || (BCD(t)->attrs & (BCD_NOTVISIBLE | BCD_AMBIGUOUS))) continue;
        ptrdiff_t off = pmd_offset(obj, &BCD(t)->where);
        if (count && off == found) continue;
        found = off; count++;
    }
#undef BCD
#undef TD
    return count == 1 ? obj + found : NULL;
}

/* An object without RTTI shows up as an access violation reading its vtable; that becomes std::__non_rtti_object. */
struct rtti_job { int op; void *in; int32_t vfdelta; const type_descriptor *src, *dst; void *out; };
static uint64_t WINAPI rtti_run(uint64_t p, uint64_t unused) {
    struct rtti_job *j = (struct rtti_job *)p;
    const col_t *c = col_of(j->in);
    if (j->op == 0) j->out = RVA(col_base(c), c->type);
    else if (j->op == 1) j->out = complete_object(j->in, c);
    else j->out = dynamic_cast_in(j->in, j->vfdelta, j->src, j->dst);
    return 0;
}
struct av_guard { struct mnw_guard g; int faulted; };
static int WINAPI catch_av(EXCEPTION_RECORD *rec, void *frame, CONTEXT *ctx, DISPATCHER_CONTEXT *dc) {
    if (!(rec->ExceptionFlags & EXCEPTION_UNWIND) && rec->ExceptionCode == STATUS_ACCESS_VIOLATION) {
        CONTAINER(dc->HandlerData, struct av_guard, g)->faulted = 1;
        mnw_RtlUnwindEx(frame, (void *)mnw_ret_g, rec, NULL, dc->ContextRecord, dc->HistoryTable);
    }
    return ExceptionContinueSearch;
}
static int rtti_guarded(struct rtti_job *j) {
    struct av_guard g = { { catch_av }, 0 };
    mnw_guarded_call((void *)rtti_run, (uint64_t)j, 0, &g.g);
    return !__atomic_load_n(&g.faulted, __ATOMIC_RELAXED);
}
static void *WINAPI RTtypeid(void *in) {
    if (!in) throw_own(X_BAD_TYPEID, "Attempted a typeid of nullptr pointer!");
    struct rtti_job j = { 0, in, 0, NULL, NULL, NULL };
    if (!rtti_guarded(&j)) throw_own(X_NON_RTTI, "Access violation - no RTTI data!");
    return j.out;
}
static void *WINAPI RTCastToVoid(void *in) {
    if (!in) return NULL;
    struct rtti_job j = { 1, in, 0, NULL, NULL, NULL };
    if (!rtti_guarded(&j)) throw_own(X_NON_RTTI, "Access violation - no RTTI data!");
    return j.out;
}
static void *WINAPI RTDynamicCast(void *in, int32_t vfdelta, void *src, void *dst, int is_reference) {
    if (!in) return NULL;
    struct rtti_job j = { 2, in, vfdelta, src, dst, NULL };
    if (!rtti_guarded(&j)) throw_own(X_NON_RTTI, "Access violation - no RTTI data!");
    if (!j.out && is_reference) throw_own(X_BAD_CAST, "Bad dynamic_cast!");
    return j.out;
}

/* ---------- setjmp and longjmp ---------- */

/* int _setjmp(jmp_buf, frame): frame is the caller's establisher frame, which longjmp unwinds to */
__asm__(
    ".text\n.globl mnw_setjmp\n.type mnw_setjmp,@function\nmnw_setjmp:\n.cfi_startproc\n"
    "movq %rdx,0x00(%rcx); movq %rbx,0x08(%rcx); leaq 8(%rsp),%rax; movq %rax,0x10(%rcx)\n"
    "movq %rbp,0x18(%rcx); movq %rsi,0x20(%rcx); movq %rdi,0x28(%rcx)\n"
    "movq %r12,0x30(%rcx); movq %r13,0x38(%rcx); movq %r14,0x40(%rcx); movq %r15,0x48(%rcx)\n"
    "movq (%rsp),%rax; movq %rax,0x50(%rcx)\n"
    "stmxcsr 0x58(%rcx); fnstcw 0x5c(%rcx); movw $0,0x5e(%rcx)\n"
    "movdqu %xmm6,0x60(%rcx); movdqu %xmm7,0x70(%rcx); movdqu %xmm8,0x80(%rcx); movdqu %xmm9,0x90(%rcx)\n"
    "movdqu %xmm10,0xa0(%rcx); movdqu %xmm11,0xb0(%rcx); movdqu %xmm12,0xc0(%rcx); movdqu %xmm13,0xd0(%rcx)\n"
    "movdqu %xmm14,0xe0(%rcx); movdqu %xmm15,0xf0(%rcx)\n"
    "xorl %eax,%eax\nret\n.cfi_endproc\n.size mnw_setjmp,.-mnw_setjmp\n");
int WINAPI mnw_setjmp(struct mnw_jmpbuf *b, void *frame);

/* With a frame, the frames between run their termination handlers and destructors on the way, as on Windows. */
static void WINAPI c_longjmp(struct mnw_jmpbuf *b, int val) {
    EXCEPTION_RECORD rec = { STATUS_LONGJUMP, 0, NULL, NULL, 1, { (uint64_t)b } };
    if (!val) val = 1;
    if (b->Frame) { CONTEXT ctx; mnw_RtlUnwindEx((void *)b->Frame, (void *)b->Rip, &rec, (void *)(intptr_t)val, &ctx, NULL); }
    CONTEXT c;
    mnw_RtlCaptureContext(&c);
    c.Rax = (uint64_t)(uint32_t)val;
    mnw_RtlRestoreContext(&c, &rec);
}

const struct mnw_export mnw_crt_except[] = {
    EXPORT("__C_specific_handler", C_specific_handler), EXPORT("_local_unwind", local_unwind),
    EXPORT("__CxxFrameHandler", CxxFrameHandler3), EXPORT("__CxxFrameHandler2", CxxFrameHandler3),
    EXPORT("__CxxFrameHandler3", CxxFrameHandler3), EXPORT("__CxxFrameHandler4", CxxFrameHandler4),
    EXPORT("_CxxThrowException", CxxThrowException),
    EXPORT("__current_exception", current_exception), EXPORT("__current_exception_context", current_exception_context),
    EXPORT("__uncaught_exception", uncaught_exception), EXPORT("__uncaught_exceptions", uncaught_exceptions),
    EXPORT("__std_exception_copy", std_exception_copy), EXPORT("__std_exception_destroy", std_exception_destroy),
    EXPORT("__std_terminate", cxx_terminate), EXPORT("terminate", cxx_terminate),
    EXPORT("set_terminate", set_terminate), EXPORT("_get_terminate", get_terminate), EXPORT("_purecall", purecall),
    EXPORT("__std_type_info_compare", type_info_compare), EXPORT("__std_type_info_hash", type_info_hash),
    EXPORT("__std_type_info_destroy_list", type_info_destroy_list),
    EXPORT("__RTDynamicCast", RTDynamicCast), EXPORT("__RTtypeid", RTtypeid), EXPORT("__RTCastToVoid", RTCastToVoid),
    EXPORT("__AdjustPointer", AdjustPointer), EXPORT("_is_exception_typeof", is_exception_typeof),
    EXPORT("__DestructExceptionObject", DestructExceptionObject),
    EXPORT("??_7type_info@@6B@", own_vt[X_TYPE_INFO].fn),
    EXPORT("longjmp", c_longjmp), EXPORT("_setjmp", mnw_setjmp), EXPORT("_setjmpex", mnw_setjmp),
    EXPORT("__intrinsic_setjmp", mnw_setjmp), EXPORT("__intrinsic_setjmpex", mnw_setjmp),
    { NULL, NULL } };

const struct mnw_export mnw_nt_crt_except[] = {
    EXPORT("__C_specific_handler", C_specific_handler), EXPORT("_local_unwind", local_unwind),
    EXPORT("longjmp", c_longjmp), EXPORT("_setjmp", mnw_setjmp), EXPORT("_setjmpex", mnw_setjmp),
    { NULL, NULL } };
