# Stage-2: the Rattle compiler builds itself on Windows, and proves there

The native `rattle.exe` of Stage-1 lowers its own source; `tools/cgen.py` and MSVC make the next `rattle.exe` from that.
The two are the same file, byte for byte. That compiler then runs every step of upstream's, the proving ones too, and
writes what the Linux compiler writes. Nothing here uses WSL, except to make a new Linux reference.

| file | what it does |
|---|---|
| `selfhost.py` | a native `rattle.exe` builds the next `rattle.exe` and `bootstrap.exe` |
| `run.py` | upstream's `rattle-run` for Windows: one program to a native x64 `.exe`, `--unproved` or `--proved`, and runs it |
| `provelib.py` | checks the logic and proves the standard library: `logic`, `contracts`, `theorem`, `typing` |
| `prove.py` | all the proving steps on a set of programs, and `mir` and `interpret` |
| `objects.py`, `libmir.py` | the `object` step on the compiler's own crates; the `mir` step on the library's |
| `twin.py` | a test copy of `rattle.exe` that signs its files as the Linux build does (below) |
| `same.py` | compares two folders byte for byte; an empty or partial run fails |
| `programs.py` | the Linux executables that theorems are about, against native ones of the same programs |
| `launch.py` | runs a step whose command line is longer than Windows allows |

## Run

`TREE` and `MIR` are as in `../stage1/README.md`. `HOME` has `toolchain/` as in `~/.rattle`, with symlinks followed, and in
`toolchain/root/library` upstream's sources, specs and proofs of the library.

    python stage2/selfhost.py out/stage1/rattle/rattle.exe TREE LOW out/stage2 out/antt-win/antt_bridge.lib
    python stage1/compare.py REF LOW
    python stage2/provelib.py out/stage2/rattle/rattle.exe HOME      # once for each build of the compiler
    python stage2/run.py --proved PROGRAM
    python tests/run_native.py out/stage2/rattle/rattle.exe TREE/lib
    python tests/test_wrong_proof.py out/stage2/rattle/rattle.exe HOME

`provelib.py` has to run again for each build: antt takes the parts of a lower step only from the same build of itself.

## Comparing proofs with Linux

antt signs its files with a hash of its sources and its linker's build id, and hashes the signature along with the contents.
So no two builds write the same bytes, not even two on Linux. `twin.py` copies `rattle.exe` and puts the Linux build's
signature (84 bytes) in the place of its own. The files that this copy writes have to be the Linux files exactly, with
nothing left out of the comparison. Use the copy for that alone: the signature is what keeps one build from trusting
another's files.

## Result (2026-12-22, upstream 3237c149)

| check | result |
|---|---|
| Stage-2 `rattle.exe` and `bootstrap.exe` against Stage-1's | the same files |
| the compiler's 202 crates, lowered by itself | 1010 of 1010 files identical to Linux |
| `object` on 210 crates, and the `bodies`, `imports` and `link` of bootstrap, at the default level and at `-O3` | 213 of 213 files identical to Linux, each |
| the logic and the library's 7 crates, proved | every step passed, 922 s beside other jobs |
| the library's proof files, of the twin | 36 of 36 identical to upstream's own (`core`'s were not at hand; the 6 others rest on them) |
| 110 programs through all proving steps, of the twin | 2329 of 2329 files identical to Linux (1.9 GB): 101 verdicts, 9 refusals |
| `tests/run_native.py` (m1 to m4, multicrate) | 78 of 78, and their MIR identical to Linux |
| `tests/run_fast.py` | 74 of 74 |
| `tests/test_args_file.py`, `tests/test_wrong_proof.py` | 14 of 14, 4 of 4 |

The object files were identical only after a fix: Stage-1 had given an enum's index where Rust gives its declared
discriminant (`tests/m4/enum_discriminants.rt`), and its compiler chose wrong jump instructions.

## Limits

* The compiler still targets Linux: `object`, `link` and `verdict` write ELF files. A native `.exe` is made from the MIR.
* So `--proved` says that the program's theorem was checked, and that theorem is about the Linux executable, which is kept as
  `NAME.verdict`. No theorem covers `tools/cgen.py`, MSVC, the Windows runtime, or `rattle.exe` itself as built here.
* `programs.py` has compared 2 proved programs with their Linux executables.
* `rattle-win.ps1`, `tests/run-tests.ps1`, `tests/linux_ref.py` and `bridge/antt-win/build.sh` still need WSL. The Linux
  references are in `out/`, which is not in the repository.
