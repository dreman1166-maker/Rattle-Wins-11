# System calls, intrinsics and the runtime: Linux upstream and a Win32 plan

Upstream: anthropics/rattle at 3237c149, read from the blob-less clone `E:\agent-sandbox\rattle-src` with
`git show HEAD:<path>` only. No checkout was made. Upstream paths below are relative to the repo root.

Labels: **[V]** means I read it in upstream source, or confirmed it on this machine (DLL exports, rtb bytes).
**[I]** means inferred, or a design proposal for the Win32 port.

---

## 0. Summary

1. **[V]** A `#[system_call = "name"]` function has no body. `compiler/lower/src/emitter/calls.rt` turns a call to it into
   `Rvalue::Intrinsic(Intrinsic::SystemCall(name), operands)`. The x86 backend calls a runtime routine `_<name>`, whose
   symbol is `Runtime::SystemCall(ItemId::root(name))`
   (`compiler/backend/codegen/optimizing/lowering/src/intrinsic/routine.rt`, `.../baseline/src/intrinsic.rt`).
   The routine moves `rcx` to `r10`, zero-extends any `u32` argument, runs `syscall` with the number from
   `compiler/backend/runtime/src/calls.rt`, and returns `rax` (`runtime/src/lib.rt::system_call`).
   - Return values: a result from -4095 to -1 is minus a **Linux** errno. std decodes it with `if answer < 0 { Err(Errno(-answer as u16)) }`
     (`library/third_party/rust/std/src/io.rt::decode`).
   - **The Win32 shim has to return Linux errno numbers.** `io::Error`'s kind and its text come from those numbers.
2. **[V]** The operands are exactly the parameters that std declares. Every path-taking call has **extra trailing
   `*_size` operands**, one per path, after the kernel's own arguments. Each size counts the path's terminating NUL.
   The kernel ignores them (they land in `r8`/`r9`/the stack), but they are real MIR operands. Two calls have 7 or more:
   `renameat2` (7) and `getxattrat`/`setxattrat` (8).
3. **[V]** Paths are already NUL-terminated UTF-8 byte strings of less than 4096 bytes (`std/src/fs/path.rt::Terminated`).
   std refuses a path with an interior NUL, or one that is too long, by passing the empty string `"\0"` and expecting a
   failure. It then reports its own error, so **an empty path must fail with ENOENT**.
4. **[V]** In the prebuilt rtbs, `std.rtb` holds 301 distinct system-call names and `core.rtb` holds only `report`.
   alloc, os, heap, global and access hold **none**. They use only the intrinsics `map_pages`, `unmap_pages`,
   `remap_pages`, `wait`, `wake` and `spawn` (method in section 9).
5. **[V]** Arguments and environment are **not** read through system calls. They come through the static
   `_input_bounds` (ItemId **2001**), which MIR reaches as `Rvalue::StaticPointer(2001)`. The Win32 start code has to
   build that block (section 4).
6. **[V]** Abort codes. `Statement::Abort(UserAbort=0)` goes to `_panic` (`ud2`, SIGILL, shell status **132**). Every
   other `AbortKind` (StackOverflow=1, HeapOverflow=2, TypeOverflow=3, TableOverflow=4) goes to `_overflow`
   (`int3; ud2`, SIGTRAP, status **133**). `compiler/test-harness/run.sh` expects `aborted=132`.
7. **[V]** `WaitOnAddress`, `WakeByAddressSingle` and `WakeByAddressAll` are **not exported by kernel32.dll** on this
   machine. They are exported by kernelbase.dll. `ProcessPrng` (bcryptprimitives.dll), `SystemFunction036`
   (advapi32), `CommandLineToArgvW` (shell32) and all of Winsock (ws2_32) are not in kernel32 either.

---

## 1. Where things live upstream

| What | Path |
|---|---|
| std's syscall declarations, used internally | `library/std/src/intrinsics.rt` (224 lines, read in full) |
| std's public raw wrappers, generated, all ~300 calls | `library/std/src/os/linux.rt` (6629 lines; `mod raw` at line ~5757; `exit_group`, `getxattrat`, `setxattrat` at the top) |
| core / alloc / os intrinsics | `library/core/src/intrinsics.rt`, `library/core/src/operations.rt`, `library/alloc/src/intrinsics.rt`, `library/os/src/intrinsics.rt` |
| core's `report` syscall | `library/third_party/rust/core/src/panicking.rt` (`#[system_call = "report"] unsafe fn report_bytes(start: *const u8, size: usize) -> isize`) |
| Allocator interface | `library/global/src/lib.rt` (`unsafe extern "Rattle" { allocate, deallocate, allocate_zeroed, reallocate }`), `library/alloc/src/alloc/program.rt` (`global_allocator!` uses `#[unsafe(defines(...))]`), `library/heap/src/mapping.rt` |
| Lowering of intrinsics into MIR | `compiler/lower/src/emitter/calls.rt` (`intrinsic`, `operation_named`, `rvalue_named`) |
| MIR enums | `compiler/mir/src/operator.rt` (`Intrinsic`), `compiler/mir/src/rvalue.rt` (`Rvalue`), `compiler/mir/src/body.rt` (`Statement`, `AbortKind`) |
| x86 lowering of intrinsics into runtime calls | `compiler/backend/codegen/baseline/src/intrinsic.rt` (lines ~259-275), `compiler/backend/codegen/optimizing/lowering/src/intrinsic/routine.rt` |
| Runtime: syscall table | `compiler/backend/runtime/src/calls.rt` (`CALLS: &[(name, number, narrow_bits)]`) |
| Runtime: routines | `compiler/backend/runtime/src/{lib,futex,pages,thread,launch,inputs,report,slots,vdso,linux}.rt` |
| Runtime contract (prose) | `compiler/backend/refinement/DETAILS.md` |
| ItemIds | `compiler/base/src/item.rt` |

---

## 2. MIR encoding of the relevant nodes [V]

All tags are the `#[derive(Pack)]` declaration order. The local `tools/mirdump.py` already matches them.

`Intrinsic` (`compiler/mir/src/operator.rt`):

| tag | variant | tag | variant |
|---|---|---|---|
| 0 | Wide(WideOp, Ty) | 14 | WithExposedProvenance |
| 1 | FunnelShl | 15 | **MapPages** |
| 2 | FunnelShr | 16 | **UnmapPages** |
| 3 | Select(Ty) | 17 | AtomicLoad(Ordering, Ty) |
| 4 | Repeat(Ty) | 18 | AtomicStore(Ordering, Ty) |
| 5 | BlackBox(Ty) | 19 | Swap(Ordering, Ty) |
| 6 | Transmute(Ty, Ty) | 20 | CompareExchange(Ordering, Ty) |
| 7 | Prefetch | 21 | Fetch(BinaryOp, Ordering, Ty) |
| 8 | SpinLoop | 22 | Fence |
| 9 | Offset | 23 | **Spawn** |
| 10 | Distance | 24 | **Wait** |
| 11 | Addr | 25 | **Wake** |
| 12 | WithAddr | 26 | **SystemCall(name)**: the name is `write_counted`, a u32 LE length and then ASCII bytes |
| 13 | ExposeProvenance | 27 | **RemapPages** |

- `Ordering`: 0 = AcquireRelease, 1 = SeqCst. A name ending in `_seq_cst` gives SeqCst.
- `Rvalue` tags: 25 = `StaticPointer(ItemId u64)`, 26 = `ThreadLocalPointer(ItemId)`, 27 = `Intrinsic(Intrinsic, List<Operand>)`.
- `Statement` tag 15 = `Abort(AbortKind)`. `AbortKind` is one byte: 0 UserAbort, 1 StackOverflow, 2 HeapOverflow,
  3 TypeOverflow, 4 TableOverflow.
- `"abort"` lowers to `Statement::Abort(UserAbort)`. `"heap_overflow"` lowers to `Statement::Abort(HeapOverflow)`.
  `"inputs"` lowers to `Rvalue::StaticPointer(ItemId::input_bounds())`, and `ItemId::input_bounds()` is
  `ItemId::from_bits(2001)`. (`input_bytes` = 2000 and `input_pointers` = 2002 are proof-only. "No object may define it.")
- `ItemId::root(name)` is FNV-1a 64, offset basis `0xcbf29ce484222325`, prime `0x100000001b3`, over the bytes of
  `name` followed by one `0xff` byte (`hash_with`). This gives the routine id of a syscall, `Runtime::SystemCall(ItemId::root("write"))`,
  for example. mir2c does not need it, because the MIR carries the name.

### Operand counts that vary [V]

- `Wait` has 2 operands `(word: *const u32, expected: u32)` from `wait`, or 3 `(word, expected, nanoseconds: u64)`
  from `timed_wait`. Both std/os declarations use `#[intrinsic = "wait"]`. The x86 runtime is called as
  `_wait(word, expected, has_timeout: bool, nanoseconds)`.
- `Wake` has 1 operand `(word)` from `wake_all`, or 2 `(word, count: u32)` from `wake`. With 1 operand the count
  defaults to `u32::MAX`, which means all.
- `Spawn` takes `(entry: fn pointer, argument: *mut T, stack_size: u64) -> bool`. A size of 0 means the default
  (8 MiB, `compiler/limits/src/lib.rt::DEFAULT_STACK_BYTES = 8 << 20`). It returns false if the OS refuses.
- `MapPages(size) -> *mut u8` returns zeroed pages, or null. `UnmapPages(start, size)`.
  `RemapPages(start, size, new_size) -> *mut u8` returns null if refused.

---

## 3. The Linux runtime's routines [V] and their Win32 equivalents [I]

Defined in `runtime/src/lib.rt::with_start`:

| Runtime symbol | Linux behaviour (source) | Win32 plan |
|---|---|---|
| `_start` | `launch::find_top`, `inputs::record_bounds`, `sysinfo`, optional vDSO clock lookup, `getrlimit(RLIMIT_STACK)`, claims the stack, fills the pointer tables, `rt_sigaction(SIGPIPE, SIG_IGN)`, `call main`, then `exit_group(al)` (`thread.rs::run_main`). `main` is the wrapped program main that returns a u8 (`std::rt::enter_main` / `leave_main` flush OUTPUT). | `mainCRTStartup`-less entry: (1) `SetConsoleOutputCP(65001)`, (2) build `_input_bounds` (section 4), (3) set up the fd table, (4) optionally run main on a `CreateThread` thread with an 8 MiB reserve, or link with `/STACK:8388608`, (5) `ExitProcess(status & 0xff)`. SIGPIPE has no equivalent: WriteFile to a closed pipe fails with `ERROR_NO_DATA`/`ERROR_BROKEN_PIPE`, which becomes `-EPIPE`, as std expects. |
| `_panic` | `ud2` (SIGILL, 132) | `TerminateProcess(GetCurrentProcess(), 132)`. Write nothing: std or core already printed the message with `write(2)` or `report`. |
| `_overflow` | `int3; ud2` (SIGTRAP, 133), silent | `TerminateProcess(GetCurrentProcess(), 133)`. Add a vectored exception handler (`AddVectoredExceptionHandler`) that maps `EXCEPTION_STACK_OVERFLOW` (0xC00000FD) to 133. |
| `_map_pages` | `mmap(0, max(size,1), PROT_READ\|PROT_WRITE, MAP_PRIVATE\|MAP_ANONYMOUS 0x22, -1, 0)`. It advises huge pages when `size == 2 MiB` and no huge pages otherwise. On failure it empties the two stack slots and returns 0. | `VirtualAlloc(NULL, max(size,1), MEM_RESERVE\|MEM_COMMIT, PAGE_READWRITE)`, or NULL. The pages are zeroed and 64 KiB aligned. |
| `_unmap_pages` | `size==0` does nothing. For `size >= 0x40000` it first does `madvise(MADV_DONTNEED)`, then `munmap`. | `VirtualFree(start, 0, MEM_RELEASE)`. **[V]** The heap only unmaps whole mappings it recorded (`heap/src/alloc/kept.rt::unmap`, `alloc.rt::map_aligned` stores `start` and `end` in the header), so the base is always a VirtualAlloc base. |
| `_remap_pages` | `mremap(MAYMOVE)`. Returns null if `size==0`, if `size > new_size`, or if the result would pass 2^47. | Return NULL. DETAILS.md: "A remap may be refused for no reason." Optionally: `VirtualAlloc` new, copy `size` bytes, `VirtualFree` old. |
| `_spawn` | mmap a region (reserve, stack, thread locals). Reuses 2 cached regions. `clone(0x50f00)`. The child calls `entry(arg)` through the descriptor (r10 = generic args), then unmaps its region and `exit`s. | `CreateThread(NULL, size ? size : 8 MiB, trampoline, ctx, STACK_SIZE_PARAM_IS_A_RESERVATION (0x10000), NULL)`. `ctx = {entry, arg}` from `HeapAlloc(GetProcessHeap())`, freed by the trampoline. `CloseHandle` the thread handle at once. Return `handle != NULL`. Thread locals become MSVC `__declspec(thread)` (zero-initialized), for `Rvalue::ThreadLocalPointer`. |
| `_wait` | `fn(word, expected, has_timeout, ns)`. A zero timeout calls `sched_yield`. Otherwise it calls `futex(word, FUTEX_WAIT_PRIVATE 128, expected, &timespec{ns/1e9, ns%1e9})`. The result is ignored. "The wait may end early." | See section 7. |
| `_wake` | `fn(word, count)`. `count > 0x7fffffff` is clamped to 0x7fffffff. `futex(word, FUTEX_WAKE_PRIVATE 129, count)`. | See section 7. |
| `_ignore_action` | 32-byte `struct sigaction {SIG_IGN}` data | not needed |
| `_settings` | zeroed: 112 bytes (sysinfo answer, tables start/size, stack size, clock at +24), 2 slots, then table space (default 256 MiB, `DEFAULT_TABLE_SPACE_BYTES`) | Only if mir2c uses "tables" (`TablePointer`, the generic tables). Not syscall-related. |
| `_input_bounds` | 48 zero bytes, align 8, filled by `record_bounds` | See section 4. |
| `_<name>` per wanted syscall | see section 1 | `rt_sys_<name>(...)` in `rattle_win_rt.h`, one per name (section 5) |
| `_report` | `fn(text, size) -> i64`. `pwritev2(2, &iov{text,size}, 1, -1, 0, 0)` | `WriteFile(GetStdHandle(STD_ERROR_HANDLE), text, size)`. Return the count or -errno. |

The x86 lowering of `Fence` is `lock add [tables], 0`. In C use `MemoryBarrier()` / `_mm_mfence`. `SpinLoop` becomes `_mm_pause()`.
The atomics become `_Interlocked*` (seq_cst) on x64.

---

## 4. Process start: argc/argv/envp to `_input_bounds` [V layout, I Win32 build]

`std/src/env.rt` reads `operations::inputs()` as `*const [NonNull<u8>; 6]`:

| index | const name (env.rt) | meaning |
|---|---|---|
| 0 | `ARGUMENTS` | first byte of argv[0]'s string |
| 1 | `VARIABLES` | first byte of envp[0]'s string, which is the end of the argument strings |
| 2 | `PAST_STRINGS` | one past the last env string's NUL |
| 3 | `ARGV` | `&argv[0]` (array of `*const u8`) |
| 4 | `ENVP` | `&envp[0]`, which **must equal `ARGV + 8*(argc+1)`** (`argv_size() = ENVP-ARGV`, asserted `8*(len+1)`) |
| 5 | `PAST_POINTERS` | one past envp's terminating NULL |

Rules taken from the code:

- `args().rest = block[0 .. VARIABLES-ARGUMENTS]` and `starts = pointers[0 .. argc]`. The `Args::first_size()` of a
  string is `starts[1]-starts[0]`. The last one takes all of `rest`. So **the strings must be contiguous, in pointer
  order, each followed by exactly one NUL, with no padding anywhere.** The last argument string must end exactly at
  `VARIABLES`, and the last env string exactly at `PAST_STRINGS`.
- The pointer array is `argv[0..argc], NULL, envp[0..envc], NULL`, one contiguous run of 8-byte words.
- The data is read-only to MIR ("They are in read-only memory from the start, so reading them makes no system call").
- Hosted Linux (libc) copies the strings into a fresh mmap in the same layout (`runtime/src/inputs.rt::copy_strings`).
  That is the model for Win32.

Win32 build [I]:

1. `GetCommandLineW()`, split with **your own** parser using the MSVC rules (2N backslashes plus a quote, and so on).
   `CommandLineToArgvW` is in shell32, not kernel32 (verified).
2. `GetEnvironmentStringsW()`, split on NUL, and **skip entries that start with '='** (`=C:=C:\...`). Then
   `FreeEnvironmentStringsW`.
3. Convert each string with `WideCharToMultiByte(CP_UTF8, 0, ...)`.
4. Make one VirtualAlloc block: `[strings][pad to 8][pointers]`. Fill `rt_input_bounds[6]`.
5. In mir2c, special-case `StaticPointer(2001)` to `&rt_input_bounds` (48 bytes, align 8). Today
   `tools/mir2c.py` raises `Unsupported('static 0x7d1 not found')` for it.
- `env::consts` stays `"linux"`/`"unix"` (hard-coded in env.rt). That only matters for program output.

Exit [V]: `main` returns `u8`. `_start` does `exit_group(al)`. `std::process::exit(code)` does
`OUTPUT.stop_buffering(); linux::exit_group((code as u32 % 256) as u8)`, which reaches `#[system_call = "exit_group"]
fn raw_exit_group(status: u8)` (os/linux.rt line 46). Win32: `ExitProcess(status)`.

Stack [V]: Linux `main` runs on the process stack, claimed down to `ulimit -s` (`launch.rt`). Other threads get
`stack_size` (8 MiB) plus overhead. "A backend has to check the stack" (DETAILS.md). Win32 [I]: `/STACK:8388608`, or run
`main` on an 8 MiB-reserve thread, with the existing `chkstk.asm`, and map the guard-page fault to 133.

---

## 5. Every system call std declares in `library/std/src/intrinsics.rt` [V signature] and its Win32 plan [I]

Common conventions for the shim [I]:

- **fd table.** A process-wide array of `{kind, HANDLE, flags, dirpath(UTF-16), find state, append}` behind an SRW
  lock. 0, 1 and 2 are `GetStdHandle(STD_INPUT/OUTPUT/ERROR_HANDLE)` (-10, -11, -12), set at start. A new fd is the
  lowest free one, 3 or above. A bad fd gives `-EBADF` (9). `AT_FDCWD` is `0xffffff9c` (u32 of -100), defined in
  `third_party/rust/std/src/fs/file.rt`.
- **Paths.** UTF-8 to UTF-16 with `MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, ...)`. Invalid input gives
  `-EILSEQ` (84) or `-ENOENT`. Use the NUL in the string, not the `*_size` operand, which is only a cross-check.
  An empty path gives `-ENOENT` (2). If `dirfd != AT_FDCWD`, join the fd's stored directory path, a `\`, and the
  name. For paths of 260 characters or more, `GetFullPathNameW` and then the `\\?\` prefix. `/` is accepted by Win32 as-is.
- **errno** from `GetLastError()` (Linux numbers):

| Win32 error | Linux errno |
|---|---|
| 2 FILE_NOT_FOUND, 3 PATH_NOT_FOUND, 15 INVALID_DRIVE, 123 INVALID_NAME, 161 BAD_PATHNAME | ENOENT 2 |
| 4 TOO_MANY_OPEN_FILES | EMFILE 24 |
| 5 ACCESS_DENIED | EACCES 13 (but EISDIR 21 / EPERM 1 by context, see unlink and open) |
| 6 INVALID_HANDLE | EBADF 9 |
| 8 NOT_ENOUGH_MEMORY, 14 OUTOFMEMORY | ENOMEM 12 |
| 16 CURRENT_DIRECTORY, 32 SHARING_VIOLATION, 33 LOCK_VIOLATION | EBUSY 16 |
| 17 NOT_SAME_DEVICE | EXDEV 18 |
| 19 WRITE_PROTECT | EROFS 30 |
| 38 HANDLE_EOF | (read returns 0) |
| 39 HANDLE_DISK_FULL, 112 DISK_FULL | ENOSPC 28 |
| 50 NOT_SUPPORTED, 1 INVALID_FUNCTION | EOPNOTSUPP 95 / EINVAL 22 |
| 80 FILE_EXISTS, 183 ALREADY_EXISTS | EEXIST 17 |
| 87 INVALID_PARAMETER, 131 NEGATIVE_SEEK | EINVAL 22 |
| 109 BROKEN_PIPE | read: 0 (EOF); write: EPIPE 32 |
| 232 NO_DATA | EPIPE 32 |
| 132 SEEK_ON_DEVICE | ESPIPE 29 |
| 145 DIR_NOT_EMPTY | ENOTEMPTY 39 |
| 206 FILENAME_EXCED_RANGE | ENAMETOOLONG 36 |
| 267 DIRECTORY | ENOTDIR 20 |
| 995 OPERATION_ABORTED | EINTR 4 |
| 1314 PRIVILEGE_NOT_HELD | EPERM 1 |
| 1921 CANT_RESOLVE_FILENAME | ELOOP 40 |
| anything else | EIO 5 |

std also names these numbers itself: INTERRUPTED 4, DEVICE_FAILED 5, WOULD_BLOCK 11, NO_SPACE 28, BROKEN_PIPE 32,
NOT_PERMITTED 1, NOT_IMPLEMENTED 38, REMOVED 2, TOO_LONG 34 (ERANGE), NAME_TOO_LONG 36 (see `io/shared_stream.rt`,
`fs/extended.rt`, `fs/working.rt`, `fs/path.rt`, `fs/directory.rt`).

- **Zero-length buffers.** std passes address **1** for an empty buffer (`io::start_for`). The shim must not
  dereference it. For `n == 0`, validate the fd and return 0.

### 5.1 The table

| # | Declaration (std/src/intrinsics.rt) [V] | Linux semantics as std uses it [V] | Win32 implementation [I] |
|---|---|---|---|
| 1 | `read(file: u32, buffer: *mut u8, size: usize) -> isize` | Bytes read, 0 at EOF. Callers: `File::read`, `io::filling` (read_to_end), `StdinSession` (fd 0) | `ReadFile(h, buf, (DWORD)min(size, 0x7fffffff), &got, NULL)`. `ERROR_BROKEN_PIPE` or `ERROR_HANDLE_EOF` gives 0. A directory fd gives -EISDIR(21). Console stdin returns CRLF; leave it, or strip CR. |
| 2 | `write(file: u32, bytes: *const u8, size: usize) -> isize` | Bytes written, may be short. OUTPUT/ERROR streams (fd 1, 2), panic messages (`panic/hook.rt` via `write_directly(STANDARD_ERROR)`), `File::write`, `StdoutSession` | `WriteFile`. If the fd has append mode, pass an `OVERLAPPED{Offset=OffsetHigh=0xFFFFFFFF}`, which writes at EOF. For a console, `SetConsoleOutputCP(65001)` at start, so UTF-8 bytes render. |
| 3 | `readv(file, buffers: *mut IoSliceMut, count: usize) -> isize` | `IoSlice{start:*const u8 @0, size:usize @8}`, 16 bytes each, `#[repr(C)]`. The address is 0 when size is 0. At most 1024 (`io/vectored.rt` MAX_BUFFERS) | Loop `read` per entry and skip size 0. Stop on a short read. Return the total. An error is returned only if nothing was read. |
| 4 | `writev(file, buffers: *const IoSlice, count) -> isize` | same | Loop `write`, or `WriteFileGather` (needs unbuffered, aligned I/O, so don't use it). |
| 5 | `preadv(file, bufs, count, offset: usize)` | positional; does not move the offset | Per buffer `ReadFile` with `OVERLAPPED{offset+acc}`. **Save and restore the file pointer** (`SetFilePointerEx(h,0,&cur,FILE_CURRENT)` before, `FILE_BEGIN cur` after): a synchronous handle with OVERLAPPED updates the pointer (documented ReadFile behaviour). |
| 6 | `pwritev(file, bufs, count, offset)` | same | same, with WriteFile |
| 7 | `preadv2(file, bufs, count, offset, zero, flags: u32)` | `zero` is the offset's high half (0). `offset == usize::MAX` (-1) means the current position. flags RWF_HIPRI 1, RWF_DSYNC 2, RWF_SYNC 4, RWF_NOWAIT 8, RWF_APPEND 0x10 | offset -1 gives `readv`, otherwise `preadv`. NOWAIT gives -EOPNOTSUPP 95. HIPRI is ignored. |
| 8 | `pwritev2(...)` same shape | Note: the runtime's own `report` is `pwritev2(2,...,-1,0,0)`, which "a program can't make" | offset -1 gives `writev`. DSYNC/SYNC add a `FlushFileBuffers` after. APPEND forces EOF writes. |
| 9 | `openat(directory: u32, path: *const u8, flags: u32, mode: u32, path_size: usize) -> isize` | Returns the new fd. Called with `AT_FDCWD`. Flag bits std passes: see 5.2 | See 5.2 |
| 10 | `close(file: u32) -> isize` | 0, or -EBADF. Drop of `File`, `ReadDir`'s `Directory` | `CloseHandle`, plus `FindClose` for a directory fd. Free the slot even on failure ("a close removes its number even if it fails"). |
| 11 | `fstat(file: u32, status: *mut u8) -> isize` | Fills a 144-byte x86-64 `struct stat` (5.3). Used by `Logged::metadata`, and as the fallback when `statx` gives EPERM/ENOSYS | See 5.3 |
| 12 | `fsync(file) -> isize` | 0 or -errno | `FlushFileBuffers(h)`. On a console or pipe, -EINVAL(22). |
| 13 | `fdatasync(file)` | same | same |
| 14 | `ftruncate(file, size: usize)` | sets the length; the position is unchanged | `SetFileInformationByHandle(h, FileEndOfFileInfo (6), &(FILE_END_OF_FILE_INFO){size}, 8)`. Do not use SetEndOfFile, which needs the file pointer moved. A negative i64 gives -EINVAL. |
| 15 | `lseek(file, offset: usize, origin: u32)` | SEEK_SET 0 / SEEK_CUR 1 / SEEK_END 2 (`fs/file/other_calls.rt`). Returns the new position | `GetFileType(h) != FILE_TYPE_DISK` gives -ESPIPE(29). Otherwise `SetFilePointerEx(h, (LONGLONG)offset, &np, origin)`: FILE_BEGIN/CURRENT/END are the same 0/1/2. Origin 3 or 4 (DATA/HOLE) gives -EINVAL. |
| 16 | `pread64(file, buffer, size, offset)` | positional | as preadv with one buffer |
| 17 | `pwrite64(file, bytes, size, offset)` | positional | as pwritev with one buffer |
| 18 | `renameat2(from_dir, from, to_dir, to, flags, from_size, to_size)` (**7 operands**) | std passes `AT_FDCWD, from, AT_FDCWD, to, 0, ...` (`fs/rename.rt`). It replaces an existing file target. A dir over an empty dir is allowed | flags 0: `MoveFileExW(from, to, MOVEFILE_REPLACE_EXISTING)`. RENAME_NOREPLACE (1): without REPLACE, so it fails with EEXIST. RENAME_EXCHANGE (2): -EINVAL. `ERROR_NOT_SAME_DEVICE` gives EXDEV, as on Linux. |
| 19 | `unlinkat(dir, path, flags, path_size)` | flags 0 removes a non-directory. `AT_REMOVEDIR 0x200` removes an empty directory (`fs/remove.rt`) | flags 0: `DeleteFileW`. If the attributes say directory, return -EISDIR(21), not EACCES. On a READONLY file, clear the attribute and retry (Linux ignores the mode). AT_REMOVEDIR: `RemoveDirectoryW`. Improvement: `FileDispositionInfoEx` with POSIX semantics, so open files can be deleted. |
| 20 | `mkdirat(dir, path, mode: u32, path_size)` | std passes mode 0o777 (`fs/create.rt`) | `CreateDirectoryW(path, NULL)`. `ERROR_ALREADY_EXISTS` gives EEXIST, `PATH_NOT_FOUND` gives ENOENT. |
| 21 | `getdents64(file, buffer: *mut u8, size: u32) -> isize` | Fills `linux_dirent64` records. Returns bytes, 0 at the end. -ENOENT(2) is treated as the end. std's buffer is 4096 | See 5.4 |
| 22 | `newfstatat(dir, path, status: *mut u8, flags: u32, path_size)` | 144-byte stat. `AT_SYMLINK_NOFOLLOW 0x100` (DirEntry::metadata, symlink_metadata), `AT_EMPTY_PATH 0x1000` with path `"\0"` (stat the fd) | Resolve the path (dirfd join). AT_EMPTY_PATH with `""` means fstat(dir). Otherwise `CreateFileW(path, FILE_READ_ATTRIBUTES, share RWD, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS \| (NOFOLLOW ? FILE_FLAG_OPEN_REPARSE_POINT : 0))`, then fstat, then CloseHandle. If that is refused (e.g. pagefile), fill from `FindFirstFileW`/`GetFileAttributesExW`. |
| 23 | `recvmsg(socket, header: *mut [*mut u8; 7], flags)` | `msghdr` as 7 words: `[name, namelen, iov, iovlen, control=0, controllen=0, flags]`. On return std reads word 1 (address size) and word 6 (MSG_ flags) (`io/messages.rt`) | Out of the first M2 slice: return -ENOTSOCK(88) for non-socket fds. Later: lazy `LoadLibraryExW(L"ws2_32.dll")` + `WSAStartup`. Stream sockets: `WSARecv(s, WSABUF[], n, &got, &fl)` (WSARecvMsg is datagram/raw only and needs `WSAIoctl(SIO_GET_EXTENSION_FUNCTION_POINTER)`). Datagram: `WSARecvFrom`. Translate the sockaddr family (AF_INET 2 is the same on both; Linux AF_INET6 10 is Win 23) and the flags (MSG_TRUNC Linux 0x20 vs Win 0x100; MSG_WAITALL 0x100 vs 0x8; MSG_PEEK 2 and MSG_OOB 1 are the same; MSG_DONTWAIT 0x40 has no Win equivalent). |
| 24 | `sendmsg(socket, header: *const [*mut u8; 7], flags)` | same header. An empty address (name=0, namelen=0) means connected | `WSASendMsg` (ws2_32 export, verified) or `WSASend`/`WSASendTo`. MSG_NOSIGNAL 0x4000 is ignored. |

### 5.2 openat flags [V values, I mapping]

The bits std produces (`third_party/rust/std/src/fs/file.rt`, `fs/options.rt`, `fs/directory.rt`, `fs/tree.rt`, `io/pipe.rt`):

| Name | value | Win32 |
|---|---|---|
| O_RDONLY / O_WRONLY / O_RDWR (`O_ACCMODE` 3) | 0 / 1 / 2 | `GENERIC_READ` / `GENERIC_WRITE` / both. Always add `FILE_READ_ATTRIBUTES`. |
| O_CREAT | 0o100 = 0x40 | disposition (below) |
| O_EXCL | 0o200 = 0x80 | disposition |
| O_NOCTTY | 0o400 = 0x100 | ignore |
| O_TRUNC | 0o1000 = 0x200 | disposition |
| O_APPEND | 0o2000 = 0x400 | fd.append = 1; writes use offset 0xFFFFFFFF:0xFFFFFFFF |
| O_ASYNC 0o20000, O_DIRECT 0o40000 | | std refuses them itself (InvalidInput) |
| O_DIRECTORY | 0o200000 = 0x10000 | require `FILE_ATTRIBUTE_DIRECTORY` after open, else close it and return -ENOTDIR(20) |
| O_NOFOLLOW | 0o400000 = 0x20000 | `FILE_FLAG_OPEN_REPARSE_POINT` |
| O_CLOEXEC | 0o2000000 = 0x80000 | ignore (handles are created non-inheritable) |
| O_TMPFILE | 0o20000000 | -EOPNOTSUPP 95 |

- Composite constants: `READING = 0x8_0100` (O_RDONLY\|O_NOCTTY\|O_CLOEXEC), used by `File::open` and `read_dir`
  (plus O_DIRECTORY). `CREATING = 0x8_0341` (READING \| O_WRONLY \| O_CREAT \| O_TRUNC), with mode 0o666, used by
  `File::create`.
- `OpenOptions::for_linux` computes `READING + (create ? O_CREAT : 0) + access + (create_new ? O_EXCL) +
  (truncate && !create_new ? O_TRUNC) + (append ? O_APPEND)`, ORs in `custom_flags`, and passes mode 0o666 unless set.
  The mode is passed only if creating, otherwise 0.

Disposition: CREAT\|EXCL → `CREATE_NEW`; CREAT\|TRUNC → `CREATE_ALWAYS`; CREAT → `OPEN_ALWAYS`; TRUNC → `TRUNCATE_EXISTING`;
none → `OPEN_EXISTING`. Note: `CREATE_ALWAYS`/`OPEN_ALWAYS` set last-error `ERROR_ALREADY_EXISTS` on success; ignore it.
Share mode: `FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE`. Flags: always `FILE_FLAG_BACKUP_SEMANTICS`, so a
directory can be opened like Linux `open(dir, O_RDONLY)`, and a later `read` gives EISDIR. If CREAT and
`!(mode & 0o222)`, use `FILE_ATTRIBUTE_READONLY`, else `FILE_ATTRIBUTE_NORMAL`. ACCESS_DENIED on a directory opened
for writing becomes -EISDIR.

### 5.3 `struct stat` (144 bytes) and `struct statx` as std decodes them [V: `std/src/fs/status.rt`]

`Metadata::of(bytes)` reads little-endian at these offsets. Everything else should be zero:

| off | size | field | Win32 source [I] |
|---|---|---|---|
| 0 | 8 | st_dev | `BY_HANDLE_FILE_INFORMATION.dwVolumeSerialNumber` |
| 8 | 8 | st_ino | `(nFileIndexHigh<<32) \| nFileIndexLow` (or `FILE_ID_INFO` via `GetFileInformationByHandleEx(FileIdInfo)`) |
| 16 | 8 | st_nlink | `nNumberOfLinks` |
| 24 | 4 | st_mode | type bits: S_IFDIR 0o040000 (0x4000) if FILE_ATTRIBUTE_DIRECTORY; S_IFLNK 0o120000 (0xA000) if reparse with a symlink tag (only seen with NOFOLLOW); else S_IFREG 0o100000 (0x8000). Permissions: 0o444 \| (READONLY ? 0 : 0o222) \| (dir ? 0o111 : 0). For non-disk handles: FILE_TYPE_CHAR gives S_IFCHR 0x2000\|0o620, FILE_TYPE_PIPE gives S_IFIFO 0x1000\|0o600. std tests `mode/0x1000 % 16`: 8 = regular, 4 = dir. |
| 28 | 4 | st_uid | 0 |
| 32 | 4 | st_gid | 0 |
| 40 | 8 | st_rdev | 0 |
| 48 | 8 | st_size | nFileSizeHigh:Low |
| 56 | 8 | st_blksize | 4096 |
| 64 | 8 | st_blocks | (size+511)/512 |
| 72 / 80 | 8 / 8 | st_atime sec / nsec | ftLastAccessTime |
| 88 / 96 | 8 / 8 | st_mtime sec / nsec | ftLastWriteTime |
| 104 / 112 | 8 / 8 | st_ctime sec / nsec | `FILE_BASIC_INFO.ChangeTime` (`GetFileInformationByHandleEx(FileBasicInfo)`), or LastWriteTime |

FILETIME to Unix time: `t = (int64)ft - 116444736000000000`, then `sec = floor(t / 10^7)` and `nsec = (t mod 10^7) * 100`.
Use floor division for times before 1970.

`statx` [V]. It is **reachable from `File::metadata()`, `fs::metadata`, `DirEntry::metadata` and `symlink_metadata`**,
which all try `extended::status` first (`std/src/fs/extended.rt`):
`statx(dir, path, flags, mask=0xfff, buf[256], path_size)`. **If it returns -EPERM(1) or -ENOSYS(38), std falls back**
to fstat/newfstatat. Plan [I]: for the first slice return `-38`. Later, fill it to get `created()`. Layout read by
`Metadata::of_extended`: stx_mask u32@0 (bit 0x800 = STATX_BTIME present), stx_blksize u32@4, stx_nlink u32@16, uid
u32@20, gid u32@24, mode u16@28 (std masks `u32 & 0xffff`), ino u64@32, size u64@40, blocks u64@48, atime{i64@64,
u32@72}, btime{i64@80, u32@88}, ctime{i64@96, u32@104}, mtime{i64@112, u32@120}, rdev_major u32@128, rdev_minor u32@132,
dev_major u32@136, dev_minor u32@140. `device(major, minor)` packs them the way glibc's makedev does.

### 5.4 `getdents64` records [V: `third_party/rust/std/src/fs/directory.rt`]

`struct linux_dirent64 { u64 d_ino @0; i64 d_off @8; u16 d_reclen @16; u8 d_type @18; char d_name[] @19 (NUL-terminated) }`.
std reads `d_reclen` as 2 LE bytes at 16, `d_type` at 18, the name from 19 up to the first NUL (it must lie inside
`reclen`), and `d_ino` as the first 8 bytes. `"."` and `".."` are skipped by std. Records must not straddle the
returned length. A `d_type` of 0 (DT_UNKNOWN) makes std call `metadata()`. Otherwise `FileType(d_type)`, which shares
the mode>>12 encoding: DT_FIFO 1, DT_CHR 2, DT_DIR 4, DT_BLK 6, DT_REG 8, DT_LNK 10, DT_SOCK 12.

Win32 [I]. The directory fd was opened by openat with O_DIRECTORY (READING\|O_DIRECTORY = 0x90100), so it has a
handle. Use `GetFileInformationByHandleEx(h, FileIdBothDirectoryInfo (10) / FileFullDirectoryInfo (14), tmp, 64 KiB)`
on that handle. Each call continues the enumeration, and `ERROR_NO_MORE_FILES` ends it with 0. Convert each
`FILE_ID_BOTH_DIR_INFO {NextEntryOffset, FileIndex, times, EndOfFile, FileAttributes, FileNameLength(bytes), ..., FileId, FileName[]}`
to UTF-8. Record = 19 + namelen + 1, rounded up to 8. `d_ino = FileId`, `d_off = running index`, and
`d_type = DIR(4)`, or `LNK(10)` if REPARSE_POINT with tag `IO_REPARSE_TAG_SYMLINK`, else `REG(8)`. Keep the entries
that did not fit in the fd's pending buffer for the next call. Never return a partial record. If even one record does
not fit the caller's size, return -EINVAL. An alternative is `FindFirstFileExW(dir\*, FindExInfoBasic, ..., FIND_FIRST_EX_LARGE_FETCH)`.
DirEntry::metadata then does `statx`/`newfstatat(dirfd, name, AT_SYMLINK_NOFOLLOW)`, **relative to the dir fd**, so
the fd table must keep each directory fd's full path.

---

## 6. Other system calls std actually uses through `os::linux` wrappers [V call sites]

The `os::linux` wrappers call `mod raw { #[system_call = ...] }`, so they emit the same `Intrinsic::SystemCall(name)`.
Raw signatures come from `std/src/os/linux.rt` `mod raw`. Slices become `ptr` plus a size where the size is a kernel
argument. Path strings add a trailing `*_size`.

| name | raw signature | std call site | Win32 [I] |
|---|---|---|---|
| `exit_group` | `(status: u8) -> isize` | `process::exit`, `os::linux::exit_group` | `ExitProcess(status)` |
| `report` (core) | `(start: *const u8, size: usize) -> isize` | `core::panicking` abort/panic text | WriteFile to stderr |
| `clock_gettime` | `(clock: u32, buffer: *mut u8 /*16 bytes*/)` | `time/clock.rt`: CLOCK_REALTIME 0 (SystemTime), CLOCK_MONOTONIC 1 (Instant). Reads `{i64 sec @0, u32 nsec @8}` (16 bytes written). A non-zero answer aborts in `now()` | 0: `GetSystemTimePreciseAsFileTime` converted to Unix. 1 (and 4 MONOTONIC_RAW, 7 BOOTTIME): `QueryPerformanceCounter`/`QueryPerformanceFrequency` (`sec=c/f; nsec=(c%f)*1e9/f`). 2/3: GetProcessTimes/GetThreadTimes. Else -EINVAL. Return 0. The x86 runtime tries the vDSO first. |
| `nanosleep` | `(req: *const u8, rem: *mut u8)`, each `{u64 sec, u32 nsec}` 16 bytes (`time::encoded`) | `thread::sleep` loops while it gets -EINTR(-4) | Use a high-resolution timer: `CreateWaitableTimerExW(NULL,NULL,CREATE_WAITABLE_TIMER_HIGH_RESOLUTION 0x2,TIMER_ALL_ACCESS)`, `SetWaitableTimer(-(100ns units))`, `WaitForSingleObject`. Or `Sleep(ceil ms)`. Zero `rem`. nsec >= 1e9 gives -EINVAL. |
| `getrandom` | `(buf, len, flags: u32) -> isize` | `HashMap`'s `RandomState::new` (`random_key` **aborts unless it returns 8**), DNS ids | `ProcessPrng` from `LoadLibraryExW(L"bcryptprimitives.dll", 0, LOAD_LIBRARY_SEARCH_SYSTEM32 0x800)`, falling back to `advapi32!SystemFunction036`. Return len. **Reachable by any program that makes a HashMap.** |
| `sched_getaffinity` | `(pid: u32, size: u32 = 1024, mask: *mut u8)` | `thread::available_parallelism` counts the 1 bits | `GetProcessAffinityMask`: write the 8-byte mask, return 8. |
| `getcwd` | `(buf, size) -> isize` (length including NUL; -ERANGE 34 if too small) | `env::current_dir`. std requires `is_absolute()` (unix: starts with `/`), else NotFound | `GetCurrentDirectoryW` converted to UTF-8. **Open issue:** a `C:\...` result fails std's unix `is_absolute` (see section 10). |
| `chdir` | `(path, path_size)` | `env::set_current_dir` | `SetCurrentDirectoryW` |
| `readlinkat` | `(dir, path, buf, bufsize, path_size)` | `env::current_exe` reads `/proc/self/exe`; `fs::read_link` | Special-case `/proc/self/exe` with `GetModuleFileNameW(NULL)`. Otherwise reparse data (`DeviceIoControl FSCTL_GET_REPARSE_POINT`) or -EINVAL. |
| `fstat` (raw) | as 5.3 | `File::metadata` fallback, `fs/system.rt` (sizes for read_to_end) | as 5.3 |
| `statx` | `(dir, path, flags, mask, buf, path_size)` | see 5.3 | -ENOSYS first |
| `newfstatat` (raw) | as #22 | `DirEntry::metadata` fallback | as #22 |
| `getdents64` (raw) | `(fd, buf, size u32)` | `ReadDir::next_entry` | as 5.4 |
| `linkat`, `symlinkat` | 7 / 5 operands | `fs::hard_link`, `os::unix::fs::symlink` | `CreateHardLinkW`; `CreateSymbolicLinkW(..., SYMBOLIC_LINK_FLAG_ALLOW_UNPRIVILEGED_CREATE 0x2)` |
| `utimensat` | `(fd, "\0", times*, AT_EMPTY_PATH, size)` | `File::set_times` | `SetFileTime` / `SetFileInformationByHandle(FileBasicInfo)` |
| `pipe2` | `(fds: *mut u8 /*2×u32*/, O_CLOEXEC 0x80000)` | `io::pipe` | `CreatePipe`, then two new fds |
| `ioctl_tcgets` | `(fd, TCGETS, buf)`; 0 means a terminal | `IsTerminal` (`io/terminal.rt`) | 0 if `GetConsoleMode` succeeds, else -ENOTTY(25) |
| `getpid` | `() -> isize` | `process::id` | `GetCurrentProcessId` |
| `getuid` | `()` | `env::home_dir` (`env/strings.rt`) | return 0. home_dir: prefer the `HOME` / `USERPROFILE` env var. |
| `signalfd4`, `rt_sigprocmask_block` | | `signal::Signals` | -ENOSYS (38) |
| `chown`/`fchown`/`lchown`, `fchmodat` | | `fs/ownership.rt`, permissions | chown: 0 (no-op) or -EPERM. chmod: toggle FILE_ATTRIBUTE_READONLY from the 0o222 bits. |
| sockets (`socket`, `connect`, `bind`, `listen`, `accept4`, `sendto`, `recvfrom`, `getsockname`, `setsockopt_*`, `getsockopt_*`, `shutdown`, `poll`) | see os/linux.rt raw | `std/src/net/*` | defer; -ENOSYS until ws2_32 is wired in |

Any of the 301 names that is not implemented should compile to a stub returning **-38 (ENOSYS)**. Never refuse at
mir2c time: many are reachable only through `os::linux` and never execute.

---

## 7. wait / wake / spawn on Win32 [I, with V constraints]

Constraints [V]:
- The wait may end early (spurious wake-ups are allowed). A timeout of 0 means yield
  (`futex.rt`; DETAILS.md "Ours calls `sched_yield` for a timeout of zero").
- The timeout counts from now, in nanoseconds (`timed_wait`).
- Wakers change the word first, then wake. std/os follow this (`std/src/sync/futex.rt`, `os/src/lock/*`).
- **`WaitOnAddress` is not in kernel32.dll** (checked against `C:\Windows\System32\kernel32.dll` exports). It is in
  kernelbase.dll.

Plan, kernel32-only: a hashed table of 256 buckets `{SRWLOCK lock; CONDITION_VARIABLE cv;}`. Static zero is a valid
initializer for both.

```c
wait(addr, expected, timed, ns):
  if (timed && ns == 0) { SwitchToThread(); return; }
  b = &buckets[((uintptr_t)addr >> 2) & 255];
  AcquireSRWLockExclusive(&b->lock);
  if (*(volatile uint32_t*)addr == expected)
      SleepConditionVariableSRW(&b->cv, &b->lock,
          timed ? (DWORD)min(ceil(ns/1e6), 0xFFFFFFFE) : INFINITE, 0);
  ReleaseSRWLockExclusive(&b->lock);
wake(addr, count):            // count==0xFFFFFFFF means all
  b = &buckets[...];
  AcquireSRWLockExclusive(&b->lock); ReleaseSRWLockExclusive(&b->lock);  // orders with a waiter's check
  WakeAllConditionVariable(&b->cv);   // all, since a bucket is shared by many addresses
```

Optional fast path: `GetProcAddress(GetModuleHandleW(L"kernelbase.dll"), "WaitOnAddress")`, plus
`WakeByAddressSingle` (count==1) or `WakeByAddressAll`. Both are reachable without linking anything but kernel32.

Spawn: as in section 3. In the MIR, `entry` is an `Rvalue::FunctionPointer`. The trampoline must call it with one
argument, the job pointer. The Linux runtime passes generic arguments through the descriptor and `r10`. mir2c's own
function-pointer representation decides how to do that; std's `run_detached`/`run` are non-generic instances.

---

## 8. Memory intrinsics on Win32 [I]

Covered in section 3. Two notes:
- `heap::mapping::fresh` relies on new pages being zero. VirtualAlloc guarantees that.
- Huge-page advice is a no-op on Windows.

---

## 9. Evidence: which system calls are present in the prebuilt rtbs [V]

Method: for each name in `runtime/src/calls.rt` plus `report`, count the byte pattern
`0x1a (Intrinsic tag 26) + u32 LE len + name` in `E:\agent-sandbox\rattle-win\tools\*.rtb`.
- core.rtb: 1 (`report:1`).
- alloc, os, heap, global, access: 0.
- std.rtb: 301 names. Most appear once, inlined into their `os::linux` wrapper. Names with 2 or more hits are the ones
  std also calls through `intrinsics.rt`: read 4, write 3, close 4, openat 2, lseek 2, pread64 2, pwrite64 2, fstat 2,
  newfstatat 2, getdents64 2, renameat2 2, unlinkat 2, mkdirat 2, ftruncate 2, fsync 2, fdatasync 2.

So the M2 Win32 shim needs a real implementation for those 16, plus exit_group, report, clock_gettime, getrandom,
nanosleep, sched_getaffinity, getcwd, statx (as ENOSYS), ioctl_tcgets, getpid and readv/writev/preadv*/pwritev*.
Everything else can be an ENOSYS stub at first.

---

## 10. Gaps and fixes in the local tools [V by reading `tools/mirdump.py`, `tools/mir2c.py`, `runtime/rattle_win_rt.h`]

1. `mirdump.py`'s Intrinsic, Rvalue, Statement and AbortKind tags match upstream (checked against operator.rt,
   rvalue.rt and body.rt).
2. `mir2c.py` emits `rt_panic("abort")`, which exits **134**, for every `Abort`. It should be 132 for `UserAbort` (0)
   and 133 for kinds 1 to 4, to match `test-harness/run.sh` and DETAILS.md. `rt_panic` for `Unreachable` and internal
   errors may keep 134.
3. `mir2c.py` `StaticPointer` raises for any id that is not a crate static. It must special-case **2001**
   (`_input_bounds`), which is reached from `std::env` (`args`, `var`, `vars`).
4. `mirdump.py` raises `'vector unsupported'` for `Statement::Vector` (tag 2). std's `intrinsics.rt` declares
   `simd_from_array`, `simd_splat`, `simd_eq`, `simd_select`, `simd_to_bitmask` and `simd_to_array`. These are used by
   `collections/hash_table/*` (`window.rt`, `headed.rt`), so any `HashMap` brings VectorOp into the reachable set
   (VectorOp enum in `compiler/mir/src/rvalue.rt`).
5. `Wait` and `Wake` have a variable operand count (2 or 3, and 1 or 2). mir2c must not assume a fixed arity.
6. A `SystemCall` operand list includes the trailing `*_size` path operands. `renameat2` has 7 and
   `getxattrat`/`setxattrat` have 8. Generate `rt_sys_<name>` with exactly the MIR operand count, and return `int64_t`.
7. `rattle_win_rt.h` has only GetStdHandle, WriteFile, ExitProcess and GetLastError. M2 needs the kernel32 imports
   listed in sections 3 to 7. All of them are confirmed exported by this machine's kernel32.dll: CreateFileW,
   ReadFile, WriteFile, SetFilePointerEx, FlushFileBuffers, GetFileInformationByHandle(Ex), SetFileInformationByHandle,
   DeleteFileW, CreateDirectoryW, RemoveDirectoryW, MoveFileExW, FindFirstFileExW, GetFileType, CloseHandle,
   VirtualAlloc/VirtualFree, CreateThread, SleepConditionVariableSRW, WakeAllConditionVariable, SwitchToThread,
   GetSystemTimePreciseAsFileTime, QueryPerformanceCounter/Frequency, CreateWaitableTimerExW, SetWaitableTimerEx,
   GetCommandLineW, GetEnvironmentStringsW, MultiByteToWideChar, WideCharToMultiByte, GetCurrentDirectoryW,
   SetCurrentDirectoryW, GetModuleFileNameW, LoadLibraryExW, GetProcAddress, GetModuleHandleW, SetConsoleOutputCP,
   GetConsoleMode, GetProcessAffinityMask, HeapAlloc/GetProcessHeap, TerminateProcess, AddVectoredExceptionHandler,
   CreatePipe, CreateHardLinkW, CreateSymbolicLinkW, GetFullPathNameW.

---

## Open questions

- **Paths.** std's `Path::is_absolute`, `join` and the components are unix (only `/` separates; absolute means it
  starts with `/`). Choose one representation for Windows paths that std sees: native `C:\x` (relative to std; then
  `current_dir()` fails NotFound) or an MSYS-like `/C:/x`, which the shim maps back. This decides what getcwd and
  readlinkat return.
- **statx.** Implement it fully (gives `created()`), or keep ENOSYS?
- **fd policy.** Keep Linux "lowest free number" (std assumes nothing). Should handles inherited from the parent map
  only to 0, 1 and 2?
- **Main stack.** `/STACK` reserve vs. running main on a big-stack thread. How should mir2c-generated code check the
  stack limit, so that overflow is 133 and not a 0xC00000FD crash?
- **Console.** Is `SetConsoleOutputCP(65001)` acceptable as a process-wide side effect, or should writes to a console
  be converted to `WriteConsoleW`, buffering split UTF-8 sequences?
- **Networking.** Is it in M2 scope? It needs ws2_32.dll, loaded at runtime, which breaks "kernel32-only" at load
  time but not at link time.
