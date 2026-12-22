#!/usr/bin/env python3
"""run.py - upstream's `rattle-run` for Windows: compiles one Rattle program to a native x64 .exe and
runs it. The compiler is the native rattle.exe, and nothing here uses WSL.

usage: run.py [OPTION]... FILE.rt|CRATE_DIR [-- ARGUMENT...]
  --unproved        compile without checking any proof (default)
  --proved          check the proofs, and compile only if the program gets a verdict
  --release         -O3 for the verdict's own executable
  --name NAME       the crate's name (default: the file's or folder's name)
  -o, --output FILE also copy the .exe to FILE
  --build-only      do not run the program
  --axiom NAME      allow an axiom in a proved build
  --threads COUNT   threads for the proving steps (default 4)
  --compiler EXE    default out/stage2/rattle/rattle.exe
  --home DIR        a folder with ~/.rattle's toolchain/, symlinks followed (default out/stage2/home)
  --work DIR        where the files go (default out/stage2/run/NAME-MODE)

What --proved says: rattle.exe checked the program's theorem, and the verdict step wrote the Linux
executable that the theorem is about (NAME.verdict). The .exe is made from the same source by
tools/cgen.py and MSVC, which no theorem covers."""
import sys, os, re, shutil, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import launch, prove

def die(s):
    print('run: ' + s, file=sys.stderr)
    sys.exit(2)

def main():
    av, o = sys.argv[1:], {'mode': 'unproved', 'axioms': [], 'level': [], 'run': True}
    value = {'--name': 'name', '-o': 'output', '--output': 'output', '--threads': 'threads', '--compiler': 'compiler', '--home': 'home', '--work': 'work'}
    while av and av[0].startswith('-') and av[0] != '--':
        a = av.pop(0)
        if a in ('--unproved', '--proved'): o['mode'] = a[2:]
        elif a in ('--release', '-O3'): o['level'] = ['-O3']
        elif a == '--build-only': o['run'] = False
        elif a in ('-h', '--help'): print(__doc__); return 0
        elif a not in value and a != '--axiom': die('unknown option ' + a)
        elif not av: die(a + ' needs a value')
        elif a == '--axiom': o['axioms'] += [a, av.pop(0)]
        else: o[value[a]] = av.pop(0)
    if not av:
        print(__doc__, file=sys.stderr); return 2
    source, args = os.path.abspath(av[0]), av[1:]
    if args[:1] == ['--']:
        args = args[1:]
    compiler = os.path.abspath(o.get('compiler') or os.path.join(ROOT, 'out', 'stage2', 'rattle', 'rattle.exe'))
    home = os.path.abspath(o.get('home') or os.path.join(ROOT, 'out', 'stage2', 'home'))
    steps, cwd = os.path.join(home, 'toolchain', 'steps'), os.path.join(home, 'toolchain', 'root')
    if not os.path.isfile(compiler): die('no compiler at ' + compiler)
    if not os.path.isfile(os.path.join(steps, 'layout')): die('no toolchain in ' + home)
    with open(os.path.join(steps, 'layout'), encoding='utf-8') as f:
        layout = dict(l.split('=', 1) for l in f.read().splitlines() if '=' in l)

    crate, root = None, source
    if os.path.isdir(source):
        crate = source
        found = [p for p in (os.path.join(crate, 'src', n) for n in ('main.rt', 'main.rs')) if os.path.isfile(p)]
        if not found: die('%s has no src/main.rt' % source)
        root = found[0]
    elif not os.path.isfile(source):
        die('%s is not a file or a folder' % source)
    base = os.path.basename(source)
    name = re.sub('[^A-Za-z0-9_]', '_', o.get('name') or (base if crate else os.path.splitext(base)[0]))
    if not name or name[0].isdigit(): name = '_' + name
    if name in layout['LIBRARY'].split(','): die("the crate can't be named %s, which is a library crate; pass --name" % name)

    work = os.path.abspath(o.get('work') or os.path.join(ROOT, 'out', 'stage2', 'run', '%s-%s' % (name, o['mode'])))
    os.makedirs(work, exist_ok=True)
    stem, exe = os.path.join(work, name), os.path.join(work, name + '.exe')
    slashes = lambda p: p.replace(os.sep, '/')
    for old in [exe] + [stem + e for e in ('.mir', '.verdict', '.theorem', '.rtb')]:
        if os.path.exists(old): os.remove(old)
    for old in os.listdir(work):                      # units of an earlier, larger program
        if re.fullmatch(r'(u_\d+|data)\.(c|obj)', old): os.remove(os.path.join(work, old))

    if o['mode'] == 'proved':
        more = prove.extra(crate, slashes) if crate else []
        for s in prove.STEPS:
            options = [] if s == 'bodies' else o['axioms'] + (o['level'] if s == 'verdict' else [])
            shutil.rmtree('%s.%s.cache' % (stem, s), ignore_errors=True)
            r = launch.run([compiler] + prove.arguments(home, s, name, slashes(root), slashes(stem), more, options, o.get('threads', 4)), cwd=cwd)
            if r.returncode: return r.returncode
        if not os.path.exists(stem + '.verdict') or not os.path.getsize(stem + '.verdict'):
            die('the verdict step wrote no executable')

    r = launch.run([compiler] + prove.mir_words(home, name, slashes(root), slashes(stem) + '.mir'), cwd=cwd)
    if r.returncode: return r.returncode
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), name, stem + '.mir', work],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode or not os.path.exists(exe):
        sys.stderr.write(r.stdout.decode('utf-8', 'replace')); die('no .exe')
    if o.get('output'): shutil.copyfile(exe, o['output'])
    if not o['run']:
        print(exe); return 0
    sys.stdout.flush()
    return subprocess.run([exe] + args).returncode

if __name__ == '__main__':
    sys.exit(main())
