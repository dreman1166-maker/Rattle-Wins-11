#!/usr/bin/env python3
"""build.py - Stage-1: Rattle MIR -> C (tools/cgen.py) -> native Windows x64 .exe with MSVC /MT.

usage: build.py [--tune=native | --portable] [--shims antt.shims] [--link LIB]... [--opt /O2] [--no-emit]
                [--resume] [--jobs N] NAME MIR OUTDIR [DEP.bodies ...]
  --tune=native   (default) for this PC's CPU; on one that lacks its instructions the program says so and ends
  --portable      for every x64 PC: the baseline, and at startup the program looks for what more there is
MSVC and the number of parallel cl processes come from the tuner (tools/winenv.py): the cores, and the
memory that is free when it starts. --shims is for the compiler itself, which then has the tuner built
in (`rattle.exe tune`). --no-emit keeps the C already in OUTDIR; --resume also keeps every
object newer than its source and the headers. OUTDIR is this script's own: it writes and compiles u_NNNN.c and
data.c there, and refuses to if files with these names are not its own. A DEP written @ORDER stands for NAME.bodies beside the
file ORDER for each crate it lists (Bazel labels, dependencies first), but the library's.
The same C and options give the same program, byte for byte (/Brepro: no times in it).
"""
import sys, os, re, subprocess, time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import winenv
BIG_UNIT = 1500 << 20         # memory set aside for one cl process on a unit of the compiler
SMALL_UNIT = 400 << 20        # and on one of an ordinary program
SYSTEM_LIBS = ['kernel32.lib', 'ntdll.lib', 'userenv.lib', 'ws2_32.lib', 'dbghelp.lib', 'bcrypt.lib', 'advapi32.lib']

def without_home(lib, out):
    """A copy of a library in `out` without the home folders of whoever built it: Rust keeps the paths of
    its sources for its messages. Each keeps its length, so nothing else in the file moves."""
    with open(lib, 'rb') as f:
        b = f.read()
    clean = re.sub(rb'/(?:home|Users)/[A-Za-z0-9._-]+/', lambda m: b'/build/' + b'_' * (len(m.group(0)) - 8) + b'/' if len(m.group(0)) > 8 else m.group(0), b)
    if clean == b:
        return lib
    to = os.path.join(out, 'clean-' + os.path.basename(lib))
    with open(to, 'wb') as f:
        f.write(clean)
    return to

UNIT = re.compile(r'(u_\d+|data)\.c')       # what cgen.py writes

def foreign(out):
    """A file in `out` that has the name of a unit and that cgen.py did not write, or None."""
    for n in os.listdir(out) if os.path.isdir(out) else []:
        if UNIT.fullmatch(n):
            with open(os.path.join(out, n), 'rb') as f:
                if f.read(24) != b'#include "rattle_fast.h"':
                    return os.path.join(out, n)

def main():
    for f in (sys.stdout, sys.stderr):        # a folder's name may have letters that the console's code page has not
        f.reconfigure(errors='backslashreplace')
    av, shims, libs, opt, emit, resume, jobs, mode = sys.argv[1:], None, [], '/O2', True, False, 0, 'native'
    while av and av[0].startswith('--'):
        o = av.pop(0)
        if o == '--shims': shims = os.path.abspath(av.pop(0))
        elif o == '--link': libs.append(os.path.abspath(av.pop(0)))
        elif o == '--opt': opt = av.pop(0)
        elif o == '--no-emit': emit = False
        elif o == '--resume': emit, resume = False, True
        elif o == '--jobs': jobs = int(av.pop(0))
        elif winenv.tune_option(o): mode = winenv.tune_option(o)
        else: raise SystemExit('build: unknown option ' + o)
    if len(av) < 3:
        raise SystemExit(__doc__)
    name, mir, out, deps = av[0], av[1], os.path.abspath(av[2]), []
    for d in av[3:]:
        if d.startswith('@'):
            with open(d[1:]) as f:
                crates = [c for c in f.read().split() if not c.startswith('library/')]
            d = [os.path.join(os.path.dirname(d[1:]), c.replace(':', '/').rsplit('/', 1)[-1] + '.bodies') for c in crates]
            missing = [x for x in d if not os.path.exists(x)]
            if missing:
                raise SystemExit('build: %d crates have no bodies, such as %s' % (len(missing), missing[0]))
            deps += d
        else:
            deps.append(d)
    os.makedirs(out, exist_ok=True)
    say = lambda s: print('build: ' + s, flush=True)
    if foreign(out):
        raise SystemExit('build: %s is not a file of this script; choose another folder' % foreign(out))
    t0 = time.time()
    if emit:
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'cgen.py')] + (['--shims', shims] if shims else [])
                           + [mir, os.path.join(ROOT, 'tools'), out] + deps)
        if r.returncode:
            raise SystemExit(r.returncode)
        say('emitted in %.0f s' % (time.time() - t0))
    rt = os.path.join(ROOT, 'runtime')
    tc = winenv.toolchain()
    env, cl, link = tc.env(rt), tc.tool('cl.exe'), tc.tool('link.exe')
    arch, need = winenv.tuning(mode)
    srcs = [os.path.join(out, f) for f in sorted(os.listdir(out)) if UNIT.fullmatch(f)] + [os.path.join(rt, 'rattle_fast_rt.c')]
    if shims: srcs.append(os.path.join(rt, 'rattle_tune.c'))
    hdr = max(os.path.getmtime(os.path.join(rt, h)) for h in ('rattle_fast.h', 'rattle_win_rt.h', 'rattle_isa.h'))
    said = ' '.join([tc.vc, tc.sdk, opt, 'need=%d' % need, 'shims=%d' % bool(shims)] + arch)
    flags = os.path.join(out, 'build.flags')
    obj = lambda s: os.path.join(out, os.path.basename(s)[:-2] + '.obj')
    # every object here is of the compiler and the options in build.flags, also after a build that was
    # interrupted: so --resume can mix no two CPUs' code
    try:
        with open(flags, encoding='utf-8') as f: same = f.read() == said
    except OSError: same = False
    if not (resume and same):
        for s in srcs:
            if os.path.exists(obj(s)): os.remove(obj(s))
    with open(flags, 'w', encoding='utf-8') as f: f.write(said)
    todo = [s for s in srcs if not (os.path.exists(obj(s)) and os.path.getmtime(obj(s)) > max(hdr, os.path.getmtime(s)))]
    big = len(srcs) > 40 or max(map(os.path.getsize, srcs)) > 1 << 20
    n = jobs or winenv.plan(BIG_UNIT if big else SMALL_UNIT, out).compile_jobs
    say('%s, %d units, %d jobs (%.1f GB free)' % (mode, len(todo), n, winenv.memory().free / 2**30))
    failed, done = [], [0]
    def compile_(s):
        if len(failed) > 5:
            return
        # the hand-written units: the baseline, so that they run anywhere, and with stack cookies
        own = os.path.dirname(s) == rt
        more = ['/DRATTLE_NEED_ISA=%d' % need] + (['/DTUNE_BUILTIN'] if shims else []) if own else ['/GS-'] + arch
        r = subprocess.run([cl, '/nologo', '/c', opt, '/MT', '/Brepro', '/fp:precise', '/W3', '/bigobj'] + more + ['/Fo' + obj(s), s],
                           env=env, capture_output=True, text=True, errors='replace')
        done[0] += 1
        if r.returncode:
            failed.append(s)
            if os.path.exists(obj(s)): os.remove(obj(s))
        msg = [l for l in (r.stdout + r.stderr).splitlines() if ' error ' in l or 'warning' in l]
        if msg:
            say('%s: %s' % (os.path.basename(s), '\n  '.join(msg[:8])))
        if done[0] % 20 == 0:
            say('%d/%d, %.0f s' % (done[0], len(todo), time.time() - t0))
    with ThreadPoolExecutor(n) as ex:
        list(ex.map(compile_, todo))
    if failed:
        say('%d units failed' % len(failed))
        raise SystemExit(1)
    exe = os.path.join(out, name + '.exe')
    rsp = os.path.join(out, 'link.rsp')
    libs = [without_home(l, out) for l in libs]
    with open(rsp, 'w', encoding='utf-16') as f:         # with its byte order mark: any folder's name
        f.write('\n'.join('"%s"' % x for x in [obj(s) for s in srcs] + libs) + '\n' + '\n'.join(SYSTEM_LIBS))
    r = subprocess.run([link, '/nologo', '/Brepro', '/OUT:' + exe, '/MAP:' + exe[:-4] + '.map', '/SUBSYSTEM:CONSOLE', '/STACK:0x10000000',
                        '/OPT:REF', '/INCREMENTAL:NO', '/DYNAMICBASE', '/HIGHENTROPYVA', '/NXCOMPAT',
                        '/DEPENDENTLOADFLAG:0x800',       # DLLs from System32 only, never from the program's folder
                        '/NODEFAULTLIB:oldnames.lib',
                        '/NODEFAULTLIB:msvcrt.lib', '/NODEFAULTLIB:vcruntime.lib', '@' + rsp], env=env, capture_output=True, text=True, errors='replace')
    if r.returncode:
        say('link failed (%d)\n%s' % (r.returncode, (r.stdout + r.stderr)[-6000:]))
        raise SystemExit(1)
    say('built %s, %d bytes, %.0f s' % (exe, os.path.getsize(exe), time.time() - t0))

if __name__ == '__main__':
    main()
