# Notices for this package

`bin/rattle.exe` and the library under `tools/` and `toolchain-home/` are made from Rattle, commit
3237c1496bb7566637d2bacf51c67d8c984d4e56, and hold the work below. Each file here is as its project has it. This is the set
that upstream's `rattle/bootstrap/notices.sh` gathers for the Linux executable, for what the Windows one links.

| Part | Files |
|---|---|
| Rattle's own license and notice | `upstream-LICENSE`, `upstream-NOTICE` |
| The compiler and its library, and the work that they adapt | `rattle/` |
| AnTT, and the work that it adapts. These also cover AnTT's libraries, which are not linked. | `antt/` |
| The model of x86, whose table of system calls the checked logic has | `x86-model/` |
| The standard library of rustc 1.99.0-nightly (d453bdd8f 2026-08-14), for x86_64-pc-windows-msvc | `toolchain/` |

The musl and libunwind texts in `rattle/bootstrap/` are of the Linux executable, and of those that `--proved` keeps as `NAME.verdict`.
The C runtime in `bin/` and in the programs that `rattle-run` builds is Microsoft's, linked by the MSVC that is installed.

## Crates

Each has a folder in `crates/`. The versions are those of AnTT's `Cargo.lock`, and of Rust's standard library.

| Crate | Version | License |
|---|---|---|
| compiler_builtins | 0.1.160 | MIT AND Apache-2.0 WITH LLVM-exception AND (MIT OR Apache-2.0) |
| hashbrown | 0.17.1 | MIT OR Apache-2.0 |
| itoa | 1.0.18 | MIT OR Apache-2.0 |
| memchr | 2.8.3 | Unlicense OR MIT |
| num-bigint | 0.4.6 | MIT OR Apache-2.0 |
| num-integer | 0.1.47 | MIT OR Apache-2.0 |
| num-traits | 0.2.19 | MIT OR Apache-2.0 |
| rustc-demangle | 0.1.28 | MIT/Apache-2.0 |
| serde | 1.0.229 | MIT OR Apache-2.0 |
| serde_core | 1.0.229 | MIT OR Apache-2.0 |
| serde_json | 1.0.151 | MIT OR Apache-2.0 |
| zmij | 1.0.23 | MIT |
