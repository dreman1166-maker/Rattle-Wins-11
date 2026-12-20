#!/usr/bin/env python3
"""layout.py - static byte layouts for Rattle MIR types (M2).

The whole program is lowered by mir2c, so a layout only has to be consistent across the
program (and with what std hands to the Win32 shims, which see scalars and byte buffers).
Rules, from the MIR Type declarations (variants of field types, per-variant field memory
order, alignment):
  * scalars: natural size and alignment; Unit is 0 bytes, align 1
  * struct (one variant, no tag): fields placed in the declared memory order, each at its
    alignment; size rounded up to the largest alignment (and the declared one)
  * enum (several variants): an unsigned tag holding the variant index, at offset 0, as small
    as fits the count; each variant's fields placed after it, in memory order; size = largest
    variant rounded to the alignment. (No niche packing yet: see NOTES at the bottom.)
  * arrays: element size * length, element alignment; MaybeUninit<T> is laid out as T.
"""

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
    if ty.startswith('Float(') or ty.startswith('MaybeNan('):
        raise LayoutError('float type %s (M3)' % ty)
    return None

def up(x, a):
    return (x + a - 1) // a * a

class Layout:
    def __init__(self, size, align, variants=None, tag=None, elem=None, count=None, kind='scalar'):
        self.size, self.align = size, align
        self.variants = variants or []   # per variant: list of (offset, field Layout, field type)
        self.tag = tag                   # (offset, size) or None
        self.elem, self.count = elem, count
        self.kind = kind
    def __repr__(self):
        return 'Layout(%s size=%d align=%d tag=%s variants=%s)' % (
            self.kind, self.size, self.align, self.tag,
            [[(o, f.size) for o, f, _ in v] for v in self.variants])

class Layouts:
    """types: Named id -> ('Type', (count, terms), variants, info) declaration."""
    def __init__(self, types):
        self.types = types
        self.memo = {}

    # A scope is (gcount, terms, args): Term(i) with i < gcount is generic parameter i, bound to
    # args[i] (a Layout); Term(i) with i >= gcount is terms[i - gcount]. Index references inside
    # those terms (Named args, Array element/length) use the same numbering. A function's
    # generics (gcount, terms) form its scope; a non-generic function has gcount 0.

    def of(self, ty, scope, env=None):
        """Layout of a MIR type (string such as 'Int(U32)' or 'Term(k)') in a scope (or in a
        plain list of terms, meaning a scope with no generic parameters)."""
        scope = as_scope(scope)
        s = scalar(ty)
        if s is not None:
            return Layout(s[0], s[1])
        if ty.startswith('Term('):
            return self.term(int(ty[5:-1]), scope)
        raise LayoutError('type %r' % (ty,))

    def term(self, idx, scope, env=None):
        gcount, terms, args = as_scope(scope)
        if idx < gcount:
            if idx >= len(args) or args[idx] is None:
                raise LayoutError('generic parameter %d is unbound (generic body not instantiated)' % idx)
            return args[idx]
        j = idx - gcount
        if j >= len(terms):
            raise LayoutError('term %d out of range (%d params + %d terms)' % (idx, gcount, len(terms)))
        sc = (gcount, terms, args)
        t = terms[j]
        k = t[0]
        if k in ('Type', 'MaybeUninit'):
            return self.of(t[1], sc)
        if k == 'FixedArray':
            e = self.of(t[1], sc)
            return Layout(e.size * t[2], e.align, elem=e, count=t[2], kind='array')
        if k == 'Array':
            e = self.term(t[1], sc)
            n = self.const(t[2], sc)
            return Layout(e.size * n, e.align, elem=e, count=n, kind='array')
        if k == 'Const':
            raise LayoutError('const term %r used as a type' % (t,))
        if k == 'Impl':
            # a trait witness passed as a type argument (e.g. a Box's allocator impl):
            # it selects code, not bytes. Only an error if something lays out a value of it.
            return Layout(0, 1, kind='impl')
        if k == 'Named':
            if t[2]:
                # a generic type's layout depends only on its arguments' layouts
                a = [self.term(x, sc) for x in t[2]]
                return self.named(t[1], tuple(repr(x) for x in a), a)
            return self.named(t[1], (), [])
        raise LayoutError('term %r' % (t,))

    def const(self, idx, scope):
        gcount, terms, args = as_scope(scope)
        if idx < gcount:
            v = args[idx] if idx < len(args) else None
            if isinstance(v, int):
                return v
            raise LayoutError('const generic parameter %d is unbound' % idx)
        t = terms[idx - gcount]
        if t[0] != 'Const':
            raise LayoutError('array length term %r' % (t,))
        return t[1]

    def named(self, nid, key, arg_layouts):
        mk = (nid, key)
        if mk in self.memo:
            if self.memo[mk] is None:
                raise LayoutError('recursive type %x without indirection' % nid)
            return self.memo[mk]
        if nid not in self.types:
            raise LayoutError('no declaration for type %x' % nid)
        self.memo[mk] = None  # in progress: seeing it again means direct recursion
        try:
            L = self._named(nid, arg_layouts)
        except Exception:
            del self.memo[mk]  # do not poison later lookups with a failure
            raise
        self.memo[mk] = L
        return L

    def _named(self, nid, arg_layouts):
        d = self.types[nid]
        (gcount, dterms), variants, info = d[1], d[2], d[3]
        if gcount and not arg_layouts:
            raise LayoutError('generic type %x used without arguments' % nid)

        scope = (gcount, dterms, list(arg_layouts))

        def field_layout(fty):
            F = self.of(fty, scope)
            if F.kind == 'impl':
                raise LayoutError('field of type %x is a trait witness, not a value' % nid)
            return F

        fls = [[field_layout(f) for f in v] for v in variants]
        orders = info['orders']
        align = max([1, info['align'] or 1] + [f.align for v in fls for f in v])
        tag = None
        start = 0
        if len(variants) > 1:
            n = len(variants)
            tsize = 1 if n <= 0x100 else 2 if n <= 0x10000 else 4
            tag = (0, tsize)
            start = tsize
            align = max(align, tsize)
        outv = []
        size = start
        for vi, v in enumerate(fls):
            order = orders[vi] if vi < len(orders) and orders[vi] else list(range(len(v)))
            offs = [0] * len(v)
            pos = start
            for fi in order:
                pos = up(pos, v[fi].align)
                offs[fi] = pos
                pos += v[fi].size
            size = max(size, pos)
            outv.append([(offs[fi], v[fi], variants[vi][fi]) for fi in range(len(v))])
        return Layout(up(size, align), align, variants=outv, tag=tag, kind='enum' if tag else 'struct')

def as_scope(scope):
    if isinstance(scope, tuple) and len(scope) == 3 and isinstance(scope[0], int):
        return scope
    return (0, scope, [])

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

# NOTES
# - Niche packing (Option<NonNull<T>> as one word) is not done. Library code that retypes such
#   values between representations would break; refuse-or-test before relying on it (M2 risk).
# - Explicit discriminants (info['disc']) only matter for `as` casts of enums; the tag stores
#   the variant index, which is what VariantOf / VariantAt / Switch use.
