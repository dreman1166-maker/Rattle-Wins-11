# Working with this repository

Rattle-Wins-11 makes [Rattle](https://github.com/anthropics/rattle) a native Windows program. Rattle's own source is not here; how to
write Rattle or AnTT is in the `skills/` folder of that repository. Neither is Rust, Lean or Agda.

| To do | Read |
|---|---|
| compile, run, package | [docs/windows-toolchain.md](docs/windows-toolchain.md) |
| build the compiler from its MIR | [stage1/README.md](stage1/README.md) |
| build it with itself, prove, compare with Linux | [stage2/README.md](stage2/README.md) |
| change the runtime, the tuner or a driver | [docs/m5-audit.md](docs/m5-audit.md): what went wrong before |

## Rules

- The runtime gives a program what Linux would, or an error. It never acts on another file than the one that was named.
- `tools/cgen.py` writes the same C in every run, and builds use `/Brepro`: the compiler has to rebuild itself byte for byte.
- `.rt`, `.antt` and `antt-project.json` files have LF line ends (`.gitattributes`). They are hashed and compared.
- `out/` and `mir/` are not in git, and hold Linux references that cannot be made again without a Linux toolchain. Do not clean them.
- Do not edit the files in `notices/`, except its `README.md`: they are as their projects have them.
- What is linked into `rattle.exe` has to have its license in `notices/`.

## Tests

`COMPILER` is a `rattle.exe` built with `--portable`, and `HOME` a folder as in `stage2/README.md`.

    python tests/test_security.py COMPILER HOME      half a minute; after any change to runtime/, bin/, stage1/build.py or stage2/run.py
    python tests/test_tune.py COMPILER HOME          ten seconds; run it alone, it measures time
    python tests/test_release.py COMPILER HOME       half a minute; after any change to tools/package.py or install.ps1
    python tests/run_native.py COMPILER LIB          minutes; then tests/run_fast.py, also with --portable

After a change to `runtime/`, `tools/` or `stage1/`, rebuild the compiler and run `stage2/selfhost.py` too.
