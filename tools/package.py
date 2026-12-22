#!/usr/bin/env python3
"""package.py - one folder with the whole toolchain, to copy to any x64 PC with Windows 10 or 11: the
compiler and the auto-tuner (both for the x64 baseline), the runtime, the drivers and the library.

usage: package.py [--proofs] [--compiler EXE] [--home DIR] [--release DIR [--url URL]] OUTDIR
  --compiler EXE  a rattle.exe that stage1/build.py or stage2/selfhost.py made with --portable
                  (default out/toolchain/rattle.exe)
  --home DIR      as for stage2/run.py (default out/stage2/home)
  --proofs        also the library's proofs, 3 GB, for `rattle-run --proved`. stage2/provelib.py has to have
                  run in HOME with this same compiler: antt trusts no other build's files
  --release DIR   also what a release consists of, in a new or empty folder: rattle-win-x64.zip (OUTDIR as the
                  folder rattle-win), install.ps1, and SHA256SUMS.txt for the two
  --url URL       https://..., where these three will be: then `irm URL/install.ps1 | iex` installs them
OUTDIR has to be new or empty. The other PC needs CPython 3.9 or later, and MSVC with a Windows SDK (the free
Visual Studio Build Tools, "Desktop development with C++"); both are found there, nothing is configured.
Then:      OUTDIR\\bin\\rattle-run --portable --build-only -o app.exe app.rt
docs/windows-toolchain.md says the rest. Before it ends this looks into every file for the names of this PC,
its user and its folders, and writes SHA256SUMS. LICENSE, NOTICE and notices/ go with it."""
import sys, os, re, hashlib, shutil, zipfile
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import winenv

ZIP = 'rattle-win-x64.zip'
OURS = ['LICENSE', 'NOTICE', 'bin/rattle.cmd', 'bin/rattle-run.cmd', 'bin/rattle-run.ps1', 'docs/windows-toolchain.md', 'examples/hello.rt', 'examples/fib.rt',
        'runtime/rattle_fast.h', 'runtime/rattle_fast_rt.c', 'runtime/rattle_win_rt.h', 'runtime/rattle_isa.h', 'runtime/rattle_tune.c',
        'stage1/build.py', 'stage2/run.py', 'stage2/launch.py', 'stage2/prove.py',
        'tools/winenv.py', 'tools/cgen.py', 'tools/mir2c.py', 'tools/mirdump.py', 'tools/bodiesdump.py', 'tools/layout.py', 'tools/concrete.py']
LIBRARY = ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']
BIN = 'toolchain/root/bazel-out/k8-fastbuild/bin'

def copy(a, b):
    os.makedirs(os.path.dirname(b), exist_ok=True)
    shutil.copyfile(a, b)

def files_of(top):
    return sorted(os.path.relpath(os.path.join(b, n), top).replace(os.sep, '/') for b, _, names in os.walk(top) for n in names)

def private():
    """What must be in no file: this PC's name, its user's, their folder, and this repository's place."""
    words = {ROOT, os.path.expanduser('~'), os.environ.get('COMPUTERNAME', '')}
    user = os.environ.get('USERNAME', '')
    if user:                             # as a folder: one like Admin is part of ordinary words
        words.add('\\%s\\' % user)
    words = {w for w in words if len(w) > 3}
    words |= {w.replace('\\', '/') for w in words} | {w.replace('\\', '\\\\') for w in words}
    both = {w.lower().encode(c) for w in words for c in ('utf-8', 'utf-16-le')}
    return re.compile(b'|'.join(sorted(map(re.escape, both))) + rb'|/(?:home|users)/(?!runner/)[a-z0-9._-]+/')

def look(path, word):
    """(SHA-256, the private words in it)"""
    h, found, tail = hashlib.sha256(), set(), b''
    with open(path, 'rb') as f:
        while True:
            b = f.read(1 << 24)
            if not b:
                return h.hexdigest(), found
            h.update(b)
            found |= set(m.group(0) for m in word.finditer(tail + b.lower()))
            tail = b[-1024:].lower()

def release(out, to, url):
    """rattle-win-x64.zip, install.ps1 and SHA256SUMS.txt; the same bytes for the same OUTDIR"""
    with zipfile.ZipFile(os.path.join(to, ZIP), 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in files_of(out):
            i = zipfile.ZipInfo('rattle-win/' + n, (1980, 1, 1, 0, 0, 0))
            i.compress_type, i.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            with open(os.path.join(out, *n.split('/')), 'rb') as f, z.open(i, 'w', force_zip64=True) as g:
                shutil.copyfileobj(f, g, 1 << 20)
    with open(os.path.join(ROOT, 'install.ps1'), encoding='utf-8', newline='') as f:
        s = f.read().replace('\r\n', '\n')
    if s.count("$url = ''\n") != 1 or "$zipName = '%s'\n" % ZIP not in s:
        raise SystemExit('package: install.ps1 is not the one that belongs to this script')
    with open(os.path.join(to, 'install.ps1'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(s.replace("$url = ''\n", "$url = '%s'\n" % url))
    with open(os.path.join(to, 'SHA256SUMS.txt'), 'w', encoding='utf-8', newline='\n') as f:
        for n in ('install.ps1', ZIP):
            h = hashlib.sha256()
            with open(os.path.join(to, n), 'rb') as g:
                for b in iter(lambda: g.read(1 << 24), b''): h.update(b)
            f.write('%s  %s\n' % (h.hexdigest(), n))
    print('package: %s, %.0f MB' % (os.path.join(to, ZIP), os.path.getsize(os.path.join(to, ZIP)) / 2**20))

def main():
    to, url = '', ''
    av, proofs, compiler, home = sys.argv[1:], False, os.path.join(ROOT, 'out', 'toolchain', 'rattle.exe'), os.path.join(ROOT, 'out', 'stage2', 'home')
    while av and av[0].startswith('--'):
        o = av.pop(0)
        if o == '--proofs': proofs = True
        elif o == '--compiler' and av: compiler = av.pop(0)
        elif o == '--home' and av: home = av.pop(0)
        elif o == '--release' and av: to = os.path.abspath(av.pop(0))
        elif o == '--url' and av: url = av.pop(0)
        else: raise SystemExit(__doc__)
    if len(av) != 1:
        raise SystemExit(__doc__)
    if url and not (to and re.fullmatch(r"https://[A-Za-z0-9._~:/%+@-]+", url)):
        raise SystemExit('package: --url goes with --release, and is https://...')
    out = os.path.abspath(av[0])
    below = lambda a, b: os.path.normcase(os.path.join(a, '')).startswith(os.path.normcase(os.path.join(b, '')))
    if to and (below(to, out) or below(out, to)):
        raise SystemExit('package: OUTDIR and the --release folder have to be apart')
    for d in filter(None, (out, to)):
        os.makedirs(d, exist_ok=True)
        if os.listdir(d):
            raise SystemExit('package: %s is not empty' % d)
    flags = os.path.join(os.path.dirname(os.path.abspath(compiler)), 'build.flags')
    if os.path.exists(flags):
        with open(flags, encoding='utf-8') as f:
            if '/arch:' in f.read():
                raise SystemExit('package: %s was built with --tune=native; build it with --portable' % compiler)
    at = lambda p: os.path.join(out, *p.split('/'))
    for p in OURS:
        copy(os.path.join(ROOT, *p.split('/')), at(p))
    copy(compiler, at('bin/rattle.exe'))
    tc = winenv.toolchain()
    winenv.compile_tuner(tc, at('bin/rattle_tune.dll'), 'dll')
    winenv.compile_tuner(tc, at('bin/rattle-tune.exe'), 'exe')
    for c in LIBRARY:                                  # the library's bodies, which cgen.py reads beside itself
        copy(os.path.join(home, 'lib', c + '.rtb'), at('tools/%s.rtb' % c))
    copy(os.path.join(home, 'UPSTREAM_COMMIT'), at('UPSTREAM_COMMIT'))
    for n in files_of(os.path.join(ROOT, 'notices')):
        copy(os.path.join(ROOT, 'notices', *n.split('/')), at('notices/' + n))
    if proofs:
        shutil.copytree(os.path.join(home, 'toolchain'), at('toolchain-home/toolchain'))
    else:
        for n in os.listdir(os.path.join(home, 'toolchain', 'steps')):
            copy(os.path.join(home, 'toolchain', 'steps', n), at('toolchain-home/toolchain/steps/' + n))
        for c in LIBRARY:
            for e in ('rti', 'rtc'):
                p = os.path.join(home, *BIN.split('/'), 'library', c, '%s.%s' % (c, e))
                if os.path.exists(p):
                    copy(p, at('toolchain-home/%s/library/%s/%s.%s' % (BIN, c, c, e)))
    names, word = files_of(out), private()
    with ThreadPoolExecutor(winenv.plan(1 << 28, out).compile_jobs) as ex:
        seen = list(ex.map(lambda n: look(at(n), word), names))
    leaks = [(n, sorted(w)[:3]) for n, (_, w) in zip(names, seen) if w]
    if leaks:
        raise SystemExit('package: private names in %d files, such as %s: %s' % (len(leaks), *leaks[0]))
    with open(at('SHA256SUMS'), 'w', encoding='utf-8', newline='\n') as f:
        f.writelines('%s  %s\n' % (h, n) for n, (h, _) in zip(names, seen))
    print('package: %s, %d files, %.0f MB, no private names' % (out, len(names), sum(os.path.getsize(at(n)) for n in names) / 2**20))
    if to:
        release(out, to, url)

if __name__ == '__main__':
    main()
