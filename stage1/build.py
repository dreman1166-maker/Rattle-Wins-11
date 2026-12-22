#!/usr/bin/env python3
"""build.py - Stage-1: Rattle MIR -> C (tools/cgen.py) -> native Windows x64 .exe with MSVC /MT.

usage: build.py [--shims antt.shims] [--link LIB]... [--opt /O2] [--no-emit] [--resume] [--jobs N]
                NAME MIR OUTDIR [DEP.bodies ...]
The number of parallel cl processes follows from the memory that is free when it starts, never
from the core count alone. --no-emit keeps the C already in OUTDIR; --resume also keeps every
object newer than its source and the headers. A DEP written @ORDER stands for NAME.bodies beside the
file ORDER for each crate it lists (Bazel labels, dependencies first), but the library's.
The same C gives the same program, byte for byte (/Brepro: no times in it).
"""
import sys, os, subprocess, ctypes, time, shutil
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VC = r'C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Tools\MSVC\14.50.35717'
KIT = r'C:\Program Files (x86)\Windows Kits\10'
SDK = '10.0.26100.0'
JOB_BYTES = 1500 << 20        # memory set aside for one cl process
KEEP_FREE = 12 << 30          # memory left alone for the rest of the PC
SYSTEM_LIBS = ['kernel32.lib', 'ntdll.lib', 'userenv.lib', 'ws2_32.lib', 'dbghelp.lib', 'bcrypt.lib', 'advapi32.lib']

class MemoryStatus(ctypes.Structure):
    _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ('phys', 'free', 'commit', 'commit_free', 'virt', 'virt_free', 'ext')]

def free_memory():
    m = MemoryStatus()
    m.length = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return min(m.free, m.commit_free)

def main():
    av, shims, libs, opt, emit, resume, jobs = sys.argv[1:], None, [], '/O2', True, False, 0
    while av and av[0].startswith('--'):
        o = av.pop(0)
        if o == '--shims': shims = os.path.abspath(av.pop(0))
        elif o == '--link': libs.append(os.path.abspath(av.pop(0)))
        elif o == '--opt': opt = av.pop(0)
        elif o == '--no-emit': emit = False
        elif o == '--resume': emit, resume = False, True
        elif o == '--jobs': jobs = int(av.pop(0))
        else: raise SystemExit('build: unknown option ' + o)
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
    t0 = time.time()
    if emit:
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'cgen.py')] + (['--shims', shims] if shims else [])
                           + [mir, os.path.join(ROOT, 'tools'), out] + deps)
        if r.returncode:
            raise SystemExit(r.returncode)
        say('emitted in %.0f s' % (time.time() - t0))
    rt = os.path.join(ROOT, 'runtime')
    env = dict(os.environ, INCLUDE=';'.join([VC + r'\include', rt] + [r'%s\Include\%s\%s' % (KIT, SDK, d) for d in ('ucrt', 'um', 'shared')]),
               LIB=';'.join([VC + r'\lib\x64'] + [r'%s\Lib\%s\%s\x64' % (KIT, SDK, d) for d in ('ucrt', 'um')]))
    cl, link = VC + r'\bin\Hostx64\x64\cl.exe', VC + r'\bin\Hostx64\x64\link.exe'
    srcs = [os.path.join(out, f) for f in sorted(os.listdir(out)) if f.endswith('.c')] + [os.path.join(rt, 'rattle_fast_rt.c')]
    hdr = max(os.path.getmtime(os.path.join(rt, h)) for h in ('rattle_fast.h', 'rattle_win_rt.h'))
    obj = lambda s: os.path.join(out, os.path.basename(s)[:-2] + '.obj')
    todo = [s for s in srcs if not (resume and os.path.exists(obj(s)) and os.path.getmtime(obj(s)) > max(hdr, os.path.getmtime(s)))]
    free = free_memory()
    n = jobs or max(1, min((os.cpu_count() or 4) - 2, (free - KEEP_FREE) // JOB_BYTES))
    say('%d units, %d jobs (%.1f GB free)' % (len(todo), n, free / 2**30))
    failed, done = [], [0]
    def compile_(s):
        if len(failed) > 5:
            return
        r = subprocess.run([cl, '/nologo', '/c', opt, '/MT', '/Brepro', '/GS-', '/W3', '/bigobj', '/Fo' + obj(s), s],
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
    with open(rsp, 'w') as f:
        f.write('\n'.join('"%s"' % x for x in [obj(s) for s in srcs] + libs) + '\n' + '\n'.join(SYSTEM_LIBS))
    r = subprocess.run([link, '/nologo', '/Brepro', '/OUT:' + exe, '/MAP:' + exe[:-4] + '.map', '/SUBSYSTEM:CONSOLE', '/STACK:0x10000000',
                        '/OPT:REF', '/INCREMENTAL:NO', '/NODEFAULTLIB:oldnames.lib',
                        '/NODEFAULTLIB:msvcrt.lib', '/NODEFAULTLIB:vcruntime.lib', '@' + rsp], env=env, capture_output=True, text=True, errors='replace')
    if r.returncode:
        say('link failed (%d)\n%s' % (r.returncode, (r.stdout + r.stderr)[-6000:]))
        raise SystemExit(1)
    say('built %s, %d bytes, %.0f s' % (exe, os.path.getsize(exe), time.time() - t0))

if __name__ == '__main__':
    main()
