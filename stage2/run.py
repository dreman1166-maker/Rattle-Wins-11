#!/usr/bin/env python3
"""run.py - upstream's `rattle-run` for Windows: compiles one Rattle program to a native x64 .exe and
runs it. The compiler is the native rattle.exe, and nothing here uses WSL.

usage: run.py [OPTION]... FILE.rt|CRATE_DIR [-- ARGUMENT...]
  --tune=native     for this PC's CPU (default); elsewhere the program may say that it needs a newer one
  --portable        for every x64 PC: one .exe to give away, which needs nothing but Windows itself
  --unproved        compile without checking any proof (default)
  --proved          check the proofs, and compile only if the program gets a verdict
  --release         -O3 for the verdict's own executable
  --name NAME       the crate's name (default: the file's or folder's name)
  -o, --output FILE also copy the .exe to FILE
  --build-only      do not run the program
  --axiom NAME      allow an axiom in a proved build
  --dep NAME=ROOT   a library crate that the program uses, as its lib.rt; each after the ones it needs
                    itself (with --unproved only)
  --threads COUNT   threads for the proving steps (default: from the PC's cores and free memory)
  --compiler EXE    default bin/rattle.exe, or out/toolchain/rattle.exe in a clone
  --home DIR        a folder with ~/.rattle's toolchain/, symlinks followed (default toolchain-home beside
                    bin/, or out/stage2/home in a clone)
  --work DIR        where the files go: a new or empty folder, or one of an earlier run (default a folder of this source's own, in %LOCALAPPDATA%\\rattle-win\\build)

What --proved says: rattle.exe checked the program's theorem, and the verdict step wrote the Linux
executable that the theorem is about (NAME.verdict). The .exe is made from the same source by
tools/cgen.py and MSVC, which no theorem covers."""
import sys, os, re, base64, hashlib, msvcrt, shutil, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import launch, prove, winenv
LOCK = '.rattle-lock'                     # also the sign that a folder is this script's
DEVICES = re.compile(r'(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9]|conin|conout)$')      # no file can have these names

def die(s):
    print('run: ' + s, file=sys.stderr)
    sys.exit(2)

def first(*paths):
    return next((p for p in paths if os.path.exists(p)), paths[0])

def digest(files):
    h = hashlib.sha256()
    for p in sorted(files):
        try:
            with open(p, 'rb') as f:
                b = f.read()
        except OSError:                               # the compiler cannot read it either
            b = b'(cannot be read)'
        h.update(b'%d %d ' % (len(p), len(b)) + p.encode('utf-8', 'surrogatepass') + b)
    return h.hexdigest()

def sources(crate, root, work):
    """Every file that a step may read of the program. The compiler takes modules and included files from below
    the root's folder only (compiler/driver/src/modules/paths.rt), so that folder is all there is to look at."""
    with open(root, 'rb') as f:
        if not crate and not re.search(rb'\bmod\b|include', f.read()):
            return [root]
    found, others, seen, todo = [], [], set(), [crate or os.path.dirname(root)]
    work = os.path.normcase(os.path.realpath(work))
    while todo:
        d = todo.pop()
        real = os.path.normcase(os.path.realpath(d))
        if real in seen or real == work:              # links are followed, as the compiler does, and once
            continue
        seen.add(real)
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue                                  # the compiler cannot read it either
        # another build's --work: what it writes there is no source, unless it looks like one
        busy = any(e.name == LOCK for e in entries)
        for e in entries:
            if os.path.isdir(e.path): todo.append(e.path)
            elif os.path.isfile(e.path):
                if e.name.lower().endswith(('.rt', '.rs', '.antt', '.bazel')): found.append(e.path)
                elif not busy: others.append(e.path)
    for p in found:                                   # include_str!("any.file")
        if p.lower().endswith(('.rt', '.rs')):
            try:
                with open(p, 'rb') as f:
                    text = f.read()
            except OSError:
                continue
            if b'include' in text:
                return found + others
    return found

def run_it(words, lock):
    """Starts the program, gives the folder back for the next build, and waits for the program."""
    p = subprocess.Popen(words)
    lock.close()
    while True:
        try:
            return p.wait()
        except KeyboardInterrupt:                     # Ctrl+C goes to the program too, and is its to answer
            pass

def main():
    for f in (sys.stdout, sys.stderr):        # a folder's name may have letters that the console's code page has not
        f.reconfigure(errors='backslashreplace')
    av = sys.argv[1:]
    if av == ['--arguments-from-environment']:        # from rattle-run.ps1
        av = base64.b64decode(os.environ.pop('RATTLE_RUN_ARGUMENTS')).decode('utf-16-le', 'surrogatepass').split('\0')[1:-1]
    o = {'tune': 'native', 'deps': [], 'mode': 'unproved', 'axioms': [], 'level': [], 'run': True}
    value = {'--name': 'name', '-o': 'output', '--output': 'output', '--threads': 'threads', '--compiler': 'compiler', '--home': 'home', '--work': 'work'}
    while av and av[0].startswith('-') and av[0] != '--':
        a = av.pop(0)
        if a in ('--unproved', '--proved'): o['mode'] = a[2:]
        elif a in ('--release', '-O3'): o['level'] = ['-O3']
        elif a == '--build-only': o['run'] = False
        elif winenv.tune_option(a): o['tune'] = winenv.tune_option(a)
        elif a in ('-h', '--help'): print(__doc__); return 0
        elif a not in value and a not in ('--axiom', '--dep'): die('unknown option ' + a)
        elif not av: die(a + ' needs a value')
        elif a == '--axiom': o['axioms'] += [a, av.pop(0)]
        elif a == '--dep': o['deps'].append(av.pop(0))
        else: o[value[a]] = av.pop(0)
    if not av:
        print(__doc__, file=sys.stderr); return 2
    source, args = os.path.abspath(av[0]), av[1:]
    if args[:1] == ['--']:
        args = args[1:]
    compiler = os.path.abspath(o.get('compiler') or first(os.path.join(ROOT, 'bin', 'rattle.exe'), os.path.join(ROOT, 'out', 'toolchain', 'rattle.exe')))
    home = os.path.abspath(o.get('home') or first(os.path.join(ROOT, 'toolchain-home'), os.path.join(ROOT, 'out', 'stage2', 'home')))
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
    if not name or name[0].isdigit() or DEVICES.match(name): name = '_' + name
    if name in layout['LIBRARY'].split(','): die("the crate can't be named %s, which is a library crate; pass --name" % name)

    deps = []
    for d in o['deps']:
        dep, _, lib = d.partition('=')
        if not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*', dep) or DEVICES.match(dep) or not os.path.isfile(lib): die('--dep %s is not NAME=ROOT.rt' % d)
        if dep in layout['LIBRARY'].split(',') or dep in [name] + [x for x, _ in deps]: die('two crates have the name ' + dep)
        deps.append((dep, os.path.abspath(lib)))
    if deps and o['mode'] == 'proved': die('--proved checks a program of one crate; it has no --dep')

    # a folder for each source and mode, so that two programs called main.rt, or two builds, never share one
    own = hashlib.sha256(os.path.normcase(source).encode('utf-8', 'surrogatepass')).hexdigest()[:12]
    base = os.environ.get('LOCALAPPDATA', '')
    base = os.path.join(base, 'rattle-win', 'build') if os.path.isabs(base) else os.path.join(ROOT, 'out', 'build')
    work = os.path.abspath(o.get('work') or os.path.join(base, '%s-%s-%s-%s' % (name, o['mode'], o['tune'], own)))
    os.makedirs(work, exist_ok=True)
    if o.get('work') and os.listdir(work) and not os.path.exists(os.path.join(work, LOCK)):
        die('%s has files that are not from an earlier run; --work needs a folder of its own' % work)
    lock = open(os.path.join(work, LOCK), 'w')         # Windows gives it back when this process ends
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        die('another build of this program is running in ' + work)
    stem, exe = os.path.join(work, name), os.path.join(work, name + '.exe')
    slashes = lambda p: p.replace(os.sep, '/')
    for n in os.listdir(work):                        # programs that were still running at an earlier build
        if re.fullmatch(r'running-[0-9a-f]{16}\.exe', n):
            try: os.remove(os.path.join(work, n))
            except OSError: pass
    try:
        if os.path.exists(exe): os.remove(exe)
    except PermissionError:                           # it is running: Windows lets it be renamed
        os.rename(exe, os.path.join(work, 'running-%s.exe' % os.urandom(8).hex()))
    for old in [stem + e for e in ('.mir', '.verdict', '.theorem', '.rtb')]:
        if os.path.exists(old): os.remove(old)
    for old in os.listdir(work):                      # units of an earlier, larger program
        if re.fullmatch(r'(u_\d+|data)\.(c|obj)', old): os.remove(os.path.join(work, old))

    before = digest(sources(crate, root, work))
    if o['mode'] == 'proved':
        threads = o.get('threads') or winenv.plan().prove_threads
        more = prove.extra(crate, slashes) if crate else []
        for s in prove.STEPS:
            options = [] if s == 'bodies' else o['axioms'] + (o['level'] if s == 'verdict' else [])
            shutil.rmtree('%s.%s.cache' % (stem, s), ignore_errors=True)
            r = launch.run([compiler] + prove.arguments(home, s, name, slashes(root), slashes(stem), more, options, threads), cwd=cwd)
            if r.returncode: return r.returncode
        if not os.path.exists(stem + '.verdict') or not os.path.getsize(stem + '.verdict'):
            die('the verdict step wrote no executable')

    words, bodies = prove.mir_words(home, name, slashes(root), slashes(stem) + '.mir'), []
    flags, below = words[1:3] + prove.pairs(words, '--interface', '--codegen-interface'), []
    for dep, lib in deps:
        at = os.path.join(work, dep)
        for step, ending, more in (('interface', 'rti', []), ('codegen-interface', 'rtc', []), ('bodies', 'rtb', ['--export-output', slashes(at) + '.rtg'])):
            r = launch.run([compiler, step, '--crate-name', dep, '--output', '%s.%s' % (slashes(at), ending)] + more + flags + below + [slashes(lib)], cwd=cwd)
            if r.returncode: return r.returncode
        below += ['--interface', slashes(at) + '.rti', '--codegen-interface', slashes(at) + '.rtc']
        bodies.append(at + '.rtb')
    r = launch.run([compiler] + words[:-1] + below + words[-1:], cwd=cwd)
    if r.returncode: return r.returncode
    # the .exe has to be of the text that was proved, also if an editor saved the file meanwhile
    if digest(sources(crate, root, work)) != before: die('the source changed while it was compiled; nothing was built')
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), '--tune=' + o['tune'], name, stem + '.mir', work] + bodies,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING='utf-8:backslashreplace'))
    if r.returncode or not os.path.exists(exe):
        sys.stderr.write(r.stdout.decode('utf-8', 'replace')); die('no .exe')
    if o.get('output'): shutil.copyfile(exe, o['output'])
    if not o['run']:
        print(exe); return 0
    sys.stdout.flush()
    return run_it([exe] + args, lock)

if __name__ == '__main__':
    sys.exit(main())
