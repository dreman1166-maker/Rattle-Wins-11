#!/usr/bin/env python3
"""concrete.py - concrete values of MIR terms, for whole-program monomorphization (M2).

Follows upstream backend/abi/layout/src/evaluate.rt + parts.rt and the interpreter's
read_callee (see docs/upstream/generics.md sections 2.1-2.3, 6.1):
  * an item's Generics = (parameter_count, terms); TermIndex i < parameter_count is a
    parameter, else terms[i - parameter_count]; a term refers only to lower indices;
  * concrete values are hashable tuples:
      ('S', scalar)  scalars, Usize folded to Int(U64), Isize to Int(I64)
      ('Arr', c, n)  ('Simd', c, n)  ('MU', c)
      ('Inst', type_id, (args...))   ('Const', n)   ('Wit', impl_id, (args...))
  * environments are lazy, so terms nothing uses are never evaluated (upstream skips them
    with unused_terms; evaluating them eagerly can recurse without end through impls).
"""

class ConcreteError(Exception):
    pass

MAX_DEPTH = 128  # max_type_depth of the shipped files

def canon_scalar(ty):
    if ty == 'Usize':
        return ('S', 'Int(U64)')
    if ty == 'Isize':
        return ('S', 'Int(I64)')
    return ('S', ty)

class Program:
    """types: id -> Type declaration; impls: id -> Impl declaration (full decode)."""
    def __init__(self, types, impls):
        self.types, self.impls = types, impls

    def env(self, generics, args, depth=MAX_DEPTH):
        return Env(self, generics, args, depth)

    def part(self, wit, k, depth):
        if wit[0] != 'Wit':
            raise ConcreteError('part of a non-witness %r' % (wit,))
        if depth <= 0:
            raise ConcreteError('part: too deep')
        imp = self.impls.get(wit[1])
        if imp is None:
            raise ConcreteError('no Impl declaration %x' % wit[1])
        if k >= len(imp['parts']):
            raise ConcreteError('impl %x has no part %d' % (wit[1], k))
        return self.env(imp['generics'], wit[2], depth - 1)[imp['parts'][k]]

    def method(self, wit, trait, idx):
        """-> (function id, concrete args) of method idx of the impl that wit names."""
        if wit[0] != 'Wit':
            raise ConcreteError('method of a non-witness %r' % (wit,))
        imp = self.impls.get(wit[1])
        if imp is None:
            raise ConcreteError('no Impl declaration %x' % wit[1])
        if imp['trait'] != trait:
            raise ConcreteError('impl %x is for trait %x, not %x' % (wit[1], imp['trait'], trait))
        if len(wit[2]) != imp['generics'][0]:
            raise ConcreteError('witness of impl %x is not whole' % wit[1])
        if idx >= len(imp['methods']):
            raise ConcreteError('impl %x has no method %d' % (wit[1], idx))
        fid, margs = imp['methods'][idx]
        E = self.env(imp['generics'], wit[2])
        return fid, tuple(E[a] for a in margs)

class Env:
    def __init__(self, prog, generics, args, depth=MAX_DEPTH):
        self.prog = prog
        self.gcount, self.terms = generics
        self.args = tuple(args)
        self.depth = depth
        if len(self.args) != self.gcount:
            raise ConcreteError('%d generic args for %d parameters' % (len(self.args), self.gcount))
        self.memo = {}

    def __getitem__(self, i):
        if i < self.gcount:
            return self.args[i]
        if i in self.memo:
            v = self.memo[i]
            if v is None:
                raise ConcreteError('term %d depends on itself' % i)
            return v
        j = i - self.gcount
        if j >= len(self.terms):
            raise ConcreteError('term %d out of range (%d params + %d terms)' % (i, self.gcount, len(self.terms)))
        self.memo[i] = None
        try:
            v = self.eval(self.terms[j])
        except Exception:
            del self.memo[i]
            raise
        self.memo[i] = v
        return v

    def ty(self, ty):
        """Concrete value of a MIR Ty string."""
        if ty.startswith('Term('):
            return self[int(ty[5:-1])]
        return canon_scalar(ty)

    def eval(self, t):
        k = t[0]
        if k == 'Type':
            return self.ty(t[1])
        if k == 'FixedArray':
            return ('Arr', self.ty(t[1]), t[2])
        if k == 'FixedSimd':
            return ('Simd', self.ty(t[1]), t[2])
        if k == 'MaybeUninit':
            return ('MU', self.ty(t[1]))
        if k == 'Named':
            return ('Inst', t[1], tuple(self[a] for a in t[2]))
        if k == 'Const':
            return ('Const', t[1])
        if k in ('Array', 'Simd'):
            n = self[t[2]]
            if n[0] != 'Const':
                raise ConcreteError('array length %r is not a Const' % (n,))
            return ('Arr' if k == 'Array' else 'Simd', self[t[1]], n[1])
        if k == 'Impl':
            return ('Wit', t[1], tuple(self[a] for a in t[2]))
        if k == 'Apply':
            w = self[t[1]]
            if w[0] != 'Wit':
                raise ConcreteError('Apply to a non-witness %r' % (w,))
            return ('Wit', w[1], w[2] + tuple(self[a] for a in t[2]))
        if k == 'Part':
            return self.prog.part(self[t[1]], t[2], self.depth)
        raise ConcreteError('term %r' % (t,))

def short(c):
    """A short readable form of a concrete value, for comments and errors."""
    k = c[0]
    if k == 'S':
        return c[1].replace('Int(', '').replace(')', '').lower()
    if k == 'Const':
        return str(c[1])
    if k in ('Arr', 'Simd'):
        return '[%s;%d]' % (short(c[1]), c[2])
    if k == 'MU':
        return 'MU<%s>' % short(c[1])
    tag = 'T' if k == 'Inst' else 'W'
    return '%s%x<%s>' % (tag, c[1] & 0xffff, ','.join(short(a) for a in c[2]))
