#!/usr/bin/env python3
"""run_native.py - the m1, m2, m3, m4 and multicrate programs with nothing from Linux: the native
rattle.exe compiles each from source, mir2c.py and cl make the .exe as rattle-win.ps1 does, and exit
code and stdout have to be the expected ones. If mir/ still has the MIR that the Linux compiler wrote
for a program (rattle-win.ps1 leaves it there), the native one has to be the same, byte for byte. MIR
has the path of its source in it, so the native compiler gets the path that Linux got, /mnt/e/...: for
the time of the run a free drive letter (subst) stands for a folder with copies of the sources there.
usage: run_native.py [--jobs N] [--linux-mir N] COMPILER LIB [suite/name ...]
  COMPILER  a native rattle.exe      LIB  the .rti and .rtc files of ~/.rattle/lib
  --linux-mir N   fail unless at least N programs could be compared with Linux
Exit 0 only if every program passed."""
import sys, os, json, glob, shutil, string, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'stage1'))
import build as B
LIBS = ['core', 'access', 'alloc', 'os', 'std']                   # as in rattle-win.ps1
M1 = {'hello': (0, 'hello\n'), 'fib': (55, ''), 'arith': (0, '')}

def main():
    av, jobs, need = sys.argv[1:], 6, 0
    if '--jobs' in av:
        i = av.index('--jobs'); jobs = int(av[i + 1]); del av[i:i + 2]
    if '--linux-mir' in av:
        i = av.index('--linux-mir'); need = int(av[i + 1]); del av[i:i + 2]
    if len(av) < 2:
        raise SystemExit(__doc__)
    compiler, lib, only = os.path.abspath(av[0]), os.path.abspath(av[1]), av[2:]
    work = [('m1', n, os.path.join(ROOT, 'examples', n + '.rt'), {'exit': e, 'stdout': s}, []) for n, (e, s) in M1.items()]
    for s in ('m2', 'm3', 'm4', 'multicrate'):
        for p in sorted(glob.glob(os.path.join(ROOT, 'tests', s, '*.rt'))):
            n = os.path.basename(p)[:-3]
            with open(p[:-3] + '.expect.json', encoding='utf-8') as f:
                deps = [('rwdep', os.path.join(ROOT, 'tests', s, 'rwdep', 'lib.rt'))] if s == 'multicrate' else []
                work.append((s, n, p, json.load(f), deps))
    work = [w for w in work if not only or '%s/%s' % w[:2] in only]
    env = dict(os.environ, INCLUDE=';'.join([B.VC + r'\include'] + [r'%s\Include\%s\%s' % (B.KIT, B.SDK, x) for x in ('ucrt', 'um', 'shared')]),
               LIB=';'.join([B.VC + r'\lib\x64'] + [r'%s\Lib\%s\%s\x64' % (B.KIT, B.SDK, x) for x in ('ucrt', 'um')]))
    tool = lambda n: os.path.join(B.VC, 'bin', 'Hostx64', 'x64', n)

    linux_path = lambda p: '/mnt/%s%s' % (p[0].lower(), p[2:].replace(os.sep, '/'))
    top = tempfile.mkdtemp(dir=os.path.join(ROOT, 'out'), prefix='native-')
    for p in {q for w in work for q in [w[2]] + [d[1] for d in w[4]]}:
        to = top + linux_path(p).replace('/', os.sep)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        shutil.copy(p, to)
    drive = next(c + ':' for c in reversed(string.ascii_uppercase) if not os.path.exists(c + ':\\'))
    subprocess.run(['subst', drive, top], check=True)

    def one(w):
        suite, name, source, want, deps = w
        out = os.path.join(ROOT, 'out', 'tests', 'native', suite, name)
        shutil.rmtree(out, ignore_errors=True)
        cwd = os.path.join(out, 'out', 'tests', suite)             # as in run_fast.py
        os.makedirs(cwd)
        def step(*words, at=out):
            r = subprocess.run(words, cwd=at, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            if r.returncode:
                raise RuntimeError('%s exit=%d: %s' % (' '.join(os.path.basename(x) for x in words[:2]), r.returncode, r.stdout[-600:].decode('utf-8', 'replace')))
        flags = ['--library-crates', 'core,os,access,heap,global,alloc,std']
        for o, e in (('--interface', 'rti'), ('--codegen-interface', 'rtc')):
            for c in LIBS:
                flags += [o, os.path.join(lib, '%s.%s' % (c, e))]
        stem = lambda n, e: os.path.join(out, '%s.%s' % (n, e))
        linux = 'no Linux MIR'
        try:
            bodies = []
            for d, root in deps:
                for s, e, more in (('interface', 'rti', []), ('codegen-interface', 'rtc', []), ('bodies', 'rtb', ['--export-output', stem(d, 'rtg')])):
                    step(compiler, s, '--crate-name', d, '--output', stem(d, e), *more, *flags, linux_path(root), at=drive + '\\')
                flags += ['--interface', stem(d, 'rti'), '--codegen-interface', stem(d, 'rtc')]
                bodies.append(d + '.rtb')
            step(compiler, 'mir', '--crate-name', name, '--output', stem(name, 'mir'), *flags, linux_path(source), at=drive + '\\')
            ref = os.path.join(ROOT, 'mir', name + '.mir')
            if os.path.exists(ref):
                with open(ref, 'rb') as x, open(os.path.join(out, name + '.mir'), 'rb') as y:
                    linux = 'same' if x.read() == y.read() else 'MIR DIFFERS FROM LINUX'
            step(sys.executable, os.path.join(ROOT, 'tools', 'mir2c.py'), name + '.mir', os.path.join(ROOT, 'tools'), name + '.c', *bodies)
            shutil.copy(os.path.join(ROOT, 'runtime', 'rattle_win_rt.h'), out)
            step(tool('ml64.exe'), '/nologo', '/c', '/Fochkstk.obj', os.path.join(ROOT, 'runtime', 'chkstk.asm'))
            step(tool('cl.exe'), '/nologo', '/O2', '/GS-', name + '.c', '/Fe:' + name + '.exe', '/link', '/NODEFAULTLIB',
                 '/ENTRY:rattle_start', '/SUBSYSTEM:CONSOLE', 'kernel32.lib', 'chkstk.obj')
            exe = os.path.join(out, name + '.exe')
            r = subprocess.run('"%s" %s' % (exe, want['cmdline']) if 'cmdline' in want else [exe], cwd=cwd, capture_output=True, timeout=120)
            got = r.stdout.decode('utf-8', 'replace').replace('\r\n', '\n')
            if (r.returncode, got) != (want['exit'], want['stdout']):
                raise RuntimeError('exit=%d want=%d stdout=%r want %r' % (r.returncode, want['exit'], got[:300], want['stdout'][:300]))
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            return suite, name, linux, str(e)
        return suite, name, linux, None if linux != 'MIR DIFFERS FROM LINUX' else linux

    t = time.time()
    res = []
    try:
        with ThreadPoolExecutor(jobs) as ex:
            for r in ex.map(one, work):
                res.append(r)
                if r[3]:
                    print('FAIL %s/%s: %s' % (r[0], r[1], r[3]), flush=True)
    finally:
        subprocess.run(['subst', drive, '/d'])
        shutil.rmtree(top, ignore_errors=True)
    bad, same = sum(r[3] is not None for r in res), sum(r[2] == 'same' for r in res)
    print('suite=native pass=%d fail=%d linux-mir-identical=%d secs=%.0f' % (len(res) - bad, bad, same, time.time() - t))
    sys.exit(1 if bad or not res or same < need else 0)

if __name__ == '__main__':
    main()
