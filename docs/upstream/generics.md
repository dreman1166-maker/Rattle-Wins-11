# Generics, instantiation and witness tables (upstream rattle 3237c149)

Scope: how MIR represents generic code, what upstream does with it (shared code plus runtime tables, with
optional specialization), what is in a library's `.rtb` and its export, and the simplest correct strategy for
`tools\mir2c.py` to instantiate every reachable generic body in a whole-program MIR->C build.

The byte encodings of the tags are in `docs\upstream\mir-format.md`. This file covers what they mean.

Evidence tags:
- **[V]** read in upstream source. Paths are relative to `rattle/compiler/`.
- **[E]** measured by read-only scripts over `E:\agent-sandbox\rattle-win\tools\*.rtb` (scratch scripts `gstats.py`,
  `gmore.py`, `gimpl.py`, `gconst.py`, `gfind.py`, kept in the session scratchpad and not committed).
- **[I]** inferred, not checked against source or data.

---

## 1. TL;DR

1. **Upstream compiles generic code once and shares it** [V]. It reads sizes, offsets, callees and methods
   from runtime tables, which a small runtime builds lazily from per-item "recipes"
   (`backend/abi/tables/README.md`). On top of that, the dev and O3 presets can specialize (make copies),
   but only within a fuel budget (`backend/passes/quick-specialize/README.md`). Shared code is always the
   fallback. Upstream is never fully monomorphic.
2. **The MIR semantics doesn't depend on that choice.** The interpreter (`interpreter/src/`) runs generic MIR
   with fully concrete arguments, using `backend/abi/layout`'s `Types`. **A whole-program C backend can
   monomorphize everything**, provided it models the few run-time-dynamic constructs (`FromTable`,
   `TablePart`, `WithWitness`) with a closed-world table per concrete witness.
3. **`.rtb` has every body** [V][E]. `cli/rattle/src/bodies.rt::read_own` rejects a bodies file in which any
   function lacks `source`. The scan found 0 functions without a source, and `linked` is empty in every shipped
   `.rtb`. The `.rtg` export is a subset: the generic and `#[inline]` bodies that the roots reach. **Use the
   `.rtb` files plus the user `.mir`. Nothing else is needed.**
4. **The shipped libraries use only a small part of the dynamic machinery** [E] (table in §8):
   - no `WithWitness` and no `Term::Apply`;
   - every dyn method call has no generic arguments of its own (`Method(FromTable|TablePart, …, [])`);
   - `SizeFrom` and `AlignFrom` appear only as `TablePart(op, 0)`;
   - `IsSame` appears only as `FromTable` vs `FromTable`, and `ReadConstant` only on a `Known` witness;
   - statics contain no `Constant::Table` or `Constant::Function`.

   So a C vtable struct per concrete table is enough for the libraries.

---

## 2. How MIR writes generic code

### 2.1 Terms and the environment

Sources: `mir/src/ty.rt`, `mir/src/item.rt`, `mir/src/generics.rt` [V].

- Every item (Function, TypeDefinition, Impl, and also Static and ThreadLocal, which have no parameters) has
  `Generics { parameter_count: u32, terms: List<Term> }`.
- **A TermIndex numbers the parameters first, `0..parameter_count`, and then the terms.** So
  `terms[k]` is TermIndex `parameter_count + k`. A term refers only to lower indices.
- `Ty` is either a scalar or `Ty::Term(i)`. Every compound type (struct, enum, array, `MaybeUninit`, simd) is
  a `Term`, which the body names as `Ty::Term(i)`.
- Values of terms, from `backend/abi/layout/src/evaluate.rt::build/node_for` and `parts.rt` [V]:

| Term | Concrete value |
|---|---|
| `Type(ty)` | `resolve(ty)`: a scalar, or `env[i]` for `Ty::Term(i)` |
| `FixedArray(ty, n)` / `FixedSimd(ty, n)` | `Array(resolve ty, n)` / `Simd(resolve ty, n)` |
| `MaybeUninit(ty)` | `MaybeUninit(resolve ty)` |
| `Named(id, [i…])` | `Instance(id, [env[i]…])`, a struct or enum at those arguments |
| `Const(n)` | `Const(n)` |
| `Array(e, len)` / `Simd(l, n)` | `Array(env[e], as_const(env[len]))`. `env[len]` must be a `Const`. |
| `Impl(id, [i…])` | `Witness(id, [env[i]…])`, where `id` names an Impl declaration |
| `Apply(w, [i…])` | `Witness(id_of(env[w]), args_of(env[w]) ++ [env[i]…])`: a witness with more arguments |
| `Part(w, k)` | `part(env[w], k)`: see §2.2 |

- **Scalars are canonical** (`layout/src/concrete.rt::Concrete::scalar`) [V]: `Usize` is the same concrete
  value as `U64`, and `Isize` the same as `I64`. **Key instances by the concrete value, not by how `Ty` is
  written.** `f<usize>` and `f<u64>` are one instance. Two terms can also name the same type: `Ty ==` compares
  only how types are written (`ty.rt` doc).
- A term can fail to evaluate. Its value is then `Err(Open | TooDeep | TooComplex | Missing | Malformed)`, which
  "is harmless until it is used" (`environment.rt`). But the interpreter aborts as a function starts unless
  **every** term of the function has a value (`interpreter/src/denotation/frame.rt::instantiate/without_values`):
  - a `Missing` item gives `Undeclared`;
  - otherwise it is `Abort(TypeOverflow)`;
  - or `Abort(TableOverflow)` if it was `TooComplex` and the function is generic.

### 2.2 Parts (associated types and supertraits)

From `layout/src/parts.rt::Open::new/go_on` [V]:

- `part(Witness(id, args), k)`:
  1. Take `impl = decls[id]`, which must be an Impl.
  2. Take `t = impl.parts[k]`, which is a TermIndex into the impl's own generics.
  3. Evaluate the impl's generics with `args`. The terms that `t` doesn't depend on are skipped
     (`unused.rt::unused_terms`), which stops endless chains of impls.
  4. Give `env[t]`.
- A nested `Part` inside that evaluation recurses with `depth - 1`. It starts at `max_type_depth`, which is
  **128 in the shipped files** (the u32 after the version block in the header) [E]. At depth 0 the part is
  `TooDeep`. Results are memoized per `(witness, k, depth)` for one outer lookup.
- `impl.parts` lists the associated types and supertrait witnesses, in the trait's order [I: order from the
  trait declaration].
- **Generated "bundle" impls** [E]. 17 Impl declarations have `trait_id == own id`, no methods and no terms,
  and `parts = [0..n)`. For example `generated_e60a46e9710e8684` has `generics (5, [])` and
  `parts [0,1,2,3,4]`. Its witness is just a tuple of n concrete values, and `Part(w, k)` gives argument k.
  These are the tables behind `dyn` values, as §5 shows.

### 2.3 Calls, methods and generic arguments

Sources: `mir/src/rvalue.rt`, `interpreter/src/denotation/operands.rt::read_known/read_generic/method_of/read_callee` [V].

- `GenericArg`:
  - `Known(TermIndex)` is a static value of the caller's environment.
  - `FromTable(op)` is the concrete value of the table that the pointer `op` points to.
  - `TablePart(op, k)` is `part(table(op), k)`.
- `FunctionRef::Function(id, args)`:
  - **Every argument must be `Known`.** Otherwise the call faults with `InvalidGenericArgument` [V]. The data
    agrees: every one of about 29k `Function` call arguments is Known [E].
  - The callee's environment is `instantiate(callee.generics, [env[i]…])`. The argument count must equal
    `parameter_count`, or it is `Malformed`.
- `FunctionRef::Method(w, trait, idx, own)`:
  1. Read `W = read_generic(w)`, which may be Known, FromTable or TablePart.
  2. Check that `W` is `Witness(impl_id, args)` with `len(args) == impl.generics.parameter_count` (a "whole"
     witness), and that `impl.trait_id == trait`. Otherwise the call faults with `UnknownMethod`.
  3. Instantiate the impl's environment: `E = instantiate(impl.generics, args)`.
  4. Take `m = impl.methods[idx]`. The callee is `m.function` with the generic arguments
     `[E[a] for a in m.arguments] ++ [env[i] for Known(i) in own]`.

  `own` must also be all Known (`read_known`).
- `Rvalue::FunctionPointer(fref)` is a pointer to that callee: a function id plus concrete arguments, which is
  an instance. `FunctionRef::Indirect(op)` calls whatever instance the pointer names. `IndirectC` and
  `CFunctionPointer(id)` are foreign and take no generic arguments.
- `Rvalue::TablePointer(t)` is a pointer to "the table of `env[t]`" (`Symbol::Table(concrete)`). It can be any
  concrete value. In the libraries it is always a witness [E].
- `SizeOf/AlignOf(ty)` are static. `SizeFrom/AlignFrom(garg)` give the layout of `read_generic(garg)`, and fault
  with `NoLayout` if there is none. `ConstValue(i)` needs `env[i] == Const(n)` and gives n as a usize.
- `IsSame(a, b)`: both sides must be witnesses of `program.any_trait()` (core's `Any`). The result is the
  equality of the two concrete witnesses (`expressions.rt::is_same`, `operands.rt::read_any`).
- `ReadConstant(dst, w, trait, idx)` (`denotation/constants.rt::load_constant`) follows
  `impl.constants[idx]`, an `ImplConstant`, until it ends:
  - `InStatic(id)` loads the static `id` at the destination's type;
  - `Forwarded(p, trait2, idx2)` moves to `witness := args[p]`, `trait := trait2`, `idx := idx2` and repeats;
  - `ConstParameter(p)` gives `Const(args[p])` as a usize.

  The impl's trait must match at each step.

### 2.4 `WithWitness` (opening a table)

Source: `interpreter/src/denotation/frame.rt::open`, `context.rt::extend/retract` [V].

`WithWitness(table_op, trait, terms, vars, body)` works like this:

1. Read `W = table(table_op)`. It must be a whole witness of an impl of `trait`.
2. Build a new environment, `instantiate(Generics{ parameter_count: len(old_env)+1, terms }, old_env_values ++ [W])`.
   Inside the body, indices `0..len(old_env)` are as outside, `len(old_env)` is the opened witness, and the new
   `terms` follow.
3. Append `vars` as new locals after all existing locals. Their types resolve in the new environment, and each
   must have a layout.
4. On exit the environment is restored and those locals are dropped.

It nests, so the outer environment may itself come from an earlier opening. No shipped library body contains
one [E].

### 2.5 Statics and thread locals

`Static { id, terms, ty, initial: Constant, writable }` and `ThreadLocal { terms, ty }` have 0 parameters.
Their terms evaluate in an empty environment (`context.rt::item_context`). `Constant::Table(TermIndex)` and
`Constant::Function(id, [TermIndex])` in an initializer name a table or an instance. The upstream start code
fills those in before `main` (tables README, "Limits"). In the shipped statics only Aggregate, Scalar, Repeat
and Static constants occur [E].

---

## 3. What upstream codegen does, and when

Sources: `backend/README.md`, `backend/abi/tables/README.md`, `backend/abi/layout/src/lib.rt` doc,
`backend/passes/quick-specialize/README.md`, `backend/build/specializing/src/*.rt` [V].

- **Baseline (`--baseline`, `codegen/baseline/`) shares one copy of each generic function** and reads
  everything from tables.
  - The compiler emits a recipe for each item. The runtime (`abi/tables/src/routine.rt`, written in a small
    word language, not Rattle) builds each table on first use and caches it. Tables are never freed and are
    unique, "so comparing tables is comparing addresses".
  - A function fills its slots on its first call. Its body builds nothing, unless it opens a `dyn` or calls a
    `dyn`'s generic method.
  - `abi/layout` gives shared code the layouts that are the same for all argument values, such as that of
    `Vec<T>`, and leaves out a type whose fields depend on an associated type or a parametric array length.
  - The table formats are in `abi/tables/recipes/src/format.rt`:
    - `CODE = -8`, `FIRST_SLOT = -16`, `WITNESS = ARGUMENTS = 24`, `FIRST_METHOD = -8`, `FIRST_PART = 32`;
    - a type table has `SIZE = -8`, `INFO = -16`, the niche words at -24, -32 and -40, and field offsets from
      `FIRST_OFFSET = -48` downwards.
  - A function pointer upstream is a **descriptor** (a table whose word at -8 is the code), not a bare code
    address.
- **The dev preset (default) runs `passes/quick-specialize`**, the "specializer":
  - "Given fuel, this makes copies of it for the arguments that it is called with, and inlines small
    callees." Everything below a shared call runs shared.
  - Some functions always stay shared: "One that opens or upcasts a `dyn` by `with_witness`", one with an
    unaligned access that names a part, and one with a masked load or store, a gather or a scatter. A trait
    constant reader stays shared unless the result is a scalar of up to 64 bits.
  - "Generic code behind a `dyn` or a function pointer stays shared, unless the policy `buys_exposed`." Even
    then "a `dyn`'s generic method isn't bought". When copies are bought, `main`'s thunk puts them behind
    their descriptors before `main` runs.
  - `build/specializing/src/units.rt::offered` also never offers shared generic code (`parameter_count > 0`)
    to the optimizing generator.
- **O3** (`passes/optimize/`) copies by a plan for the crate or the whole program, then runs
  `codegen/optimizing/`.
- So upstream **uses both**: monomorphic copies where fuel and policy allow, and runtime tables for everything
  else. Shared code is always needed for dyn generic methods and `with_witness`.
- **The interpreter fully instantiates** (`interpreter/src/types.rt` wraps `layout::Types`, the
  "Types whose generic arguments are all known"). It is "a reference for backends"
  (`interpreter/README.md`). Its table and function pointers are opaque symbols at random addresses, so no
  program can rely on table addresses beyond identity [V].

For the MIR->C backend this means one thing: none of upstream's table ABI is visible to MIR, so we need not
reproduce it. The interpreter's model, fully concrete and with opaque unique table pointers, is the contract.

---

## 4. What crosses crates: `.rtb` and the export

Sources: `backend/bodies/src/{bodies,mentions,stored,summary,library}.rt`, `cli/rattle/src/bodies.rt`,
`cli/rattle/src/build/kept.rt`, `backend/README.md` [V].

| File | Writer | Contents |
|---|---|---|
| `.rtb` | `rattle bodies` (`exports::write(output, …, parts)` of the full `Bodies`) | **All bodies.** `Bodies { functions: [Defined{id,name,header?,source?}], declarations: [Declared], roots, foreign, linked }`. `read_own` refuses one in which any `source` is `None`. |
| `.rtg` | `--export-output`, or `rattle export` | `bodies.export(Visible::Generic)`: only what the roots reach through visible bodies. A body is visible iff `hint.is_inline` or `parameter_count > 0`, or the function has no header (a closure). Others keep the header only. Sorted by name, roots cleared, can carry a directory. |
| `.rto` / `.rts` | object steps | Baseline and specialized x86 objects. Not usable by us. |
| `.rti` / `.rtc` | interface and check data | Not needed for codegen [I for `.rtc`'s exact role]. |

- `Defined.header` is the function without a body. It is `None` for items that nothing else can name, such as
  closures. `Defined.source = Source { function, summary }`. `Summary.references` is a fake function
  listing only the item-naming statements, with the loop depth in place of the local, and is used for
  reachability. **Ignore it for codegen. Use `source.function`.**
- Reachability (`mentions.rt`):
  - a function names its header's terms, then the references in its visible source: `Function` callees,
    `FunctionPointer`, `CFunctionPointer`, `StaticPointer` and `ThreadLocalPointer` targets, and the
    `Named` and `Impl` ids in terms, including a `WithWitness`'s terms;
  - an Impl declaration names its terms and **all its methods' functions**;
  - a Static names its terms and the `Static` and `Function` constants in its initializer.

  Note that `FunctionRef::Method` targets are reached only through the Impl declarations that the terms name.
- Whole program (`Bodies::program`): it checks that ids are unique across crates, adds **every Static as a
  root** ("A static takes up addresses, so dropping one could change what a program does"), and keeps what
  `Visible::All` reaches. The roots are `<crate>::main` plus `driver::add_crossings(...)`, the items that
  foreign code can reach (`cli/rattle/src/bodies.rt::as_one`).
- Measured [E]:

| crate | functions | generic fns | decls (Type/Impl/TL/Static) | roots |
|---|---|---|---|---|
| core | 10,149 | 3,245 | 320/4163/0/561 | 21,045 |
| alloc | 500 | 406 | 32/239/0/7 | 1,020 |
| heap | 336 | 0 | 16/4/2/14 | 39 |
| os | 53 | 9 | 6/1/1/1 | 36 |
| std | 7,328 | 3,326 | 547/3097/3/1227 | 13,953 |

  The generic counts exclude functions that failed to decode: 575 in core and 5 in std, all on `Vector`.

---

## 5. How `dyn` looks in the shipped MIR

All examples are [E], decoded from the `.rtb` copies.

- A boxed dyn is `alloc::object::BoxDyn<D>` (id `0x51fcc4b076de9e4e`): one variant `[NonNull, NonNull]`, the
  data pointer and **the table pointer**.
- **Creating one.** `std::error::impl-From-E-for-Box-dyn-Error-Drop::from` boxes `E`, then runs
  `Assign 3 (TablePointer 11)`. Term 11 is `Impl(0xe60a46e9710e8684 /*generated bundle*/, [E, p2, Part(p1,2), Part(p1,1), p1])`.
  So the table of a `dyn` is a **bundle witness** whose part 0 is the hidden concrete type, and whose further
  parts are the witnesses of its bounds (Error, Drop, …).
- **Dropping one.** `alloc::object::impl-Drop-for-BoxDyn-D::drop` loads `(data, table)` and runs
  `Call 4 Method(TablePart(table, 1), <Drop trait 13506221361873095196>, 0, [])(data)`. It then calls
  `alloc::object::free(data, table)`, which uses `SizeFrom(TablePart(table,0))` and
  `AlignFrom(TablePart(table,0))`.
- **A direct vtable.** `std::fmt::Display::impl-dyn-16::fmt(self: fat, f)` runs
  `Extract(self,0,0)`, `Extract(self,0,1)`, then `Call Method(FromTable(Copy 4), <Display trait>, 0, [])(data, f)`.
  Here the table **is** a whole Impl witness of `Display`, not a bundle. The fmt machinery reaches this
  through `&dyn Display`.
- **Any.** `core::any::outline::unproved::impl-Outline::is` runs `IsSame(FromTable a, FromTable b)`.
- **Tables before `main`.** `core::task::impl-Waker::new` runs `TablePointer(9)` (an `Impl` witness) for a
  waker vtable.

---

## 6. Recommended strategy for mir2c: full monomorphization plus closed-world tables

### 6.1 Concrete values and the evaluator (port of `layout/src/evaluate.rt` and `parts.rt`)

Represent a concrete value as a hashable Python tuple, interned:

- `('S', scalar)`, with usize folded to u64 and isize to i64;
- `('Arr', c, n)`, `('Simd', c, n)`, `('MU', c)`;
- `('Inst', type_id, (args…))`, `('Const', n)`, `('Wit', impl_id, (args…))`.

Then write these:

- `instantiate(generics, args) -> list[concrete | Err]`. It follows §2.1, with `Part` through `part()` at depth
  `max_type_depth` (128, read from the file header).
- `part(wit, k, depth)`. It follows §2.2, including `unused_terms` skipping and a memo for each outer lookup.
- `method(wit, trait, idx) -> (fn_id, args)`. It follows §2.3, with the whole-witness and trait checks.
- `impl_constant(wit, trait, idx)`. It follows §2.3, the ImplConstant chain.

### 6.2 Instances (worklist)

- **Key: `(fn_id, tuple(concrete args))`.** Use a stable mangled C name, for example
  `f_<id hex>_<short hash of args>`, and emit the readable name in a comment.
- **Roots:** `main` (0 params), every `Static` and `ThreadLocal` declaration (for their constants), and the
  crossings, if any foreign entry points matter.
- **Per instance:**
  1. Compute `env = instantiate(fn.generics, args)`.
  2. **If any entry is Err, emit a body that only aborts**: `TypeOverflow`, or `TableOverflow` when it is
     `TooComplex` and `parameter_count > 0`, matching `frame.rt::without_values`.
  3. Otherwise resolve the parameter, result and variable types, then lower the body with these rules:

| MIR | Lowering |
|---|---|
| `Ty::Term(i)` | `ctype(env[i])` |
| `Call Function(id, Known…)` | `use_instance(id, [env[i]…])` |
| `Call Method(Known(i), T, k, own)` | `method(env[i], T, k)`, then `use_instance(f, args ++ own)`. Static, no table. |
| `Call Method(FromTable(op) / TablePart(op, j), T, k, [])` | indirect call through the table's method slot (§6.3), and record the demand `(T, k)` (or `(j, T, k)`) |
| `Call Method(dyn, T, k, own≠[])` | not in the libs. Use a switch over candidate tables (§6.4), or refuse for now. |
| `FunctionPointer(fref)` | resolve the callee statically, as for calls, then take `&instance` |
| `Indirect(op)` | cast `op` to `ret(*)(param ctypes)`, taken from the destination and argument locals' concrete types (the interpreter checks they match the callee) |
| `TablePointer(t)` | `&table_of(env[t])` |
| `Constant::Table(t)` in a static | the same address in a static initializer, which needs no start code |
| `Constant::Function(id, ts)` in a static | the address of `use_instance(id, [static_env[t]…])` |
| `SizeOf/AlignOf(ty)`, `SizeFrom/AlignFrom(Known i)` | compile-time constants from the layout of the concrete type |
| `SizeFrom/AlignFrom(TablePart(op, j))` / `(FromTable op)` | `tbl(op)->parts[j]->size` / `tbl(op)->size`, with the demand recorded |
| `ConstValue(i)` | the literal n (`env[i] = ('Const', n)`) |
| `IsSame(FromTable a, FromTable b)` | `a == b` (tables are unique per concrete value) |
| `IsSame` with Known sides | a compile-time bool |
| `ReadConstant(Known i, T, k)` | static: either load the named static, or a literal for `ConstParameter` |
| `WithWitness` | none in the libs. See §6.4. |

### 6.3 Tables (one C object per concrete value that ever becomes a table)

```c
typedef struct rt_table {
    uint64_t size, align;                       /* valid if the concrete value is a type with a layout */
    const struct rt_table *const *parts;        /* demanded part indices only; NULL elsewhere */
    void (*const *methods)(void);               /* impl.methods[k] instances, for demanded k */
} rt_table;
```

- A table pointer in MIR is a `NonNull`. Emit `(void*)&tbl_<hash>`, and cast to `const rt_table*` at uses.
- Uniqueness per concrete value makes `IsSame` and equality correct. Addresses are never observable beyond
  identity (§3).
- **Run a demand-driven fixpoint, alongside the instance worklist**:
  - `tables`: every concrete value reached by `TablePointer` or `Constant::Table`.
  - `method_demand`: the pairs `(trait, k)` from `Method(FromTable)`. `part_method_demand`: the triples
    `(j, trait, k)` from `Method(TablePart(_, j))`. `part_demand`: the part indices j from any `TablePart`.
  - For each table `C` that is `Wit(impl, args)`:
    - for every demanded `(impl.trait_id, k)`, run `method(C, trait, k)`, call `use_instance`, and fill
      `methods[k]`;
    - for every demanded j with `j < len(impl.parts)`, make `part(C, j)` a table too (recursively), and fill
      `parts[j]`.
  - For a table that is a type, fill size and align from the layout.
  - Repeat until neither the tables, the demands nor the instances grow. This terminates in practice. Bound it
    with the same depth limit, and when the limit is hit, emit `rt_abort(TypeOverflow)` in that slot.
- This mirrors upstream: "The copies behind a `dyn` or a pointer build their tables before `main`". It
  over-approximates only by instantiating methods that are never called through that particular table.

### 6.4 `WithWitness` and dyn generic methods

Neither occurs in the shipped libraries [E]. For the failing-first slice, **refuse them with a clear message**.
When needed, use a closed-world switch:

- after the fixpoint, the candidates are `{C in tables | C = Wit(impl, args), impl.trait_id == T, whole}`;
- emit `if (op == &tbl_C1) { body specialized with env ++ [C1] } else if …`, with `else rt_unreachable()`.

Specializing a body can create new tables and demands, so run the fixpoint again and regenerate until it is
stable. A dyn generic method uses the same switch, with one direct call per candidate.

### 6.5 Coroutines, layouts, intrinsics

These are other topics. Layouts must be computed for concrete values. Port `abi/layout`'s concrete layout, or
reuse whatever mir2c already does for non-generic types, applied to `('Inst', id, args)`. An instance is laid
out per concrete argument list. `Repr.valid` (a range of allowed integer values) only matters for `Construct`
checks and niches.

---

## 7. What the backend needs from disk

1. The user crate's `.mir` (`rattle mir`): its functions and declarations.
2. **All seven library `.rtb` files** (core, access, alloc, os, heap, global, std): every body, plus every Type,
   Impl, ThreadLocal and Static declaration. Merge them into one id->item map. Ids are unique program-wide (as
   `Bodies::program` requires).
3. From any header: `max_type_depth` (u32 after the versions block; 128 now).
4. Not needed: `.rtg` (a subset), `.rto`/`.rts` (x86), `.rti`, `.rtc`, and `Summary.references`.

---

## 8. Measured use of generic machinery in the shipped libraries [E]

Counts are over the decodable bodies. Missing cells are 0.

| Construct | core | alloc | std |
|---|---|---|---|
| `Call Method(Known, own=0..4)` | 3574/18/361/10/2 | 104/2/3/–/– | 1052/1/21/–/– |
| `Call Method(FromTable, own=0)` | 27 | 0 | 138 |
| `Call Method(TablePart, own=0)` | 156 | 14 | 383 |
| `Call Indirect` | 54 | 0 | 5 (os: 1) |
| `TablePointer` | 7 | 0 | 12 |
| `FunctionPointer(Function)` | 0 | 0 | 15 (heap: 1) |
| `SizeFrom/AlignFrom(TablePart(_,0))` | 2/4 | 1/1 | 0/6 |
| `IsSame(FromTable,FromTable)` | 4 | 0 | 0 |
| `ReadConstant(Known)` | 5 | 0 | 0 |
| `WithWitness` | 0 | 0 | 0 |
| `Term::Part` / `Term::Apply` | 221 / 0 | 12 / 0 | 152 / 0 |
| ImplConstant kinds | `InStatic` ×50 (all crates), no `Forwarded` or `ConstParameter` | | |
| Bundle impls (trait id = own id) | 17 in total | | |
| Every `Function` call's generic args | all `Known` | | |

---

## 9. Fixes needed in mirdump and bodiesdump

1. **The `Impl` declaration is only half decoded** (`'consts?','methods?'`). Here is the full layout after the
   tag, and a working parser is in the scratch `gimpl.py::impl_decl`:

   ```
   trait u64
   generics: cu32 parameter_count, items(term)
   parts: items(cu32)
   constants: items(ImplConstant)   ImplConstant: 0 InStatic(u64) | 1 Forwarded(cu32, u64, cu32) | 2 ConstParameter(cu32)
   methods: items(u64 function, items(cu32 arguments))
   ```

   It decodes all 7,504 library impls with no trailing bytes [E]. Only `InStatic` appears in the data. Tags 1
   and 2 come from the enum order in `mir/src/item.rt`, which is [V], but no data checks them.
2. **`Statement::Vector` (tag 2) is unsupported**. 575 core functions and 5 std functions fail to decode (see
   mir-format.md §5).
3. mir2c needs an evaluator for terms (`Named`, `Impl`, `Part`, `Apply`, `Array`, `Simd`), not just the
   decoder. The current tool lowers only `parameter_count == 0` user functions.
4. Canonicalize `Usize` to `U64` and `Isize` to `I64` when keying instances or tables.

---

## 10. Open questions

- The exact order of `impl.parts` (associated types and supertrait witnesses) relative to the trait's
  declaration. A backend that only evaluates `Part(w, k)` through `impl.parts[k]` doesn't need it [I].
- Which ItemId is `program.any_trait()`, core's `Any`. It is only needed to validate `IsSame`. Without the
  check, equality is still correct.
- Whether user crates can emit `WithWitness` (dyn upcasts or opening `dyn` in safe code). Check by grepping
  user `.mir` once real programs use `dyn` and upcasting.
- The `Concrete` layout algorithm for enums with niches lives in `abi/layout/src/third_party/enum_layout/*`.
  Its port is a separate topic.
