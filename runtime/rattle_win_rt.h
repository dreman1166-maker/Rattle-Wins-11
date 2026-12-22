/* rattle_win_rt.h - minimal Win32 runtime for the M1 Rattle MIR -> C backend.
 * Uses kernel32.dll only (no CRT): GetStdHandle, WriteFile, ExitProcess.
 * Build: cl /nologo /O2 prog.c /link /NODEFAULTLIB /ENTRY:rattle_start kernel32.lib
 */
#ifndef RATTLE_WIN_RT_H
#define RATTLE_WIN_RT_H
#include <stdint.h>

typedef void* HANDLE;
typedef unsigned long DWORD;
typedef int BOOL;
__declspec(dllimport) HANDLE __stdcall GetStdHandle(DWORD nStdHandle);
__declspec(dllimport) BOOL __stdcall WriteFile(HANDLE h, const void* buf, DWORD n, DWORD* written, void* overlapped);
__declspec(dllimport) void __stdcall ExitProcess(unsigned int code);
__declspec(dllimport) DWORD __stdcall GetLastError(void);
__declspec(dllimport) void* __stdcall VirtualAlloc(void* addr, uint64_t size, DWORD type, DWORD protect);
__declspec(dllimport) BOOL __stdcall VirtualFree(void* addr, uint64_t size, DWORD type);
__declspec(dllimport) HANDLE __stdcall CreateFileW(const uint16_t* name, DWORD access, DWORD share, void* security,
                                                   DWORD disposition, DWORD flags, HANDLE templ);
__declspec(dllimport) BOOL __stdcall ReadFile(HANDLE h, void* buf, DWORD n, DWORD* read, void* overlapped);
__declspec(dllimport) BOOL __stdcall CloseHandle(HANDLE h);
__declspec(dllimport) BOOL __stdcall DeleteFileW(const uint16_t* name);
__declspec(dllimport) BOOL __stdcall RemoveDirectoryW(const uint16_t* name);
__declspec(dllimport) BOOL __stdcall CreateDirectoryW(const uint16_t* name, void* security);
__declspec(dllimport) DWORD __stdcall GetFileAttributesW(const uint16_t* name);
__declspec(dllimport) DWORD __stdcall GetFileType(HANDLE h);
__declspec(dllimport) BOOL __stdcall GetFileInformationByHandle(HANDLE h, void* info);
__declspec(dllimport) DWORD __stdcall GetFinalPathNameByHandleW(HANDLE h, uint16_t* buf, DWORD n, DWORD flags);
__declspec(dllimport) BOOL __stdcall SetFilePointerEx(HANDLE h, int64_t dist, int64_t* pos, DWORD method);  /* LARGE_INTEGER by value: one register on x64 */
__declspec(dllimport) BOOL __stdcall SetFileInformationByHandle(HANDLE h, DWORD cls, void* info, DWORD size);
__declspec(dllimport) BOOL __stdcall GetFileInformationByHandleEx(HANDLE h, DWORD cls, void* info, DWORD size);
__declspec(dllimport) HANDLE __stdcall ReOpenFile(HANDLE h, DWORD access, DWORD share, DWORD flags);
__declspec(dllimport) int __stdcall MultiByteToWideChar(unsigned int codepage, DWORD flags, const char* s, int n,
                                                        uint16_t* w, int wn);
__declspec(dllimport) void* __stdcall LoadLibraryExW(const uint16_t* name, HANDLE file, DWORD flags);
__declspec(dllimport) void* __stdcall GetProcAddress(void* module, const char* name);
__declspec(dllimport) int __stdcall WideCharToMultiByte(unsigned int codepage, DWORD flags, const uint16_t* w, int wn,
                                                        char* s, int n, const char* def, int* used);
__declspec(dllimport) DWORD __stdcall GetCurrentDirectoryW(DWORD n, uint16_t* buf);
__declspec(dllimport) DWORD __stdcall GetFullPathNameW(const uint16_t* name, DWORD n, uint16_t* buf, uint16_t** last);
__declspec(dllimport) int __stdcall CompareStringOrdinal(const uint16_t* a, int an, const uint16_t* b, int bn, BOOL ignore_case);
/* M4C: threads, futexes, process inputs */
__declspec(dllimport) HANDLE __stdcall CreateThread(void* sa, uint64_t stack, DWORD (__stdcall* fn)(void*), void* arg,
                                                    DWORD flags, DWORD* tid);
__declspec(dllimport) HANDLE __stdcall GetProcessHeap(void);
__declspec(dllimport) void* __stdcall HeapAlloc(HANDLE heap, DWORD flags, uint64_t n);
__declspec(dllimport) BOOL __stdcall HeapFree(HANDLE heap, DWORD flags, void* p);
__declspec(dllimport) BOOL __stdcall SwitchToThread(void);
__declspec(dllimport) void __stdcall AcquireSRWLockExclusive(void** lock);
__declspec(dllimport) void __stdcall ReleaseSRWLockExclusive(void** lock);
__declspec(dllimport) BOOL __stdcall SleepConditionVariableSRW(void** cv, void** lock, DWORD ms, unsigned long flags);
__declspec(dllimport) void __stdcall WakeAllConditionVariable(void** cv);
__declspec(dllimport) uint16_t* __stdcall GetCommandLineW(void);
__declspec(dllimport) uint16_t* __stdcall GetEnvironmentStringsW(void);
__declspec(dllimport) BOOL __stdcall FreeEnvironmentStringsW(uint16_t* block);

/* RATTLE_WIN_CRT (Stage-1, runtime/rattle_fast_rt.c): the program links the static C runtime, which
   brings its own TLS directory, memcpy, memset, _fltused and entry point. */
#ifndef RATTLE_WIN_CRT
/* Implicit thread-local storage without the CRT: the loader's TLS directory, as the CRT's
   tlssup.obj defines it. With it, every __declspec(thread) variable (the runtime's per-thread
   state below and each Rattle thread local, see mir2c's ThreadLocalPointer) gets a zero-filled
   copy per thread, the main thread's included, before any code of that thread runs. */
unsigned long _tls_index = 0;
#pragma section(".tls", read, write)
#pragma section(".tls$ZZZ", read, write)
#pragma section(".CRT$XLA", long, read)
#pragma section(".CRT$XLZ", long, read)
#pragma section(".rdata$T", long, read)
#pragma comment(linker, "/merge:.CRT=.rdata")
__declspec(allocate(".tls")) char _tls_start = 0;
__declspec(allocate(".tls$ZZZ")) char _tls_end = 0;
__declspec(allocate(".CRT$XLA")) void* __xl_a = 0;   /* no TLS callbacks: the list is empty */
__declspec(allocate(".CRT$XLZ")) void* __xl_z = 0;
typedef struct { uint64_t start, end, index, callbacks; DWORD zero_fill, characteristics; } rt_tls_directory;
__declspec(allocate(".rdata$T")) const rt_tls_directory _tls_used = {
    (uint64_t)&_tls_start, (uint64_t)&_tls_end, (uint64_t)&_tls_index, (uint64_t)(&__xl_a + 1), 0, 0 };
#endif

#define RT_STD_OUTPUT ((DWORD)-11)
#define RT_STD_ERROR  ((DWORD)-12)
#define RT_MAX_FIELDS 16
#define RT_VAL_BYTES 128

typedef struct {
    uint8_t b[RT_VAL_BYTES]; /* scalar bits, or inline bytes of an aggregate */
    uint64_t addr;           /* address of the bytes for aggregates and pointers */
    uint16_t var;            /* variant index */
    uint8_t nfields;         /* number of fields in this variant's value */
    uint8_t indirect;        /* 1 if the value lives in memory (array, storage) */
    uint16_t foff[RT_MAX_FIELDS];
    uint16_t fsize[RT_MAX_FIELDS];
} rv_t;

void* memcpy(void* d, const void* s, uint64_t n);
void* memset(void* d, int c, uint64_t n);
#ifndef RATTLE_WIN_CRT
/* no-CRT implementations (also used when the compiler does not inline the intrinsic) */
#pragma function(memcpy, memset)
void* memcpy(void* d, const void* s, uint64_t n) { volatile uint8_t* dd = (volatile uint8_t*)d; const volatile uint8_t* ss = (const volatile uint8_t*)s; for (uint64_t i = 0; i < n; i++) dd[i] = ss[i]; return d; }
void* memset(void* d, int c, uint64_t n) { volatile uint8_t* dd = (volatile uint8_t*)d; for (uint64_t i = 0; i < n; i++) dd[i] = (uint8_t)c; return d; }
#endif

static void rt_write(DWORD which, const void* buf, uint64_t n) {
    HANDLE h = GetStdHandle(which);
    DWORD done = 0;
    while (n > 0) {
        DWORD chunk = n > 0x7fffffffULL ? 0x7fffffffU : (DWORD)n;
        if (!WriteFile(h, buf, chunk, &done, 0) || done == 0) break;
        buf = (const uint8_t*)buf + done;
        n -= done;
    }
}
static uint64_t rt_strlen(const char* s) { uint64_t n = 0; while (s[n]) n++; return n; }
static void rt_puts(const char* s) { rt_write(RT_STD_ERROR, s, rt_strlen(s)); }

/* Per-thread scratch for Statement::WithStorage (a stack of blocks): each thread reserves
   RT_TMEM_BYTES of address space at its start (rt_thread_init) and commits it in RT_TMEM_CHUNK
   steps as the bump pointer passes the committed end. Offsets start at 4096, as M1-M4B did. */
#define RT_TMEM_BYTES (64ULL << 20)
#define RT_TMEM_CHUNK (1ULL << 20)
static __declspec(thread) uint8_t* rt_tmem;
static __declspec(thread) uint64_t rt_bump;
static __declspec(thread) uint64_t rt_tcommit;
static uint64_t rt_main_result = 0;
static __declspec(thread) uint16_t rt_variant_hint;

static uint64_t rt_down(uint64_t a, uint64_t align) { return a & ~(align - 1); }
static uint64_t rt_up(uint64_t a, uint64_t align) { return (a + align - 1) & ~(align - 1); }

static uint64_t rt_load_int(uint64_t addr, uint32_t size) {
    uint64_t v = 0;
    memcpy(&v, (const void*)(uintptr_t)addr, size > 8 ? 8 : size);
    return v;
}
static void rt_store_int(uint64_t addr, uint64_t v, uint32_t size) {
    memcpy((void*)(uintptr_t)addr, &v, size > 8 ? 8 : size);
}
static uint64_t rt_get_bits(const rv_t* v) {
    uint64_t x = 0;
    memcpy(&x, v->b, 8);
    return x;
}
static void rt_set_bits(rv_t* v, uint64_t x) { memcpy(v->b, &x, 8); }

static uint64_t rt_align_of(char cls);
static uint64_t rt_size_of(char cls);

/* Scalars: cls is the width code: '1','2','4','8' bytes, 'X' 16 bytes (u128/i128, two 64-bit
   halves); 'f' f32 and 'd' f64 (also MaybeNan, as their bits); 'b' bool; 'u' unit; 'p' pointer. */
static uint64_t rt_size_of(char cls) {
    switch (cls) {
        case 'u': return 0;
        case 'b': case '1': return 1;
        case '2': return 2;
        case '4': case 'f': return 4;
        case 'd': return 8;
        case 'X': return 16;
        default: return 8;
    }
}
static uint64_t rt_align_of(char cls) { uint64_t s = rt_size_of(cls); return s ? s : 1; }

static void rt_scalar(rv_t* d, uint64_t bits) {
    memset(d, 0, sizeof *d);
    rt_set_bits(d, bits);
}

/* A static whose bytes are the given data: the value is the address itself (pointer to the static). */
static void rt_static_ptr(rv_t* d, const void* data, uint64_t len) {
    memset(d, 0, sizeof *d);
    d->addr = (uint64_t)(uintptr_t)data;
    (void)len;
}

static void rt_addr_of(rv_t* d, const rv_t* place_ptr) {
    memset(d, 0, sizeof *d);
    d->addr = place_ptr->addr;
    rt_set_bits(d, place_ptr->addr);
}

/* Build an aggregate from field values. Layout: fields in order, each aligned to its size. */
static void rt_construct(rv_t* d, uint32_t variant, rv_t* const* f, const char* cls, int n, int as_array) {
    uint64_t size = 0, align = 1;
    uint64_t fsz[RT_MAX_FIELDS], foff[RT_MAX_FIELDS];
    int i;
    for (i = 0; i < n; i++) {
        uint64_t s, a;
        if (cls[i] == 'A') { /* aggregate field: take its recorded extent */
            s = f[i]->indirect ? 0 : 0;
            s = 0;
            {
                int k;
                for (k = 0; k < f[i]->nfields; k++) {
                    uint64_t end = (uint64_t)f[i]->foff[k] + f[i]->fsize[k];
                    if (end > s) s = end;
                }
                if (f[i]->nfields == 0) s = 0;
            }
            a = 1;
            for (a = 8; a > 1; a /= 2) { if (s % a == 0) break; }
        } else {
            s = rt_size_of(cls[i]);
            a = rt_align_of(cls[i]);
        }
        size = rt_up(size, a);
        foff[i] = size;
        fsz[i] = s;
        size += s;
        if (a > align) align = a;
    }
    size = rt_up(size, align);
    if (as_array && n > 0) { /* arrays: no padding between equal elements */
        for (i = 0; i < n; i++) { foff[i] = (uint64_t)i * fsz[0]; }
        size = (uint64_t)n * fsz[0];
    }
    memset(d, 0, sizeof *d);
    d->var = (uint16_t)variant;
    d->nfields = (uint8_t)n;
    for (i = 0; i < n; i++) { d->foff[i] = (uint16_t)foff[i]; d->fsize[i] = (uint16_t)fsz[i]; }
    /* store bytes inline */
    for (i = 0; i < n; i++) {
        if (foff[i] + fsz[i] > RT_VAL_BYTES) { rt_puts("rattle-win: aggregate too large\n"); ExitProcess(101); }
        if (cls[i] == 'A') memcpy(d->b + foff[i], f[i]->indirect ? (const void*)(uintptr_t)f[i]->addr : f[i]->b, fsz[i]);
        else if (cls[i] == 'p') rt_store_int((uint64_t)(uintptr_t)(d->b + foff[i]), f[i]->addr ? f[i]->addr : rt_get_bits(f[i]), (uint32_t)fsz[i]);
        else memcpy(d->b + foff[i], f[i]->b, fsz[i]);
    }
    d->addr = (uint64_t)(uintptr_t)d->b;
    (void)align;
}

static const uint8_t* rt_bytes(const rv_t* v) {
    return v->indirect ? (const uint8_t*)(uintptr_t)v->addr : v->b;
}

static void rt_extract(rv_t* d, const rv_t* src, uint32_t variant, uint32_t field, char cls) {
    uint64_t off, size;
    const uint8_t* base = rt_bytes(src);
    if (field >= src->nfields) { rt_puts("rattle-win: bad field extract\n"); ExitProcess(102); }
    off = src->foff[field];
    size = src->fsize[field];
    memset(d, 0, sizeof *d);
    if (cls == 'A') {
        d->indirect = 1;
        d->addr = (uint64_t)(uintptr_t)(base + off);
        d->nfields = 0;
    } else if (cls == 'p') {
        d->addr = rt_load_int((uint64_t)(uintptr_t)(base + off), (uint32_t)size);
        rt_set_bits(d, d->addr);
    } else {
        memcpy(d->b, base + off, size > 8 ? 8 : size);
    }
    (void)variant;
}

static void rt_variant_of(rv_t* d, const rv_t* src) {
    rt_scalar(d, src->var);
}

static void rt_variant_at(rv_t* d, const rv_t* ptr) {
    /* pointer to an enum in memory: variant recorded in the hint set by the last store */
    rt_scalar(d, rt_variant_hint);
}

static void rt_place(rv_t* d, const rv_t* ptr, uint32_t variant, const uint32_t* fields, int nf) {
    uint64_t a = ptr->addr ? ptr->addr : rt_get_bits(ptr);
    int i;
    memset(d, 0, sizeof *d);
    for (i = 0; i < nf; i++) {
        /* field offsets are not known from a bare pointer; only field 0 (offset 0) is supported */
        if (fields[i] != 0) { rt_puts("rattle-win: nonzero field projection through pointer unsupported\n"); ExitProcess(103); }
    }
    d->addr = a;
    d->indirect = 1;
    (void)variant;
}

static void rt_load(rv_t* d, const rv_t* place, char cls) {
    memset(d, 0, sizeof *d);
    if (cls == 'A') {
        d->indirect = 1;
        d->addr = place->addr;
    } else if (cls == 'p') {
        d->addr = rt_load_int(place->addr, 8);
        rt_set_bits(d, d->addr);
    } else {
        memcpy(d->b, (const void*)(uintptr_t)place->addr, rt_size_of(cls));
    }
}

static void rt_store(const rv_t* place, const rv_t* v, char cls) {
    if (cls == 'A') {
        uint64_t s = 0; int k;
        for (k = 0; k < v->nfields; k++) { uint64_t end = (uint64_t)v->foff[k] + v->fsize[k]; if (end > s) s = end; }
        if (v->indirect) { /* copy from memory: size unknown, copy recorded extent only */
            memcpy((void*)(uintptr_t)place->addr, (const void*)(uintptr_t)v->addr, s);
        } else {
            memcpy((void*)(uintptr_t)place->addr, v->b, s);
        }
        rt_variant_hint = v->var;
    } else if (cls == 'p') {
        rt_store_int(place->addr, v->addr ? v->addr : rt_get_bits(v), 8);
    } else {
        memcpy((void*)(uintptr_t)place->addr, v->b, rt_size_of(cls));
    }
}

static void rt_with_storage_begin(rv_t* d, uint64_t size, uint64_t align, uint64_t* save) {
    uint64_t at;
    *save = rt_bump;
    if (align < 1) align = 1;
    at = rt_up(rt_bump, align);
    if (at + (size ? size : 1) > RT_TMEM_BYTES) { rt_puts("rattle-win: out of memory\n"); ExitProcess(104); }
    if (at + (size ? size : 1) > rt_tcommit) {
        uint64_t want = rt_up(at + (size ? size : 1), RT_TMEM_CHUNK);
        if (want > RT_TMEM_BYTES) want = RT_TMEM_BYTES;
        if (!VirtualAlloc(rt_tmem + rt_tcommit, want - rt_tcommit, 0x1000 /* MEM_COMMIT */, 0x04 /* PAGE_READWRITE */)) {
            rt_puts("rattle-win: out of memory\n"); ExitProcess(104);
        }
        rt_tcommit = want;
    }
    rt_bump = at;
    memset(d, 0, sizeof *d);
    d->addr = (uint64_t)(uintptr_t)(rt_tmem + rt_bump);
    d->indirect = 1;
    memset(rt_tmem + rt_bump, 0, size);
    rt_bump += size ? size : 1;
}
static void rt_with_storage_end(uint64_t save) { rt_bump = save; }

static void rt_copy(rv_t* d, const rv_t* s) { memcpy(d, s, sizeof *d); if (!s->indirect && s->addr == (uint64_t)(uintptr_t)s->b) d->addr = (uint64_t)(uintptr_t)d->b; }

/* ---- arithmetic ---- */
static uint64_t rt_mask(uint32_t bits) { return bits >= 64 ? ~0ULL : ((1ULL << bits) - 1); }
static int64_t rt_sext(uint64_t v, uint32_t bits) {
    if (bits >= 64) return (int64_t)v;
    uint64_t m = 1ULL << (bits - 1);
    v &= rt_mask(bits);
    return (int64_t)((v ^ m) - m);
}
static void rt_panic(const char* what) { rt_puts("rattle-win: panic: "); rt_puts(what); rt_puts("\n"); ExitProcess(134); }

enum { OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_REM, OP_AND, OP_OR, OP_XOR, OP_SHL, OP_SHR, OP_EQ, OP_NE, OP_LT, OP_LE, OP_GT, OP_GE, OP_MIN, OP_MAX, OP_ROTL, OP_ROTR, OP_COPYSIGN };

/* Whether x op y (op Add, Sub or Mul; operands masked to `bits`) is inexact in the type, with
   r the wrapped result. Signed checks work on the bits alone: redoing the operation in int64_t
   would itself wrap at 64 bits (and is undefined in C) and so never see an i64 overflow. */
static int rt_inexact(int op, uint32_t bits, int is_signed, uint64_t x, uint64_t y, uint64_t r) {
    uint64_t s = 1ULL << (bits - 1);
    if (op == OP_ADD) return is_signed ? ((x ^ r) & (y ^ r) & s) != 0 : r < x;
    if (op == OP_SUB) return is_signed ? ((x ^ y) & (x ^ r) & s) != 0 : x < y;
    if (!x || !y) return 0;
    if (!is_signed) return bits >= 64 ? r / x != y : (x * y) >> bits != 0;
    {   /* signed Mul: |x| * |y| against the type's bound (MIN's magnitude, s, fits a uint64_t) */
        int64_t sx = rt_sext(x, bits), sy = rt_sext(y, bits);
        uint64_t ux = sx < 0 ? 0 - (uint64_t)sx : (uint64_t)sx, uy = sy < 0 ? 0 - (uint64_t)sy : (uint64_t)sy;
        uint64_t limit = (sx < 0) != (sy < 0) ? s : s - 1;
        return ux > limit / uy;
    }
}

/* The bound an inexact x op y (Add, Sub or Mul) clamps to under Mode::Saturating (upstream
   int_result: the exact result clamped to the type). Unsigned: Add and Mul exceed the maximum,
   Sub falls below 0. Signed: Add and Sub overflow in the direction of x's sign (Add needs both
   signs equal, Sub needs them to differ); Mul's exact result is negative iff the signs differ. */
static uint64_t rt_saturated(int op, uint32_t bits, int is_signed, uint64_t x, uint64_t y) {
    uint64_t m = rt_mask(bits), s = 1ULL << (bits - 1);
    int negative;
    if (!is_signed) return op == OP_SUB ? 0 : m;
    negative = op == OP_MUL ? ((x & s) != 0) != ((y & s) != 0) : (x & s) != 0;
    return negative ? s : s - 1;                       /* MIN or MAX, as bits */
}

/* mode: 0 Strict (an inexact result panics), 1 Wrapping, 2 Saturating (Add, Sub and Mul clamp) */
static void rt_binary(rv_t* d, int op, int mode, uint32_t bits, int is_signed, const rv_t* a, const rv_t* b) {
    uint64_t x = rt_get_bits(a) & rt_mask(bits), y = rt_get_bits(b) & rt_mask(bits), r = 0;
    uint64_t m = rt_mask(bits);
    int mode_wrap = mode != 0;
    if (mode == 2 && (op == OP_ADD || op == OP_SUB || op == OP_MUL)) {
        r = (op == OP_ADD ? x + y : op == OP_SUB ? x - y : x * y) & m;
        rt_scalar(d, rt_inexact(op, bits, is_signed, x, y, r) ? rt_saturated(op, bits, is_signed, x, y) : r);
        return;
    }
    switch (op) {
    /* Strict: an inexact result panics (rt_inexact checks the bits: redoing a signed op in
       int64_t would wrap with it at 64 bits and never see an i64 overflow) */
    case OP_ADD: r = (x + y) & m; if (!mode_wrap && rt_inexact(op, bits, is_signed, x, y, r)) rt_panic("add overflow"); break;
    case OP_SUB: r = (x - y) & m; if (!mode_wrap && rt_inexact(op, bits, is_signed, x, y, r)) rt_panic("sub overflow"); break;
    case OP_MUL: r = (x * y) & m; if (!mode_wrap && rt_inexact(op, bits, is_signed, x, y, r)) rt_panic("mul overflow"); break;
    /* signed MIN / -1 (upstream int_binary, as rt_binary128): Strict panics; Wrapping gives MIN,
       Saturating MAX; Rem gives 0. Never handed to C, where it is undefined (and traps at 64 bits
       on x64). */
    case OP_DIV: if (!y) rt_panic("divide by zero");
        if (is_signed && y == m && x == (1ULL << (bits - 1))) { if (!mode_wrap) rt_panic("divide overflow"); r = mode == 2 ? m >> 1 : x; break; }
        r = is_signed ? (uint64_t)(rt_sext(x,bits) / rt_sext(y,bits)) : x / y; r &= m; break;
    case OP_REM: if (!y) rt_panic("divide by zero");
        if (is_signed && y == m && x == (1ULL << (bits - 1))) { if (!mode_wrap) rt_panic("divide overflow"); r = 0; break; }
        r = is_signed ? (uint64_t)(rt_sext(x,bits) % rt_sext(y,bits)) : x % y; r &= m; break;
    case OP_AND: r = x & y; break;
    case OP_OR: r = x | y; break;
    case OP_XOR: r = x ^ y; break;
    case OP_SHL: r = (x << (y & 63)) & m; break;
    case OP_SHR: r = is_signed ? (uint64_t)(rt_sext(x,bits) >> (y & 63)) & m : x >> (y & 63); break;
    case OP_EQ: r = x == y; break;
    case OP_NE: r = x != y; break;
    case OP_LT: r = is_signed ? rt_sext(x,bits) < rt_sext(y,bits) : x < y; break;
    case OP_LE: r = is_signed ? rt_sext(x,bits) <= rt_sext(y,bits) : x <= y; break;
    case OP_GT: r = is_signed ? rt_sext(x,bits) > rt_sext(y,bits) : x > y; break;
    case OP_GE: r = is_signed ? rt_sext(x,bits) >= rt_sext(y,bits) : x >= y; break;
    /* integer Min/Max (Strict only; mir2c refuses other modes): signed or unsigned per type */
    case OP_MIN: r = (is_signed ? rt_sext(y,bits) < rt_sext(x,bits) : y < x) ? y : x; break;
    case OP_MAX: r = (is_signed ? rt_sext(x,bits) < rt_sext(y,bits) : x < y) ? y : x; break;
    /* rotates (upstream bitwise + shift_amount(Wrapping)): the amount's low 8 bits, masked with
       bits-1 (y is already masked to `bits`, which keeps those low bits); n == 0 is the value
       itself, so the complementary shift by `bits` (undefined in C at 64) never happens */
    case OP_ROTL: { uint32_t n = (uint32_t)(y & (bits - 1)); r = n ? ((x << n) | (x >> (bits - n))) & m : x; } break;
    case OP_ROTR: { uint32_t n = (uint32_t)(y & (bits - 1)); r = n ? ((x >> n) | (x << (bits - n))) & m : x; } break;
    }
    rt_scalar(d, r);
}
/* Shl/Shr on 8..64-bit integers (upstream operators.rt int_binary + shift_amount): the amount n is
   the mathematical value of the right operand, of any integer type (bbits wide, bsigned; 128 for
   a u128/i128 amount, whose 16 bytes are read). reduced = (low 8 bits of n's two's complement) &
   (bits-1). Strict (mode 0) needs 0 <= n < bits, else panics (ShiftOutOfRange); Wrapping (mode 1)
   shifts by reduced. Shl keeps the shifted bits that fit (Strict does not check lost bits); Shr is
   arithmetic for signed values, logical for unsigned. mir2c refuses the other modes. */
static void rt_shift(rv_t* d, int op, int mode, uint32_t bits, int is_signed, const rv_t* a, const rv_t* b,
                     uint32_t bbits, int bsigned) {
    uint64_t x = rt_get_bits(a) & rt_mask(bits), m = rt_mask(bits), lo = rt_get_bits(b), r;
    uint32_t k = (uint32_t)(lo & 0xff) & (bits - 1);
    if (mode == 0) {
        int in_range;
        if (bbits >= 128) {
            uint64_t hi; memcpy(&hi, b->b + 8, 8);
            in_range = hi == 0 && lo < bits;            /* a negative i128 has hi all ones */
        } else if (bsigned) {
            int64_t n = rt_sext(lo & rt_mask(bbits), bbits);
            in_range = n >= 0 && (uint64_t)n < bits;
        } else {
            in_range = (lo & rt_mask(bbits)) < bits;
        }
        if (!in_range) rt_panic("shift out of range");
    }
    if (op == OP_SHL) r = (x << k) & m;
    else r = is_signed ? (uint64_t)(rt_sext(x, bits) >> k) & m : x >> k;
    rt_scalar(d, r);
}

static void rt_not(rv_t* d, uint32_t bits, int is_bool, const rv_t* a) {
    uint64_t x = rt_get_bits(a);
    rt_scalar(d, is_bool ? (x ? 0 : 1) : (~x & rt_mask(bits)));
}
/* integer unary ops other than Not, per upstream interpreter int_unary: Neg is exact (overflow,
   i.e. -MIN or the negation of a nonzero unsigned, panics like a Strict binary op); the rest are
   the operand's type, wrapped: bit counts (capped at the width), byte swap and bit reversal. */
enum { OPU_NEG, OPU_CLZ, OPU_CTZ, OPU_POPCNT, OPU_BSWAP, OPU_BITREV, OPU_ABS };
static void rt_unary_int(rv_t* d, int op, uint32_t bits, int is_signed, const rv_t* a) {
    uint64_t m = rt_mask(bits), x = rt_get_bits(a) & m, r = 0;
    uint32_t i;
    switch (op) {
    case OPU_NEG:
        if (is_signed ? x == (1ULL << (bits - 1)) : x != 0) rt_panic("neg overflow");
        r = (0 - x) & m; break;
    case OPU_CLZ: for (i = bits; i > 0 && !((x >> (i - 1)) & 1); i--) r++; break;
    case OPU_CTZ: for (i = 0; i < bits && !((x >> i) & 1); i++) r++; break;
    case OPU_POPCNT: for (i = 0; i < bits; i++) r += (x >> i) & 1; break;
    case OPU_BSWAP: for (i = 0; i < bits / 8; i++) r |= ((x >> (8 * i)) & 0xff) << (bits - 8 - 8 * i); break;
    case OPU_BITREV: for (i = 0; i < bits; i++) r |= ((x >> i) & 1) << (bits - 1 - i); break;
    /* Abs(Wrapping), signed only (mir2c refuses the rest): |x| wrapped, so MIN stays MIN */
    case OPU_ABS: r = (x >> (bits - 1)) & 1 ? (0 - x) & m : x; break;
    default: rt_panic("unary op");
    }
    rt_scalar(d, r & m);
}
static void rt_cast(rv_t* d, uint32_t from_bits, int from_signed, uint32_t to_bits, const rv_t* a) {
    uint64_t x = rt_get_bits(a);
    if (from_signed) x = (uint64_t)rt_sext(x, from_bits);
    rt_scalar(d, x & rt_mask(to_bits));
}

/* ---- std boundary shims (M1) ---- */
static void rt_call_enter_main(rv_t* d) { memset(d, 0, sizeof *d); }
static void rt_call_leave_main(rv_t* d, const rv_t* code) { rt_scalar(d, rt_get_bits(code) & 0xff); }
static void rt_call_exit(const rv_t* code) { ExitProcess((unsigned int)(rt_get_bits(code) & 0xff)); }
static void rt_call_failed_operator(void) { rt_panic("checked operator failed"); }

/* &str -> &[u8]: same pointer and length */
static void rt_call_as_bytes(rv_t* d, const rv_t* s) {
    /* &str is a one-field wrapper around the (ptr, len) pair; &[u8] is that pair */
    if (s->nfields == 1 && !s->indirect) {
        const uint8_t* base = s->b + s->foff[0];
        uint64_t ptr, len;
        memcpy(&ptr, base, 8);
        memcpy(&len, base + 8, 8);
        rv_t p, l, *fs[2];
        memset(&p, 0, sizeof p); p.addr = ptr; rt_set_bits(&p, ptr);
        rt_scalar(&l, len);
        fs[0] = &p; fs[1] = &l;
        rt_construct(d, 0, fs, "p8", 2, 0);
        return;
    }
    rt_copy(d, s);
}
static void rt_call_stdout(rv_t* d) { rt_scalar(d, 0); }
static void rt_call_drop(rv_t* d) { memset(d, 0, sizeof *d); }
static void rt_call_exitcode_success(rv_t* d) { memset(d, 0, sizeof *d); d->var = 0; }

/* write_all(&[u8]) -> Result<(), io::Error>: Ok is variant 0 */
static void rt_call_write_all(rv_t* d, const rv_t* slice) {
    uint64_t ptr, len;
    if (slice->nfields < 2) { rt_puts("rattle-win: write_all expected a slice\n"); ExitProcess(105); }
    ptr = rt_load_int((uint64_t)(uintptr_t)(rt_bytes(slice) + slice->foff[0]), slice->fsize[0]);
    len = rt_load_int((uint64_t)(uintptr_t)(rt_bytes(slice) + slice->foff[1]), slice->fsize[1]);
    rt_write(RT_STD_OUTPUT, (const void*)(uintptr_t)ptr, len);
    memset(d, 0, sizeof *d);
    d->var = 0;
    d->nfields = 1; /* Ok(()) has one zero-sized field */
    d->foff[0] = 0;
    d->fsize[0] = 0;
}
static void rt_call_report(rv_t* d, const rv_t* result) {
    /* Result<ExitCode, E>: Ok carries the code; Err -> exit 1 */
    memset(d, 0, sizeof *d);
    if (result->var != 0) { rt_scalar(d, 1); return; }
    if (result->nfields >= 1) rt_scalar(d, rt_bytes(result)[result->foff[0]]);
    else rt_scalar(d, 0);
}

static void rt_call_exitcode_to_u8(rv_t* d, const rv_t* code) {
    if (code->nfields >= 1) rt_scalar(d, rt_bytes(code)[code->foff[0]]);
    else rt_scalar(d, rt_get_bits(code) & 0xff);
}
static void rt_overflowing(rv_t* d, int op, uint32_t bits, int is_signed, const rv_t* a, const rv_t* b) {
    uint64_t x = rt_get_bits(a) & rt_mask(bits), y = rt_get_bits(b) & rt_mask(bits), r = 0, ov = 0;
    uint64_t m = rt_mask(bits);
    rv_t *fs[2], v, f;
    r = (op == OP_ADD ? x + y : op == OP_SUB ? x - y : x * y) & m;
    ov = (uint64_t)rt_inexact(op, bits, is_signed, x, y, r);
    rt_scalar(&v, r);
    rt_scalar(&f, ov);
    fs[0] = &v; fs[1] = &f;
    {
        char cls[3];
        cls[0] = bits == 8 ? '1' : bits == 16 ? '2' : bits == 32 ? '4' : '8';
        cls[1] = 'b'; cls[2] = 0;
        rt_construct(d, 0, fs, cls, 2, 0);
    }
}
/* MIR widening_mul of unsigned w-bit a, b, c, t (w = 8, 16, 32, 64): n = a*b + c + t exactly, as the
   pair (n mod 2^w, n >> w) (interpreter wide.rt). n <= 2^(2w) - 1, so the high half never wraps:
   below 64 bits n fits in a uint64_t; at 64 bits _umul128 gives the product and each add carries. */
unsigned __int64 _umul128(unsigned __int64 a, unsigned __int64 b, unsigned __int64* high);
#pragma intrinsic(_umul128)
static void rt_widening_mul(rv_t* d, uint32_t bits, const rv_t* a, const rv_t* b, const rv_t* c, const rv_t* t) {
    uint64_t m = rt_mask(bits);
    uint64_t x = rt_get_bits(a) & m, y = rt_get_bits(b) & m, p = rt_get_bits(c) & m, q = rt_get_bits(t) & m;
    uint64_t lo, hi;
    rv_t *fs[2], vl, vh;
    if (bits >= 64) {
        lo = _umul128(x, y, &hi);
        lo += p; hi += (lo < p);
        lo += q; hi += (lo < q);
    } else {
        uint64_t n = x * y + p + q;
        lo = n & m; hi = (n >> bits) & m;
    }
    rt_scalar(&vl, lo);
    rt_scalar(&vh, hi);
    fs[0] = &vl; fs[1] = &vh;
    {
        char cls[3];
        cls[0] = cls[1] = bits == 8 ? '1' : bits == 16 ? '2' : bits == 32 ? '4' : '8';
        cls[2] = 0;
        rt_construct(d, 0, fs, cls, 2, 0);
    }
}

/* ---- M4A: 128-bit integers (u128/i128, class 'X'). MSVC has no __int128, so a value is two
   64-bit halves, lo then hi, little-endian in rv_t.b[0..16) (its 16-byte layout). Every operation
   works on the unsigned halves: no signed C arithmetic (no C UB), no shift by >= 64. Semantics are
   upstream int_binary / int_unary / casts (docs/upstream/interpreter-semantics.md section 6): the
   exact result, then the mode (Strict: an inexact result panics; Wrapping; Saturating clamps). */
typedef struct { uint64_t lo, hi; } rt_w128;
static rt_w128 rt_w(uint64_t lo, uint64_t hi) { rt_w128 r; r.lo = lo; r.hi = hi; return r; }
static rt_w128 rt_get128(const rv_t* v) { rt_w128 r; memcpy(&r.lo, v->b, 8); memcpy(&r.hi, v->b + 8, 8); return r; }
static void rt_put128(rv_t* d, rt_w128 x) { memset(d, 0, sizeof *d); memcpy(d->b, &x.lo, 8); memcpy(d->b + 8, &x.hi, 8); }
/* a 128-bit constant (mir2c: Constant/WideConstant of an Int(U128)/Int(I128) type) */
static void rt_scalar128(rv_t* d, uint64_t lo, uint64_t hi) { rt_put128(d, rt_w(lo, hi)); }
/* an integer of any width (1..128 bits) as its mathematical value in 128 bits: zero- or
   sign-extended from its own width (the sign bit is tested, never a signed C conversion) */
static rt_w128 rt_get_wide(const rv_t* v, uint32_t bits, int is_signed) {
    uint64_t x;
    if (bits >= 128) return rt_get128(v);
    x = rt_get_bits(v) & rt_mask(bits);
    if (is_signed && ((x >> (bits - 1)) & 1)) return rt_w(x | ~rt_mask(bits), ~0ULL);
    return rt_w(x, 0);
}
#define RT_W_SIGN 0x8000000000000000ULL
static int rt_w_neg_p(rt_w128 a) { return (a.hi >> 63) != 0; }
static int rt_w_eq(rt_w128 a, rt_w128 b) { return a.lo == b.lo && a.hi == b.hi; }
static int rt_w_ult(rt_w128 a, rt_w128 b) { return a.hi < b.hi || (a.hi == b.hi && a.lo < b.lo); }
/* signed less-than: flipping both sign bits maps the signed order onto the unsigned order */
static int rt_w_slt(rt_w128 a, rt_w128 b) { return rt_w_ult(rt_w(a.lo, a.hi ^ RT_W_SIGN), rt_w(b.lo, b.hi ^ RT_W_SIGN)); }
static int rt_w_lt(rt_w128 a, rt_w128 b, int is_signed) { return is_signed ? rt_w_slt(a, b) : rt_w_ult(a, b); }
static rt_w128 rt_w_add(rt_w128 a, rt_w128 b) { uint64_t lo = a.lo + b.lo; return rt_w(lo, a.hi + b.hi + (lo < a.lo)); }
static rt_w128 rt_w_sub(rt_w128 a, rt_w128 b) { return rt_w(a.lo - b.lo, a.hi - b.hi - (a.lo < b.lo)); }
static rt_w128 rt_w_neg(rt_w128 a) { return rt_w_sub(rt_w(0, 0), a); }
static rt_w128 rt_w_abs(rt_w128 a) { return rt_w_neg_p(a) ? rt_w_neg(a) : a; }   /* magnitude; MIN -> 2^127 */
/* shifts by n in 0..127 (callers reduce or check the amount first) */
static rt_w128 rt_w_shl(rt_w128 a, uint32_t n) {
    if (n == 0) return a;
    if (n < 64) return rt_w(a.lo << n, (a.hi << n) | (a.lo >> (64 - n)));
    return rt_w(0, a.lo << (n - 64));
}
static rt_w128 rt_w_lshr(rt_w128 a, uint32_t n) {
    if (n == 0) return a;
    if (n < 64) return rt_w((a.lo >> n) | (a.hi << (64 - n)), a.hi >> n);
    return rt_w(a.hi >> (n - 64), 0);
}
/* arithmetic shift right = floor(a / 2^n): for a negative value, ~(~a >> n) */
static rt_w128 rt_w_ashr(rt_w128 a, uint32_t n) {
    rt_w128 r;
    if (!rt_w_neg_p(a)) return rt_w_lshr(a, n);
    r = rt_w_lshr(rt_w(~a.lo, ~a.hi), n);
    return rt_w(~r.lo, ~r.hi);
}
/* the exact 256-bit product of two unsigned 128-bit values, p[0] least significant */
static void rt_w_mul256(rt_w128 a, rt_w128 b, uint64_t p[4]) {
    uint64_t h00, h01, h10, h11, l00, l01, l10, l11, t, c1, c2;
    l00 = _umul128(a.lo, b.lo, &h00);
    l01 = _umul128(a.lo, b.hi, &h01);
    l10 = _umul128(a.hi, b.lo, &h10);
    l11 = _umul128(a.hi, b.hi, &h11);
    p[0] = l00;
    t = h00 + l01; c1 = t < l01; t += l10; c1 += t < l10; p[1] = t;
    t = h01 + h10; c2 = t < h10; t += l11; c2 += t < l11; t += c1; c2 += t < c1; p[2] = t;
    p[3] = h11 + c2;   /* the product is below 2^256: no carry out */
}
/* unsigned n / d and n % d, d != 0: restoring long division over the dividend's bits. The partial
   remainder r < d before each step, so 2r + 1 may need 129 bits: the bit shifted out of r is kept
   in `top`, and then r >= d holds, and r - d (mod 2^128) is the true difference. */
static void rt_w_udivmod(rt_w128 n, rt_w128 d, rt_w128* q, rt_w128* r) {
    rt_w128 qq = rt_w(0, 0), rr = rt_w(0, 0);
    int i;
    if (n.hi == 0 && d.hi == 0) { *q = rt_w(n.lo / d.lo, 0); *r = rt_w(n.lo % d.lo, 0); return; }
    if (rt_w_ult(n, d)) { *q = rt_w(0, 0); *r = n; return; }
    for (i = 127; i >= 0; i--) {
        uint64_t top = rr.hi >> 63;
        uint64_t bit = i >= 64 ? (n.hi >> (i - 64)) & 1 : (n.lo >> i) & 1;
        rr = rt_w(rr.lo << 1 | bit, rr.hi << 1 | rr.lo >> 63);
        if (top || !rt_w_ult(rr, d)) {
            rr = rt_w_sub(rr, d);
            if (i >= 64) qq.hi |= 1ULL << (i - 64); else qq.lo |= 1ULL << i;
        }
    }
    *q = qq; *r = rr;
}
static uint32_t rt_clz64(uint64_t x) { uint32_t n = 0; if (!x) return 64; while (!(x >> 63)) { x <<= 1; n++; } return n; }
static uint32_t rt_ctz64(uint64_t x) { uint32_t n = 0; if (!x) return 64; while (!(x & 1)) { x >>= 1; n++; } return n; }
static uint32_t rt_pop64(uint64_t x) { uint32_t n = 0; while (x) { n += (uint32_t)(x & 1); x >>= 1; } return n; }
static uint64_t rt_bswap64(uint64_t x) { uint64_t r = 0; int i; for (i = 0; i < 8; i++) r |= ((x >> (8 * i)) & 0xff) << (56 - 8 * i); return r; }
static uint64_t rt_brev64(uint64_t x) { uint64_t r = 0; int i; for (i = 0; i < 64; i++) r |= ((x >> i) & 1) << (63 - i); return r; }

/* Whether x op y (Add, Sub or Mul on 128-bit operands) is inexact in the type; r is the wrapped
   result. Signed Mul compares the exact product of the magnitudes with the type's bound (2^127 if
   the signs differ, else 2^127 - 1). */
static int rt_inexact128(int op, int is_signed, rt_w128 x, rt_w128 y, rt_w128 r) {
    if (op == OP_ADD) return is_signed ? (((x.hi ^ r.hi) & (y.hi ^ r.hi)) >> 63) != 0 : rt_w_ult(r, x);
    if (op == OP_SUB) return is_signed ? (((x.hi ^ y.hi) & (x.hi ^ r.hi)) >> 63) != 0 : rt_w_ult(x, y);
    {
        uint64_t p[4];
        if (!is_signed) { rt_w_mul256(x, y, p); return (p[2] | p[3]) != 0; }
        rt_w_mul256(rt_w_abs(x), rt_w_abs(y), p);
        if (p[2] | p[3]) return 1;
        {
            int negative = rt_w_neg_p(x) != rt_w_neg_p(y);
            rt_w128 limit = negative ? rt_w(0, RT_W_SIGN) : rt_w(~0ULL, RT_W_SIGN - 1);
            return rt_w_ult(limit, rt_w(p[0], p[1]));
        }
    }
}
/* the bound an inexact Add/Sub/Mul clamps to (as rt_saturated, at 128 bits) */
static rt_w128 rt_saturated128(int op, int is_signed, rt_w128 x, rt_w128 y) {
    int negative;
    if (!is_signed) return op == OP_SUB ? rt_w(0, 0) : rt_w(~0ULL, ~0ULL);
    negative = op == OP_MUL ? rt_w_neg_p(x) != rt_w_neg_p(y) : rt_w_neg_p(x);
    return negative ? rt_w(0, RT_W_SIGN) : rt_w(~0ULL, RT_W_SIGN - 1);
}
static rt_w128 rt_arith128(int op, rt_w128 x, rt_w128 y) {
    uint64_t p[4];
    if (op == OP_ADD) return rt_w_add(x, y);
    if (op == OP_SUB) return rt_w_sub(x, y);
    rt_w_mul256(x, y, p);   /* two's complement: the low 128 bits are the wrapped product either way */
    return rt_w(p[0], p[1]);
}

/* Binary op on 128-bit integers. mode: 0 Strict, 1 Wrapping, 2 Saturating. b is the same type,
   except for shifts and rotates, whose amount may be any integer type (bbits, bsigned). */
static void rt_binary128(rv_t* d, int op, int mode, int is_signed, const rv_t* a, const rv_t* b, uint32_t bbits, int bsigned) {
    rt_w128 x = rt_get128(a), y, r = rt_w(0, 0), q, rem;
    int nx, ny;
    if (op == OP_SHL || op == OP_SHR || op == OP_ROTL || op == OP_ROTR) {
        /* the amount's mathematical value n; reduced = (low 8 bits of n's two's complement) & 127 */
        rt_w128 n = rt_get_wide(b, bbits, bsigned);
        uint32_t k = (uint32_t)(n.lo & 0xff) & 127;
        if (op == OP_SHL || op == OP_SHR) {
            if (mode == 0 && !rt_w_eq(n, rt_w(k, 0))) rt_panic("shift out of range");  /* Strict: 0 <= n < 128 */
            if (mode == 2) rt_panic("saturating shift");                                  /* InvalidOperands upstream */
            r = op == OP_SHL ? rt_w_shl(x, k) : is_signed ? rt_w_ashr(x, k) : rt_w_lshr(x, k);
        } else if (k == 0) {
            r = x;
        } else {
            rt_w128 hi = rt_w_shl(x, op == OP_ROTL ? k : 128 - k), lo = rt_w_lshr(x, op == OP_ROTL ? 128 - k : k);
            r = rt_w(hi.lo | lo.lo, hi.hi | lo.hi);
        }
        rt_put128(d, r);
        return;
    }
    y = rt_get128(b);
    switch (op) {
    case OP_ADD: case OP_SUB: case OP_MUL:
        r = rt_arith128(op, x, y);
        if (mode != 1 && rt_inexact128(op, is_signed, x, y, r)) {
            if (mode == 2) r = rt_saturated128(op, is_signed, x, y);
            else rt_panic(op == OP_ADD ? "add overflow" : op == OP_SUB ? "sub overflow" : "mul overflow");
        }
        break;
    case OP_DIV: case OP_REM:
        if (!y.lo && !y.hi) rt_panic("divide by zero");          /* every mode */
        if (!is_signed) { rt_w_udivmod(x, y, &q, &rem); r = op == OP_DIV ? q : rem; break; }
        if (rt_w_eq(x, rt_w(0, RT_W_SIGN)) && rt_w_eq(y, rt_w(~0ULL, ~0ULL))) {
            /* MIN / -1: Strict overflows; Wrapping MIN, Saturating MAX; MIN % -1 is 0 when allowed */
            if (mode == 0) rt_panic(op == OP_DIV ? "div overflow" : "rem overflow");
            r = op == OP_REM ? rt_w(0, 0) : mode == 1 ? x : rt_w(~0ULL, RT_W_SIGN - 1);
            break;
        }
        nx = rt_w_neg_p(x); ny = rt_w_neg_p(y);
        rt_w_udivmod(rt_w_abs(x), rt_w_abs(y), &q, &rem);
        /* the quotient rounds toward zero; the remainder takes the dividend's sign */
        r = op == OP_DIV ? (nx != ny ? rt_w_neg(q) : q) : (nx ? rt_w_neg(rem) : rem);
        break;
    case OP_AND: r = rt_w(x.lo & y.lo, x.hi & y.hi); break;
    case OP_OR: r = rt_w(x.lo | y.lo, x.hi | y.hi); break;
    case OP_XOR: r = rt_w(x.lo ^ y.lo, x.hi ^ y.hi); break;
    case OP_EQ: rt_scalar(d, rt_w_eq(x, y)); return;
    case OP_NE: rt_scalar(d, !rt_w_eq(x, y)); return;
    case OP_LT: rt_scalar(d, rt_w_lt(x, y, is_signed)); return;
    case OP_LE: rt_scalar(d, !rt_w_lt(y, x, is_signed)); return;
    case OP_GT: rt_scalar(d, rt_w_lt(y, x, is_signed)); return;
    case OP_GE: rt_scalar(d, !rt_w_lt(x, y, is_signed)); return;
    case OP_MIN: r = rt_w_lt(y, x, is_signed) ? y : x; break;
    case OP_MAX: r = rt_w_lt(x, y, is_signed) ? y : x; break;
    default: rt_panic("128-bit binary op");
    }
    rt_put128(d, r);
}
static void rt_not128(rv_t* d, const rv_t* a) { rt_w128 x = rt_get128(a); rt_put128(d, rt_w(~x.lo, ~x.hi)); }
/* unary ops of rt_unary_int at 128 bits; the counts are returned in the same 128-bit type */
static void rt_unary128(rv_t* d, int op, int is_signed, const rv_t* a) {
    rt_w128 x = rt_get128(a), r = rt_w(0, 0);
    switch (op) {
    case OPU_NEG:
        if (is_signed ? rt_w_eq(x, rt_w(0, RT_W_SIGN)) : (x.lo | x.hi) != 0) rt_panic("neg overflow");
        r = rt_w_neg(x); break;
    case OPU_CLZ: r = rt_w(x.hi ? rt_clz64(x.hi) : 64 + rt_clz64(x.lo), 0); break;
    case OPU_CTZ: r = rt_w(x.lo ? rt_ctz64(x.lo) : 64 + rt_ctz64(x.hi), 0); break;
    case OPU_POPCNT: r = rt_w(rt_pop64(x.lo) + rt_pop64(x.hi), 0); break;
    case OPU_BSWAP: r = rt_w(rt_bswap64(x.hi), rt_bswap64(x.lo)); break;
    case OPU_BITREV: r = rt_w(rt_brev64(x.hi), rt_brev64(x.lo)); break;
    case OPU_ABS: r = rt_w_abs(x); break;   /* Wrapping (signed only): MIN stays MIN */
    default: rt_panic("128-bit unary op");
    }
    rt_put128(d, r);
}
/* an integer cast where either side is 128 bits: the source's mathematical value (zero- or
   sign-extended from its width), then its low to_bits bits (Cast is exact upstream, and the
   compiler checks first; TruncatingCast keeps the low bits) */
static void rt_cast_wide(rv_t* d, uint32_t from_bits, int from_signed, uint32_t to_bits, const rv_t* a) {
    rt_w128 x = rt_get_wide(a, from_bits, from_signed);
    if (to_bits >= 128) rt_put128(d, x);
    else rt_scalar(d, x.lo & rt_mask(to_bits));
}
/* Wide OverflowingAdd/Sub/Mul at 128 bits -> the pair (wrapped, overflowed) at the offsets of the
   intrinsic's pair type (voff 16 bytes, boff 1 byte, size total), as rt_construct_at lays it out */
static void rt_overflowing128(rv_t* d, int op, int is_signed, const rv_t* a, const rv_t* b,
                              uint32_t voff, uint32_t boff, uint32_t size) {
    rt_w128 x = rt_get128(a), y = rt_get128(b), r = rt_arith128(op, x, y);
    uint8_t ov = (uint8_t)rt_inexact128(op, is_signed, x, y, r);
    if (size > RT_VAL_BYTES) rt_panic("overflowing pair too large");
    memset(d, 0, sizeof *d);
    memcpy(d->b + voff, &r.lo, 8); memcpy(d->b + voff + 8, &r.hi, 8);
    d->b[boff] = ov;
    d->nfields = 2; d->foff[0] = (uint16_t)voff; d->fsize[0] = 16; d->foff[1] = (uint16_t)boff; d->fsize[1] = 1;
    d->addr = (uint64_t)(uintptr_t)d->b;
}
/* Switch on a 128-bit value: whether it is the key (lo, hi) */
static int rt_is128(const rv_t* v, uint64_t lo, uint64_t hi) { rt_w128 x = rt_get128(v); return x.lo == lo && x.hi == hi; }

/* ---- M4B: floats. f32 is class 'f' and f64 class 'd'; a value is its IEEE bits in rv_t.b (4 or
   8 bytes). MaybeNan<T> is the same bits: ChooseBits keeps them. `wide` is 0 for f32, 1 for f64.
   Semantics are upstream float_binary / float_unary / casts (docs/upstream/interpreter-semantics.md
   section 6), and where upstream leaves NaN bits open they are those of the Linux x86-64 backend
   (compiler/backend/codegen/quick/src/scalars/floats.rt, baseline/src/number/remainder.rt): SSE
   arithmetic, so a NaN operand gives that NaN quieted (the left one first) and an invalid operation
   the default NaN (sign set, quiet); Rem is an exact long division that gives the canonical NaN
   with the dividend's sign when there is no remainder. The other routines are exact integer code,
   so no CRT (libm) is needed. MXCSR is the default on Windows and Linux: nearest, no FTZ/DAZ. */
#include <immintrin.h>   /* SSE2 sqrt and conversions, FMA3; intrinsics only, nothing is linked */
void __cpuid(int info[4], int leaf);
#pragma intrinsic(__cpuid)
#ifndef RATTLE_WIN_CRT
int _fltused = 0;        /* MSVC references it from any code that uses floating point; the CRT has no part here */
#endif
#define RT_FSIGN(w)  ((w) ? 0x8000000000000000ULL : 0x80000000ULL)
#define RT_FINF(w)   ((w) ? 0x7FF0000000000000ULL : 0x7F800000ULL)
#define RT_FQUIET(w) ((w) ? 0x0008000000000000ULL : 0x00400000ULL)
#define RT_FCANON(w) ((w) ? 0x7FF8000000000000ULL : 0x7FC00000ULL)
#define RT_FFRAC(w)  ((w) ? 52u : 23u)            /* stored fraction bits */
#define RT_FBIAS(w)  ((w) ? 1023 : 127)
static uint64_t rt_fbits(const rv_t* v, int wide) { uint64_t x = rt_get_bits(v); return wide ? x : x & 0xffffffffULL; }
static void rt_fput(rv_t* d, uint64_t bits, int wide) { rt_scalar(d, wide ? bits : bits & 0xffffffffULL); }
static int rt_fnan(uint64_t x, int wide) { return (x & ~RT_FSIGN(wide)) > RT_FINF(wide); }
static double rt_f64_of(uint64_t x) { double r; memcpy(&r, &x, 8); return r; }
static uint64_t rt_f64_bits(double r) { uint64_t x; memcpy(&x, &r, 8); return x; }
static float rt_f32_of(uint64_t x) { uint32_t y = (uint32_t)x; float r; memcpy(&r, &y, 4); return r; }
static uint64_t rt_f32_bits(float r) { uint32_t y; memcpy(&y, &r, 4); return y; }
/* a value that is not a NaN, exactly, as a double (every f32 is one) */
static double rt_fnum(uint64_t x, int wide) { return wide ? rt_f64_of(x) : (double)rt_f32_of(x); }

/* Binary ops on two floats of one format: Add/Sub/Mul/Div/Rem in Strict or AnyNan mode (the mode
   only says whether a NaN result is allowed, so the computation is the same), the comparisons
   (a NaN compares unordered: only Ne holds), and CopySign. Min/Max/Minimum/Maximum stay refused
   (core's min/max are comparisons). */
static void rt_frem(rv_t* d, int wide, uint64_t x, uint64_t y);
static void rt_fbinary(rv_t* d, int op, int wide, const rv_t* a, const rv_t* b) {
    uint64_t x = rt_fbits(a, wide), y = rt_fbits(b, wide);
    int xn = rt_fnan(x, wide), yn = rt_fnan(y, wide);
    double p, q;
    switch (op) {
    case OP_EQ: rt_scalar(d, !xn && !yn && rt_fnum(x, wide) == rt_fnum(y, wide)); return;
    case OP_NE: rt_scalar(d, xn || yn || rt_fnum(x, wide) != rt_fnum(y, wide)); return;
    case OP_LT: rt_scalar(d, !xn && !yn && rt_fnum(x, wide) < rt_fnum(y, wide)); return;
    case OP_LE: rt_scalar(d, !xn && !yn && rt_fnum(x, wide) <= rt_fnum(y, wide)); return;
    case OP_GT: rt_scalar(d, !xn && !yn && rt_fnum(x, wide) > rt_fnum(y, wide)); return;
    case OP_GE: rt_scalar(d, !xn && !yn && rt_fnum(x, wide) >= rt_fnum(y, wide)); return;
    case OP_COPYSIGN: rt_fput(d, (x & ~RT_FSIGN(wide)) | (y & RT_FSIGN(wide)), wide); return;
    case OP_REM: rt_frem(d, wide, x, y); return;
    case OP_ADD: case OP_SUB: case OP_MUL: case OP_DIV: break;
    default: rt_panic("float binary op");
    }
    /* SSE: a NaN operand comes out quieted, the left one if both are NaNs */
    if (xn) { rt_fput(d, x | RT_FQUIET(wide), wide); return; }
    if (yn) { rt_fput(d, y | RT_FQUIET(wide), wide); return; }
    if (wide) {
        p = rt_f64_of(x); q = rt_f64_of(y);
        rt_fput(d, rt_f64_bits(op == OP_ADD ? p + q : op == OP_SUB ? p - q : op == OP_MUL ? p * q : p / q), 1);
    } else {
        float s = rt_f32_of(x), t = rt_f32_of(y);   /* single precision ops (addss...), rounded once */
        rt_fput(d, rt_f32_bits(op == OP_ADD ? s + t : op == OP_SUB ? s - t : op == OP_MUL ? s * t : s / t), 0);
    }
}

/* Rem = C fmod, exact (the Linux backend's Runtime::Remainder): an infinite or NaN dividend, a NaN
   divisor or a zero divisor gives the canonical NaN with the dividend's sign; otherwise the
   remainder of the truncated quotient, which has the dividend's sign (zero included). Long
   division on the significands, as musl's fmod. */
static void rt_frem(rv_t* d, int wide, uint64_t x, uint64_t y) {
    uint64_t sign = RT_FSIGN(wide), sx = x & sign, ux = x & ~sign, uy = y & ~sign, i;
    uint64_t hidden = 1ULL << RT_FFRAC(wide), fmask = hidden - 1;
    int64_t ex, ey;
    if (ux >= RT_FINF(wide) || uy > RT_FINF(wide) || uy == 0) { rt_fput(d, RT_FCANON(wide) | sx, wide); return; }
    if (ux < uy) { rt_fput(d, x, wide); return; }   /* |x| < |y| (bits order magnitudes): x itself */
    ex = (int64_t)(ux >> RT_FFRAC(wide)); ey = (int64_t)(uy >> RT_FFRAC(wide));
    /* significands with the hidden bit; a subnormal is normalized, its exponent going below 1 */
    if (!ex) { ex = 1; while (!(ux & hidden)) { ux <<= 1; ex--; } } else ux = (ux & fmask) | hidden;
    if (!ey) { ey = 1; while (!(uy & hidden)) { uy <<= 1; ey--; } } else uy = (uy & fmask) | hidden;
    for (; ex > ey; ex--) {
        i = ux - uy;
        if (!(i >> 63)) { if (!i) { rt_fput(d, sx, wide); return; } ux = i; }
        ux <<= 1;
    }
    i = ux - uy;
    if (!(i >> 63)) { if (!i) { rt_fput(d, sx, wide); return; } ux = i; }
    while (!(ux & hidden)) { ux <<= 1; ex--; }
    if (ex > 0) ux = (ux & fmask) | ((uint64_t)ex << RT_FFRAC(wide));
    else ux >>= (uint32_t)(1 - ex);                   /* a subnormal remainder: exact */
    rt_fput(d, sx | ux, wide);
}

/* Unary float ops: Neg and Abs are sign-bit operations (a NaN keeps its payload), IsNan gives a
   bool, Sqrt is SSE's (correctly rounded; a
   NaN comes out quieted, a negative number gives the default NaN). */
enum { OPF_NEG, OPF_ABS, OPF_ISNAN, OPF_SQRT };
static void rt_funary(rv_t* d, int op, int wide, const rv_t* a) {
    uint64_t x = rt_fbits(a, wide);
    switch (op) {
    case OPF_NEG: rt_fput(d, x ^ RT_FSIGN(wide), wide); return;
    case OPF_ABS: rt_fput(d, x & ~RT_FSIGN(wide), wide); return;
    case OPF_ISNAN: rt_scalar(d, rt_fnan(x, wide)); return;
    case OPF_SQRT:
        if (wide) rt_fput(d, rt_f64_bits(_mm_cvtsd_f64(_mm_sqrt_sd(_mm_setzero_pd(), _mm_set_sd(rt_f64_of(x))))), 1);
        else rt_fput(d, rt_f32_bits(_mm_cvtss_f32(_mm_sqrt_ss(_mm_set_ss(rt_f32_of(x))))), 0);
        return;
    default: rt_panic("float unary op");
    }
}

/* ToWhole(mode, rounding): the integer the rounding picks, in the same format, exact (roundsd on
   Linux; TiesAway there adds almost a half and truncates, which gives the same number). Rounding:
   0 TowardZero, 1 TowardNegative, 2 TowardPositive, 3 TiesAway, 4 TiesEven. The sign is kept, so a
   result of zero is -0.0 for a negative input; a NaN comes out quieted; whole numbers, zeros and
   infinities are themselves. */
static void rt_ftowhole(rv_t* d, int wide, int rounding, const rv_t* a) {
    uint64_t x = rt_fbits(a, wide), sign = x & RT_FSIGN(wide), mag = x & ~RT_FSIGN(wide);
    uint32_t F = RT_FFRAC(wide);
    int neg = sign != 0, up;
    int64_t e;
    if (mag > RT_FINF(wide)) { rt_fput(d, x | RT_FQUIET(wide), wide); return; }
    e = (int64_t)(mag >> F) - RT_FBIAS(wide);
    if (mag == 0 || e >= (int64_t)F) { rt_fput(d, x, wide); return; }   /* zero, infinite or whole */
    if (e < 0) {   /* 0 < |x| < 1: the result is 0 or 1 in magnitude */
        switch (rounding) {
        case 0: up = 0; break;
        case 1: up = neg; break;
        case 2: up = !neg; break;
        case 3: up = e == -1; break;                                           /* |x| >= 0.5 */
        default: up = e == -1 && mag != ((uint64_t)(RT_FBIAS(wide) - 1) << F); /* |x| > 0.5 */
        }
        rt_fput(d, sign | (up ? (uint64_t)RT_FBIAS(wide) << F : 0), wide);
        return;
    }
    {   /* 1 <= |x| < 2^F: the low fb bits of the significand are the fraction */
        uint32_t fb = F - (uint32_t)e;
        uint64_t mask = (1ULL << fb) - 1, frac = mag & mask, half = 1ULL << (fb - 1);
        if (!frac) { rt_fput(d, x, wide); return; }
        switch (rounding) {
        case 0: up = 0; break;
        case 1: up = neg; break;
        case 2: up = !neg; break;
        case 3: up = frac >= half; break;
        default: up = frac > half || (frac == half && ((mag >> fb) & 1)); break;
        }
        mag &= ~mask;
        if (up) mag += 1ULL << fb;   /* a carry into the exponent field is the next power of two */
        rt_fput(d, sign | mag, wide);
    }
}

/* MulAdd(mode, ty, a, b, c) = a * b + c rounded once (FMA3, as the Linux backend). NaN operands
   are picked here, in the order the Linux reference gives them (a, then b, then c, quieted; a NaN
   c also wins over an invalid inf * 0), so the result does not depend on which FMA form MSVC
   emits; without NaN operands the hardware result (the default NaN for inf * 0) is the same in
   every form. */
static int rt_fma3 = -1;
/* The same for a CPU older than FMA3, in whole numbers: the C runtime's fmaf() is a unit off for some subnormal
   operands, and its fma() loses the sign of a product too small for the format. No operand is a NaN. Both the
   product and c are put with their top bit at bit 126, so all their bits fit; what is shifted out of the smaller
   one is remembered in bit 0, far below where the result is rounded. */
static void rt_fnorm(uint64_t* hi, uint64_t* lo, int64_t* e, unsigned long top) {
    unsigned long i; int n;
    if (*hi) { _BitScanReverse64(&i, *hi); n = (int)top - 64 - (int)i; } else { _BitScanReverse64(&i, *lo); n = (int)top - (int)i; }
    *e -= n;
    if (n >= 64) { *hi = *lo << (n - 64); *lo = 0; }
    else if (n > 0) { *hi = *hi << n | *lo >> (64 - n); *lo <<= n; }
    else if (n < 0) { *lo = *lo >> 1 | *hi << 63 | (*lo & 1); *hi >>= 1; }   /* from bit 127 to 126 is the most there is */
}
static uint64_t rt_fma_soft(int wide, uint64_t x, uint64_t y, uint64_t z) {
    uint64_t S = RT_FSIGN(wide), inf = RT_FINF(wide), hidden = 1ULL << RT_FFRAC(wide);
    uint64_t sp = (x ^ y) & S, sz = z & S, ph, pl, zh = 0, zl, m, rest, half, t;
    int64_t F = RT_FFRAC(wide), ex, ey, ep, ez, n; int cut;
    x &= ~S; y &= ~S; z &= ~S;
    if (x == inf || y == inf) return !x || !y || (z == inf && sp != sz) ? S | RT_FCANON(wide) : sp | inf;
    if (z == inf) return sz | inf;
    if (!x || !y) return z ? sz | z : sp & sz;
    ex = (int64_t)(x >> F); ey = (int64_t)(y >> F); ez = (int64_t)(z >> F);
    x = ex ? (x & (hidden - 1)) | hidden : x; y = ey ? (y & (hidden - 1)) | hidden : y; zl = ez ? (z & (hidden - 1)) | hidden : z;
    if (!ex) ex = 1;
    if (!ey) ey = 1;
    if (!ez) ez = 1;
    /* a value is its whole number times 2 to the e */
    ep = ex + ey - 2 * ((int64_t)RT_FBIAS(wide) + F); ez -= (int64_t)RT_FBIAS(wide) + F;
    pl = _umul128(x, y, &ph); rt_fnorm(&ph, &pl, &ep, 126);
    if (z) {
        rt_fnorm(&zh, &zl, &ez, 126);
        if (ez > ep || (ez == ep && (zh > ph || (zh == ph && zl > pl)))) {   /* the larger one first */
            t = ph; ph = zh; zh = t; t = pl; pl = zl; zl = t; t = sp; sp = sz; sz = t; n = ep; ep = ez; ez = n;
        }
        n = ep - ez;
        if (n >= 128) { zh = 0; zl = 1; }
        else if (n >= 64) { rest = zl | (n > 64 ? zh << (128 - n) : 0); zl = (n > 64 ? zh >> (n - 64) : zh) | (rest != 0); zh = 0; }
        else if (n) { rest = zl << (64 - n); zl = zl >> n | zh << (64 - n) | (rest != 0); zh >>= n; }
        if (sp == sz) { pl += zl; ph += zh + (pl < zl); }
        else { t = pl; pl -= zl; ph -= zh + (t < zl); if (!(ph | pl)) return 0; }
        rt_fnorm(&ph, &pl, &ep, 126);
    }
    /* the top F + 1 bits, or fewer when the result is subnormal; ex is the exponent field */
    ex = ep + 126 + RT_FBIAS(wide);
    n = 62 - F + (ex < 1 ? 1 - ex : 0);
    if (n > 63) return sp;                       /* below half of the smallest */
    cut = (int)n; half = 1ULL << (cut - 1);
    m = ph >> cut; rest = ph & ((1ULL << cut) - 1);
    if (rest > half || (rest == half && (pl || (m & 1)))) m++;
    m += ex < 1 ? 0 : (uint64_t)(ex - 1) << F;   /* the hidden bit, or a carry, adds the last one */
    return sp | (ex > 0 && m >= inf ? inf : m);
}
static void rt_fma(rv_t* d, int wide, const rv_t* a, const rv_t* b, const rv_t* c) {
    uint64_t x = rt_fbits(a, wide), y = rt_fbits(b, wide), z = rt_fbits(c, wide);
    if (rt_fma3 < 0) {   /* CPUID.1:ECX FMA (bit 12) and OSXSAVE (bit 27), and the OS saves YMM state */
        int info[4];
        __cpuid(info, 1);
        rt_fma3 = ((info[2] >> 12) & 1) && ((info[2] >> 27) & 1) && (_xgetbv(0) & 6) == 6;
    }
    if (rt_fnan(x, wide)) { rt_fput(d, x | RT_FQUIET(wide), wide); return; }
    if (rt_fnan(y, wide)) { rt_fput(d, y | RT_FQUIET(wide), wide); return; }
    if (rt_fnan(z, wide)) { rt_fput(d, z | RT_FQUIET(wide), wide); return; }
    if (!rt_fma3) { rt_fput(d, rt_fma_soft(wide, x, y, z), wide); return; }
    if (wide) rt_fput(d, rt_f64_bits(_mm_cvtsd_f64(_mm_fmadd_sd(_mm_set_sd(rt_f64_of(x)), _mm_set_sd(rt_f64_of(y)), _mm_set_sd(rt_f64_of(z))))), 1);
    else rt_fput(d, rt_f32_bits(_mm_cvtss_f32(_mm_fmadd_ss(_mm_set_ss(rt_f32_of(x)), _mm_set_ss(rt_f32_of(y)), _mm_set_ss(rt_f32_of(z))))), 0);
}

/* Float to float: f32 -> f64 is exact; f64 -> f32 rounds to nearest even once (cvtsd2ss); a NaN
   comes out quieted, keeping the top of its payload, as the hardware converts it. */
static void rt_f2f(rv_t* d, int from_wide, int to_wide, const rv_t* a) {
    uint64_t x = rt_fbits(a, from_wide);
    if (from_wide == to_wide) { rt_fput(d, x, to_wide); return; }
    if (from_wide) rt_fput(d, rt_f32_bits(_mm_cvtss_f32(_mm_cvtsd_ss(_mm_setzero_ps(), _mm_set_sd(rt_f64_of(x))))), 0);
    else rt_fput(d, rt_f64_bits(_mm_cvtsd_f64(_mm_cvtss_sd(_mm_setzero_pd(), _mm_set_ss(rt_f32_of(x))))), 1);
}

/* An integer of any width (1..128 bits) to the nearest float, ties to even, rounded once (so
   u128 -> f32 is direct, not through f64); too large for the format is infinity; 0 is +0.0. */
static void rt_i2f(rv_t* d, uint32_t from_bits, int from_signed, int wide, const rv_t* a) {
    rt_w128 m = rt_get_wide(a, from_bits, from_signed);
    uint32_t M = RT_FFRAC(wide) + 1, p;
    uint64_t sign = 0, q;
    int64_t e;
    if (from_signed && rt_w_neg_p(m)) { sign = RT_FSIGN(wide); m = rt_w_neg(m); }   /* MIN: 2^127 */
    if (!m.lo && !m.hi) { rt_fput(d, 0, wide); return; }
    p = m.hi ? 127 - rt_clz64(m.hi) : 63 - rt_clz64(m.lo);   /* the top set bit */
    if (p < M) q = m.lo << (M - 1 - p);                      /* exact */
    else {
        uint32_t s = p - (M - 1);
        rt_w128 low, half;
        q = rt_w_lshr(m, s).lo;                              /* the top M bits */
        low = rt_w_sub(m, rt_w_shl(rt_w(q, 0), s));          /* the bits below them */
        half = rt_w_shl(rt_w(1, 0), s - 1);
        if (rt_w_ult(half, low) || (rt_w_eq(low, half) && (q & 1))) {
            q++;
            if (q >> M) { q >>= 1; p++; }
        }
    }
    e = (int64_t)p + RT_FBIAS(wide);
    if (e >= (wide ? 2047 : 255)) { rt_fput(d, sign | RT_FINF(wide), wide); return; }
    rt_fput(d, sign | ((uint64_t)e << RT_FFRAC(wide)) | (q & ((1ULL << RT_FFRAC(wide)) - 1)), wide);
}

/* A float to an integer of to_bits (8..128) bits, truncated toward zero and clamped to the type,
   NaN -> 0 (SaturatingCast, Rust's `as`); an exact Cast gives the same, since its value fits. */
static void rt_f2i_sat(rv_t* d, int wide, uint32_t to_bits, int to_signed, const rv_t* a) {
    uint64_t x = rt_fbits(a, wide), mag = x & ~RT_FSIGN(wide);
    uint32_t F = RT_FFRAC(wide);
    int neg = (x & RT_FSIGN(wide)) != 0, big = 0;
    int64_t e = (int64_t)(mag >> F) - RT_FBIAS(wide);
    rt_w128 m = rt_w(0, 0), most, r;
    if (rt_fnan(x, wide)) { rt_scalar(d, 0); return; }
    if (e >= 127) big = 1;                                  /* 2^127 or more, infinity included */
    else if (e >= 0) {
        uint64_t sig = (mag & ((1ULL << F) - 1)) | (1ULL << F);
        m = e >= (int64_t)F ? rt_w_shl(rt_w(sig, 0), (uint32_t)(e - F)) : rt_w(sig >> (F - (uint32_t)e), 0);
    }
    most = to_bits >= 128 ? rt_w(~0ULL, ~0ULL) : rt_w_lshr(rt_w(~0ULL, ~0ULL), 128 - to_bits);   /* 2^n - 1 */
    if (to_signed) most = rt_w_lshr(most, 1);                                                     /* 2^(n-1) - 1 */
    if (!neg) r = big || rt_w_ult(most, m) ? most : m;
    else if (!to_signed) r = rt_w(0, 0);
    else r = big || rt_w_ult(rt_w_add(most, rt_w(1, 0)), m) ? rt_w_neg(rt_w_add(most, rt_w(1, 0))) : rt_w_neg(m);
    if (to_bits >= 128) rt_put128(d, r);
    else rt_scalar(d, r.lo & rt_mask(to_bits));
}

/* ---- M2: statically laid-out aggregates (offsets computed by tools/layout.py) ---- */
static void rt_tag_write(uint8_t* p, uint32_t size, uint64_t v) { memcpy(p, &v, size); }
static uint64_t rt_tag_read(const uint8_t* p, uint32_t size) { uint64_t v = 0; memcpy(&v, p, size); return v; }

/* value bytes of an aggregate: inline, or in memory when larger than RT_VAL_BYTES */
static uint8_t* rt_val_bytes(rv_t* v) { return v->indirect ? (uint8_t*)(uintptr_t)v->addr : v->b; }

/* write a variant's tag and fields at their offsets into base (zeroed first: padding is 0) */
static void rt_fill_fields(rv_t* d, uint8_t* base, uint32_t variant, uint32_t size, uint32_t tagoff, uint32_t tagsize,
                           rv_t* const* f, const uint32_t* offs, const uint32_t* sizes, const char* cls, int n) {
    int i;
    memset(base, 0, size);
    d->var = (uint16_t)variant;
    d->nfields = (uint8_t)(n < RT_MAX_FIELDS ? n : RT_MAX_FIELDS);
    if (tagsize) rt_tag_write(base + tagoff, tagsize, variant);
    for (i = 0; i < n; i++) {
        if (i < RT_MAX_FIELDS) { d->foff[i] = (uint16_t)offs[i]; d->fsize[i] = (uint16_t)sizes[i]; }
        if (cls[i] == 'A') memcpy(base + offs[i], rt_bytes(f[i]), sizes[i]);
        else if (cls[i] == 'p') rt_store_int((uint64_t)(uintptr_t)(base + offs[i]), f[i]->addr ? f[i]->addr : rt_get_bits(f[i]), sizes[i]);
        else memcpy(base + offs[i], f[i]->b, sizes[i]);
    }
}
static void rt_construct_at(rv_t* d, uint32_t variant, uint32_t size, uint32_t tagoff, uint32_t tagsize,
                            rv_t* const* f, const uint32_t* offs, const uint32_t* sizes, const char* cls, int n) {
    if (size > RT_VAL_BYTES) { rt_puts("rattle-win: aggregate larger than an inline value\n"); ExitProcess(101); }
    memset(d, 0, sizeof *d);
    rt_fill_fields(d, d->b, variant, size, tagoff, tagsize, f, offs, sizes, cls, n);
    d->addr = (uint64_t)(uintptr_t)d->b;
}
static void rt_memmove(uint8_t* d, const uint8_t* s, uint64_t n);
/* an aggregate larger than an inline value, built in scratch (a field may alias the destination)
   and then moved into the destination local's own buffer */
static void rt_construct_big(rv_t* d, uint8_t* scratch, void* buf, uint32_t variant, uint32_t size, uint32_t tagoff,
                             uint32_t tagsize, rv_t* const* f, const uint32_t* offs, const uint32_t* sizes, const char* cls, int n) {
    rv_t v;
    memset(&v, 0, sizeof v);
    rt_fill_fields(&v, scratch, variant, size, tagoff, tagsize, f, offs, sizes, cls, n);
    rt_memmove((uint8_t*)buf, scratch, size);
    v.indirect = 1; v.addr = (uint64_t)(uintptr_t)buf;
    *d = v;
}

/* a field of an aggregate value, copied out (never aliasing the source local) */
static void rt_extract_at(rv_t* d, const rv_t* src, uint32_t off, uint32_t size, char cls) {
    const uint8_t* base = rt_bytes(src) + off;
    memset(d, 0, sizeof *d);
    if (cls == 'A') {
        if (size > RT_VAL_BYTES) { d->indirect = 1; d->addr = (uint64_t)(uintptr_t)base; return; }
        memcpy(d->b, base, size);
        d->addr = (uint64_t)(uintptr_t)d->b;
        /* one field spanning the value, so the M1 shims that walk fields still see its extent */
        d->nfields = 1; d->foff[0] = 0; d->fsize[0] = (uint16_t)size;
    } else if (cls == 'p') {
        d->addr = rt_load_int((uint64_t)(uintptr_t)base, size);
        rt_set_bits(d, d->addr);
    } else {
        memcpy(d->b, base, size > 16 ? 16 : size);   /* a scalar: up to 16 bytes (class 'X') */
    }
}

static void rt_tag_of(rv_t* d, const rv_t* src, uint32_t tagoff, uint32_t tagsize) {
    rt_scalar(d, tagsize ? rt_tag_read(rt_bytes(src) + tagoff, tagsize) : src->var);
}
static void rt_tag_at(rv_t* d, const rv_t* place, uint32_t tagoff, uint32_t tagsize) {
    rt_scalar(d, tagsize ? rt_tag_read((const uint8_t*)(uintptr_t)place->addr + tagoff, tagsize) : 0);
}

/* place = pointer + constant offset (+ index * element size for Element projections) */
static void rt_place_at(rv_t* d, const rv_t* ptr, uint64_t off) {
    uint64_t a = ptr->addr ? ptr->addr : rt_get_bits(ptr);
    memset(d, 0, sizeof *d);
    d->addr = a + off;
    d->indirect = 1;
}
static void rt_place_index(rv_t* d, const rv_t* idx, uint64_t elem_size) { d->addr += rt_get_bits(idx) * elem_size; }

static void rt_load_sized(rv_t* d, const rv_t* place, uint32_t size) {
    memset(d, 0, sizeof *d);
    if (size > RT_VAL_BYTES) { d->indirect = 1; d->addr = place->addr; return; }
    memcpy(d->b, (const void*)(uintptr_t)place->addr, size);
    d->addr = (uint64_t)(uintptr_t)d->b;
    d->nfields = 1; d->foff[0] = 0; d->fsize[0] = (uint16_t)size;
}
static void rt_store_sized(const rv_t* place, const rv_t* v, uint32_t size) {
    memcpy((void*)(uintptr_t)place->addr, rt_bytes(v), size);
}

/* ---- M2: Linux system calls on Win32 (others are -ENOSYS stubs emitted by mir2c) ---- */
static uint64_t rt_ptr(const rv_t* v) { return v->addr ? v->addr : rt_get_bits(v); }

/* Statement::Bulk: byte ops on [pointer, second, size]; plain accesses, alignment 1.
   0 CopyBytes(dst, src, n): memmove (overlap allowed). 1 CopyNonoverlapping(dst, src, n):
   overlapping ranges are UB upstream (OverlappingCopy), so they panic here.
   2 FillBytes(dst, byte, n): memset. 3 CompareBytes(a, b, n) -> i8 -1/0/1 by unsigned bytes.
   The result local is () for 0-2 and i8 for 3 (stored at its 8-bit width). */
static void rt_bulk(rv_t* d, int op, const rv_t* p, const rv_t* q, const rv_t* size) {
    uint64_t n = rt_get_bits(size), i;
    volatile uint8_t* a = (volatile uint8_t*)(uintptr_t)rt_ptr(p);
    int64_t r = 0;
    switch (op) {
    case 0:
    case 1: {
        const volatile uint8_t* s = (const volatile uint8_t*)(uintptr_t)rt_ptr(q);
        uint64_t ad = (uint64_t)(uintptr_t)a, as = (uint64_t)(uintptr_t)s;
        if (op == 1 && n && ad < as + n && as < ad + n) rt_panic("overlapping copy");
        if (ad <= as) { for (i = 0; i < n; i++) a[i] = s[i]; }
        else { for (i = n; i > 0; i--) a[i - 1] = s[i - 1]; }
        break;
    }
    case 2: {
        uint8_t byte = (uint8_t)(rt_get_bits(q) & 0xff);
        for (i = 0; i < n; i++) a[i] = byte;
        break;
    }
    case 3: {
        const volatile uint8_t* b = (const volatile uint8_t*)(uintptr_t)rt_ptr(q);
        for (i = 0; i < n; i++) if (a[i] != b[i]) { r = a[i] < b[i] ? -1 : 1; break; }
        rt_scalar(d, (uint64_t)r & 0xff);
        return;
    }
    default: rt_panic("bulk op");
    }
    rt_scalar(d, 0);
}

/* a trait object's table pointer -> its table id (mir2c emits each table as a static descriptor
   holding that id; dispatchers switch on it) */
static uint64_t rt_table_id(const rv_t* p) {
    uint64_t a = rt_ptr(p);
    if (!a) rt_panic("null table pointer");
    return *(const uint64_t*)(uintptr_t)a;
}

/* ---- M4C: futexes and threads (docs/upstream/syscalls-runtime.md §3 and §7) ----
   Wait(word, expected[, ns]) and Wake(word[, count]) as upstream's _wait/_wake, on kernel32 only:
   a table of 256 buckets, each an SRW lock and a condition variable (static zero initializes both).
   A waiter checks the word under its bucket's lock and sleeps on the bucket's condition variable,
   which releases the lock atomically; a waker (which changed the word first, as std and os do)
   takes and drops the same lock, so a waiter either saw the new word or is already asleep, then
   wakes every sleeper of the bucket (a bucket is shared by many words, so count is only an upper
   bound upstream too: "the wait may end early"). A timed wait of 0 ns yields (sched_yield
   upstream); other timeouts count from now, rounded up to whole milliseconds. Results are (). */
typedef struct { void* lock; void* cv; } rt_futex_bucket;
static rt_futex_bucket rt_futex_table[256];
static rt_futex_bucket* rt_futex_of(uint64_t a) { return &rt_futex_table[(a >> 2) & 255]; }
static void rt_futex_wait(rv_t* d, const rv_t* p, const rv_t* expected, int timed, const rv_t* ns) {
    uint64_t a = rt_ptr(p);
    volatile const uint32_t* w = (volatile const uint32_t*)(uintptr_t)a;
    uint32_t want = (uint32_t)rt_get_bits(expected);
    rt_futex_bucket* b = rt_futex_of(a);
    DWORD ms = 0xFFFFFFFFUL;                                      /* INFINITE */
    memset(d, 0, sizeof *d);
    if (timed) {
        uint64_t n = rt_get_bits(ns), m;
        if (n == 0) { (void)*w; SwitchToThread(); return; }
        m = n / 1000000ULL + (n % 1000000ULL != 0);
        ms = m >= 0xFFFFFFFEULL ? 0xFFFFFFFEUL : (DWORD)m;
    }
    AcquireSRWLockExclusive(&b->lock);
    if (*w == want) SleepConditionVariableSRW(&b->cv, &b->lock, ms, 0);
    ReleaseSRWLockExclusive(&b->lock);
}
static void rt_futex_wake(rv_t* d, const rv_t* p) {
    rt_futex_bucket* b = rt_futex_of(rt_ptr(p));
    memset(d, 0, sizeof *d);
    AcquireSRWLockExclusive(&b->lock);
    ReleaseSRWLockExclusive(&b->lock);
    WakeAllConditionVariable(&b->cv);
}

/* Each thread's runtime state: its WithStorage scratch, reserved here and committed on use. */
static void rt_thread_init(void) {
    rt_tmem = (uint8_t*)VirtualAlloc(0, RT_TMEM_BYTES, 0x2000 /* MEM_RESERVE */, 0x04);
    if (!rt_tmem) { rt_puts("rattle-win: out of memory\n"); ExitProcess(104); }
    rt_bump = 4096; rt_tcommit = 0;
}
static void rt_thread_fini(void);   /* below: frees the per-thread buffers too */

/* Spawn(entry, argument, stack_size) -> bool: a new thread runs entry(argument) -> () and ends
   when it returns (upstream _spawn; nothing joins it: std waits on a futex). The entry is an
   instance of mir2c's C type void (rv_t* ret, const rv_t* a0), its argument a pointer. A stack
   size of 0 means upstream's DEFAULT_STACK_BYTES (8 MiB). The stack is reserved RT_STACK_SCALE
   times larger, because a C frame holds a full rv_t (~200 bytes) per MIR local where the native
   backend keeps 8; only address space is reserved (STACK_SIZE_PARAM_IS_A_RESERVATION). Returns
   false when the OS refuses (no memory, no thread). The handle is closed at once. */
#define RT_STACK_SCALE 8ULL
typedef struct { void (*entry)(rv_t*, const rv_t*); uint64_t arg; } rt_spawn_job;
static DWORD __stdcall rt_thread_main(void* p) {
    rt_spawn_job job = *(rt_spawn_job*)p;
    rv_t r, a;
    HeapFree(GetProcessHeap(), 0, p);
    rt_thread_init();
    memset(&r, 0, sizeof r);
    rt_scalar(&a, job.arg); a.addr = job.arg;
    job.entry(&r, &a);
    rt_thread_fini();
    return 0;
}
static void rt_spawn(rv_t* d, const rv_t* entry, const rv_t* arg, const rv_t* size) {
    uint64_t s = rt_get_bits(size), reserve;
    rt_spawn_job* job = (rt_spawn_job*)HeapAlloc(GetProcessHeap(), 0, sizeof *job);
    HANDLE h;
    if (!s) s = 8ULL << 20;
    reserve = s > (1ULL << 40) / RT_STACK_SCALE ? (1ULL << 40) : s * RT_STACK_SCALE;
    if (!job) { rt_scalar(d, 0); return; }
    job->entry = (void (*)(rv_t*, const rv_t*))(uintptr_t)rt_ptr(entry);
    job->arg = rt_ptr(arg);
    h = CreateThread(0, reserve, rt_thread_main, job, 0x10000 /* STACK_SIZE_PARAM_IS_A_RESERVATION */, 0);
    if (!h) { HeapFree(GetProcessHeap(), 0, job); rt_scalar(d, 0); return; }
    CloseHandle(h);
    rt_scalar(d, 1);
}

/* Values larger than RT_VAL_BYTES. The load/extract helpers leave such a value as a reference
   to its source bytes; a local of that size owns a buffer in its C frame, and these helpers copy
   the bytes into it at once, so the local keeps value semantics (a snapshot) however the source
   later changes or is freed. memmove semantics: the source may overlap the buffer. */
static void rt_memmove(uint8_t* d, const uint8_t* s, uint64_t n) {
    volatile uint8_t* dd = d; const volatile uint8_t* ss = s; uint64_t i;
    if (dd <= ss) { for (i = 0; i < n; i++) dd[i] = ss[i]; }
    else { for (i = n; i > 0; i--) dd[i - 1] = ss[i - 1]; }
}
static void rt_own_init(rv_t* d, void* buf) {
    memset(d, 0, sizeof *d);
    d->indirect = 1; d->addr = (uint64_t)(uintptr_t)buf;
}
/* after a write to a big local: take the bytes the value refers to into the local's buffer */
static void rt_own(rv_t* d, void* buf, uint32_t size) {
    if (!d->indirect) rt_panic("large value not held by reference");
    if (d->addr != (uint64_t)(uintptr_t)buf) rt_memmove((uint8_t*)buf, (const uint8_t*)(uintptr_t)d->addr, size);
    d->addr = (uint64_t)(uintptr_t)buf;
}
/* return of a big value: copy its bytes into the caller's buffer (the caller's destination local
   owns one), never hand back a reference into the callee's frame or storage */
static void rt_ret_big(rv_t* ret, const rv_t* v, uint32_t size) {
    if (!ret->indirect || !ret->addr || !v->indirect) rt_panic("large return value not held by reference");
    rt_memmove((uint8_t*)(uintptr_t)ret->addr, (const uint8_t*)(uintptr_t)v->addr, size);
    ret->var = v->var;
}

/* Statement::Vector, lowered lane by lane. A vector is an aggregate of `size` bytes holding its
   lanes contiguously (the array layout). */
static void rt_lanes_begin(rv_t* d, uint32_t size) {
    if (size > RT_VAL_BYTES) rt_panic("vector larger than an inline value");
    memset(d, 0, sizeof *d);
    d->addr = (uint64_t)(uintptr_t)d->b;
    d->nfields = 1; d->foff[0] = 0; d->fsize[0] = (uint16_t)size;
}
/* lane i of a vector being built: the scalar's low es bytes (little endian) */
static void rt_lane_put(rv_t* d, uint32_t i, uint32_t es, const rv_t* v) {
    uint64_t x = rt_get_bits(v);
    memcpy(d->b + (uint64_t)i * es, &x, es);
}
/* ToBitmask: bit i is lane i (a bool lane's value, else the lane's top bit); at most 64 lanes */
static void rt_to_bitmask(rv_t* d, const rv_t* v, uint32_t n, uint32_t es, int is_bool) {
    const uint8_t* b = rt_bytes(v);
    uint64_t r = 0; uint32_t i;
    for (i = 0; i < n; i++) {
        uint64_t x = rt_load_int((uint64_t)(uintptr_t)(b + (uint64_t)i * es), es);
        uint64_t bit = is_bool ? (x & 1) : ((x >> (es * 8 - 1)) & 1);
        r |= bit << i;
    }
    rt_scalar(d, r);
}

/* atomics: MSVC compiler intrinsics (inline, no CRT); each is a full barrier, which covers both
   MIR orderings (AcquireRelease, SeqCst) */
char _InterlockedExchange8(char volatile* p, char v);
short _InterlockedExchange16(short volatile* p, short v);
long _InterlockedExchange(long volatile* p, long v);
__int64 _InterlockedExchange64(__int64 volatile* p, __int64 v);
#pragma intrinsic(_InterlockedExchange8, _InterlockedExchange16, _InterlockedExchange, _InterlockedExchange64)

/* Swap(ordering, ty): (pointer, value) -> the old value. size is 1, 2, 4 or 8; cls 'p' for a
   pointer (its address is the value), otherwise the scalar bits. Atomic accesses need the
   type's natural alignment, so a misaligned pointer panics instead of tearing. */
static void rt_swap(rv_t* d, const rv_t* p, const rv_t* v, uint32_t size, char cls) {
    uint64_t a = rt_ptr(p), nv = cls == 'p' ? rt_ptr(v) : rt_get_bits(v), old;
    if (a & (size - 1)) rt_panic("misaligned atomic");
    switch (size) {
    case 1: old = (uint8_t)_InterlockedExchange8((char volatile*)(uintptr_t)a, (char)nv); break;
    case 2: old = (uint16_t)_InterlockedExchange16((short volatile*)(uintptr_t)a, (short)nv); break;
    case 4: old = (uint32_t)_InterlockedExchange((long volatile*)(uintptr_t)a, (long)nv); break;
    case 8: old = (uint64_t)_InterlockedExchange64((__int64 volatile*)(uintptr_t)a, (__int64)nv); break;
    default: rt_panic("atomic size"); return;
    }
    rt_scalar(d, old);
    if (cls == 'p') d->addr = old;
}

char _InterlockedCompareExchange8(char volatile* p, char x, char cmp);
short _InterlockedCompareExchange16(short volatile* p, short x, short cmp);
long _InterlockedCompareExchange(long volatile* p, long x, long cmp);
__int64 _InterlockedCompareExchange64(__int64 volatile* p, __int64 x, __int64 cmp);
void _mm_pause(void);
#pragma intrinsic(_InterlockedCompareExchange8, _InterlockedCompareExchange16, _InterlockedCompareExchange, _InterlockedCompareExchange64, _mm_pause)

static uint64_t rt_atomic_addr(const rv_t* p, uint32_t size) {
    uint64_t a = rt_ptr(p);
    if (a & (size - 1)) rt_panic("misaligned atomic");
    return a;
}
static void rt_atomic_result(rv_t* d, uint64_t v, char cls) { rt_scalar(d, v); if (cls == 'p') d->addr = v; }

/* AtomicLoad(ordering, ty): an aligned x64 load is atomic and, being a load, already ordered as
   SeqCst requires once every SeqCst store is a locked exchange (rt_atomic_store); volatile keeps
   the compiler from caching or reordering it. */
static void rt_atomic_load(rv_t* d, const rv_t* p, uint32_t size, char cls) {
    uint64_t a = rt_atomic_addr(p, size), v;
    switch (size) {
    case 1: v = *(volatile uint8_t*)(uintptr_t)a; break;
    case 2: v = *(volatile uint16_t*)(uintptr_t)a; break;
    case 4: v = *(volatile uint32_t*)(uintptr_t)a; break;
    default: v = *(volatile uint64_t*)(uintptr_t)a; break;
    }
    rt_atomic_result(d, v, cls);
}
/* AtomicStore(ordering, ty): an exchange whose old value is dropped (a full barrier). Result (). */
static void rt_atomic_store(rv_t* d, const rv_t* p, const rv_t* v, uint32_t size, char cls) {
    rv_t old;
    rt_swap(&old, p, v, size, cls);
    memset(d, 0, sizeof *d);
}
/* CompareExchange(ordering, ty)(ptr, expected, new) -> the value found; it stored `new` only if
   that was `expected`. A pointer compares and stores its address. */
static void rt_cmpxchg(rv_t* d, const rv_t* p, const rv_t* e, const rv_t* n, uint32_t size, char cls) {
    uint64_t a = rt_atomic_addr(p, size), old;
    uint64_t ev = cls == 'p' ? rt_ptr(e) : rt_get_bits(e), nv = cls == 'p' ? rt_ptr(n) : rt_get_bits(n);
    switch (size) {
    case 1: old = (uint8_t)_InterlockedCompareExchange8((char volatile*)(uintptr_t)a, (char)nv, (char)ev); break;
    case 2: old = (uint16_t)_InterlockedCompareExchange16((short volatile*)(uintptr_t)a, (short)nv, (short)ev); break;
    case 4: old = (uint32_t)_InterlockedCompareExchange((long volatile*)(uintptr_t)a, (long)nv, (long)ev); break;
    case 8: old = (uint64_t)_InterlockedCompareExchange64((__int64 volatile*)(uintptr_t)a, (__int64)nv, (__int64)ev); break;
    default: rt_panic("atomic size"); return;
    }
    rt_atomic_result(d, old, cls);
}
static void rt_spin_loop(rv_t* d) { _mm_pause(); memset(d, 0, sizeof *d); }

/* Fetch(op, ordering, ty)(ptr, operand) -> the old value, having stored op(old, operand) wrapped
   to the width: a compare-exchange loop (each exchange is a full barrier). op is OP_ADD, OP_SUB,
   OP_AND, OP_OR or OP_XOR; integers of size 1, 2, 4 or 8. */
static void rt_fetch(rv_t* d, const rv_t* p, const rv_t* v, int op, uint32_t size) {
    uint64_t a = rt_atomic_addr(p, size), m = rt_mask(size * 8), x = rt_get_bits(v) & m, old, nv, seen;
    for (;;) {
        switch (size) {
        case 1: old = *(volatile uint8_t*)(uintptr_t)a; break;
        case 2: old = *(volatile uint16_t*)(uintptr_t)a; break;
        case 4: old = *(volatile uint32_t*)(uintptr_t)a; break;
        default: old = *(volatile uint64_t*)(uintptr_t)a; break;
        }
        switch (op) {
        case OP_ADD: nv = old + x; break;
        case OP_SUB: nv = old - x; break;
        case OP_AND: nv = old & x; break;
        case OP_OR: nv = old | x; break;
        case OP_XOR: nv = old ^ x; break;
        default: rt_panic("fetch op"); return;
        }
        nv &= m;
        switch (size) {
        case 1: seen = (uint8_t)_InterlockedCompareExchange8((char volatile*)(uintptr_t)a, (char)nv, (char)old); break;
        case 2: seen = (uint16_t)_InterlockedCompareExchange16((short volatile*)(uintptr_t)a, (short)nv, (short)old); break;
        case 4: seen = (uint32_t)_InterlockedCompareExchange((long volatile*)(uintptr_t)a, (long)nv, (long)old); break;
        default: seen = (uint64_t)_InterlockedCompareExchange64((__int64 volatile*)(uintptr_t)a, (__int64)nv, (__int64)old); break;
        }
        if (seen == old) break;
    }
    rt_scalar(d, old);
}

/* transmute: the source's bytes (size_of(from) == size_of(to)) reread as the target class.
   A pointer source keeps its address in .addr, so it is spilled to 8 bytes first. */
static void rt_transmute(rv_t* d, const rv_t* src, char scls, uint32_t size, char dcls) {
    rv_t tmp;
    if (scls == 'p') {
        uint64_t a = rt_ptr(src);
        memset(&tmp, 0, sizeof tmp);
        memcpy(tmp.b, &a, 8);
        rt_extract_at(d, &tmp, 0, size, dcls);
        return;
    }
    /* copy first: d may be the same local as src, and rt_extract_at clears d */
    rt_copy(&tmp, src);
    rt_extract_at(d, &tmp, 0, size, dcls);
    /* a large value stays indirect: point at the source's memory, not at the stack temp */
    if (dcls == 'A' && size > RT_VAL_BYTES) d->addr = (uint64_t)(uintptr_t)rt_bytes(&tmp);
}

/* core::panicking's report(start, size) -> isize: the panic text, to stderr */
static void rt_sys_report(rv_t* d, const rv_t* start, const rv_t* size) {
    uint64_t n = rt_get_bits(size);
    rt_write(RT_STD_ERROR, (const void*)(uintptr_t)rt_ptr(start), n);
    rt_scalar(d, n);
}
/* The heap's page intrinsics (upstream interpreter world.rt map_pages/unmap_pages/remap_pages).
   VirtualAlloc returns zeroed memory aligned to 64 KiB, which is page aligned. VirtualFree can only
   release a whole reservation, but the heap unmaps parts of a mapping (map_aligned trims slack),
   so unmapping decommits the range: its memory and commit charge go back to the system and only
   the address-space reservation stays. */
#define RT_MEM_COMMIT 0x1000
#define RT_MEM_RESERVE 0x2000
#define RT_MEM_DECOMMIT 0x4000
#define RT_PAGE_READWRITE 0x04
static uint64_t rt_map(uint64_t size) {
    return (uint64_t)(uintptr_t)VirtualAlloc(0, size ? size : 1, RT_MEM_RESERVE | RT_MEM_COMMIT, RT_PAGE_READWRITE);
}
static void rt_unmap(uint64_t a, uint64_t size) {
    if (size && !VirtualFree((void*)(uintptr_t)a, size, RT_MEM_DECOMMIT)) rt_panic("unmap pages");
}
/* MapPages(size) -> a pointer to `size` zeroed bytes, or null */
static void rt_map_pages(rv_t* d, const rv_t* size) {
    uint64_t a = rt_map(rt_get_bits(size));
    rt_scalar(d, a); d->addr = a;
}
/* UnmapPages(pointer, size) -> () */
static void rt_unmap_pages(rv_t* d, const rv_t* p, const rv_t* size) {
    rt_unmap(rt_ptr(p), rt_get_bits(size));
    memset(d, 0, sizeof *d);
}
/* RemapPages(pointer, size, new_size) -> the moved pointer, or null with nothing changed: maps the
   new block first, copies the bytes both sizes cover, then unmaps the old block */
static void rt_remap_pages(rv_t* d, const rv_t* p, const rv_t* size, const rv_t* new_size) {
    uint64_t old = rt_ptr(p), n = rt_get_bits(size), m = rt_get_bits(new_size);
    uint64_t a = rt_map(m);
    if (a) {
        rt_memmove((uint8_t*)(uintptr_t)a, (const uint8_t*)(uintptr_t)old, n < m ? n : m);
        rt_unmap(old, n);
    }
    rt_scalar(d, a); d->addr = a;
}

/* ---- Linux file system calls on Win32 (std::os::linux signatures). A file descriptor is an
   index into rt_fds: 0, 1 and 2 are the standard handles, and openat takes the lowest free slot
   from 3, as Linux does. Results are counts or 0, or -errno, with GetLastError mapped to the
   Linux errno std decodes into an io::ErrorKind. */
#define RT_MAX_FDS 256
#define RT_INVALID_HANDLE ((HANDLE)(intptr_t)-1)
static HANDLE rt_fds[RT_MAX_FDS];
/* the system-call shims' work buffers, one set per thread (M4C): allocated on a thread's first
   path or directory call and freed when a spawned thread ends */
typedef struct {
    uint16_t wpath[32768];   /* rt_path: the UTF-16 form of a path */
    uint16_t wjoin[32768];   /* rt_at_path: dirfd's directory joined with the path */
    uint16_t wcwd[32768];    /* getcwd */
    uint8_t dirname[1024];
} rt_thread_buffers;
static __declspec(thread) rt_thread_buffers* rt_tbufs;
static rt_thread_buffers* rt_bufs(void) {
    if (!rt_tbufs) {
        rt_tbufs = (rt_thread_buffers*)VirtualAlloc(0, sizeof *rt_tbufs, 0x3000 /* MEM_COMMIT|MEM_RESERVE */, 0x04);
        if (!rt_tbufs) { rt_puts("rattle-win: out of memory\n"); ExitProcess(104); }
    }
    return rt_tbufs;
}
static void rt_thread_fini(void) {
    if (rt_tbufs) { VirtualFree(rt_tbufs, 0, 0x8000 /* MEM_RELEASE */); rt_tbufs = 0; }
    if (rt_tmem) { VirtualFree(rt_tmem, 0, 0x8000); rt_tmem = 0; }
}
#define rt_wpath (rt_bufs()->wpath)
#define rt_wjoin (rt_bufs()->wjoin)
#define rt_wcwd (rt_bufs()->wcwd)
#define rt_dirname (rt_bufs()->dirname)
/* 1 for an fd openat opened for writing with O_APPEND: its handle has FILE_APPEND_DATA (atomic
   appends) but not FILE_WRITE_DATA, so ftruncate reopens it for writing (rt_sys_ftruncate) */
static uint8_t rt_fd_append_w[RT_MAX_FDS];
/* the listing of a directory's fd (rt_sys_getdents64), on the heap from its first use to its close;
   that, a rewind and the close of an fd go under its rt_fd_pos_lock */
typedef struct {
    uint64_t given;          /* entries given so far */
    uint32_t at;             /* the next record in buf, if there is one */
    uint8_t started, loaded; /* the handle's listing has begun; buf has records that are not given yet */
    uint64_t buf[8192];      /* 64 KiB, 8-aligned */
} rt_listing;
static rt_listing* rt_fd_dir[RT_MAX_FDS];
static uint8_t rt_fd_is_dir[RT_MAX_FDS];           /* 1 for a directory's fd (openat) */
static void* rt_fd_pos_lock[RT_MAX_FDS];
static uint64_t rt_errno_of(DWORD e) {
    switch (e) {
    case 2: case 3: case 123: case 161: return 2;   /* FILE/PATH_NOT_FOUND, INVALID_NAME, BAD_PATHNAME: ENOENT */
    case 5: case 32: case 33: return 13;            /* ACCESS_DENIED, SHARING/LOCK_VIOLATION: EACCES */
    case 6: return 9;                               /* INVALID_HANDLE: EBADF */
    case 8: case 14: return 12;                     /* NOT_ENOUGH_MEMORY, OUTOFMEMORY: ENOMEM */
    case 80: case 183: return 17;                   /* FILE_EXISTS, ALREADY_EXISTS: EEXIST */
    case 17: return 18;                             /* NOT_SAME_DEVICE: EXDEV */
    case 19: return 30;                             /* WRITE_PROTECT: EROFS */
    case 39: case 112: return 28;                   /* HANDLE_DISK_FULL, DISK_FULL: ENOSPC */
    case 109: case 232: return 32;                  /* BROKEN_PIPE, NO_DATA: EPIPE */
    case 145: return 39;                            /* DIR_NOT_EMPTY: ENOTEMPTY */
    case 206: return 36;                            /* FILENAME_EXCED_RANGE: ENAMETOOLONG */
    case 267: return 20;                            /* DIRECTORY (not a directory): ENOTDIR */
    case 1921: return 40;                           /* CANT_RESOLVE_FILENAME: ELOOP */
    default: return 5;                              /* EIO */
    }
}
static void rt_fail(rv_t* d, uint64_t errno_) { rt_scalar(d, (uint64_t)0 - errno_); }
/* A slot being opened into or closed holds RT_FD_BUSY: claimed, but not an open fd. openat
   reserves its slot before touching the file and close takes the slot before clearing its side
   tables, so neither can act on, or for, another thread's fd (M4C). */
#define RT_FD_BUSY ((HANDLE)(intptr_t)-2)
static uint64_t rt_fd_reserve(void) {               /* the lowest free fd, now BUSY, or RT_MAX_FDS */
    uint64_t fd;
    for (fd = 3; fd < RT_MAX_FDS; fd++)
        if (!rt_fds[fd] && !_InterlockedCompareExchange64((__int64 volatile*)&rt_fds[fd], (__int64)(intptr_t)RT_FD_BUSY, 0)) break;
    return fd;
}
static void rt_fd_set(uint64_t fd, HANDLE h) { _InterlockedExchange64((__int64 volatile*)&rt_fds[fd], (__int64)(uintptr_t)h); }
/* the handle of an open fd, or 0 */
static HANDLE rt_fd_handle(uint64_t fd) {
    if (fd > 2) { HANDLE h = fd < RT_MAX_FDS ? rt_fds[fd] : 0; return h == RT_FD_BUSY ? 0 : h; }
    return GetStdHandle(fd == 0 ? (DWORD)-10 : fd == 1 ? RT_STD_OUTPUT : RT_STD_ERROR);
}
/* a UTF-8 path of `n` bytes (up to a NUL) as a NUL-terminated UTF-16 path; 0 with *err set */
static const uint16_t* rt_path(const rv_t* p, const rv_t* size, uint64_t* err) {
    const char* s = (const char*)(uintptr_t)rt_ptr(p);
    uint64_t n = rt_get_bits(size), i;
    int w;
    for (i = 0; i < n && s[i]; i++) {}
    n = i;
    if (n == 0) { *err = 2; return 0; }
    if (n > 32767) { *err = 36; return 0; }
    w = MultiByteToWideChar(65001 /* CP_UTF8 */, 8 /* MB_ERR_INVALID_CHARS */, s, (int)n, rt_wpath, 32767);
    if (w <= 0) { *err = 22; return 0; }                /* not UTF-8: EINVAL */
    rt_wpath[w] = 0;
    return rt_wpath;
}
static const uint16_t* rt_at_path(const rv_t* dirfd, const uint16_t* w, uint64_t* err);  /* below */
#define RT_SLASH(c) ((c) == '/' || (c) == '\\')
/* rt_errno_of for a call on a path from rt_at_path: where Win32 only says that there is no such path, Linux says
   ENOTDIR if one of its folders is a file. (The path is in a buffer of the runtime's own, and is as before after it.) */
static uint64_t rt_path_errno(const uint16_t* path, DWORD e) {
    uint16_t* w = (uint16_t*)(uintptr_t)path;
    DWORD i = 0, a;
    if (e != 3 /* PATH_NOT_FOUND */) return rt_errno_of(e);
    while (w[i]) i++;
    while (i-- > 1) {
        uint16_t c = w[i];
        if (!RT_SLASH(c) || RT_SLASH(w[i - 1])) continue;
        w[i] = 0; a = GetFileAttributesW(w); w[i] = c;
        if (a != 0xFFFFFFFFUL) return a & 0x10 ? 2 : 20;
    }
    return 2;
}
/* What the last name of a path is, as it was given: 1 for `.`, 2 for `..`, else 0. Such a name can't be removed,
   renamed or made, and rt_at_path's result no longer tells. */
static int rt_last_dots(const uint16_t* w) {
    DWORD n = 0, k;
    if (!w) return 0;
    while (w[n]) n++;
    while (n && RT_SLASH(w[n - 1])) n--;
    for (k = n; k && !RT_SLASH(w[k - 1]); k--) {}
    return n - k == 1 && w[k] == '.' ? 1 : n - k == 2 && w[k] == '.' && w[k + 1] == '.' ? 2 : 0;
}
/* the errno for such a name: `why`, if the path leads to a folder at all */
static uint64_t rt_dots_errno(const uint16_t* w, uint64_t why) {
    return GetFileAttributesW(w) == 0xFFFFFFFFUL ? rt_path_errno(w, GetLastError()) : why;
}
static int rt_ends_in_slash(const uint16_t* w) {
    DWORD n = 0;
    while (w[n]) n++;
    return n && RT_SLASH(w[n - 1]);
}
/* Whether a handle is of a link itself, not of what it leads to: a reparse point whose tag has the
   name-surrogate bit (symbolic links, junctions, volume mount points; not OneDrive's placeholders or
   deduplicated files, which are ordinary files to a program). Only a handle opened with
   OPEN_REPARSE_POINT can be one. */
static int rt_is_link(HANDLE h) {
    DWORD it[2];                                                  /* FILE_ATTRIBUTE_TAG_INFO: attributes, tag */
    return GetFileInformationByHandleEx(h, 9 /* FileAttributeTagInfo */, it, sizeof it) && (it[0] & 0x400) && (it[1] & 0x20000000UL);
}
#define RT_NOFOLLOW 0x02200000UL                                  /* BACKUP_SEMANTICS | OPEN_REPARSE_POINT */
/* SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION for a path that may name a pipe (\\.\pipe\x,
   \\host\pipe\x): without it, whoever made the pipe could act as this process's user. */
static DWORD rt_sqos(const uint16_t* w) {
    return (w[0] == '\\' || w[0] == '/') && (w[1] == '\\' || w[1] == '/') ? 0x00110000UL : 0;
}
/* openat(dirfd, path, flags, mode, path_size) -> fd. Linux flags: access O_RDONLY 0 / O_WRONLY 1 /
   O_RDWR 2, O_CREAT 0o100, O_EXCL 0o200, O_TRUNC 0o1000, O_APPEND 0o2000, O_DIRECTORY 0o200000;
   O_NOFOLLOW 0o400000 refuses a link as the last name of the path (ELOOP; ENOTDIR with O_DIRECTORY),
   and O_CREAT | O_EXCL never creates through one: std::fs::remove_dir_all, and whoever makes a
   temporary file, count on both. O_TMPFILE is ENOTSUP, its answer on a file system without it.
   A directory opens for reading only (else EISDIR). O_CLOEXEC and the rest have no Win32 meaning here. Files are shared for read, write and delete,
   so an open file can be unlinked as on Linux. mode (permission bits) has no Win32 counterpart.
   A relative path under a real dirfd is resolved as rt_at_path does (EBADF, ENOTDIR). */
static void rt_sys_openat(rv_t* d, const rv_t* dirfd, const rv_t* path, const rv_t* flags, const rv_t* mode, const rv_t* size) {
    uint64_t err = 0, fd;
    uint32_t f = (uint32_t)rt_get_bits(flags), acc = f & 3;
    DWORD access, disposition, attrs = 0x80 /* NORMAL */;
    HANDLE h;
    const uint16_t* w;
    int nofollow = (f & 0400000) != 0, cut = (f & 01000) && !(f & 0200000), directory = 0;
    DWORD info[13], e = 0;
    (void)mode;
    if (f & 020000000) { rt_fail(d, 95); return; }                /* O_TMPFILE: ENOTSUP */
    /* O_CREAT | O_DIRECTORY is EINVAL before any path work (Linux 6.4+ build_open_flags), so
       nothing is created, opened or truncated, whatever the name is or whether it exists. */
    if ((f & 0200100) == 0200100) { rt_fail(d, 22); return; }
    w = rt_path(path, size, &err);
    if (!w) { rt_fail(d, err); return; }
    w = rt_at_path(dirfd, w, &err);
    if (!w) { rt_fail(d, err); return; }
    /* the fd first, as Linux allocates it before opening: a full table (EMFILE) creates and
       truncates nothing. Every failure below gives the slot back. */
    fd = rt_fd_reserve();
    if (fd == RT_MAX_FDS) { rt_fail(d, 24); return; }           /* EMFILE */
    access = acc == 0 ? 0x80000000UL : acc == 1 ? 0x40000000UL : 0xC0000000UL;   /* GENERIC_READ/WRITE */
    if ((f & 02000) && acc != 0)                                  /* O_APPEND: FILE_APPEND_DATA | SYNCHRONIZE */
        access = (acc == 2 ? 0x80000000UL : 0) | 0x0004UL | 0x00100000UL;
    if ((f & 0100) && (f & 0200)) disposition = 1;                /* CREATE_NEW */
    else if (f & 0100) disposition = 4;                           /* OPEN_ALWAYS */
    else disposition = 3;                                         /* OPEN_EXISTING */
    /* O_TRUNC never is a disposition: CREATE_ALWAYS refuses hidden files and changes attributes, and
       what is opened may turn out to be a link or a directory. The file is cut below, by its handle.
       O_DIRECTORY never truncates: Linux checks it before O_TRUNC, and a directory has no data. */
    if ((f & 0200000) || nofollow || (acc == 0 && !(f & 01100))) attrs |= 0x02000000UL;   /* BACKUP_SEMANTICS: directories */
    if (nofollow || disposition == 1) attrs |= 0x00200000UL;      /* OPEN_REPARSE_POINT: the link itself, if it is one */
    attrs |= rt_sqos(w);
    h = CreateFileW(w, access, 7 /* SHARE_READ|WRITE|DELETE */, 0, disposition, attrs, 0);
    if (h == RT_INVALID_HANDLE) {
        DWORD a;
        e = GetLastError();
        if (e == 5 && (a = GetFileAttributesW(w)) != 0xFFFFFFFFUL) {
            if (disposition == 1) e = 80;                         /* CREATE_NEW on a junction: the name is taken */
            else if ((a & 0x10) && (acc != 0 || !(f & 0200000))) { rt_fd_set(fd, 0); rt_fail(d, 21); return; }   /* EISDIR */
        }
        rt_fd_set(fd, 0); rt_fail(d, rt_path_errno(w, e)); return;
    }
    if (nofollow) {
        DWORD it[2];
        if (rt_is_link(h)) { CloseHandle(h); rt_fd_set(fd, 0); rt_fail(d, (f & 0200000) ? 20 : 40); return; }
        if (GetFileInformationByHandleEx(h, 9, it, sizeof it) && (it[0] & 0x400)) {
            /* a reparse point that is no link: the same file again, now through its filter */
            HANDLE again = ReOpenFile(h, access, 7, 0x02000000UL);
            if (again == RT_INVALID_HANDLE) {
                e = GetLastError(); CloseHandle(h); rt_fd_set(fd, 0); rt_fail(d, rt_errno_of(e)); return;
            }
            CloseHandle(h);
            h = again;
        }
    }
    if (GetFileType(h) == 1 /* FILE_TYPE_DISK */) {
        uint64_t none = 0, no = 0;
        if (!GetFileInformationByHandle(h, info)) no = rt_errno_of(GetLastError());
        else directory = (info[0] & 0x10) != 0;
        if (!no && (f & 0200000) && !directory) no = 20;          /* ENOTDIR */
        if (!no && directory && (acc != 0 || (f & 01100)) && !(f & 0200000)) no = 21;       /* EISDIR */
        if (!no && directory && (f & 0200000) && acc != 0) no = 21;
        if (!no && cut && !SetFileInformationByHandle(h, 6 /* FileEndOfFileInfo */, &none, 8)) {
            HANDLE all = ReOpenFile(h, 0x40000000UL /* GENERIC_WRITE */, 7, 0);   /* one that reads, or appends */
            if (all == RT_INVALID_HANDLE || !SetFileInformationByHandle(all, 6, &none, 8)) no = rt_errno_of(GetLastError());
            if (all != RT_INVALID_HANDLE) CloseHandle(all);
        }
        if (no) { CloseHandle(h); rt_fd_set(fd, 0); rt_fail(d, no); return; }
    } else if (f & 0200000) { CloseHandle(h); rt_fd_set(fd, 0); rt_fail(d, 20); return; }
    rt_fd_append_w[fd] = (f & 02000) && acc != 0;
    rt_fd_is_dir[fd] = (uint8_t)directory;
    rt_fd_set(fd, h);                                             /* published: now an open fd */
    rt_scalar(d, fd);
}
/* getrandom(buffer, size, flags) -> bytes filled, from the system RNG: ProcessPrng in
   bcryptprimitives.dll (Windows 10+), loaded once from System32 through kernel32, so the build
   stays kernel32-only; once loaded it cannot fail and never blocks, so GRND_NONBLOCK 1,
   GRND_RANDOM 2 and GRND_INSECURE 4 all draw from it. Another flag bit, or RANDOM with INSECURE,
   is EINVAL, as on Linux. A request is capped at MAX_RW_COUNT (0x7ffff000), as Linux caps it. If
   the DLL or its entry is missing the call is ENOSYS: no bytes are made up. */
typedef BOOL (__stdcall* rt_prng_fn)(uint8_t* buf, uint64_t n);
static rt_prng_fn rt_prng;
static void rt_sys_getrandom(rv_t* d, const rv_t* buf, const rv_t* size, const rv_t* flags) {
    static const uint16_t dll[] = {'b','c','r','y','p','t','p','r','i','m','i','t','i','v','e','s','.','d','l','l',0};
    uint64_t n = rt_get_bits(size);
    uint32_t f = (uint32_t)rt_get_bits(flags);
    void* m;
    if ((f & ~7u) || (f & 6u) == 6u) { rt_fail(d, 22); return; }
    if (!rt_prng) {
        m = LoadLibraryExW(dll, 0, 0x800 /* LOAD_LIBRARY_SEARCH_SYSTEM32 */);
        if (m) rt_prng = (rt_prng_fn)GetProcAddress(m, "ProcessPrng");
        if (!rt_prng) { rt_fail(d, 38); return; }
    }
    if (n > 0x7ffff000ULL) n = 0x7ffff000ULL;
    if (n) rt_prng((uint8_t*)(uintptr_t)rt_ptr(buf), n);
    rt_scalar(d, n);
}
/* read(fd, buffer, size) -> bytes read, 0 at the end (a broken pipe is an end too) */
static void rt_sys_read(rv_t* d, const rv_t* fd, const rv_t* buf, const rv_t* size) {
    HANDLE h = rt_fd_handle(rt_get_bits(fd) & 0xffffffffULL);
    uint64_t n = rt_get_bits(size);
    DWORD got = 0;
    if (!h) { rt_fail(d, 9); return; }
    if (n > 0x7fffffffULL) n = 0x7fffffffULL;
    if (n && !ReadFile(h, (void*)(uintptr_t)rt_ptr(buf), (DWORD)n, &got, 0)) {
        DWORD e = GetLastError();
        DWORD info[13];
        if (e == 109 /* BROKEN_PIPE */ || e == 38 /* HANDLE_EOF */) got = 0;
        else if (GetFileType(h) == 1 && GetFileInformationByHandle(h, info) && (info[0] & 0x10)) { rt_fail(d, 21); return; }   /* EISDIR */
        else { rt_fail(d, e == 5 ? 9 : rt_errno_of(e)); return; }     /* not open for reading: EBADF */
    }
    rt_scalar(d, got);
}
/* write(fd, bytes, size) -> bytes written: one WriteFile (std's write_all loops on short writes) */
static void rt_sys_write(rv_t* d, const rv_t* fd, const rv_t* bytes, const rv_t* size) {
    HANDLE h = rt_fd_handle(rt_get_bits(fd) & 0xffffffffULL);
    uint64_t n = rt_get_bits(size);
    DWORD done = 0;
    if (!h) { rt_fail(d, 9); return; }
    if (n > 0x7fffffffULL) n = 0x7fffffffULL;
    if (n && !WriteFile(h, (const void*)(uintptr_t)rt_ptr(bytes), (DWORD)n, &done, 0)) {
        DWORD e = GetLastError();
        rt_fail(d, e == 5 ? 9 : rt_errno_of(e)); return;          /* not open for writing: EBADF */
    }
    rt_scalar(d, (uint64_t)done);
}
/* lseek(fd, offset, whence) -> the new offset. SEEK_SET 0 / SEEK_CUR 1 / SEEK_END 2 are Win32's
   FILE_BEGIN / FILE_CURRENT / FILE_END. Another whence (SEEK_DATA and SEEK_HOLE included) is
   EINVAL, a pipe or console is ESPIPE, and an offset that would fall below 0 is EINVAL and leaves
   the offset as it was (ERROR_NEGATIVE_SEEK), as on Linux. A directory's offset is the number of entries given:
   it can be asked for, and set to 0 (the listing starts again) or to what it is; any other is EINVAL. */
static void rt_sys_lseek(rv_t* d, const rv_t* fd, const rv_t* off, const rv_t* whence) {
    uint64_t f = rt_get_bits(fd) & 0xffffffffULL;
    HANDLE h = rt_fd_handle(f);
    uint32_t w = (uint32_t)rt_get_bits(whence);
    int64_t pos = 0;
    if (!h) { rt_fail(d, 9); return; }
    if (GetFileType(h) != 1 /* FILE_TYPE_DISK */) { rt_fail(d, 29); return; }
    if (w > 2) { rt_fail(d, 22); return; }
    if (f < RT_MAX_FDS && rt_fd_is_dir[f]) {
        uint64_t to = rt_get_bits(off), at;
        rt_listing* l;
        AcquireSRWLockExclusive(&rt_fd_pos_lock[f]);
        l = rt_fd_dir[f];
        at = l ? l->given : 0;
        if (w == 0 && to == 0) { at = 0; if (l) { l->given = 0; l->started = l->loaded = 0; } }
        else if (!(w == 1 && to == 0) && !(w == 0 && to == at)) at = (uint64_t)0 - 22;
        ReleaseSRWLockExclusive(&rt_fd_pos_lock[f]);
        rt_scalar(d, at);
        return;
    }
    if (!SetFilePointerEx(h, (int64_t)rt_get_bits(off), &pos, w)) {
        DWORD e = GetLastError();
        rt_fail(d, e == 131 /* NEGATIVE_SEEK */ || e == 87 /* INVALID_PARAMETER */ ? 22 : rt_errno_of(e));
        return;
    }
    rt_scalar(d, (uint64_t)pos);
}
/* ftruncate(fd, length) -> 0: sets the end of file without moving the offset (FileEndOfFileInfo);
   a longer file reads zeros past the old end. A length above INT64_MAX, a descriptor that is not a
   disk file, or one not open for writing (Win32 ACCESS_DENIED) is EINVAL, as on Linux. An O_APPEND
   descriptor open for writing is writable on Linux, but its handle lacks FILE_WRITE_DATA: the same
   file is reopened for writing (ReOpenFile, same sharing) just for the truncation. */
static void rt_sys_ftruncate(rv_t* d, const rv_t* fd, const rv_t* len) {
    uint64_t f = rt_get_bits(fd) & 0xffffffffULL;
    HANDLE h = rt_fd_handle(f), w;
    uint64_t n = rt_get_bits(len);
    DWORD e;
    if (!h) { rt_fail(d, 9); return; }
    if ((int64_t)n < 0 || GetFileType(h) != 1 /* FILE_TYPE_DISK */) { rt_fail(d, 22); return; }
    if (SetFileInformationByHandle(h, 6 /* FileEndOfFileInfo */, &n, 8)) { rt_scalar(d, 0); return; }
    e = GetLastError();
    if (e == 5 && f < RT_MAX_FDS && rt_fd_append_w[f]) {
        w = ReOpenFile(h, 0x40000000UL /* GENERIC_WRITE */, 7 /* SHARE_READ|WRITE|DELETE */, 0);
        if (w == RT_INVALID_HANDLE) { rt_fail(d, rt_errno_of(GetLastError())); return; }
        if (SetFileInformationByHandle(w, 6, &n, 8)) { CloseHandle(w); rt_scalar(d, 0); return; }
        e = GetLastError();
        CloseHandle(w);
    }
    rt_fail(d, e == 5 || e == 87 ? 22 : rt_errno_of(e));
}
/* close(fd) -> 0. The standard fds stay open (their handles belong to the process). */
static void rt_sys_close(rv_t* d, const rv_t* fd) {
    uint64_t f = rt_get_bits(fd) & 0xffffffffULL;
    HANDLE h;
    if (f <= 2) { rt_scalar(d, 0); return; }
    if (f >= RT_MAX_FDS || !(h = rt_fds[f]) || h == RT_FD_BUSY) { rt_fail(d, 9); return; }
    /* take the slot (open -> BUSY) before anything else: of two threads closing the same fd one
       gets EBADF, and a losing close never touches the side tables of a later fd there (M4C) */
    if ((HANDLE)(uintptr_t)_InterlockedCompareExchange64((__int64 volatile*)&rt_fds[f], (__int64)(intptr_t)RT_FD_BUSY, (__int64)(uintptr_t)h) != h) {
        rt_fail(d, 9); return;
    }
    rt_fd_append_w[f] = rt_fd_is_dir[f] = 0;
    AcquireSRWLockExclusive(&rt_fd_pos_lock[f]);
    if (rt_fd_dir[f]) { HeapFree(GetProcessHeap(), 0, rt_fd_dir[f]); rt_fd_dir[f] = 0; }
    ReleaseSRWLockExclusive(&rt_fd_pos_lock[f]);
    CloseHandle(h);
    rt_fd_set(f, 0);                                              /* free for the next open */
    rt_scalar(d, 0);
}
/* fstat(fd, status) -> 0, filling Linux x86-64's 144-byte struct stat: dev @0, ino @8, nlink @16,
   mode @24, uid @28, gid @32, rdev @40, size @48, blksize @56, blocks @64, then atime, mtime and
   ctime as (seconds, nanoseconds) pairs @72, @88, @104. A link (rt_is_link) is S_IFLNK: were a junction
   a directory here, a program that walks a tree would leave it by one. A character device or pipe gets only its
   type in mode. */
static void rt_put64(uint8_t* p, uint64_t v) { memcpy(p, &v, 8); }
static void rt_put_time(uint8_t* p, DWORD lo, DWORD hi) {
    uint64_t t = ((uint64_t)hi << 32) | lo, u = t >= 116444736000000000ULL ? t - 116444736000000000ULL : 0;
    rt_put64(p, u / 10000000ULL);
    rt_put64(p + 8, (u % 10000000ULL) * 100);
}
static void rt_stat_handle(rv_t* d, HANDLE h, uint8_t* st) {
    DWORD info[13], type;   /* BY_HANDLE_FILE_INFORMATION: attrs, 3 FILETIMEs, serial, size hi/lo, links, index hi/lo */
    uint32_t m;
    uint64_t size;
    memset(st, 0, 144);
    type = GetFileType(h);
    if (type == 2 || type == 3) {                    /* FILE_TYPE_CHAR, FILE_TYPE_PIPE */
        m = type == 2 ? 0020000 | 0620 : 0010000 | 0600;
        memcpy(st + 24, &m, 4);
        rt_put64(st + 16, 1); rt_put64(st + 56, 4096);
        rt_scalar(d, 0);
        return;
    }
    if (!GetFileInformationByHandle(h, info)) { rt_fail(d, rt_errno_of(GetLastError())); return; }
    size = ((uint64_t)info[8] << 32) | info[9];
    m = (info[0] & 0x10) ? 0040000 | 0755 : 0100000 | ((info[0] & 0x1) ? 0444 : 0644);
    if ((info[0] & 0x400) && rt_is_link(h)) m = 0120000 | 0777;
    rt_put64(st + 0, info[7]);
    rt_put64(st + 8, ((uint64_t)info[11] << 32) | info[12]);
    rt_put64(st + 16, info[10]);
    memcpy(st + 24, &m, 4);
    rt_put64(st + 48, size);
    rt_put64(st + 56, 4096);
    rt_put64(st + 64, (size + 511) / 512);
    rt_put_time(st + 72, info[3], info[4]);          /* last access */
    rt_put_time(st + 88, info[5], info[6]);          /* last write */
    rt_put_time(st + 104, info[5], info[6]);         /* status change: Win32 keeps none; last write */
    rt_scalar(d, 0);
}
static void rt_sys_fstat(rv_t* d, const rv_t* fd, const rv_t* status) {
    HANDLE h = rt_fd_handle(rt_get_bits(fd) & 0xffffffffULL);
    if (!h) { rt_fail(d, 9); return; }
    rt_stat_handle(d, h, (uint8_t*)(uintptr_t)rt_ptr(status));
}
/* newfstatat(dirfd, path, status, flags, path_size) -> 0, the same struct stat as fstat.
   AT_EMPTY_PATH (0x1000) with an empty path stats dirfd itself; AT_SYMLINK_NOFOLLOW (0x100)
   opens a reparse point rather than its target. The path is opened for attributes only. A relative
   path under a real dirfd is resolved as rt_at_path does (EBADF, ENOTDIR). */
static void rt_sys_newfstatat(rv_t* d, const rv_t* dirfd, const rv_t* path, const rv_t* status, const rv_t* flags, const rv_t* size) {
    uint64_t err = 0, f = rt_get_bits(flags);
    uint8_t* st = (uint8_t*)(uintptr_t)rt_ptr(status);
    const char* s = (const char*)(uintptr_t)rt_ptr(path);
    const uint16_t* w;
    DWORD attrs = 0x02000000UL;                                   /* BACKUP_SEMANTICS: directories too */
    HANDLE h;
    if ((f & 0x1000) && (rt_get_bits(size) == 0 || !s[0])) {
        static const uint16_t here[] = {'.', 0};
        int cwd = (uint32_t)rt_get_bits(dirfd) == (uint32_t)-100;   /* AT_FDCWD */
        h = cwd ? CreateFileW(here, 0x80, 7, 0, 3, attrs, 0) : rt_fd_handle(rt_get_bits(dirfd) & 0xffffffffULL);
        if (h == RT_INVALID_HANDLE) { rt_fail(d, rt_errno_of(GetLastError())); return; }
        if (!h) { rt_fail(d, 9); return; }
        rt_stat_handle(d, h, st);
        if (cwd) CloseHandle(h);
        return;
    }
    w = rt_path(path, size, &err);
    if (!w) { rt_fail(d, err); return; }
    w = rt_at_path(dirfd, w, &err);
    if (!w) { rt_fail(d, err); return; }
    if (f & 0x100) attrs |= 0x00200000UL;                         /* OPEN_REPARSE_POINT */
    attrs |= rt_sqos(w);
    h = CreateFileW(w, 0x80 /* FILE_READ_ATTRIBUTES */, 7, 0, 3 /* OPEN_EXISTING */, attrs, 0);
    if (h == RT_INVALID_HANDLE) { rt_fail(d, rt_path_errno(w, GetLastError())); return; }
    rt_stat_handle(d, h, st);
    CloseHandle(h);
}
/* lstat(path, status, path_size) -> 0: newfstatat(AT_FDCWD, path, status, AT_SYMLINK_NOFOLLOW) */
static void rt_sys_lstat(rv_t* d, const rv_t* path, const rv_t* status, const rv_t* size) {
    rv_t at, flags;
    rt_scalar(&at, (uint32_t)-100); rt_scalar(&flags, 0x100);
    rt_sys_newfstatat(d, &at, path, status, &flags, size);
}
/* getdents64(fd, buffer, size) -> bytes of Linux struct linux_dirent64 records (ino @0, off @8,
   reclen @16, type @18, NUL-terminated name @19, each padded to 8 bytes), 0 at the end. Win32 lists
   a directory handle with GetFileInformationByHandleEx (FILE_ID_BOTH_DIR_INFO: attributes @56, name
   bytes @60, file id @96, UTF-16 name @104). The handle's own listing goes on from call to call, and records
   that did not fit wait in the fd's rt_listing: so entries that are removed or renamed meanwhile hide no
   others (std::fs::remove_dir_all lists and removes in turn). lseek to 0 starts again.
   Names become UTF-8; type is DT_DIR 4, DT_REG 8, or DT_UNKNOWN 0 for a reparse point, which std
   then stats without following. EBADF; ENOTDIR for a fd that is not a directory; EINVAL when not
   even one record fits; EILSEQ, once, for a name that is not valid UTF-16. */
static uint64_t rt_list(rt_listing* l, HANDLE h, uint8_t* out, uint64_t cap) {      /* bytes, or -errno */
    uint64_t used = 0, rec;
    for (;;) {
        uint8_t* q;
        uint32_t next, attrs, wbytes;
        uint16_t reclen;
        int n;
        if (!l->loaded) {
            /* FileIdBothDirectoryRestartInfo, then FileIdBothDirectoryInfo */
            if (!GetFileInformationByHandleEx(h, l->started ? 10 : 11, l->buf, sizeof l->buf)) {
                DWORD e = GetLastError();
                if (e == 18 /* NO_MORE_FILES */ || (e == 2 && !l->started)) return used;
                return used ? used : (uint64_t)0 - rt_errno_of(e);
            }
            l->started = l->loaded = 1; l->at = 0;
        }
        q = (uint8_t*)l->buf + l->at;
        memcpy(&next, q, 4); memcpy(&attrs, q + 56, 4); memcpy(&wbytes, q + 60, 4);
        n = WideCharToMultiByte(65001 /* CP_UTF8 */, 0x80 /* WC_ERR_INVALID_CHARS */, (const uint16_t*)(q + 104), (int)(wbytes / 2),
                                (char*)rt_dirname, (int)sizeof rt_dirname - 1, 0, 0);
        rec = n > 0 ? (19 + (uint64_t)n + 1 + 7) & ~7ULL : 0;
        if (n <= 0 && used) return used;                          /* first what is good, then the error */
        if (used + rec > cap) return used ? used : (uint64_t)0 - 22;   /* EINVAL: the buffer holds none */
        if (next) l->at += next; else l->loaded = 0;
        l->given++;
        if (n <= 0) return (uint64_t)0 - 84;                      /* EILSEQ */
        memset(out + used, 0, rec);
        memcpy(out + used, q + 96, 8);
        rt_put64(out + used + 8, l->given);
        reclen = (uint16_t)rec;
        memcpy(out + used + 16, &reclen, 2);
        out[used + 18] = (attrs & 0x400) ? 0 : (attrs & 0x10) ? 4 : 8;
        memcpy(out + used + 19, rt_dirname, (size_t)n);
        used += rec;
    }
}
static void rt_sys_getdents64(rv_t* d, const rv_t* fd, const rv_t* buf, const rv_t* size) {
    uint64_t f = rt_get_bits(fd) & 0xffffffffULL, got;
    HANDLE h = rt_fd_handle(f);
    DWORD info[13];
    if (!h) { rt_fail(d, 9); return; }
    if (GetFileType(h) != 1 || !GetFileInformationByHandle(h, info) || !(info[0] & 0x10)) { rt_fail(d, 20); return; }
    AcquireSRWLockExclusive(&rt_fd_pos_lock[f]);
    if (rt_fd_handle(f) != h) got = (uint64_t)0 - 9;              /* closed meanwhile */
    else {
        if (!rt_fd_dir[f] && (rt_fd_dir[f] = (rt_listing*)HeapAlloc(GetProcessHeap(), 0, sizeof(rt_listing))) != 0) {
            rt_fd_dir[f]->given = 0; rt_fd_dir[f]->started = rt_fd_dir[f]->loaded = 0;
        }
        got = rt_fd_dir[f] ? rt_list(rt_fd_dir[f], h, (uint8_t*)(uintptr_t)rt_ptr(buf), rt_get_bits(size) & 0xffffffffULL) : (uint64_t)0 - 12;
    }
    ReleaseSRWLockExclusive(&rt_fd_pos_lock[f]);
    rt_scalar(d, got);
}
/* Removes the file, link or empty directory at a path; 0 or an errno. What it is, is asked of the handle that
   then removes it, so nothing can take its place in between. As on Linux it goes at once, open or not
   (POSIX_SEMANTICS), and a read-only file goes too: its folder decides. */
static uint64_t rt_remove(const uint16_t* w, int directory) {
    DWORD it[2], how = 0x13 /* DELETE | POSIX_SEMANTICS | IGNORE_READONLY_ATTRIBUTE */, e = 0;
    HANDLE h = CreateFileW(w, 0x00010080UL /* DELETE | FILE_READ_ATTRIBUTES */, 7, 0, 3 /* OPEN_EXISTING */, RT_NOFOLLOW | rt_sqos(w), 0);
    if (h == RT_INVALID_HANDLE) return rt_path_errno(w, GetLastError());
    if (!GetFileInformationByHandleEx(h, 9, it, sizeof it)) {
        it[0] = GetFileAttributesW(w);                            /* a file system without tags */
        if (it[0] == 0xFFFFFFFFUL) { e = GetLastError(); CloseHandle(h); return rt_errno_of(e); }
    }
    if (!directory && rt_ends_in_slash(w) && rt_is_link(h)) { CloseHandle(h); return 20; }     /* `link/` is what it leads to */
    if (directory != ((it[0] & 0x10) && !rt_is_link(h))) { CloseHandle(h); return directory ? 20 : 21; }   /* ENOTDIR, EISDIR */
    if (!SetFileInformationByHandle(h, 21 /* FileDispositionInfoEx */, &how, 4)) e = GetLastError();
    CloseHandle(h);
    if (e == 1 || e == 50 || e == 87)                             /* not NTFS, or an old Windows 10 */
        e = ((it[0] & 0x10) ? RemoveDirectoryW(w) : DeleteFileW(w)) ? 0 : GetLastError();
    return e ? rt_errno_of(e) : 0;
}
/* unlinkat(dirfd, path, flags, path_size) -> 0. AT_REMOVEDIR (0x200) removes a directory;
   otherwise a directory is EISDIR, as on Linux. A link to a directory is no directory there: without
   AT_REMOVEDIR the link goes, and what it leads to stays; with it, ENOTDIR. A path that ends in `.` or
   `..` removes nothing. */
static void rt_sys_unlinkat(rv_t* d, const rv_t* dirfd, const rv_t* path, const rv_t* flags, const rv_t* size) {
    uint64_t err = 0;
    const uint16_t* w = rt_path(path, size, &err);
    int dots = rt_last_dots(w), directory = (rt_get_bits(flags) & 0x200) != 0;
    if (w) w = rt_at_path(dirfd, w, &err);
    if (w) err = dots ? rt_dots_errno(w, !directory ? 21 : dots == 1 ? 22 : 39) : rt_remove(w, directory);
    if (err) { rt_fail(d, err); return; }
    rt_scalar(d, 0);
}
/* AT_FDCWD */
static const uint16_t* rt_cwd_path(const uint16_t* w, uint64_t* err) {
    rv_t at;
    if (!w) return 0;
    rt_scalar(&at, (uint32_t)-100);
    return rt_at_path(&at, w, err);
}
/* mkdir(path, mode, path_size) -> 0. mode (permission bits) has no Win32 counterpart. A missing
   parent is ENOENT and an existing path EEXIST, as on Linux (rt_errno_of). */
static void rt_sys_mkdir(rv_t* d, const rv_t* path, const rv_t* mode, const rv_t* size) {
    uint64_t err = 0;
    const uint16_t* w = rt_path(path, size, &err);
    int dots = rt_last_dots(w);
    (void)mode;
    w = rt_cwd_path(w, &err);
    if (!w) { rt_fail(d, err); return; }
    if (dots) { rt_fail(d, rt_dots_errno(w, 17)); return; }
    if (!CreateDirectoryW(w, 0)) { rt_fail(d, rt_path_errno(w, GetLastError())); return; }
    rt_scalar(d, 0);
}
/* The Win32 path that a call uses for a Linux one, relative to dirfd's directory unless it is absolute or dirfd is
   AT_FDCWD (-100). That directory must be open (else EBADF) and be one (else ENOTDIR, as for a tty).
   Win32 reads some things otherwise than Linux, and then this makes a \\?\ path, which Win32 takes as it is:
     - `link/..` is link's folder to Win32, which only looks at the text. Here each folder before a `..` is
       opened, and `..` is the parent of where it really is; one that is missing is ENOENT.
     - `name.` and `name ` lose their end, and so mean another file.
     - `folder/nul` is a device, as are con, com1 and more on some versions. (A `nul` alone still is.)
     - more than 247 characters are too many.
   A `:` but the drive's is EINVAL: Win32 would write to a hidden stream of the file with the name before it. A
   last `/.` counts as `/`, which asks for a directory; Win32 would drop it.
   Any other path is given to Win32 as it came. A \\.\ or \\?\ path always is. */
/* the length of what no `..` leaves: \\?\X:\, or \\?\UNC\server\share\ */
static DWORD rt_root(const uint16_t* w, DWORD n) {
    DWORD i, left = 2;
    if (n < 8 || w[4] != 'U' || w[5] != 'N' || w[6] != 'C' || w[7] != '\\') {
        for (i = 4; i < n && w[i] != '\\'; i++) {}
        return i < n ? i + 1 : n;
    }
    for (i = 8; i < n; i++) if (w[i] == '\\' && !--left) return i + 1;
    return n;
}
/* rt_wjoin's first n units as an absolute \\?\ path that ends in a backslash; the new length, or 0 */
static DWORD rt_verbatim(DWORD n) {
    uint16_t* w = rt_wjoin;
    DWORD skip, i;
    static const uint16_t unc[] = {'\\', '\\', '?', '\\', 'U', 'N', 'C', '\\'};
    if (n + 10 >= 32767) return 0;
    if (!(n >= 4 && w[0] == '\\' && w[1] == '\\' && (w[2] == '?' || w[2] == '.') && w[3] == '\\')) {
        int share = n >= 2 && w[0] == '\\' && w[1] == '\\';     /* \\server\share or X:\ */
        skip = share ? 6 : 4;
        for (i = n; i-- > 0;) w[i + skip] = w[i];
        memcpy(w, unc, share ? 16 : 8);
        n += skip;
    }
    if (w[n - 1] != '\\') w[n++] = '\\';
    w[n] = 0;
    return n;
}
/* whether a name (n units) is, on some version of Windows, a device in every folder */
static int rt_is_device(const uint16_t* w, DWORD n) {
    static const char names[] = "con prn aux nul com lpt conin$ conout$ ";
    const char* p = names;
    DWORD i, k;
    for (i = 0; i < n && w[i] != '.' && w[i] != ':'; i++) {}
    for (n = i; n && w[n - 1] == ' '; n--) {}
    for (; *p; p += k + 1) {
        for (k = 0; p[k] != ' '; k++) {}
        for (i = 0; i < k && i < n && (w[i] < 128 && w[i] >= 'A' && w[i] <= 'Z' ? w[i] + 32 : w[i]) == p[i]; i++) {}
        if (i < k) continue;
        if (n == k && !(p[0] == 'c' && p[2] == 'm') && p[0] != 'l') return 1;
        if (n == k + 1 && k == 3 && ((p[0] == 'c' && p[2] == 'm') || p[0] == 'l')
            && ((w[3] >= '0' && w[3] <= '9') || w[3] == 0xb9 || w[3] == 0xb2 || w[3] == 0xb3)) return 1;
    }
    return 0;
}
/* rt_wjoin (n units): the real place of the folder that it leads to, in its stead; the length, or 0 */
static DWORD rt_real_folder(uint64_t* err) {
    DWORD info[13], n = 0;
    HANDLE h = CreateFileW(rt_wjoin, 0x80 /* FILE_READ_ATTRIBUTES */, 7, 0, 3 /* OPEN_EXISTING */, 0x02000000UL, 0);
    if (h == RT_INVALID_HANDLE) { *err = rt_path_errno(rt_wjoin, GetLastError()); return 0; }
    if (!GetFileInformationByHandle(h, info)) *err = rt_errno_of(GetLastError());
    else if (!(info[0] & 0x10)) *err = 20;
    else if ((n = GetFinalPathNameByHandleW(h, rt_wjoin, 32767, 0)) == 0) *err = rt_errno_of(GetLastError());
    else if (n >= 32767 || (n = rt_verbatim(n)) == 0) { *err = 36; n = 0; }
    CloseHandle(h);
    return n;
}
static const uint16_t* rt_at_path(const rv_t* dirfd, const uint16_t* w, uint64_t* err) {
    int absolute = RT_SLASH(w[0]) || (w[0] && w[1] == ':'), rewrite = 0, up = 0, real = 0;
    DWORD n, i, k, len = 0, info[13];
    if (RT_SLASH(w[0]) && RT_SLASH(w[1]) && (w[2] == '.' || w[2] == '?') && RT_SLASH(w[3])) return w;
    for (i = 0; w[i]; i = k) {
        while (RT_SLASH(w[i])) i++;
        for (k = i; w[k] && !RT_SLASH(w[k]); k++) {}
        if (k == i || (k - i == 1 && w[i] == '.')) continue;
        if (k - i == 2 && w[i] == '.' && w[i + 1] == '.') up = 1;
        else if (w[k - 1] == '.' || w[k - 1] == ' ' || ((i || w[k]) && rt_is_device(w + i, k - i))) rewrite = 1;
    }
    len = i;
    for (i = 0; i < len; i++) {
        if (w[i] == ':' && !(i == 1 && ((w[0] | 32) >= 'a' && (w[0] | 32) <= 'z') && (len == 2 || RT_SLASH(w[2])))) { *err = 22; return 0; }
    }
    if (len > 1 && w[len - 1] == '.' && RT_SLASH(w[len - 2])) ((uint16_t*)(uintptr_t)w)[--len] = 0;    /* (w is rt_wpath) */
    if (absolute || (uint32_t)rt_get_bits(dirfd) == (uint32_t)-100) {
        static const uint16_t here[] = {'.', 0}, top[] = {'\\', 0};
        uint16_t drive[4];
        const uint16_t* from = here;
        if (!rewrite && !up && len + (absolute ? 0 : GetCurrentDirectoryW(0, 0)) < 240) return w;
        /* where it starts: its own root, the current drive's, or a current directory */
        k = 0;
        if (RT_SLASH(w[0]) && RT_SLASH(w[1])) {                   /* \\server\share */
            for (i = 2, n = 0; w[i] && !(RT_SLASH(w[i]) && ++n == 2); i++) {}
            for (k = 0; k < i; k++) rt_wjoin[k] = RT_SLASH(w[k]) ? '\\' : w[k];
            n = k;
        } else {
            if (RT_SLASH(w[0])) from = top;
            else if (absolute) {
                drive[0] = w[0]; drive[1] = ':'; drive[2] = RT_SLASH(w[2]) ? '\\' : '.'; drive[3] = 0;
                from = drive; k = 2;
            }
            n = GetFullPathNameW(from, 32767, rt_wjoin, 0);
            if (n == 0 || n >= 32767) { *err = n ? 36 : rt_errno_of(GetLastError()); return 0; }
        }
    } else {
        HANDLE h = rt_fd_handle(rt_get_bits(dirfd) & 0xffffffffULL);
        if (!h) { *err = 9; return 0; }
        if (GetFileType(h) != 1 /* FILE_TYPE_DISK */ || !GetFileInformationByHandle(h, info) || !(info[0] & 0x10)) { *err = 20; return 0; }
        {   /* FILE_STANDARD_INFO: two sizes, links, DeletePending @20. One that was removed has no names in it */
            uint64_t it[3];
            if (GetFileInformationByHandleEx(h, 1, it, sizeof it) && ((uint8_t*)it)[20]) { *err = 2; return 0; }
        }
        n = GetFinalPathNameByHandleW(h, rt_wjoin, 32767, 0 /* NORMALIZED, DOS volume name */);
        if (n == 0) { *err = rt_errno_of(GetLastError()); return 0; }
        if (n >= 32767) { *err = 36; return 0; }
        k = 0; real = 1;
    }
    n = rt_verbatim(n);
    if (!n) { *err = 36; return 0; }
    for (i = k; w[i]; i = k) {
        while (RT_SLASH(w[i])) i++;
        for (k = i; w[k] && !RT_SLASH(w[k]); k++) {}
        if (k == i || (k - i == 1 && w[i] == '.')) continue;
        if (k - i == 2 && w[i] == '.' && w[i + 1] == '.') {
            DWORD root;
            if (!real && (n = rt_real_folder(err)) == 0) return 0;
            real = 1;                                             /* and so are the folders above it */
            root = rt_root(rt_wjoin, n);
            if (n > root) for (n--; n > root && rt_wjoin[n - 1] != '\\'; n--) {}
            rt_wjoin[n] = 0;
            continue;
        }
        if (n + (k - i) + 2 >= 32767) { *err = 36; return 0; }
        memcpy(rt_wjoin + n, w + i, 2 * (size_t)(k - i));
        n += k - i;
        rt_wjoin[n++] = '\\'; rt_wjoin[n] = 0;
        real = 0;
    }
    /* the end: a backslash stays after a root, and where one was written, which asks for a directory */
    if (n > rt_root(rt_wjoin, n) && !RT_SLASH(w[len - 1])) rt_wjoin[--n] = 0;
    return rt_wjoin;
}
/* mkdirat(dirfd, path, mode, path_size) -> 0: mkdir, with a relative path resolved under dirfd as
   rt_at_path does. mode (permission bits) has no Win32 counterpart. */
static void rt_sys_mkdirat(rv_t* d, const rv_t* dirfd, const rv_t* path, const rv_t* mode, const rv_t* size) {
    uint64_t err = 0;
    const uint16_t* w = rt_path(path, size, &err);
    int dots = rt_last_dots(w);
    (void)mode;
    if (!w) { rt_fail(d, err); return; }
    w = rt_at_path(dirfd, w, &err);
    if (!w) { rt_fail(d, err); return; }
    if (dots) { rt_fail(d, rt_dots_errno(w, 17)); return; }
    if (!CreateDirectoryW(w, 0)) { rt_fail(d, rt_path_errno(w, GetLastError())); return; }
    rt_scalar(d, 0);
}
/* rmdir(path, path_size) -> 0: unlinkat(AT_FDCWD, path, AT_REMOVEDIR) without a dirfd */
static void rt_sys_rmdir(rv_t* d, const rv_t* path, const rv_t* size) {
    uint64_t err = 0;
    const uint16_t* w = rt_path(path, size, &err);
    int dots = rt_last_dots(w);
    w = rt_cwd_path(w, &err);
    if (w) err = dots ? rt_dots_errno(w, dots == 1 ? 22 : 39) : rt_remove(w, 1);
    if (err) { rt_fail(d, err); return; }
    rt_scalar(d, 0);
}
/* getcwd(buffer, size) -> the length including the NUL, or -ERANGE (34) if it does not fit, as on
   Linux. The path is the native Windows form (X:\dir) in UTF-8, so it round-trips through rt_path;
   std's unix Path::is_absolute does not accept that form, so env::current_dir answers NotFound
   (docs/upstream/syscalls-runtime.md, open question "Paths"). A directory name that is not valid
   UTF-16 (an unpaired surrogate) cannot be given in UTF-8 and is EIO. */
static void rt_sys_getcwd(rv_t* d, const rv_t* buf, const rv_t* size) {
    char* out = (char*)(uintptr_t)rt_ptr(buf);
    uint64_t n = rt_get_bits(size);
    DWORD w = GetCurrentDirectoryW(32768, rt_wcwd);
    int bytes;
    if (w == 0) { rt_fail(d, rt_errno_of(GetLastError())); return; }
    if (w >= 32768) { rt_fail(d, 36); return; }                        /* ENAMETOOLONG */
    bytes = WideCharToMultiByte(65001 /* CP_UTF8 */, 0x80 /* WC_ERR_INVALID_CHARS */, rt_wcwd, (int)w, 0, 0, 0, 0);
    if (bytes <= 0) { rt_fail(d, 5); return; }                         /* EIO */
    if ((uint64_t)bytes + 1 > n) { rt_fail(d, 34); return; }           /* ERANGE */
    WideCharToMultiByte(65001, 0x80, rt_wcwd, (int)w, out, bytes, 0, 0);
    out[bytes] = 0;
    rt_scalar(d, (uint64_t)bytes + 1);
}
/* pread64(fd, buffer, size, offset) and pwrite64(fd, bytes, size, offset) -> bytes moved, at an
   offset of their own and without moving the descriptor's: a synchronous Win32 handle takes the
   offset from an OVERLAPPED but then moves its file pointer, so that is put back, under a lock per
   descriptor (a plain read, write or lseek of the same descriptor on another thread at that moment
   could still see it moved). A negative offset is EINVAL and a pipe or console ESPIPE. */
__declspec(dllimport) BOOL __stdcall MoveFileExW(const uint16_t* from, const uint16_t* to, DWORD flags);
__declspec(dllimport) BOOL __stdcall QueryPerformanceCounter(int64_t* t);
__declspec(dllimport) BOOL __stdcall QueryPerformanceFrequency(int64_t* f);
__declspec(dllimport) void __stdcall GetSystemTimePreciseAsFileTime(uint64_t* t);
__declspec(dllimport) void __stdcall Sleep(DWORD ms);
__declspec(dllimport) HANDLE __stdcall GetCurrentProcess(void);
__declspec(dllimport) BOOL __stdcall GetProcessAffinityMask(HANDLE p, uint64_t* own, uint64_t* all);
static void rt_at_offset(rv_t* d, const rv_t* fd, const rv_t* buf, const rv_t* size, const rv_t* off, int writing) {
    uint64_t f = rt_get_bits(fd) & 0xffffffffULL, n = rt_get_bits(size), o = rt_get_bits(off);
    HANDLE h = rt_fd_handle(f);
    struct { uint64_t internal, high, offset; HANDLE event; } at;
    void* p = (void*)(uintptr_t)rt_ptr(buf);
    int64_t pos = 0;
    DWORD done = 0, e = 0;
    if (!h) { rt_fail(d, 9); return; }
    if ((int64_t)o < 0) { rt_fail(d, 22); return; }
    if (GetFileType(h) != 1 /* FILE_TYPE_DISK */) { rt_fail(d, 29); return; }
    if (n > 0x7fffffffULL) n = 0x7fffffffULL;
    if (!n) { rt_scalar(d, 0); return; }
    memset(&at, 0, sizeof at);
    at.offset = o;
    AcquireSRWLockExclusive(&rt_fd_pos_lock[f]);
    SetFilePointerEx(h, 0, &pos, 1 /* FILE_CURRENT */);
    if (!(writing ? WriteFile(h, p, (DWORD)n, &done, &at) : ReadFile(h, p, (DWORD)n, &done, &at))) e = GetLastError();
    SetFilePointerEx(h, pos, 0, 0 /* FILE_BEGIN */);
    ReleaseSRWLockExclusive(&rt_fd_pos_lock[f]);
    if (e && !(e == 38 /* HANDLE_EOF */ && !writing)) { rt_fail(d, e == 5 ? 9 : rt_errno_of(e)); return; }
    rt_scalar(d, done);
}
static void rt_sys_pread64(rv_t* d, const rv_t* fd, const rv_t* buf, const rv_t* size, const rv_t* off) { rt_at_offset(d, fd, buf, size, off, 0); }
static void rt_sys_pwrite64(rv_t* d, const rv_t* fd, const rv_t* bytes, const rv_t* size, const rv_t* off) { rt_at_offset(d, fd, bytes, size, off, 1); }
/* renameat2(olddirfd, old, newdirfd, new, flags, old_size, new_size) -> 0. An existing file is
   replaced, as is an empty directory by a directory, in one step by the file system (FileRenameInfoEx):
   nothing is removed before the rename is certain. A name onto itself stays, and may change its case.
   A file onto a directory is EISDIR, a directory onto a file ENOTDIR, a directory into itself EINVAL. A
   link is renamed itself. `name/` is for a directory only (else ENOTDIR), and `.` and `..` are EBUSY. RENAME_NOREPLACE 1 is EEXIST for an existing name; the other flags have no Win32
   counterpart and are EINVAL. */
static uint64_t rt_rename(const uint16_t* from, const uint16_t* w, int keep) {
    DWORD a[13], b[13], e = 0;
    int there, folder;
    uint64_t n = 0, no = 0;
    uint16_t* full;
    uint8_t* info;
    HANDLE t, h = CreateFileW(from, 0x00010080UL /* DELETE | FILE_READ_ATTRIBUTES */, 7, 0, 3 /* OPEN_EXISTING */, RT_NOFOLLOW | rt_sqos(from), 0);
    if (h == RT_INVALID_HANDLE) return rt_path_errno(from, GetLastError());
    if (!GetFileInformationByHandle(h, a)) { e = GetLastError(); CloseHandle(h); return rt_errno_of(e); }
    folder = (a[0] & 0x10) && !rt_is_link(h);
    t = CreateFileW(w, 0x80, 7, 0, 3, RT_NOFOLLOW | rt_sqos(w), 0);
    there = t != RT_INVALID_HANDLE;
    if (!folder && !(there && keep) && (rt_ends_in_slash(from) || rt_ends_in_slash(w))) {
        if (there) CloseHandle(t);
        CloseHandle(h);
        return 20;
    }
    if (there) {
        int onto = GetFileInformationByHandle(t, b) && (b[0] & 0x10) && !rt_is_link(t);
        CloseHandle(t);
        if (keep) no = 17;
        else if (a[7] == b[7] && a[11] == b[11] && a[12] == b[12]) {
            /* two names of one file: Linux leaves both */
            if (a[10] > 1 && CompareStringOrdinal(from, -1, w, -1, 1) != 2 /* CSTR_EQUAL */) { CloseHandle(h); return 0; }
        } else if (onto != folder) no = onto ? 21 : 20;
    }
    if (no) { CloseHandle(h); return no; }
    /* FILE_RENAME_INFO: flags @0, a folder's handle @8, the name's bytes @16, the name @20 */
    info = (uint8_t*)HeapAlloc(GetProcessHeap(), 8 /* ZERO_MEMORY */, 20 + 2 * 32768);
    if (!info) { CloseHandle(h); return 12; }
    full = (uint16_t*)(info + 20);
    if (RT_SLASH(w[0]) && RT_SLASH(w[1])) { for (; w[n]; n++) full[n] = w[n]; }
    else n = GetFullPathNameW(w, 32767, full, 0);
    if (n == 0 || n >= 32767) no = 36;
    else {
        DWORD flags = (keep ? 0 : 1 /* REPLACE_IF_EXISTS */) | 2 /* POSIX_SEMANTICS */ | 0x40 /* IGNORE_READONLY_ATTRIBUTE */, bytes = (DWORD)(2 * n);
        while (n > 3 && full[n - 1] == '\\' && full[n - 2] != ':') { full[--n] = 0; bytes -= 2; }
        memcpy(info, &flags, 4); memcpy(info + 16, &bytes, 4);
        if (!SetFileInformationByHandle(h, 22 /* FileRenameInfoEx */, info, 20 + bytes + 2)) e = GetLastError();
    }
    CloseHandle(h);
    if (e == 1 || e == 50 || e == 87) {
        /* a directory into itself; or not NTFS, or an old Windows 10. An empty directory is not replaced then. */
        e = MoveFileExW(from, w, keep ? 0 : 1 /* REPLACE_EXISTING */) ? 0 : folder ? 87 : GetLastError();
        if (e == 87) no = 22;
    }
    if (e == 3 && !no) no = rt_path_errno(w, e);
    HeapFree(GetProcessHeap(), 0, info);
    return no ? no : e ? rt_errno_of(e) : 0;
}
static void rt_sys_renameat2(rv_t* d, const rv_t* olddir, const rv_t* old, const rv_t* newdir, const rv_t* to, const rv_t* flags,
                             const rv_t* old_size, const rv_t* new_size) {
    uint64_t err = 0, n = 0;
    uint32_t f = (uint32_t)rt_get_bits(flags);
    const uint16_t* w;
    uint16_t* from;
    int dots;
    if (f > 1) { rt_fail(d, 22); return; }
    w = rt_path(old, old_size, &err);
    dots = rt_last_dots(w);
    if (w) w = rt_at_path(olddir, w, &err);
    if (!w) { rt_fail(d, err); return; }
    if (dots) { rt_fail(d, rt_dots_errno(w, 16)); return; }
    while (w[n]) n++;
    from = (uint16_t*)HeapAlloc(GetProcessHeap(), 0, 2 * (n + 1));   /* the path buffers are used again */
    if (!from) { rt_fail(d, 12); return; }
    memcpy(from, w, 2 * (n + 1));
    w = rt_path(to, new_size, &err);
    dots = rt_last_dots(w);
    if (w) w = rt_at_path(newdir, w, &err);
    if (w) err = dots ? rt_dots_errno(w, f ? 17 : 16) : rt_rename(from, w, (int)f);
    HeapFree(GetProcessHeap(), 0, from);
    if (err) { rt_fail(d, err); return; }
    rt_scalar(d, 0);
}
/* clock_gettime(clock, time) -> 0: (seconds, nanoseconds), CLOCK_REALTIME 0 or CLOCK_MONOTONIC 1 */
static void rt_sys_clock_gettime(rv_t* d, const rv_t* clock, const rv_t* time) {
    uint8_t* p = (uint8_t*)(uintptr_t)rt_ptr(time);
    uint32_t c = (uint32_t)rt_get_bits(clock);
    if (c == 0) {
        uint64_t t;
        GetSystemTimePreciseAsFileTime(&t);
        t -= 116444736000000000ULL;
        rt_put64(p, t / 10000000ULL); rt_put64(p + 8, t % 10000000ULL * 100);
    } else if (c == 1) {
        int64_t t, f;
        QueryPerformanceCounter(&t); QueryPerformanceFrequency(&f);
        rt_put64(p, (uint64_t)(t / f)); rt_put64(p + 8, (uint64_t)(t % f) * 1000000000ULL / (uint64_t)f);
    } else { rt_fail(d, 22); return; }
    rt_scalar(d, 0);
}
/* nanosleep(asked, left) -> 0: whole milliseconds, rounded up; nothing interrupts it */
static void rt_sys_nanosleep(rv_t* d, const rv_t* asked, const rv_t* left) {
    const uint8_t* p = (const uint8_t*)(uintptr_t)rt_ptr(asked);
    uint64_t s, n, ms;
    (void)left;
    if (!p) { rt_fail(d, 14); return; }
    memcpy(&s, p, 8); memcpy(&n, p + 8, 8);
    if ((int64_t)s < 0 || n >= 1000000000ULL) { rt_fail(d, 22); return; }
    for (; s > 1000000; s -= 1000000) Sleep(1000000000);
    ms = s * 1000 + (n + 999999) / 1000000;
    Sleep((DWORD)ms);
    rt_scalar(d, 0);
}
/* sched_getaffinity(0, size, mask) -> the bytes written: the processors of this process's group */
static void rt_sys_sched_getaffinity(rv_t* d, const rv_t* pid, const rv_t* size, const rv_t* mask) {
    uint64_t own = 0, all = 0;
    if ((uint32_t)rt_get_bits(pid) != 0) { rt_fail(d, 3); return; }
    if ((uint32_t)rt_get_bits(size) < 8) { rt_fail(d, 22); return; }
    if (!GetProcessAffinityMask(GetCurrentProcess(), &own, &all) || !own) { rt_fail(d, 38); return; }
    rt_put64((uint8_t*)(uintptr_t)rt_ptr(mask), own);
    rt_scalar(d, 8);
}
/* exit_group(status: u8) */
static void rt_sys_exit_group(rv_t* d, const rv_t* status) {
    (void)d;
    ExitProcess((unsigned int)(rt_get_bits(status) & 0xff));
}

static void rt_repeat(rv_t* d, const rv_t* v, uint32_t esize, uint64_t count, char cls) {
    uint64_t i;
    uint8_t one[8];
    const uint8_t* src = v->b;
    if (esize * count > RT_VAL_BYTES) { rt_puts("rattle-win: repeated array larger than an inline value\n"); ExitProcess(101); }
    if (cls == 'A') src = rt_bytes(v);
    else if (cls == 'p') { uint64_t a = v->addr ? v->addr : rt_get_bits(v); memcpy(one, &a, 8); src = one; }
    memset(d, 0, sizeof *d);
    for (i = 0; i < count; i++) memcpy(d->b + i * esize, src, esize);
    d->addr = (uint64_t)(uintptr_t)d->b;
    d->nfields = 1; d->foff[0] = 0; d->fsize[0] = (uint16_t)(esize * count);
}

/* Repeat into an array larger than an inline value: written into the destination local's own
   buffer. The element may itself be a big value held by reference into that buffer, so it is
   moved into slot 0 first and the other slots copy slot 0. */
static void rt_repeat_big(rv_t* d, const rv_t* v, uint32_t esize, uint64_t count, char cls, void* buf) {
    uint64_t i;
    uint8_t one[8];
    uint8_t* out = (uint8_t*)buf;
    const uint8_t* src = v->b;
    if (cls == 'A') src = rt_bytes(v);
    else if (cls == 'p') { uint64_t a = v->addr ? v->addr : rt_get_bits(v); memcpy(one, &a, 8); src = one; }
    if (count) {
        rt_memmove(out, src, esize);
        for (i = 1; i < count; i++) memcpy(out + i * esize, out, esize);
    }
    memset(d, 0, sizeof *d);
    d->indirect = 1; d->addr = (uint64_t)(uintptr_t)buf;
}

static void rt_finish(const rv_t* v) { rt_main_result = rt_get_bits(v) & 0xff; }

/* ---- M4C: process inputs (docs/upstream/syscalls-runtime.md §4) ----
   std::env reads the static _input_bounds (ItemId 2001, mir2c's StaticPointer(2001)) as six
   pointers: [0] ARGUMENTS, the first byte of argv[0]'s string; [1] VARIABLES, the first byte of
   envp[0]'s string (the end of the argument strings); [2] PAST_STRINGS; [3] ARGV, &argv[0];
   [4] ENVP = ARGV + 8*(argc+1); [5] PAST_POINTERS. The strings are contiguous, each followed by
   exactly one NUL, in pointer order; the pointers are argv[0..argc], NULL, envp[0..envc], NULL,
   one run of words. As upstream's hosted runtime copies them into a fresh mapping, so does this,
   from GetCommandLineW (split by the MSVC C runtime's rules) and GetEnvironmentStringsW (without
   the "=C:=C:\..." entries), as UTF-8, and then makes the mapping read-only.
   A Windows command line has at most 32767 characters, where Linux allows 2 MB, and some steps of
   the compiler need more. So if RATTLE_WIN_ARGS is set, it names a file of further arguments, which
   follow those of the command line: UTF-8 without NULs, each argument followed by one line feed.
   The program does not see that variable. A file that cannot be used ends the program with 104. */
__declspec(dllimport) BOOL __stdcall VirtualProtect(void* addr, uint64_t size, DWORD protect, DWORD* old);
__declspec(dllimport) BOOL __stdcall GetFileSizeEx(HANDLE h, int64_t* size);
static uint64_t rt_input_bounds[6];
static uint64_t rt_wlen(const uint16_t* s) { uint64_t n = 0; while (s[n]) n++; return n; }
/* the command line's arguments into out, each NUL-terminated; returns the count. out needs room
   for 2 * (length + 1) units. argv[0] (the program): quotes toggle and are dropped, no escapes,
   ends at an unquoted space or tab. Then: 2n backslashes and a quote give n backslashes and
   toggle quoting; 2n+1 backslashes and a quote give n backslashes and a literal quote; two quotes
   inside quotes give one quote; other backslashes are literal; unquoted spaces and tabs split. */
static uint64_t rt_split_command_line(const uint16_t* p, uint16_t* out) {
    uint64_t argc = 1, k = 0;
    int quoted = 0;
    for (; *p && (quoted || (*p != ' ' && *p != '\t')); p++) {
        if (*p == '"') quoted = !quoted;
        else out[k++] = *p;
    }
    out[k++] = 0;
    quoted = 0;
    for (;;) {
        while (*p == ' ' || *p == '\t') p++;
        if (!*p) break;
        argc++;
        for (;;) {
            uint64_t slashes = 0;
            int copy = 1;
            while (*p == '\\') { p++; slashes++; }
            if (*p == '"') {
                if (slashes % 2 == 0) {
                    if (quoted && p[1] == '"') p++;
                    else { copy = 0; quoted = !quoted; }
                }
                slashes /= 2;
            }
            while (slashes--) out[k++] = '\\';
            if (!*p || (!quoted && (*p == ' ' || *p == '\t'))) break;
            if (copy) out[k++] = *p;
            p++;
        }
        out[k++] = 0;
    }
    return argc;
}
static uint64_t rt_utf8_len(const uint16_t* w, uint64_t n) {
    return n ? (uint64_t)WideCharToMultiByte(65001, 0, w, (int)n, 0, 0, 0, 0) : 0;
}
/* w after "RATTLE_WIN_ARGS=", or 0 if w is another variable */
static const uint16_t* rt_args_variable(const uint16_t* w) {
    const char* name = "RATTLE_WIN_ARGS=";
    for (; *name; name++, w++) if (*w != (uint16_t)*name) return 0;
    return w;
}
/* the bytes of the file of further arguments; *size gets how many */
static uint8_t* rt_read_args(const uint16_t* path, uint64_t* size) {
    HANDLE h = CreateFileW(path, 0x80000000u /* GENERIC_READ */, 1 /* SHARE_READ */, 0, 3 /* OPEN_EXISTING */, 0x80, 0);
    int64_t len = 0;
    uint64_t i;
    uint8_t* b = 0;
    DWORD got = 0;
    int ok = h != (HANDLE)(intptr_t)-1 && GetFileSizeEx(h, &len) && len < 0x40000000;
    if (ok) b = (uint8_t*)VirtualAlloc(0, (uint64_t)len + 1, 0x3000, 0x04);
    ok = ok && b && ReadFile(h, b, (DWORD)len, &got, 0) && got == (DWORD)len && (!len || b[len - 1] == '\n');
    for (i = 0; ok && i < (uint64_t)len; i++) ok = b[i] != 0;
    if (!ok) { rt_puts("rattle-win: cannot use the file that RATTLE_WIN_ARGS names\n"); ExitProcess(104); }
    CloseHandle(h);
    *size = (uint64_t)len;
    return b;
}
static void rt_build_inputs(void) {
    const uint16_t* cmd = GetCommandLineW();
    uint16_t* env = GetEnvironmentStringsW();
    uint64_t clen = rt_wlen(cmd), argc, envc = 0, bytes = 0, i, n, at, words;
    uint16_t* args = (uint16_t*)VirtualAlloc(0, 4 * (clen + 1) + 8, 0x3000, 0x04);
    const uint16_t* w;
    uint8_t *block, *more = 0;
    uint64_t* ptrs;
    uint64_t given, size = 0;
    DWORD old;
    if (!args) { rt_puts("rattle-win: out of memory\n"); ExitProcess(104); }
    argc = given = rt_split_command_line(cmd, args);
    for (i = 0, w = args; i < argc; i++, w += n + 1) { n = rt_wlen(w); bytes += rt_utf8_len(w, n) + 1; }
    for (w = env; w && *w; w += n + 1) {
        n = rt_wlen(w);
        if (rt_args_variable(w)) more = rt_read_args(rt_args_variable(w), &size);
        else if (*w != '=') { envc++; bytes += rt_utf8_len(w, n) + 1; }
    }
    for (i = 0; i < size; i++) argc += more[i] == '\n';
    bytes += size;
    words = argc + 1 + envc + 1;
    block = (uint8_t*)VirtualAlloc(0, rt_up(bytes, 8) + 8 * words, 0x3000, 0x04);
    if (!block) { rt_puts("rattle-win: out of memory\n"); ExitProcess(104); }
    ptrs = (uint64_t*)(block + rt_up(bytes, 8));
    at = 0;
    for (i = 0, w = args; i < given; i++, w += n + 1) {
        n = rt_wlen(w);
        ptrs[i] = (uint64_t)(uintptr_t)(block + at);
        if (n) at += (uint64_t)WideCharToMultiByte(65001, 0, w, (int)n, (char*)block + at, (int)(bytes - at), 0, 0);
        block[at++] = 0;
    }
    for (n = 0; i < argc; i++) {
        ptrs[i] = (uint64_t)(uintptr_t)(block + at);
        for (; more[n] != '\n'; n++) block[at++] = more[n];
        block[at++] = 0;
        n++;
    }
    ptrs[argc] = 0;
    rt_input_bounds[1] = (uint64_t)(uintptr_t)(block + at);           /* VARIABLES */
    for (i = 0, w = env; w && *w; w += n + 1) {
        n = rt_wlen(w);
        if (*w == '=' || rt_args_variable(w)) continue;
        ptrs[argc + 1 + i++] = (uint64_t)(uintptr_t)(block + at);
        at += (uint64_t)WideCharToMultiByte(65001, 0, w, (int)n, (char*)block + at, (int)(bytes - at), 0, 0);
        block[at++] = 0;
    }
    ptrs[argc + 1 + envc] = 0;
    rt_input_bounds[0] = (uint64_t)(uintptr_t)block;                   /* ARGUMENTS */
    rt_input_bounds[2] = (uint64_t)(uintptr_t)(block + at);           /* PAST_STRINGS */
    rt_input_bounds[3] = (uint64_t)(uintptr_t)ptrs;                   /* ARGV */
    rt_input_bounds[4] = (uint64_t)(uintptr_t)(ptrs + argc + 1);      /* ENVP */
    rt_input_bounds[5] = (uint64_t)(uintptr_t)(ptrs + words);         /* PAST_POINTERS */
    VirtualProtect(block, rt_up(bytes, 8) + 8 * words, 0x02 /* PAGE_READONLY */, &old);
    VirtualFree(args, 0, 0x8000);
    if (more) VirtualFree(more, 0, 0x8000);
    if (env) FreeEnvironmentStringsW(env);
}

void rattle_user_main(void);
#ifndef RATTLE_WIN_CRT
void rattle_start(void) {
    rt_thread_init();
    rt_build_inputs();
    rattle_user_main();
    ExitProcess((unsigned int)rt_main_result);
}
#endif
#endif
