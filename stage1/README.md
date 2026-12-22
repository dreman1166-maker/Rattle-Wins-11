# Stage-1: the Rattle compiler as a native Windows program

`rattle.exe` and `bootstrap.exe` here are the upstream compiler's own MIR, lowered to C by `tools/cgen.py`
and compiled with MSVC. They run without WSL. They still write what the Linux compiler writes (Linux is
their target); Stage-2 (`../stage2`) builds them with themselves, and proves and runs programs. As in the rest of this repository,
nothing here is covered by a proof.

| file | what it does |
|---|---|
| `../tools/cgen.py` | whole-program MIR -> typed C in many translation units, over `mir2c.py`'s monomorphizer |
| `../runtime/rattle_fast.h`, `rattle_fast_rt.c` | what that C is compiled against; wraps `rattle_win_rt.h` |
| `build.py` | `cgen.py`, then parallel `cl /MT` (as many as free memory allows), then the link |
| `selflower.py` | runs a compiler over its own 202 crates: interface, codegen-interface, bodies, mir |
| `compare.py` | compares two such runs byte for byte |
| `../tests/run_fast.py` | the m2, m3 and m4 programs through `cgen.py` |

## Inputs

* `MIR`: a folder with `bootstrap.mir`, `rattle.mir`, `order.txt` (the crates below `compiler/cli/rattle`,
  dependencies first) and each crate's `NAME.bodies`, all from the Linux compiler.
* `TREE`: upstream's `compiler/`, `library/` and `build/compiler/` (its three generated sources) with symlinks
  followed and LF line ends, and `lib/` with the `.rti` and `.rtc` files of `~/.rattle/lib`. Both systems need the
  same bytes.
* `out/antt-win/antt_bridge.lib`, from `bridge/antt-win`.

## Run

    python stage1/build.py bootstrap MIR/bootstrap.mir out/stage1/bootstrap @MIR/order.txt
    python stage1/build.py --shims bridge/antt-win/antt.shims --link out/antt-win/antt_bridge.lib \
        rattle MIR/rattle.mir out/stage1/rattle @MIR/order.txt
    # on Linux
    python3 stage1/selflower.py ~/.rattle/bin/rattle TREE REF
    # on Windows
    python stage1/selflower.py out/stage1/rattle/rattle.exe TREE OUT
    python stage1/compare.py REF OUT

`RATTLE_WIN_TRACE=1` makes a panic or fault print its stack as offsets into the image, and names each system
call that has no Win32 counterpart (`statx`, for which std falls back to `newfstatat`, and `lstat`).

`RATTLE_WIN_ARGS=FILE` gives a program further arguments, one on each line of a UTF-8 file, for command lines longer
than the 32767 characters that Windows allows.

## Result (2026-12-22, upstream 3237c149)

| compiler | steps that ran | files identical to Linux |
|---|---|---|
| `rattle.exe` | 808 of 808 | 1010 of 1010 (154,984,141 bytes) |
| `bootstrap.exe` | 606 of 808 | 606 of 606; upstream's bootstrap compiler has no `bodies` step and says so |

## Limits

* Only the four steps above are compared here. `../stage2` compares the others, those that prove among them.
* `sched_getaffinity` counts the processors of the process's own group, at most 64.
