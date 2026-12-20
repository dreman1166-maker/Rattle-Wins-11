# MIR reference semantics: `rattle/compiler/interpreter/src`

Upstream: anthropics/rattle @ 3237c1496bb7566637d2bacf51c67d8c984d4e56 (same as `~/.rattle/UPSTREAM_COMMIT` in WSL).
Read from the blob-less clone `E:\agent-sandbox\rattle-src` with `git show HEAD:<path>` only (no checkout).
All paths below are relative to `rattle/compiler/interpreter/` unless they start with `rattle/`.

Notation: **[src]** = read directly in the source; **[inf]** = my inference; **[run]** = observed by running the
WSL `rattle` binary.

This is written as an implementation checklist for `tools/mir2c.py` (MIR -> C, MSVC, kernel32 only).

---

## 0. Running the reference interpreter (evidence)

`rattle interpret` reads **MIR files only** (`cli/rattle/src/interpret.rt`: `disk::read_with_limits::<(Unit, Foreign)>(path, Kind::Mir, ..)`).
The prebuilt `~/.rattle/lib/*.rtb` are `bodies` files and are rejected:

```
error: ~/.rattle/lib/core.rtb is the wrong kind of file: expected `mir`, found `bodies`
```

With only the user crate's MIR, the run ends `needs the declaration of ItemId { hash: 835500057014249681 }`
(every library type/impl/function must be present: `Program::function` faults `UnknownItem` for a body it lacks).

So I built library MIR from upstream sources into `/tmp` (nothing under `~/.rattle` touched):

```bash
# 1. library sources (src/ only + third_party symlink targets), streamed from the Windows clone into WSL /tmp
cd /mnt/e/agent-sandbox/rattle-src
git -c safe.directory='*' archive --format=tar HEAD rattle/library/core/src | tar -x -C /tmp/rlib
git -c safe.directory='*' archive --format=tar HEAD rattle/library/{access,alloc,os,heap,global,std}/src rattle/library/third_party | tar -x -C /tmp/rlib
# 2. MIR of each library crate (each took 0-1 s), against the prebuilt interfaces
L=$HOME/.rattle/lib; R=$HOME/.rattle/bin/rattle; S=/tmp/rlib/rattle/library; O=/tmp/interp
LIBS=core,os,access,heap,global,alloc,std
ifs() { for c in "$@"; do printf -- ' --interface %s/%s.rti --codegen-interface %s/%s.rtc' $L $c $L $c; done; }
$R mir --crate-name core   --output $O/core.mir   --library-crates $LIBS                              $S/core/src/lib.rt
$R mir --crate-name os     --output $O/os.mir     --library-crates $LIBS $(ifs core)                  $S/os/src/lib.rt
$R mir --crate-name global --output $O/global.mir --library-crates $LIBS $(ifs core)                  $S/global/src/lib.rt
$R mir --crate-name access --output $O/access.mir --library-crates $LIBS $(ifs core os)               $S/access/src/lib.rt
$R mir --crate-name heap   --output $O/heap.mir   --library-crates $LIBS $(ifs core access os)        $S/heap/src/lib.rt
$R mir --crate-name alloc  --output $O/alloc.mir  --library-crates $LIBS $(ifs core global)           $S/alloc/src/lib.rt
$R mir --crate-name std    --output $O/std.mir    --library-crates $LIBS $(ifs core access alloc global heap os) $S/std/src/lib.rt
# sizes: core.mir 3246742, std.mir 2921080, alloc.mir 178605, heap.mir 81441, os.mir 11317, global.mir 196, access.mir 69
# 3. user crate MIR (same flags as rattle-win.ps1)
IF=""; for c in core access alloc os std; do IF="$IF --interface $L/$c.rti --codegen-interface $L/$c.rtc"; done
$R mir --crate-name struct_enum --output $O/struct_enum.mir --library-crates $LIBS $IF \
   /mnt/e/agent-sandbox/rattle-win/tests/m2/struct_enum.rt
# 4. interpret (all crates' MIR as inputs; --seed defaults to 0)
$R interpret --crate-name struct_enum --output $O/struct_enum.run \
   $O/struct_enum.mir $O/core.mir $O/os.mir $O/global.mir $O/access.mir $O/heap.mir $O/alloc.mir $O/std.mir
```

Result **[run]** (`/tmp/interp/struct_enum.run`, process exit 0):

```
exited with status 42
  thread 0, in std::os::linux::exit_group at [1]: an assignment
  thread 0, in std::process::exit at [7]: a call
  thread 0, in struct_enum::main at [3, 1, 1, 13]: a call
```

Matches `tests/m2/struct_enum.expect.json` (`exit 42`). Same recipe for the other M2 tests:

| test | interpreter result | stdout | expect.json |
|---|---|---|---|
| struct_enum | `exited with status 42` | (none) | exit 42 |
| println_fmt | `returned 0` | `hello rattle 1234567\nneg -42\n` | exit 0, same stdout |
| vec_string | `exited with status 86` | `len=100\n` | exit 86, same stdout |
| fs_roundtrip | `needs a system call that the interpreter doesn't have` in `std::fs::file::calls::open_with` | - | (openat not simulated) |

So the interpreter is a usable **oracle** for M2 (exit status + stdout), including the allocator path
(vec_string) and formatting (println_fmt). Caveat **[inf]**: library MIR was rebuilt from HEAD sources against
the prebuilt `.rti/.rtc`; it is the same commit, but is not byte-identical to whatever produced `*.rtb`.

The output file is `Run`'s Display (`src/run.rt`): outcome line, optional limit line, then a backtrace;
paths like `[3, 1, 1, 13]` are 1-based statement numbers in each nested body.

---

## 1. Program start (`src/program.rt`, `src/machine.rt`, `cli/rattle/src/interpret.rt`)

- Entry is `ItemId::root(crate).child("main")`, which must have **no generic parameters, no parameters, and
  result `Ty::Int(U8)`** (`can_be_main`) [src]. The user's `fn main()` is wrapped by the compiler: in
  struct_enum.mir `struct_enum::main` is `params [] -> Int(U8)`, first `Call 2 (fn 18098866507862808553)(())`
  (std's enter-main), and exit goes through `std::process::exit` -> `exit_group` [run/src].
- Options used by `rattle interpret`: `has_inputs = true`, `system_calls = runtime::system_call_names()`,
  `seed = --seed or 0`, limits from the command line.
- `Machine::start` [src]:
  1. If `has_inputs`: `World::add_empty_inputs` creates three statics (ids are fixed, `rattle/compiler/base/src/item.rt`):
     - `input_bytes` = ItemId bits **2000**, size 0, align 1;
     - `input_pointers` = **2002**, 16 bytes, two null words, then made read-only;
     - `input_bounds` = **2001**, 48 bytes, align 8, read-only; words at offsets 0, 8, 16 = pointer to
       `input_bytes`; words at 24, 32, 40 = `input_pointers+0`, `+8`, `+16`. (So argv and envp are empty.)
     A native backend must **define `input_bounds` (2001)** itself (linker treats 2000/2002 as "from Linux",
     2001 as "from runtime": `rattle/compiler/backend/link/specs/Link.antt` lines 73/152).
  2. **Every static is placed (allocated) before any is initialized** (`place_static` then
     `initialize_static` in `Program::statics()` order), because initial values may point to later statics.
  3. `first_call`: arguments are scalars given by bits; result type is the function's declared result.
  4. Thread 0 is created with the entry frame.
- The scheduler (`take_turn`) picks a random live thread and runs 1..`SHORT/LONG_TURN_STEPS` steps.
  A step = start one statement or leave one body. Time advances 100 ns per step (`machine/clock.rt`).
- **Thread 0 returning ends the program** with `Returned(bits)` of the value (a float's NaN gets chosen bits).
  Any other thread returning frees its own thread locals and ends just that thread. Nothing runs after
  main returns (no TLS destructors, no join of other threads) (`Thread::return_value`, README).
- `exit_group(status)` ends the run as `Exited(status % 256)`.
- All live threads asleep without timeout -> `Deadlocked`. Steps exhausted -> `OutOfSteps`.

---

## 2. Values and memory representation

### 2.1 Locals hold **typed values**, memory holds **bytes with provenance** [src]

`src/language/value.rt`:

```
enum Value {
    Unit, Bool(bool), Int(IntTy, Integer), Float(Float), Pointer(Pointer),
    AnyBytes(Concrete, Vec<Byte>),                // a maybe_uninit; bytes after these are Uninit
    Aggregate(Concrete, variant: u32, fields: Vec<Value>, repeats: u64, held: u64),
}
struct Pointer { address: u64, provenance: Provenance }
enum Provenance { None, Block(BlockId /*u32*/), Symbol(u32) }
```

- An aggregate (struct, enum, array, SIMD vector) in a local is a tree, **not bytes**: it knows its variant.
  `[x; N]` is stored as one field plus `repeats = N-1`. A zero-sized aggregate may omit its fields.
- Every value is checked on creation: an `Int` fits its type, a `Construct`ed aggregate has fields of the
  declared types, `NonNull` is never 0 (`has_type`: NonNull accepts a Pointer only if address != 0).
- `Context` (`denotation/context.rt`): one frame = `Environment` (resolved generic terms) + `locals:
  Vec<{ty: Concrete, value: Option<Value>}>`. **Locals 0..P-1 are the parameters, P.. are `variables`**
  (unassigned). Reading an unassigned local = `Fault::UnassignedLocal`. Writing checks the value's type equals
  the local's type (`Fault::WrongType`).
- `usize`/`isize` are the same concrete type as `u64`/`i64` (`rattle/compiler/backend/abi/layout/src/concrete.rt:100`:
  `Ty::Int(IntTy::U64) | Ty::Usize => 14`). `Value::usize` is `Int(U64, ..)`.

### 2.2 Bytes (`rattle/third_party/minirust/compiler/interpreter/src/language/bytes.rt`)

```
enum Byte { Uninit, Init(u8, Provenance) }
```

- Numbers are little-endian (`number_bytes`, `read_number`). **Reading a number ignores provenance**; reading
  a pointer takes the provenance only if all its bytes agree (`read_provenance`), else `None`.
- Reading an `Uninit` byte as a number = `Fault::Uninitialized`. Only `maybe_uninit` types
  (`View::MaybeUninit` -> `Value::AnyBytes`) and padding may hold uninit bytes.
- Encode (`denotation/encoding.rt`): padding = `Uninit`; tag bytes written last from `tag_of_variant`;
  a plain `float` writes its bits; a `maybe_nan` NaN gets arbitrary NaN bits at encode time.
- Decode: scalar from bytes must be valid: `Bool` 0/1, `Unit` 0, ints exact width, `NonNull` != 0 (else
  `InvalidValue`). Enum: read tag bytes -> `variant_of_tag` (niche aware) -> decode that variant's fields;
  a type whose `repr.valid` range excludes the value (e.g. `char`) = `InvalidValue` (`is_in_range`).
  An uninhabited type of size 0 = `InvalidValue`.

### 2.3 Memory = set of blocks (`machine/memory.rt`) [src]

- `BlockKind { Stack, Pages, Static, ThreadLocal }`. **Initial bytes: Stack and Static = Uninit; Pages
  (MapPages) and ThreadLocal = 0** (`initial_byte`).
- An access needs `Provenance::Block(id)` of a live block, range inside the block (`OutOfBounds`), not in an
  unmapped hole (`UseAfterFree`), aligned (`Misaligned`), and a writable block for stores (`ReadOnly`).
  **An access of 0 bytes only has to be aligned** (no provenance needed).
- Addresses: a new block goes at a random aligned non-null address or reuses the last freed one; addresses are
  never 0 and never reach `u64::MAX`.
- Exposed provenance: `ExposeProvenance` marks a block exposed; `WithExposedProvenance(addr)` gets the
  provenance of an exposed block containing `addr`, else none.
- Function and table pointers (`machine/symbols.rt`): a random nonzero address with `Provenance::Symbol(n)`;
  a call through it works **only at that exact address**. A C backend's real code addresses are fine [inf].
- Data races (`machine/history.rt`, not read in detail): conflicting non-atomic accesses from two threads not
  ordered by happens-before = `Fault::DataRace`. A system call's accesses are plain accesses of the calling
  thread and synchronize with nothing (`platform.rt`).

---

## 3. Statements (`denotation/frame.rt`)

Statement enum order = binary tag (`rattle/compiler/mir/src/body.rt`, matches `tools/mirdump.py`):

| tag | statement | semantics [src] |
|---|---|---|
| 0 | `Assign(Local, Rvalue)` | evaluate rvalue, write local (type must match local's type) |
| 1 | `Store(Place, Operand)` | evaluate place; **compute the place's layout before reading the source** (abort first); encode source at the place type and store with the place's alignment (1 if `Unaligned`) |
| 2 | `Vector(Local, VectorOp)` | SIMD op, result written to local (destination's type decides lane type/count) |
| 3 | `Bulk(Local, BulkOp, List<Operand>)` | byte ops, see 6.3; result `()` or `i8` |
| 4 | `Call(Local, FunctionRef, List<Operand>)` | resolve callee (5), read all args, expected result type = **the destination local's type**; push frame. Callee's resolved result type must equal it (`WrongResult`) and arg values must have the parameter types (`WrongArguments`) |
| 5 | `ReadConstant(Local, GenericArg, ItemId trait, u32 index)` | witness = read_generic(arg); constant `index` of the impl (must be of `trait`): `InStatic(id)` -> load static `id` **at the destination's type**; `Forwarded(param, trait2, idx2)` -> repeat on the witness's argument `param`; `ConstParameter(param)` -> the const generic as usize (`denotation/constants.rt`) |
| 6 | `WithStorage(Local, Ty, Body)` | allocate a fresh Stack block of the type's size/align, write its pointer into the local, run body; **the block is freed however the body is left** (fall-through, `Exit` through it, `Return`). Allocation failure -> `Aborted(StackOverflow)` |
| 7 | `WithWitness(Operand table, ItemId trait, List<Term>, List<Ty> variables, Body)` | read table pointer -> witness (must be an impl of `trait` with all its arguments); environment = current term values + **witness appended as one more generic argument**, then the new `terms` instantiated; `variables` appended as new locals (unassigned); on leaving the body the locals are truncated back and the environment restored |
| 8 | `Cond(Operand, Body, Body)` | operand must be `Bool`; run one body as a Plain scope |
| 9 | `Switch(Operand, List<Arm{keys: List<u128>, body}>, Body otherwise)` | operand must be an `Int`; `bits = integer.to_bits(ty)` (**unsigned bit pattern of the type's width**); first arm with a key == bits, else `otherwise` |
| 10 | `Block(Body)` | scope kind Block |
| 11 | `Loop(Body)` | scope kind Loop; **falling off the end of a Loop body runs it again** |
| 12 | `Exit(u32 depth)` | see below |
| 13 | `Return(Operand)` | value must have the frame's result type; leave all scopes (freeing storage); return |
| 14 | `Label(u32)` | no-op (only a target for coroutine resume) |
| 15 | `Abort(AbortKind)` | ends the run `Aborted(kind)`; `AbortKind` tags: 0 UserAbort, 1 StackOverflow, 2 HeapOverflow, 3 TypeOverflow, 4 TableOverflow |
| 16 | `Unreachable` | `Fault::Unreachable` (UB) |

**Exit, exactly** (`exit_target`, `exit`, `finish_body`) [src]:
1. Count outward from the innermost scope, **counting only `Block` and `Loop` scopes** (Plain = function body /
   Cond / Switch arm, Storage, Witness scopes are not counted). `depth` 0 = innermost Block-or-Loop.
   None found = `Fault::InvalidExit`.
2. Leave every scope inside the target (freeing WithStorage blocks, retracting WithWitness).
3. Then "finish" the target: **if the target is a `Loop`, it starts again (C `continue`); if it is a `Block`,
   it is left (C: jump past the block's end)**.

Evidence: struct_enum `main` lowers `while i < 3 {..}` as `Block { Loop { Cond(i<3) { body.. /*falls off -> repeats*/ } else { Exit 1 /* -> the Block = break */ } } }` [run].

- **Falling off the end of the function's outermost body = `Fault::MissingReturn`** (UB). Every function ends by `Return`.
- `Cond`/`Switch` bodies end by falling through to the next statement.

### 3.1 Coroutine entry (`Function.entry = Entry::Resume(Place tag, Local tag_local, u32 label_count)`) [src]

`Frame::step` on the first step of such a frame: `tag_local := Load(tag)` (an int), `label = bits`. If
`label < label_count` and a `Label(label)` is found by searching the function's body, execution continues
right after that label; otherwise `Aborted(UserAbort)`. The search (`skip_to`, `Machine for Frame`) walks the
**innermost body's statements in order**, descending into `Block`, `Loop`, both `Cond` bodies, every `Switch`
arm then `otherwise`, re-creating the scopes it descends through (so an Exit after resuming works); it does
**not** descend into `WithStorage` or `WithWitness` bodies. `Entry::Start` (tag 0 in mirdump) = run from the top.
C lowering [inf]: a `switch(tag)` at function entry with `goto L_n` into labels placed in nested blocks/loops
is a faithful lowering (C allows gotos into blocks); never put a label inside storage/witness scopes.

---

## 4. Operands, places, projections

### 4.1 Operand (tags 0..2) (`denotation/operands.rt`)

- `Copy(Local)` (0): a copy of the local's value (deep copy of aggregates). In a vector lane context it reads
  just that lane.
- `Constant(Ty, u64)` (1) and `WideConstant(Ty, u128)` (2): `constant_value(ty, bits)`
  (`language/casts.rt`): `Unit` iff bits==0; `Bool` iff bits<2; `Int(t)` iff **bits >> width == 0 — bits are
  the zero-extended two's-complement pattern, e.g. `-1i32` is `0xFFFF_FFFF`, never sign-extended**; `Float`
  / `MaybeNan` bits must fit 32/64; `RawPointer` = address with **no provenance**; a `maybe_uninit` type with
  bits 0 = all-uninit value; anything else (NonNull, aggregates) = `InvalidConstant`.
  `Operand::constant` uses `WideConstant` only when bits > u64::MAX.

### 4.2 Place = `{pointer: Operand, ty: Ty, projections: List<Projection>}`

`read_place`: pointer operand must be a `Pointer` value; start at type `ty`, `is_unaligned = false`; apply
projections in order (tags from `rattle/compiler/mir/src/rvalue.rt`):

| tag | projection | semantics [src] |
|---|---|---|
| 0 | `Field(variant u32, index u32)` | needs a layout and a type with a shape (struct/enum/array/simd); `pointer + offset(variant,index)`, **address must not wrap** (`OutOfBounds`); **reads nothing, not even the tag** (no variant check) |
| 1 | `Element(Operand)` | type must be Array or Simd; index operand must be `Int(U64)` (usize); field `(0, index)`; **index >= length = `IndexOutOfRange`** (UB; the compiler emits its own check before) |
| 2 | `Further(Operand)` | count must be `Int(U64)` or `Int(I64)`; `pointer.address += count * size_of(ty)` **wrapping**, provenance kept, type unchanged (pointer arithmetic on the place) |
| 3 | `Unaligned` | later loads/stores through it need alignment 1 |

Loads/stores through a place: alignment = type's align unless `Unaligned`.

---

## 5. Rvalues (`denotation/expressions.rt`); tag = index in `rattle/compiler/mir/src/rvalue.rt`

| tag | rvalue | semantics [src] |
|---|---|---|
| 0 | `Operand(op)` | read |
| 1 | `Unary(UnaryOp, Ty, op)` | operand must have type `Ty`; 6.1 |
| 2 | `Binary(BinaryOp, Ty, a, b)` | left operand must have type `Ty`; right operand need not (shifts/rotates may use any int type); 6.1 |
| 3 | `MulAdd(Mode, Ty, a, b, c)` | fused multiply-add, **single rounding** (`floats::mul_add` = `f32::mul_add` / `f64::mul_add`) |
| 4 | `Cast(from, to, op)` | exact cast (6.2) |
| 5 | `TruncatingCast(from, to, op)` | |
| 6 | `SaturatingCast(from, to, op)` | |
| 7 | `BitCast(from, to, op)` | |
| 8 | `RoundingCast(Mode, from, to, op)` | |
| 9 | `ChooseBits(Format, op)` | op is `maybe_nan`; result plain float; a NaN gets any NaN bits |
| 10 | `Construct(Ty, variant u32, List<Operand>)` | field count/types must match the variant; `repr.valid` range check; result is a typed aggregate (tag is NOT materialized until stored) |
| 11 | `Extract(op, variant, index)` | **op must be `Copy(local)`** (a constant is `WrongType`); the value's variant must equal `variant` (`WrongVariant`); field `index` (respecting repeats) |
| 12 | `VariantOf(op)` | op must be `Copy(local)` holding an aggregate: **its variant index** as `u32` |
| 13 | `Load(Place)` | load bytes (size of place type, its alignment) and decode (validity checked) |
| 14 | `AddressOf(Place)` | the place's pointer (with provenance); no memory access |
| 15 | `VariantAt(Place)` | reads **only the tag bytes** at `tag.offset` (`tag.size`, alignment `clamp(tag.size,1,8)` unless Unaligned) and returns the **variant index as `u32`**, mapped through `variant_of_tag` (niche decoding). A tag read as a pointer may only select the untagged (niche) variant |
| 16 | `SizeOf(Ty)` | usize; type must be laid out (else abort TypeOverflow/Undeclared) |
| 17 | `AlignOf(Ty)` | usize |
| 18 | `SizeFrom(GenericArg)` | size of a type read from a generic arg / table; **faults** (`NoLayout`) where SizeOf aborts |
| 19 | `AlignFrom(GenericArg)` | likewise |
| 20 | `ConstValue(TermIndex)` | term must be a `Const(n)` -> `usize n` |
| 21 | `IsSame(GenericArg, GenericArg)` | both must be witnesses of the Any trait (`core::any::spelling::Identity`, `program.rt:core_any_trait`); bool = the two concrete witnesses are identical |
| 22 | `FunctionPointer(FunctionRef)` | pointer naming callee+generic args; `IndirectC` is not allowed here (`InvalidFunctionPointer`) |
| 23 | `CFunctionPointer(ItemId)` | pointer to a C function (callable only via `IndirectC`) |
| 24 | `TablePointer(TermIndex)` | pointer naming the witness (impl instance) for that term: a vtable |
| 25 | `StaticPointer(ItemId)` | pointer to the static's block (offset 0) |
| 26 | `ThreadLocalPointer(ItemId)` | the **current thread's** copy; created on first use, **zero-filled** (no initializer exists: `Declaration::ThreadLocal` has only terms + ty); per-thread; freed when that thread returns |
| 27 | `Intrinsic(Intrinsic, List<Operand>)` | 7 |

Faults vs aborts: "layout missing" in generic code = `Aborted(TypeOverflow)` (`or_abort`); malformed MIR =
faults.

### 5.1 Callees (`FunctionRef`, tags 0..3) (`read_callee`)

- `Function(ItemId, List<GenericArg>)` (0): every generic arg must be `GenericArg::Known(TermIndex)` (else
  `InvalidGenericArgument`); callee generic args = the concrete terms.
- `Method(GenericArg witness, ItemId trait, u32 index, List<GenericArg> extra)` (1): witness = read_generic;
  the impl must be of `trait`, have all its arguments, and `index < methods.len()` (`UnknownMethod`); callee =
  `types.method(witness, trait, index)` = (impl's method fn id, impl's generic args) **++ the extra Known args**.
- `Indirect(op)` (2): op is a Rattle function pointer -> its callee (exact address+symbol).
- `IndirectC(op)` (3): op must be a pointer made by `CFunctionPointer`.
- `GenericArg` (tags 0..2): `Known(TermIndex)` = environment term; `FromTable(op)` = the witness a table
  pointer names; `TablePart(op, u32)` = part `index` of that witness (an associated type/impl).
- Generic instantiation (`Frame::enter` -> `Evaluator::instantiate`): callee's `generics.terms` are resolved
  with the given args; **if any term has no value (layout too deep etc.) the call aborts as it starts**
  (`TypeOverflow`, or `TableOverflow` in generic code, `TooComplex` in non-generic).
  Then: result type resolved and compared, parameter types resolved and checked, variables resolved, and
  **layouts of the result, parameters and all variables computed before the body runs**.
- Call depth >= `max_interpreted_call_depth` (100000) -> `Aborted(StackOverflow)`.

---

## 6. Operators (`language/operators.rt`, `language/integer.rt`, `language/floats.rt`, `language/casts.rt`)

Integers are computed **exactly** (256-bit signed magnitude) and then reduced by mode.

`Mode` tags: 0 Strict, 1 Wrapping, 2 Saturating, 3 AnyNan.

- **Strict**: exact result must fit the type, else `Fault::Overflow` (UB). For floats: a NaN result on a plain
  `float` type is `Fault::NanResult` (UB); on `maybe_nan` it is kept.
- **Wrapping**: two's-complement wrap to the width. Not valid on floats (`InvalidOperands`).
- **Saturating**: clamp to [MIN, MAX]. Not valid on floats.
- **AnyNan**: floats only; the result is computed as `maybe_nan` and **immediately given bits** (`gives_in` ->
  `with_bits`): a NaN result gets any NaN bit pattern (any sign, quiet or signaling). Result type: plain float.
  On integers = `InvalidOperands`.

### 6.1 Integer binary ops (`int_binary`)

`BinaryOp` tags: 0 Add(m) 1 Sub(m) 2 Mul(m) 3 Div(m) 4 Rem(m) 5 Min(m) 6 Max(m) 7 Minimum(m) 8 Maximum(m)
9 CopySign 10 BitAnd 11 BitOr 12 BitXor 13 BitNand 14 Shl(m) 15 Shr(m) 16 RotateLeft 17 RotateRight
18 BitDeposit 19 BitExtract 20 CarrylessMul 21 Eq 22 Ne 23 Lt 24 Le 25 Gt 26 Ge 27 ThreeWay.

- Except shifts/rotates, **both operands must have the same int type** (`InvalidOperands`).
- `Add/Sub/Mul(mode)`: exact then mode.
- `Div(mode)`: quotient **rounds toward zero**; **b == 0 is `DivisionByZero` in every mode** (UB);
  then mode: Strict `MIN/-1` = Overflow; **Wrapping `MIN/-1 = MIN`; Saturating `MIN/-1 = MAX`**.
- `Rem(mode)`: q = trunc(a/b) (b==0 faults), q is checked against the mode (Strict `MIN % -1` = Overflow),
  then result `a - q*b` exactly. Hence **Wrapping and Saturating `MIN % -1 = 0`**; sign of result follows `a`.
- `Min(Strict)`, `Max(Strict)` only (other modes = `InvalidOperands`); signed/unsigned per type.
- `Minimum/Maximum` on ints = `InvalidOperands` (floats only).
- Bitwise ops on bit patterns; `BitNand = !(a & b)`.
- `Shl(mode)`, `Shr(mode)`: amount `n` (any int type, its mathematical value): `reduced = (low 8 bits of n's
  two's complement) & (width-1)` (= n mod width). **Strict: n must equal reduced, i.e. 0 <= n < width, else
  `ShiftOutOfRange`**; Wrapping: use `reduced`; Saturating/AnyNan = `InvalidOperands`. `Shl` result is the
  shifted bits wrapped (**Strict Shl does not check that bits are lost** — only the amount); `Shr` divides by
  2^n rounding down = **arithmetic shift for signed, logical for unsigned**.
- `RotateLeft/Right`: amount mod width (Wrapping reduction), any int type.
- `BitDeposit` = pdep, `BitExtract` = pext (mask = right operand's bits at the type's width), `CarrylessMul` =
  low `width` bits of the carry-less product.
- Comparisons `Eq..Ge` -> `Bool`, by mathematical value (signed compare for signed types). `ThreeWay` ->
  `i8` -1/0/1 (ints and pointers only).
- `Bool` operands: BitAnd/BitOr/BitXor/BitNand and comparisons (false < true).
- **Pointer operands: comparisons and ThreeWay by address only** (provenance ignored). No arithmetic.

Unary (`UnaryOp` tags: 0 Neg 1 Not 2 Abs(m) 3 LeadingZeros 4 TrailingZeros 5 CountOnes 6 SwapBytes
7 ReverseBits 8 IsNan 9 Canonical 10 Sqrt(m) 11 ToWhole(m, Rounding)):

- Int `Neg`: **exact** (Strict only): `-MIN` overflows; for **unsigned, Neg of any nonzero value overflows**.
- `Abs(mode)` only for signed ints; `abs(MIN)`: Strict Overflow, Wrapping MIN, Saturating MAX.
- `Not`: bitwise; on Bool logical not.
- `LeadingZeros`, `TrailingZeros` (= width for 0), `CountOnes`: result **in the same int type**.
- `SwapBytes`, `ReverseBits`: on the type's width.
- Float `Neg` flips the sign bit, `Abs(Strict)` clears it (even of NaN); `Canonical` re-rounds and turns any
  NaN into the canonical quiet NaN (`0x7fc00000` / `0x7ff8000000000000`); `Sqrt(mode)`; `ToWhole(mode, r)`
  with `Rounding` tags 0 TowardZero (trunc) 1 TowardNegative (floor) 2 TowardPositive (ceil) 3 TiesAway
  (C `round`) 4 TiesEven (`nearbyint`/`rint` in default mode); `IsNan` -> Bool.

Float binary (`float_binary`): formats must match; result is `maybe_nan` if either operand is.
- `Add/Sub/Mul/Div/Rem(mode)`; `Rem` = C `fmod` (`x % y` on f64).
- f32 arithmetic is done in f64 and rounded once to f32 (`floats.rt` header) — equal to native IEEE f32 for
  + - * / sqrt.
- `Min(mode)`: `if x.is_nan() || y < x { y } else { x }` (x NaN -> y; y NaN -> x; equal (incl. ±0) -> x).
  `Max(mode)`: `if x.is_nan() || x < y { y } else { x }`. These are **not** C `fmin`/`fmax` for ±0 and are
  not `minsd` (minsd returns the second operand when either is NaN) [inf from source].
- `Minimum/Maximum(mode)`: IEEE 754-2019 minimum/maximum: **NaN wins** (then Strict on a plain float =
  NanResult), and -0 < +0.
- `CopySign`: second operand must be a plain `float` of the same format; copies its sign bit.

### 6.2 Casts (`language/casts.rt`)

- `Cast` (exact, loses nothing): Bool->int 0/1; int->int must fit (`LossyCast`); int->float only if
  |n| <= 2^24 (f32) / 2^53 (f64) (`LossyCast`); float->int only if the float is an exact integer that fits,
  with no gaps, **and not -0.0** (`LossyCast`); float->float only if the value is unchanged.
- `TruncatingCast`: int->int keeps the low bits (wrap); Bool->int 0/1; **float->int truncates toward zero and
  the result must fit, NaN included -> `Fault::Overflow` (UB)**.
- `SaturatingCast`: int->int clamps; float->int truncates toward zero, clamps, **NaN -> 0** (Rust `as`).
- `RoundingCast(mode, from, to)`: int or float -> float, round-to-nearest-even **once** (`floats::nearest`:
  `u128 as f32` direct, not via f64); mode Strict or AnyNan (AnyNan into a `maybe_nan` target is invalid).
- `BitCast`: plain `float` <-> same-width unsigned int only (`f32`<->`u32`, `f64`<->`u64`); a `maybe_nan`
  cannot be bit-cast (it has no bits until `ChooseBits`).
- Float constant/`from_bits` of a `maybe_nan` forgets which NaN.

### 6.3 Bulk ops (`denotation/bulk.rt`) — `BulkOp` tags 0 CopyBytes, 1 CopyNonoverlapping, 2 FillBytes, 3 CompareBytes

Operands always `[pointer, second, size:usize]`; plain (non-atomic) accesses, alignment 1.
- `CopyBytes(dst, src, n)`: load all n bytes then store: **memmove semantics** (overlap OK), copies
  provenance and uninit bytes as they are.
- `CopyNonoverlapping`: same, but **overlap of the address ranges = `OverlappingCopy`** (UB): memcpy.
- `FillBytes(dst, byte:u8, n)`: memset (the target range must already be valid, checked first).
- `CompareBytes(a, b, n)` -> `i8` -1/0/1 lexicographic by unsigned bytes; **every byte must be initialized**.
  = sign of `memcmp` normalized to -1/0/1.
- Result local type: `()` for the first three, `i8` for CompareBytes.

---

## 7. Intrinsics (`denotation/intrinsics.rt`) — tag = index in `rattle/compiler/mir/src/operator.rt`

| tag | intrinsic | operands -> result [src] |
|---|---|---|
| 0 | `Wide(WideOp, pair Ty)` | `[a, b, extra..]` same int type -> `pair` struct (variant 0, 2 fields). WideOp tags: 0 `OverflowingAdd(a,b[,carry:bool])` -> (wrapped a+b+c, overflowed); 1 `OverflowingSub(a,b[,borrow:bool])` -> (wrapped a-b-c, overflowed); 2 `OverflowingMul(a,b)` -> (wrapped, overflowed); 3 `WideningMul(a,b[,c,d])` -> (low half **as the unsigned type**, high half as the type) of exact a*b+c+d; 4 `WideningCarrylessMul(a,b)` -> (low, high) |
| 1 | `FunnelShl(high, low, amount)` | high and low same type; amount Strict (`0 <= n < width` else ShiftOutOfRange); high half of (high:low) << n |
| 2 | `FunnelShr(high, low, amount)` | low half of (high:low) >> n |
| 3 | `Select(Ty)` | `(bool, a, b)` both of Ty -> a or b |
| 4 | `Repeat(Ty)` | `(v)`; Ty must be Array(elem, N) -> `[v; N]` |
| 5 | `BlackBox(Ty)` | identity |
| 6 | `Transmute(from, to)` | encode at `from`; **byte length must equal size_of(to)** (`WrongType`); decode at `to` (full validity checks; uninit padding read as an int faults) |
| 7 | `Prefetch` | `(ptr)` -> () no-op |
| 8 | `SpinLoop` | `()` -> () no-op (C: `_mm_pause()` / `YieldProcessor()`) |
| 9 | `Offset` | `(ptr, i64 bytes)` -> ptr + bytes **wrapping**, provenance kept (operand must be `Int(I64)`) |
| 10 | `Distance` | `(to, from)` -> `i64` (to.addr - from.addr wrapping); must be the same block (or equal addresses), else `DifferentBlocks` |
| 11 | `Addr` | `(ptr)` -> usize address (no exposure) |
| 12 | `WithAddr` | `(ptr, usize)` -> ptr with that address and ptr's provenance |
| 13 | `ExposeProvenance` | `(ptr)` -> usize, marks block exposed |
| 14 | `WithExposedProvenance` | `(usize)` -> ptr |
| 15 | `MapPages` | `(size:usize)` -> ptr: **new block, 4096-aligned, zero-filled**, or **null on failure** |
| 16 | `UnmapPages` | `(ptr, size)` -> (): only a `Pages` block; start must be page-aligned; size a multiple of 4096 **or reaching the block's end**; **partial unmaps allowed** (holes); unmapping the whole block frees it |
| 17 | `AtomicLoad(Ordering, Ty)` | `(ptr)` -> value |
| 18 | `AtomicStore(Ordering, Ty)` | `(ptr, v)` -> () |
| 19 | `Swap(Ordering, Ty)` | `(ptr, v)` -> old |
| 20 | `CompareExchange(Ordering, Ty)` | `(ptr, expected, new)` -> **old value only** (caller compares); compares the numbers (provenance ignored); writes only on equality; needs writable memory even when it fails |
| 21 | `Fetch(BinaryOp, Ordering, Ty)` | `(ptr, operand)` -> old. Only `Add/Sub(Wrapping)`, `Min/Max(Strict)`, `BitAnd/Or/Xor/Nand`; not on NonNull; on RawPointer the op applies to the address and keeps provenance |
| 22 | `Fence` | SeqCst fence |
| 23 | `Spawn` | `(entry fnptr, arg ptr, stack_size u64)` -> `bool` started; new thread runs `entry(arg) -> ()`; stack size ignored |
| 24 | `Wait` | `(ptr u32, expected u32[, timeout_ns u64])` -> (): if the word (atomically read) equals expected, sleep until woken, timed out, or **spuriously** |
| 25 | `Wake` | `(ptr[, count u32])` -> (): wake up to count (all if absent) sleepers on that address |
| 26 | `SystemCall(name)` | -> `i64` (see 8) |
| 27 | `RemapPages` | `(ptr, size, new_size)` -> ptr: maps a new block first (**null on failure, old untouched**), copies `size` bytes, unmaps the old, extra bytes uninit |

Atomics (`machine/atomics.rt`): type must be Bool/Int/RawPointer/NonNull with size <= 8; access must be
**aligned to its size**; `Ordering` tags 0 AcquireRelease ("every atomic read acquires, every write
releases"), 1 SeqCst. A weak-memory model is simulated (a load may return an older message). x86-64
`lock`-prefixed / `Interlocked*` ops are stronger, so they are a valid refinement [inf].

---

## 8. System calls and the allocator

`machine/platform.rt`, `machine/clock.rt` [src]. Operands are the MIR values; result `Int(I64)`; failures
are **negative Linux errno** (`error(n) = -n`: EINTR 4, EBADF 9, EFAULT 14, EINVAL 22).

| name | operands | interpreter behaviour |
|---|---|---|
| `read` | `(fd, buf, size)` | only fd 0 (stdin buffer), else -EBADF; whole buffer counts as written |
| `write` | `(fd, buf, size)` | fd 1 -> stdout, fd 2 -> stderr, else -EBADF; uninit bytes sent as arbitrary bytes; returns count |
| `report` | `(text, size)` | write to stderr |
| `clock_gettime` | `(clock <= 7, timespec*)` | simulated time; CLOCK_REALTIME(0)/REALTIME_COARSE(5) add 2^30 s; writes 16 bytes {sec u64, nsec u64}; returns 0 |
| `nanosleep` | `(req*, rem*)` | req null -> -EFAULT; sec > i64::MAX or nsec >= 1e9 -> -EINVAL; else sleeps |
| `exit_group` | `(status)` | ends the run `Exited(status % 256)` |
| any other name in `runtime::system_call_names()` | | ends the run `LacksSystemCall` (e.g. `openat`) |
| a name not in that list | | `Fault::InvalidSystemCall` |

Wrong arity for the six simulated calls = `InvalidSystemCall`. std's `#[system_call]` list
(`rattle/library/std/src/intrinsics.rt`) is much larger (~300 names seen in std.mir: openat, close, fstat,
lseek, mkdirat, unlinkat, renameat2, getrandom, ...) — the Win32 mapping must return Linux-style values
(`>= 0` or `-errno`) because std interprets them that way [inf].

**Allocator** [src+run]: the interpreter has **no allocator**. The heap is Rattle library code (`heap`,
`global`, `alloc` crates) built on `MapPages` / `UnmapPages` / `RemapPages` (heap.mir uses all three; e.g.
`heap::local::free_empty_pages` unmaps). `global::extern-allocate`, `extern-allocate_zeroed`,
`extern-deallocate` are ordinary MIR functions. So M2 needs only the page intrinsics on Win32 [inf]:
- MapPages: `VirtualAlloc(NULL, size, MEM_RESERVE|MEM_COMMIT, PAGE_READWRITE)` (zeroed, 64 KiB-aligned >= 4096),
  return NULL on failure. Size 0 must still give a distinct non-null pointer (block of no bytes) [inf].
- UnmapPages: must support **partial** unmaps at page granularity -> `VirtualFree(p, n, MEM_DECOMMIT)` for a
  sub-range and `MEM_RELEASE` (size 0, base address) only once the whole reservation is gone; the runtime must
  track reservations [inf].
- RemapPages: map new, `memcpy(min(size,new_size))`, unmap old; NULL on failure leaving the old mapping.

---

## 9. Statics and constants

- `place_static` (`machine/statics.rt`): one Static block per static, size/align from layout (fault
  `NoLayout`). `initialize_static`: compute the value of the `initial: Constant` tree, encode, store; if
  `!item.writable` make the block read-only (stores = `ReadOnly` UB).
- `Constant` tags (`mirdump.py` agrees): 0 `Scalar(Ty, u128)` (as operand constants), 1 `Aggregate(Ty,
  variant, Constants)` (via `construct`), 2 `Function(ItemId, List<TermIndex>)` (function pointer), 3
  `Table(TermIndex)` (vtable pointer), 4 `Static(ItemId, offset u64)` (pointer into a static + offset, no
  wrap), 5 `Repeat(Ty, length, element)` (`[elem; len]`, Ty must be an array of that length).
  Within one static, the same function/table symbol gets the same address.
- Padding inside static initial values is **uninit** (a C backend zero-fills; reading it is UB anyway).
- Constants computed at compile time (`Program::compute`) differ (lazy, read-only statics; `PointerAsNumber`
  if an address is read as a number) but those results already arrive in MIR as `Constant` trees.

---

## 10. Vectors (summary only)

`Statement::Vector` / `VectorOp` (tags: 0 EachLane(Rvalue) 1 AllOnesIf 2 LaneIndices 3 Select 4 Fold
5 GetLane 6 SetLane 7 Shuffle 8 ShuffleBy 9 Swizzle 10 ToBools 11 ToBitmask 12 FromArray 13 ToArray
14 Reinterpret 15 MaskedLoad 16 Gather 17 MaskedStore 18 Scatter 19 Sha256Rounds 20 Sha256Schedule;
`Mask` tags 0 TrueLanes 1 TopBits 2 SetBits 3 FirstLanes). `EachLane` evaluates a scalar rvalue per lane
(only Operand/Unary/Binary/MulAdd/casts/ChooseBits and the pointer/funnel intrinsics are allowed in a
lane). `denotation/vectors.rt` — not needed for the M2 tests, but **575 core functions and 5 std functions
contain Vector statements** (see 12).

---

## 11. What a C backend can get subtly wrong (checklist)

1. **`Exit` to a `Loop` = continue (restart the loop), `Exit` to a `Block` = break past the block.** Count
   only Block/Loop scopes for the depth. Falling off a Loop body repeats it.
2. Never use C `break` for Exit: a C `switch` (used for MIR Switch) would capture it. Use labels + `goto`
   for both (`goto loop_head_N` / `goto block_end_N`).
3. `WithStorage` storage must be released on every exit path (Exit through it, Return); with a bump stack,
   restore the saved pointer at every jump target that leaves it, or allocate WithStorage memory in the C
   frame (`alignas` char array) so leaving is free [inf].
4. Switch compares the **unsigned bit pattern** at the type's width; keys are u128. For i8 `-1` the key is
   255. 128-bit switch operands need a 128-bit compare.
5. Constants are zero-extended bit patterns; sign-extend when materializing a signed C value.
6. Integer `Strict` overflow is UB in MIR but the compiler already emits explicit checks before (see the
   `Not`/`Gt`/`Call panic` sequences in struct_enum.mir); compute in **unsigned** C arithmetic to avoid C
   signed-overflow UB in the backend itself.
7. **x86 `idiv` traps on `MIN / -1` and `MIN % -1`**: Wrapping Div must give MIN, Wrapping/Saturating Rem
   must give 0, Saturating Div gives MAX. Division by zero is UB in MIR (compiler checks first).
8. C shifts by >= width are UB; Wrapping shift/rotate amount is `n mod width` (from any int type, signed
   amount uses two's complement low bits). Signed Shr must be arithmetic (MSVC `>>` on signed is arithmetic,
   but do it explicitly).
9. Unsigned `Neg` is only valid for 0 (Strict); `Neg` has no Wrapping form — wrapping negation comes as
   `Sub(Wrapping, 0, x)`.
10. `LeadingZeros`/`TrailingZeros` of 0 = width (MSVC `_BitScanReverse` is undefined for 0; `__lzcnt64`
    needs LZCNT). Result type = operand type.
11. Float->int: `SaturatingCast` must clamp and map NaN to 0 (C casts are UB out of range; `cvttsd2si`
    gives 0x8000...). `TruncatingCast` out of range is UB (any result OK).
12. `RoundingCast` from u64/i128/u128 to f32/f64 must round once to nearest-even; verify MSVC's
    `(float)uint64_t` (double rounding risk) or use a helper [inf].
13. `MulAdd` must be fused: call `fma`/`fmaf`; compile without `/fp:fast` (contraction would change plain
    `a*b+c` results, which MIR rounds twice).
14. Float `Min`/`Max` (MIR definition above) differ from `fmin`/`fmax`/`minsd` on NaN and ±0; implement
    literally. `Minimum`/`Maximum` propagate NaN, -0 < +0.
15. `Canonical` must produce the canonical quiet NaN; `Neg`/`Abs`/`CopySign` are pure sign-bit ops (NaN
    payload preserved).
16. `VariantAt` and `VariantOf` return the **variant index** (u32), not the stored discriminant: decode
    niches/tag values with the layout's `variant_of_tag`. `Field` projections never check the variant.
17. `Construct` builds a value; the **tag bytes are written only when the value is stored** (encode). In a
    C struct-as-bytes representation, Construct must write the tag (and niche) itself.
18. `Extract`/`VariantOf` take only `Copy(local)` operands.
19. Thread locals are **zero-initialized** per thread (no initializer). Main returning ends the process
    without TLS destructors.
20. `MapPages` memory is zeroed; `WithStorage` and statics' padding are uninit (no guarantee to rely on).
21. `CompareExchange` returns the old value only; `Fetch` returns the old value.
22. `Wait` may wake spuriously: a WaitOnAddress mapping is valid. Timeout operand is nanoseconds (u64).
23. System calls return `-errno` (Linux numbering) on failure, as `i64`.
24. `main` returns `u8`; the native exit code is that byte (`Returned(bits)`), or `exit_group`'s status % 256.
25. Static `input_bounds` (ItemId 2001) must be defined by the runtime (argv/envp words); 2000/2002 are
    Linux's stack data.
26. Calls check `result == expected` with the **destination local's type**; argument values are checked
    against parameter types after generic instantiation — a C backend must use the same monomorphized
    types for caller and callee.
27. Pointers compare by address only; `Offset`/`Further` wrap; `Field` offset must not wrap.
28. Accesses of 0 bytes need only alignment (dangling aligned pointers are OK for ZST loads/stores):
    don't dereference for size-0 types.

---

## 12. Cross-check of `tools/mirdump.py` and `tools/mir2c.py` against upstream

Tag tables in `mirdump.py` match `rattle/compiler/mir/src/{body,rvalue,operator,ty}.rt` for Statement,
Rvalue (incl. cast order 4 Cast, 5 Truncating, 6 Saturating, 7 BitCast, 8 RoundingCast), Operand,
Projection, GenericArg, FunctionRef, UnaryOp, BinaryOp, Mode, WideOp, Ordering, Intrinsic (26 SystemCall,
27 RemapPages), Ty (0 Unit 1 Bool 2 Usize 3 Isize 4 RawPointer 5 NonNull 6 Int 7 Float 8 MaybeNan 9 Term),
Term (0..10). AbortKind and BulkOp are read as raw bytes (orders listed above).

Gaps / bugs found:
- **mirdump: `Statement::Vector` (tag 2) is unsupported** -> "decode error vector unsupported" for **575
  functions of core.mir and 5 of std.mir** (from the rebuilt library MIR). Needs VectorOp/Mask decoding
  (tags in section 10) at least to skip, if any reachable body contains one.
- **mir2c `Exit` bug** (`mir2c.py` lines ~291-303): when the target is a `loop` it emits `break;` (n == 0)
  or `goto blk_..` placed **after** the loop (n > 0). Upstream semantics: Exit to a Loop **restarts** it.
  Fix: emit a label at the loop head and `goto` it; for blocks keep `goto blk_end`. Also `break;` inside a C
  `switch` arm would only leave the switch.
- **mir2c Binary mode**: `rt_binary(..., 1 if mode == 'Wrapping' else 0, ...)` treats `Saturating` as
  Strict; Saturating must clamp. Shift/rotate amounts may be of another int type than the left operand.
- **mir2c WithStorage**: `rt_with_storage_end(save)` is emitted only on fall-through; Exit/Return out of
  the body skip it (upstream frees the storage on every exit).
- mir2c Switch prints keys with `%d` and switches on `rt_get_bits` (u64); 128-bit keys/operands need care.
- mir2c `Abort`/`Unreachable` both `rt_panic`; upstream distinguishes `Aborted(kind)` from UB — fine for
  a backend, but keep the AbortKind for the exit status if tests compare it [inf].
