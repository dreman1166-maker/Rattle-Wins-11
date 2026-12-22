# The Rattle toolchain on Windows

Rattle programs become native x64 `.exe` files with a compiler that is itself a native `.exe`. WSL is not used.

## What the PC needs

* Windows 10 or 11, x64.
* CPython 3.9 or later on `PATH` (`python.exe`, or the launcher `py.exe`).
* MSVC with a Windows SDK: the free Visual Studio Build Tools, with "Desktop development with C++".

Nothing is configured. The auto-tuner finds MSVC and the SDK; a Visual Studio developer prompt's own choice wins over it.
A Preview or Insiders Visual Studio is used if there is no other.

A built `.exe` needs nothing but Windows: it imports `kernel32.dll` only.

## Compile and run

    bin\rattle-run hello.rt                              compile, run, end with the program's exit code
    bin\rattle-run --portable --build-only -o app.exe app.rt     one .exe to give away
    bin\rattle-run --proved PROGRAM_FOLDER               check the proofs first; no .exe without a verdict
    bin\rattle-run app.rt -- first second                arguments for the program
    bin\rattle --help                                    the compiler itself, one step at a time
    bin\rattle tune                                      what the tuner found, as JSON

`rattle-win.ps1 app.rt [-Run] [-Portable] [-OutDir DIR]` does the same from PowerShell.

In PowerShell, quote a word such as `'-a.b'` or `'-a:b'`, and `'--'`: PowerShell splits the first two, and takes the last away,
before any script sees them.

`--work DIR` has to be a new or empty folder, or one of an earlier run. Files are overwritten there.

### `--tune=native` and `--portable`

`--tune=native` is the default. It compiles for this PC's CPU, with AVX2 if it has it. On a CPU without those instructions the
program says so and ends with exit code 105.

`--portable` compiles for every x64 PC. At startup the program looks for FMA3 and POPCNT and uses them if they are there;
the results are the same bits either way.

### What `--proved` says

`rattle.exe` checked the program's theorem. That theorem is about the Linux executable, which is kept as `NAME.verdict`.
The `.exe` is made from the same source by `tools/cgen.py` and MSVC, which no theorem covers. If a file that the program may be
made of changes while it is compiled, nothing is built.

## The auto-tuner

`runtime/rattle_tune.c` asks the CPU and Windows for cores, caches, instructions, memory, drives, MSVC and the SDK. It
keeps the answer in `%LOCALAPPDATA%\rattle-win\tune-v1.bin`, and reads it back in less than 1 ms. It asks again when:

* the CPU, the memory or the Windows build is another one;
* the remembered MSVC or SDK is gone, or a newer one is beside it;
* a Visual Studio was installed or removed.

How many jobs run at once follows from the memory that is free at that moment, and from the processors that this process may
use. From 1 to 12 GB of memory are always left to the rest of the PC. `rattle tune --refresh` asks everything again, `--live` does so
and writes nothing.

## A folder for another PC

    python stage1/build.py --portable --shims bridge/antt-win/antt.shims --link ANTT.lib rattle MIR/rattle.mir out/toolchain @MIR/order.txt
    python tools/package.py OUTDIR                       add --proofs for `rattle-run --proved` (3 GB more)

The folder can be moved and renamed. `package.py` looks into every file for the names of the PC, the user and their folders, and
fails if it finds one. It writes `SHA256SUMS`, and puts `LICENSE`, `NOTICE` and `notices/` (the licenses of all that is linked) beside it.

### A release

    python tools/package.py --release RELEASE_DIR --url https://WHERE/IT/WILL/BE OUTDIR

`RELEASE_DIR` gets `rattle-win-x64.zip`, `install.ps1` and `SHA256SUMS.txt`, all three to be put at that address. Then this installs it, in
PowerShell and without administrator rights, into `%LOCALAPPDATA%\Programs\rattle-win`, and adds its `bin` to the user's `PATH`:

    irm https://WHERE/IT/WILL/BE/install.ps1 | iex

`install.ps1` checks the `.zip` against `SHA256SUMS.txt`. Without `--url` it installs from its own folder. Its first lines say what can be set.

## Tests

`COMPILER` is a `rattle.exe`, and `HOME` a folder as in `../stage2/README.md`.

    python tests/test_tune.py COMPILER HOME              the tuner, and both ways to compile
    python tests/test_security.py COMPILER HOME          every finding of m5-audit.md
    python tests/run_native.py COMPILER LIB              m1 to m4 and multicrate
    python tests/run_fast.py [--portable]                the same through cgen.py, after run_native.py
    python tests/test_release.py COMPILER HOME           the .zip, its licenses and checksums, and install.ps1
    python tests/test_wrong_proof.py COMPILER HOME       wrong proofs are refused
