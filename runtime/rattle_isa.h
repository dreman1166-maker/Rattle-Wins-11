/* rattle_isa.h - which instructions this CPU has, from CPUID, and which of them Windows saves across
 * threads (XGETBV). Shared by the auto-tuner (rattle_tune.c) and by every program's startup
 * (rattle_fast_rt.c). A bit is set only if both say yes. */
#ifndef RATTLE_ISA_H
#define RATTLE_ISA_H
#include <intrin.h>
#include <immintrin.h>

#define ISA_SSE42   0x001u
#define ISA_POPCNT  0x002u
#define ISA_AVX     0x004u
#define ISA_FMA     0x008u
#define ISA_AVX2    0x010u
#define ISA_BMI1    0x020u
#define ISA_BMI2    0x040u
#define ISA_LZCNT   0x080u
#define ISA_MOVBE   0x100u
#define ISA_AVX512  0x200u        /* F, CD, BW, DQ and VL: what cl /arch:AVX512 uses */
/* what cl may use under /arch:AVX2 */
#define ISA_FOR_AVX2 (ISA_SSE42 | ISA_POPCNT | ISA_AVX | ISA_FMA | ISA_AVX2 | ISA_BMI1 | ISA_BMI2 | ISA_LZCNT | ISA_MOVBE)

static unsigned rt_isa_probe(void) {
    int r[4];
    unsigned isa = 0, top, ext, c, b;
    unsigned __int64 saved = 0;
    __cpuid(r, 0); top = (unsigned)r[0];
    __cpuid(r, 1); c = (unsigned)r[2];
    if (c >> 20 & 1) isa |= ISA_SSE42;
    if (c >> 23 & 1) isa |= ISA_POPCNT;
    if (c >> 22 & 1) isa |= ISA_MOVBE;
    if (c >> 27 & 1) saved = _xgetbv(0);                /* OSXSAVE */
    if ((saved & 6) == 6) {                             /* XMM and YMM */
        if (c >> 28 & 1) isa |= ISA_AVX;
        if (c >> 12 & 1) isa |= ISA_FMA;
    }
    if (top >= 7) {
        __cpuidex(r, 7, 0); b = (unsigned)r[1];
        if (b >> 3 & 1) isa |= ISA_BMI1;
        if (b >> 8 & 1) isa |= ISA_BMI2;
        if ((isa & ISA_AVX) && (b >> 5 & 1)) isa |= ISA_AVX2;
        /* F 16, DQ 17, CD 28, BW 30, VL 31; the opmask and ZMM state */
        if ((saved & 0xe6) == 0xe6 && (b & 0xd0030000u) == 0xd0030000u) isa |= ISA_AVX512;
    }
    __cpuid(r, (int)0x80000000); ext = (unsigned)r[0];
    if (ext >= 0x80000001u) { __cpuid(r, (int)0x80000001); if ((unsigned)r[2] >> 5 & 1) isa |= ISA_LZCNT; }
    return isa;
}
#endif
