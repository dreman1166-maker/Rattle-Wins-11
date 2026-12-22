#!/usr/bin/env python3
"""layout.py - static byte layouts for Rattle MIR types (M2).

The whole program is lowered by mir2c, so a layout only has to be consistent across the
program (and with what std hands to the Win32 shims, which see scalars and byte buffers).
Layouts are computed from concrete values (tools/concrete.py), so a generic type is laid
out at its concrete arguments. Rules, from the MIR Type declarations (variants of field
types, per-variant field memory order, alignment):
  * scalars: natural size and alignment; Unit is 0 bytes, align 1
  * struct (one variant, no tag): fields placed in the declared memory order, each at its
    alignment; size rounded up to the largest alignment (and the declared one)
  * enum (several variants, or a `repr` tag): a tag at offset 0. It holds the variant's
    discriminant, which is its index unless the enum gives others, in the type that `repr` names
    or else in as few bytes as hold them all (upstream's enum_layout/arrange.rt tag_size); each variant's fields placed after it, in memory order; size = largest
    variant rounded to the alignment. (No niche packing yet: see NOTES at the bottom.)
  * arrays: element size * length, element alignment; MaybeUninit<T> is laid out as T.
Checked against the Linux reference build by tests/test_layout.py.
"""
import concrete as C

class LayoutError(Exception):
    pass

SCALAR = {'Unit': (0, 1), 'Bool': (1, 1), 'Usize': (8, 8), 'Isize': (8, 8),
          'RawPointer': (8, 8), 'NonNull': (8, 8)}

def scalar(ty):
    if ty in SCALAR:
        return SCALAR[ty]
    if ty.startswith('Int('):
        bits = int(ty[5:-1])
        return (bits // 8, bits // 8)
    # f32 / f64 (MaybeNan has the same bits): natural size and alignment, as on x86-64 (M4C);
    # other float formats stay refused
    if ty in ('Float(0)', 'MaybeNan(0)'):
        return (4, 4)
    if ty in ('Float(1)', 'MaybeNan(1)'):
        return (8, 8)
    if ty.startswith('Float(') or ty.startswith('MaybeNan('):
        raise LayoutError('float type %s' % ty)
    return None

def up(x, a):
    return (x + a - 1) // a * a

def tag_size(named, discs):
    """Bytes of a tag: those of the type that `repr` names, or the fewest that hold every discriminant."""
    lo, hi = min(discs), max(discs)
    fits = [n for n in (1, 2, 4, 8) if (0 <= lo and hi < 1 << (8 * n) or -(1 << (8 * n - 1)) <= lo and hi < 1 << (8 * n - 1))]
    if named is None:
        return fits[0]
    size = 8 if named.endswith('size') else int(named[1:]) // 8
    if size not in fits:
        raise LayoutError('discriminants %d to %d in a tag of type %s' % (lo, hi, named))
    return size

def tag_runs(tags):
    """Tag numbers as runs (first variant, its tag, length) of variants whose tags count up by one."""
    runs = []
    for i, t in enumerate(tags):
        if runs and t == runs[-1][1] + runs[-1][2]:
            runs[-1][2] += 1
        else:
            runs.append([i, t, 1])
    return [tuple(r) for r in runs]

def variant_of_tag(e, L):
    """C expression for the variant whose tag number is e (an expression without effects)."""
    runs = tag_runs(L.tags)
    if runs == [(0, 0, len(L.tags))]:
        return e
    if len(runs) > 1:
        e = '(%s)' % e
    out = None
    for i, t, n in reversed(runs):
        index = '(uint32_t)(%s - %dULL + %d)' % (e, t, i)
        out = index if out is None else '(%s - %dULL < %dULL ? %s : %s)' % ('(uint64_t)' + e, t, n, index, out)
    return out

class Layout:
    def __init__(self, size, align, variants=None, tag=None, elem=None, count=None, kind='scalar', tags=None):
        self.size, self.align = size, align
        self.variants = variants or []   # per variant: list of (offset, field Layout, field concrete)
        self.tag = tag                   # (offset, size) or None
        self.tags = tags                 # with a tag, the number it holds for each variant
        self.elem, self.count = elem, count
        self.kind = kind
    def __repr__(self):
        return 'Layout(%s size=%d align=%d tag=%s variants=%s)' % (
            self.kind, self.size, self.align, self.tag,
            [[(o, f.size) for o, f, _ in v] for v in self.variants])

class Layouts:
    def __init__(self, types, impls=None):
        self.types = types
        self.prog = C.Program(types, impls or {})
        self.memo = {}

    def env_of(self, scope):
        """An Env from an Env, or from a plain list of terms (a scope with no parameters)."""
        if isinstance(scope, C.Env):
            return scope
        return self.prog.env((0, scope), ())

    def concrete(self, ty, scope):
        try:
            return self.env_of(scope).ty(ty)
        except C.ConcreteError as e:
            raise LayoutError(str(e))

    def of(self, ty, scope):
        """Layout of a MIR type (such as 'Int(U32)' or 'Term(k)') in a scope."""
        return self.c(self.concrete(ty, scope))

    def term(self, idx, scope):
        try:
            return self.c(self.env_of(scope)[idx])
        except C.ConcreteError as e:
            raise LayoutError(str(e))

    def c(self, v):
        """Layout of a concrete value."""
        k = v[0]
        if k == 'S':
            s = scalar(v[1])
            if s is None:
                raise LayoutError('type %r' % (v[1],))
            return Layout(s[0], s[1])
        if k == 'Arr':
            e = self.c(v[1])
            return Layout(e.size * v[2], e.align, elem=e, count=v[2], kind='array')
        if k == 'Simd':
            # n lanes, laid out as the array of them; aligned to the whole vector, whose size
            # must be a power of two (upstream layout.md)
            e = self.c(v[1])
            size = e.size * v[2]
            if size == 0 or size & (size - 1):
                raise LayoutError('simd of %d bytes is not a power of two' % size)
            return Layout(size, size, elem=e, count=v[2], kind='simd')
        if k == 'MU':
            return self.c(v[1])
        if k == 'Wit':
            # a trait witness passed as a type argument: it selects code, not bytes
            return Layout(0, 1, kind='impl')
        if k == 'Inst':
            return self.named(v)
        raise LayoutError('no layout for %s' % (C.short(v),))

    def named(self, v):
        if v in self.memo:
            if self.memo[v] is None:
                raise LayoutError('recursive type %s without indirection' % C.short(v))
            return self.memo[v]
        if v[1] not in self.types:
            raise LayoutError('no declaration for type %x' % v[1])
        self.memo[v] = None  # in progress: seeing it again means direct recursion
        try:
            L = self._named(v)
        except (LayoutError, C.ConcreteError) as e:
            del self.memo[v]  # do not poison later lookups with a failure
            raise LayoutError(str(e))
        self.memo[v] = L
        return L

    def _named(self, v):
        d = self.types[v[1]]
        generics, variants, info = d[1], d[2], d[3]
        env = self.prog.env(generics, v[2])

        def field(fty):
            fc = env.ty(fty)
            F = self.c(fc)
            if F.kind == 'impl':
                raise LayoutError('field of %s is a trait witness, not a value' % C.short(v))
            return F, fc

        fls = [[field(f) for f in var] for var in variants]
        orders = info['orders']
        align = max([1, info['align'] or 1] + [F.align for var in fls for F, _ in var])
        tag = None
        start = 0
        tags = None
        if len(variants) > 1 or variants and info['tag']:
            given = info['disc']
            discs = [given[i] if i < len(given) else i for i in range(len(variants))]
            tsize = tag_size(info['tag'], discs)
            tags = [d & ((1 << (8 * tsize)) - 1) for d in discs]
            if len(set(tags)) != len(tags):
                raise LayoutError('%s gives two variants one tag' % C.short(v))
            tag = (0, tsize)
            start = tsize
            align = max(align, tsize)
        outv = []
        size = start
        for vi, var in enumerate(fls):
            order = orders[vi] if vi < len(orders) and orders[vi] else list(range(len(var)))
            offs = [0] * len(var)
            pos = start
            for fi in order:
                pos = up(pos, var[fi][0].align)
                offs[fi] = pos
                pos += var[fi][0].size
            size = max(size, pos)
            outv.append([(offs[fi], var[fi][0], var[fi][1]) for fi in range(len(var))])
        return Layout(up(size, align), align, variants=outv, tag=tag, tags=tags, kind='enum' if tag else 'struct')

def collect_types(decl_iter, declaration):
    """decl_iter yields (id, name, data); returns Named id -> Type declaration."""
    out = {}
    for i, name, data in decl_iter:
        try:
            d = declaration(data)[0]
        except Exception:
            continue
        if d[0] == 'Type':
            out[i] = d
    return out

def collect_impls(decl_iter, declaration):
    """Impl id -> {'trait', 'generics', 'parts', 'constants', 'methods'} (full decode)."""
    out = {}
    for i, name, data in decl_iter:
        try:
            d = declaration(data)[0]
        except Exception:
            continue
        if d[0] == 'Impl':
            out[i] = d[1]
    return out

# NOTES
# - Niche packing (Option<NonNull<T>> as one word) is not done. Library code that retypes such
#   values between representations would break; refuse-or-test before relying on it (M2 risk).
# - VariantOf, VariantAt and Construct speak of variant indices, and memory holds discriminants:
#   `e as u8` on an enum without fields is a Transmute, which reads the tag itself.
