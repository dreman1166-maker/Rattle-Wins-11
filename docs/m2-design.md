# M2 design: whole-program typed MIR -> C for native Windows x64

Status: plan (2026-12-20). Upstream anthropics/rattle at 3237c149. Inputs: the five reader notes in
`docs/upstream/` (mir-format, layout, generics, syscalls-runtime, interpreter-semantics), the current
`tools/mir2c.py`, `tools/mirdump.py`, `tools/layout.py`, `tools/concrete.py`, `runtime/rattle_win_rt.h`, and the
M2 tests in `tests/m2/`.

Progress since this plan was written (2026-12-20): S0 landed as commit `bca64ab` (generic_fn passes
natively, exit 49). The rv_t model still stands; S1 exact (niche) layouts and the S2 typed-C cut-over are
not done. Spot-checked on review: the 18366/17786/580 decode census, the 7504 Impl decls, the TermIndex
numbering rule and the std system-call signatures all match.

Labels: **[V]** = verified in upstream source by a reader note or by me; **[E]** = measured on this machine
by a read-only script (section 1); **[I]** = inference or design choice.

---

## 0. Decisions in one screen

1. **Whole-program monomorphization.** Every reachable function is lowered once per concrete
   generic-argument tuple, keyed `(fn_id, tuple(concrete args))`. `Usize` is folded into `U64` and `Isize` into
   `I64` (`concrete.py` already does this). The instance worklist that is already in `mir2c.py`
   (`use_instance`/`callee`/`known`) stays. Upstream's shared-code tables are not reproduced: MIR never sees
   them (generics.md §3) [V].
2. **Typed C replaces `rv_t`.** Each MIR local becomes a C local of a static C type that follows from its
   concrete type. Scalars are `uintN_t` and `uint8_t*`. Every aggregate becomes
   `typedef struct { uint8_t b[S]; } rt_agg_S;`, and fields sit at byte offsets computed by `layout.py`. MIR
   locals have no address (memory comes only from WithStorage, statics, thread locals and MapPages), so a C
   local's alignment can never be observed. Aggregate typedefs therefore carry **no** alignment, which avoids
   MSVC C2719 on over-aligned by-value parameters. Only the memory we allocate (WithStorage arrays, statics, TLS
   blocks) is declared with `__declspec(align(A))`.
3. **Layouts are exactly upstream's** (niches, tag widening, host/guest numbering): port layout.md §12 into
   `tools/layout.py`, and drop the current "tag = variant index, 1 byte, no niches" rule.
4. **Library bodies come from the 7 `.rtb` files plus the user `.mir`**. Nothing else is needed: no `.rtc`, no
   `.rtg` (generics.md §7) [V].
5. **System calls compile to `rt_sys_<name>(operands...)` returning `int64_t` with Linux `-errno`.** M2
   implements the 8 names the tests reach. Every other name is emitted as an ENOSYS stub (-38), never refused at
   mir2c time.
6. **M2 is single-threaded by contract.** `Spawn` returns false, as if the OS had refused. `Wait` returns at once,
   which is legal because a wait "may end early" [V]. `Wake` does nothing. Thread locals are zeroed globals. Real
   threads are M3.
7. **Build stays kernel32-only with `/NODEFAULTLIB /ENTRY:rattle_start`**, plus `chkstk.asm` and
   `/STACK:8388608`. No CRT symbol may be referenced (section 7, risk list).

---

## 1. Evidence: what each test actually reaches [E]

I computed a monomorphized reachability census (a throwaway, read-only scratch script, `census.py`, not
kept in the repo). It walks from
`<crate>::main` with `concrete.Program`, resolves `Function` and `Method(Known)` statically, and runs a
table/demand fixpoint for `FromTable`/`TablePart`. It uses the current `mir/*.mir` files and `tools/*.rtb`, and
decodes `Statement::Vector` with the VectorOp/Mask tags of mir-format.md §3.14.

| test | instances (user/core/std/os/alloc/heap) | features beyond struct_enum | syscalls reached | statics / TLS |
|---|---|---|---|---|
| struct_enum | 61 (3/34/20/4/0/0) | baseline: Construct/Extract/VariantOf/VariantAt/Load/Store/AddressOf, Binary/Unary/Cast/TruncatingCast, ConstValue, SizeOf, Switch/Cond/Block/Loop/Exit/WithStorage, Abort(UserAbort), Unreachable, intrinsics Addr, WithAddr, Repeat, Transmute, Wide, AtomicLoad/Store, Swap, CompareExchange, Wait, Wake | write, report, exit_group | 18 (Aggregate 30, Scalar 43, Repeat 1, byte strings 16; 1 writable) / 0 |
| generic_fn | 61 (6/31/20/4/0/0) | same as struct_enum, with 8 `Method(Known)` calls | same | 17 / 0 |
| println_fmt | 240 (1/127/92/20/0/0) | + **Vector** (FromArray 3, EachLane(Operand) 4, EachLane(Binary) 1, AllOnesIf(Binary) 3, ToBitmask 3, from `core::str::chars::starts_before`, `core::slice::words::*`), ThreadLocalPointer 3, FunctionPointer 2, Bulk CopyNonoverlapping, SpinLoop, AlignOf | write, report | 39 / 3 |
| layout_sizes | 237 | same as println_fmt | write, report, exit_group | 47 / 3 |
| vec_string | 573 (4/160/111/24/31/243) | + MapPages 2, UnmapPages 2, RemapPages 1, Fetch 4, Bulk CopyBytes, Abort(HeapOverflow) | write, report, exit_group | 61 / 5 |
| fs_roundtrip | 799 (4/219/269/24/40/243) | + **1 TablePointer** (in `std::rt::panic`, a generated bundle impl), **2 `Method(TablePart)`** (`BoxDyn::drop`, `panic::hook::report`), SizeFrom/AlignFrom(TablePart) in `alloc::object::free`, Bulk CompareBytes, `Constant::Static` relocations (7) | + openat, read (2 sites), fstat, close, unlinkat | 280 (Aggregate 324, Scalar 4928, Repeat 5, Static 7, byte strings 238) / 5 |

None of the six tests reaches any of these: floats, `U128`/`I128`, `WithWitness`, `Method(FromTable)`,
`Call Indirect`/`IndirectC`, `CFunctionPointer`, coroutines (`Entry::Resume`), `StaticPointer(2001)`,
`Constant::Function`/`Constant::Table`, `statx`, or any VectorOp outside the five listed. No reachable callee lacks
a body. The two FunctionPointers point at `os::thread_local::destroy`: they are stored but never called through
`Indirect` in the reachable set.

Current failures, from running the live `tools/mir2c.py` (2026-12-20, 11:06 file time):

| test | first refusal | in / pulled in by |
|---|---|---|
| struct_enum | `projection 'Further'` | `core::panicking::append` <- `Location::text` <- `abort` <- `slice::out_of_bounds` <- `slice::check_bound` |
| println_fmt | Python traceback `vector unsupported` (decoder) | `core::str::chars::starts_before` |
| vec_string | `intrinsic ('WithAddr',)` | `alloc::vec::impl-Vec-T::new` |
| fs_roundtrip | `intrinsic ('SystemCall', 'close')` | `std::fs::file::impl-Drop-for-File::drop` <- `std::fs::write` |
| generic_fn, layout_sizes | `rvalue SizeOf` | `core::mem::size_of` (the live file has just added SizeOf, so this is moving) |

Repository state: HEAD `3528fdf` ("M2 generic slice (failing first): generic_fn.rt..."). The working tree has
uncommitted edits to `tools/layout.py`, `tools/mir2c.py` and `tools/mirdump.py`, and untracked `docs/`,
`tools/concrete.py` and `tools/mir2c.py.tmp.32812.2b42e4343750`. Another session is editing `mir2c.py`. **Before
step S1, that session commits or hands off, so that there is one writer per checkout.**

---

## 2. Target C model (what the emitter produces)

### 2.1 Types

`cty(c)` maps a concrete value (a `concrete.py` tuple) to a C type name:

| concrete | C type | notes |
|---|---|---|
| `('S','Unit')` | `rt_unit` (`typedef uint8_t rt_unit;`) | layout size 0: never touches memory |
| `('S','Bool')` | `uint8_t` | 0/1 |
| `('S','Int(U8..U64)')`, `Int(I8..I64)` | `uint8_t`..`uint64_t` | **all ints are unsigned in C**; signedness is applied per operation (no C signed-overflow UB) |
| `('S','RawPointer')`, `('S','NonNull')` | `uint8_t*` | |
| `('S','Int(U128/I128)')`, `Float`, `MaybeNan` | refuse: `Unsupported('M3: 128-bit int')` / `'M3: float'` | not reached by any M2 test [E] |
| `('Inst',..)`, `('Arr',..)`, `('MU',..)`, `('Simd',..)` with size S | `rt_agg_<S>` = `typedef struct { uint8_t b[S ? S : 1]; } rt_agg_<S>;` | one typedef per distinct size; field access by offset |
| `('Wit',..)`, `('Const',..)` | not a value type; refuse if one is ever a local's type | |

Memory accessors in the header: `#define RT_LD(T,p) (*(const T __unaligned*)(p))` and
`#define RT_ST(T,p,v) (*(T __unaligned*)(p) = (v))`. Aggregates use `rt_copy(dst, src, S)`, a byte copy, which
becomes a no-op when S == 0. MIR guarantees alignment, but `Unaligned` projections exist, and `__unaligned` is
free on x64.

### 2.2 Functions

- Instance name: `fn_<fid hex>_<n>`, as `use_instance` makes it today. Emit `/* name <short(args)> */`.
- Signature: `static R fn_x_n(P0 l0, P1 l1, ...)`, where R and Pi are `cty` of the result and parameter types in
  the instance's environment. Locals `l<k>` for the variables are declared at the top: `T lK;` (uninitialized,
  which is MIR's semantics).
- A call: `lD = fn_y_m(op0, op1, ...);`. The destination local's type must equal the callee's result `cty`, and
  the C compiler checks that for free, which mirrors the interpreter's `WrongResult` check [V].
- Before lowering a body, evaluate **every** term of the instance's environment. If one fails (`ConcreteError`,
  depth > 128), emit a body that is only `rt_abort(3)` (TypeOverflow), or `rt_abort(4)` (TableOverflow) if the
  function is generic and the failure is "too complex" (generics.md §2.1, `frame.rt::without_values`) [V]. Do not
  refuse the whole program.
- Entry: `uint8_t r = fn_<main>(); rt_exit(r);`, where `rattle_start` first runs `rt_init()` (stdio fds, then
  static relocations).

### 2.3 Operands and rvalues

- `Copy(i)` -> `l<i>`.
- `Const(ty, bits)`:
  - an int or bool type gives `((uintN_t)0x<bits>ULL)`, with bits zero-extended (`-1i32` is `0xFFFFFFFF`) [V];
  - a `RawPointer` type gives `((uint8_t*)(uintptr_t)0x<bits>ULL)`;
  - a `MaybeUninit` or aggregate type with bits 0 means "all uninit", so emit nothing for an `Operand` assign;
    elsewhere use a zero `static const rt_agg_S rt_zero_S`.
- `Wide` constant (u128): refuse (M3).
- `Binary(op, ty, a, b)`: inline C over unsigned values, with helpers for the edge cases (all [V],
  interpreter-semantics §6.1):
  - Add/Sub/Mul: Strict and Wrapping both compile to wrapping unsigned math masked to the width. Strict overflow
    is UB in MIR, and the front end emits explicit checks before it. Saturating uses `rt_sat_{add,sub,mul}_{u,s}N`.
  - Div/Rem: signed via `(intN_t)` casts behind a guard. Wrapping `MIN/-1 = MIN`, Saturating `MIN/-1 = MAX`,
    Wrapping and Saturating `MIN % -1 = 0` (x86 `idiv` traps on these).
  - Shl/Shr: the amount may be any int type. Mask it with `& (width-1)` for both Wrapping and Strict, so C never
    shifts by >= width. Signed Shr is arithmetic via `(intN_t)`.
  - Comparisons and `ThreeWay` are signed for `I*`, unsigned otherwise, and compare pointers by address.
  - Min/Max are Strict only. RotateLeft/Right use `_rotlN`/`_rotr64`. BitNand is `~(a&b)`.
  - BitDeposit/BitExtract/CarrylessMul are refused (M3).
- `Unary`:
  - Not is `~x & mask`, or `!x` on Bool. Integer Neg is `0 - x`.
  - LeadingZeros/TrailingZeros use `_BitScanReverse64`/`_BitScanForward64`, and give the width for 0.
  - CountOnes uses a bit-trick helper, not `__popcnt`, which needs POPCNT.
  - SwapBytes uses `_byteswap_*`. ReverseBits uses a loop helper.
  - `Abs(mode)` follows §6.1.
- Casts:
  - `Cast`/`TruncatingCast`/`SaturatingCast` int->int take the low bits, with sign extension from signed sources.
    `Cast` may assume the value fits (MIR checks), and `SaturatingCast` clamps.
  - Pointer<->int conversions use `(uintptr_t)`.
  - Float casts are M3.
- `Construct(ty, v, ops)` into `rt_agg_S`:
  1. Build into a temporary when the destination is also an operand.
  2. Write each operand at `L.variants[v][k].offset` (`RT_ST` for scalars, `rt_copy` for aggregates); for arrays
     and simd, write element i at `i*esize`.
  3. If `L.vtag[v] is not None`, write the tag: `L.tag.size` bytes little-endian at `L.tag.offset` (layout.md §8)
     [V]. For the niche host (untagged), nothing is written.
- `Extract(Copy l, v, k)`: read at the same offset into the destination type.
- `VariantOf(Copy l)` / `VariantAt(place)`: call a per-shape helper `static uint32_t vof_<h>(const uint8_t* p)`,
  deduplicated by `(tag.offset, tag.size, ((tagval, variant)...), untagged)`.
  - If the tag size is 0, return `untagged` (or 0).
  - Otherwise do `switch (zero-extended load of tag.size bytes)`: case `tagval_v` returns v; the default returns
    `untagged` (or 0).
  - The result is the **variant index**, not the discriminant [V].
- `Load(place)`, `AddressOf(place)`, `SizeOf`/`AlignOf` (layout literals), `ConstValue(i)` (literal n),
  `SizeFrom`/`AlignFrom(Known i)` (literals). `SizeFrom(TablePart(op, j))` reads from the table (S5).
- `IsSame(Known, Known)` is a compile-time 0/1. `IsSame(FromTable a, FromTable b)` compares the table pointers
  (S5 / M3).
- `FunctionPointer(fref)`: resolve it statically like a call and emit `((uint8_t*)&fn_y_m)`. M2 never calls one.
  `Indirect` calls are refused until M3, which casts the pointer to the callee's C signature, taken from the
  destination and argument locals.
- `StaticPointer(id)` is `st_<id>`. Id 2001 (`input_bounds`) is `(uint8_t*)rt_input_bounds` (S6).
- `ThreadLocalPointer(id)` is `tl_<id>`, a zeroed `__declspec(align(A)) uint8_t tl_<id>[S]` global in M2 (single
  thread). This is not `__declspec(thread)`: implicit TLS needs the CRT's `_tls_used`/`_tls_index`, which
  `/NODEFAULTLIB` drops.
- `TablePointer(t)` is `(uint8_t*)&tbl_<h>` (S5).
- `Intrinsic`: see 2.5.

### 2.4 Places and control flow

- `place(pl)` returns a C expression of type `uint8_t*`, plus the projected `Layout`. It starts from the pointer
  operand, then applies each projection:
  - `Field(v, k)` adds the constant `L.variants[v][k].offset` and reads nothing [V].
  - `Element(i)` adds `(uint64_t)i * esize`.
  - `Further(n)` adds `(uint64_t)n * size(ty)`, wrapping [V: interpreter-semantics §4.2, layout.md §8].
  - `Unaligned` adds nothing (our accessors are already unaligned-safe).
- `Load`: `lD = RT_LD(T, p)` for a scalar, `rt_copy(&lD, p, S)` for an aggregate, and nothing if S == 0 (a
  zero-size access needs only alignment [V]). `Store` is the mirror image.
- `Block`: `{ ... } blk_<n>:;`. `Loop`: `for (;;) { lh_<n>:; ... }`, and falling off the end repeats it [V].
- `Exit(d)` counts only Block and Loop scopes outward [V]. If the target is a Loop, emit `goto lh_<n>;`
  (continue); if it is a Block, emit `goto blk_<n>;` (break). **Never use C `break`/`continue` for Exit**: a
  C `switch` or `for` would capture them (interpreter-semantics §11 items 1-2). This fixes the current
  `break;`/after-loop-label bug.
- `Cond`: `if (op) {..} else {..}`.
- `Switch`: `switch ((uint64_t)op) { case 0x..ULL: {..} break; ... default: {..} }`. Keys are unsigned bit
  patterns at the operand's width [V]. A `break` here is correct: it ends the arm.
- `WithStorage(l, ty, body)`: `{ __declspec(align(A)) uint8_t ws_<n>[S?S:1]; l = ws_<n>; ... }`. The storage
  lives in the C frame, so every way out (Exit gotos, Return) releases it for free (§11 item 3). The `rt_mem`
  bump arena goes away.
- `Return(op)` is `return op;`. `Abort(k)` is `rt_abort(k)`, which exits **132** for UserAbort(0) and **133** for
  kinds 1-4 [V: syscalls-runtime §0.6]. `Unreachable` is `rt_unreachable()` (exit 134, internal).
- `Label`/`Entry::Resume` are M3 (coroutines). `WithWitness` and `Method(dyn, own != [])` are refused with
  "M3: dyn opening".

### 2.5 Intrinsics (`Rvalue::Intrinsic`, tags per mir-format.md §3.12) [V]

| Intrinsic | M2 lowering |
|---|---|
| Wide(OverflowingAdd/Sub/Mul, pair) | helper per width, building the pair `rt_agg_S` (value at field 0, bool at field 1, offsets from the pair's layout). For 64-bit `OverflowingMul`, use `_umul128`/`_mul128`. WideningMul is `_umul128` (stage it in S4 if reached). |
| Select(T) | `c ? a : b` |
| Repeat(T) | loop that stores the element into `rt_agg` |
| BlackBox | identity |
| Transmute(from, to) | sizes are equal [V], so `rt_copy` / `RT_LD` from a temp |
| Offset | `p + (int64_t)n` |
| Distance | `(uint64_t)(a - b)` |
| Addr / ExposeProvenance | `(uint64_t)(uintptr_t)p` |
| WithAddr | `(uint8_t*)(uintptr_t)a` |
| WithExposedProvenance | the same |
| SpinLoop | `_mm_pause()` |
| Fence | `__faststorefence()` |
| Prefetch | no-op |
| AtomicLoad/Store/Swap/CompareExchange/Fetch (sizes 1, 2, 4, 8) | `_InterlockedExchangeN`, `_InterlockedCompareExchangeN` (returns old), `_InterlockedExchangeAddN`, `_InterlockedAnd/Or/XorN`. Min/Max/Nand use a CAS loop. A load is a volatile read; a SeqCst store is `_InterlockedExchange`. All return the old value only [V]. |
| MapPages(size) | `rt_map_pages`: `VirtualAlloc(NULL, max(size,1), MEM_RESERVE\|MEM_COMMIT, PAGE_READWRITE)`, returning zeroed pages or NULL, and recording `(base, size)` |
| UnmapPages(p, n) | `rt_unmap_pages`: `MEM_RELEASE` if `(p, n)` is a whole recorded mapping, else `MEM_DECOMMIT` of the page range (partial unmaps are legal [V]) |
| RemapPages | returns NULL ("A remap may be refused for no reason" [V, DETAILS.md]) |
| Spawn | returns 0 (M2) |
| Wait | returns at once (a spurious wake is allowed [V]), 2 or 3 operands |
| Wake | no-op, 1 or 2 operands |
| SystemCall(name) | `rt_sys_<name>(ops...)`, with the exact MIR operand count, including trailing `*_size` path operands [V] |

### 2.6 Statics

- For each reached static: `static __declspec(align(A)) uint8_t st_<id>[S?S:1] = { bytes };`. `S` and `A` come
  from the layout of `d.ty` in the static's empty environment (its terms only).
- `encode(constant) -> (bytes, relocs)`, applied recursively:
  - `Scalar(ty, bits)`: little-endian bytes at the type's size.
  - `Aggregate(ty, v, items)`: Construct semantics, with fields at variant offsets, the tag written, and arrays by
    element. A byte-string list (`('Bytes', b)`) means one `Scalar(U8)` per byte [V: mir-format §2.2].
  - `Repeat(ty, n, [c])`: c repeated.
  - `Static(id, off)`: 8 zero bytes plus a relocation `(at, id, off)`.
  - `Function`/`Table`: refused (M3; none in the reachable statics [E]).
  - Padding is zero.
- `rt_init_statics()` runs before `main` and writes `*(uint8_t**)(st_A + at) = st_B + off` for each relocation.
  Statics are all placed before any is initialized [V], and C file-scope arrays satisfy that.
- `writable == 0` is not enforced in M2. All statics are writable C arrays; a const section would break the
  relocation pass.

### 2.7 Vector subset (`Statement::Vector`, needed by println_fmt) [V tags, E use]

A `Simd(T, n)` value is an `rt_agg_<n*|T|>`, with lane i at `i*|T|`. In M2, implement exactly what is reached:

- `EachLane(rv)`: `for (i = 0; i < n; i++)`. Evaluate the scalar `rv`, where `Copy(l)` of a simd-typed local reads
  lane i, and a scalar local or a constant is broadcast. Store lane i of the destination. Allowed lane rvalues:
  Operand, Unary, Binary, casts [V].
- `AllOnesIf(rv)`: lane i becomes all-ones of the destination lane width if `rv` (a comparison) holds, else 0.
- `ToBitmask(op)`: bit i of the destination integer is the top bit of lane i.
- `FromArray` / `ToArray` / `Reinterpret`: byte copy.

Everything else (Select, Fold, Shuffle, Swizzle, masked or gathered memory ops, Sha256) is refused with
`Unsupported('M3: vector op X')`. The `std::collections::hash_table` set (`Select` in `window::set_lane`) is
listed as M2-hardening, in S6.

### 2.8 Dyn tables (closed world, needed only by fs_roundtrip) [V generics.md §6.3, E]

```c
typedef struct rt_table { uint64_t size, align; const struct rt_table* const* parts; void* const* methods; } rt_table;
```

- One `static const rt_table tbl_<h>` per concrete value that ever becomes a table (a `TablePointer`, or a part
  of a table that is demanded).
- `Method(TablePart(op, j), trait, k, [])` compiles to
  `((R(*)(P...))((const rt_table*)((const rt_table*)op)->parts[j])->methods[k])(args)`, and records the demand
  `(j, trait, k)`. `Method(FromTable(op), trait, k, [])` compiles the same way without `parts[j]` and records the
  demand `(trait, k)`.
- `SizeFrom`/`AlignFrom(TablePart(op, j))` compile to `parts[j]->size` / `->align`.
- A fixpoint, run alongside the instance worklist, fills each table's demanded part and method slots. It calls
  `prog.part(wit, j)`, then `prog.method(wit, trait, k)`, then `use_instance`. Iterate until the tables, demands
  and instances all stop growing. Emit the tables after the bodies, with prototypes first.
- Table pointers are unique per concrete value, so `IsSame(FromTable, FromTable)` is pointer equality.

### 2.9 Runtime header v2 (`runtime/rattle_win_rt.h`, rewritten at the cut-over)

- Keep `memcpy`/`memset` (no CRT, `#pragma function`) and add `rt_memmove` and `rt_memcmp3` (returns -1/0/1).
- Use `#include <intrin.h>`: it is header only, and the intrinsics do not link the CRT.
- kernel32 imports for M2: GetStdHandle, WriteFile, ReadFile, ExitProcess, GetLastError, CreateFileW,
  CloseHandle, DeleteFileW, RemoveDirectoryW, GetFileInformationByHandle, GetFileType, SetFilePointerEx,
  MultiByteToWideChar, VirtualAlloc, VirtualFree, GetFileAttributesW, SetFileAttributesW. All are exported by
  this machine's kernel32 [V: syscalls-runtime §10].
- `rt_abort(k)`, `rt_unreachable()`, `rt_exit(u8)`, `rt_init()` (fd table and static relocations).
- Delete `rv_t` and every `rt_*` value helper at the cut-over (S2).

---

## 3. Ordered implementation plan (each step names the test it turns green)

Every step works failing-first. First record the failing command and exit code. Then make the change. Then run
the focused test, `tests\run-m1.ps1`, and `tests\run-tests.ps1 -Suite m2`, and record each exit code and the
commit. Oracle for expected values: the `.expect.json` files. They agree with the reference interpreter for
struct_enum (42), println_fmt (0 and stdout) and vec_string (86 and `len=100\n`) [V: interpreter-semantics §0].
For fs_roundtrip use a WSL `rattle build --unproved` into `/tmp` (layout.md §11), because the interpreter lacks
`openat`.

### S0. Land the in-flight generic slice (no new test)

Commit what the other session has (instance worklist in `mir2c.py`, `concrete.py`, the full Impl decode in
`mirdump.py`), with its current failing evidence. **One writer per checkout from here on.**

### S1. Decoder and exact layouts (unlocks: `tests/test_layout.py`; no native test yet)

1. `mirdump.py`:
   - Decode `Statement::Vector` (tag 2) as `('Vector', local, vop)`, using VectorOp tags 0-20 and Mask tags 0-3
     from mir-format.md §3.14. A working decoder is in scratch `vecdump.py::vop/mask`.
   - Make `items`/`constants`/`function` lenient about trailing bytes (warn, don't raise).
   - Rename `lim_sum` to `limits_checksum`.
2. `layout.py`:
   - Replace `_named`/`c` with the layout.md §12 algorithm: niches, `best_niche`, in-front tag sizing with
     `room`, the niche-hosted plan with `take_tags`, `Repr.valid`, `hides_niche`, and Simd align = n*size.
   - Keep the public API (`Layouts.of/term/c`, `.variants[v] = [(off, Layout, concrete)]`) and add:
     - `.tag = (off, size)` (size 0 if none);
     - `.vtag[v]` (int or None);
     - `.untagged` (int or None);
     - `.niche` and `.inhabited`;
     - `.kind` in `{scalar, struct, enum, array, simd, mu}`.
3. `tests/test_layout.py`:
   - Assert `layout_sizes` = `16 8 16 8 4 48 8 16`.
   - Assert the 15 probe sizes of layout.md §11 (`Option<&str>` 16, `Option<bool>` 1, `Option<Option<bool>>` 1,
     `Result<u8,()>` 2, `Option<Vec<u8>>` 24, `String` 24, `E` 8, `Option<E>` 8, `F` 16, `G` 2, `W` 8,
     `(u8,u16,u8)` 6, `&dyn Debug` 16, `Box<u32>` 8, `Option<char>` 8).
   - Assert the tag values `Option<bool>::None`=2, `Option<Option<bool>>::None`=255, `E::C`=2, `G::P`=FFFF,
     `Option<&u8>::None`=0. Build the fixture from a probe `.mir` emitted in WSL.

Failing first: run test_layout with the new assertions against the old layout.py (`Option<bool>` gives 2,
not 1).

### S2. Typed-C cut-over (unlocks: **struct_enum** exit 42, **generic_fn** exit 49, M1 suite stays green)

1. Add `--census` (first code change, section 4.1), so every unsupported construct of a test is listed at once.
2. Typed frame, operands, rvalues, places and control flow, as in section 2 (code changes 4.2 and 4.3).
3. Static encoder with relocations (2.6). This fixes today's "Aggregate static constant" refusal. struct_enum
   already reaches 30 Aggregate constants.
4. Intrinsics for the struct_enum set: Addr, WithAddr, Repeat, Transmute, Wide, atomics, and trivial Wait/Wake.
5. Runtime v2 with `rt_sys_write` (fds 1 and 2 to `GetStdHandle`, WriteFile, return the count or -errno),
   `rt_sys_report` (stderr), `rt_sys_exit_group` (ExitProcess), and `rt_abort`.
6. **Delete `SHIMS`** and every `rt_call_*`: `enter_main`, `leave_main`, `process::exit` and `write_all` are now
   ordinary library bodies. Re-run `tests\run-m1.ps1` (fib, hello, arith), which must stay green on the
   whole-program path.

Failing first: the struct_enum and generic_fn FAIL-BUILD lines from section 1. Then 42 and 49.

### S3. Formatting path (unlocks: **println_fmt** exit 0 with stdout `hello rattle 1234567\nneg -42\n`; **layout_sizes** exit 244 with stdout `16 8 16 8 4 48 8 16\n`)

1. Vector subset (2.7): EachLane(Operand/Binary), AllOnesIf(Binary), ToBitmask, FromArray (and ToArray and
   Reinterpret, which are free to add).
2. ThreadLocalPointer as zeroed aligned globals. FunctionPointer as an address value.
3. Bulk ops: CopyBytes = `rt_memmove`, CopyNonoverlapping = `memcpy`, FillBytes = `memset`, CompareBytes =
   `rt_memcmp3` into an `i8`.
4. SpinLoop and AlignOf.

### S4. Heap (unlocks: **vec_string** exit 86, stdout `len=100\n`)

1. MapPages/UnmapPages/RemapPages runtime (2.5), with a mapping record table (a fixed array, grown by
   VirtualAlloc).
2. `Fetch` atomics (Add/Sub Wrapping, Min/Max, And/Or/Xor/Nand).
3. `Abort(HeapOverflow)` exits 133.
4. Check that `heap::*` (243 instances) builds within MSVC limits (section 7, risk 4).

### S5. Files and dyn tables (unlocks: **fs_roundtrip** exit 0, stdout `round trip\n`)

1. fd table: fds 0-2 come from `GetStdHandle`; new fds take the lowest free number >= 3, with
   `{HANDLE, kind, append}`.
2. `rt_sys_openat(dir, path, flags, mode, path_size)`:
   - Convert the path UTF-8 -> UTF-16 with `MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS)`. An empty path
     gives -ENOENT.
   - Access is `flags & 3`. The disposition table is in syscalls-runtime §5.2: CREAT\|EXCL gives CREATE_NEW,
     CREAT\|TRUNC gives CREATE_ALWAYS, CREAT gives OPEN_ALWAYS, TRUNC gives TRUNCATE_EXISTING, otherwise
     OPEN_EXISTING.
   - Share mode is R\|W\|D, and `FILE_FLAG_BACKUP_SEMANTICS` is always set.
   - O_DIRECTORY checks the attributes. O_APPEND sets the append flag.
3. `rt_sys_read`: ReadFile; BROKEN_PIPE and HANDLE_EOF give 0. A buffer of size 0 at address 1 must not be
   dereferenced.
4. `rt_sys_close`: CloseHandle, and free the slot even on failure.
5. `rt_sys_fstat`: the 144-byte `struct stat` at the offsets in syscalls-runtime §5.3: `mode` S_IFREG 0x8000 \|
   0o644, `size`@48, FILETIME converted to Unix time.
6. `rt_sys_unlinkat(dir, path, flags, size)`: DeleteFileW; if the path is a directory, give -EISDIR;
   AT_REMOVEDIR uses RemoveDirectoryW.
7. Win32-to-Linux errno table (syscalls-runtime §5).
8. **Every other reached syscall name gets an emitted `rt_sys_<name>` that returns -38.** mir2c writes these stubs
   into the `.c` file from the operand count, so the header never has to list 300 names.
9. Dyn tables (2.8), for `std::rt::panic`'s bundle table and the `TablePart` drop and report calls.
10. `Constant::Static` relocations (7 in this test) are already done in S2.

Failing first: `intrinsic ('SystemCall','close')`, then after the syscalls the dyn refusal, then green.

### S6. M2 hardening (no new M2 test; add regression tests as each item lands)

1. `StaticPointer(2001)` gets `rt_input_bounds[6]`, built at start from `GetCommandLineW` (own MSVC-rules
   splitter) and `GetEnvironmentStringsW` (skip `=`-entries), with the contiguous layout of syscalls-runtime §4.
   Test `args_env.rt`.
2. Link with `/STACK:8388608`. `AddVectoredExceptionHandler` maps `0xC00000FD` to exit 133. Test
   `panic_exit.rt` (`panic!()` should exit 132 with the message on stderr).
3. The rest of the `intrinsics.rt` 16 (lseek, pread64/pwrite64, ftruncate, fsync/fdatasync, newfstatat,
   getdents64, renameat2, mkdirat), clock_gettime, nanosleep, getrandom (via
   `LoadLibraryExW("bcryptprimitives.dll")`/`ProcessPrng`), getcwd, getpid, ioctl_tcgets, sched_getaffinity.
   Keep statx at -38, which makes std fall back [V].
4. The Vector `Select` op and the hash_table set, so `HashMap` works. Test `hashmap.rt`.

---

## 4. The first three code changes in `tools/mir2c.py`

### 4.1 `Gen.reach()` and `--census`: separate reachability from emission

Today callees are discovered while emitting, so the first refusal hides every later one. Port the scratch
`census.py` walker into `Gen`:

```python
def reach(self, main_key):
    """Monomorphized instances reachable from main, plus statics, thread locals, tables and demands, and a
    Counter of (construct, instance) for every construct this backend cannot lower yet."""
    # worklist of (fid, args); env = self.prog.env(f['generics'], args)
    # walk bodies: Call/FunctionPointer -> self.callee(fr, env) -> worklist;
    #   Method(FromTable|TablePart) -> demands; TablePointer -> tables; Static/ThreadLocal ids;
    #   classify each statement/rvalue/intrinsic/vector op with self.supported(...)
    # then run the table fixpoint (generics.md 6.3) until nothing grows
```

`generate()` then lowers exactly `reach().instances`, in a stable order: sorted by (crate order, name, args). The
mode `python tools\mir2c.py --census mir\X.mir tools` prints instance counts, unsupported constructs grouped by
kind with the first `pulled_by` chain, the syscall names and the statics, and exits 3 if anything is unsupported.
This produces the complete failing-first receipt for every later slice.

### 4.2 The typed value model: `cty`, typedef registry, typed frames and operands

- Replace `ty_info`/`ltypes`/`rv_t` with:
  - `self.cty(conc)` -> C type name (table 2.1);
  - `self.agg_sizes` (a set of S) -> `typedef struct { uint8_t b[S]; } rt_agg_S;`, emitted first;
  - `self.lit(op, env)` -> a C expression for an operand.
- `function(key)` emits `static R name(P0 l0, ...) { T2 l2; ... }`, with the environment checked up front (2.2).
- Prototypes are generated from the same `cty` calls.
- `Assign(Operand)` becomes `lD = expr;`, `Return` becomes `return expr;`, and `Call` becomes
  `lD = fn(args);`.
- `rattle_user_main` becomes `rt_exit(fn_main())`.
- Remove `operand_expr_setup` and the `rv_t` temporaries.

### 4.3 Typed places, memory and structured control flow

- `place()` returns `(c_ptr_expr, Layout)` and handles Field/Element/**Further**/Unaligned (2.4). That clears
  struct_enum's current first refusal.
- Rewrite `Load`/`Store`/`AddressOf`/`VariantAt`/`Construct`/`Extract`/`VariantOf` on `RT_LD`/`RT_ST`/`rt_copy`
  and the per-shape `vof_<h>` helpers.
- Replace Block/Loop/Exit with label-and-goto lowering, using a `ctx['scopes']` stack of
  `('block'|'loop', n)`.
- Replace WithStorage with C-frame aligned arrays.
- `Abort(k)` becomes `rt_abort(k)` (132/133).

Changes 4.1-4.3, the static encoder and the three syscalls together make S2 (struct_enum, generic_fn) green.

---

## 5. Data each step needs, with exact encodings (quick reference)

- Function: `Generics(cu32 pc, List<Term>)`, `params List<Ty>`, `result Ty`, `vars List<Ty>`,
  `Entry(0 Start | 1 Resume(Place, cu32, cu32))`, `Body`. Locals are params first, then vars [V].
- Ty tags: 0 Unit, 1 Bool, 2 Usize, 3 Isize, 4 RawPointer, 5 NonNull, 6 Int(0-9 = U8, U16, U32, U64, U128, I8,
  I16, I32, I64, I128), 7 Float(0 = f32, 1 = f64), 8 MaybeNan, 9 Term(cu32) [V].
- Statement tags: 0 Assign, 1 Store, 2 Vector, 3 Bulk(0 CopyBytes, 1 CopyNonoverlapping, 2 FillBytes,
  3 CompareBytes), 4 Call, 5 ReadConstant, 6 WithStorage, 7 WithWitness, 8 Cond, 9 Switch, 10 Block, 11 Loop,
  12 Exit, 13 Return, 14 Label, 15 Abort(0 User, 1 Stack, 2 Heap, 3 Type, 4 Table), 16 Unreachable [V].
- Rvalue tags 0-27 and Intrinsic tags 0-27 (SystemCall = 26: u32 LE length + ASCII) are in mir-format.md
  §3.12-3.13 and already match `mirdump.py` [V].
- Impl declaration: `trait u64`, `Generics`, `parts List<cu32>`,
  `constants List<0 InStatic(u64) | 1 Forwarded(cu32,u64,cu32) | 2 ConstParameter(cu32)>`,
  `methods List<(u64, List<cu32>)>`. The live `mirdump.py` decodes it fully [V].
- Method call: `(impl, wargs) = env[w]`; `fid, idxs = impl.methods[k]`; callee args =
  `[implEnv[i] for i in idxs] + own` [V].
- Upstream exit statuses: UserAbort 132, other aborts 133. `main` returns u8; `exit_group(status % 256)` [V].
- std file constants: AT_FDCWD = 0xFFFFFF9C, READING = 0x80100, CREATING = 0x80341 (mode 0o666), O_DIRECTORY =
  0x10000, AT_REMOVEDIR = 0x200. `struct stat` is 144 bytes: mode u32@24, size@48, mtime@88/96 [V].

---

## 6. Verification receipts to record per step

For each step, record:
1. The failing command and its exit code before the change: `--census` output, or the `run-tests.ps1` row.
2. The focused check after the change: `powershell -File rattle-win.ps1 tests\m2\<t>.rt -Run` gives `exit <n>`.
3. `tests\run-m1.ps1` and `tests\run-tests.ps1 -Suite m2`, with their exit codes (the m2 runner exits with the
   fail count).
4. `git log --oneline -1` after committing the slice (local only, no push).

Expected end state of M2: m2 suite `pass=6 fail=0` (struct_enum, generic_fn, layout_sizes, println_fmt,
vec_string, fs_roundtrip), and M1 green.

---

## 7. Risks

1. **Layout divergence.** Library code transmutes and reads tags through memory (`VariantAt` on heap data,
   `Transmute` in `core::slice::loading::store_u64`). The current simplified layout.py has no niches. Mitigation:
   the exact port in S1, plus the probe fixture (15 sizes and 5 tag bytes measured on the Linux compiler).
2. **Concurrent writers.** The live mir2c.py changes under readers: it was 543 lines, then 553 lines during this
   review. S0 must end with one writer.
3. **No-CRT pitfalls.**
   - MSVC may emit calls to `memcpy`/`memset`/`memmove` for struct copies. The first two are provided;
     `memmove` must be provided too.
   - `__chkstk` comes from the provided asm.
   - Any float use needs `_fltused` and possibly `__dtoui3`/`__ultod3` helpers (M3).
   - `__declspec(thread)` needs CRT TLS support, so M2 uses globals.
   - `__popcnt`/`lzcnt` need CPU features, so use portable helpers.
   - Check with `dumpbin /imports` that only kernel32 is imported.
4. **Code size.** fs_roundtrip lowers about 800 instances, and heap brings 243 by itself. Expect a .c file of a
   few MB. MSVC `/O2` should cope; if compile time explodes, use `/Od` for library instances or split the output
   into several translation units (`static` becomes `extern`, with a shared prototype header).
5. **Instance blow-up or deep terms.** Bound by depth 128; a failure becomes an abort body (2.2), never a
   refusal.
6. **Single-thread shortcuts.**
   - Wait returning at once can spin if some path waits on a state that only another thread sets. In a
     single-threaded program std waits only when contended, so this should not happen [I].
   - Spawn returning false strictly deviates from "the executable can't invent a lack of threads" (DETAILS.md)
     [V]. It is acceptable for M2 and must be removed in M3.
7. **Strict-mode UB.** We wrap where MIR says Strict overflow is UB. That is a valid refinement only because the
   front end emits explicit checks. Never rely on C signed overflow: all C arithmetic is unsigned.
8. **Static read-only-ness is not enforced** (all statics are writable). Writes to read-only statics are UB in
   MIR, so this is a valid refinement, but it hides bugs.
9. **Windows-vs-unix semantics in std.** Paths are unix-only (`is_absolute` means it starts with `/`). Relative
   paths work, as fs_roundtrip shows. `current_dir()` fails NotFound until a path policy is chosen (open
   question in syscalls-runtime).
10. **Oracle drift.** The interpreter's library MIR is rebuilt from HEAD sources and is not proven byte-identical
    to the `.rtb` bodies. Use expect.json as the gate and the oracle only to resolve disputes.
11. **Vector subset.** Any new program that reaches HashMap or ASCII case conversion hits refused vector ops
    until S6/M3. The census makes this visible at build time.
12. **Dyn calls are typed by the call site.** The C function-pointer cast in 2.8 uses the call's argument and
    destination types. They must match the instance's signature exactly (`rt_agg_S` by size), otherwise the call
    is UB in C. Generate the cast from the callee instance's own prototype when the slot is filled, and assert
    that it matches at emission.

---

## 8. M3 (deferred, short)

- **Threads.**
  - Spawn becomes `CreateThread` with `STACK_SIZE_PARAM_IS_A_RESERVATION` and a `{entry, arg}` trampoline.
  - Thread locals become `TlsAlloc` per-thread blocks, zeroed on first use.
  - Wait/Wake get 256 SRWLOCK+CONDITION_VARIABLE buckets, with an optional `WaitOnAddress` via
    `GetProcAddress(kernelbase)`.
  - Atomics are already real.
- **Floats.** Every float rvalue: exact `Cast` rules, `SaturatingCast` with NaN going to 0, single-rounding
  `RoundingCast` helpers for u64, fused `MulAdd` without the CRT, MIR Min/Max/Minimum/Maximum semantics,
  `Canonical`, and `_fltused`.
- **128-bit integers.** `rt_u128 {lo, hi}` with add/sub/mul/div/shift/compare helpers, WideConstant, and 128-bit
  Switch keys.
- **SIMD.** The full VectorOp set (Fold, Shuffle, Swizzle, masked and gathered memory ops, Sha256), using lane
  loops.
- **Dyn generality.** `Method(FromTable)` (e.g. `&dyn Display`), `WithWitness`, and dyn generic methods via the
  closed-world candidate switch (generics.md §6.4). `Constant::Function`/`Constant::Table` in statics. `Indirect`
  and `IndirectC` calls.
- **Coroutines.** `Entry::Resume` plus `Label` (a switch at entry, with gotos into nested blocks, never into
  WithStorage).
- **Syscall coverage.** The remaining ~280 names: sockets via a lazily loaded ws2_32, statx, symlinks, pipes,
  `utimensat`. Also a console UTF-8 policy and a Windows path policy for std.
