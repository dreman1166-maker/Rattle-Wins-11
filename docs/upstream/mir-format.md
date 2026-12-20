# Rattle MIR: data model and binary format (upstream 3237c149)

Sources were read with `git -C E:\agent-sandbox\rattle-src show HEAD:<path>`. Paths below are repo-relative.
**[V]** means I checked it in source. **[E]** means I also checked it against the real files in
`E:\agent-sandbox\rattle-win\tools\*.rtb` / `hello.mir`, using a read-only Python scan. **[I]** means it is an inference.

Main sources:
- `rattle/compiler/mir/src/{lib,ty,item,body,rvalue,operator,constant,derive,pack,list,raw,bytes,packed,stored,pending,generics}.rt`
- `rattle/compiler/encoding/src/{lib,encoder,compact,compact/wide,file,checksum,shared}.rt`
- `rattle/compiler/cli/header/src/lib.rt`, `rattle/compiler/cli/src/{header,disk,exports,steps,mir_file}.rt`
- `rattle/compiler/backend/codegen/src/unit.rt`
- `rattle/compiler/backend/bodies/src/{bodies,stored,summary,foreign,directory}.rt`
- `rattle/compiler/lower/src/emitter/{calls,operators}.rt`, `rattle/compiler/lower/src/context.rt`

---

## 1. There are two encodings. Do not mix them up.

| Layer | Used for | u32 | Lengths | ItemId | Option/bool |
|---|---|---|---|---|---|
| **Outer, the `encoding` crate** (`Encode` trait) | files: headers, Unit, Bodies, Summary, Named, ... | **4 bytes, raw LE** | `write_list`/`write_str`: **compact** u32. `write_bytes`: **u32 LE (4 bytes)** + bytes | u64 LE (8 bytes) | Option: u8 0/1 + value. bool: u8 0/1 |
| **Inner, the MIR `Pack` trait** | the bytes of a `PackedFunction` / `PackedDeclaration` | **compact** | lists: see §2.2 | u64 LE (8 bytes) | Option: u8 0/1 + value. bool: u8 (nonzero = true) |

### 1.1 Outer compact u32 (`encoding/src/compact.rt`) [V]
If `n < 255`, it is the one byte `n`. Otherwise it is `0xFF` followed by the u32 LE (4 bytes). **The decoder refuses the long form when the value is < 255.**
`compact/wide.rt` defines the same for u64 (`0xFF` + u64 LE). Nothing below uses it.

Outer primitives (`encoder.rt`, `lib.rt`) [V]:
- `u8`: 1 byte. `u32`: 4 bytes LE. `u64`: 8 bytes LE. `bool`: u8, where a value other than 0 or 1 is an error.
- `Name` / `&str`: `write_str` gives a compact length, then UTF-8 bytes ("short bytes").
- `write_bytes(b)` (used by `PackedFunction`, `PackedDeclaration`, `SharedBytes`, `StoredFunction`): **u32 LE length (4 bytes)**, then the bytes.
- `write_long_bytes`: u64 LE length, then the bytes.
- `write_list(xs)` / `Vec<T>` / `IdVec<K,V>`: compact count, then each item.
- `(A, B)`: A then B. `Option<T>`: u8 tag (0 = None, 1 = Some) and then T.
- `CompilationConfig`: `max_type_depth` as a u32 LE.
- `ItemId`: `to_bits()` as a u64 LE. `ItemId` is `struct { hash: u64 }`, an FNV-based hash (`base/src/item.rt`).

### 1.2 Whole-value framing (`encoding/src/file.rt`) [V][E]
`encoding::to_bytes(v)` gives the payload of `v`, then an **8-byte checksum** of that payload (`checksum.rt`: four u64 lanes over 32-byte blocks, `mix(s,w) = rotl(s ^ w*0xd6b14c937e25a8f7, 29) * 0x8f3ad52c69e41b7d`, starting state `0x8f3ad52c69e41b7d`, then mixed with the length and the four lanes; stored as u64 LE). A reader can skip it.

---

## 2. Inner MIR `Pack` encoding

### 2.1 Primitives (`mir/src/pack.rt`) [V]
- **compact u32**: `n < 255` is the byte `n`. Otherwise it is `0xFF` + u32 LE. The long form is not checked for canonicity. Every `u32`, `Local` and `TermIndex` field uses this.
- **u64**: 8 bytes LE, always fixed. This covers `Operand::Constant` bits, `Term::Const`, `FixedArray` length, `Repr.align`, `Static` offset and `Repeat` count.
- **ItemId**: u64 LE, 8 bytes.
- **u128**: a tag byte comes first. `0` → compact u32. `1` → u64 LE. `2` → low u64 LE, then high u64 LE. The writer picks the smallest. The reader treats any tag other than 1 or 2 as 0.
- **i64**: a `bool` byte (is_negative), then a u64 LE `distance`. The value is `-1 - distance` if negative, else `distance`. The checker requires `distance <= i64::MAX`.
- **bool**: 1 byte. **Option<T>**: byte 0 = None, byte 1 = Some, then T. **(A,B)**: A then B.
- **SystemCall**: `write_counted`, which is a **u32 LE length (4 bytes)** and then the ASCII name.

### 2.2 Lists, bodies and constants (`list.rt`, `raw.rt`) [V]
Every `List<T>`, `Body` (a list of `Statement`), `Constants` (a list of `Constant`) and `Repeated` is written the same way:
```
if count == 0 and no bytes:  0x00                         (one byte)
else:                        compact(count + 1)  u32LE(byte_len)  <elements' bytes>
```
- `count + 1` is a compact u32. The byte length is a **fixed 4-byte LE** u32.
- **Byte-string constants**: a `Constants` with **count 0 but non-empty bytes**, written as first value `1` + length + bytes, stands for one `Constant::Scalar(Int(U8), b)` per byte (`Constants::from_bytes`, `constant.rt`). Only `Constants` uses this form.
- `Repeated` (the element of `Constant::Repeat`) is a list of exactly 1 `Constant`. The checker refuses any other count.
- The checker (`RawList::check_all`) reads exactly `count` elements and **does not require the byte range to be used up**. The iterator for `Constants` also says "Any bytes after the last element aren't part of the list". The writers never leave extra bytes, so a strict reader works in practice, but an exact one should allow trailing bytes. [V]

### 2.3 Enums (`derive.rt`) [V]
`#[derive(Pack)]` writes an enum as **one tag byte, numbered from 0 in declaration order**, then the fields in order. A struct is its fields in order. The macro allows at most 40 variants and 5 fields.

---

## 3. MIR types, with tags and field order

`Local = u32` numbers the parameters first, then the variables. `TermIndex = u32` numbers the generic parameters first, then `generics.terms`. Both are compact.

### 3.1 `IntTy` (`ty.rt`), one byte
0 U8, 1 U16, 2 U32, 3 U64, 4 U128, 5 I8, 6 I16, 7 I32, 8 I64, 9 I128

### 3.2 `Format`, one byte
0 Binary32 (f32), 1 Binary64 (f64)

### 3.3 `Ty`
| tag | variant | fields |
|---|---|---|
| 0 | Unit | |
| 1 | Bool | |
| 2 | Usize | |
| 3 | Isize | |
| 4 | RawPointer | |
| 5 | NonNull | |
| 6 | Int | IntTy |
| 7 | Float | Format |
| 8 | MaybeNan | Format |
| 9 | Term | TermIndex (compact) |

A struct, enum, array or other compound type is always `Ty::Term(i)`, an index into the function's or declaration's term table.

### 3.4 `Term` (an entry of `Generics.terms`)
| tag | variant | fields |
|---|---|---|
| 0 | Type | Ty |
| 1 | FixedArray | Ty, u64 length |
| 2 | FixedSimd | Ty lane, u32 count (compact) |
| 3 | MaybeUninit | Ty |
| 4 | Named | ItemId (u64, a TypeDefinition), List\<TermIndex\> |
| 5 | Const | u64 |
| 6 | Array | TermIndex element, TermIndex length |
| 7 | Simd | TermIndex lane, TermIndex count |
| 8 | Impl | ItemId (u64, an Impl declaration), List\<TermIndex\> (a witness or table) |
| 9 | Part | TermIndex witness, u32 index (an associated type or supertrait) |
| 10 | Apply | TermIndex witness, List\<TermIndex\> |

`generics::constant_of(generics, t)` gives `Some(n)` only when `t >= parameter_count` and `terms[t - parameter_count]` is `Const(n)`.

### 3.5 `Generics` (struct)
`parameter_count: u32 (compact)`, then `terms: List<Term>`.

### 3.6 `Operand`
| tag | variant | fields |
|---|---|---|
| 0 | Copy | Local |
| 1 | Constant | Ty, u64 bits (two's complement, or the float's bit pattern) |
| 2 | WideConstant | Ty, u128 |

### 3.7 `Projection`
0 Field(u32 variant, u32 field) · 1 Element(Operand) · 2 Further(Operand) (the same type, this many further on) · 3 Unaligned

### 3.8 `Place` (struct)
`pointer: Operand`, `ty: Ty` (what the pointer points to), `projections: List<Projection>`, applied in order.

### 3.9 `GenericArg`
0 Known(TermIndex) · 1 FromTable(Operand) · 2 TablePart(Operand, u32)

### 3.10 `FunctionRef` (the call targets)
| tag | variant | fields | meaning |
|---|---|---|---|
| 0 | Function | ItemId, List\<GenericArg\> | direct call of a MIR function (or a foreign one, §7.4) |
| 1 | Method | GenericArg witness, ItemId trait, u32 method index, List\<GenericArg\> | call through a trait table (witness) |
| 2 | Indirect | Operand | call through a Rattle function pointer |
| 3 | IndirectC | Operand | call through a C-ABI function pointer |

### 3.11 Operators (`operator.rt`)
- `Mode`, 1 byte: 0 Strict, 1 Wrapping, 2 Saturating, 3 AnyNan
- `Rounding`, 1 byte: 0 TowardZero, 1 TowardNegative, 2 TowardPositive, 3 TiesAway, 4 TiesEven
- `UnaryOp`: 0 Neg, 1 Not, 2 Abs(Mode), 3 LeadingZeros, 4 TrailingZeros, 5 CountOnes, 6 SwapBytes, 7 ReverseBits, 8 IsNan, 9 Canonical, 10 Sqrt(Mode), 11 ToWhole(Mode, Rounding)
- `BinaryOp`: 0 Add(Mode), 1 Sub(Mode), 2 Mul(Mode), 3 Div(Mode), 4 Rem(Mode), 5 Min(Mode), 6 Max(Mode), 7 Minimum(Mode), 8 Maximum(Mode), 9 CopySign, 10 BitAnd, 11 BitOr, 12 BitXor, 13 BitNand, 14 Shl(Mode), 15 Shr(Mode), 16 RotateLeft, 17 RotateRight, 18 BitDeposit, 19 BitExtract, 20 CarrylessMul, 21 Eq, 22 Ne, 23 Lt, 24 Le, 25 Gt, 26 Ge, 27 ThreeWay
- `WideOp`, 1 byte: 0 OverflowingAdd, 1 OverflowingSub, 2 OverflowingMul, 3 WideningMul, 4 WideningCarrylessMul
- `BulkOp`, 1 byte: 0 CopyBytes, 1 CopyNonoverlapping, 2 FillBytes, 3 CompareBytes
- `Ordering`, 1 byte: 0 AcquireRelease, 1 SeqCst

### 3.12 `Intrinsic`, including system calls
| tag | variant | fields |
|---|---|---|
| 0 | Wide | WideOp, Ty (a struct of two fields: the result and the flag/high half) |
| 1 | FunnelShl | |
| 2 | FunnelShr | |
| 3 | Select | Ty |
| 4 | Repeat | Ty |
| 5 | BlackBox | Ty |
| 6 | Transmute | Ty from, Ty to |
| 7 | Prefetch | |
| 8 | SpinLoop | |
| 9 | Offset | |
| 10 | Distance | |
| 11 | Addr | |
| 12 | WithAddr | |
| 13 | ExposeProvenance | |
| 14 | WithExposedProvenance | |
| 15 | MapPages | |
| 16 | UnmapPages | |
| 17 | AtomicLoad | Ordering, Ty |
| 18 | AtomicStore | Ordering, Ty |
| 19 | Swap | Ordering, Ty |
| 20 | CompareExchange | Ordering, Ty |
| 21 | Fetch | BinaryOp, Ordering, Ty |
| 22 | Fence | |
| 23 | Spawn | |
| 24 | Wait | |
| 25 | Wake | |
| **26** | **SystemCall** | **u32 LE length + ASCII name** (`write_counted`) |
| 27 | RemapPages | |

### 3.13 `Rvalue`
| tag | variant | fields |
|---|---|---|
| 0 | Operand | Operand |
| 1 | Unary | UnaryOp, Ty, Operand |
| 2 | Binary | BinaryOp, Ty, Operand, Operand |
| 3 | MulAdd | Mode, Ty, Operand ×3 |
| 4 | Cast | Ty from, Ty to, Operand |
| 5 | TruncatingCast | Ty, Ty, Operand |
| 6 | SaturatingCast | Ty, Ty, Operand |
| 7 | BitCast | Ty, Ty, Operand |
| 8 | RoundingCast | Mode, Ty, Ty, Operand |
| 9 | ChooseBits | Format, Operand |
| 10 | Construct | Ty, u32 variant, List\<Operand\> fields |
| 11 | Extract | Operand, u32 variant, u32 field |
| 12 | VariantOf | Operand |
| 13 | Load | Place |
| 14 | AddressOf | Place |
| 15 | VariantAt | Place |
| 16 | SizeOf | Ty |
| 17 | AlignOf | Ty |
| 18 | SizeFrom | GenericArg |
| 19 | AlignFrom | GenericArg |
| 20 | ConstValue | TermIndex |
| 21 | IsSame | GenericArg, GenericArg |
| 22 | FunctionPointer | FunctionRef |
| 23 | CFunctionPointer | ItemId |
| 24 | TablePointer | TermIndex |
| 25 | StaticPointer | ItemId |
| 26 | ThreadLocalPointer | ItemId |
| 27 | Intrinsic | Intrinsic, List\<Operand\> |

### 3.14 `Mask` and `VectorOp` (SIMD)
`Mask`: 0 TrueLanes(Operand), 1 TopBits(Operand), 2 SetBits(Operand), 3 FirstLanes(Operand)

| tag | VectorOp | fields |
|---|---|---|
| 0 | EachLane | Rvalue |
| 1 | AllOnesIf | Rvalue |
| 2 | LaneIndices | |
| 3 | Select | Mask, Operand, Operand |
| 4 | Fold | BinaryOp, Operand scalar, Operand vector |
| 5 | GetLane | Operand vec, Operand index |
| 6 | SetLane | Operand vec, Operand index, Operand value |
| 7 | Shuffle | Operand, Operand, List\<u32\> |
| 8 | ShuffleBy | Operand ×3 |
| 9 | Swizzle | Option\<u32\>, Operand table, Operand indices |
| 10 | ToBools | Mask |
| 11 | ToBitmask | Operand |
| 12 | FromArray | Operand |
| 13 | ToArray | Operand |
| 14 | Reinterpret | Operand |
| 15 | MaskedLoad | Mask, Operand ptr, Operand fallback |
| 16 | Gather | Mask, Operand, Operand |
| 17 | MaskedStore | Mask, Operand ptr, Operand vec |
| 18 | Scatter | Mask, Operand, Operand |
| 19 | Sha256Rounds | Operand state, Operand words |
| 20 | Sha256Schedule | Operand |

`Option<u32>` here is a byte 0/1, then a compact u32.

### 3.15 `AbortKind`, one byte
0 UserAbort, 1 StackOverflow, 2 HeapOverflow, 3 TypeOverflow, 4 TableOverflow

### 3.16 `Statement` (`body.rt`; the tag constants are spelled out there: WITH_STORAGE=6 … LOOP=11)
| tag | variant | fields |
|---|---|---|
| 0 | Assign | Local, Rvalue |
| 1 | Store | Place, Operand |
| 2 | Vector | Local, VectorOp |
| 3 | Bulk | Local, BulkOp, List\<Operand\> |
| 4 | Call | Local result, FunctionRef, List\<Operand\> args |
| 5 | ReadConstant | Local, GenericArg witness, ItemId trait, u32 index |
| 6 | WithStorage | Local (gets a pointer to fresh stack memory), Ty, Body |
| 7 | WithWitness | Operand table, ItemId trait, List\<Term\> extra terms, List\<Ty\> extra variables, Body |
| 8 | Cond | Operand, Body then, Body else |
| 9 | Switch | Operand, List\<Arm\>, Body otherwise |
| 10 | Block | Body |
| 11 | Loop | Body |
| 12 | Exit | u32 depth (0 = innermost; ends a Block or restarts a Loop) |
| 13 | Return | Operand |
| 14 | Label | u32 (a coroutine resume point) |
| 15 | Abort | AbortKind |
| 16 | Unreachable | |

`Arm` (struct): `keys: List<u128>`, `body: Body`. Switch takes the first arm whose keys contain the integer's bits, and otherwise the last body.
`Body`: a list of Statements (§2.2). The control flow is structured: nested bodies, with no basic blocks.

### 3.17 `Entry` and `Function` (`item.rt`)
`Entry`: 0 Start. 1 Resume(Place tag_place, Local tag_local, u32 label_count), for a **coroutine**: it loads its tag from the place into the local and jumps to `Label(tag)`. Labels count from 0, and none sits inside a `WithStorage`.

`Function` (struct), in this order:
1. `generics: Generics` (parameter_count, terms)
2. `parameters: List<Ty>`
3. `result: Ty`
4. `variables: List<Ty>` (Locals continue after the parameters)
5. `entry: Entry`
6. `body: Body`

### 3.18 Declarations (`item.rt`)
`Declaration`: 0 Type(TypeDefinition), 1 Impl(Impl), 2 ThreadLocal(ThreadLocal), 3 Static(Static)

- `TypeDefinition`: `generics: Generics`, `variants: List<List<Ty>>` (a struct has one variant), `repr: Repr`, `hides_niche: bool`
- `Repr`: `orders: List<List<u32>>`, `discriminants: List<i64>`, `tag: Option<IntTy>`, `align: u64`, `valid: Option<(u64,u64)>`. When a list leaves out a variant, that variant gets the default. `Repr::default()` is empty, empty, None, align 1, None.
- `Impl`: `trait_id: ItemId`, `generics: Generics`, `parts: List<TermIndex>`, `constants: List<ImplConstant>`, `methods: List<Method>`
- `ImplConstant`: 0 InStatic(ItemId) · 1 Forwarded(TermIndex witness, ItemId trait, u32 index) · 2 ConstParameter(TermIndex)
- `Method`: `function: ItemId`, `arguments: List<TermIndex>` (the first generic arguments; the call supplies the rest)
- `ThreadLocal`: `terms: List<Term>`, `ty: Ty`
- `Static`: `id: ItemId`, `terms: List<Term>`, `ty: Ty`, `initial: Constant`, `writable: bool`

A real Impl declaration from std.rtb, decoded by hand [E]: `01 | 1c0a3d04c5bc6fbb | 00 | 03 14000000 (04 <id> 00)(08 <id> 00) | 02 01000000 00 | 00 | 03 18000000 <Method><Method>`.

### 3.19 `Constant` (the initial value of a static; `constant.rt`)
| tag | variant | fields |
|---|---|---|
| 0 | Scalar | Ty, u128 |
| 1 | Aggregate | Ty, u32 variant, Constants (a list; may be a byte string, §2.2) |
| 2 | Function | ItemId, List\<TermIndex\> |
| 3 | Table | TermIndex |
| 4 | Static | ItemId, u64 offset (a pointer into a static) |
| 5 | Repeat | Ty, u64 count, Repeated (a list of exactly 1) |

---

## 4. Item containers (outer encoding)

- `PackedFunction` / `PackedDeclaration` (`mir/src/packed.rt`): `write_bytes`, so **u32 LE length**, then the Pack bytes of one `Function` / `Declaration`. `StoredFunction`/`StoredDeclaration` (`stored.rt`) write the same bytes and check them lazily when loaded.
- `Named<T>` (`codegen/src/unit.rt`): `id: u64 LE`, `name: Name (compact len + utf8)`, `item: T`.
- `Unit`: `write_list(functions: Named<PackedFunction>)`, then `write_list(declarations: Named<PackedDeclaration>)`.
- `Foreign` (`backend/bodies/src/foreign.rt`): `write_list(names: Name)`.

---

## 5. File layouts

### 5.1 Header (`cli/header/src/lib.rt`, `cli/src/header.rt`) [V][E]
```
"rattle " <compiler hash, ASCII> " " <kind> "\n"     e.g. "rattle 178810e5606b0129 mir\n"
u64 LE versions_len, then versions_len bytes (link_versions::Versions, opaque here; Versions::none() is 10 bytes)
```
The kinds are `interface` (.rti), `codegen-interface` (.rtc), `mir`, `bodies` (.rtb and .rtg), `object` (.rto, .rts), and `proof`.

### 5.2 `.mir` from `rattle mir` (`cli/src/steps.rt::mir`, `finish` → `disk::write_with_limits`) [V][E]
```
header(kind="mir", Versions::none())
encoding::to_bytes(CompilationConfig)  = u32 LE max_type_depth (e.g. 0x80 = 128) + 8-byte checksum
encoding::to_bytes((Unit, Foreign))   = Unit.functions list, Unit.declarations list, Foreign names list, then an 8-byte checksum
```
I checked this against `hello.mir`: the payload ends at byte 1827 of 1835, and the last 8 bytes are the checksum.
The other "whole program" format, `cli/src/mir_file.rt` (`MirFile = ((CompilationConfig, ItemId main), (IdVec<(),Unit>, Rope hints))`, read by `verified compile`), is **not** what `rattle mir` writes.

### 5.3 `.rtb` / `.rtg` (bodies) (`cli/src/exports.rt::write`, `bodies/src/directory.rt::to_parts`) [V][E]
```
header(kind="bodies", versions)
encoding::to_bytes(CompilationConfig)       u32 + 8-byte checksum
Bodies payload, then an 8-byte checksum   (encoding::with_checksum(to_payload(bodies)))
directory pages + encoded Parts            (empty when there is no directory)
footer, 24 bytes = to_bytes::<u32>(dir_len) ‖ to_bytes::<u32>(dir_len+pages_len)   (each u32 + checksum)
```
In all the shipped `tools\*.rtb` copies the footer is `00000000 36a1c79f6cd82418` twice, so the directory is empty and there are exactly 32 bytes after the Bodies payload [E]. The `.rtg` is the export (`Bodies::export`, which keeps only what the roots reach through generic-visible bodies and sorts by name) and can carry a directory. `.rtb` is the crate's own bodies, which `build/jobs.rt::read_own` reads [V].

`Bodies` payload (`bodies/src/bodies.rt`, the same as `StoredBodies` in `stored.rt`):
```
write_list(functions: Defined)
write_list(declarations: Declared)
write_list(roots: ItemId u64)          items a dependent can name
write_list(foreign: Name)              foreign fns declared: ids but no MIR
write_list(linked: Defined)            headers of fns declared here, defined by a later crate
```
- `Defined`: `id u64`, `name Name`, `header: Option<PackedFunction>` (the signature with an empty body; None for closures), `source: Option<Source>` (None = private body)
- `Source`: `function: PackedFunction` (the **full MIR**), `summary: Summary`
- `Summary`: `hint: Hint` (3 bools: is_inline, is_insistent, is_cold), `size: Option<u32>` (**u32 LE**, raw), `loop_depth: u32 LE`, `references: PackedFunction`
  - `references` is a fake Function: the original generics, no params, Unit result, Start, and a body that holds only the item-naming statements. In `Call(L, callee, [])` and `Assign(L, FunctionPointer|CFunctionPointer|TablePointer|StaticPointer|ThreadLocalPointer)`, **L is the loop depth, not a local**. A `WithWitness` appears with an empty body.
- `Declared`: `id u64`, `name Name`, `declaration: PackedDeclaration`

What the scan found in the copies [E] (functions/decls/roots/foreign/linked): core 10149/5044/21045/0/0; std 7328/4874/13953/0/0; alloc 500/278/1020/0/0; heap 336/36/39/0/0; os 53/9/36/0/0; global 0/2/13/0/**4 linked**; access 0/0/18/0/0. Every function in these `.rtb` files has a `source`. 123 std and 32 core functions have no header.

---

## 6. How the existing tools compare with upstream

`tools\mirdump.py` and `tools\bodiesdump.py`. A read-only scan over all 18,366 library bodies found **17,786 decoded and 580 failed**. Every failure is the unsupported `Statement::Vector`. All declarations decode, though Impl only partly.

**Wrong or missing**
1. **`Statement` tag 2, Vector, is missing** (`raise 'vector unsupported'`). VectorOp (21 variants) and Mask (4) need adding, per §3.14. The affected functions: core::simd::* (557), **core::slice::ascii (10), std::collections::hash_table (5)**, core::cmp::scalars (4), core::slice::words (3), core::str::chars (1). hash_table, ascii and cmp are likely to be reachable from ordinary programs, so M2 needs Vector, or at least a scalar fallback for those ops.
2. **The `Impl` declaration is not parsed** past `parts`: it leaves the placeholders `'consts?'`/`'methods?'`. Upstream continues with `constants: List<ImplConstant>` (tags 0 InStatic u64; 1 Forwarded cu32,u64,cu32; 2 ConstParameter cu32), then `methods: List<Method{u64, List<cu32>}>`. **Trait-table (`FunctionRef::Method`, `TablePointer`, `WithWitness`) lowering needs these.**
3. **Misnamed field**: in `parse_mir`/`parse_bodies`, the 8 bytes after `depth` (`lim_sum`) are the **checksum of the limits chunk**, not data. The parse is still correct. Similarly, `parse_mir` does not read the trailing 8-byte payload checksum. That is harmless.
4. **Too strict about trailing bytes**: `P.items()`, `constants()` and `function()` raise on bytes left over in a list or item. Upstream does not refuse them (§2.2). This makes no difference on current files, but should be relaxed or turned into a warning.
5. `bodiesdump.parse_bodies` stops after `linked`. It ignores the Bodies checksum, the directory and the footer, which is fine for `.rtb`. A `.rtg` with a directory still parses, because the directory comes after.
6. Small issues: `unary()` returns a bare string for operators without fields but a tuple for the others. `ChooseBits`, `Float` and `MaybeNan` show the Format as a raw int (0=f32, 1=f64). `ToWhole` shows the raw Rounding byte. `Bulk`/`Abort` show raw bytes. `fmt()` treats operand lists as statements (my walker had the same issue). These are cosmetic and do not affect decoding.

**Correct** [V]: all the Ty, Term, Operand, Projection, Place, GenericArg, FunctionRef, UnaryOp, BinaryOp, Intrinsic (0–27), Rvalue (0–27) and Statement (0,1,3–16) tags. The u128/i64/compact encodings, the byte-string `Constants`, `Repeat`, `Entry::Resume`, the Function field order, the TypeDefinition/Repr field order, ThreadLocal and Static. The outer Unit/Foreign/Bodies/Defined/Source/Summary layouts are right too, including `Option<u32>` as a raw LE u32.

---

## 7. How calls look in MIR

### 7.1 Calling a `#[system_call = "name"]` function [V][E]
`lower/src/emitter/calls.rt::call`. When the callee's `Implementation` is `SystemCall(name)`, the call is **replaced in place** by
```
Statement::Assign(dest, Rvalue::Intrinsic(Intrinsic::SystemCall(name), [arg operands in source order]))
bytes: 00 <cu32 dest> 1B 1A <u32 LE len> <ascii name> <List<Operand>>
```
- No `Call` statement is emitted. **The `#[system_call]` function has no MIR item at all.** A scan of std/core/os found no function whose name contains `intrinsics::` [E]. `context.rt::check_pointer_to` refuses to take its address (`Error::PointerToIntrinsic`), so it never appears as a `FunctionPointer` either.
- `dest` gets the Linux-style raw result (for example `isize`: negative errno on error).
- Examples from std.rtb [E]: `std::fs::create::impl-File::call_create_dir`: `Assign(1, Intrinsic(SystemCall("mkdirat"), [Const(U32, 0xFFFFFF9C /*AT_FDCWD*/), Copy(3), Const(U32, 511), Copy(2)]))`. `core::panicking::report`: `Assign(2, Intrinsic(SystemCall("report"), [Copy(3), Copy(5)]))`.
- There are 323 system-call sites across the 7 libraries, with about 300 distinct names (read, write, openat, close, …, plus "report" and "exit_group", which are runtime routines, and composite names such as `fcntl_getfl`, `setsockopt_nodelay` and `epoll_ctl_add`). Note that some system calls take an extra trailing `path_size` operand (openat, mkdirat, unlinkat, newfstatat): the Rattle signatures in `library/std/src/intrinsics.rt` add a length to each path. The backend maps a name to a runtime routine with `routine_id(name)` (`backend/codegen/quick/src/scalars/intrinsics.rt:381`, `Runtime::SystemCall(ItemId::root(name))`).
- **For the Win32 port**, mir2c should emit `rt_sys_<name>(operands…)` with the operand count taken from the list, and implement the routines in `runtime\rattle_win_rt.h` (or refuse names it lacks).

### 7.2 Calling an `#[intrinsic = "name"]` function [V]
Like a system call, it is **expanded at the call site** and leaves no MIR item. `calls.rt::intrinsic()` maps the name, the type arguments (markers dropped) and the operands as follows:
- `abort` → `Abort(UserAbort)`. `heap_overflow` → `Abort(HeapOverflow)`.
- `load` → `Assign(to, Load(Place{a, T, []}))`. `load_unaligned` → the same with `[Unaligned]`. `store`/`store_unaligned` → `Store(Place{a,T,[..]}, b)` and then `Assign(to, Operand(unit))`.
- `transmute` → `Intrinsic(Transmute(T,U))`. `copy_bytes`/`copy_nonoverlapping`/`fill_bytes`/`compare_bytes` → `Statement::Bulk(to, op, operands)`.
- `drop_in_place`/`drop_from` → a drop through a witness (a `Call` via Method or table). `is_same` → `IsSame(FromTable a, FromTable b)`. `table_of` → `TablePointer(term)`.
- `size_of`/`align_of` → `SizeOf/AlignOf(T)`. `size_from`/`align_from` → `SizeFrom/AlignFrom(TablePart(a,0))`. `retype` → `Operand(a)`. `uninit` → `Operand(Constant(T,0))`. `forget` → `Operand(unit)`. `inputs` → `StaticPointer(ItemId::input_bounds())`.
- `mul_add` → `MulAdd(Strict,T,a,b,c)`. `bit_cast`/`truncating_cast`/`saturating_cast`/`rounding_cast(Strict)` → the matching Rvalue. `choose_bits` → `ChooseBits(fmt,a)` (needs T=MaybeNan).
- binary (`operators.rt`): wrapping_{add,sub,mul,shl,shr} → Mode::Wrapping. saturating_{add,sub,mul} → Saturating. rotate_left/right, min/max (Strict), copy_sign → `Rvalue::Binary(op,T,a,b)`.
- unary: count_ones, leading_zeros, trailing_zeros, swap_bytes, reverse_bits, wrapping_abs, abs, sqrt, floor/ceil/trunc/round/round_ties_even (ToWhole with Rounding) → `Rvalue::Unary`.
- `Rvalue::Intrinsic`: select, black_box, offset, distance, spin_loop, fence, addr, with_addr, map/unmap/remap_pages, spawn, wait, wake, overflowing_{add,sub,mul}/widening_mul (`Wide(op, pairTy)`). The atomics are atomic_load, atomic_store, swap, compare_exchange, fetch_{add,and,or,xor}; a `_seq_cst` suffix gives SeqCst, otherwise AcquireRelease. Atomics refuse u128/i128, floats, Unit and Term types.
- `simd_*` names → `Statement::Vector(to, VectorOp)` (`emitter/vectors.rt::vector_named`).
- Also from `values.rt`: `Intrinsic::Repeat(T)` (array repeat), and ExposeProvenance / WithExposedProvenance (pointer↔int casts).

Counts in the libraries [E]: SystemCall 323, Addr 295, WithAddr 131, Repeat 109, Wide 71, AtomicLoad 54, Swap 44, CompareExchange 41, AtomicStore 40, Fetch 36, Transmute 33, Wake 12, Spawn 10, Wait 9, SpinLoop 4, Select 2, Map/UnmapPages 2 each, BlackBox 1, RemapPages 1.

### 7.3 Ordinary calls [V]
`Statement::Call(dest, FunctionRef, args)`: `Function(id, generic_args)` calls a MIR item in the same crate or another one. `Method(witness, trait, index, args)` uses a trait table. `Indirect`/`IndirectC` go through a pointer. A dynamic-method receiver is split into `Extract(r,0,0)` (the data pointer) and `Extract(r,0,1)` (the table) first. A `Box<dyn>` receiver is then followed by a call to the `DynFree` lang item.

### 7.4 Foreign functions [I]
`Bodies.foreign` lists the names of foreign (C) functions. They "have ids, but no MIR". A call to one is presumably `Call(_, Function(id, []), args)` with an id that resolves to no Defined. I did not check how the id is derived.

### 7.5 Coroutines [V]
`Function.entry = Resume(place, local, n)` and `Label(k)` statements, described in §3.17. `Summary` counts labels (`summary.rt::Counter`).
