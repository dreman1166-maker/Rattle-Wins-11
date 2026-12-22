#!/usr/bin/env python3
"""cgen.py - Stage-1 backend: whole-program Rattle MIR -> typed C in many translation units.

mir2c.py's own lowering keeps every value in one 208-byte rv_t, which is right for the small
differential tests and hopeless for the compiler itself (208k functions). This backend reuses
mir2c's monomorphizer (Gen: instances, witnesses, tables, statics, layouts) and only changes
what a function body looks like in C:
  * a scalar local is a C unsigned integer of its width (bool uint8_t; pointers uint64_t; floats
    their bits), a u128/i128 is w16 {lo, hi}, an aggregate of N bytes is struct BN { uint8_t b[N]; },
    and a value of no bytes has no C form at all;
  * scalars are passed and returned by value, aggregates by address: a callee only reads its
    arguments (a parameter it assigns is copied first) and writes *ret once, as it returns. MIR
    locals have no address, so nothing else can see or change them during the call;
  * WithStorage is a C array of the enclosing block.
The rare operations (128-bit, floats, system calls) call runtime/rattle_fast_rt.c, which wraps
the tested rv_t routines of rattle_win_rt.h.

usage: cgen.py [--shims antt.shims] [--keep-going] MIR LIBDIR OUTDIR [DEP.bodies ...]
Writes OUTDIR/u_NNNN.c, data.c, names.txt (C name -> Rattle path) and report.json.
Exit 3 if any function was refused (all of them are listed in the report).
"""
import sys, os, re, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mirdump as M
import mir2c as G
import layout as LAY
import concrete as CC
from mir2c import Unsupported, ty_info, SHIMS, RUNTIME_SYSCALLS, INPUT_BOUNDS, UNREACHABLE_INTRINSICS

CT = {'b': 'uint8_t', '1': 'uint8_t', '2': 'uint16_t', '4': 'uint32_t', 'f': 'uint32_t',
      '8': 'uint64_t', 'd': 'uint64_t', 'p': 'uint64_t', 'X': 'w16'}
SZ = {'b': 1, '1': 1, '2': 2, '4': 4, 'f': 4, '8': 8, 'd': 8, 'p': 8, 'X': 16, 'u': 0}
ST = {'1': 'int8_t', '2': 'int16_t', '4': 'int32_t', '8': 'int64_t'}
TAG_CT = {1: 'uint8_t', 2: 'uint16_t', 4: 'uint32_t', 8: 'uint64_t'}
M64 = (1 << 64) - 1
UNIT_BYTES = 700_000          # C text per translation unit
SMALL = 700                   # bytes of C text up to which a function is copied into its users' units

def ctype(t):
    return 'B%d' % t[1] if t[0] == 'A' else CT[t[0]]

def void(t):
    return t[1] == 0          # unit, and aggregates of no bytes

def shim_symbols(path):
    """Path of each facade function (its symbol spells it) -> (symbol, [C parameter types], C result type)."""
    out = {}
    base = {'usize': 'uint64_t', 'u64': 'uint64_t', 'u32': 'uint32_t', 'bool': 'uint8_t', 'u8': 'uint8_t'}
    def cty(t):
        t = t.strip()
        if t.startswith(('*', 'Box<')):
            return 'uint64_t'
        if t == '()':
            return 'void'
        if t.startswith('Slice<'):
            return 'B16'
        if t in base:
            return base[t]
        raise SystemExit('cgen: shim type %r' % t)
    for m in re.finditer(r'^unsafe extern "C" fn (rattle_shim_(\w+)_[0-9a-f]{16})\((.*)\) -> (.*) \{$', open(path).read(), re.M):
        ps = [cty(p.split(':', 1)[1]) for p in m.group(3).split(', ') if p]
        out[re.sub(r'_([0-9a-f]{2})', lambda x: chr(int(x.group(1), 16)), m.group(2))] = (m.group(1), ps, cty(m.group(4)))
    return out

class Fast(G.Gen):
    def __init__(self, mir, names, shims=None):
        super().__init__(mir, names)
        self.shims = shims or {}
        self.shims_used = {}
        self.sigs = {}
        self.sys_used = {}

    # ---- types and values: a type is (cls, bytes); a value is (C expression, cls, bytes), and an
    # aggregate's expression is always an lvalue
    def typ(self, ty, env):
        cls = ty_info(ty, env)[0]
        return ('A', self.layout(ty, env).size) if cls == 'A' else (cls, SZ[cls])

    def sig(self, key):
        """([parameter types], result type) of an instance."""
        s = self.sigs.get(key)
        if s is None:
            f = self.func(key[0])[1]
            try:
                env = self.prog.env(f['generics'], key[1])
            except CC.ConcreteError as e:
                raise Unsupported('instantiate: %s' % e)
            s = self.sigs[key] = ([self.typ(t, env) for t in f['params']], self.typ(f['result'], env))
        return s

    @staticmethod
    def proto(name, sig, names=None):
        ps, r = sig
        out = [] if r[0] != 'A' or void(r) else ['%s* ret' % ctype(r)]
        for i, p in enumerate(ps):
            if not void(p):
                out.append('const %s* p%d' % (ctype(p), i) if p[0] == 'A' else '%s %s%d' % (ctype(p), 'l' if names else 'p', i))
        return '%s %s(%s)' % ('void' if void(r) or r[0] == 'A' else ctype(r), name, ', '.join(out) or 'void')

    def fresh(self, stem):
        self.tmp += 1
        return '%s%d' % (stem, self.tmp)

    def val(self, op, ctx, ind):
        if op[0] == 'Copy':
            i = op[1]
            c, n = ctx['t'][i]
            return (ctx['at'].get(i) or 'l%d' % i, c, n)
        c, n = self.typ(op[1], ctx['env'])
        bits = op[2]
        if n == 0:
            return ('0', c, 0)
        if c == 'X':
            k = self.fresh('k')
            self.emit('w16 %s = {%dULL, %dULL};' % (k, bits & M64, (bits >> 64) & M64), ind)
            return (k, c, n)
        if c == 'A':
            k = self.fresh('k')
            self.emit('B%d %s = {{%s}};' % (n, k, ', '.join(str(b) for b in (bits & ((1 << (8 * min(n, 16))) - 1)).to_bytes(min(n, 16), 'little'))), ind)
            return (k, c, n)
        bits &= (1 << (8 * n)) - 1
        return ('%dU%s' % (bits, 'LL' if n == 8 else '') if n >= 4 else '(%s)%d' % (CT[c], bits), c, n)

    def conv(self, v, t, ind):
        """v as type t: the same bytes. Scalars of different widths zero-extend or truncate, as
        the rv_t runtime did; anything else must agree in size."""
        e, c, n = v
        if (c, n) == t or n == 0 and t[1] == 0:
            return v
        if c not in 'AX' and t[0] not in 'AX' and n and t[1]:
            return ('(%s)(%s)' % (CT[t[0]], e),) + t
        if n != t[1]:
            raise Unsupported('a %s of %d bytes used as a %s of %d' % (c, n, t[0], t[1]))
        if c not in 'AX':
            k = self.fresh('k')
            self.emit('%s %s = %s;' % (CT[c], k, e), ind)
            e = k
        return ('(*(%s*)&%s)' % (ctype(t), e),) + t

    def u64(self, op, ctx, ind):
        return self.conv(self.val(op, ctx, ind), ('8', 8), ind)[0]

    def set(self, dst, v, ctx, ind):
        t = ctx['t'][dst]
        if not void(t):
            self.emit('l%d = %s;' % (dst, self.conv(v, t, ind)[0]), ind)

    def scalar(self, dst, e, ctx, ind, cls='8'):
        """dst = the scalar C expression e (a uint64_t unless cls says otherwise)."""
        self.set(dst, (e, cls, SZ[cls]), ctx, ind)

    def args(self, vals, types, ind):
        out = []
        for v, t in zip(vals, types):
            e = self.conv(v, t, ind)[0]
            if not void(t):
                out.append('&' + e if t[0] == 'A' else e)
        return out

    def call(self, target, sig, dst, vals, ctx, ind):
        """Emit a call of the C function `target` with signature sig into local dst."""
        ps, r = sig
        if len(ps) != len(vals):
            raise Unsupported('call of %d parameters with %d arguments' % (len(ps), len(vals)))
        ax = self.args(vals, ps, ind)
        t = ctx['t'][dst]
        if void(r):
            self.emit('%s(%s);' % (target, ', '.join(ax)), ind)
            if not void(t):
                raise Unsupported('no result into a local of %d bytes' % t[1])
        elif r[0] == 'A':
            if t == r:
                self.emit('%s(%s);' % (target, ', '.join(['&l%d' % dst] + ax)), ind)
            else:
                k = self.fresh('k')
                self.emit('%s %s; %s(%s);' % (ctype(r), k, target, ', '.join(['&' + k] + ax)), ind)
                self.set(dst, (k,) + r, ctx, ind)
        else:
            if void(t):
                self.emit('%s(%s);' % (target, ', '.join(ax)), ind)
            else:
                self.set(dst, ('%s(%s)' % (target, ', '.join(ax)),) + r, ctx, ind)

    # ---- places
    def addr(self, pl, ctx, ind):
        """(C expression of the address, Layout) of a place."""
        env = ctx['env']
        e, off, L = self.u64(pl[1], ctx, ind), 0, self.layout(pl[2], env)
        for pr in pl[3]:
            k = pr[0]
            if k == 'Field':
                var, idx = pr[1], pr[2]
                if var >= len(L.variants) or idx >= len(L.variants[var]):
                    raise Unsupported('field %d.%d of %r' % (var, idx, L))
                foff, L, _ = L.variants[var][idx]
                off += foff
            elif k in ('Element', 'Further'):
                if k == 'Element':
                    if L.elem is None:
                        raise Unsupported('element projection on non-array %r' % (L,))
                    L = L.elem
                v = self.val(pr[1], ctx, ind)
                if v[2] != 8:
                    raise Unsupported('index of %d bytes' % v[2])
                e = '%s + %s * %dULL' % (e, self.conv(v, ('8', 8), ind)[0], L.size)
            elif k != 'Unaligned':
                raise Unsupported('projection %r' % (k,))
        return ('(%s + %dULL)' % (e, off) if off else '(%s)' % e), L

    def at(self, base, off, F, t, ind):
        """The field at `off` of the aggregate lvalue `base`, as type t."""
        if t[1] == 0:
            return ('0',) + t
        if t[0] != 'A' and F.size != t[1]:
            raise Unsupported('a field of %d bytes as %r' % (F.size, t))
        return ('(*(%s*)(%s.b + %d))' % (ctype(t), base, off),) + t

    # ---- instances
    def callee_name(self, fid, cargs):
        c = self.use_instance(fid, cargs)
        if c is None:
            raise Unsupported('call to %s (%s): no body in the crate or the library .rtb files' % (self.names.get(fid), hex(fid)))
        return c

    def dyn_site(self, fr, nargs, atypes, rtype):
        self.dyn_sites.append({'fr': fr, 'env': self.cur_env, 'key': self.current, 'nargs': nargs,
                               'sig': (tuple(atypes), rtype), 'seen': 0, 'cases': []})
        return len(self.dyn_sites) - 1

    def stmt(self, s, ctx, ind):
        k = s[0]
        T, env = ctx['t'], ctx['env']
        if k == 'Assign':
            self.rvalue(s[1], s[2], ctx, ind)
        elif k == 'Call':
            dst, fr, vals = s[1], s[2], [self.val(a, ctx, ind) for a in s[3]]
            if fr[0] == 'Indirect':
                ats = [v[1:] for v in vals]
                p = self.proto('(*)', (ats, T[dst]))
                self.call('((%s)(uintptr_t)%s)' % (p, self.u64(fr[1], ctx, ind)), (ats, T[dst]), dst, vals, ctx, ind)
                return
            top = self.table_operand(fr)
            if top is not None:
                ats = [v[1:] for v in vals]
                n = self.dyn_site(fr, len(vals), ats, T[dst])
                tv = ('rt_table_id(%s)' % self.u64(top, ctx, ind), '8', 8)
                self.call('dyn_%d' % n, ([('8', 8)] + ats, T[dst]), dst, [tv] + vals, ctx, ind)
                return
            fid, cargs = self.callee(fr, env)
            name = self.names.get(fid)
            if name in SHIMS and fid not in self.crate_ids:
                self.boundary(SHIMS[name][0], dst, vals, s[3], ctx, ind)
            elif self.shims and self.func(fid) is None and self.funcs[self.current[0]][0] in self.shims:
                # a foreign item is called only by the wrapper that has its path
                self.foreign(self.funcs[self.current[0]][0], dst, vals, ctx, ind)
            else:
                c = self.callee_name(fid, cargs)
                self.call(c, self.sig((fid, cargs)), dst, vals, ctx, ind)
        elif k == 'Vector':
            self.vector(s[1], s[2], ctx, ind)
        elif k == 'Bulk':
            dst, op = s[1], s[2]
            if op not in (0, 1, 2, 3) or len(s[3]) != 3:
                raise Unsupported('bulk op %r with %d operands' % (op, len(s[3])))
            p, q, n = self.u64(s[3][0], ctx, ind), self.conv(self.val(s[3][1], ctx, ind), ('8', 8), ind)[0], self.u64(s[3][2], ctx, ind)
            if op == 3:
                self.set(dst, ('rt_compare(%s, %s, %s)' % (p, q, n), '1', 1), ctx, ind)
            elif op == 2:
                self.emit('rt_fill(%s, %s, %s);' % (p, q, n), ind)
            else:
                self.emit('rt_%s(%s, %s, %s);' % (('move', 'copy')[op], p, q, n), ind)
        elif k == 'Store':
            a, L = self.addr(s[1], ctx, ind)
            v = self.val(s[2], ctx, ind)
            if v[2] != L.size:
                raise Unsupported('store of %d bytes into a place of %d' % (v[2], L.size))
            if v[2]:
                self.emit('*(%s*)(uintptr_t)%s = %s;' % (ctype(v[1:]), a, v[0]), ind)
        elif k == 'Cond':
            self.emit('if (%s) {' % self.val(s[1], ctx, ind)[0], ind)
            self.body(s[2], ctx, ind + 1)
            self.emit('} else {', ind)
            self.body(s[3], ctx, ind + 1)
            self.emit('}', ind)
        elif k == 'Switch':
            v = self.val(s[1], ctx, ind)
            if v[1] == 'X':
                kw = 'if'
                for arm in s[2]:
                    self.emit('%s (%s) {' % (kw, ' || '.join('(%s.lo == %dULL && %s.hi == %dULL)' % (v[0], key & M64, v[0], key >> 64)
                                                              for key in arm[1]) or '0'), ind)
                    self.body(arm[2], ctx, ind + 1)
                    self.emit('}', ind)
                    kw = 'else if'
                self.emit('else {' if s[2] else '{', ind)
                self.body(s[3], ctx, ind + 1)
                self.emit('}', ind)
                return
            if v[1] == 'A':
                raise Unsupported('switch on an aggregate')
            self.emit('switch (%s) {' % (v[0] if v[2] else '0'), ind)
            for arm in s[2]:
                self.emit(' '.join('case %d%s:' % (key & ((1 << (8 * max(v[2], 1))) - 1), 'ULL' if v[2] == 8 else 'U') for key in arm[1]) + ' {', ind)
                self.body(arm[2], ctx, ind + 1)
                self.emit('break; }', ind)
            self.emit('default: {', ind)
            self.body(s[3], ctx, ind + 1)
            self.emit('break; }', ind)
            self.emit('}', ind)
        elif k in ('Block', 'Loop'):
            # an Exit is always a goto (see mir2c.stmt): to the end of a Block, to the head of a Loop
            ctx['labels'] += 1
            e = [k, ctx['labels'], False]
            ctx['depth'].append(e)
            if k == 'Block':
                self.emit('{', ind)
                self.body(s[1], ctx, ind + 1)
                self.emit('b%d:; }' % e[1] if e[2] else '}', ind)
            else:
                self.emit('for (;;) { h%d:;' % e[1], ind)
                self.body(s[1], ctx, ind + 1)
                self.emit('}', ind)
            ctx['depth'].pop()
        elif k == 'Exit':
            if s[1] >= len(ctx['depth']):
                raise Unsupported('exit %d beyond nesting' % s[1])
            e = ctx['depth'][len(ctx['depth']) - 1 - s[1]]
            e[2] = True
            self.emit('goto %s%d;' % ('b' if e[0] == 'Block' else 'h', e[1]), ind)
        elif k == 'Return':
            r = ctx['ret']
            v = self.val(s[1], ctx, ind)
            if void(r):
                self.emit('return;', ind)
            else:
                e = self.conv(v, r, ind)[0]
                self.emit('*ret = %s; return;' % e if r[0] == 'A' else 'return %s;' % e, ind)
        elif k == 'WithStorage':
            L = self.layout(s[2], env)
            st = self.fresh('st')
            self.emit('{ __declspec(align(%d)) uint8_t %s[%d];' % (max(L.align, 1), st, max(L.size, 1)), ind)
            self.scalar(s[1], '(uint64_t)(uintptr_t)%s' % st, ctx, ind + 1)
            self.body(s[3], ctx, ind + 1)
            self.emit('}', ind)
        elif k == 'Unreachable':
            self.emit('rt_die("unreachable");', ind)
        elif k == 'Abort':
            self.emit('rt_die("abort");', ind)
        else:
            raise Unsupported('statement %s' % k)

    def boundary(self, fn, dst, vals, ops, ctx, ind):
        """The std functions that mir2c binds to the runtime (SHIMS), with the same meaning."""
        t = ctx['t'][dst]
        def byte0(v):
            return '0' if v[2] == 0 else '%s.b[0]' % v[0] if v[1] == 'A' else '(uint8_t)(%s)' % v[0]
        def zero():
            if not void(t):
                self.emit('memset(&l%d, 0, sizeof l%d);' % (dst, dst), ind)
        def put(e):
            if t[0] == 'A':
                zero()
                if t[1]:
                    self.emit('l%d.b[0] = %s;' % (dst, e), ind)
            else:
                self.scalar(dst, e, ctx, ind, '1')
        if fn == 'rt_call_exit':
            self.emit('rt_exit(%s);' % (byte0(vals[0]) if vals[0][1] == 'A' else vals[0][0]), ind)
        elif fn == 'rt_call_failed_operator':
            self.emit('rt_die("checked operator failed");', ind)
        elif fn in ('rt_call_enter_main', 'rt_call_stdout', 'rt_call_exitcode_success', 'rt_call_drop'):
            zero()
        elif fn == 'rt_call_leave_main':
            put(byte0(vals[0]))
        elif fn == 'rt_call_exitcode_to_u8':
            put(byte0(vals[-1]))
        elif fn == 'rt_call_as_bytes':
            self.set(dst, vals[-1], ctx, ind)
        elif fn == 'rt_call_write_all':
            v = vals[-1]
            if v[2] != 16:
                raise Unsupported('write_all of a %d-byte slice' % v[2])
            self.emit('rt_print(*(uint64_t*)(%s.b), *(uint64_t*)(%s.b + 8));' % (v[0], v[0]), ind)
            zero()
        elif fn == 'rt_call_report':
            v, L = vals[-1], self.layout(self.local_type(ops[-1], ctx), ctx['env'])
            if not L.tag or not L.variants[0] or L.variants[0][0][1].size > 1:
                raise Unsupported('report of %r' % (L,))
            off, F, _ = L.variants[0][0]
            ok = '%s.b[%d]' % (v[0], off) if F.size else '0'
            put('(%s.b[%d] ? 1 : %s)' % (v[0], L.tag[0], ok))
        else:
            raise Unsupported('boundary %s' % fn)

    def foreign(self, name, dst, vals, ctx, ind):
        """A call into antt's facade through its extern "C" shim: a value of an opaque type is one
        pointer (a Rust Box), a reference to one the address of that pointer, and a slice or str
        crosses as its address and length; Slice<T> comes back as a 16-byte struct."""
        sym, ps, r = self.shims[name]
        ax = []
        for v in vals:
            if v[2] == 16 and v[1] == 'A':
                ax += ['*(uint64_t*)(%s.b)' % v[0], '*(uint64_t*)(%s.b + 8)' % v[0]]
            elif v[2] in (1, 4, 8):
                cls = {1: '1', 4: '4', 8: '8'}[v[2]]
                ax.append(self.conv(v, (cls, v[2]), ind)[0])
            elif v[2]:
                raise Unsupported('shim %s: argument of %d bytes' % (name, v[2]))
            if v[2]:
                want = ps[len(ax) - 1] if len(ax) <= len(ps) else None
                have = 'uint64_t' if v[2] in (8, 16) else CT[{1: '1', 4: '4'}[v[2]]]
                if want != have:
                    raise Unsupported('shim %s: argument %d is %s, passed as %s' % (name, len(ax), want, have))
        if len(ax) != len(ps):
            raise Unsupported('shim %s: %d C arguments for %d' % (name, len(ax), len(ps)))
        self.shims_used[name] = sym
        e = '%s(%s)' % (sym, ', '.join(ax))
        if r == 'void':
            if not void(ctx['t'][dst]):
                raise Unsupported('shim %s returns nothing' % name)
            self.emit(e + ';', ind)
        elif r == 'B16':
            k = self.fresh('k')
            self.emit('B16 %s = %s;' % (k, e), ind)
            self.set(dst, (k, 'A', 16), ctx, ind)
        else:
            cls = {'uint64_t': '8', 'uint32_t': '4', 'uint8_t': '1'}[r]
            if ctx['t'][dst][1] != SZ[cls]:
                raise Unsupported('shim %s returns %s into %r' % (name, r, ctx['t'][dst]))
            self.set(dst, (e, cls, SZ[cls]), ctx, ind)

    # ---- arithmetic
    def binary(self, dst, rv, ctx, ind):
        env = ctx['env']
        op = rv[1]
        name, mode = op[0], (op[1] if len(op) > 1 else 'Strict')
        cls, bits, sg = ty_info(rv[2], env)
        a, b = self.val(rv[3], ctx, ind), self.val(rv[4], ctx, ind)
        cmp_ = {'Eq': '==', 'Ne': '!=', 'Lt': '<', 'Le': '<=', 'Gt': '>', 'Ge': '>='}.get(name)
        if cls in G.FLOAT_CLS:
            if name not in G.FBINOPS or mode not in G.FLOAT_MODES or b[1] != cls:
                raise Unsupported('binary op %s(%s) on %r' % (name, mode, rv[2]))
            self.scalar(dst, 'x_fbinary(%s, %d, %s, %s)' % (G.FBINOPS[name], cls == 'd', a[0], b[0]), ctx, ind)
            return
        if name not in G.BINOPS:
            raise Unsupported('binary op %s' % name)
        shift = name in ('Shl', 'Shr', 'RotateLeft', 'RotateRight')
        if shift:
            bcls, bbits, bsg = ty_info(self.local_type(rv[4], ctx), env)
            if bcls not in G.INT_CLS:
                raise Unsupported('binary op %s by a %r amount' % (name, bcls))
        if cls == 'X':
            if name in ('Min', 'Max') and mode != 'Strict' or mode not in G.MODE_INDEX:
                raise Unsupported('binary op %s(%s) on %r' % (name, mode, rv[2]))
            if not shift:
                bbits, bsg = bits, sg
            if b[1] != 'X':
                b = ('x_wide(%s)' % b[0], 'X', 16)
            e = 'x_binary128(%s, %d, %d, %s, %s, %d, %d)' % (G.BINOPS[name], G.MODE_INDEX[mode], sg, a[0], b[0], bbits, bsg)
            self.set(dst, (e, 'X', 16) if not cmp_ else ('(uint8_t)%s.lo' % e, 'b', 1), ctx, ind)
            return
        if cls in ('A', 'u'):
            raise Unsupported('binary op %s on %r' % (name, rv[2]))
        if cls in 'bp' and not (cmp_ or name in ('BitAnd', 'BitOr', 'BitXor')):
            raise Unsupported('binary op %s on %r' % (name, rv[2]))
        t = (cls, SZ[cls])
        U, bits = CT[cls], 8 * SZ[cls]
        x = self.conv(a, t, ind)[0]
        if shift:
            lo = b[0] + '.lo' if bcls == 'X' else b[0]
            if name.startswith('Rotate'):
                self.set(dst, ('(%s)rt_rot%s(%d, %s, (uint32_t)%s)' % (U, 'lr'[name == 'RotateRight'], bits, x, lo),) + t, ctx, ind)
                return
            if mode not in ('Strict', 'Wrapping'):
                raise Unsupported('binary op %s(%s) on %r' % (name, mode, rv[2]))
            if mode == 'Strict' and rv[4][0] == 'Copy':
                # a negative amount sign-extends to a huge one, so one unsigned comparison is enough
                wide = '(uint64_t)(int64_t)(%s)%s' % (ST[bcls], b[0]) if bsg and bcls != 'X' else lo
                self.emit('if (%s%s >= %d) rt_die("shift out of range");' % (b[0] + '.hi || ' if bcls == 'X' else '', wide, bits), ind)
            elif mode == 'Strict' and not 0 <= rv[4][2] < bits:
                self.emit('rt_die("shift out of range");', ind)
            n = '((uint32_t)%s & %d)' % (lo, bits - 1)
            e = '(%s)(%s << %s)' % (U, x, n) if name == 'Shl' else '(%s)((%s)%s >> %s)' % (U, ST[cls] if sg else U, x, n)
            self.set(dst, (e,) + t, ctx, ind)
            return
        y = self.conv(b, t, ind)[0]
        if cmp_:
            c = '(%s)' % ST[cls] if sg else ''
            self.set(dst, ('(uint8_t)(%s%s %s %s%s)' % (c, x, cmp_, c, y), 'b', 1), ctx, ind)
        elif name in ('BitAnd', 'BitOr', 'BitXor'):
            self.set(dst, ('(%s)(%s %s %s)' % (U, x, {'BitAnd': '&', 'BitOr': '|', 'BitXor': '^'}[name], y),) + t, ctx, ind)
        elif name in ('Min', 'Max'):
            if mode != 'Strict':
                raise Unsupported('binary op %s(%s)' % (name, mode))
            c = '(%s)' % ST[cls] if sg else ''
            self.set(dst, ('(%s%s %s %s%s ? %s : %s)' % (c, y, '<' if name == 'Min' else '>', c, x, y, x),) + t, ctx, ind)
        elif name in ('Div', 'Rem'):
            self.set(dst, ('(%s)rt_%s(%d, %d, %d, %s, %s)' % (U, name.lower(), bits, sg, G.MODE_INDEX.get(mode, 0), x, y),) + t, ctx, ind)
        else:
            sym = {'Add': '+', 'Sub': '-', 'Mul': '*'}[name]
            # C would multiply two uint16_t as signed ints, whose overflow is undefined
            wx = '(uint32_t)' + x if bits < 32 else x
            if mode == 'Wrapping':
                self.set(dst, ('(%s)(%s %s %s)' % (U, wx, sym, y),) + t, ctx, ind)
            elif mode == 'Saturating':
                self.set(dst, ('(%s)rt_sat(%s, %d, %d, %s, %s)' % (U, G.BINOPS[name], bits, sg, x, y),) + t, ctx, ind)
            else:
                r = self.fresh('r')
                self.emit('%s %s = (%s)(%s %s %s);' % (U, r, U, wx, sym, y), ind)
                if name == 'Mul':
                    bad = 'rt_mulbad(%d, %d, %s, %s)' % (bits, sg, x, y)
                elif sg:
                    bad = '(%s)(((%s ^ %s) & (%s ^ %s))) < 0' % (ST[cls], x, r if name == 'Add' else y, y if name == 'Add' else x, r)
                else:
                    bad = '%s < %s' % ((r, x) if name == 'Add' else (x, y))
                self.emit('if (%s) rt_die("%s overflow");' % (bad, name.lower()), ind)
                self.set(dst, (r,) + t, ctx, ind)

    def unary(self, dst, rv, ctx, ind):
        op = rv[1]
        name = op if isinstance(op, str) else op[0]
        cls, bits, sg = ty_info(rv[2], ctx['env'])
        x = self.val(rv[3], ctx, ind)[0]
        if cls in G.FLOAT_CLS:
            fmode = op[1] if not isinstance(op, str) else 'Strict'
            fop = {'Neg': 'OPF_NEG', 'Abs': 'OPF_ABS', 'IsNan': 'OPF_ISNAN', 'Sqrt': 'OPF_SQRT'}.get(name)
            if name == 'ToWhole' and fmode in G.FLOAT_MODES and op[2] in (0, 1, 2, 3, 4):
                self.scalar(dst, 'x_ftowhole(%d, %d, %s)' % (cls == 'd', op[2], x), ctx, ind)
            elif fop and fmode in G.FLOAT_MODES:
                self.scalar(dst, 'x_funary(%s, %d, %s)' % (fop, cls == 'd', x), ctx, ind)
            else:
                raise Unsupported('unary op %r on %r' % (op, rv[2]))
        elif cls == 'X':
            if name == 'Not':
                k = self.fresh('k')
                self.emit('w16 %s = {~%s.lo, ~%s.hi};' % (k, x, x), ind)
                self.set(dst, (k, 'X', 16), ctx, ind)
            elif name in G.UNOPS_INT or name == 'Abs' and op[1] == 'Wrapping' and sg:
                self.set(dst, ('x_unary128(%s, %d, %s)' % (G.UNOPS_INT.get(name, 'OPU_ABS'), sg, x), 'X', 16), ctx, ind)
            else:
                raise Unsupported('unary op %s on %r' % (op, rv[2]))
        elif name == 'Not' and cls in ('b', '1', '2', '4', '8'):
            self.set(dst, ('(%s)%s%s' % (CT[cls], '!' if cls == 'b' else '~', x), cls, SZ[cls]), ctx, ind)
        elif cls in ('1', '2', '4', '8') and (name in G.UNOPS_INT or name == 'Abs' and op[1] == 'Wrapping' and sg):
            self.set(dst, ('(%s)rt_unary(%s, %d, %d, %s)' % (CT[cls], G.UNOPS_INT.get(name, 'OPU_ABS'), bits, sg, x), cls, SZ[cls]), ctx, ind)
        else:
            raise Unsupported('unary op %r on %r' % (op, rv[2]))

    def cast(self, dst, rv, ctx, ind):
        k, env = rv[0], ctx['env']
        fty, tty, src = rv[-3], rv[-2], rv[-1]
        (f, fb, fs), (t, tb, ts) = ty_info(fty, env), ty_info(tty, env)
        v = self.val(src, ctx, ind)
        if k in ('SaturatingCast', 'BitCast', 'RoundingCast') or f in G.FLOAT_CLS or t in G.FLOAT_CLS:
            if k == 'RoundingCast' and rv[1] not in G.FLOAT_MODES:
                raise Unsupported('RoundingCast(%s)' % rv[1])
            if k == 'RoundingCast' and f in G.FLOAT_CLS and t in G.FLOAT_CLS:
                self.scalar(dst, 'x_f2f(%d, %d, %s)' % (f == 'd', t == 'd', v[0]), ctx, ind)
            elif k == 'RoundingCast' and f in G.INT_CLS and t in G.FLOAT_CLS:
                self.scalar(dst, 'x_i2f(%d, %d, %d, %s)' % (fb, fs, t == 'd', v[0] if f == 'X' else 'x_wide(%s)' % v[0]), ctx, ind)
            elif k == 'SaturatingCast' and f in G.FLOAT_CLS and t in ('1', '2', '4', '8'):
                self.scalar(dst, 'x_f2i_sat(%d, %d, %d, %s)' % (f == 'd', tb, ts, v[0]), ctx, ind)
            elif k == 'BitCast' and (f, t) in (('f', '4'), ('d', '8'), ('4', 'f'), ('8', 'd')) and not fs and not ts:
                self.set(dst, v, ctx, ind)
            else:
                raise Unsupported('%s from %r to %r' % (k, fty, tty))
            return
        if 'A' in (f, t) or 'u' in (f, t) or 'X' in (f, t) and 'p' in (f, t):
            raise Unsupported('%s from %r to %r' % (k, fty, tty))
        if f == 'X':
            self.set(dst, v if t == 'X' else ('(%s)%s.lo' % (CT[t], v[0]), t, SZ[t]), ctx, ind)
        elif t == 'X':
            wide = 'x_swide((int64_t)(%s)%s)' % (ST[f], v[0]) if fs else 'x_wide(%s)' % v[0]
            self.set(dst, (wide, 'X', 16), ctx, ind)
        else:
            e = '(%s)(int64_t)(%s)%s' % (CT[t], ST[f], v[0]) if fs else '(%s)%s' % (CT[t], v[0])
            self.set(dst, (e, t, SZ[t]), ctx, ind)

    def pair(self, dst, lo, hi, ctx, ind):
        """dst, a two-field struct, = the values lo and hi."""
        L = self.layout(ctx['raw'][dst], ctx['env'])
        if len(L.variants) != 1 or len(L.variants[0]) != 2:
            raise Unsupported('a pair into %r' % (L,))
        for (off, F, _), v in zip(L.variants[0], (lo, hi)):
            if F.size != v[2]:
                raise Unsupported('a pair of %d bytes into %r' % (v[2], L))
            self.emit('*(%s*)(l%d.b + %d) = %s;' % (CT[v[1]], dst, off, v[0]), ind)

    def rvalue(self, dst, rv, ctx, ind):
        T, env, k = ctx['t'], ctx['env'], rv[0]
        if k == 'Operand':
            self.set(dst, self.val(rv[1], ctx, ind), ctx, ind)
        elif k == 'Binary':
            self.binary(dst, rv, ctx, ind)
        elif k == 'Unary':
            self.unary(dst, rv, ctx, ind)
        elif k in ('Cast', 'TruncatingCast', 'SaturatingCast', 'BitCast', 'RoundingCast'):
            self.cast(dst, rv, ctx, ind)
        elif k == 'ChooseBits':
            self.set(dst, self.val(rv[2], ctx, ind), ctx, ind)
        elif k == 'MulAdd':
            cls = ty_info(rv[2], env)[0]
            vs = [self.val(o, ctx, ind) for o in rv[3:6]]
            if cls not in G.FLOAT_CLS or rv[1] not in G.FLOAT_MODES or any(v[1] != cls for v in vs):
                raise Unsupported('MulAdd(%s) on %r' % (rv[1], rv[2]))
            self.scalar(dst, 'x_fma(%d, %s, %s, %s)' % ((cls == 'd',) + tuple(v[0] for v in vs)), ctx, ind)
        elif k == 'StaticPointer':
            sid = rv[1]
            if sid == INPUT_BOUNDS:
                self.scalar(dst, '(uint64_t)(uintptr_t)rt_inputs', ctx, ind)
                return
            if sid not in self.statics:
                self.pull_static(sid)
            if sid not in self.statics:
                raise Unsupported('static %s not found' % hex(sid))
            self.scalar(dst, '(uint64_t)(uintptr_t)st_%x' % sid, ctx, ind)
        elif k == 'FunctionPointer':
            fid, cargs = self.callee(rv[1], env)
            if self.names.get(fid) in SHIMS and fid not in self.crate_ids:
                raise Unsupported('function pointer to shim %s' % self.names.get(fid))
            self.scalar(dst, '(uint64_t)(uintptr_t)&%s' % self.callee_name(fid, cargs), ctx, ind)
        elif k == 'TablePointer':
            try:
                wit = env[rv[1]]
            except CC.ConcreteError as e:
                raise Unsupported('TablePointer: %s' % e)
            self.scalar(dst, '(uint64_t)(uintptr_t)tb_%d' % self.table_id(wit), ctx, ind)
        elif k == 'ThreadLocalPointer':
            tid = rv[1]
            if tid not in self.thread_locals:
                self.thread_locals[tid] = self.thread_local_layout(tid)
            align = self.thread_locals[tid][2]
            e = '(uint64_t)(uintptr_t)tl_%x' % tid
            self.scalar(dst, '(%s + %d) & ~%dULL' % (e, align - 1, align - 1) if align > 16 else e, ctx, ind)
        elif k in ('SizeOf', 'AlignOf'):
            L = self.layout(rv[1], env)
            self.scalar(dst, '%dULL' % (L.size if k == 'SizeOf' else L.align), ctx, ind)
        elif k in ('SizeFrom', 'AlignFrom') and rv[1][0] in ('FromTable', 'TablePart'):
            n = len(self.dyn_sizes)
            self.dyn_sizes.append({'g': rv[1], 'env': env, 'align': k == 'AlignFrom', 'key': self.current})
            self.scalar(dst, 'dsz_%d(rt_table_id(%s))' % (n, self.u64(rv[1][1], ctx, ind)), ctx, ind)
        elif k in ('SizeFrom', 'AlignFrom'):
            try:
                L = self.lay.c(self.known(rv[1], env))
            except (LAY.LayoutError, CC.ConcreteError) as e:
                raise Unsupported('%s: %s' % (k, e))
            self.scalar(dst, '%dULL' % (L.size if k == 'SizeFrom' else L.align), ctx, ind)
        elif k == 'ConstValue':
            try:
                t = env[rv[1]]
            except CC.ConcreteError as e:
                raise Unsupported('ConstValue: %s' % e)
            if t[0] != 'Const':
                raise Unsupported('ConstValue of %r' % (t,))
            self.scalar(dst, '%dULL' % t[1], ctx, ind)
        elif k == 'Construct':
            self.construct(dst, rv, ctx, ind)
        elif k == 'Extract':
            v, L = self.val(rv[1], ctx, ind), self.layout(self.local_type(rv[1], ctx), env)
            var, idx = rv[2], rv[3]
            if L.elem is not None:
                off, F = idx * L.elem.size, L.elem
            elif var >= len(L.variants) or idx >= len(L.variants[var]):
                raise Unsupported('extract %d.%d of %r' % (var, idx, L))
            else:
                off, F, _ = L.variants[var][idx]
            if not void(T[dst]):
                if F.size != T[dst][1]:
                    raise Unsupported('extract of %d bytes into %r' % (F.size, T[dst]))
                self.set(dst, self.at(v[0], off, F, T[dst], ind), ctx, ind)
        elif k == 'VariantOf':
            v, L = self.val(rv[1], ctx, ind), self.layout(self.local_type(rv[1], ctx), env)
            self.scalar(dst, LAY.variant_of_tag('*(%s*)(%s.b + %d)' % (TAG_CT[L.tag[1]], v[0], L.tag[0]), L) if L.tag else '0', ctx, ind)
        elif k == 'VariantAt':
            a, L = self.addr(rv[1], ctx, ind)
            self.scalar(dst, LAY.variant_of_tag('*(%s*)(uintptr_t)(%s + %d)' % (TAG_CT[L.tag[1]], a, L.tag[0]), L) if L.tag else '0', ctx, ind)
        elif k == 'AddressOf':
            self.scalar(dst, self.addr(rv[1], ctx, ind)[0], ctx, ind)
        elif k == 'Load':
            a, L = self.addr(rv[1], ctx, ind)
            if L.size != T[dst][1]:
                raise Unsupported('load of %d bytes into %r' % (L.size, T[dst]))
            if L.size:
                self.emit('l%d = *(%s*)(uintptr_t)%s;' % (dst, ctype(T[dst]), a), ind)
        elif k == 'Intrinsic':
            self.intrinsic(dst, rv[1], rv[2], ctx, ind)
        else:
            raise Unsupported('rvalue %s' % k)

    def construct(self, dst, rv, ctx, ind):
        t, var = ctx['t'][dst], rv[2]
        L = self.layout(rv[1], ctx['env'])
        if L.size != t[1]:
            raise Unsupported('construct of %d bytes into %r' % (L.size, t))
        vals = [self.val(f, ctx, ind) for f in rv[3]]
        if L.elem is not None:
            fields = [(i * L.elem.size, L.elem) for i in range(len(vals))]
        elif var >= len(L.variants) or len(L.variants[var]) != len(vals):
            raise Unsupported('construct variant %d with %d fields of %r' % (var, len(vals), L))
        else:
            fields = [(o, F) for o, F, _ in L.variants[var]]
        if L.size == 0:
            return
        d = 'l%d' % dst
        out = []
        for (off, F), v in zip(fields, vals):
            if F.size != v[2]:
                raise Unsupported('a field of %d bytes from one of %d' % (F.size, v[2]))
            if v[2]:
                if v[0] == d:                    # the local's old value inside its new one
                    k = self.fresh('k')
                    self.emit('%s %s = %s;' % (ctype(v[1:]), k, d), ind)
                    v = (k,) + v[1:]
                out.append('*(%s*)(%s.b + %d) = %s;' % (ctype(v[1:]), d, off, v[0]))
        if t[0] != 'A':
            raise Unsupported('construct into a scalar')
        if L.tag:
            out.append('*(%s*)(%s.b + %d) = %d%s;' % (TAG_CT[L.tag[1]], d, L.tag[0], L.tags[var], 'ULL' if L.tag[1] == 8 else ''))
        for i in range(0, len(out), 4):
            self.emit(' '.join(out[i:i + 4]), ind)

    def intrinsic(self, dst, intr, args, ctx, ind):
        T, env, k = ctx['t'], ctx['env'], intr[0]
        if k in UNREACHABLE_INTRINSICS:
            raise Unsupported('intrinsic %r (%s)' % (intr, UNREACHABLE_INTRINSICS[k]))
        vals = [self.val(a, ctx, ind) for a in args]
        def need(lo, hi=None):
            if not lo <= len(vals) <= (hi or lo):
                raise Unsupported('intrinsic %r: %d operands' % (intr, len(vals)))
        def p(i):
            return self.conv(vals[i], ('8', 8), ind)[0]
        if k == 'Wide' and intr[1] in ('OverflowingAdd', 'OverflowingSub', 'OverflowingMul'):
            need(2)
            cls, bits, sg = ty_info(self.local_type(args[0], ctx), env)
            op = {'OverflowingAdd': 'OP_ADD', 'OverflowingSub': 'OP_SUB', 'OverflowingMul': 'OP_MUL'}[intr[1]]
            r, o = self.fresh('r'), self.fresh('o')
            if cls == 'X':
                self.emit('w16 %s; uint8_t %s = x_overflowing128(%s, %d, %s, %s, &%s);' % (r, o, op, sg, vals[0][0], vals[1][0], r), ind)
            elif cls in ('1', '2', '4', '8'):
                x, y, U = vals[0][0], vals[1][0], CT[cls]
                wx = '(uint32_t)' + x if bits < 32 else x
                self.emit('%s %s = (%s)(%s %s %s);' % (U, r, U, wx, {'OP_ADD': '+', 'OP_SUB': '-', 'OP_MUL': '*'}[op], y), ind)
                if op == 'OP_MUL':
                    bad = 'rt_mulbad(%d, %d, %s, %s)' % (bits, sg, x, y)
                elif sg:
                    bad = '(%s)((%s ^ %s) & (%s ^ %s)) < 0' % ((ST[cls],) + ((x, r, y, r) if op == 'OP_ADD' else (x, y, x, r)))
                else:
                    bad = '%s < %s' % ((r, x) if op == 'OP_ADD' else (x, y))
                self.emit('uint8_t %s = (uint8_t)(%s);' % (o, bad), ind)
            else:
                raise Unsupported('intrinsic %r on %r' % (intr, cls))
            self.pair(dst, (r, cls, SZ[cls]), (o, 'b', 1), ctx, ind)
        elif k == 'Wide' and intr[1] == 'WideningMul':
            need(4)
            cls, bits, sg = ty_info(self.local_type(args[0], ctx), env)
            if cls not in ('1', '2', '4', '8') or sg:
                raise Unsupported('intrinsic %r on %r' % (intr, cls))
            lo, hi = self.fresh('r'), self.fresh('r')
            if cls == '8':
                self.emit('uint64_t %s, %s = rt_widemul(%s, &%s);' % (hi, lo, ', '.join(v[0] for v in vals), hi), ind)
            else:
                w = self.fresh('r')
                self.emit('uint64_t %s = (uint64_t)%s * %s + %s + %s; %s %s = (%s)%s, %s = (%s)(%s >> %d);' % (
                    (w,) + tuple(v[0] for v in vals) + (CT[cls], lo, CT[cls], w, hi, CT[cls], w, bits)), ind)
            self.pair(dst, (lo, cls, SZ[cls]), (hi, cls, SZ[cls]), ctx, ind)
        elif k == 'Select':
            need(3)
            t = T[dst]
            if t[0] in 'Au' or any(v[1] != t[0] for v in vals[1:]):
                raise Unsupported('intrinsic %r into %r' % (intr, t))
            if t[0] == 'X':
                self.emit('if (%s) l%d = %s; else l%d = %s;' % (vals[0][0], dst, vals[1][0], dst, vals[2][0]), ind)
            else:
                self.set(dst, ('(%s ? %s : %s)' % tuple(v[0] for v in vals),) + t, ctx, ind)
        elif k in ('Addr', 'ExposeProvenance', 'WithExposedProvenance'):
            need(1)
            self.scalar(dst, p(0), ctx, ind)
        elif k == 'WithAddr':
            need(2)
            self.scalar(dst, p(1), ctx, ind)
        elif k == 'SystemCall':
            sc = intr[1]
            if not sc.replace('_', '').isalnum() or len(vals) > 7 or any(v[1] in 'AX' for v in vals):
                raise Unsupported('system call %r with %r' % (sc, [v[1:] for v in vals]))
            self.sys_used[sc] = self.sys_used.get(sc, 0) + 1
            if sc in RUNTIME_SYSCALLS:
                self.scalar(dst, 'x_sys_%s(%s)' % (sc, ', '.join(v[0] for v in vals if v[2])), ctx, ind)
            else:
                self.scalar(dst, 'x_nosys("%s")' % sc, ctx, ind)
        elif k in ('Swap', 'AtomicLoad', 'AtomicStore', 'CompareExchange', 'Fetch'):
            cls = ty_info(intr[-1], env)[0]
            n = SZ.get(cls)
            need({'Swap': 2, 'AtomicLoad': 1, 'AtomicStore': 2, 'CompareExchange': 3, 'Fetch': 2}[k])
            if cls not in ('1', '2', '4', '8', 'b', 'p') or any(v[1:] != (cls, n) for v in vals[1:]):
                raise Unsupported('intrinsic %r on %r' % (intr, [v[1:] for v in vals]))
            b = 8 * n
            if k == 'AtomicLoad':
                e = 'rt_aload%d(%s)' % (b, p(0))
            elif k == 'AtomicStore':
                self.emit('rt_swap%d(%s, %s);' % (b, p(0), vals[1][0]), ind)
                return
            elif k == 'Swap':
                e = 'rt_swap%d(%s, %s)' % (b, p(0), vals[1][0])
            elif k == 'CompareExchange':
                e = 'rt_cas%d(%s, %s, %s)' % (b, p(0), vals[1][0], vals[2][0])
            else:
                (opn, mode) = (intr[1] + ('Strict',))[:2]
                fop = {'Add': 'OP_ADD', 'Sub': 'OP_SUB', 'BitAnd': 'OP_AND', 'BitOr': 'OP_OR', 'BitXor': 'OP_XOR'}.get(opn)
                if fop is None or cls in 'bp' or opn in ('Add', 'Sub') and mode != 'Wrapping':
                    raise Unsupported('intrinsic %r' % (intr,))
                e = 'rt_fetch%d(%s, %s, %s)' % (b, fop, p(0), vals[1][0])
            self.set(dst, (e, cls, n), ctx, ind)
        elif k in ('MapPages', 'UnmapPages', 'RemapPages'):
            need({'MapPages': 1, 'UnmapPages': 2, 'RemapPages': 3}[k])
            e = 'x_%s(%s)' % ({'MapPages': 'map', 'UnmapPages': 'unmap', 'RemapPages': 'remap'}[k], ', '.join(p(i) for i in range(len(vals))))
            if k == 'UnmapPages':
                self.emit(e + ';', ind)
            else:
                self.scalar(dst, e, ctx, ind)
        elif k == 'SpinLoop':
            self.emit('_mm_pause();', ind)
        elif k == 'Wait':
            need(2, 3)
            self.emit('x_wait(%s, (uint32_t)%s, %d, %s);' % (p(0), vals[1][0], len(vals) == 3, vals[2][0] if len(vals) == 3 else '0'), ind)
        elif k == 'Wake':
            need(1, 2)
            self.emit('x_wake(%s);' % p(0), ind)
        elif k == 'Spawn':
            need(3)
            self.set(dst, ('x_spawn(%s, %s, %s)' % (p(0), p(1), p(2)), 'b', 1), ctx, ind)
        elif k == 'BlackBox':
            need(1)
            self.set(dst, vals[0], ctx, ind)
        elif k == 'Transmute':
            need(1)
            self.set(dst, vals[0], ctx, ind)
        elif k == 'Repeat':
            L = self.layout(intr[1], env)
            v = vals[0]
            if L.elem is None or L.elem.size != v[2] or L.size != T[dst][1]:
                raise Unsupported('Repeat of %d bytes into %r' % (v[2], L))
            if L.size:
                if v[2] == 1:
                    self.emit('memset(l%d.b, %s, %d);' % (dst, v[0] if v[1] != 'A' else v[0] + '.b[0]', L.size), ind)
                else:
                    i = self.fresh('i')
                    self.emit('{ uint64_t %s; for (%s = 0; %s < %d; %s++) *(%s*)(l%d.b + %s * %d) = %s; }' % (
                        i, i, i, L.count, i, ctype(v[1:]), dst, i, v[2], v[0]), ind)
        else:
            raise Unsupported('intrinsic %r' % (intr,))

    # ---- vectors, lane by lane as in mir2c.vector
    def lane(self, op, ctx, ind):
        if op[0] == 'Copy':
            sv = self.simd_of(ctx['raw'][op[1]], ctx['env'])
            if sv:
                return ('(*(%s*)(%s.b + ln * %d))' % (CT[sv[1]], self.val(op, ctx, ind)[0], sv[4]), sv[1], sv[4])
        return self.val(op, ctx, ind)

    def vector(self, dst, op, ctx, ind):
        env, raw, name = ctx['env'], ctx['raw'], op[0]
        if name in ('FromArray', 'ToArray'):
            self.set(dst, self.val(op[1], ctx, ind), ctx, ind)
            return
        if name == 'ToBitmask':
            sv = self.simd_of(self.local_type(op[1], ctx), env)
            if not sv or sv[0] > 64 or ctx['t'][dst][0] != '8':
                raise Unsupported('vector ToBitmask of %r' % (op[1],))
            v = self.val(op[1], ctx, ind)[0]
            fast = sv[4] == 1 and sv[0] == 16
            self.scalar(dst, 'rt_mask16(%s.b, %d)' % (v, sv[1] == 'b') if fast else 'rt_bitmask(%s.b, %d, %d, %d)' % (v, sv[0], sv[4], sv[1] == 'b'), ctx, ind)
            return
        if name not in ('EachLane', 'AllOnesIf', 'Select'):
            raise Unsupported('vector op %s' % name)
        sv = self.simd_of(raw[dst], env)
        if not sv or name == 'AllOnesIf' and sv[1] == 'b':
            raise Unsupported('vector %s into %r' % (name, raw[dst]))
        n, cls, bits, sg, es = sv
        acc, r = self.fresh('v'), self.fresh('r')
        self.emit('{ B%d %s; uint32_t ln; for (ln = 0; ln < %d; ln++) {' % (n * es, acc, n), ind)
        i2 = ind + 1
        if name == 'Select':
            m = op[1]
            if m[0] not in ('TopBits', 'TrueLanes'):
                raise Unsupported('vector Select mask %s' % m[0])
            mv, a, b = self.lane(m[1], ctx, i2), self.lane(op[2], ctx, i2), self.lane(op[3], ctx, i2)
            test = '%s >> %d' % (mv[0], 8 * mv[2] - 1) if m[0] == 'TopBits' else mv[0]
            e = '(%s) ? %s : %s' % (test, a[0], b[0])
        else:
            rv = op[1]
            if rv[0] == 'Operand':
                e = self.lane(rv[1], ctx, i2)[0]
            elif rv[0] == 'Binary':
                bop = rv[1]
                bn, mode = bop[0], (bop[1] if len(bop) > 1 else 'Strict')
                bc, bb, bs = ty_info(rv[2], env)
                x, y = self.lane(rv[3], ctx, i2)[0], self.lane(rv[4], ctx, i2)[0]
                sym = {'Eq': '==', 'Ne': '!=', 'Lt': '<', 'Le': '<=', 'Gt': '>', 'Ge': '>=', 'BitAnd': '&', 'BitOr': '|', 'BitXor': '^'}.get(bn)
                if bc not in ('1', '2', '4', '8'):
                    raise Unsupported('vector lane %s on %r' % (bn, rv[2]))
                if sym is None and mode == 'Wrapping' and bn in ('Add', 'Sub'):
                    sym = '+' if bn == 'Add' else '-'
                c = '(%s)' % ST[bc] if bs else ''
                if sym is None and mode == 'Saturating' and bn in ('Add', 'Sub'):
                    e = 'rt_sat(%s, %d, %d, %s, %s)' % (G.BINOPS[bn], bb, bs, x, y)
                elif sym is None:
                    raise Unsupported('vector lane binary op %s(%s)' % (bn, mode))
                else:
                    e = '%s%s %s %s%s' % (c, x, sym, c, y)
            else:
                raise Unsupported('vector lane rvalue %s' % rv[0])
            if name == 'AllOnesIf':
                e = '(%s) ? ~(%s)0 : 0' % (e, CT[cls])
        self.emit('*(%s*)(%s.b + ln * %d) = (%s)(%s); }' % (CT[cls], acc, es, CT[cls], e), i2)
        self.emit('l%d = %s; }' % (dst, acc), ind)

    # ---- functions
    def assigned(self, stmts, out):
        for s in stmts:
            k = s[0]
            if k in ('Assign', 'Vector', 'Bulk', 'Call', 'WithStorage'):
                out.add(s[1])
            if k == 'WithStorage':
                self.assigned(s[3], out)
            elif k == 'Cond':
                self.assigned(s[2], out); self.assigned(s[3], out)
            elif k == 'Switch':
                for a in s[2]:
                    self.assigned(a[2], out)
                self.assigned(s[3], out)
            elif k in ('Block', 'Loop'):
                self.assigned(s[1], out)
        return out

    def function(self, key):
        name, f = self.func(key[0])
        self.current = key
        if f['entry'] != 'Start':
            raise Unsupported('coroutine entry in %s' % name)
        sig = self.sig(key)
        env = self.cur_env = self.prog.env(f['generics'], key[1])
        t = list(sig[0]) + [self.typ(v, env) for v in f['vars']]
        raw = list(f['params']) + list(f['vars'])
        self.lines, self.tmp = [], 0
        np, at = len(sig[0]), {}
        written = self.assigned(f['body'], set())
        self.emit(self.proto(self.inst[key], sig, True) + ' {', 0)
        for i in range(np):
            if t[i][0] == 'A' and not void(t[i]):
                if i in written:
                    self.emit('B%d l%d = *p%d;' % (t[i][1], i, i), 1)
                else:
                    at[i] = '(*p%d)' % i
        groups = {}
        for i in range(np, len(t)):
            if not void(t[i]) and i in written:
                groups.setdefault(ctype(t[i]), []).append('l%d' % i)
        for c, ls in groups.items():
            self.emit('%s %s;' % (c, ', '.join(ls)), 1)
        ctx = {'t': t, 'env': env, 'raw': raw, 'at': at, 'labels': 0, 'depth': [], 'ret': sig[1], 'gterms': env,
               'ltypes': t}
        for i in range(np, len(t)):
            if i not in written:
                at[i] = '(*(%s*)rt_zero)' % ctype(t[i]) if not void(t[i]) else '0'   # never written, so never read
        self.body(f['body'], ctx, 1)
        self.emit('}' if void(sig[1]) or sig[1][0] == 'A' else 'return %s; }' % ('rt_w0' if sig[1][0] == 'X' else '0'), 0)
        return '\n'.join(self.lines)

    # ---- the program
    def dyn_update(self, site):
        """Resolve a dynamic call site against the tables made since it was last looked at."""
        wits = list(self.tables.items())
        self.current = site['key']
        for wit, tid in wits[site['seen']:]:
            try:
                fid, cargs = self.callee_with(site['fr'], site['env'], wit)
            except CC.ConcreteError:
                continue
            if self.names.get(fid) in SHIMS and fid not in self.crate_ids:
                raise Unsupported('dynamic call to shim %s' % self.names.get(fid))
            cname = self.use_instance(fid, cargs)
            if cname is None:
                raise Unsupported('dynamic call to %s (%s): no body' % (self.names.get(fid), hex(fid)))
            site['cases'].append((tid, cname, (fid, cargs)))
        site['seen'] = len(wits)

    def refuse(self, name, e):
        chain, cur = [], self.current
        while cur is not None and self.pulled_by.get(cur) is not None and len(chain) < 12:
            cur = self.pulled_by[cur]
            chain.append(self.funcs[cur[0]][0])
        self.refused.append({'function': name, 'message': str(e), 'chain': chain})

    def lower(self, log):
        """Lower everything reachable from main: self.text maps each C name to its definition."""
        self.text, self.refused, self.path = {}, [], {}
        mains = [i for i in self.crate_ids if self.funcs[i][0].endswith('::main') and self.funcs[i][1]['generics'][0] == 0]
        if len(mains) != 1:
            raise Unsupported('expected one main, found %d' % len(mains))
        self.main_key = (mains[0], ())
        self.main_name = self.use_instance(*self.main_key)
        t0 = time.time()
        while True:
            while self.pending:
                pend, self.pending = self.pending, []
                for key in pend:
                    cname, name = self.inst[key], self.funcs[key[0]][0]
                    self.path[cname] = name
                    try:
                        self.text[cname] = self.function(key)
                    except Unsupported as e:
                        self.refuse(name, e)
                        self.text[cname] = None
                    if len(self.text) % 10000 == 0:
                        log('lowered %d, tables %d, dynamic sites %d, %.0f s' % (len(self.text), len(self.tables), len(self.dyn_sites), time.time() - t0))
            ntables = len(self.tables)
            for site in self.dyn_sites:
                if site['seen'] < len(self.tables):
                    try:
                        self.dyn_update(site)
                    except Unsupported as e:
                        self.refuse('dynamic call site', e)
                        site['seen'] = len(self.tables)
            for sid in [s for s in self.statics if s not in self.static_images]:
                self.static_images[sid] = self.static_image(self.statics[sid][1])
            if (not self.pending and len(self.tables) == ntables and all(s in self.static_images for s in self.statics)
                    and all(s['seen'] == ntables for s in self.dyn_sites)):
                break
        log('lowered %d functions (%d refused), %d tables, %d dynamic sites, %d statics, %.0f s' % (
            len(self.text), len(self.refused), len(self.tables), len(self.dyn_sites), len(self.statics), time.time() - t0))

    def dispatchers(self):
        """One C function per distinct dynamic call (same cases, same signature): dyn_N -> its name."""
        self.dyn_name, made = {}, {}
        for n, site in enumerate(self.dyn_sites):
            ats, r = site['sig']
            k = (site['sig'], tuple((tid, c) for tid, c, _ in site['cases']))
            if k in made:
                self.dyn_name['dyn_%d' % n] = made[k]
                continue
            cname = made[k] = self.dyn_name['dyn_%d' % n] = 'dd_%d' % len(made)
            self.lines, self.tmp = [], 0
            groups = {}
            for tid, c, key in site['cases']:
                groups.setdefault((c, key), []).append(tid)
            self.emit(self.proto(cname, ([('8', 8)] + list(ats), r)) + ' {', 0)
            self.emit('switch (p0) {', 1)
            for (c, key), tids in groups.items():
                ps, cr = self.sig(key)
                if [x[1] for x in ps] != [x[1] for x in ats] or cr[1] != r[1]:
                    continue       # that table's method has another shape, so it cannot be this call's
                self.emit(' '.join('case %d:' % t for t in tids) + ' {', 1)
                vals = [(('(*p%d)' if a[0] == 'A' else 'p%d') % (i + 1),) + tuple(a) for i, a in enumerate(ats)]
                ax = self.args(vals, ps, 2)
                if void(r):
                    self.emit('%s(%s); return; }' % (c, ', '.join(ax)), 2)
                elif cr[0] == 'A':
                    if r[0] == 'A':
                        self.emit('%s(%s); return; }' % (c, ', '.join(['ret'] + ax)), 2)
                    else:
                        self.emit('%s k; %s(%s); return *(%s*)&k; }' % (ctype(cr), c, ', '.join(['&k'] + ax), ctype(r)), 2)
                elif r[0] == 'A':
                    self.emit('*(%s*)ret = %s(%s); return; }' % (ctype(cr), c, ', '.join(ax)), 2)
                else:
                    self.emit('return (%s)%s(%s); }' % (ctype(r), c, ', '.join(ax)) if r[0] != 'X' else 'return %s(%s); }' % (c, ', '.join(ax)), 2)
            self.emit('} rt_die("no method for this table");', 1)
            self.emit('}' if void(r) or r[0] == 'A' else 'return %s; }' % ('rt_w0' if r[0] == 'X' else '0'), 0)
            self.text[cname] = '\n'.join(self.lines)
            self.path[cname] = 'dynamic call'
            self.sigs[cname] = ([('8', 8)] + list(ats), r)
        made = {}
        for n, site in enumerate(self.dyn_sizes):
            by = {}
            for tid, v in self.dyn_size_cases(site):
                by.setdefault(v, []).append(tid)
            body = ' '.join('%s return %dULL;' % (' '.join('case %d:' % t for t in ts), v) for v, ts in by.items())
            if body not in made:
                made[body] = 'ds_%d' % len(made)
                self.text[made[body]] = 'uint64_t %s(uint64_t t) { switch (t) { %s } rt_die("no size for this table"); return 0; }' % (made[body], body)
                self.path[made[body]] = 'dynamic size'
            self.dyn_name['dsz_%d' % n] = made[body]

    def write(self, outdir, log):
        self.dispatchers()
        dyn = re.compile(r'\bd(?:yn|sz)_\d+\b')
        self.text = {c: (dyn.sub(lambda m: self.dyn_name[m.group(0)], t) if 'd' in t else t) for c, t in self.text.items() if t}
        protos = {c: self.proto(c, self.sigs[k]) for k, c in self.inst.items() if k in self.sigs}
        protos.update({c: self.proto(c, s) for c, s in self.sigs.items() if isinstance(c, str)})
        for c in self.text:
            if c.startswith('ds_'):
                protos[c] = 'uint64_t %s(uint64_t t)' % c
        for sym, ps, r in self.shims.values():
            protos[sym] = '%s %s(%s)' % (r, sym, ', '.join(ps) or 'void')
        ref = re.compile(r'\b(?:fn_[0-9a-f]+_\d+|d[ds]_\d+|st_[0-9a-f]+|tl_[0-9a-f]+|tb_\d+|rattle_shim_\w+)\b')
        big = re.compile(r'\bB(\d+)\b')
        # (sorted: a set of strings has another order in each run, and the units would too)
        refs = {c: sorted(set(ref.findall(t)) - {c}) for c, t in self.text.items()}
        # a small function that calls no other is copied into every unit that uses it, where cl can
        # inline it; the external definition stays for the rest (addresses, tables)
        leaf = {c for c, t in self.text.items() if len(t) <= SMALL and c.startswith('fn_')}
        def externs(names):
            out = []
            for r in sorted(names):
                if r.startswith('st_'):
                    out.append('extern uint8_t %s[];' % r)
                elif r.startswith('tl_'):
                    out.append('extern __declspec(thread) uint8_t %s[];' % r)
                elif r.startswith('tb_'):
                    out.append('extern const uint64_t %s[1];' % r)
                else:
                    out.append(protos[r] + ';')
            return out
        def unit(path, names, extra=''):
            own = set(names)
            use, copies, todo = set(), {}, [r for c in names for r in refs[c]]
            depth = {r: 0 for r in todo}
            while todo:
                r = todo.pop()
                if r in use or r in own:
                    continue
                use.add(r)
                if r in leaf and depth[r] < 4:
                    copies[r] = True
                    for q in refs[r]:
                        depth[q] = min(depth.get(q, 9), depth[r] + 1)
                        todo.append(q)
            use |= own
            lines = externs({r for r in use if r not in copies})
            ren = {r: 'i' + r for r in copies}
            sub = lambda t: ref.sub(lambda m: ren.get(m.group(0), m.group(0)), t) if ren else t
            body = [sub(self.text[c]) for c in names]
            inl = ['static ' + sub(protos[r]) + ';' for r in sorted(copies)] + ['static ' + sub(self.text[r]) for r in sorted(copies)]
            text = '\n'.join(lines + inl + body)
            sizes = sorted({int(x) for x in big.findall(text)} | {16})
            with open(path, 'w', newline='\n') as f:
                f.write('#include "rattle_fast.h"\n' + '\n'.join('typedef struct { uint8_t b[%d]; } B%d;' % (s, s) for s in sizes if s != 16) + '\n')
                f.write(text + '\n' + extra)
            return len(text)
        for old in os.listdir(outdir):
            if re.fullmatch(r'(u_\d+|data)\.(c|obj)', old):
                os.remove(os.path.join(outdir, old))
        # depth-first order keeps callers beside their callees
        order, seen = [], set()
        stack = [c for c in reversed(list(self.text))]
        while stack:
            c = stack.pop()
            if c in seen or c not in self.text:
                continue
            seen.add(c)
            order.append(c)
            stack.extend(sorted((r for r in refs[c] if r not in seen and r in self.text), reverse=True))
        n, cur, size, total = 0, [], 0, 0
        for c in order + [None]:
            if cur and (c is None or size + len(self.text[c]) > UNIT_BYTES):
                total += unit(os.path.join(outdir, 'u_%04d.c' % n), cur)
                n, cur, size = n + 1, [], 0
            if c:
                cur.append(c)
                size += len(self.text[c])
        self.data(os.path.join(outdir, 'data.c'), protos, ref)
        with open(os.path.join(outdir, 'names.txt'), 'w', newline='\n') as f:
            f.writelines('%s %s\n' % (c, self.path[c]) for c in self.text)
        log('wrote %d units, %d MB of C' % (n, total >> 20))
        return n

    def data(self, path, protos, ref):
        out, relocs = [], []
        for sid, (name, d) in self.statics.items():
            data, align, rel = self.static_images[sid]
            used = data.rstrip(b'\0')
            # an address is written into the initializer's place at startup (rt_relocate); a static
            # that is neither writable nor holds one is never written, but C sees one type for all
            out.append('__declspec(align(%d)) uint8_t st_%x[%d]%s;' % (max(align, 1), sid, max(len(data), 1), ' = {%s}' % ','.join(map(str, used)) if used else ''))
            relocs += [(sid, off, e) for off, e in rel]
        for tid, (name, size, align) in sorted(self.thread_locals.items()):
            out.append('__declspec(thread) __declspec(align(%d)) uint8_t tl_%x[%d];' % (min(max(align, 1), 16), tid, max(size, 1) + (align - 16 if align > 16 else 0)))
        for tid in self.tables.values():
            out.append('const uint64_t tb_%d[1] = {%dULL};' % (tid, tid))
        ext = sorted({r for _, _, e in relocs for r in ref.findall(e) if r.startswith('fn_')} | {self.main_name})
        out += [protos[r] + ';' for r in ext]
        for i in range(0, len(relocs), 2000):
            out.append('static void rel_%d(void) {' % (i // 2000))
            out += ['    *(uint64_t*)(st_%x + %d) = %s;' % r for r in relocs[i:i + 2000]]
            out.append('}')
        out.append('void rattle_user_main(void) { %s %s }' % (
            ' '.join('rel_%d();' % (i // 2000) for i in range(0, len(relocs), 2000)), self.main_result()))
        sizes = sorted({int(x) for x in re.findall(r'\bB(\d+)\b', '\n'.join(out))} - {16})
        with open(path, 'w', newline='\n') as f:
            f.write('#include "rattle_fast.h"\n' + ''.join('typedef struct { uint8_t b[%d]; } B%d;\n' % (s, s) for s in sizes) + '\n'.join(out) + '\n')

    def main_result(self):
        ps, r = self.sig(self.main_key)
        if ps:
            raise Unsupported('main with parameters')
        if void(r):
            return '%s();' % self.main_name
        if r[0] == 'A':
            return 'B%d r; %s(&r); rt_result = r.b[0];' % (r[1], self.main_name)
        return 'rt_result = (uint8_t)%s();' % self.main_name

def main():
    av = sys.argv[1:]
    shims, keep = {}, False
    while av and av[0].startswith('--'):
        o = av.pop(0)
        if o == '--shims':
            shims = shim_symbols(av.pop(0))
        elif o == '--keep-going':
            keep = True
        else:
            raise SystemExit('cgen: unknown option %s' % o)
    mir, libdir, outdir = av[:3]
    os.makedirs(outdir, exist_ok=True)
    log = lambda s: print('cgen: ' + s, flush=True)
    sys.setrecursionlimit(20000)
    g = Fast(mir, G.load_names(libdir, av[3:]), shims)
    g.lower(log)
    rep = {'mir': mir, 'functions_lowered': len(g.inst) - len(g.refused), 'refused': g.refused, 'tables': len(g.tables),
           'shims_used': sorted(g.shims_used), 'system_calls': g.sys_used,
           'stubbed_system_calls': sorted(set(g.sys_used) - RUNTIME_SYSCALLS)}
    with open(os.path.join(outdir, 'report.json'), 'w') as f:
        json.dump(rep, f, indent=1)
    log('shims used %d, system calls not on Win32: %s' % (len(g.shims_used), ' '.join(rep['stubbed_system_calls']) or 'none'))
    for r in g.refused[:20]:
        log('refused %s: %s' % (r['function'], r['message']))
    if g.refused and not keep:
        sys.exit(3)
    rep['units'] = g.write(outdir, log)
    with open(os.path.join(outdir, 'report.json'), 'w') as f:
        json.dump(rep, f, indent=1)

if __name__ == '__main__':
    main()
