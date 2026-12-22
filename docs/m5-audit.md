# M5 audit: what was found, and what keeps it fixed

Two review rounds went over the Windows runtime, the tuner and the drivers. Every finding below was reproduced before it was
fixed. `runtime.c` is `tests/m5/runtime.c`, which `tests/test_security.py` builds and runs.

## Paths and handles (`runtime/rattle_win_rt.h`)

A program has to see what Linux would do, or an error; never another file.

| Finding | Now | Kept by |
|---|---|---|
| `remove_dir_all`, unlink and `O_NOFOLLOW` went through a junction | the link is what they act on | `files()`, `remove_tree.rt` |
| `f.txt/.` was `f.txt`: unlink, truncate and rename acted on the file | ENOTDIR | `last_names()` in `runtime.c` |
| rmdir of `dir/.`, and rename of `dir/.` or `dir/sub/..`, acted on the folder | EINVAL, ENOTEMPTY, EBUSY | `last_names()` |
| rename of a file to `keep/` replaced the file `keep` | ENOTDIR, and `keep` is whole | `last_names()` |
| unlink and rename of `link/` acted on the junction | ENOTDIR | `last_names()` |
| `note:1` was a hidden stream of `note` | EINVAL | `last_names()` |
| `folder/nul` was the NUL device | an ordinary file; `nul` alone is still the device | `last_names()` |
| `file/x`, a removed folder's fd, `AT_EMPTY_PATH` of the current folder: wrong error | ENOTDIR, ENOENT, and it works | `last_names()` |
| asking a folder's fd for its offset started the listing again | the offset; seeks that cannot be done are EINVAL | `last_names()` |
| read or write the wrong way through an fd: EACCES | EBADF | `last_names()` |

## Arithmetic without FMA3 (`rt_fma`)

The comparison with the hardware compared the hardware with itself, because the C runtime's `fma()` uses FMA3 too. With that
turned off, `fmaf()` was one unit off for some subnormal operands: `0x007fffff * 0x3f800001 + 0x87ce2c32` gave `0x87ce2a33`, and
the exact answer rounds to `0x87ce2a32`. `rt_fma_soft` now does it in whole numbers, without the C runtime; `dispatch()` in
`runtime.c` compares 3.2 million cases with the hardware, many of them subnormal, cancelling or tiny.

## Building and running (`stage1/build.py`, `stage2/run.py`, `bin/`, `rattle-win.ps1`)

| Finding | Now | Kept by (`test_security.py`) |
|---|---|---|
| a module saved between the proof and the MIR was compiled unproved | refused, no `.exe`; also `HELPER.RT`, and through a junction | `changed()` |
| a locked file beside the source ended the build with a traceback | it is no part of the program | `locked()` |
| `--work` overwrote C files that were not its own | refused | `folders()` |
| a folder name outside the console's code page ended the build | written with `\u` | `folders()` |
| `--resume` could mix objects for this CPU into a `--portable` program | objects belong to `build.flags` | `resume()` |
| a program that still runs could not be built again | its `.exe` is moved aside | `running()` |
| `rattle-run.cmd` ran a `python.bat` of the current folder | `python.exe` or `py.exe` from `PATH` only | `wrappers()` |
| Windows' own `python.exe`, which only names the Store, was taken for Python | tried first, then `py.exe`; none: exit code 2 | `wrappers()` |
| `rattle-run.ps1` lost quotes, empty words and `007`; long arguments ended in a traceback | passed on as written; too long: exit code 2 | `wrappers()` |
| `rattle-win.ps1 crate\` wrote `.exe`, and `-Run` lost the exit code | the folder's name, the program's exit code | `wrappers()` |
| `CL` and `LINK` in the environment changed the build | not passed on | `image()` |
| `package.py` failed for a user called Admin | the name counts as a folder only | `private()` |

PowerShell itself still splits an unquoted `-a.b` or `-a:b` and takes the first unquoted `--` away. No script can see that; quote them.

## The tuner (`runtime/rattle_tune.c`, `tools/winenv.py`)

| Finding | Now | Kept by (`test_tune.py`) |
|---|---|---|
| a newer MSVC or SDK was not noticed | the folder is asked each time, for newer versions only | the cached probe stays below 1 ms |
| `start /affinity` and jobs were ignored | the plan uses the processors that the process may use | the plans |
| a Preview Visual Studio was not found | used if there is no other | |
| nothing compared `--portable` with `--tune=native` | they have to differ on a CPU with newer instructions | `modes()` |

The cache is the user's own file and is trusted as far as the rest of the user's profile. Its checksum finds a torn file, not an attack.
