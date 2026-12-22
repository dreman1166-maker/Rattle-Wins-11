#!/usr/bin/env python3
"""mir2c.py - M1 prototype: Rattle binary MIR (from `rattle mir`) -> C for native Windows x64.

Parses the crate's MIR file plus the prebuilt library bodies (*.rtb, used only to map
callee ids to names), lowers the crate's own functions to C, and binds a small set of
std boundary functions to Win32 shims in rattle_win_rt.h. Anything outside the M1
subset is refused with a clear error instead of guessed.
"""
import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mirdump as M
import bodiesdump as B

class Unsupported(Exception):
    pass

import layout as LAY
import concrete as CC

LIB_BODIES = {}  # function id -> (crate, name, encoded MIR body); filled by load_names
LIB_DECLS = []   # (id, name, encoded declaration) of every library crate; filled by load_names

STD_CRATES = ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']

def load_names(libdir, deps=()):
    """Load the std .rtb files from libdir, then each dependency crate's .rtb (the `rattle bodies`
    output of a non-std crate, named by its file stem), so calls into those crates find bodies and
    their types find declarations. With no deps this is exactly the single-crate behaviour."""
    names = {}
    paths = [(lib, os.path.join(libdir, lib + '.rtb')) for lib in STD_CRATES]
    paths += [(os.path.splitext(os.path.basename(p))[0], p) for p in deps]
    for lib, p in paths:
        if not os.path.exists(p):
            if lib in STD_CRATES:
                continue
            raise SystemExit('mir2c: dependency bodies not found: %s' % p)
        h, fns, ds, roots, foreign, linked, pos, n = B.parse_bodies(p)
        for i, name, hdr, src in fns + linked:
            names[i] = name
            # src[0] is the function's full MIR; hdr is only its signature
            if src and i not in LIB_BODIES:
                LIB_BODIES[i] = (lib, name, src[0])
        for i, name, data in ds:
            names[i] = name
        LIB_DECLS.extend(ds)
    return names

def ty_info(ty, env):
    """Return (cls, bits, signed) for a MIR type in an instance's environment (a concrete.Env).
    cls: scalar width code, 'b' bool, 'u' unit, 'p' pointer, or 'A' aggregate."""
    if isinstance(ty, str) and ty.startswith('Term('):
        try:
            v = env.ty(ty)
        except CC.ConcreteError as e:
            raise Unsupported('type %s: %s' % (ty, e))
        if v[0] == 'S':
            return ty_info(v[1], env)
        if v[0] in ('Inst', 'Arr', 'Simd', 'MU'):
            return ('A', 0, False)
        raise Unsupported('value of type %s' % CC.short(v))
    if ty == 'Unit': return ('u', 0, False)
    if ty == 'Bool': return ('b', 1, False)
    if ty in ('Usize',): return ('8', 64, False)
    if ty in ('Isize',): return ('8', 64, True)
    if ty in ('RawPointer', 'NonNull'): return ('p', 64, False)
    if ty in ('Float(0)', 'MaybeNan(0)'): return ('f', 32, False)   # f32: its bits, 4 bytes
    if ty in ('Float(1)', 'MaybeNan(1)'): return ('d', 64, False)   # f64: its bits, 8 bytes
    if ty.startswith('Int('):
        it = ty[4:-1]
        bits = int(it[1:])
        # u128/i128 are class 'X' (16 bytes, two 64-bit halves in the runtime): one character, as
        # the C class literals and Construct's class string need
        return ('X' if bits == 128 else str(bits // 8), bits, it[0] == 'I')
    raise Unsupported('type %r' % (ty,))

BINOPS = {'Add': 'OP_ADD', 'Sub': 'OP_SUB', 'Mul': 'OP_MUL', 'Div': 'OP_DIV', 'Rem': 'OP_REM',
          'BitAnd': 'OP_AND', 'BitOr': 'OP_OR', 'BitXor': 'OP_XOR', 'Shl': 'OP_SHL', 'Shr': 'OP_SHR',
          'Eq': 'OP_EQ', 'Ne': 'OP_NE', 'Lt': 'OP_LT', 'Le': 'OP_LE', 'Gt': 'OP_GT', 'Ge': 'OP_GE',
          'Min': 'OP_MIN', 'Max': 'OP_MAX', 'RotateLeft': 'OP_ROTL', 'RotateRight': 'OP_ROTR'}
# rt_binary's mode argument. Saturating clamps Add/Sub/Mul (upstream int_result); anything else
# (AnyNan, which upstream refuses on integers) keeps the Strict index it had before.
MODE_INDEX = {'Strict': 0, 'Wrapping': 1, 'Saturating': 2}
UNOPS_INT = {'Neg': 'OPU_NEG', 'LeadingZeros': 'OPU_CLZ', 'TrailingZeros': 'OPU_CTZ',
             'CountOnes': 'OPU_POPCNT', 'SwapBytes': 'OPU_BSWAP', 'ReverseBits': 'OPU_BITREV'}
# float classes (f32 'f', f64 'd'; MaybeNan has the same bits): binary ops rt_fbinary lowers, in
# Strict or AnyNan mode (the computation is the same: the mode only says whether a NaN result is
# allowed). Minimum/Maximum and the integer-only ops stay refused.
FLOAT_CLS = ('f', 'd')
FBINOPS = {'Add': 'OP_ADD', 'Sub': 'OP_SUB', 'Mul': 'OP_MUL', 'Div': 'OP_DIV', 'Rem': 'OP_REM',
           'Eq': 'OP_EQ', 'Ne': 'OP_NE', 'Lt': 'OP_LT', 'Le': 'OP_LE', 'Gt': 'OP_GT', 'Ge': 'OP_GE',
           'CopySign': 'OP_COPYSIGN'}
FLOAT_MODES = ('Strict', 'AnyNan')
INT_CLS = ('1', '2', '4', '8', 'X')

SHIMS = {
    'std::rt::enter_main': ('rt_call_enter_main', 1),
    'std::rt::leave_main': ('rt_call_leave_main', 2),
    'std::process::exit': ('rt_call_exit', 1),
    'core::panicking::failed_operator_at': ('rt_call_failed_operator', 0),
    'core::str::impl-RefStr-a::as_bytes': ('rt_call_as_bytes', 2),
    'std::io::streams::stdout': ('rt_call_stdout', 1),
    'std::io::streams::impl-Write-for-Stdout::write_all': ('rt_call_write_all', 3),
    'std::io::streams::Stdout::impl-Drop::drop': ('rt_call_drop', 2),
    'std::process::impl-ExitCode::SUCCESS': ('rt_call_exitcode_success', 1),
    'std::process::impl-Termination-for-Result-T-E::report': ('rt_call_report', 2),
    'std::process::impl-ExitCode::to_u8': ('rt_call_exitcode_to_u8', 2),
}

RUNTIME_SYSCALLS = {'report', 'exit_group', 'write',  # implemented on Win32 in rattle_win_rt.h
                    'openat', 'read', 'close', 'fstat', 'unlinkat', 'newfstatat', 'mkdir', 'rmdir', 'mkdirat', 'getcwd', 'getdents64', 'lseek', 'ftruncate', 'getrandom',
                    'pread64', 'pwrite64', 'renameat2', 'clock_gettime', 'nanosleep', 'sched_getaffinity', 'lstat'}
# Intrinsics mir2c refuses because nothing can reach them (checked against upstream 3237c149,
# M4C): the lowering (compiler/lower/src/emitter/calls.rt, operation_named) never emits FunnelShl,
# FunnelShr or Prefetch; it maps "fence", "offset" and "distance", but only core, alloc, os and std
# may declare intrinsics and none of them declares those three (core's atomic::fence is a SeqCst
# swap, lowered as Swap). ExposeProvenance / WithExposedProvenance are reachable: pointer <-> integer
# casts (lower/src/emitter/values.rt cast) emit them.
UNREACHABLE_INTRINSICS = {
    'FunnelShl': 'never emitted by the lowering', 'FunnelShr': 'never emitted by the lowering',
    'Prefetch': 'never emitted by the lowering',
    'Fence': 'no library declares it', 'Offset': 'no library declares it', 'Distance': 'no library declares it',
}
INPUT_BOUNDS = 2001  # ItemId::input_bounds(): std::env's static, defined by the runtime (M4C)
RT_VAL_BYTES = 128  # must match rattle_win_rt.h: larger aggregates are held by reference

class Gen:
    def __init__(self, mir, names):
        header, depth, foreign, crates, pos, n = M.parse_mir(mir)
        self.header = header
        fns, decls = crates[0]
        self.names = dict(names)
        self.funcs = {}
        for i, name, data in fns:
            self.names[i] = name
            self.funcs[i] = (name, M.function(data))
        self.crate_ids = set(self.funcs)
        self.statics = {}
        self.static_inits = []
        self.crate_decls = {i: (name, data) for i, name, data in decls}
        self.thread_locals = {}  # item id -> (name, size, align): one zeroed global each (M2)
        self.tables = {}         # concrete witness -> table id (Rvalue::TablePointer, closed world)
        self.dyn_sites = []      # calls whose generic arguments come from a run-time table
        self.dyn_sizes = []      # SizeFrom/AlignFrom of a run-time table's witness or part
        self.static_images = {}  # static id -> (bytes, align, relocations), made in generate
        for i, name, data in decls:
            self.names[i] = name
            d = M.declaration(data)[0]
            if d[0] == 'Static':
                self.statics[d[1]] = (name, d)
        self.lib_statics = None
        self.pulled_by = {}   # instance key -> the instance whose body called it
        self.current = None   # instance being lowered
        self.inst = {}        # instance key (fid, concrete args) -> C function name
        self.syscall_stubs = {}  # system call name -> operand count, for -ENOSYS stubs
        self.pending = []
        self.census = None  # a list in --census mode: refused functions are recorded, not raised
        alld = list(decls) + LIB_DECLS
        self.lay = LAY.Layouts(LAY.collect_types(alld, M.declaration), LAY.collect_impls(alld, M.declaration))
        self.prog = self.lay.prog
        self.crate = None
        self.lines = []
        self.tmp = 0

    def layout(self, ty, gterms):
        try:
            return self.lay.of(ty, gterms)
        except LAY.LayoutError as e:
            raise Unsupported('layout: %s' % e)

    def local_type(self, op, ctx):
        """The MIR type of an operand (a local's declared type, or a constant's type)."""
        if op[0] == 'Copy':
            return ctx['raw'][op[1]]
        return op[1]

    def static_image(self, d):
        """(bytes, align) of a Static declaration ('Static', id, terms, ty, initial, writable):
        its initial constant written at the offsets of its type's layout, laid out in the
        environment of the static's own terms; padding is zero."""
        env = self.prog.env((0, d[2]), ())
        L = self.layout(d[3], env)
        buf, relocs = bytearray(L.size), []
        self.const_into(d[4], L, env, buf, 0, relocs)
        return bytes(buf), L.align, relocs

    def address_part(self, c, L, env, off, relocs):
        """A constant that is an address (upstream statics.rt: Static(id, offset) points into
        another static, Function to an instance, Table to a trait object's table): its 8 bytes
        are patched at startup by rt_relocate_statics, since C cannot spell an address in a
        byte array. Records (offset, C expression of the address)."""
        if L.size != 8:
            raise Unsupported('static address constant %r in %d bytes' % (c[0], L.size))
        k = c[0]
        if k == 'Static':
            sid, add = c[1], c[2]
            if sid not in self.statics:
                self.pull_static(sid)
            if sid not in self.statics:
                raise Unsupported('static constant points to static %s, not found' % hex(sid))
            relocs.append((off, '(uint64_t)(uintptr_t)st_%x + %dULL' % (sid, add)))
        elif k == 'Function':
            try:
                cargs = tuple(env[i] for i in c[2])
            except CC.ConcreteError as e:
                raise Unsupported('static function constant: %s' % e)
            if self.names.get(c[1]) in SHIMS and c[1] not in self.crate_ids:
                raise Unsupported('static function constant to shim %s' % self.names.get(c[1]))
            cname = self.use_instance(c[1], cargs)
            if cname is None:
                raise Unsupported('static function constant %s (%s): no body' % (self.names.get(c[1]), hex(c[1])))
            relocs.append((off, '(uint64_t)(uintptr_t)&%s' % cname))
        else:  # Table
            try:
                wit = env[c[1]]
            except CC.ConcreteError as e:
                raise Unsupported('static table constant: %s' % e)
            relocs.append((off, '(uint64_t)(uintptr_t)tb_%d' % self.table_id(wit)))

    def const_into(self, c, L, env, buf, off, relocs):
        """Write constant c, whose layout is L, into buf at off; addresses go to relocs."""
        k = c[0]
        if k == 'Scalar':
            n = L.size
            if n > 16:
                raise Unsupported('static scalar of %d bytes' % n)
            buf[off:off + n] = (c[2] & ((1 << (8 * n)) - 1)).to_bytes(n, 'little')
        elif k == 'Bytes':
            buf[off:off + len(c[1])] = c[1]
        elif k == 'Aggregate':
            CL = self.layout(c[1], env)
            var, parts = c[2], c[3]
            if CL.elem is not None:
                pos = off
                for p in parts:  # a Bytes part covers len(bytes) / element-size elements
                    self.const_into(p, CL.elem, env, buf, pos, relocs)
                    pos += len(p[1]) if p[0] == 'Bytes' else CL.elem.size
            else:
                if var >= len(CL.variants) or len(CL.variants[var]) != len(parts):
                    raise Unsupported('static aggregate variant %d with %d parts of %r' % (var, len(parts), CL))
                for (o, F, _), p in zip(CL.variants[var], parts):
                    self.const_into(p, F, env, buf, off + o, relocs)
                if CL.tag:
                    toff, tsize = CL.tag
                    buf[off + toff:off + toff + tsize] = CL.tags[var].to_bytes(tsize, 'little')
        elif k == 'Repeat':
            CL = self.layout(c[1], env)
            if CL.elem is None or len(c[3]) != 1:
                raise Unsupported('static Repeat into %r' % (CL,))
            for i in range(c[2]):
                self.const_into(c[3][0], CL.elem, env, buf, off + i * CL.elem.size, relocs)
        elif k in ('Static', 'Function', 'Table'):
            self.address_part(c, L, env, off, relocs)
        else:
            raise Unsupported('static constant %r' % (k,))


    def tag_to_variant(self, dst, L, ind):
        """Local dst holds a tag of layout L: make it the variant's index."""
        if L.tag and L.tags != list(range(len(L.tags))):
            self.emit('{ uint64_t tg = rt_get_bits(&l%d); rt_scalar(&l%d, %s); }' % (dst, dst, LAY.variant_of_tag('tg', L)), ind)

    def pull_static(self, sid):
        """Find a library static (by its static id) in the .rtb declarations (M2)."""
        if self.lib_statics is None:
            self.lib_statics = {}
            for i, name, data in LIB_DECLS:
                try:
                    d = M.declaration(data)[0]
                except Exception:
                    continue
                if d[0] == 'Static':
                    self.lib_statics[d[1]] = (name, d)
        if sid in self.lib_statics:
            self.statics[sid] = self.lib_statics[sid]

    def thread_local_layout(self, tid):
        """(name, size, align) of the ThreadLocal declaration with item id `tid`, its type laid
        out in the environment of the item's own terms (upstream thread_local_pointer)."""
        found = self.crate_decls.get(tid)
        if found is None:
            found = next(((name, data) for i, name, data in LIB_DECLS if i == tid), None)
        if found is None:
            raise Unsupported('thread local %s not found' % hex(tid))
        name, data = found
        d = M.declaration(data)[0]
        if d[0] != 'ThreadLocal':
            raise Unsupported('item %s (%s) is a %s, not a thread local' % (hex(tid), name, d[0]))
        L = self.layout(d[2], self.prog.env((0, d[1]), ()))
        # the loader aligns each thread's TLS block to 16 bytes only: a stricter alignment is met
        # by over-allocating the slot and rounding its address up at each use (see generate)
        return (name, L.size, L.align)

    def func(self, fid):
        """(name, decoded MIR) of a crate function or a library function from its .rtb body."""
        if fid not in self.funcs:
            if fid not in LIB_BODIES:
                return None
            lib, name, data = LIB_BODIES[fid]
            self.funcs[fid] = (name, M.function(data))
        return self.funcs[fid]

    def use_instance(self, fid, args):
        """The C name of function fid instantiated at the concrete args, queued for lowering
        the first time it is used (whole-program monomorphization, M2). None if no body."""
        if self.func(fid) is None:
            return None
        key = (fid, tuple(args))
        if key not in self.inst:
            self.inst[key] = 'fn_%x_%d' % (fid, len(self.inst))
            self.pulled_by[key] = self.current
            self.pending.append(key)
        return self.inst[key]

    def callee(self, fr, env):
        """Resolve a call target statically -> (function id, concrete args)."""
        try:
            if fr[0] == 'Function':
                return fr[1], tuple(self.known(g, env) for g in fr[2])
            if fr[0] == 'Method':
                wit = self.known(fr[1], env)
                fid, margs = self.prog.method(wit, fr[2], fr[3])
                return fid, margs + tuple(self.known(g, env) for g in fr[4])
        except CC.ConcreteError as e:
            raise Unsupported('callee %s: %s' % (fr[0], e))
        raise Unsupported('call through %s (dyn tables are the next slice)' % fr[0])

    def known(self, g, env):
        if g[0] != 'Known':
            raise Unsupported('generic argument %s (run-time table) in a static call' % g[0])
        return env[g[1]]

    # ---- trait objects (M2): a TablePointer names a concrete witness W; its table is a static
    # descriptor holding W's table id. A generic argument FromTable(op) is the witness of the table
    # op points to, TablePart(op, k) part k of it (upstream interpreter operands.rt read_generic).
    # The program is closed, so a call with such arguments dispatches on the table id over every
    # table the program makes, each case resolved statically with that table's witness.

    def table_id(self, wit):
        if wit not in self.tables:
            self.tables[wit] = len(self.tables)
        return self.tables[wit]

    @staticmethod
    def table_operand(fr):
        """The one operand whose table a call's run-time generic arguments read, or None if all
        are Known. More than one distinct table operand is refused."""
        gs = list(fr[2]) if fr[0] == 'Function' else [fr[1]] + list(fr[4]) if fr[0] == 'Method' else []
        ops = {g[1] for g in gs if g[0] in ('FromTable', 'TablePart')}
        if len(ops) > 1:
            raise Unsupported('call reading %d run-time tables' % len(ops))
        return ops.pop() if ops else None

    def resolve(self, g, env, wit):
        """A generic argument, with `wit` the witness of the run-time table."""
        if g[0] == 'Known':
            return env[g[1]]
        if g[0] == 'FromTable':
            return wit
        if g[0] == 'TablePart':
            return self.prog.part(wit, g[2], CC.MAX_DEPTH)
        raise CC.ConcreteError('generic argument %r' % (g,))

    def callee_with(self, fr, env, wit):
        """(function id, concrete args) of a call target for one run-time table witness; raises
        ConcreteError when that table cannot serve the call (another trait, no such part)."""
        if fr[0] == 'Function':
            return fr[1], tuple(self.resolve(g, env, wit) for g in fr[2])
        if fr[0] == 'Method':
            fid, margs = self.prog.method(self.resolve(fr[1], env, wit), fr[2], fr[3])
            return fid, margs + tuple(self.resolve(g, env, wit) for g in fr[4])
        raise CC.ConcreteError('call through %s' % fr[0])

    def dyn_size_cases(self, site):
        """[(table id, bytes)] for a SizeFrom/AlignFrom of a run-time table's witness or part:
        the type's layout for every table that has that part (the program's tables are final)."""
        cases = []
        for wit, tid in sorted(self.tables.items(), key=lambda kv: kv[1]):
            try:
                c = self.resolve(site['g'], site['env'], wit)
            except CC.ConcreteError:
                continue
            try:
                L = self.lay.c(c)
            except (LAY.LayoutError, CC.ConcreteError) as e:
                raise Unsupported('size of %r through table %d: %s' % (c, tid, e))
            cases.append((tid, L.align if site['align'] else L.size))
        return cases

    def dyn_cases(self, site):
        """[(table id, C instance name)] for every table that can serve a dynamic call site."""
        cases, saved = [], self.current
        self.current = site['key']
        try:
            for wit, tid in list(self.tables.items()):
                try:
                    fid, cargs = self.callee_with(site['fr'], site['env'], wit)
                except CC.ConcreteError:
                    continue
                if self.names.get(fid) in SHIMS and fid not in self.crate_ids:
                    raise Unsupported('dynamic call to shim %s' % self.names.get(fid))
                cname = self.use_instance(fid, cargs)
                if cname is None:
                    raise Unsupported('dynamic call to %s (%s): no body' % (self.names.get(fid), hex(fid)))
                cases.append((tid, cname))
        finally:
            self.current = saved
        return cases

    def emit(self, s, ind):
        self.lines.append('    ' * ind + s)

    def operand(self, op, ltypes, gterms):
        if op[0] == 'Copy':
            return 'l%d' % op[1]
        if op[0] == 'Const':
            return None
        if op[0] == 'Wide':
            raise Unsupported('wide constant')
        raise Unsupported('operand %r' % (op,))

    def operand_expr_setup(self, op, ltypes, gterms, ind, tag):
        """Return a C expression naming an rv_t for the operand; emits a temp for constants."""
        if op[0] == 'Copy':
            return '&l%d' % op[1]
        if op[0] in ('Const', 'Wide'):
            # Wide (WideConstant) carries a u128, used only when the bits exceed u64::MAX; both are
            # the zero-extended bit pattern of the type (upstream constant_value)
            self.tmp += 1
            name = 'k%d_%d' % (tag, self.tmp)
            try:
                wide = ty_info(op[1], gterms)[0] == 'X'
            except Unsupported:
                wide = False   # a type ty_info refuses keeps the 64-bit constant (refused where it is used)
            if wide:
                bits = op[2] & ((1 << 128) - 1)
                self.emit('rv_t %s; rt_scalar128(&%s, %dULL, %dULL);' % (name, name, bits & ((1 << 64) - 1), bits >> 64), ind)
            elif op[0] == 'Wide':
                raise Unsupported('wide constant %#x of type %r' % (op[2], op[1]))
            else:
                self.emit('rv_t %s; rt_scalar(&%s, %dULL);' % (name, name, op[2] & ((1 << 64) - 1)), ind)
            return '&' + name
        raise Unsupported('operand %r' % (op,))

    def operand_cls(self, op, ltypes, gterms):
        if op[0] == 'Copy':
            return ltypes[op[1]][0]
        return ty_info(op[1], gterms)[0]

    def place(self, pl, ltypes, gterms, ind):
        """Lower a place (pointer + typed projections) to an address. Returns (C name, Layout
        of the projected place). Offsets are static, from tools/layout.py; an Element
        projection adds index * element size at run time."""
        ptr, ty, projs = pl[1], pl[2], pl[3]
        base = self.operand_expr_setup(ptr, ltypes, gterms, ind, 7)
        L = self.layout(ty, gterms)
        self.tmp += 1
        nm = 'pl%d' % self.tmp
        self.emit('rv_t %s; rt_place_at(&%s, %s, 0);' % (nm, nm, base), ind)
        off = 0
        for pr in projs:
            if pr[0] == 'Field':
                var, idx = pr[1], pr[2]
                if var >= len(L.variants) or idx >= len(L.variants[var]):
                    raise Unsupported('field %d.%d of %r' % (var, idx, L))
                foff, F, fty = L.variants[var][idx]
                off += foff
                L = F
            elif pr[0] == 'Element':
                if L.elem is None:
                    raise Unsupported('element projection on non-array %r' % (L,))
                if off:
                    self.emit('%s.addr += %dULL;' % (nm, off), ind)
                    off = 0
                ix = self.operand_expr_setup(pr[1], ltypes, gterms, ind, 7)
                self.emit('rt_place_index(&%s, %s, %dULL);' % (nm, ix, L.elem.size), ind)
                L = L.elem
            elif pr[0] == 'Further':
                # the place of the same type that is n further on: address += n * size(type),
                # wrapping; n is U64 or I64 and the u64 multiply-add wraps the same for both
                if off:
                    self.emit('%s.addr += %dULL;' % (nm, off), ind)
                    off = 0
                n = self.operand_expr_setup(pr[1], ltypes, gterms, ind, 7)
                self.emit('rt_place_index(&%s, %s, %dULL);' % (nm, n, L.size), ind)
            elif pr[0] == 'Unaligned':
                # address and type unchanged; later accesses need alignment 1. Every runtime
                # place access (rt_load_sized/rt_store_sized/rt_load/rt_store) is a byte memcpy,
                # so nothing to emit.
                pass
            else:
                raise Unsupported('projection %r' % (pr[0],))
        if off:
            self.emit('%s.addr += %dULL;' % (nm, off), ind)
        return nm, L

    def simd_of(self, ty, gterms):
        """(lanes, lane cls, lane bits, signed, lane bytes) if ty is a Simd type, else None.
        Lanes must be integers or bools."""
        if not (isinstance(ty, str) and ty.startswith('Term(')):
            return None
        try:
            v = gterms.ty(ty)
        except CC.ConcreteError as e:
            raise Unsupported('type %s: %s' % (ty, e))
        if v[0] != 'Simd':
            return None
        if v[1][0] != 'S':
            raise Unsupported('simd lane %s' % CC.short(v[1]))
        cls, bits, signed = ty_info(v[1][1], gterms)
        if cls not in ('1', '2', '4', '8', 'b'):
            raise Unsupported('simd lane %s' % CC.short(v[1]))
        return (v[2], cls, bits or 8, signed, 1 if cls == 'b' else int(cls))

    def lane_operand(self, op, ctx, ind):
        """C expression for one lane (index `ln`) of an operand: a Simd local gives its lane,
        anything else stands for itself in every lane (upstream lane_of)."""
        ltypes, gterms = ctx['ltypes'], ctx['gterms']
        if op[0] == 'Copy':
            sv = self.simd_of(ctx['raw'][op[1]], gterms)
            if sv:
                n, cls, bits, signed, es = sv
                self.tmp += 1
                nm = 'ln%d' % self.tmp
                self.emit('rv_t %s; rt_extract_at(&%s, &l%d, ln * %dU, %d, \'%s\');' % (nm, nm, op[1], es, es, cls), ind)
                return '&' + nm
        return self.operand_expr_setup(op, ltypes, gterms, ind, 9)

    def lane_rvalue(self, out, rv, ctx, ind):
        """Evaluate a lane rvalue into rv_t `out`: only Operand and integer Binary, the forms the
        reachable library bodies use (upstream allows a few more; those are refused here)."""
        gterms = ctx['gterms']
        if rv[0] == 'Operand':
            self.emit('rt_copy(&%s, %s);' % (out, self.lane_operand(rv[1], ctx, ind)), ind)
            return
        if rv[0] == 'Binary':
            op = rv[1]
            name, mode = op[0], (op[1] if len(op) > 1 else 'Strict')
            if (name not in BINOPS or name in ('Min', 'Max') and mode != 'Strict'
                    or name in ('RotateLeft', 'RotateRight')):  # lane rotates: untested, refused
                raise Unsupported('vector lane binary op %s(%s)' % (name, mode))
            cls, bits, signed = ty_info(rv[2], gterms)
            if cls not in ('1', '2', '4', '8'):
                raise Unsupported('vector lane binary op %s on %r' % (name, rv[2]))
            a = self.lane_operand(rv[3], ctx, ind)
            b = self.lane_operand(rv[4], ctx, ind)
            self.emit('rt_binary(&%s, %s, %d, %d, %d, %s, %s);' % (out, BINOPS[name], MODE_INDEX.get(mode, 0), bits, 1 if signed else 0, a, b), ind)
            return
        raise Unsupported('vector lane rvalue %s' % rv[0])

    def vector(self, dst, op, ctx, ind):
        """Statement::Vector, as scalar per-lane C (upstream denotation/vectors.rt). Only the ops
        reachable from ordinary programs are lowered; every other op is refused."""
        ltypes, gterms, raw = ctx['ltypes'], ctx['gterms'], ctx['raw']
        name = op[0]
        if name in ('FromArray', 'ToArray'):
            # same lanes, same bytes: an array <-> a vector of its element type
            src = op[1]
            Ls, Ld = self.layout(self.local_type(src, ctx), gterms), self.layout(raw[dst], gterms)
            want_src, want_dst = ('array', 'simd') if name == 'FromArray' else ('simd', 'array')
            if Ls.kind != want_src or Ld.kind != want_dst or Ls.size != Ld.size or Ls.count != Ld.count:
                raise Unsupported('vector %s from %s to %s' % (name, Ls, Ld))
            self.emit('rt_copy(&l%d, %s);' % (dst, self.operand_expr_setup(src, ltypes, gterms, ind, 9)), ind)
            return
        if name == 'ToBitmask':
            # bit i = lane i (a bool lane's value, else its top bit), lanes <= 64, into a u64
            src = op[1]
            sv = self.simd_of(self.local_type(src, ctx), gterms)
            if not sv or sv[0] > 64 or ltypes[dst][0] != '8':
                raise Unsupported('vector ToBitmask of %r into %r' % (src, ltypes[dst]))
            n, cls, bits, signed, es = sv
            s = self.operand_expr_setup(src, ltypes, gterms, ind, 9)
            self.emit('rt_to_bitmask(&l%d, %s, %d, %d, %d);' % (dst, s, n, es, 1 if cls == 'b' else 0), ind)
            return
        if name not in ('EachLane', 'AllOnesIf', 'Select'):
            raise Unsupported('vector op %s' % name)
        sv = self.simd_of(raw[dst], gterms)
        if not sv:
            raise Unsupported('vector %s into a non-simd local' % name)
        n, cls, bits, signed, es = sv
        if name == 'AllOnesIf' and cls == 'b':
            raise Unsupported('vector AllOnesIf into bool lanes')
        self.tmp += 1
        acc = 'vacc%d' % self.tmp
        self.emit('{ rv_t %s; rt_lanes_begin(&%s, %d);' % (acc, acc, n * es), ind)
        self.emit('for (uint32_t ln = 0; ln < %dU; ln++) {' % n, ind + 1)
        i2 = ind + 2
        self.tmp += 1
        res = 'lres%d' % self.tmp
        self.emit('rv_t %s;' % res, i2)
        if name == 'EachLane':
            self.lane_rvalue(res, op[1], ctx, i2)
        elif name == 'AllOnesIf':
            # the lane test is a bool; the lane becomes all ones of the lane type, or 0
            self.lane_rvalue(res, op[1], ctx, i2)
            self.emit('rt_scalar(&%s, (rt_get_bits(&%s) & 1) ? rt_mask(%d) : 0);' % (res, res, bits), i2)
        else:
            m, a, b = op[1], op[2], op[3]
            if m[0] not in ('TopBits', 'TrueLanes'):
                raise Unsupported('vector Select mask %s' % m[0])
            mv = self.lane_operand(m[1], ctx, i2)
            mbits = 1
            if m[0] == 'TopBits':
                msv = self.simd_of(self.local_type(m[1], ctx), gterms)
                mbits = msv[2] if msv else (ty_info(self.local_type(m[1], ctx), gterms)[1] or 64)
            av = self.lane_operand(a, ctx, i2)
            bv = self.lane_operand(b, ctx, i2)
            test = ('(rt_get_bits(%s) >> %d) & 1' % (mv, mbits - 1)) if m[0] == 'TopBits' else ('rt_get_bits(%s) & 1' % mv)
            self.emit('rt_copy(&%s, (%s) ? %s : %s);' % (res, test, av, bv), i2)
        self.emit('rt_lane_put(&%s, ln, %d, &%s);' % (acc, es, res), i2)
        self.emit('}', ind + 1)
        self.emit('rt_copy(&l%d, &%s); }' % (dst, acc), ind + 1)

    def own(self, dst, ctx, ind):
        """After a statement writes local dst: a local larger than an inline value takes the
        bytes it now refers to into its own buffer (value semantics; see rt_own)."""
        if dst in ctx['big']:
            self.emit('rt_own(&l%d, lbuf%d, %d);' % (dst, dst, ctx['big'][dst]), ind)

    def release_storage(self, scopes, ind):
        """Free the WithStorage blocks among `scopes` (a slice of the scope stack, outermost
        first) on a jump out of them: restore the outermost one's saved arena mark."""
        for e in scopes:
            if e[0] == 'storage':
                self.emit('rt_with_storage_end(save_%d);' % e[1], ind)
                return

    def body(self, stmts, ctx, ind):
        for s in stmts:
            self.stmt(s, ctx, ind)

    def stmt(self, s, ctx, ind):
        k = s[0]
        ltypes, gterms = ctx['ltypes'], ctx['gterms']
        if k == 'Assign':
            dst, rv = s[1], s[2]
            self.rvalue(dst, rv, ctx, ind)
            self.own(dst, ctx, ind)
        elif k == 'Call' and s[2][0] == 'Indirect':
            # through a function pointer: every instance has the C type
            # void (rv_t* ret, const rv_t* a0, ...), so the address is cast to the call's arity
            dst, fr, args = s[1], s[2], s[3]
            fp = self.operand_expr_setup(fr[1], ltypes, gterms, ind, 3)
            argexprs = [self.operand_expr_setup(a, ltypes, gterms, ind, 3) for a in args]
            sig = 'void (*)(rv_t*%s)' % ''.join(', const rv_t*' for _ in args)
            self.emit('((%s)(uintptr_t)rt_ptr(%s))(&l%d%s);' % (sig, fp, dst, ''.join(', ' + a for a in argexprs)), ind)
            self.own(dst, ctx, ind)
        elif k == 'Call' and self.table_operand(s[2]) is not None:
            # generic arguments from a run-time table: a dispatcher over every table (see dyn_cases)
            dst, fr, args = s[1], s[2], s[3]
            top = self.operand_expr_setup(self.table_operand(fr), ltypes, gterms, ind, 3)
            argexprs = [self.operand_expr_setup(a, ltypes, gterms, ind, 3) for a in args]
            n = len(self.dyn_sites)
            self.dyn_sites.append({'fr': fr, 'env': gterms, 'key': self.current, 'nargs': len(args)})
            self.emit('dyn_%d(rt_table_id(%s), &l%d%s);' % (n, top, dst, ''.join(', ' + a for a in argexprs)), ind)
            self.own(dst, ctx, ind)
        elif k == 'Call':
            dst, fr, args = s[1], s[2], s[3]
            fid, cargs = self.callee(fr, gterms)
            callee = self.names.get(fid)
            argexprs = [self.operand_expr_setup(a, ltypes, gterms, ind, 3) for a in args]
            # M1 boundary shims still intercept their std functions (to be replaced by real
            # lowering + system-call shims); everything else is an instance
            cname = None if (callee in SHIMS and fid not in self.crate_ids) else self.use_instance(fid, cargs)
            if cname:
                self.emit('%s(&l%d%s);' % (cname, dst, ''.join(', ' + a for a in argexprs)), ind)
            elif callee in SHIMS:
                fn, arity = SHIMS[callee]
                if fn == 'rt_call_exit' or fn == 'rt_call_failed_operator':
                    if fn == 'rt_call_exit':
                        self.emit('rt_call_exit(%s);' % argexprs[0], ind)
                    else:
                        self.emit('rt_call_failed_operator();', ind)
                elif fn in ('rt_call_enter_main', 'rt_call_stdout', 'rt_call_exitcode_success'):
                    self.emit('%s(&l%d);' % (fn, dst), ind)
                elif fn == 'rt_call_drop':
                    self.emit('rt_call_drop(&l%d);' % dst, ind)
                else:
                    self.emit('%s(&l%d, %s);' % (fn, dst, argexprs[-1] if fn != 'rt_call_leave_main' else argexprs[0]), ind)
            else:
                raise Unsupported('call to %s (%s): no body in the crate or the library .rtb files' % (callee, hex(fid)))
            self.own(dst, ctx, ind)
        elif k == 'Vector':
            self.vector(s[1], s[2], ctx, ind)
            self.own(s[1], ctx, ind)
        elif k == 'Bulk':
            # Bulk(local, op, [pointer, second, size]): 0 CopyBytes, 1 CopyNonoverlapping,
            # 2 FillBytes, 3 CompareBytes; result () for 0-2, i8 for 3
            dst, op, args = s[1], s[2], s[3]
            if op not in (0, 1, 2, 3):
                raise Unsupported('bulk op %r' % (op,))
            if len(args) != 3:
                raise Unsupported('bulk op %d with %d operands' % (op, len(args)))
            want = '1' if op == 3 else 'u'
            if ltypes[dst][0] != want:
                raise Unsupported('bulk op %d into a %r local' % (op, ltypes[dst][0]))
            ax = [self.operand_expr_setup(a, ltypes, gterms, ind, 4) for a in args]
            self.emit('rt_bulk(&l%d, %d, %s, %s, %s);' % (dst, op, ax[0], ax[1], ax[2]), ind)
        elif k == 'Store':
            pl, val = s[1], s[2]
            nm, L = self.place(pl, ltypes, gterms, ind)
            v = self.operand_expr_setup(val, ltypes, gterms, ind, 4)
            cls = self.operand_cls(val, ltypes, gterms)
            if cls == 'A':
                self.emit('rt_store_sized(&%s, %s, %d);' % (nm, v, L.size), ind)
            else:
                self.emit('rt_store(&%s, %s, \'%s\');' % (nm, v, cls), ind)
        elif k == 'Cond':
            c = self.operand_expr_setup(s[1], ltypes, gterms, ind, 5)
            self.emit('if (rt_get_bits(%s) & 1) {' % c, ind)
            self.body(s[2], ctx, ind + 1)
            self.emit('} else {', ind)
            self.body(s[3], ctx, ind + 1)
            self.emit('}', ind)
        elif k == 'Switch' and self.operand_cls(s[1], ltypes, gterms) == 'X':
            # a u128/i128 operand: keys are u128 bit patterns, compared on both 64-bit halves;
            # an if-chain (Exit is always a goto, so no C break is needed)
            c = self.operand_expr_setup(s[1], ltypes, gterms, ind, 5)
            kw = 'if'
            for arm in s[2]:
                test = ' || '.join('rt_is128(%s, %dULL, %dULL)' % (c, key & ((1 << 64) - 1), (key >> 64) & ((1 << 64) - 1))
                                   for key in arm[1]) or '0'
                self.emit('%s (%s) {' % (kw, test), ind)
                self.body(arm[2], ctx, ind + 1)
                self.emit('}', ind)
                kw = 'else if'
            self.emit('else {' if s[2] else '{', ind)
            self.body(s[3], ctx, ind + 1)
            self.emit('}', ind)
        elif k == 'Switch':
            c = self.operand_expr_setup(s[1], ltypes, gterms, ind, 5)
            self.emit('switch (rt_get_bits(%s)) {' % c, ind)
            for arm in s[2]:
                for key in arm[1]:
                    self.emit('case %d:' % key, ind)
                self.emit('{', ind)
                self.body(arm[2], ctx, ind + 1)
                self.emit('break;', ind + 1)
                self.emit('}', ind)
            self.emit('default: {', ind)
            self.body(s[3], ctx, ind + 1)
            self.emit('break;', ind + 1)
            self.emit('}', ind)
            self.emit('}', ind)
        elif k == 'Block':
            # each Block/Loop scope gets its own label number within the C function: naming
            # labels by nesting depth made sibling scopes at the same depth collide (C2045)
            ctx['labels'] += 1
            lab = ctx['labels']
            ctx['depth'].append(('block', lab))
            self.emit('{ /* block %d */' % lab, ind)
            self.body(s[1], ctx, ind + 1)
            self.emit('blk_%d_%d: ;' % (ctx['id'], lab), ind)
            self.emit('}', ind)
            ctx['depth'].pop()
        elif k == 'Loop':
            # a Loop is left only by an Exit to an enclosing Block (or a Return); falling off
            # its body, or an Exit to it, runs it again from the head label
            ctx['labels'] += 1
            lab = ctx['labels']
            ctx['depth'].append(('loop', lab))
            self.emit('for (;;) { /* loop %d */' % lab, ind)
            self.emit('head_%d_%d: ;' % (ctx['id'], lab), ind + 1)
            self.body(s[1], ctx, ind + 1)
            self.emit('}', ind)
            ctx['depth'].pop()
        elif k == 'Exit':
            # upstream: count outward over Block/Loop scopes only (n = 0 is the innermost);
            # an Exit to a Loop restarts it (continue), an Exit to a Block leaves it (break).
            # Always a goto: a C `break`/`continue` would be captured by a C switch (MIR Switch)
            # or by the wrong loop.
            n = s[1]
            depth = ctx['depth']
            # the scope stack also holds WithStorage entries; Exit counts only Block/Loop
            scopes = [i for i, e in enumerate(depth) if e[0] != 'storage']
            if n >= len(scopes):
                raise Unsupported('exit %d beyond nesting' % n)
            t = scopes[len(scopes) - 1 - n]
            kind, lab = depth[t]
            # leaving the target's body frees every WithStorage block opened inside it; the
            # arena is LIFO, so restoring the outermost one's saved mark frees them all
            self.release_storage(depth[t + 1:], ind)
            if kind == 'loop':
                self.emit('goto head_%d_%d;' % (ctx['id'], lab), ind)
            else:
                self.emit('goto blk_%d_%d;' % (ctx['id'], lab), ind)
        elif k == 'Return':
            v = self.operand_expr_setup(s[1], ltypes, gterms, ind, 6)
            if ctx['ret_big']:
                # copy the bytes into the caller's buffer while they are still live
                self.emit('rt_ret_big(ret, %s, %d);' % (v, ctx['ret_big']), ind)
            else:
                self.emit('rt_copy(ret, %s);' % v, ind)
            # a Return leaves every WithStorage body of this function: free them (after the copy)
            self.release_storage(ctx['depth'], ind)
            self.emit('return;', ind)
        elif k == 'WithStorage':
            local, ty, inner = s[1], s[2], s[3]
            L = self.layout(ty, gterms)
            self.emit('{ uint64_t save_%d;' % local, ind)
            self.emit('rt_with_storage_begin(&l%d, %d, %d, &save_%d);' % (local, max(L.size, 1), max(L.align, 1), local), ind + 1)
            ctx['depth'].append(('storage', local))
            self.body(inner, ctx, ind + 1)
            ctx['depth'].pop()
            self.emit('rt_with_storage_end(save_%d);' % local, ind + 1)
            self.emit('}', ind)
        elif k == 'Unreachable':
            self.emit('rt_panic("unreachable");', ind)
        elif k == 'Abort':
            self.emit('rt_panic("abort");', ind)
        else:
            raise Unsupported('statement %s' % k)

    def float_cast(self, dst, rv, ctx, ind):
        """The casts that involve a float (upstream casts.rt), and SaturatingCast/BitCast/
        RoundingCast, which only floats reach here: RoundingCast float -> float (f32 -> f64 exact,
        f64 -> f32 rounds once) and integer -> float (nearest, ties to even, from any width up to
        128), SaturatingCast float -> integer up to 64 bits (truncates, clamps, NaN -> 0), and
        BitCast between a float and the unsigned integer of its width: the forms core's `as`,
        From, to_bits/from_bits and the MaybeNan operators use. The exact Cast and the
        TruncatingCast with a float side (core reaches neither), SaturatingCast to 128 bits (core's
        `as u128` goes through u64 and the bits) and between integers stay refused."""
        ltypes, gterms = ctx['ltypes'], ctx['gterms']
        k = rv[0]
        if k == 'RoundingCast':
            mode, fty, tty, src = rv[1], rv[2], rv[3], rv[4]
            if mode not in FLOAT_MODES:
                raise Unsupported('RoundingCast(%s)' % mode)
        else:
            fty, tty, src = rv[1], rv[2], rv[3]
        f, t = ty_info(fty, gterms), ty_info(tty, gterms)
        a = self.operand_expr_setup(src, ltypes, gterms, ind, 1)
        if f[0] in FLOAT_CLS and t[0] in FLOAT_CLS and k == 'RoundingCast':
            self.emit('rt_f2f(&l%d, %d, %d, %s);' % (dst, 1 if f[0] == 'd' else 0, 1 if t[0] == 'd' else 0, a), ind)
        elif f[0] in INT_CLS and t[0] in FLOAT_CLS and k == 'RoundingCast':
            self.emit('rt_i2f(&l%d, %d, %d, %d, %s);' % (dst, f[1], 1 if f[2] else 0, 1 if t[0] == 'd' else 0, a), ind)
        elif f[0] in FLOAT_CLS and t[0] in ('1', '2', '4', '8') and k == 'SaturatingCast':
            self.emit('rt_f2i_sat(&l%d, %d, %d, %d, %s);' % (dst, 1 if f[0] == 'd' else 0, t[1], 1 if t[2] else 0, a), ind)
        elif k == 'BitCast' and ((f[0], t[0]) in (('f', '4'), ('d', '8')) and not t[2]
                                 or (f[0], t[0]) in (('4', 'f'), ('8', 'd')) and not f[2]):
            self.emit('rt_scalar(&l%d, rt_get_bits(%s) & rt_mask(%d));' % (dst, a, f[1]), ind)
        else:
            raise Unsupported('%s from %r to %r' % (k, fty, tty))

    def rvalue(self, dst, rv, ctx, ind):
        ltypes, gterms = ctx['ltypes'], ctx['gterms']
        k = rv[0]
        if k == 'Operand':
            v = self.operand_expr_setup(rv[1], ltypes, gterms, ind, 1)
            self.emit('rt_copy(&l%d, %s);' % (dst, v), ind)
        elif k == 'Binary':
            op = rv[1]
            name = op[0]
            if name not in BINOPS and name not in FBINOPS:
                raise Unsupported('binary op %s' % name)
            mode = op[1] if len(op) > 1 else 'Strict'
            cls, bits, signed = ty_info(rv[2], gterms)
            if cls in FLOAT_CLS:
                # upstream float_binary: both operands of the type's format (CopySign's second too)
                if name not in FBINOPS or mode not in FLOAT_MODES or self.operand_cls(rv[4], ltypes, gterms) != cls:
                    raise Unsupported('binary op %s(%s) on %r' % (name, mode, rv[2]))
                a = self.operand_expr_setup(rv[3], ltypes, gterms, ind, 1)
                b = self.operand_expr_setup(rv[4], ltypes, gterms, ind, 1)
                self.emit('rt_fbinary(&l%d, %s, %d, %s, %s);' % (dst, FBINOPS[name], 1 if cls == 'd' else 0, a, b), ind)
                return
            if name not in BINOPS:   # CopySign is float-only
                raise Unsupported('binary op %s' % name)
            if cls == 'X':
                # u128/i128: rt_binary128 on two 64-bit halves. Min/Max exist only in Strict mode;
                # a shift or rotate amount may be any integer type, so its width and sign go along.
                if name in ('Min', 'Max') and mode != 'Strict' or mode not in MODE_INDEX:
                    raise Unsupported('binary op %s(%s) on %r' % (name, mode, rv[2]))
                if name in ('Shl', 'Shr', 'RotateLeft', 'RotateRight'):
                    bcls, bbits, bsigned = ty_info(self.local_type(rv[4], ctx), gterms)
                    if bcls not in ('1', '2', '4', '8', 'X'):
                        raise Unsupported('binary op %s by a %r amount' % (name, bcls))
                else:
                    bbits, bsigned = bits, signed
                a = self.operand_expr_setup(rv[3], ltypes, gterms, ind, 1)
                b = self.operand_expr_setup(rv[4], ltypes, gterms, ind, 1)
                self.emit('rt_binary128(&l%d, %s, %d, %d, %s, %s, %d, %d);' % (dst, BINOPS[name], MODE_INDEX[mode], 1 if signed else 0, a, b, bbits, 1 if bsigned else 0), ind)
                return
            if name in ('Min', 'Max'):
                # upstream: integer Min/Max exist only in Strict mode (anything else is
                # InvalidOperands); float Min/Max have NaN/±0 rules not implemented here
                if mode != 'Strict':
                    raise Unsupported('binary op %s(%s)' % (name, mode))
                if cls not in ('1', '2', '4', '8'):
                    raise Unsupported('binary op %s on %r' % (name, rv[2]))
            if name in ('RotateLeft', 'RotateRight') and cls not in ('1', '2', '4', '8'):
                # upstream bitwise(): integers only; the amount may be any integer type
                raise Unsupported('binary op %s on %r' % (name, rv[2]))
            if name in ('Shl', 'Shr'):
                # upstream shift_amount: the amount is of any integer type, so its width and sign
                # go along (rt_shift); Strict needs 0 <= n < width, Wrapping reduces n mod width.
                # Saturating/AnyNan are InvalidOperands upstream.
                if cls not in ('1', '2', '4', '8') or mode not in ('Strict', 'Wrapping'):
                    raise Unsupported('binary op %s(%s) on %r' % (name, mode, rv[2]))
                bcls, bbits, bsigned = ty_info(self.local_type(rv[4], ctx), gterms)
                if bcls not in ('1', '2', '4', '8', 'X'):
                    raise Unsupported('binary op %s by a %r amount' % (name, bcls))
                a = self.operand_expr_setup(rv[3], ltypes, gterms, ind, 1)
                b = self.operand_expr_setup(rv[4], ltypes, gterms, ind, 1)
                self.emit('rt_shift(&l%d, %s, %d, %d, %d, %s, %s, %d, %d);' % (dst, BINOPS[name], MODE_INDEX[mode], bits or 64,
                                                                           1 if signed else 0, a, b, bbits or 64, 1 if bsigned else 0), ind)
                return
            if name in ('Eq', 'Ne', 'Lt', 'Le', 'Gt', 'Ge'):
                pass
            a = self.operand_expr_setup(rv[3], ltypes, gterms, ind, 1)
            b = self.operand_expr_setup(rv[4], ltypes, gterms, ind, 1)
            self.emit('rt_binary(&l%d, %s, %d, %d, %d, %s, %s);' % (dst, BINOPS[name], MODE_INDEX.get(mode, 0), bits or 64, 1 if signed else 0, a, b), ind)
        elif k == 'Unary':
            op = rv[1]
            opname = op if isinstance(op, str) else op[0]
            cls, bits, signed = ty_info(rv[2], gterms)
            a = self.operand_expr_setup(rv[3], ltypes, gterms, ind, 1)
            if cls in FLOAT_CLS:
                # upstream float_unary: Neg, Abs (sign-bit ops), IsNan (-> bool), Sqrt and ToWhole
                # (rounding 0..4) in Strict or AnyNan mode. Canonical (no path in core or std reaches
                # it), Not and the counts stay refused.
                wide = 1 if cls == 'd' else 0
                fmode = op[1] if not isinstance(op, str) else 'Strict'
                fop = {'Neg': 'OPF_NEG', 'Abs': 'OPF_ABS', 'IsNan': 'OPF_ISNAN', 'Sqrt': 'OPF_SQRT'}.get(opname)
                if opname == 'ToWhole' and fmode in FLOAT_MODES and op[2] in (0, 1, 2, 3, 4):
                    self.emit('rt_ftowhole(&l%d, %d, %d, %s);' % (dst, wide, op[2], a), ind)
                elif fop and fmode in FLOAT_MODES:
                    self.emit('rt_funary(&l%d, %s, %d, %s);' % (dst, fop, wide, a), ind)
                else:
                    raise Unsupported('unary op %r on %r' % (op, rv[2]))
                return
            if cls == 'X':
                # u128/i128 (rt_unary128): Not, Neg (exact), the bit counts (in the same type), byte
                # swap, bit reversal, and Abs(Wrapping) on signed; other Abs modes stay refused
                if opname == 'Not':
                    self.emit('rt_not128(&l%d, %s);' % (dst, a), ind)
                elif opname in UNOPS_INT:
                    self.emit('rt_unary128(&l%d, %s, %d, %s);' % (dst, UNOPS_INT[opname], 1 if signed else 0, a), ind)
                elif opname == 'Abs' and op[1] == 'Wrapping' and signed:
                    self.emit('rt_unary128(&l%d, OPU_ABS, 1, %s);' % (dst, a), ind)
                else:
                    raise Unsupported('unary op %s on %r' % (op, rv[2]))
            elif opname == 'Not':
                self.emit('rt_not(&l%d, %d, %d, %s);' % (dst, bits or 64, 1 if cls == 'b' else 0, a), ind)
            elif opname in UNOPS_INT and cls in ('1', '2', '4', '8'):
                # integers only; float Neg/IsNan/Sqrt and Abs/ToWhole stay refused
                self.emit('rt_unary_int(&l%d, %s, %d, %d, %s);' % (dst, UNOPS_INT[opname], bits or 64, 1 if signed else 0, a), ind)
            elif opname == 'Abs' and op[1] == 'Wrapping' and signed and cls in ('1', '2', '4', '8'):
                # upstream int_unary: Abs is signed-only, int_result(mode, |a|); core reaches it only
                # as wrapping_abs (Wrapping). Strict/Saturating and unsigned stay refused below.
                self.emit('rt_unary_int(&l%d, OPU_ABS, %d, 1, %s);' % (dst, bits or 64, a), ind)
            elif opname == 'Abs':
                raise Unsupported('unary op Abs(%s) on %r' % (op[1], rv[2]))
            else:
                raise Unsupported('unary op %s on %r' % (opname, rv[2]))
        elif k in ('Cast', 'TruncatingCast', 'SaturatingCast', 'BitCast', 'RoundingCast') and (
                k in ('SaturatingCast', 'BitCast', 'RoundingCast')
                or ty_info(rv[1], gterms)[0] in FLOAT_CLS or ty_info(rv[2], gterms)[0] in FLOAT_CLS):
            self.float_cast(dst, rv, ctx, ind)
        elif k == 'ChooseBits':
            # a MaybeNan's bits as the plain float: a NaN keeps the bits it was computed with
            fmt, src = rv[1], rv[2]
            if fmt not in (0, 1) or self.operand_cls(src, ltypes, gterms) != 'fd'[fmt] or ltypes[dst][0] != 'fd'[fmt]:
                raise Unsupported('ChooseBits(%r) of %r into a %r local' % (fmt, src, ltypes[dst][0]))
            self.emit('rt_copy(&l%d, %s);' % (dst, self.operand_expr_setup(src, ltypes, gterms, ind, 1)), ind)
        elif k == 'MulAdd':
            # a * b + c rounded once (upstream floats::mul_add), Strict or AnyNan
            mode, cls = rv[1], ty_info(rv[2], gterms)[0]
            if cls not in FLOAT_CLS or mode not in FLOAT_MODES or any(self.operand_cls(o, ltypes, gterms) != cls for o in rv[3:6]):
                raise Unsupported('MulAdd(%s) on %r' % (mode, rv[2]))
            xs = [self.operand_expr_setup(o, ltypes, gterms, ind, 1) for o in rv[3:6]]
            self.emit('rt_fma(&l%d, %d, %s, %s, %s);' % ((dst, 1 if cls == 'd' else 0) + tuple(xs)), ind)
        elif k in ('Cast', 'TruncatingCast'):
            f = ty_info(rv[1], gterms); t = ty_info(rv[2], gterms)
            a = self.operand_expr_setup(rv[3], ltypes, gterms, ind, 1)
            if (t[0] == 'X' or f[0] == 'X') and 'p' in (t[0], f[0]):
                raise Unsupported('%s between a 128-bit integer and a pointer' % k)
            if t[0] == 'p' or f[0] == 'p':
                self.emit('rt_copy(&l%d, %s); l%d.addr = rt_get_bits(&l%d) ? rt_get_bits(&l%d) : l%d.addr;' % (dst, a, dst, dst, dst, dst), ind)
            elif t[0] == 'X' or f[0] == 'X':
                # to or from u128/i128: the source's value extended to 128 bits, then truncated
                self.emit('rt_cast_wide(&l%d, %d, %d, %d, %s);' % (dst, f[1] or 64, 1 if f[2] else 0, t[1] or 64, a), ind)
            else:
                self.emit('rt_cast(&l%d, %d, %d, %d, %s);' % (dst, f[1] or 64, 1 if f[2] else 0, t[1] or 64, a), ind)
        elif k == 'StaticPointer':
            sid = rv[1]
            if sid == INPUT_BOUNDS:
                # std::env's `inputs()`: upstream's runtime defines _input_bounds (2001), never a
                # crate; the Win32 start code fills rt_input_bounds (six pointers, read-only)
                self.emit('rt_static_ptr(&l%d, rt_input_bounds, sizeof rt_input_bounds);' % dst, ind)
                return
            if sid not in self.statics:
                self.pull_static(sid)
            if sid not in self.statics:
                # could be the static's declaration id rather than its inner id
                raise Unsupported('static %s not found' % hex(sid))
            self.emit('rt_static_ptr(&l%d, &st_%x, sizeof st_%x);' % (dst, sid, sid), ind)
        elif k == 'FunctionPointer':
            # the address of the instance the reference resolves to statically, as for a direct
            # call; an Indirect call casts it back. M1 shims have no C function to point at.
            fid, cargs = self.callee(rv[1], gterms)
            if self.names.get(fid) in SHIMS and fid not in self.crate_ids:
                raise Unsupported('function pointer to shim %s' % self.names.get(fid))
            cname = self.use_instance(fid, cargs)
            if cname is None:
                raise Unsupported('function pointer to %s (%s): no body' % (self.names.get(fid), hex(fid)))
            self.emit('rt_scalar(&l%d, (uint64_t)(uintptr_t)&%s); l%d.addr = rt_get_bits(&l%d);' % (dst, cname, dst, dst), ind)
        elif k == 'TablePointer':
            # the table of the witness the term names: a static descriptor holding its table id
            try:
                wit = gterms[rv[1]]
            except CC.ConcreteError as e:
                raise Unsupported('TablePointer: %s' % e)
            tid = self.table_id(wit)
            self.emit('rt_static_ptr(&l%d, tb_%d, sizeof tb_%d);' % (dst, tid, tid), ind)
        elif k == 'ThreadLocalPointer':
            # upstream: each thread's first use allocates a zeroed block of the declared type's
            # layout. Each thread local is a __declspec(thread) array of that size and alignment:
            # the loader gives every thread its own zero-filled copy (rattle_win_rt.h, M4C).
            tid = rv[1]
            if tid not in self.thread_locals:
                self.thread_locals[tid] = self.thread_local_layout(tid)
            _, size, align = self.thread_locals[tid]
            if align > 16:
                self.emit('rt_static_ptr(&l%d, (void*)(((uintptr_t)tl_%x + %d) & ~(uintptr_t)%d), %d);'
                          % (dst, tid, align - 1, align - 1, max(size, 1)), ind)
            else:
                self.emit('rt_static_ptr(&l%d, &tl_%x, sizeof tl_%x);' % (dst, tid, tid), ind)
        elif k in ('SizeOf', 'AlignOf'):
            L = self.layout(rv[1], gterms)
            self.emit('rt_scalar(&l%d, %dULL);' % (dst, L.size if k == 'SizeOf' else L.align), ind)
        elif k in ('SizeFrom', 'AlignFrom') and rv[1][0] in ('FromTable', 'TablePart'):
            # the size or alignment of a type a run-time table names (a trait object's concrete
            # type): dsz_N(table id), a switch over every table (see generate)
            top = self.operand_expr_setup(rv[1][1], ltypes, gterms, ind, 2)
            n = len(self.dyn_sizes)
            self.dyn_sizes.append({'g': rv[1], 'env': gterms, 'align': k == 'AlignFrom', 'key': self.current})
            self.emit('rt_scalar(&l%d, dsz_%d(rt_table_id(%s)));' % (dst, n, top), ind)
        elif k in ('SizeFrom', 'AlignFrom'):
            try:
                L = self.lay.c(self.known(rv[1], gterms))
            except (LAY.LayoutError, CC.ConcreteError) as e:
                raise Unsupported('%s: %s' % (k, e))
            self.emit('rt_scalar(&l%d, %dULL);' % (dst, L.size if k == 'SizeFrom' else L.align), ind)
        elif k == 'ConstValue':
            try:
                t = gterms[rv[1]]
            except CC.ConcreteError as e:
                raise Unsupported('ConstValue: %s' % e)
            if t[0] != 'Const':
                raise Unsupported('ConstValue of %r' % (t,))
            self.emit('rt_scalar(&l%d, %dULL);' % (dst, t[1]), ind)
        elif k == 'Construct':
            fields = rv[3]
            exprs = [self.operand_expr_setup(f, ltypes, gterms, ind, 2) for f in fields]
            clss = ''.join(self.operand_cls(f, ltypes, gterms) for f in fields)
            L = self.layout(rv[1], gterms)
            var = rv[2]
            n = len(fields)
            if L.elem is not None:  # array: elements at i * element size
                offs = [i * L.elem.size for i in range(n)]
                sizes = [L.elem.size] * n
            else:
                if var >= len(L.variants) or len(L.variants[var]) != n:
                    raise Unsupported('construct variant %d with %d fields of %r' % (var, n, L))
                offs = [o for o, F, _ in L.variants[var]]
                sizes = [F.size for o, F, _ in L.variants[var]]
            tagoff, tagsize = L.tag if L.tag else (0, 0)
            arr = ', '.join(exprs) if exprs else '0'
            tables = ('{ rv_t* fs[] = {%s}; static const uint32_t of[] = {%s}, sz[] = {%s}; '
                      % (arr, ', '.join(map(str, offs)) or '0', ', '.join(map(str, sizes)) or '0'))
            if L.size > RT_VAL_BYTES:
                # a big local owns a buffer (see own); the value is built in stack scratch first
                if dst not in ctx['big']:
                    raise Unsupported('construct of %d bytes into a local without a buffer' % L.size)
                self.emit(tables + 'uint64_t cb[%d]; rt_construct_big(&l%d, (uint8_t*)cb, lbuf%d, %d, %d, %d, %d, fs, of, sz, "%s", %d); }'
                          % ((L.size + 7) // 8, dst, dst, var, L.size, tagoff, tagsize, clss, n), ind)
            else:
                self.emit(tables + 'rt_construct_at(&l%d, %d, %d, %d, %d, fs, of, sz, "%s", %d); }'
                          % (dst, var, L.size, tagoff, tagsize, clss, n), ind)
            if L.tag and L.tags[var] != var:   # the runtime wrote the index
                self.emit('rt_tag_write(rt_val_bytes(&l%d) + %d, %d, %dULL);' % (dst, tagoff, tagsize, L.tags[var]), ind)
        elif k == 'Extract':
            src = self.operand_expr_setup(rv[1], ltypes, gterms, ind, 2)
            L = self.layout(self.local_type(rv[1], ctx), gterms)
            var, idx = rv[2], rv[3]
            if L.elem is not None:
                off, size = idx * L.elem.size, L.elem.size
            else:
                if var >= len(L.variants) or idx >= len(L.variants[var]):
                    raise Unsupported('extract %d.%d of %r' % (var, idx, L))
                off, F, _ = L.variants[var][idx]
                size = F.size
            self.emit('rt_extract_at(&l%d, %s, %d, %d, \'%s\');' % (dst, src, off, size, ltypes[dst][0]), ind)
        elif k == 'VariantOf':
            src = self.operand_expr_setup(rv[1], ltypes, gterms, ind, 2)
            L = self.layout(self.local_type(rv[1], ctx), gterms)
            tagoff, tagsize = L.tag if L.tag else (0, 0)
            self.emit('rt_tag_of(&l%d, %s, %d, %d);' % (dst, src, tagoff, tagsize), ind)
            self.tag_to_variant(dst, L, ind)
        elif k == 'VariantAt':
            nm, L = self.place(rv[1], ltypes, gterms, ind)
            tagoff, tagsize = L.tag if L.tag else (0, 0)
            self.emit('rt_tag_at(&l%d, &%s, %d, %d);' % (dst, nm, tagoff, tagsize), ind)
            self.tag_to_variant(dst, L, ind)
        elif k == 'AddressOf':
            nm, L = self.place(rv[1], ltypes, gterms, ind)
            self.emit('rt_addr_of(&l%d, &%s);' % (dst, nm), ind)
        elif k == 'Intrinsic':
            intr, args = rv[1], rv[2]
            if intr[0] == 'Wide' and intr[1] in ('OverflowingAdd', 'OverflowingSub', 'OverflowingMul'):
                # the intrinsic's type is its result, the (value, overflowed) pair: the width and
                # sign come from the operands' integer type, not from that aggregate
                op0 = args[0]
                if op0[0] == 'Copy':
                    cls, bits, signed = ltypes[op0[1]]
                elif op0[0] == 'Const':
                    cls, bits, signed = ty_info(op0[1], gterms)
                else:
                    raise Unsupported('intrinsic %r operand %r' % (intr, op0))
                if cls not in ('1', '2', '4', '8', 'X'):
                    raise Unsupported('intrinsic %r on %r' % (intr, (cls, bits, signed)))
                opn = {'OverflowingAdd': 'OP_ADD', 'OverflowingSub': 'OP_SUB', 'OverflowingMul': 'OP_MUL'}[intr[1]]
                if cls == 'X':
                    # u128/i128: the (value, overflowed) pair at the offsets of the intrinsic's pair
                    # type; the optional carry/borrow operand is not lowered at 128 bits
                    L = self.layout(intr[2], gterms)
                    if len(args) != 2 or len(L.variants) != 1 or len(L.variants[0]) != 2:
                        raise Unsupported('intrinsic %r: %d operands into %r' % (intr, len(args), L))
                    (voff, VL, _), (boff, BL, _) = L.variants[0]
                    if VL.size != 16 or BL.size != 1:
                        raise Unsupported('intrinsic %r pair %r' % (intr, L))
                    a = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                    b = self.operand_expr_setup(args[1], ltypes, gterms, ind, 8)
                    self.emit('rt_overflowing128(&l%d, %s, %d, %s, %s, %d, %d, %d);' % (dst, opn, 1 if signed else 0, a, b, voff, boff, L.size), ind)
                    return
                a = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                b = self.operand_expr_setup(args[1], ltypes, gterms, ind, 8)
                self.emit('rt_overflowing(&l%d, %s, %d, %d, %s, %s);' % (dst, opn, bits or 64, 1 if signed else 0, a, b), ind)
            elif intr[0] == 'Wide' and intr[1] == 'WideningMul':
                # widening_mul(a, b, c, t) -> (low, high) of a*b + c + t (interpreter wide.rt); the
                # operands' integer type gives the width, as for the overflowing ops. Unsigned
                # 8/16/32/64-bit with the four operands core declares; signed and 128-bit refused.
                op0 = args[0]
                if op0[0] == 'Copy':
                    cls, bits, signed = ltypes[op0[1]]
                elif op0[0] == 'Const':
                    cls, bits, signed = ty_info(op0[1], gterms)
                else:
                    raise Unsupported('intrinsic %r operand %r' % (intr, op0))
                if cls not in ('1', '2', '4', '8') or signed or len(args) != 4:
                    raise Unsupported('intrinsic %r on %r with %d operands' % (intr, (cls, bits, signed), len(args)))
                xs = [self.operand_expr_setup(a, ltypes, gterms, ind, 8) for a in args]
                self.emit('rt_widening_mul(&l%d, %d, %s, %s, %s, %s);' % ((dst, bits or 64) + tuple(xs)), ind)
            elif intr[0] == 'Select' and len(intr) == 2:
                # select(condition, if_true, if_false) -> T, branch-free upstream; the
                # interpreter's denotation gives the first value if the condition holds, else the
                # second. Scalars, bool and pointers only: the chosen value is copied whole.
                cls, bits, _ = ty_info(intr[1], gterms)
                if cls not in ('1', '2', '4', '8', 'X', 'b', 'p') or len(args) != 3 or ltypes[dst][0] != cls:
                    raise Unsupported('intrinsic %r: %d operands into a %r local' % (intr, len(args), ltypes[dst][0]))
                c = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                a = self.operand_expr_setup(args[1], ltypes, gterms, ind, 8)
                b = self.operand_expr_setup(args[2], ltypes, gterms, ind, 8)
                self.emit('l%d = *(rt_get_bits(%s) ? %s : %s);' % (dst, c, a, b), ind)
            elif intr[0] == 'Addr':
                # the address of a pointer, as a usize
                p = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                self.emit('rt_scalar(&l%d, rt_ptr(%s));' % (dst, p), ind)
            elif intr[0] == 'ExposeProvenance':
                # `pointer as integer` (lower/emitter/values.rt cast): the address as a usize; the
                # exposure only matters to the interpreter's provenance model
                if len(args) != 1:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                p = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                self.emit('rt_scalar(&l%d, rt_ptr(%s));' % (dst, p), ind)
            elif intr[0] == 'WithExposedProvenance':
                # `integer as pointer`: a pointer to that address (real addresses on the native target)
                if len(args) != 1:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                a = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                self.emit('rt_scalar(&l%d, rt_get_bits(%s)); l%d.addr = rt_get_bits(%s);' % (dst, a, dst, a), ind)
            elif intr[0] == 'WithAddr':
                # with_addr(pointer, address): the pointer moved to that address
                p = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                a = self.operand_expr_setup(args[1], ltypes, gterms, ind, 8)
                self.emit('rt_scalar(&l%d, rt_get_bits(%s)); l%d.addr = rt_get_bits(%s); (void)%s;' % (dst, a, dst, a, p), ind)
            elif intr[0] == 'SystemCall':
                # a Linux system call std declares with #[system_call]; the runtime implements
                # the ones in RUNTIME_SYSCALLS on Win32, every other name reached gets a stub
                # that returns -ENOSYS (-38), which std treats as "not supported"
                sc = intr[1]
                if not sc.replace('_', '').isalnum():
                    raise Unsupported('system call name %r' % sc)
                argx = [self.operand_expr_setup(a, ltypes, gterms, ind, 8) for a in args]
                if sc not in RUNTIME_SYSCALLS:
                    self.syscall_stubs.setdefault(sc, len(args))
                self.emit('rt_sys_%s(&l%d%s);' % (sc, dst, ''.join(', ' + a for a in argx)), ind)
            elif intr[0] == 'Swap':
                # Swap(ordering, ty): (pointer, value) -> old value, atomically. Scalars of
                # 1/2/4/8 bytes, bool and pointers only; the result local must have that class.
                cls, bits, _ = ty_info(intr[2], gterms)
                size = {'1': 1, '2': 2, '4': 4, '8': 8, 'b': 1, 'p': 8}.get(cls)
                if size is None or intr[1] not in ('AcquireRelease', 'SeqCst'):
                    raise Unsupported('intrinsic %r' % (intr,))
                if len(args) != 2 or ltypes[dst][0] != cls:
                    raise Unsupported('intrinsic %r: %d operands into a %r local' % (intr, len(args), ltypes[dst][0]))
                p = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                v = self.operand_expr_setup(args[1], ltypes, gterms, ind, 8)
                self.emit('rt_swap(&l%d, %s, %s, %d, \'%s\');' % (dst, p, v, size, cls), ind)
            elif intr[0] in ('AtomicLoad', 'AtomicStore', 'CompareExchange'):
                # (ordering, ty): AtomicLoad(ptr) -> T; AtomicStore(ptr, value) -> ();
                # CompareExchange(ptr, expected, new) -> the value found (stored only if it was
                # `expected`; pointers compare addresses). Same classes as Swap.
                cls, bits, _ = ty_info(intr[2], gterms)
                size = {'1': 1, '2': 2, '4': 4, '8': 8, 'b': 1, 'p': 8}.get(cls)
                want = {'AtomicLoad': 1, 'AtomicStore': 2, 'CompareExchange': 3}[intr[0]]
                rcls = 'u' if intr[0] == 'AtomicStore' else cls
                if size is None or intr[1] not in ('AcquireRelease', 'SeqCst') or len(args) != want:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                if ltypes[dst][0] != rcls:
                    raise Unsupported('intrinsic %r into a %r local' % (intr, ltypes[dst][0]))
                argx = [self.operand_expr_setup(a, ltypes, gterms, ind, 8) for a in args]
                if intr[0] == 'AtomicLoad':
                    self.emit('rt_atomic_load(&l%d, %s, %d, \'%s\');' % (dst, argx[0], size, cls), ind)
                elif intr[0] == 'AtomicStore':
                    self.emit('rt_atomic_store(&l%d, %s, %s, %d, \'%s\');' % (dst, argx[0], argx[1], size, cls), ind)
                else:
                    self.emit('rt_cmpxchg(&l%d, %s, %s, %s, %d, \'%s\');' % (dst, argx[0], argx[1], argx[2], size, cls), ind)
            elif intr[0] in ('MapPages', 'UnmapPages', 'RemapPages'):
                # the heap's page source: MapPages(size) -> zeroed page-aligned pointer or null;
                # UnmapPages(ptr, size) -> (); RemapPages(ptr, size, new_size) -> pointer or null
                # (maps first, so a refusal changes nothing). VirtualAlloc/VirtualFree on Win32.
                want = {'MapPages': 1, 'UnmapPages': 2, 'RemapPages': 3}[intr[0]]
                if len(args) != want:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                argx = [self.operand_expr_setup(a, ltypes, gterms, ind, 8) for a in args]
                self.emit('rt_%s(&l%d, %s);' % ({'MapPages': 'map_pages', 'UnmapPages': 'unmap_pages',
                                                  'RemapPages': 'remap_pages'}[intr[0]], dst, ', '.join(argx)), ind)
            elif intr[0] == 'Fetch':
                # Fetch((op, mode), ordering, ty)(ptr, operand) -> the old value; stores op(old,
                # operand). Integer classes; Add/Sub wrap (fetch_add "wraps on overflow").
                (opname, mode), order, fty = intr[1], intr[2], intr[3]
                cls, bits, _ = ty_info(fty, gterms)
                size = {'1': 1, '2': 2, '4': 4, '8': 8}.get(cls)
                fop = {'Add': 'OP_ADD', 'Sub': 'OP_SUB', 'BitAnd': 'OP_AND', 'BitOr': 'OP_OR', 'BitXor': 'OP_XOR'}.get(opname)
                if (size is None or fop is None or order not in ('AcquireRelease', 'SeqCst') or len(args) != 2
                        or (opname in ('Add', 'Sub') and mode != 'Wrapping') or ltypes[dst][0] != cls):
                    raise Unsupported('intrinsic %r: %d operands into a %r local' % (intr, len(args), ltypes[dst][0]))
                p = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                v = self.operand_expr_setup(args[1], ltypes, gterms, ind, 8)
                self.emit('rt_fetch(&l%d, %s, %s, %s, %d);' % (dst, p, v, fop, size), ind)
            elif intr[0] == 'SpinLoop':
                # a spin-wait hint: x64 PAUSE; returns ()
                if args:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                self.emit('rt_spin_loop(&l%d);' % dst, ind)
            elif intr[0] in ('Wait', 'Wake'):
                # futex intrinsics (upstream _wait/_wake): Wait(word, expected[, timeout_ns]) sleeps
                # while *word == expected (it may end early; a timeout of 0 yields), Wake(word[,
                # count]) wakes the word's waiters (count is an upper bound: all may wake). ().
                lo, hi = (2, 3) if intr[0] == 'Wait' else (1, 2)
                if not lo <= len(args) <= hi:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                argx = [self.operand_expr_setup(a, ltypes, gterms, ind, 8) for a in args]
                if intr[0] == 'Wait':
                    self.emit('rt_futex_wait(&l%d, %s, %s, %d, %s);' % (dst, argx[0], argx[1], len(args) == 3,
                                                                        argx[2] if len(args) == 3 else argx[1]), ind)
                else:
                    self.emit('rt_futex_wake(&l%d, %s);' % (dst, argx[0]), ind)
            elif intr[0] == 'Spawn':
                # Spawn(entry, argument, stack_size) -> bool started: a new thread runs
                # entry(argument) -> () (upstream _spawn; rattle_win_rt.h rt_spawn). The entry is a
                # FunctionPointer to an instance, so its C type is void (rv_t*, const rv_t*).
                if len(args) != 3 or ltypes[dst][0] != 'b':
                    raise Unsupported('intrinsic %r: %d operands into a %r local' % (intr, len(args), ltypes[dst][0]))
                argx = [self.operand_expr_setup(a, ltypes, gterms, ind, 8) for a in args]
                self.emit('rt_spawn(&l%d, %s, %s, %s);' % (dst, argx[0], argx[1], argx[2]), ind)
            elif intr[0] == 'BlackBox':
                # BlackBox(ty)(value) -> the value (upstream: identity; an optimizer barrier only)
                if len(args) != 1:
                    raise Unsupported('intrinsic %r: %d operands' % (intr, len(args)))
                v = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                self.emit('rt_copy(&l%d, %s);' % (dst, v), ind)
            elif intr[0] in UNREACHABLE_INTRINSICS:
                # kept refused: no program built on the prebuilt library can reach them, so no
                # differential test could check a lowering (see UNREACHABLE_INTRINSICS)
                raise Unsupported('intrinsic %r (%s)' % (intr, UNREACHABLE_INTRINSICS[intr[0]]))
            elif intr[0] == 'Transmute':
                # Transmute(from, to): the operand's bytes reread at `to`; the sizes must match
                Lf, Lt = self.layout(intr[1], gterms), self.layout(intr[2], gterms)
                if Lf.size != Lt.size:
                    raise Unsupported('transmute %d bytes to %d' % (Lf.size, Lt.size))
                v = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                scls = self.operand_cls(args[0], ltypes, gterms)
                self.emit('rt_transmute(&l%d, %s, \'%s\', %d, \'%s\');' % (dst, v, scls, Lt.size, ltypes[dst][0]), ind)
            elif intr[0] == 'Repeat':
                # an array of the given type with every element equal to the operand
                L = self.layout(intr[1], gterms)
                if L.elem is None:
                    raise Unsupported('Repeat into non-array %r' % (L,))
                v = self.operand_expr_setup(args[0], ltypes, gterms, ind, 8)
                cls = self.operand_cls(args[0], ltypes, gterms)
                if L.size > RT_VAL_BYTES:
                    # into the big local's own buffer (see own)
                    if dst not in ctx['big']:
                        raise Unsupported('Repeat of %d bytes into a local without a buffer' % L.size)
                    self.emit('rt_repeat_big(&l%d, %s, %d, %d, \'%s\', lbuf%d);' % (dst, v, L.elem.size, L.count, cls, dst), ind)
                else:
                    self.emit('rt_repeat(&l%d, %s, %d, %d, \'%s\');' % (dst, v, L.elem.size, L.count, cls), ind)
            else:
                raise Unsupported('intrinsic %r' % (intr,))
        elif k == 'Load':
            nm, L = self.place(rv[1], ltypes, gterms, ind)
            if ltypes[dst][0] == 'A':
                self.emit('rt_load_sized(&l%d, &%s, %d);' % (dst, nm, L.size), ind)
            else:
                self.emit('rt_load(&l%d, &%s, \'%s\');' % (dst, nm, ltypes[dst][0]), ind)
        else:
            raise Unsupported('rvalue %s' % k)

    def function(self, key):
        fid, args = key
        name, f = self.func(fid)
        self.current = key
        if f['entry'] != 'Start':
            raise Unsupported('coroutine entry in %s' % name)
        try:
            gterms = self.prog.env(f['generics'], args)  # this instance's concrete environment
        except CC.ConcreteError as e:
            raise Unsupported('instantiate %s: %s' % (name, e))
        ltypes = [ty_info(t, gterms) for t in f['params']] + [ty_info(t, gterms) for t in f['vars']]
        self.lines = []
        nloc = len(ltypes)
        self.emit('/* %s%s */' % (name, '<%s>' % ', '.join(CC.short(a) for a in args) if args else ''), 0)
        self.emit('static void %s(rv_t* ret%s) {' % (self.inst[key], ''.join(', const rv_t* a%d' % i for i in range(len(f['params'])))), 0)
        self.emit('rv_t %s;' % ', '.join('l%d' % i for i in range(max(nloc, 1))), 1)
        # aggregate locals larger than an inline value own a buffer in this C frame (see rt_own)
        raw = list(f['params']) + list(f['vars'])
        big = {}
        for i, t in enumerate(raw):
            if ltypes[i][0] == 'A':
                size = self.layout(t, gterms).size
                if size > RT_VAL_BYTES:
                    big[i] = size
                    self.emit('uint64_t lbuf%d[%d];' % (i, (size + 7) // 8), 1)
        ret_big = 0
        try:
            rcls = ty_info(f['result'], gterms)[0]
        except Unsupported:
            rcls = None  # a type ty_info refuses is not an aggregate (refused where it is used)
        if rcls == 'A':
            rsize = self.layout(f['result'], gterms).size
            ret_big = rsize if rsize > RT_VAL_BYTES else 0
        self.emit('memset(&%s, 0, sizeof l0);' % 'l0', 1)
        for i in range(1, nloc):
            self.emit('memset(&l%d, 0, sizeof l%d);' % (i, i), 1)
        for i in sorted(big):
            self.emit('rt_own_init(&l%d, lbuf%d);' % (i, i), 1)
        for i in range(len(f['params'])):
            self.emit('rt_copy(&l%d, a%d);' % (i, i), 1)
            if i in big:
                self.emit('rt_own(&l%d, lbuf%d, %d);' % (i, i, big[i]), 1)
        ctx = {'ltypes': ltypes, 'gterms': gterms, 'depth': [], 'labels': 0,
               'id': len(self.inst) and list(self.inst).index(key),
               'raw': raw, 'big': big, 'ret_big': ret_big}
        self.body(f['body'], ctx, 1)
        self.emit('}', 0)
        return '\n'.join(self.lines)

    def generate(self):
        out = ['/* generated by mir2c.py from %s - M2 whole-program lowering (unverified) */' % self.header,
               '#include "rattle_win_rt.h"', '']
        bodies = []
        # the root is the crate's main; every other instance is reached from it
        mains = [i for i in self.crate_ids if self.funcs[i][0].endswith('::main') and self.funcs[i][1]['generics'][0] == 0]
        if len(mains) != 1:
            raise Unsupported('expected one main, found %d' % len(mains))
        main_name = self.use_instance(mains[0], ())
        done = []
        cases = []
        # lower to a fixpoint: a dynamic call's cases can pull in instances that make new tables
        while True:
            while self.pending:
                key = self.pending.pop(0)
                done.append(key)
                name = self.funcs[key[0]][0]
                try:
                    bodies.append(self.function(key))
                except Unsupported as e:
                    chain, cur = [], key
                    while self.pulled_by.get(cur) is not None and len(chain) < 12:
                        cur = self.pulled_by[cur]
                        chain.append(self.funcs[cur[0]][0])
                    if self.census is None:
                        raise Unsupported('%s\n    in %s\n    pulled in by: %s' % (e, name, ' <- '.join(chain) or '(root)'))
                    # census: note the refusal and go on; callees reached after the refusal
                    # point in this body are not walked, so the census is a lower bound
                    self.census.append({'function': name, 'message': str(e), 'chain': chain})
                    bodies.append('')
                bodies.append('')
            ntables = len(self.tables)
            cases = [self.dyn_cases(site) for site in self.dyn_sites]
            # static images may pull instances (Function constants), tables and other statics
            for sid in [s for s in self.statics if s not in self.static_images]:
                self.static_images[sid] = self.static_image(self.statics[sid][1])
            if (not self.pending and len(self.tables) == ntables
                    and all(s in self.static_images for s in self.statics)):
                break
        for sc, n in sorted(self.syscall_stubs.items()):
            out.append('static void rt_sys_%s(rv_t* d%s) { rt_scalar(d, (uint64_t)-38); } /* ENOSYS: not on Win32 yet */'
                       % (sc, ''.join(', const rv_t* a%d' % i for i in range(n))))
        out.append('')
        # statics last: lowering the bodies above may have pulled library statics in
        relocations = []
        for sid, (name, d) in self.statics.items():
            # writable statics (d[5]) live in writable memory, and so do statics holding
            # addresses (patched at startup); the rest stay const. C zeroes what an
            # initializer leaves out, so trailing zero bytes are not spelled.
            data, align, relocs = self.static_images[sid]
            writable = d[5] or relocs
            size, used = max(len(data), 1), len(data.rstrip(b'\0'))
            init = ' = {%s}' % ', '.join(str(b) for b in data[:used]) if used else (' = {0}' if not writable else '')
            out.append('static %s__declspec(align(%d)) uint8_t st_%x[%d]%s; /* %s%s */'
                       % ('' if writable else 'const ', max(align, 1), sid, size, init, name,
                          ', writable' if d[5] else ', addresses patched at startup' if relocs else ''))
            relocations += [(sid, off, expr) for off, expr in relocs]
        for tid, (name, size, align) in sorted(self.thread_locals.items()):
            over = align - 16 if align > 16 else 0  # room to round the address up (ThreadLocalPointer)
            out.append('static __declspec(thread) __declspec(align(%d)) uint8_t tl_%x[%d]; /* thread local %s, zeroed per thread%s */'
                       % (min(max(align, 1), 16), tid, max(size, 1) + over, name,
                          ', aligned to %d at use' % align if over else ''))
        out.append('')
        for wit, tid in sorted(self.tables.items(), key=lambda kv: kv[1]):
            out.append('static const uint64_t tb_%d[1] = {%dULL}; /* table of %r */' % (tid, tid, wit))
        out.append('')
        for key in done:
            nparams = len(self.funcs[key[0]][1]['params'])
            out.append('static void %s(rv_t* ret%s); /* %s */' % (self.inst[key], ''.join(', const rv_t* a%d' % i for i in range(nparams)), self.funcs[key[0]][0]))
        out.append('')
        # dispatchers of the dynamic call sites: one case per table that can serve the call
        for n, (site, cs) in enumerate(zip(self.dyn_sites, cases)):
            ps = ''.join(', const rv_t* a%d' % i for i in range(site['nargs']))
            ax = ''.join(', a%d' % i for i in range(site['nargs']))
            body = ' '.join('case %d: %s(ret%s); return;' % (tid, cname, ax) for tid, cname in cs)
            out.append('static void dyn_%d(uint64_t table, rv_t* ret%s) { switch (table) { %s default: rt_panic("no method for this table"); } } /* in %s */'
                       % (n, ps, body, self.funcs[site['key'][0]][0] if site['key'] else '?'))
        for n, site in enumerate(self.dyn_sizes):
            body = ' '.join('case %d: return %dULL;' % (tid, v) for tid, v in self.dyn_size_cases(site))
            out.append('static uint64_t dsz_%d(uint64_t table) { switch (table) { %s default: rt_panic("no %s for this table"); } return 0; } /* in %s */'
                       % (n, body, 'alignment' if site['align'] else 'size', self.funcs[site['key'][0]][0] if site['key'] else '?'))
        out.append('')
        # the addresses statics hold (Constant::Static/Function/Table), written before main runs
        out.append('static void rt_relocate_statics(void) {')
        for sid, off, expr in relocations:
            out.append('    { uint64_t v = %s; memcpy(st_%x + %d, &v, 8); }' % (expr, sid, off))
        out.append('}')
        out.append('')
        out.extend(bodies)
        out.append('void rattle_user_main(void) { rv_t r; memset(&r, 0, sizeof r); rt_relocate_statics(); %s(&r); rt_finish(&r); }' % main_name)
        return '\n'.join(out) + '\n'

def rt_size(cls):
    c = cls[0]
    return {'u': 0, 'b': 1, '1': 1, '2': 2, '4': 4}.get(c, 8)

def census_main(mir, libdir, out, deps=()):
    """--census: lower everything reachable, collect every refused function instead of stopping
    at the first, and write a JSON report (no C). Exit 0 once the report is written."""
    import json, re
    g = Gen(mir, load_names(libdir, deps))
    g.census = []
    fatal = None
    try:
        g.generate()
    except Unsupported as e:          # a refusal outside a function body (statics, tables, main)
        fatal = str(e)
    groups = {}
    for e in g.census:
        # group by the message with hex ids and numbers folded, so one construct counts once
        pat = re.sub(r'0x[0-9a-f]+|\b\d+\b', '#', e['message'])
        grp = groups.setdefault(pat, {'pattern': pat, 'count': 0, 'sample': e})
        grp['count'] += 1
    report = {'mir': mir, 'functions_lowered': len(g.inst) - len(g.census),
              'refused': g.census, 'fatal': fatal,
              'by_pattern': sorted(groups.values(), key=lambda x: -x['count'])}
    with open(out, 'w', newline='\n') as f:
        json.dump(report, f, indent=1)
    print('mir2c: census of %d refused functions (%d patterns) written to %s%s'
          % (len(g.census), len(groups), out, '; stopped early: ' + fatal if fatal else ''))

if __name__ == '__main__':
    # mir2c.py [--census] MIR LIBDIR OUT [DEP.rtb ...]: DEP.rtb are the bodies of non-std crates
    if sys.argv[1] == '--census':
        census_main(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
        sys.exit(0)
    mir, libdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        g = Gen(mir, load_names(libdir, sys.argv[4:]))
        src = g.generate()
    except Unsupported as e:
        sys.stderr.write('mir2c: unsupported: %s\n' % e)
        sys.exit(3)
    open(out, 'w', newline='\n').write(src)
    print('mir2c: wrote', out)
