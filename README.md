> [!IMPORTANT]
> **Attribution, please read first.** I, Dre (dreman1166-maker), did **not** write the Rattle language or any of the upstream Rattle source code.
> Rattle was created at **Anthropic PBC** by **Sujay Jayakar** (@antsujay), **Ben Driscoll** ([benjamindriscoll.com](https://benjamindriscoll.com)) and **Rohan Yadav** ([rohany.github.io](https://rohany.github.io)).
> The full source of Rattle came directly from <https://github.com/anthropics/rattle?tab=Apache-2.0-1-ov-file>, under the Apache License 2.0. Upstream's LICENSE and NOTICE are kept intact.
> The **only** thing this repository does is port Rattle from Linux-native to a fully native Windows backend, so it compiles and runs natively for Windows users.
> Contributors to the Windows-native port: **Claude** and **Grok**.

[![CI](https://github.com/dreman1166-maker/Rattle-Wins-11/actions/workflows/ci.yml/badge.svg)](https://github.com/dreman1166-maker/Rattle-Wins-11/actions/workflows/ci.yml)

# Rattle-Wins-11

A Windows-native edition of [Rattle](https://github.com/anthropics/rattle), the Rust-like language whose contracts and proofs are
written in AnTT. Programs become native x64 `.exe` files, and the compiler is one itself. WSL is not used.

The full source of Rattle came from <https://github.com/anthropics/rattle> (Apache-2.0), at commit `3237c149`. This repository
holds what makes it a Windows program: the translation to C, the runtime, the drivers, the tests, and a patch for AnTT. It is not
a release of Anthropic's.

> [!WARNING]
> Rattle is a research preview and is not security audited, and neither is this edition. Do not use it to run or to verify
> untrusted code.

## Install

A release is `rattle-win-x64.zip`, `install.ps1` and `SHA256SUMS.txt`, on the [Releases page](https://github.com/dreman1166-maker/Rattle-Wins-11/releases). In PowerShell:

    irm https://github.com/dreman1166-maker/Rattle-Wins-11/releases/download/v0.1.0-win/install.ps1 | iex

Or run `install.ps1` in a folder that has all three. It needs no administrator rights. To compile, the PC needs Windows 10 or 11 for
x64, CPython 3.9 or later, and MSVC with a Windows SDK (the free Visual Studio Build Tools).

## Use

    rattle-run.cmd hello.rt                                 compile and run
    rattle-run.cmd --portable --build-only -o app.exe app.rt    one .exe for every x64 PC
    rattle-run.cmd --proved PROGRAM_FOLDER                  check the proofs first (needs a package made with --proofs)

[docs/windows-toolchain.md](docs/windows-toolchain.md) has the rest: options, the auto-tuner, how to make a package and a release.

## What is and is not proved

`--proved` checks the program's theorem with `rattle.exe`. That theorem is about the Linux executable, which is kept beside the
`.exe`. The `.exe` is made from the same source by `tools/cgen.py` and MSVC, which no theorem covers.

What was tested instead: `rattle.exe` builds itself again byte for byte, and the files it writes are the same as those of the Linux
compiler. [stage2/README.md](stage2/README.md) has the numbers.

## Folders

| Folder | Contents |
|---|---|
| `bin/`, `rattle-win.ps1`, `install.ps1` | what a user starts |
| `tools/` | MIR to C, the tuner's Python side, `package.py` |
| `runtime/` | the Windows runtime and the auto-tuner |
| `stage1/`, `stage2/` | building the compiler, and building it with itself; proving and running programs |
| `bridge/antt-win/` | AnTT as a Windows library |
| `tests/`, `docs/`, `examples/` | |
| `notices/` | licenses of the work that a package holds |

## License

Apache License 2.0: [LICENSE](LICENSE), [NOTICE](NOTICE), and [notices/README.md](notices/README.md) for the work of others.
