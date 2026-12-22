# antt-win: antt as a native x86_64-pc-windows-msvc static library

Purpose: a Windows MSVC link can join the mir2c-generated C of the compiler to antt through the same
`extern "C"` shim symbols that the Linux image exports. `antt_bridge.lib` holds antt, its facade
(`rattle/compiler/antt-facade`) and the 141 `#[no_mangle] extern "C"` wrappers that `rattle shims`
writes for the compiler's `antt` crate (`antt.shims`), built for `x86_64-pc-windows-msvc`. It has no `main`
and no allocator of its own (Rust's std allocator is the system one; the Linux image's `allocator.rs` and
x86 `memory.rs` are musl-only and are not part of it).

Upstream is untouched. Every source change is `windows.patch` (paths relative to the LF export `src-lf`);
every change adds a `cfg(windows)` branch or a new Windows-only file, and Linux builds the same code as before
(the patch removes one line, which it puts back under `#[cfg(unix)]`).

## Files

| file | what |
| --- | --- |
| `build.sh` | reproducible build from a clean `src-lf` export; idempotent; installs nothing |
| `windows.patch` | unified diff against `src-lf` (apply with `patch -p0` in a tree laid out as `antt/`, `rattle/`) |
| `antt.shims` | the generated shim source (`rattle shims`), 141 shims; `gen-shims.sh` regenerates it byte for byte |
| `count-symbols.py` | lists the `rattle_shim_*` symbols of a `.lib` or `.a` from its archive index |
| `smoke/smoke.c`, `smoke/run-smoke.ps1` | the Windows smoke test: MSVC compile, link, run |
| `smoke/smoke-linux.rs`, `smoke/run-smoke-linux.sh` | the Linux counterpart, and the byte comparison |

What the patch changes (all under `antt/` unless noted):

* new crate `crates/antt-winlibc`: the dozen `libc` calls that antt makes, for Windows, with `libc`'s names and
  types, declared against kernel32 (there is no `windows-sys` in antt's `Cargo.lock`). `mmap`/`mprotect`/`munmap` are
  `VirtualAlloc(MEM_RESERVE)`/`MEM_COMMIT`/`VirtualFree`; a read-write `MAP_NORESERVE` mapping (antt-values and the
  judge's tables, "committed as they are touched" on Linux) is reserved, and a vectored exception handler commits
  256 KiB at the first touch of a page; `getrlimit` says unlimited; `madvise` says no (antt then zeroes by hand);
  `signal`/`raise`/`_write`/`_exit` are the C runtime's and `TerminateProcess`; `kill(pid, 0)` is `OpenProcess`.
* `antt-appendvec`, `antt-values`, `kernels/judge`, `antt-process-sys`: a Windows-only dependency and one line,
  `#[cfg(windows)] use antt_winlibc as libc;` (an explicit `use` shadows the extern-prelude `libc`, so no other line changes).
* `antt-meter`, `antt-elab` (`interface.rs`, `session/below.rs`), `rattle/compiler/antt-facade` (`interface.rs`):
  `std::os::unix::fs::FileExt` and `MetadataExt` get Windows counterparts (`seek_read`; creation time for the inode).
* new `rattle/compiler/antt-facade/Cargo.toml` and `rattle/bootstrap/image-win/{Cargo.toml,lib.rs}`: the facade as a
  Cargo crate (upstream builds it with Bazel or the image's manifest) and the `staticlib` crate that includes `antt.shims`.
  `/proc` metering (`antt-meter`, `antt-text/pool.rs`, `session/checking.rs`) needed no change: on Windows those reads fail
  and their callers already take "no answer".

## Build (WSL, distro kali-linux)

```
bash /mnt/e/agent-sandbox/rattle-win/bridge/antt-win/build.sh                  # the Windows .lib
bash /mnt/e/agent-sandbox/rattle-win/bridge/antt-win/build.sh --linux-smoke    # and the Linux smoke harness + symbol set
```

Defaults: `SRC=~/rattle-host-probe/src-lf`, `WORK=~/rattle-host-probe/antt-win/build`,
`OUT=/mnt/e/agent-sandbox/rattle-win/out/antt-win`, where `smoke\run-smoke.ps1` looks for it. The `.lib` is 115 MB
(fat LTO of antt and Rust's std), so it stays out of git (`out/` is in `.gitignore`). A build into another `OUT`, e.g.
`OUT=$WORK/out`, is installed by copying the two files:

```
cp ~/rattle-host-probe/antt-win/build/out/{antt_bridge.lib,native-static-libs.txt} /mnt/e/agent-sandbox/rattle-win/out/antt-win/
```

Under the hood the one Cargo command is
`cargo rustc --release --offline --lib --target x86_64-pc-windows-msvc -- --print native-static-libs`
(toolchain nightly-2026-08-15 from `rust-toolchain.toml`) in `rattle/bootstrap/image-win`. Two things
`build.sh` adds because WSL has no `cc`: host build scripts (libc, serde_json, antt-elab's `build.rs`) are linked by
rust-lld against the installed glibc's `crt1.o`/`libc.so` (`-Zhost-config`), and the musl target uses rust-lld as its linker.
`trim-paths` and `cargo-features` are dropped from the manifest: with `trim-paths`, antt-elab's `build.rs` cannot find
`../antt-bytes/src/hash.rs`. Everything else of the image's profile is kept (`lto = "fat"`, `codegen-units = 1`,
`overflow-checks`, `antt-appendvec` debug assertions). A cold build takes about 25 minutes (fat LTO is single-threaded).

## Link (Windows)

`cargo rustc ... --print native-static-libs` reports (stored beside the `.lib` as `native-static-libs.txt`):

```
kernel32.lib ntdll.lib userenv.lib ws2_32.lib dbghelp.lib /defaultlib:msvcrt
```

The Rust objects ask for the DLL form of the C runtime (`msvcrt.lib`, `vcruntime.lib`). The Build Tools installed here
(MSVC 14.50.35717) have no `vcruntime.lib` and no `oldnames.lib`, so the link uses the static runtime that is installed:

```
cl /nologo /MT /O1 smoke.c /link antt_bridge.lib <the libs above, minus msvcrt.lib> ^
   /NODEFAULTLIB:msvcrt.lib /NODEFAULTLIB:vcruntime.lib /NODEFAULTLIB:oldnames.lib libcmt.lib libvcruntime.lib
```

`powershell -File smoke\run-smoke.ps1` does exactly that (with `LIB`/`INCLUDE` as in `rattle-win.ps1`) and runs the program.
The compiler's own link needs the same recipe, with its C compiled `/MT`.

## Symbols

| set | count |
| --- | --- |
| `rattle_shim_*` in `antt.shims` (what the Linux image's `main.rs` includes) | 141 |
| defined by `antt_bridge.lib` (Windows, via `count-symbols.py` on the archive index) | 141 |
| defined by the Linux musl static library of the same sources | 141 |

The Windows and Linux sets are identical name for name (`cmp` of the two sorted lists). They are 125 functions of the
facade plus 16 `Drop` shims. The compiler reaches 136 of them: the Stage-1 census of `rattle.mir` (202 crates,
`tools/mir2c.py --census`) refuses exactly 136 functions, all `call to None: no body`, all `antt::facade::*`, and every one
is a shim here. The other 5 are `Drop` shims the compiler never calls (`Files`, `Level`, `Levels`, `Signature`, `Term`).
The Linux *image* itself (`steps.sh build_image`) was not built: it needs `rattle.imports` from a full prover compile.

## Smoke test

`smoke.c` calls 32 of the shims over the plain C ABI (handles, `&str` in and out, `Slice` returned by value, name lists,
a module defined through the packer, and two whole `check` runs: one accepted on 2 threads, one refused on 1).
`smoke-linux.rs` makes the same calls of the same symbols in a musl executable. stdout is switched to binary mode so that
both write the same bytes. Result (`cmp` says byte-identical, sha256 ed4ba3a1aacc0a83dfeeab6267104fbf74f5694c4d807e48f1303bdcce010ce3):

```
handles: path=ok term=ok level=ok
binds_elsewhere: 1
arguments: 1 [b]
binders: 1 [x]
parsed: parts=3 kind0_nonzero=1
check: accepted=1 errors=0
refused: accepted=0 errors>0=1
  first error: expected type `Type 0`, but this has type `Type 1`
done
```

## Known gaps

* It is tested by the smoke test and by the compiler's proving steps (`../../stage2`). antt's own test suite was not built or run on Windows (its tests use symlinks, `/proc` and Unix FileExt).
* No resource limits on Windows: `getrlimit` says unlimited, so antt's address-space sizing and `ulimit -v` behaviour are not exercised.
* `madvise` is a no-op, so tables given back are zeroed by hand (slower, and the pages stay committed).
* Lazy commit: at most 8192 live read-write NORESERVE mappings are watched (beyond that a mapping is committed whole); `munmap` releases a whole mapping only.
  The exception handler is process-wide and sees every access violation first; it commits only inside ranges it reserved.
* `/proc` metering (memory watchdog, cgroup limits, `statm`) returns "no answer" on Windows, so the watcher thread has nothing to watch.
* The artifact cache: antt identifies its build by the GNU build id of its ELF file. On Windows it takes the hash that `link /Brepro`
  writes into the image instead. A program linked without `/Brepro` (the smoke test) has none: antt then reports the build as unidentified
  and never reuses a cache entry, though checks still run. A step of the compiler that reads another step's parts needs the id.
* `exit_where_memory_ran_out` hooks SIGABRT through the C runtime; Rust's abort on Windows is a fast-fail, not SIGABRT, so that hook is unlikely to fire.
  `no_huge_pages` and `is_a_background_job` do nothing. `pid_alive` uses `OpenProcess`.
* No allocator replacement: the Linux image's custom allocator and its x86 `memcpy`/`memset` are not included.
* Dynamic CRT (`/MD`) cannot be linked on this machine (no `vcruntime.lib`); the static CRT is used.
* `.lib` size: 115 MB; `/OPT:REF` in the final link drops what is unused.
