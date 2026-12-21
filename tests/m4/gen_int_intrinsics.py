#!/usr/bin/env python3
"""gen_int_intrinsics.py - writes tests/m4/int_intrinsics.rt: a check-per-line program over the
integer intrinsics core lowers to (bit counts, byte swap, bit reversal, checked / overflowing /
saturating / wrapping arithmetic, shifts, pow, abs_diff, euclidean division, power-of-two and
ilog2 helpers) at every width, 8..128 bits, signed and unsigned, plus usize/isize, and f32/f64
mul_add (one rounding). Expected values come from Python's exact integers and from an exact
Fraction rounding of a*b+c, never from mir2c or the Rattle compiler.
Usage: python tests/m4/gen_int_intrinsics.py  (rewrites int_intrinsics.rt beside it)
"""
import os, struct
from fractions import Fraction

TYPES = [('u8', 8, False), ('u16', 16, False), ('u32', 32, False), ('u64', 64, False), ('u128', 128, False),
         ('usize', 64, False), ('i8', 8, True), ('i16', 16, True), ('i32', 32, True), ('i64', 64, True),
         ('i128', 128, True), ('isize', 64, True)]

def lo(bits, s): return -(1 << (bits - 1)) if s else 0
def hi(bits, s): return (1 << (bits - 1)) - 1 if s else (1 << bits) - 1
def wrap(x, bits, s):
    x &= (1 << bits) - 1
    return x - (1 << bits) if s and x >> (bits - 1) else x
def fits(x, bits, s): return lo(bits, s) <= x <= hi(bits, s)
def ubits(x, bits): return x & ((1 << bits) - 1)

def lit(x, t):
    if x < 0:
        bits = dict((n, b) for n, b, _ in TYPES)[t]
        if x == lo(bits, True):
            return '%s::MIN' % t
        return '(-%d%s)' % (-x, t)
    return '%d%s' % (x, t)

def opt(x, t):
    return 'None' if x is None else 'Some(%s)' % lit(x, t)

def values(bits, s):
    pat = int('b1c3d5e7f90a1b2c' * 2, 16)
    vs = [0, 1, hi(bits, s), hi(bits, s) - 1, wrap(pat, bits, s), wrap(pat >> 7, bits, s), 3, 2]
    if s:
        vs += [lo(bits, s), lo(bits, s) + 1, -1, -5, wrap(-pat, bits, s)]
    out = []
    for v in vs:
        if v not in out:
            out.append(v)
    return out

def tz(x, bits): x = ubits(x, bits); return bits if x == 0 else (x & -x).bit_length() - 1
def lz(x, bits): x = ubits(x, bits); return bits - x.bit_length()
def pop(x, bits): return bin(ubits(x, bits)).count('1')
def bswap(x, bits, s):
    b = ubits(x, bits).to_bytes(bits // 8, 'little')
    return wrap(int.from_bytes(b, 'big'), bits, s)
def brev(x, bits, s):
    u = ubits(x, bits)
    return wrap(int(format(u, '0%db' % bits)[::-1], 2), bits, s)

def tdiv(a, b):   # truncating division, as Rust's /
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q

def gen():
    fns, checks = [], []
    seen = set()

    def fn(name, sig, body):
        if name not in seen:
            seen.add(name)
            fns.append('#[inline(never)] fn %s%s { %s }' % (name, sig, body))

    def chk(expr):
        checks.append(expr)

    for t, bits, s in TYPES:
        vs = values(bits, s)
        un = 'u%d' % bits if t not in ('usize', 'isize') else 'usize'
        # unary bit operations
        for op, f_ in (('count_ones', lambda x: pop(x, bits)), ('count_zeros', lambda x: bits - pop(x, bits)),
                       ('leading_zeros', lambda x: lz(x, bits)), ('trailing_zeros', lambda x: tz(x, bits)),
                       ('leading_ones', lambda x: lz(~x, bits)), ('trailing_ones', lambda x: tz(~x, bits))):
            fn('%s_%s' % (op, t), '(v: %s) -> u32' % t, 'v.%s()' % op)
            for v in vs:
                chk('%s_%s(%s) == %du32' % (op, t, lit(v, t), f_(v)))
        for op, f_ in (('swap_bytes', lambda x: bswap(x, bits, s)), ('reverse_bits', lambda x: brev(x, bits, s))):
            if op == 'swap_bytes' and bits == 8:
                continue
            fn('%s_%s' % (op, t), '(v: %s) -> %s' % (t, t), 'v.%s()' % op)
            for v in vs:
                chk('%s_%s(%s) == %s' % (op, t, lit(v, t), lit(f_(v), t)))
        # binary arithmetic over value pairs (a subset keeps the file a reasonable size)
        pairs = [(a, b) for a in vs for b in vs][:: 3 if s else 2]
        for op, exact in (('add', lambda a, b: a + b), ('sub', lambda a, b: a - b), ('mul', lambda a, b: a * b)):
            fn('checked_%s_%s' % (op, t), '(a: %s, b: %s) -> Option<%s>' % (t, t, t), 'a.checked_%s(b)' % op)
            fn('overflowing_%s_%s' % (op, t), '(a: %s, b: %s) -> (%s, bool)' % (t, t, t), 'a.overflowing_%s(b)' % op)
            fn('saturating_%s_%s' % (op, t), '(a: %s, b: %s) -> %s' % (t, t, t), 'a.saturating_%s(b)' % op)
            fn('wrapping_%s_%s' % (op, t), '(a: %s, b: %s) -> %s' % (t, t, t), 'a.wrapping_%s(b)' % op)
            for a, b in pairs:
                r = exact(a, b)
                w = wrap(r, bits, s)
                sat = min(max(r, lo(bits, s)), hi(bits, s))
                chk('checked_%s_%s(%s, %s) == %s' % (op, t, lit(a, t), lit(b, t), opt(r if fits(r, bits, s) else None, t)))
                chk('overflowing_%s_%s(%s, %s) == (%s, %s)' % (op, t, lit(a, t), lit(b, t), lit(w, t),
                                                              'false' if fits(r, bits, s) else 'true'))
                chk('saturating_%s_%s(%s, %s) == %s' % (op, t, lit(a, t), lit(b, t), lit(sat, t)))
                chk('wrapping_%s_%s(%s, %s) == %s' % (op, t, lit(a, t), lit(b, t), lit(w, t)))
        for op in ('div', 'rem'):
            fn('checked_%s_%s' % (op, t), '(a: %s, b: %s) -> Option<%s>' % (t, t, t), 'a.checked_%s(b)' % op)
            fn('wrapping_%s_%s' % (op, t), '(a: %s, b: %s) -> %s' % (t, t, t), 'a.wrapping_%s(b)' % op)
            for a, b in pairs:
                if b == 0:
                    chk('checked_%s_%s(%s, %s) == None' % (op, t, lit(a, t), lit(b, t)))
                    continue
                q = tdiv(a, b)
                r = q if op == 'div' else a - b * q
                chk('checked_%s_%s(%s, %s) == %s' % (op, t, lit(a, t), lit(b, t), opt(r if fits(q, bits, s) else None, t)))
                chk('wrapping_%s_%s(%s, %s) == %s' % (op, t, lit(a, t), lit(b, t), lit(wrap(r, bits, s) if fits(q, bits, s) else (wrap(q, bits, s) if op == 'div' else 0), t)))
        for op in ('div_euclid', 'rem_euclid'):
            fn('%s_%s' % (op, t), '(a: %s, b: %s) -> %s' % (t, t, t), 'a.%s(b)' % op)
            for a, b in pairs:
                if b == 0 or (s and a == lo(bits, s) and b == -1):
                    continue
                r = a % abs(b)
                q = (a - r) // b
                chk('%s_%s(%s, %s) == %s' % (op, t, lit(a, t), lit(b, t), lit(q if op == 'div_euclid' else r, t)))
        fn('abs_diff_%s' % t, '(a: %s, b: %s) -> %s' % (t, t, un), 'a.abs_diff(b)')
        for a, b in pairs:
            chk('abs_diff_%s(%s, %s) == %s' % (t, lit(a, t), lit(b, t), lit(abs(a - b), un)))
        # shifts by amounts in and out of range
        for op in ('checked_shl', 'checked_shr', 'wrapping_shl', 'wrapping_shr'):
            rty = 'Option<%s>' % t if op.startswith('checked') else t
            fn('%s_%s' % (op, t), '(a: %s, n: u32) -> %s' % (t, rty), 'a.%s(n)' % op)
        for v in vs[:6]:
            for n in (0, 1, bits - 1, bits, bits + 3, 255, 4294967295):
                m = n & (bits - 1)
                shl = wrap(v << m, bits, s)
                shr = v >> m if s else ubits(v, bits) >> m
                chk('checked_shl_%s(%s, %du32) == %s' % (t, lit(v, t), n, opt(shl if n < bits else None, t)))
                chk('checked_shr_%s(%s, %du32) == %s' % (t, lit(v, t), n, opt(shr if n < bits else None, t)))
                chk('wrapping_shl_%s(%s, %du32) == %s' % (t, lit(v, t), n, lit(shl, t)))
                chk('wrapping_shr_%s(%s, %du32) == %s' % (t, lit(v, t), n, lit(shr, t)))
        # pow
        fn('checked_pow_%s' % t, '(a: %s, e: u32) -> Option<%s>' % (t, t), 'a.checked_pow(e)')
        fn('saturating_pow_%s' % t, '(a: %s, e: u32) -> %s' % (t, t), 'a.saturating_pow(e)')
        fn('wrapping_pow_%s' % t, '(a: %s, e: u32) -> %s' % (t, t), 'a.wrapping_pow(e)')
        for v in [x for x in vs if abs(x) < 1 << 20] + [7]:
            for e in (0, 1, 2, 5, bits // 2, bits + 1):
                r = v ** e
                chk('checked_pow_%s(%s, %du32) == %s' % (t, lit(v, t), e, opt(r if fits(r, bits, s) else None, t)))
                chk('saturating_pow_%s(%s, %du32) == %s' % (t, lit(v, t), e, lit(min(max(r, lo(bits, s)), hi(bits, s)), t)))
                chk('wrapping_pow_%s(%s, %du32) == %s' % (t, lit(v, t), e, lit(wrap(r, bits, s), t)))
        # negation and absolute values
        fn('checked_neg_%s' % t, '(a: %s) -> Option<%s>' % (t, t), 'a.checked_neg()')
        fn('wrapping_neg_%s' % t, '(a: %s) -> %s' % (t, t), 'a.wrapping_neg()')
        fn('overflowing_neg_%s' % t, '(a: %s) -> (%s, bool)' % (t, t), 'a.overflowing_neg()')
        for v in vs:
            r = -v
            chk('checked_neg_%s(%s) == %s' % (t, lit(v, t), opt(r if fits(r, bits, s) else None, t)))
            chk('wrapping_neg_%s(%s) == %s' % (t, lit(v, t), lit(wrap(r, bits, s), t)))
            chk('overflowing_neg_%s(%s) == (%s, %s)' % (t, lit(v, t), lit(wrap(r, bits, s), t),
                                                     'false' if (fits(r, bits, s) if s else v == 0) else 'true'))
        if s:
            fn('checked_abs_%s' % t, '(a: %s) -> Option<%s>' % (t, t), 'a.checked_abs()')
            fn('wrapping_abs_%s' % t, '(a: %s) -> %s' % (t, t), 'a.wrapping_abs()')
            fn('unsigned_abs_%s' % t, '(a: %s) -> %s' % (t, un), 'a.unsigned_abs()')
            fn('signum_%s' % t, '(a: %s) -> %s' % (t, t), 'a.signum()')
            for v in vs:
                chk('checked_abs_%s(%s) == %s' % (t, lit(v, t), opt(abs(v) if fits(abs(v), bits, s) else None, t)))
                chk('wrapping_abs_%s(%s) == %s' % (t, lit(v, t), lit(wrap(abs(v), bits, s), t)))
                chk('unsigned_abs_%s(%s) == %s' % (t, lit(v, t), lit(abs(v), un)))
                chk('signum_%s(%s) == %s' % (t, lit(v, t), lit((v > 0) - (v < 0), t)))
        else:
            fn('is_power_of_two_%s' % t, '(a: %s) -> bool' % t, 'a.is_power_of_two()')
            fn('checked_next_power_of_two_%s' % t, '(a: %s) -> Option<%s>' % (t, t), 'a.checked_next_power_of_two()')
            for v in [x for x in vs + [5, 64, 1000] if fits(x, bits, s)]:
                p = 1 if v <= 1 else 1 << (v - 1).bit_length()
                chk('is_power_of_two_%s(%s) == %s' % (t, lit(v, t), 'true' if v and v & (v - 1) == 0 else 'false'))
                chk('checked_next_power_of_two_%s(%s) == %s' % (t, lit(v, t), opt(p if fits(p, bits, s) else None, t)))
        fn('checked_ilog2_%s' % t, '(a: %s) -> Option<u32>' % t, 'a.checked_ilog2()')
        fn('checked_ilog10_%s' % t, '(a: %s) -> Option<u32>' % t, 'a.checked_ilog10()')
        for v in vs + [1000, 99]:
            if not fits(v, bits, s):
                continue
            chk('checked_ilog2_%s(%s) == %s' % (t, lit(v, t), 'None' if v <= 0 else 'Some(%du32)' % (v.bit_length() - 1)))
            chk('checked_ilog10_%s(%s) == %s' % (t, lit(v, t), 'None' if v <= 0 else 'Some(%du32)' % (len(str(v)) - 1)))

    # fma: f32 and f64 mul_add, rounded once (exact Fraction, round to nearest, ties to even)
    def f64b(x): return struct.unpack('<Q', struct.pack('<d', x))[0]
    def f32b(x): return struct.unpack('<I', struct.pack('<f', x))[0]
    def rnd(fr, wide):
        # nearest representable value of an exact Fraction (finite, normal range)
        if fr == 0:
            return 0.0
        import math
        man, exp_ = (53, 1074) if wide else (24, 149)
        sign = -1 if fr < 0 else 1
        a = abs(fr)
        e = math.floor(math.log2(a.numerator) - math.log2(a.denominator))
        while Fraction(2) ** e > a: e -= 1
        while Fraction(2) ** (e + 1) <= a: e += 1
        q = max(e - (man - 1), -exp_)
        scaled = a / Fraction(2) ** q
        n = scaled.numerator // scaled.denominator
        rem = scaled - n
        if rem > Fraction(1, 2) or (rem == Fraction(1, 2) and n % 2 == 1):
            n += 1
        v = sign * n * Fraction(2) ** q
        return float(v) if wide else struct.unpack('<f', struct.pack('<f', float(v)))[0]
    cases = [(1.0 + 2.0 ** -30, 1.0 - 2.0 ** -30, -1.0), (0.1, 10.0, -1.0), (3.0, 7.0, 0.5), (-2.5, 4.0, 10.0),
             (1.0e10, 1.0e10, -1.0e20), (2.0 ** -500, 2.0 ** -500, 2.0 ** -1000)]
    fns.append('#[inline(never)] fn fma64(a: f64, b: f64, c: f64) -> u64 { a.mul_add(b, c).to_bits() }')
    fns.append('#[inline(never)] fn fma32(a: f32, b: f32, c: f32) -> u32 { a.mul_add(b, c).to_bits() }')
    for a, b, c in cases:
        r = rnd(Fraction(a) * Fraction(b) + Fraction(c), True)
        checks.append('fma64(f64::from_bits(0x%x), f64::from_bits(0x%x), f64::from_bits(0x%x)) == 0x%xu64'
                      % (f64b(a), f64b(b), f64b(c), f64b(r)))
    cases32 = [(1.0 + 2.0 ** -12, 1.0 - 2.0 ** -12, -1.0), (0.1, 10.0, -1.0), (3.0, 7.0, 0.5), (-2.5, 4.0, 10.0)]
    for a, b, c in cases32:
        a, b, c = [struct.unpack('<f', struct.pack('<f', x))[0] for x in (a, b, c)]
        r = rnd(Fraction(a) * Fraction(b) + Fraction(c), False)
        checks.append('fma32(f32::from_bits(0x%x), f32::from_bits(0x%x), f32::from_bits(0x%x)) == 0x%xu32'
                      % (f32b(a), f32b(b), f32b(c), f32b(r)))
    return fns, checks

def main():
    fns, checks = gen()
    out = ['// GENERATED by gen_int_intrinsics.py - do not edit. M4C differential test of the integer',
           '// intrinsics (bit counts, byte swap, bit reversal, checked / overflowing / saturating / wrapping',
           '// arithmetic, shifts, pow, abs, euclidean division, power-of-two and ilog helpers) at 8..128 bits,',
           '// signed and unsigned, usize/isize, and f32/f64 mul_add (one rounding). Expected values: Python',
           '// integers and an exact Fraction rounding. %d checks. Exit 210 if all hold; each failure prints' % len(checks),
           '// "fail N" (the first 20), and the exit is then 1 + (N-1) % 200 for the first one.',
           '#![dialect(Rust)]', '']
    out += fns
    out += ['', 'static SHOWN: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);', '',
            '#[inline(never)]', 'fn check(first: &mut u32, n: u32, ok: bool) {',
            '    if !ok {', '        if *first == 0 {', '            *first = n;', '        }',
            '        if SHOWN.fetch_add(1, std::sync::atomic::Ordering::Relaxed) < 20 {',
            '            println!("fail {}", n);', '        }', '    }', '}', '']
    # split the checks over several functions, so no C function gets huge
    per = 150
    groups = [checks[i:i + per] for i in range(0, len(checks), per)]
    for gi, g in enumerate(groups):
        out.append('#[inline(never)]')
        out.append('fn part%d(f: &mut u32) {' % gi)
        for k, c in enumerate(g):
            out.append('    check(f, %d, %s);' % (gi * per + k + 1, c))
        out.append('}')
        out.append('')
    out.append('fn main() {')
    out.append('    let mut f = 0;')
    for gi in range(len(groups)):
        out.append('    part%d(&mut f);' % gi)
    out.append('    if f != 0 {')
    out.append('        std::process::exit(1 + ((f - 1) % 200) as i32);')
    out.append('    }')
    out.append('    std::process::exit(210);')
    out.append('}')
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, 'int_intrinsics.rt'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(out) + '\n')
    print('int_intrinsics.rt: %d functions, %d checks' % (len(fns), len(checks)))

if __name__ == '__main__':
    main()
