/* rattle_fast.h - what the C of tools/cgen.py (the Stage-1 backend) is compiled against.
 * Every translation unit includes it; the state and the rare operations live once, in
 * rattle_fast_rt.c (x_ functions, over the rv_t routines of rattle_win_rt.h). Linked with the
 * static C runtime (/MT): memcpy, memmove, memset and memcmp are the CRT's. */
#ifndef RATTLE_FAST_H
#define RATTLE_FAST_H
#include <stdint.h>
#include <string.h>
#include <intrin.h>
/* generated code: unused labels and locals, truncating conversions, constant conditions,
   code after a noreturn call, reads of locals the MIR leaves uninitialized on some path */
#pragma fp_contract (off)      /* a * b + c rounds twice, whatever /arch says: only MulAdd is fused */
#pragma warning(disable: 4101 4102 4189 4244 4245 4267 4310 4333 4390 4505 4552 4553 4554 4700 4701 4702 4703 4715 4716 4717 4723 4724 4756)

typedef struct { uint64_t lo, hi; } w16;
typedef struct { uint8_t b[16]; } B16;

enum { OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_REM, OP_AND, OP_OR, OP_XOR, OP_SHL, OP_SHR, OP_EQ, OP_NE, OP_LT, OP_LE, OP_GT, OP_GE, OP_MIN, OP_MAX, OP_ROTL, OP_ROTR, OP_COPYSIGN };
enum { OPU_NEG, OPU_CLZ, OPU_CTZ, OPU_POPCNT, OPU_BSWAP, OPU_BITREV, OPU_ABS };

extern const w16 rt_w0;
extern const uint8_t rt_zero[65536];
extern uint64_t rt_inputs[6];
extern uint64_t rt_result;
extern uint32_t rt_isa;        /* rattle_isa.h, set before the program starts */
__declspec(noreturn) void rt_die(const char* what);
__declspec(noreturn) void rt_exit(uint64_t code);
void rt_print(uint64_t p, uint64_t n);

w16 x_binary128(int op, int mode, int sg, w16 a, w16 b, uint32_t bbits, int bsg);
w16 x_unary128(int op, int sg, w16 a);
uint8_t x_overflowing128(int op, int sg, w16 a, w16 b, w16* r);
uint64_t x_fbinary(int op, int wide, uint64_t a, uint64_t b);
uint64_t x_funary(int op, int wide, uint64_t a);
uint64_t x_ftowhole(int wide, int rounding, uint64_t a);
uint64_t x_fma(int wide, uint64_t a, uint64_t b, uint64_t c);
uint64_t x_f2f(int from_wide, int to_wide, uint64_t a);
uint64_t x_i2f(uint32_t bits, int sg, int wide, w16 a);
uint64_t x_f2i_sat(int wide, uint32_t bits, int sg, uint64_t a);
enum { OPF_NEG, OPF_ABS, OPF_ISNAN, OPF_SQRT };
uint64_t x_nosys(const char* name);
uint64_t x_sys_report(uint64_t, uint64_t);
uint64_t x_sys_exit_group(uint64_t);
uint64_t x_sys_write(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_openat(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_read(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_close(uint64_t);
uint64_t x_sys_fstat(uint64_t, uint64_t);
uint64_t x_sys_unlinkat(uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_newfstatat(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_mkdir(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_rmdir(uint64_t, uint64_t);
uint64_t x_sys_mkdirat(uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_getcwd(uint64_t, uint64_t);
uint64_t x_sys_getdents64(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_lstat(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_lseek(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_ftruncate(uint64_t, uint64_t);
uint64_t x_sys_getrandom(uint64_t, uint64_t, uint64_t);
uint64_t x_sys_pread64(uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_pwrite64(uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_renameat2(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
uint64_t x_sys_clock_gettime(uint64_t, uint64_t);
uint64_t x_sys_nanosleep(uint64_t, uint64_t);
uint64_t x_sys_sched_getaffinity(uint64_t, uint64_t, uint64_t);
uint64_t x_map(uint64_t size);
void x_unmap(uint64_t p, uint64_t size);
uint64_t x_remap(uint64_t p, uint64_t size, uint64_t new_size);
void x_wait(uint64_t word, uint32_t expected, int timed, uint64_t ns);
void x_wake(uint64_t word);
uint8_t x_spawn(uint64_t entry, uint64_t arg, uint64_t stack);

static __forceinline w16 x_wide(uint64_t x) { w16 r; r.lo = x; r.hi = 0; return r; }
static __forceinline w16 x_swide(int64_t x) { w16 r; r.lo = (uint64_t)x; r.hi = x < 0 ? ~0ULL : 0; return r; }

static __forceinline uint64_t rt_table_id(uint64_t p) {
    if (!p) rt_die("null table pointer");
    return *(const uint64_t*)(uintptr_t)p;
}
static __forceinline uint64_t rt_msk(int bits) { return ~0ULL >> (64 - bits); }
static __forceinline int64_t rt_sx(int bits, uint64_t x) { return (int64_t)(x << (64 - bits)) >> (64 - bits); }

/* is x * y inexact in an integer of `bits` bits? */
static __forceinline int rt_mulbad(int bits, int sg, uint64_t x, uint64_t y) {
    if (bits < 64) {
        if (sg) { int64_t p = rt_sx(bits, x) * rt_sx(bits, y); return p != rt_sx(bits, (uint64_t)p); }
        return (x * y) >> bits != 0;
    }
    if (sg) { int64_t hi, lo = _mul128((int64_t)x, (int64_t)y, &hi); return hi != lo >> 63; }
    return __umulh(x, y) != 0;
}
static __forceinline uint64_t rt_div(int bits, int sg, int mode, uint64_t x, uint64_t y) {
    if (!y) rt_die("divide by zero");
    if (!sg) return x / y;
    if (y == rt_msk(bits) && x == 1ULL << (bits - 1)) { if (!mode) rt_die("divide overflow"); return mode == 2 ? rt_msk(bits) >> 1 : x; }
    return (uint64_t)(rt_sx(bits, x) / rt_sx(bits, y));
}
static __forceinline uint64_t rt_rem(int bits, int sg, int mode, uint64_t x, uint64_t y) {
    if (!y) rt_die("divide by zero");
    if (!sg) return x % y;
    if (y == rt_msk(bits) && x == 1ULL << (bits - 1)) { if (!mode) rt_die("divide overflow"); return 0; }
    return (uint64_t)(rt_sx(bits, x) % rt_sx(bits, y));
}
/* Saturating Add, Sub and Mul: the exact result clamped to the type */
static __inline uint64_t rt_sat(int op, int bits, int sg, uint64_t x, uint64_t y) {
    uint64_t m = rt_msk(bits), s = 1ULL << (bits - 1);
    uint64_t r = (op == OP_ADD ? x + y : op == OP_SUB ? x - y : x * y) & m;
    int bad = op == OP_MUL ? rt_mulbad(bits, sg, x, y)
            : sg ? (((op == OP_ADD ? (x ^ r) & (y ^ r) : (x ^ y) & (x ^ r)) & s) != 0) : op == OP_ADD ? r < x : x < y;
    if (!bad) return r;
    if (!sg) return op == OP_SUB ? 0 : m;
    return (op == OP_MUL ? ((x ^ y) & s) : (x & s)) ? s : s - 1;
}
static __forceinline uint64_t rt_rotl(int bits, uint64_t x, uint32_t n) {
    n &= (uint32_t)bits - 1;
    return bits == 64 ? _rotl64(x, (int)n) : bits == 32 ? _rotl((uint32_t)x, (int)n) : n ? (x << n) | (x >> (bits - n)) : x;
}
static __forceinline uint64_t rt_rotr(int bits, uint64_t x, uint32_t n) {
    n &= (uint32_t)bits - 1;
    return bits == 64 ? _rotr64(x, (int)n) : bits == 32 ? _rotr((uint32_t)x, (int)n) : n ? (x >> n) | (x << (bits - n)) : x;
}
/* POPCNT is no part of the x64 baseline: a --portable program asks first */
static __forceinline uint64_t rt_popcount(uint64_t x) {
#ifndef RATTLE_NATIVE
    if (!(rt_isa & 2 /* ISA_POPCNT */)) {
        x -= x >> 1 & 0x5555555555555555ULL;
        x = (x & 0x3333333333333333ULL) + (x >> 2 & 0x3333333333333333ULL);
        return ((x + (x >> 4)) & 0x0f0f0f0f0f0f0f0fULL) * 0x0101010101010101ULL >> 56;
    }
#endif
    return __popcnt64(x);
}
static __forceinline uint64_t rt_unary(int op, int bits, int sg, uint64_t x) {
    unsigned long i;
    uint64_t r = 0; int k;
    switch (op) {
    case OPU_NEG: if (sg ? x == 1ULL << (bits - 1) : x != 0) rt_die("neg overflow"); return 0 - x;
    case OPU_CLZ: return _BitScanReverse64(&i, x) ? (uint64_t)(bits - 1) - i : (uint64_t)bits;
    case OPU_CTZ: return _BitScanForward64(&i, x) ? i : (uint64_t)bits;
    case OPU_POPCNT: return rt_popcount(x);
    case OPU_BSWAP: return bits == 8 ? x : _byteswap_uint64(x) >> (64 - bits);
    case OPU_BITREV: for (k = 0; k < bits; k++) r |= ((x >> k) & 1) << (bits - 1 - k); return r;
    default: return (x >> (bits - 1)) & 1 ? 0 - x : x;   /* Abs(Wrapping) */
    }
}
/* a * b + c + d as the low half, the high half in *hi: at most 2^128 - 1 */
static __forceinline uint64_t rt_widemul(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t* hi) {
    uint64_t h, lo = _umul128(a, b, &h);
    lo += c; h += lo < c;
    lo += d; h += lo < d;
    *hi = h;
    return lo;
}

/* Statement::Bulk */
static __forceinline void rt_move(uint64_t d, uint64_t s, uint64_t n) { if (n) memmove((void*)(uintptr_t)d, (const void*)(uintptr_t)s, n); }
static __forceinline void rt_copy(uint64_t d, uint64_t s, uint64_t n) {
    if (!n) return;
    if (d < s + n && s < d + n) rt_die("overlapping copy");
    memcpy((void*)(uintptr_t)d, (const void*)(uintptr_t)s, n);
}
static __forceinline void rt_fill(uint64_t d, uint64_t v, uint64_t n) { if (n) memset((void*)(uintptr_t)d, (int)(v & 0xff), n); }
static __forceinline uint8_t rt_compare(uint64_t a, uint64_t b, uint64_t n) {
    int r = n ? memcmp((const void*)(uintptr_t)a, (const void*)(uintptr_t)b, n) : 0;
    return r < 0 ? 0xff : r > 0;
}

/* vectors */
static __forceinline uint64_t rt_mask16(const uint8_t* b, int is_bool) {
    __m128i v = _mm_loadu_si128((const __m128i*)b);
    return (uint64_t)(uint32_t)_mm_movemask_epi8(is_bool ? _mm_slli_epi16(v, 7) : v);
}
static __inline uint64_t rt_bitmask(const uint8_t* b, uint32_t n, uint32_t es, int is_bool) {
    uint64_t r = 0; uint32_t i;
    for (i = 0; i < n; i++) r |= (uint64_t)(is_bool ? b[i * es] & 1 : b[i * es + es - 1] >> 7) << i;
    return r;
}

/* atomics: every exchange is a full barrier, so an aligned x64 load is enough for a load (see
   rattle_win_rt.h). An atomic access needs the type's alignment. */
#define RT_ALIGNED(p, n) if ((p) & ((n) - 1)) rt_die("misaligned atomic")
#define RT_ATOMIC(B, T, S, SUF) \
static __forceinline T rt_aload##B(uint64_t p) { RT_ALIGNED(p, B / 8); { T v = *(volatile T*)(uintptr_t)p; _ReadWriteBarrier(); return v; } } \
static __forceinline T rt_swap##B(uint64_t p, T v) { RT_ALIGNED(p, B / 8); return (T)_InterlockedExchange##SUF((S volatile*)(uintptr_t)p, (S)v); } \
static __forceinline T rt_cas##B(uint64_t p, T e, T n) { RT_ALIGNED(p, B / 8); return (T)_InterlockedCompareExchange##SUF((S volatile*)(uintptr_t)p, (S)n, (S)e); } \
static __forceinline T rt_fetch##B(int op, uint64_t p, T v) { \
    RT_ALIGNED(p, B / 8); \
    switch (op) { \
    case OP_ADD: return (T)_InterlockedExchangeAdd##SUF((S volatile*)(uintptr_t)p, (S)v); \
    case OP_SUB: return (T)_InterlockedExchangeAdd##SUF((S volatile*)(uintptr_t)p, (S)(0 - v)); \
    case OP_AND: return (T)_InterlockedAnd##SUF((S volatile*)(uintptr_t)p, (S)v); \
    case OP_OR: return (T)_InterlockedOr##SUF((S volatile*)(uintptr_t)p, (S)v); \
    default: return (T)_InterlockedXor##SUF((S volatile*)(uintptr_t)p, (S)v); } }
#pragma warning(disable: 4146)
RT_ATOMIC(8, uint8_t, char, 8)
RT_ATOMIC(16, uint16_t, short, 16)
RT_ATOMIC(32, uint32_t, long, )
RT_ATOMIC(64, uint64_t, __int64, 64)
#endif
