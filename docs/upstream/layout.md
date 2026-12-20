# Rattle data layout and the codegen interface (upstream 3237c149)

Notes for the M2 Windows backend (`tools/mir2c.py`, the missing `tools/layout.py`). Everything here is for
target `x86_64-linux` (the only target the layout crate declares, `#![targets("x86_64-linux")]`), which has the
same data model as Win64 for every scalar Rattle has (no `long`), so the layouts carry over to Windows unchanged.

Labels used below:
- **[src]**: read in upstream source, file cited.
- **[run]**: checked against the real compiler in WSL (`rattle build --unproved`, then the binary run), see section 11.
- **[infer]**: my inference, not checked.

## 0. Sources read

Layout crate, `rattle/compiler/backend/abi/layout/src/`: `lib.rt`, `layout.rt` (scalars, `Layout`, `Niche`),
`concrete.rt`, `environment.rt`, `evaluate.rt`, `parts.rt` (witness parts), `table.rt`, `waiting.rt`, `memo.rt`
(arrays, SIMD, `MaybeUninit`), `composite.rt` (struct and enum entry point), `repr.rt`, `tags.rt`, `gaps.rt`,
`shape.rt`, `types.rt`, `layouts.rt` (head only), `third_party/enum_layout/{arrange,niches,plan}.rt`.
`fields.rt` and `variant.rt` there are symlinks to `rattle/third_party/rust/compiler/backend/abi/layout/src/{fields,variant}.rt`
(read those).

MIR: `rattle/compiler/mir/src/{item,ty,generics,rvalue,body,pack,packed}.rt`.
Codegen interface: `rattle/compiler/driver/src/codegen_interface.rt`, `rattle/compiler/backend/codegen/src/unit.rt`,
`rattle/compiler/backend/bodies/src/layouts.rt`, `.../layouts/writing.rt`, `.../layouts/shelf.rt`,
`rattle/compiler/backend/README.md`. Built-ins: `rattle/compiler/lower/src/built_in.rt` (head).
Baseline codegen use of shapes: `rattle/compiler/backend/codegen/baseline/src/place/tag.rt`, `.../place.rt` (projections).
Library: `rattle/library/core/src/object.rt` (`RefDyn`), `rattle/library/core/src/slice.rt` (`RefSlice`).

## 1. Where layouts come from (the key fact)

- **No file stores layouts.** Neither `.rtc` nor `.rtb` holds a size, offset or tag. Every consumer recomputes
  layouts from `Declaration::Type(TypeDefinition)` items with the algorithm in the layout crate. [src]
  (`layout/src/lib.rt`: "Works out MIR's types, witnesses and layouts at compile time"; `types.rt::Types::layout`,
  `table.rt::lay_out_fully`.)
- The front end has already made every layout decision that is not mechanical: **field reordering is in
  `Repr.orders`**, explicit discriminants in `Repr.discriminants`, `#[repr(uN)]` in `Repr.tag`,
  `#[repr(align)]` in `Repr.align`, scalar valid ranges (NonZero) in `Repr.valid`, and `UnsafeCell`'s niche hiding in
  `hides_niche`. The backend algorithm only follows them. [src] (`mir/src/item.rt`), [run]
  (`layout_sizes::Point` has `orders [[1,0,2]]`; tuples have `orders []` so `(u8,u16,u8)` is 6 bytes, not Rust's 4).
- Fat pointers, `&str`, `&[T]`, `&dyn Trait`, `Box`, `Vec`, `String` are **ordinary library structs**, not special
  types. References and raw pointers are scalars (`Ty::NonNull`, `Ty::RawPointer`). [src] + [run] (section 9).
- Tuples are built-in struct items declared in `core` ("generated_<hex id>" in `core.rtb`). [src]
  (`lower/src/built_in.rt`: `BuiltIn::Tuple(arity)`, id = `ItemId::root("{tuple}")` with `.child("_")` once per field,
  one variant `[Term(0) .. Term(n-1)]`, default repr, declared "with the crate that defines `Drop`").
- So a Python translator needs: (a) every `TypeDefinition` of the user crate and the library, (b) every `Impl`
  (only to evaluate `Term::Part`, i.e. associated types), and (c) the algorithm in sections 4-7.
  **The `.rtb` files already contain all library declarations**; reading `.rtc` is not needed (section 10).

## 2. MIR encodings that layout needs (all [src], `mir/src/pack.rt`, `item.rt`, `ty.rt`; tags = variant order of the `#[derive(Pack)]` enum)

Primitives (`pack.rt`):
- `bool`: 1 byte, nonzero = true.
- `u32` ("cu32"): one byte `b` if `b < 255`, else `0xFF` followed by 4 bytes LE.
- `u64` / `ItemId`: 8 bytes LE.
- `u128`: tag byte 0 then cu32, 1 then u64, 2 then u64 low, u64 high.
- `i64`: bool `is_negative`, then u64 `d`; value = `-1 - d` if negative else `d`.
- `Option<T>`: byte 0 = None, 1 then T.
- `(A, B)`: A then B.
- `List<T>`: cu32 `first`; 0 = empty; else count = first-1, then u32-LE byte length, then the elements
  (as `mirdump.P.lst/items` already does).

`Ty` (1 tag byte): 0 Unit, 1 Bool, 2 Usize, 3 Isize, 4 RawPointer, 5 NonNull, 6 Int(IntTy byte), 7 Float(Format byte),
8 MaybeNan(Format byte), 9 Term(cu32 TermIndex). IntTy: 0 U8, 1 U16, 2 U32, 3 U64, 4 U128, 5 I8, 6 I16, 7 I32, 8 I64,
9 I128. Format: 0 Binary32, 1 Binary64.

`Term` (1 tag byte): 0 Type(Ty), 1 FixedArray(Ty, u64), 2 FixedSimd(Ty, cu32), 3 MaybeUninit(Ty),
4 Named(ItemId, List<cu32>), 5 Const(u64), 6 Array(cu32 elem, cu32 len), 7 Simd(cu32 lane, cu32 count),
8 Impl(ItemId, List<cu32>), 9 Part(cu32 witness, cu32 index), 10 Apply(cu32 witness, List<cu32>).
All cu32 operands of Named/Array/Simd/Impl/Part/Apply are **TermIndex**es into the item's environment.

`Generics` = cu32 `parameter_count`, `List<Term>` terms. Environment index `i < parameter_count` is the i-th generic
argument; index `parameter_count + k` is the value of `terms[k]`. `Ty::Term(i)` reads environment slot `i`. [src]
(`ty.rt`: "An item's generic parameters and terms are numbered from zero, with the parameters first"; `environment.rt`).

`Declaration` (1 tag byte):
- 0 `Type(TypeDefinition)`: `Generics`, `variants: List<List<Ty>>`, `Repr`, `hides_niche: bool`.
  `Repr` = `orders: List<List<cu32>>`, `discriminants: List<i64>`, `tag: Option<IntTy>`, `align: u64`,
  `valid: Option<(u64, u64)>`. A struct is an enum with one variant. A variant missing from `orders` /
  `discriminants` (shorter list) gets the default: empty order (fields by number) and discriminant = variant index
  (`repr.rt::next_order`, `next_discriminant`).
- 1 `Impl`: `trait_id: u64`, `Generics`, `parts: List<cu32>`, `constants: List<ImplConstant>`,
  `methods: List<Method>`. `ImplConstant`: 0 InStatic(u64), 1 Forwarded(cu32, u64, cu32), 2 ConstParameter(cu32).
  `Method` = `function: u64`, `arguments: List<cu32>`.
  **mirdump gap:** `mirdump.declaration` stops after `parts` (prints `'consts?','methods?'`) and so leaves bytes
  unread. The full decoder above consumed all 7504 library impls exactly (checked in a scratch run).
- 2 `ThreadLocal`: `List<Term>` terms, `Ty`.
- 3 `Static`: `id: u64`, `List<Term>` terms, `Ty`, `Constant`, `writable: bool`.

`mirdump.declaration` decodes `Type` correctly (field order matches `item.rt`).

## 3. Concrete values (what a type term evaluates to)

Upstream interns these as `Node`s (`concrete.rt`). In Python use tuples:

| Upstream node | Python value | made by |
|---|---|---|
| scalar handle 0..17 | `('S', ty)`; `Usize` maps to `Int(U64)` and `Isize` to `Int(I64)` (`Concrete::scalar`) | `Ty` other than `Term` |
| `Array(elem, n)` | `('Arr', elem, n)` | `FixedArray(ty, n)`, or `Array(e, l)` with `env[l]` a `Const` |
| `Simd(lane, n)` | `('Simd', lane, n)` | `FixedSimd`, `Simd` |
| `MaybeUninit(t)` | `('MU', t)` | `MaybeUninit` |
| `Instance(args, id)` | `('Inst', id, args)` | `Named(id, idxs)`: args = `env[i]` for each index |
| `Const(n)` | `('Const', n)` | `Const(n)` |
| `Witness(args, id)` | `('Wit', impl_id, args)` | `Impl(id, idxs)` |
| | | `Apply(w, idxs)`: `env[w]` must be a witness; result = same impl id, its args followed by `env[i]` for idxs |
| | | `Part(w, k)`: see below |
| | | `Type(ty)`: just `resolve(ty)` (an alias) |

`Term::Part(w, k)` (an associated type or a supertrait witness; `parts.rt::Open::new`, `evaluate.rt`):
`(impl_id, args) = env[w]`; `impl = Impl declaration of impl_id`; instantiate `impl.generics` with `args`
(argument count must equal `impl.generics.parameter_count`); the result is `impl_env[impl.parts[k]]`. Recursion
is bounded by `max_type_depth` (the `.mir` header's depth, 128). Upstream skips evaluating impl terms that `parts[k]`
does not depend on (`unused.rt`), only for speed and to avoid infinite impl chains; a lazy evaluator is the safe
Python equivalent. [src]

Layout of a generic type **at an instantiation** (the question "how does a backend get the layout of `Vec<T>` at
`T = u8`"): there is no lookup table; you instantiate. `Types::instantiate(generics, args)` builds the environment,
then `Types::layout(handle)` lays out `Instance(args, id)` by instantiating the type's own `Generics` with `args`
and resolving each field `Ty` in that environment (`table.rt::defined`, `waiting.rt::Fields::fill`). [src]
Upstream's other API, `Layouts::new(generics)` (`layouts.rt`), gives a *generic* (un-monomorphized) function the
layouts that are the same for all arguments, and leaves "open" any type whose fields mention an unknown associated
type or array length; such code reads sizes at run time (`SizeFrom`, `AlignFrom`, witness tables). A monomorphizing
C translator never needs that path. [src]

## 4. Scalars and the `Layout` record ([src] `layout.rt`)

`Layout = { size, align, niche, inhabited }`, `Niche = { offset, size, first, count }` (bytes `[offset, offset+size)`
of a valid value never hold the `count` numbers `first, first+1, ...` taken modulo `256^size`; `count = 0` = no niche).

| Ty | size | align | niche (offset, size, first, count) |
|---|---|---|---|
| Unit | 0 | 1 | none |
| Bool | 1 | 1 | (0, 1, 2, 254) |
| RawPointer | 8 | 8 | none (count 0) |
| NonNull | 8 | 8 | (0, 8, 0, 1) i.e. zero is invalid |
| Int U8/I8, U16/I16, U32/I32, U64/I64, U128/I128; Usize/Isize = 64-bit | 1,2,4,8,16 | = size | none |
| Float/MaybeNan Binary32, Binary64 | 4, 8 | = size | none |

Note `u128`/`i128` align 16 (`Layout::number`: align = size). All scalars are inhabited.

## 5. Structs and each enum variant ([src] `variant.rt`, `fields.rt`, `composite.rt::prepare`)

For variant `idx` with field layouts `fields`, order `order` (from `Repr.orders[idx]`, default empty), and
`least_align = Repr.align`:
1. `order` must be empty or a permutation of `0..len(fields)` (else `BadRepr`).
2. **place(fields, order, start)**: `end = start`; for `pos` in `0..n`: `i = order[pos]` if order non-empty else
   `pos`; `offset[i] = round_up(end, fields[i].align)`; `end = offset[i] + fields[i].size`.
   Offsets are stored per *field number*, not per memory position.
3. struct layout (prepared with start 0): `align = max(least_align, 1, max field align)`;
   `size = round_up(max(offset+size over fields, default 0), align)`; `inhabited = all fields inhabited`;
   `niche = best_niche(size, fields)`.
4. **best_niche**: each field's niche moved by the field offset. Keep two candidates `first`, `last`, both starting
   as "no niche". For each field niche `g` in field-number order: if `g.count > first.count`: `first = last = g`;
   elif `g.count < first.count` or `g.count == 0`: skip; else (equal count): `first = first if g.offset >
   first.offset else g` (so `g` wins a tie), `last = g if g.offset >= last.offset else last`. Finally choose `last` if
   `first.offset > 0 and (size - first.offset - first.size) < last.offset`, else `first`.
5. `is_absent = not inhabited and every field has size 0 and align 1`.
6. `first_align(fields, order)`: align of the first field **in memory order** that is not (size 0, align 1);
   32 if none (used only for enum tag sizing).
7. `discriminant = Repr.discriminants[idx]` if present else `idx`.

A struct is a one-variant enum: with one present variant the enum algorithm below reduces exactly to this.

## 6. Arrays, SIMD, MaybeUninit ([src] `memo.rt`)

- `[T; 0]`: size 0, align `T.align`, no niche, inhabited.
- `[T; n]`, n > 0: size `n * T.size` (error `TooLarge` past `i64::MAX`), **align, niche and inhabited are T's**
  (the niche stays in element 0). Element `i` is at `i * T.size`.
- `Simd(T, n)`: like the array but `align = n * T.size` (that product must be a power of two).
- `MaybeUninit<T>`: T's size and align, **no niche, inhabited**. It has no shape (no fields to project).

## 7. Enums ([src] `composite.rt`, `third_party/enum_layout/arrange.rt`, `plan.rt`, `niches.rt`, `gaps.rt`, `tags.rt`, `repr.rt`)

Checks first (`repr.rt::is_supported`): tag width (`Repr.tag` size, or 8 if None) <= 8; `Repr.align` nonzero and
divides 2^62; every discriminant fits a tag of that width (`fits_between`).

Prepare every variant as a struct (section 5). `valign = max(1, max variant align)`. `present` = variants that are not
absent. Then exactly one of three plans:

**A. Explicit `Repr.tag = Some(int)`**: plan B with tag size `int_size(int)`; no niche plan.

**Otherwise, `len(present) <= 1` -> Absent (no tag):** `size = round_up(max variant size, valign)`, `align = valign`,
`niche` = the sole present variant's struct niche (none if no variant is present), tag bytes (0, 0),
`untagged = sole present index` (None if none). Fields keep their start-0 offsets.

**Otherwise compute both B and C and pick.**

**B. Tag in front.** Tag size:
- `room = min(32, first_align(v) for every variant)` (absent ones included);
- `below = max(-d for inhabited variants with d < 0, default 0)`, `above = max(d for inhabited d > 0, default 0)`;
- `narrowest` = first of 1, 2, 4 with `fits_between(s, below, above)`, else 8, where
  `fits_between(s, b, a) = a < 256^s if b == 0 else (b <= 256^s/2 and a < 256^s/2)`;
- `tag_size = narrowest if room > 16 else max(narrowest, min(room, 8))`. (So the tag widens over padding that would
  follow it: `Shape { Dot, Line(u64), Rect{u32,u32} }` gets a 4-byte tag.)

Layout: tag at offset 0, `tag_size` bytes. Every variant (absent ones too) is re-placed with `place(fields, order,
start = tag_size)`. Tag of variant = `d mod 256^tag_size` (two's complement) if the variant is inhabited, else None.
`align = max(min(tag_size, 16), valign)`; `size = round_up(max(tag_size, max field end over all variants), align)`.
Niche = `longest_gap(tag_size, used)` with `used` = tags of inhabited variants in variant order:
- empty: (0, s, 1, 256^s - 1);
- `used == [0, 1, ..., k-1]`: (0, s, k mod 256^s, 256^s - k);
- a duplicate: `BadRepr`;
- else, with `c = 256^s`, `steps(f, t) = (t + c - f - 1) mod c`, `gap_after(f) = (f, min over u of steps(f, u))`,
  `score(g) = g.len * c + steps(g.from, max(used))`: `best = gap_after(used[0])`; for each later `u`,
  `g = gap_after(u)` replaces `best` unless `score(g) < score(best)` (so later gaps win ties);
  niche = (0, s, (best.from + 1) mod c, best.len).

**C. Tag in the largest variant's niche.**
- `host` = the **last** variant with the largest struct size (ties go to the later index), absent ones included.
- `size = round_up(host.size, valign)`, `align = valign`, `gap = host.niche`, tag bytes = `(gap.offset, gap.size)`.
- guests = present variants other than host; `lowest = min index`, `count = max index + 1 - lowest`
  (absent variants inside that range also consume a number).
- Fails if `count > gap.count`.
- For each variant `v`: `start(v) = 0` if `v` is host or `v.size <= tag.offset` (fits before the niche), else
  `round_up(tag.offset + tag.size, v.align)`. Fails unless every variant has `start(v) <= size` and
  `v.size <= size - start(v)`.
- `(first, left_niche) = take_tags(gap, count)`, with `c = 256^gap.size`, `start = gap.first`, `n = gap.count`,
  `end = start + n`, `fv = end mod c`, `lv = (start + c - 1) mod c`, `fz(x) = min(x mod c, c - x mod c)`:
  - `takes_end` = if `count == 1 and (fv != 0 or lv != 1)`: `fz(end - 1) <= fz(start)`;
    elif `fv > lv`: False; elif `fv + lv < c`: `count <= fv`; else `c < lv + count`.
  - takes_end: `first = start + (n - count)`, left niche = (offset, size, start, n - count).
  - else: `first = start`, left niche = (offset, size, start + count, n - count).
  (Upstream keeps `start` unreduced and flags wrap past 2^64; every use reduces mod `c`, so reducing mod `c`
  in Python is equivalent.)
- Variant tags: host -> None (the "untagged" variant); `v` with `lowest <= v.index < lowest + count` and not host
  -> `(first + v.index - lowest) mod c`; others -> None. `untagged = host.index`. Re-place every variant's fields with
  `place(fields, order, start(v))`.

**Pick:** C wins iff `C.size < B.size`, or sizes equal and `B.niche.count < C.niche.count`. Otherwise B.

Then for every plan: `inhabited = any variant inhabited`. **`Repr.valid = Some((lo, hi))`** (NonZero types): only
allowed if the type is a single variant with a single integer field whose size equals the layout size and is <= 8;
`c = 256^size`; requires `lo <= hi` and `lo < c`; `past = min(hi + 1, c)`; niche = (0, size, past mod c,
`c - (past - lo)`). For `NonZeroU32` (`valid (1, u64::MAX)`): niche (0, 4, 0, 1). **`hides_niche`** (only
`core::cell::UnsafeCell` in the library): niche = none.

Discrepancy worth knowing: the niche numbering rule prefers numbers near zero modulo `256^size`, so it can differ from
rustc. `Option<Option<bool>>::None` is **255**, not rustc's 3. [run]

## 8. Shapes and what the MIR operations mean in bytes

A laid-out struct/enum/array has a `Shape` ([src] `shape.rt`): `tag: (offset, size)` (size 0 = no tag bytes),
`untagged: Option<variant>`, and per variant `tag: Option<u64>` plus each field's offset. Arrays/SIMD have one
variant 0 whose field `i` is at `i * elem.size`; their `untagged = Some(0)`.

From `mir/src/rvalue.rt` and `body.rt` (doc comments) and `codegen/baseline/src/place/tag.rt`, `place.rt`:
- `Place { pointer, ty, projections }`: memory at `pointer` holding a `ty`; apply projections in order. [src]
- `Projection::Field(variant, field)`: address += `shape.offset(variant, field)`; type = that field's type. The
  variant is not checked or written; offsets are those of the chosen variant after its plan's re-placement. [src]
- `Projection::Element(i)`: address += `i * elem.size`; type = element (arrays and SIMD). [src]
- `Projection::Further(n)`: "the place of the same type that is this many further on": address += `n * size(ty)`;
  type unchanged. [src doc comment; baseline `further()` adjusts the base register] Byte stride = size [infer, but
  the only meaning consistent with the comment].
- `Projection::Unaligned`: address and type unchanged; the access must not assume alignment (use memcpy). [src]
- `Rvalue::Construct(ty, variant, operands)`: a value of `ty` with `operands[k]` at variant `variant`'s field `k`
  offset, and the tag written if that variant has one: store `tag_of_variant(variant)` as a little-endian integer of
  `tag.size` bytes at `tag.offset` (baseline `write_tag`: no store if the tag is None or tag size is 0). Bytes not
  covered by a field or tag are padding (undefined). [src]
- `Rvalue::Extract(value, variant, field)`: read the field at that offset/type out of the value. [src doc]
- `Rvalue::VariantOf(value)` / `Rvalue::VariantAt(place)`: decode the tag. Baseline `compare_tags` [src]:
  if `tag.size == 0`: result = `variant_of_tag(0)` = the untagged variant (or 0). Else load `tag.size` bytes at
  `tag.offset`, zero-extended; result = the variant `v` whose `tag_of_variant(v)` equals that number (first match);
  if none matches, `untagged` (or 0 if None). In C: `switch (load_uN(p + off)) { case tag_v: return v; ... default:
  return untagged_or_0; }`.
- `SizeOf(ty)`, `AlignOf(ty)`: layout of `ty` in the current environment; `SizeFrom(arg)`, `AlignFrom(arg)`: of the
  type a `GenericArg` names (`Known(i)` = `env[i]`). `ConstValue(i)`: the `Const` number in `env[i]`. [src]
- `Statement::WithStorage(local, ty, body)`: local = pointer to fresh stack memory of `size(ty)`, aligned to
  `align(ty)`. [src doc]

## 9. Layouts of the library's pointer-like types (all [src] declarations from `.rtb`, sizes [run])

| Type | Declaration (fields in number order) | size / align | niche |
|---|---|---|---|
| `&T`, `&mut T`, `NonNull<T>` uses | `Ty::NonNull` scalar | 8 / 8 | 0 |
| `*const T`, `*mut T` | `Ty::RawPointer` | 8 / 8 | none |
| `&[T]` = `core::slice::RefSlice<T>` | `{ start: NonNull, len: Usize }` (source `slice.rt`) | 16 / 8 | start = 0 |
| `&str` = `core::str::RefStr` | `{ RefSlice<u8> }` | 16 / 8 | |
| `&dyn Tr` = `core::object::RefDyn<D>` (`MutDyn`, `PinDyn` same) | `{ data: NonNull, table: NonNull }` (source `object.rt`) | 16 / 8 | data = 0 |
| `Box<T,A,W>` = `alloc::boxed::Box` | `{ NonNull, A }` (A = `alloc::alloc::Global`, zero fields) | 8 / 8 | |
| `alloc::object::BoxDyn` | `{ NonNull, NonNull }` | 16 / 8 | |
| `Vec<T,A,W>` = `alloc::vec::Vec` | `{ alloc::vec::Header<T>, A }`; `Header = { NonNull, Usize, Usize }` | 24 / 8 | |
| `String` = `std::string::String` | `{ Vec<u8, Global, impl-Allocator-for-Global> }` | 24 / 8 | |
| `Option<T>` = `core::option::Option` | variants `[[], [T]]` | e.g. `Option<&str>` 16 | |
| `Result<T,E>` | `[[T], [E]]` | `Result<u8,()>` 2 | |
| `core::cmp::Ordering` | 3 empty variants, discriminants `[-1, 0, 1]` | 1 | |

`core::ptr::NonNull` itself is declared as a one-parameter, zero-field struct; source-level `NonNull<T>` fields
appear in MIR as `Ty::NonNull` (see `Header`, `RefSlice`). [run: decls] Why the struct exists [infer]: a lang
placeholder.

## 10. The codegen interface (`.rtc`) and how to read library types

What it is ([src] `driver/src/codegen_interface.rt` module doc and `Exported`): "What a dependent needs to generate
code: each declaration that the interface reaches, even through private fields, and the headers of the methods that
its impls name. It also has the MIR of each constant and `const fn` that it reaches ... with their upcasts and the
derived `drop`s ... It copies what it reaches of other crates, so a crate needs only its direct dependencies'."
Written by the `codegen-interface ROOT` step (or `--codegen-output` of the `interface` step).

In memory it is `codegen::Unit { functions: Vec<Named<PackedFunction>>, declarations: Vec<Named<PackedDeclaration>> }`
([src] `codegen/src/unit.rt`), both sorted by id. `Named<T>` encodes as `ItemId`, `Name`, item; a packed item's bytes
are exactly the MIR `Pack` encoding of section 2. Functions are headers (empty body) unless a constant may run them.

On disk ([src] `bodies/src/layouts.rt`, `layouts/writing.rt`, `layouts/shelf.rt`):
`encoding::to_bytes::<File>(&(functions_dir, (declarations_dir, bytes)))` with `Directory = (Keys columns of the
u64 ids, 2 ids per bucket; Words of extents)`; extent = `end * 2^32 + start` into `bytes`; each item's text is the
`Named` payload with its leading 8-byte id cut off, possibly **spliced** (deduplicated against other items' texts by
`encoding::Splicer`; reassembled by `unsplice(id_le_bytes, bytes, start, end)`). The file also carries checksums
(own, partner interface, inputs). I did **not** read `encoding/src/{file,keys,words,spliced,compact}.rt`, so the
container is not specified here byte for byte.

**Recommendation (verified to work):** do not parse `.rtc`. Read library `TypeDefinition`s and `Impl`s from the
`.rtb` files' declaration list (the `decls` that `bodiesdump.parse_bodies` returns: u64 id, short name, u32 length,
packed declaration bytes). Counts found: core 320 types / 4163 impls / 561 statics; alloc 32/239/7; os 6/1;
heap 16/4; global 2/0; std 547/3097; access none. Tuples are there as `generated_<hex>` (110 such items in all,
including closures). Combined with the user crate's `.mir` declarations, this resolved every type the probes used,
including `heap::alloc::Heap` (`835500057014249681`), which `rattle interpret` complained was missing.

## 11. Evidence

Scratch prototype of sections 3-7 (Python, decls from `tools\*.rtb` plus the user `.mir`), compared with
the Linux compiler:

1. `mir\layout_sizes.mir` (the M2 test): got `16 8 16 8 4 48 8 16` = `tests\m2\layout_sizes.expect.json`.
   Point: offsets y 0, x 8, tag 12 (orders `[1,0,2]`). Shape: 4-byte tag in front, tags 0/1/2, `Line.0` at 8,
   `Rect` at 4 and 8. `Option<u32>`: 4-byte tag, value at 4.
2. A probe built with `rattle build --unproved` in WSL `/tmp/lprobe` printed
   `16 1 1 2 / 24 24 8 8 / 16 2 8 6 / 16 8 8` for `Option<&str>, Option<bool>, Option<Option<bool>>,
   Result<u8,()>, Option<Vec<u8>>, String, E{A(u32,bool),B,C}, Option<E>, F{X(u8),Y(u64)}, G{P=-1,Q=300},
   W{u8,u32,u16}, (u8,u16,u8), &dyn Debug, Box<u32>, Option<char>`. The prototype gave the same 15 numbers.
3. Tag bytes read through a raw pointer in the same kind of probe: `Option<bool>::None` = 2,
   `Option<Option<bool>>::None` = 255, `Some(None)` = 2, `Option<E>::None` = 255, `E::C` = 2,
   `G::P` = bytes `FF FF`, `Option<&u8>::None` = 0, `Option<&str>::None` byte 0 = 0. All as the prototype predicted.

Note `Option<char>` is 8 bytes: `char` has no niche in this library build (`Repr.valid` is set only on the
`core::num::nonzero::Inner*` types).

## 12. Algorithm for `tools/layout.py` (reference implementation, checked as above)

```python
INT = {'U8':1,'I8':1,'U16':2,'I16':2,'U32':4,'I32':4,'U64':8,'I64':8,'U128':16,'I128':16}
NO = (0, 0, 0, 0)                       # niche (offset, size, first, count)
class LayoutError(Exception): pass

def ru(n, a): return (n + a - 1) // a * a
def modulus(s): return 1 << (8 * s)

class L:   # layout + shape
    def __init__(s, size, align, niche=NO, inhabited=True, shape=None):
        s.size, s.align, s.niche, s.inhabited, s.shape = size, align, niche, inhabited, shape

def scalar(ty):            # Ty string as printed by mirdump
    return ('S', {'Usize': 'Int(U64)', 'Isize': 'Int(I64)'}.get(ty, ty))

def resolve(env, ty):
    return env[int(ty[5:-1])] if ty.startswith('Term(') else scalar(ty)

def instantiate(generics, args, TYPES, IMPLS):
    pc, terms = generics
    if len(args) != pc: raise LayoutError('argument count')
    env = list(args)
    for t in terms: env.append(evaluate(env, t, IMPLS))   # lazily, if a term can fail harmlessly
    return env

def evaluate(env, t, IMPLS):
    k = t[0]
    if k == 'Type': return resolve(env, t[1])
    if k == 'FixedArray': return ('Arr', resolve(env, t[1]), t[2])
    if k == 'FixedSimd': return ('Simd', resolve(env, t[1]), t[2])
    if k == 'MaybeUninit': return ('MU', resolve(env, t[1]))
    if k == 'Const': return ('Const', t[1])
    if k == 'Array': return ('Arr', env[t[1]], env[t[2]][1])       # env[len] is ('Const', n)
    if k == 'Simd': return ('Simd', env[t[1]], env[t[2]][1])
    if k == 'Named': return ('Inst', t[1], tuple(env[i] for i in t[2]))
    if k == 'Impl': return ('Wit', t[1], tuple(env[i] for i in t[2]))
    if k == 'Apply': w = env[t[1]]; return ('Wit', w[1], w[2] + tuple(env[i] for i in t[2]))
    if k == 'Part':
        w = env[t[1]]; imp = IMPLS[w[1]]          # ('Impl', trait, generics, parts, consts, methods)
        return instantiate(imp[2], list(w[2]), None, IMPLS)[imp[3][t[2]]]
    raise LayoutError(k)

def scalar_layout(ty):
    if ty == 'Unit': return L(0, 1)
    if ty == 'Bool': return L(1, 1, (0, 1, 2, 254))
    if ty == 'RawPointer': return L(8, 8)
    if ty == 'NonNull': return L(8, 8, (0, 8, 0, 1))
    if ty.startswith('Int('): n = INT[ty[4:-1]]; return L(n, n)
    n = 4 if ty.endswith('(0)') else 8; return L(n, n)          # Float/MaybeNan

def lay(v):            # memoize on v (tuples are hashable)
    k = v[0]
    if k == 'S': return scalar_layout(v[1])
    if k == 'Arr':
        e, n = lay(v[1]), v[2]
        if n == 0: return L(0, e.align, NO, True, ('elems', 0, e.size))
        return L(n * e.size, e.align, e.niche, e.inhabited, ('elems', n, e.size))
    if k == 'Simd': e, n = lay(v[1]), v[2]; return L(n * e.size, n * e.size, e.niche, e.inhabited, ('elems', n, e.size))
    if k == 'MU': e = lay(v[1]); return L(e.size, e.align)
    if k == 'Inst':
        d = TYPES[v[1]]                                  # ('Type', generics, variants, repr)
        env = instantiate(d[1], list(v[2]), TYPES, IMPLS)
        return enum_layout(d, [[lay(resolve(env, f)) for f in var] for var in d[2]])
    raise LayoutError('not a type: %r' % (v,))

def place(fields, order, start):
    offs, end = [0] * len(fields), start
    for pos in range(len(fields)):
        i = order[pos] if order else pos
        offs[i] = ru(end, fields[i].align); end = offs[i] + fields[i].size
    return offs

def best_niche(size, fields, offs):
    first = last = NO
    for f, o in zip(fields, offs):
        g = (o + f.niche[0],) + f.niche[1:]
        if g[3] > first[3]: first = last = g; continue
        if g[3] < first[3] or g[3] == 0: continue
        first = first if g[0] > first[0] else g
        last = last if g[0] < last[0] else g
    return last if first[0] > 0 and size - first[0] - first[1] < last[0] else first

def first_align(fields, order):
    for pos in range(len(fields)):
        f = fields[order[pos] if order else pos]
        if not (f.size == 0 and f.align == 1): return f.align
    return 32

def fits_between(s, below, above):
    c = modulus(s)
    return above < c if below == 0 else (below <= c // 2 and above < c // 2)

def longest_gap(s, used):
    c = modulus(s)
    if not used: return (0, s, 1 % c, c - 1)
    if used == list(range(len(used))): return (0, s, len(used) % c, c - len(used))
    if len(set(used)) != len(used): raise LayoutError('BadRepr: duplicate tag')
    steps = lambda f, t: (t + c - f - 1) % c
    gap = lambda f: (f, min(steps(f, u) for u in used))
    score = lambda g: g[1] * c + steps(g[0], max(used))
    best = gap(used[0])
    for u in used[1:]:
        g = gap(u)
        if not score(g) < score(best): best = g
    return (0, s, (best[0] + 1) % c, best[1])

def take_tags(niche, count):
    off, s, start, n = niche
    c = modulus(s); left = n - count; end = start + n
    fv, lv = end % c, (start + c - 1) % c
    fz = lambda x: min(x % c, c - x % c)
    if count == 1 and (fv != 0 or lv != 1): te = fz(end - 1) <= fz(start)
    elif fv > lv: te = False
    elif fv + lv < c: te = count <= fv
    else: te = c < lv + count
    if te: return start + left, (off, s, start, left)
    return start, (off, s, (start + count) % c, left)

class Var: pass

def enum_layout(d, variants):
    r = d[3]
    vs = []
    for idx, fields in enumerate(variants):
        v = Var(); v.index, v.fields = idx, fields
        v.order = r['orders'][idx] if idx < len(r['orders']) else []
        v.disc = r['disc'][idx] if idx < len(r['disc']) else idx
        offs = place(fields, v.order, 0)
        v.align = max(r['align'], 1, max((f.align for f in fields), default=0))
        v.size = ru(max((o + f.size for f, o in zip(fields, offs)), default=0), v.align)
        v.niche = best_niche(v.size, fields, offs)
        v.inhabited = all(f.inhabited for f in fields)
        v.absent = not v.inhabited and all(f.size == 0 and f.align == 1 for f in fields)
        v.offs, v.tag = offs, None
        vs.append(v)
    valign = max((v.align for v in vs), default=1)
    present = [v for v in vs if not v.absent]

    def in_front(s):
        used = [v.disc % modulus(s) for v in vs if v.inhabited]
        gap = longest_gap(s, used)
        for v in vs:
            v.offs = place(v.fields, v.order, s)
            v.tag = v.disc % modulus(s) if v.inhabited else None
        align = max(min(s, 16), valign)
        end = max([s] + [o + f.size for v in vs for f, o in zip(v.fields, v.offs)])
        return dict(size=ru(end, align), align=align, niche=gap, tag=(0, s), untagged=None)

    if r['tag'] is not None:
        plan = in_front(INT[r['tag']])
    elif len(present) <= 1:
        sole = present[0] if present else None
        plan = dict(size=ru(max((v.size for v in vs), default=0), valign), align=valign,
                    niche=sole.niche if sole else NO, tag=(0, 0), untagged=sole.index if sole else None)
    else:
        room = min([32] + [first_align(v.fields, v.order) for v in vs])
        below = max([0] + [-v.disc for v in vs if v.inhabited and v.disc < 0])
        above = max([0] + [v.disc for v in vs if v.inhabited and v.disc > 0])
        narrow = next(s for s in (1, 2, 4, 8) if s == 8 or fits_between(s, below, above))
        tsize = narrow if room > 16 else max(narrow, min(room, 8))
        host = vs[0]
        for v in vs[1:]:
            if not v.size < host.size: host = v           # last largest
        nsize = ru(host.size, valign)
        guests = [v.index for v in present if v.index != host.index]
        lowest, count = min(guests), max(guests) + 1 - min(guests)
        gap, other = host.niche, None
        if count <= gap[3]:
            tag = (gap[0], gap[1])
            start = lambda v: 0 if v.index == host.index or v.size <= tag[0] else ru(tag[0] + tag[1], v.align)
            if all(start(v) <= nsize and v.size <= nsize - start(v) for v in vs):
                first, left = take_tags(gap, count)
                other = dict(size=nsize, align=valign, niche=left, tag=tag, untagged=host.index)
        plan = in_front(tsize)
        if other and (other['size'] < plan['size'] or
                      (other['size'] == plan['size'] and plan['niche'][3] < other['niche'][3])):
            c = modulus(tag[1])
            for v in vs:
                v.offs = place(v.fields, v.order, start(v))
                inside = v.index != host.index and lowest <= v.index < lowest + count
                v.tag = (first + v.index - lowest) % c if inside else None
            plan = other
    niche = plan['niche']
    if r['valid'] is not None:          # also check: one variant, one integer field, field size == size <= 8
        lo, hi = r['valid']; c = modulus(plan['size'])
        if lo > hi or lo >= c: raise LayoutError('BadRepr: valid')
        past = min(hi + 1, c); niche = (0, plan['size'], past % c, c - (past - lo))
    if r['hides']: niche = NO
    shape = dict(tag=plan['tag'], untagged=plan['untagged'],
                 variants=[dict(tag=v.tag, offsets=v.offs, types=None) for v in vs])
    return L(plan['size'], plan['align'], niche, any(v.inhabited for v in vs), shape)
```

Shape use in the C emitter: field offset = `shape['variants'][variant]['offsets'][field]`; tag write/read per
section 8. Keep the field *types* (the resolved concrete values) next to the offsets so `Field` projections can
continue into nested types.

Calls, for monomorphization (from `rvalue.rt`, `evaluate.rt::method`) [src]:
- `FunctionRef::Function(id, args)`: callee env = `instantiate(callee.generics, [caller_env[i] for Known(i)])`.
- `FunctionRef::Method(witness, trait_id, index, own_args)`: `('Wit', impl_id, wargs) = arg(witness)`;
  `imp = IMPLS[impl_id]`, check `imp.trait_id == trait_id`; `ienv = instantiate(imp.generics, wargs)`;
  `(fn_id, idxs) = imp.methods[index]`; callee args = `[ienv[i] for i in idxs] + [arg(a) for a in own_args]`.
- `GenericArg::FromTable(op)` / `TablePart(op, k)` take the argument from a run-time witness table (code inside
  `WithWitness`, i.e. `dyn`); they cannot be resolved statically.

## 13. Gaps and open questions

- `.rtc` container bytes (encoding crate `Keys`, `Words`, splicing, file header, checksums) are not documented
  here; not needed if `.rtb` declarations are used.
- `mirdump.declaration` needs the full `Impl` decoder (section 2); without it `Term::Part` cannot be evaluated.
- `tests/test_layout.py` calls `lay.of(ty, f['generics'][1])` / `lay.term(i, ...)` with the terms only; the
  environment also needs `parameter_count` (`f['generics'][0]`). That is fine for `main` (0 parameters) but must be
  passed for generic callees.
- `rattle interpret` of a probe failed with "needs the declaration of ItemId { hash: 835500057014249681 }" even with
  all `--codegen-interface` files given, so the interpreter's library input is still unknown; `rattle build --unproved`
  into `/tmp` worked and is the better oracle.
- Not verified at run time: SIMD alignment, `Repr.align > 1`, explicit `#[repr(uN)]` enums, `Further` stride,
  uninhabited-variant corner cases; all are transcribed from source.
- `core::ptr::NonNull` is declared as a zero-field struct; it never appears as a field type in the declarations
  examined, but if MIR ever names it as `Named`, it would lay out as size 0, which would be wrong [infer: should not
  happen].
