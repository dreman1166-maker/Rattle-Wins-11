/* rattle_fast_rt.c - the one unit of a Stage-1 program that holds the runtime's state: the tested
 * rv_t routines of rattle_win_rt.h (files, futexes, process inputs, 128-bit and float arithmetic)
 * behind the plain-C interface of rattle_fast.h. */
#define RATTLE_WIN_CRT
#include "rattle_win_rt.h"
#include "rattle_isa.h"
#include <stdint.h>

typedef struct { uint64_t lo, hi; } w16;
const w16 rt_w0 = {0, 0};
const uint8_t rt_zero[65536] = {0};
uint64_t rt_inputs[6];
uint64_t rt_result;
uint32_t rt_isa;
/* The instructions that the program was compiled to use without asking (ISA_ bits; stage1/build.py). This
   file is always compiled for the x64 baseline, so that it can say so on a CPU that lacks one. */
#ifndef RATTLE_NEED_ISA
#define RATTLE_NEED_ISA 0
#endif

/* ---- the end of the program. A panic, or a hardware fault, prints the stack as offsets into the
   image (the linker's .map and names.txt give their Rattle paths) when RATTLE_WIN_TRACE is set. */
__declspec(dllimport) uint16_t __stdcall RtlCaptureStackBackTrace(DWORD skip, DWORD n, void** frames, DWORD* hash);
__declspec(dllimport) void* __stdcall GetModuleHandleW(const uint16_t* name);
__declspec(dllimport) DWORD __stdcall GetEnvironmentVariableA(const char* name, char* buf, DWORD n);
__declspec(dllimport) void* __stdcall SetUnhandledExceptionFilter(long (__stdcall* f)(void*));
__declspec(dllimport) BOOL __stdcall SetThreadStackGuarantee(DWORD* bytes);
static void rt_puthex(uint64_t x) {
    char s[17]; int i;
    for (i = 0; i < 16; i++) s[i] = "0123456789abcdef"[(x >> (60 - 4 * i)) & 15];
    s[16] = 0; rt_puts(s);
}
static void rt_trace(void) {
    void* f[62]; uint16_t n, i; char v[4];
    uint64_t base = (uint64_t)(uintptr_t)GetModuleHandleW(0);
    if (!GetEnvironmentVariableA("RATTLE_WIN_TRACE", v, sizeof v)) return;
    n = RtlCaptureStackBackTrace(1, 62, f, 0);
    for (i = 0; i < n; i++) { rt_puts("  at "); rt_puthex((uint64_t)(uintptr_t)f[i] - base); rt_puts("\n"); }
}
__declspec(noreturn) void rt_die(const char* what) {
    rt_puts("rattle-win: panic: "); rt_puts(what); rt_puts("\n");
    rt_trace();
    ExitProcess(134);
    for (;;) {}
}
__declspec(noreturn) void rt_exit(uint64_t code) { ExitProcess((unsigned int)(code & 0xff)); for (;;) {} }
void rt_print(uint64_t p, uint64_t n) { rt_write(RT_STD_OUTPUT, (const void*)(uintptr_t)p, n); }
static long __stdcall rt_fault(void* info) {
    uint64_t* rec = *(uint64_t**)info;          /* EXCEPTION_RECORD: code, flags; next; address */
    uint32_t code = *(uint32_t*)rec;
    rt_puts(code == 0xC00000FDu ? "rattle-win: stack overflow\n" : "rattle-win: fault ");
    if (code != 0xC00000FDu) rt_puthex(code);
    rt_puts(" at "); rt_puthex(rec[2] - (uint64_t)(uintptr_t)GetModuleHandleW(0)); rt_puts("\n");
    rt_trace();
    ExitProcess(139);
    return 1;
}

/* ---- wrappers */
#define V(name, x) rv_t name; rt_scalar(&name, (x))
#define W(name, x) rv_t name; rt_scalar128(&name, (x).lo, (x).hi)
static w16 out128(const rv_t* v) { rt_w128 x = rt_get128(v); w16 r; r.lo = x.lo; r.hi = x.hi; return r; }

w16 x_binary128(int op, int mode, int sg, w16 a, w16 b, uint32_t bbits, int bsg) {
    rv_t d; W(x, a); W(y, b);
    rt_binary128(&d, op, mode, sg, &x, &y, bbits, bsg);
    return out128(&d);
}
w16 x_unary128(int op, int sg, w16 a) { rv_t d; W(x, a); rt_unary128(&d, op, sg, &x); return out128(&d); }
uint8_t x_overflowing128(int op, int sg, w16 a, w16 b, w16* r) {
    rv_t d; W(x, a); W(y, b);
    rt_overflowing128(&d, op, sg, &x, &y, 0, 16, 32);
    memcpy(r, d.b, 16);
    return d.b[16];
}
uint64_t x_fbinary(int op, int wide, uint64_t a, uint64_t b) { rv_t d; V(x, a); V(y, b); rt_fbinary(&d, op, wide, &x, &y); return rt_get_bits(&d); }
uint64_t x_funary(int op, int wide, uint64_t a) { rv_t d; V(x, a); rt_funary(&d, op, wide, &x); return rt_get_bits(&d); }
uint64_t x_ftowhole(int wide, int rounding, uint64_t a) { rv_t d; V(x, a); rt_ftowhole(&d, wide, rounding, &x); return rt_get_bits(&d); }
uint64_t x_fma(int wide, uint64_t a, uint64_t b, uint64_t c) { rv_t d; V(x, a); V(y, b); V(z, c); rt_fma(&d, wide, &x, &y, &z); return rt_get_bits(&d); }
uint64_t x_f2f(int fw, int tw, uint64_t a) { rv_t d; V(x, a); rt_f2f(&d, fw, tw, &x); return rt_get_bits(&d); }
uint64_t x_i2f(uint32_t bits, int sg, int wide, w16 a) { rv_t d; W(x, a); rt_i2f(&d, bits, sg, wide, &x); return rt_get_bits(&d); }
uint64_t x_f2i_sat(int wide, uint32_t bits, int sg, uint64_t a) { rv_t d; V(x, a); rt_f2i_sat(&d, wide, bits, sg, &x); return rt_get_bits(&d); }

uint64_t x_nosys(const char* name) {
    char v[4];
    if (GetEnvironmentVariableA("RATTLE_WIN_TRACE", v, sizeof v)) { rt_puts("rattle-win: no system call "); rt_puts(name); rt_puts("\n"); }
    return (uint64_t)-38;   /* ENOSYS */
}
#define S1(n) uint64_t x_sys_##n(uint64_t a) { rv_t d; V(p, a); rt_sys_##n(&d, &p); return rt_get_bits(&d); }
#define S2(n) uint64_t x_sys_##n(uint64_t a, uint64_t b) { rv_t d; V(p, a); V(q, b); rt_sys_##n(&d, &p, &q); return rt_get_bits(&d); }
#define S3(n) uint64_t x_sys_##n(uint64_t a, uint64_t b, uint64_t c) { rv_t d; V(p, a); V(q, b); V(r, c); rt_sys_##n(&d, &p, &q, &r); return rt_get_bits(&d); }
#define S4(n) uint64_t x_sys_##n(uint64_t a, uint64_t b, uint64_t c, uint64_t e) { rv_t d; V(p, a); V(q, b); V(r, c); V(s, e); rt_sys_##n(&d, &p, &q, &r, &s); return rt_get_bits(&d); }
#define S5(n) uint64_t x_sys_##n(uint64_t a, uint64_t b, uint64_t c, uint64_t e, uint64_t f) { rv_t d; V(p, a); V(q, b); V(r, c); V(s, e); V(t, f); rt_sys_##n(&d, &p, &q, &r, &s, &t); return rt_get_bits(&d); }
uint64_t x_sys_renameat2(uint64_t a, uint64_t b, uint64_t c, uint64_t e, uint64_t f, uint64_t g, uint64_t h) {
    rv_t d; V(p, a); V(q, b); V(r, c); V(s, e); V(t, f); V(u, g); V(v, h);
    rt_sys_renameat2(&d, &p, &q, &r, &s, &t, &u, &v);
    return rt_get_bits(&d);
}
S4(pread64) S4(pwrite64) S2(clock_gettime) S2(nanosleep) S3(sched_getaffinity)
S2(report) S1(exit_group) S3(write) S5(openat) S3(read) S1(close) S2(fstat) S4(unlinkat) S5(newfstatat)
S3(mkdir) S2(rmdir) S4(mkdirat) S2(getcwd) S3(getdents64) S3(lseek) S2(ftruncate) S3(getrandom) S3(lstat)

uint64_t x_map(uint64_t size) { return rt_map(size); }
void x_unmap(uint64_t p, uint64_t size) { rt_unmap(p, size); }
uint64_t x_remap(uint64_t p, uint64_t size, uint64_t new_size) {
    uint64_t a = rt_map(new_size);
    if (a) { memcpy((void*)(uintptr_t)a, (const void*)(uintptr_t)p, size < new_size ? size : new_size); rt_unmap(p, size); }
    return a;
}
void x_wait(uint64_t word, uint32_t expected, int timed, uint64_t ns) { rv_t d; V(p, word); V(e, expected); V(n, ns); rt_futex_wait(&d, &p, &e, timed, &n); }
void x_wake(uint64_t word) { rv_t d; V(p, word); rt_futex_wake(&d, &p); }

/* a thread's entry has the C type void (uint64_t). A C frame is a few times the size of the native
   backend's, so the stack reserves RT_FAST_STACK times what was asked: address space, not memory. */
#define RT_FAST_STACK 16ULL
typedef struct { void (*entry)(uint64_t); uint64_t arg; } fast_job;
static void rt_guard(void) { DWORD n = 65536; SetThreadStackGuarantee(&n); }
static DWORD __stdcall fast_thread(void* p) {
    fast_job job = *(fast_job*)p;
    HeapFree(GetProcessHeap(), 0, p);
    rt_guard();
    rt_thread_init();
    job.entry(job.arg);
    rt_thread_fini();
    return 0;
}
uint8_t x_spawn(uint64_t entry, uint64_t arg, uint64_t stack) {
    fast_job* job = (fast_job*)HeapAlloc(GetProcessHeap(), 0, sizeof *job);
    HANDLE h;
    if (!job) return 0;
    if (!stack) stack = 8ULL << 20;
    job->entry = (void (*)(uint64_t))(uintptr_t)entry; job->arg = arg;
    h = CreateThread(0, stack > (1ULL << 36) ? 1ULL << 40 : stack * RT_FAST_STACK, fast_thread, job, 0x10000, 0);
    if (!h) { HeapFree(GetProcessHeap(), 0, job); return 0; }
    CloseHandle(h);
    return 1;
}

#ifdef TUNE_BUILTIN
int tune_main(int argc, uint16_t** argv);          /* rattle_tune.c, in the compiler only */
int wmain(int argc, uint16_t** argv) {
    if (argc > 1 && argv[1][0] == 't' && argv[1][1] == 'u' && argv[1][2] == 'n' && argv[1][3] == 'e' && !argv[1][4])
        return tune_main(argc - 1, argv + 1);
#else
int main(void) {
#endif
    rt_isa = rt_isa_probe();
    rt_fma3 = (rt_isa & ISA_FMA) != 0;
    if (RATTLE_NEED_ISA & ~rt_isa) {
        rt_puts("rattle-win: this program was built with --tune=native for a newer CPU; build it with --portable\n");
        ExitProcess(105);
    }
    SetUnhandledExceptionFilter(rt_fault);
    rt_guard();
    rt_thread_init();
    rt_build_inputs();
    memcpy(rt_inputs, rt_input_bounds, sizeof rt_inputs);
    rattle_user_main();
    ExitProcess((unsigned int)(rt_result & 0xff));
    return 0;
}
