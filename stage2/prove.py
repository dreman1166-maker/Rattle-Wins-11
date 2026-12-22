#!/usr/bin/env python3
"""prove.py - the proving steps on a set of programs. The same script with the same relative arguments
runs on Linux (the reference) and on Windows, so that the files of the two runs can be compared byte
for byte (same.py).

usage: prove.py COMPILER HOME OUT [--jobs N] [--threads N] [--only CASE]...
  HOME  a folder with toolchain/ (as in ~/.rattle, symlinks followed) and cases/NAME/, each a crate
        with src/main.rt and maybe specs/, lemmas/, proofs/, and a BUILD.bazel that names it
  OUT   a new or empty folder in HOME, of the same name in both runs
Each program goes through what upstream's rattle-run --proved does (toolchain/steps/*.args):
  bodies, theorem, verdict
and then through what upstream's Bazel rules add for a crate that others use, and for a proved program:
  contracts   its contracts alone
  untyped     `theorem` over those contracts
  typing      that theorem's types
  proved-mir  `verdict --mir`: the MIR that the verdict is about
  mir         its MIR without a proof
  interpret   that and HOME/mir/*.mir, the library's, in the interpreter, with no input
OUT/NAME gets the steps' files, and STEP.said for each step that ran: its exit code and all that it
printed. A step that fails ends its chain, and is a result like any other: the two runs have to agree
about that too. Exit 0 once every program has run; what each came to is printed."""
import sys, os, re, subprocess, time, threading, shutil
import launch
from concurrent.futures import ThreadPoolExecutor

def tuned(field, otherwise):
    """A number from the tuner's plan (tools/winenv.py) for this PC now; a fixed one on Linux."""
    if os.name != 'nt':
        return otherwise
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
    import winenv
    return getattr(winenv.plan(), field)

def under(d, prefix):
    found = []
    for base, _, names in os.walk(d):
        for n in names:
            if n.endswith('.antt'):
                p = os.path.join(base, n)
                found.append((prefix + os.path.relpath(p, d).replace(os.sep, '/'), p))
    return sorted(found)

def extra(crate, rel):
    """As add_files in rattle-run: the crate's specs, lemmas and proofs."""
    words = []
    def add(option, files):
        for n, p in files:
            words.extend([option, '%s=%s' % (n, rel(p))])
    add('--antt', under(os.path.join(crate, 'proofs'), ''))
    add('--spec', under(os.path.join(crate, 'specs'), ''))
    add('--spec', under(os.path.join(crate, 'lemmas'), 'Lemmas/'))
    one = os.path.join(crate, 'proofs', 'Impls.antt')
    if os.path.exists(one):
        add('--spec', [('../proofs/Impls.antt', one)])
    add('--spec', under(os.path.join(crate, 'proofs', 'Impls'), '../proofs/Impls/'))
    return words

def arguments(home, step, name, root, stem, more, options=(), threads=None):
    with open(os.path.join(home, 'toolchain', 'steps', step + '.args'), encoding='utf-8') as f:
        lines = f.read().splitlines()
    words = []
    for i, line in enumerate(lines):
        if line == '@EXTRA@':
            words += more
            continue
        if i and lines[i - 1] == '--threads' and threads and step != 'bodies':
            line = str(threads)
        words.append(line.replace('@NAME@', name).replace('@OUT@', stem).replace('@ROOT@', root))
        if len(words) == 1:
            words += options
    return words

STEPS = ('bodies', 'theorem', 'verdict')

def crate_name(crate, case):
    """What its BUILD.bazel calls it: its proofs name it so. Else the folder's name."""
    build = os.path.join(crate, 'BUILD.bazel')
    if os.path.exists(build):
        with open(build, encoding='utf-8') as f:
            found = re.search(r'^ *name = "([A-Za-z0-9_]+)"', f.read(), re.M)
        if found:
            return found.group(1)
    return case

def mir_words(home, name, root, output):
    with open(os.path.join(home, 'toolchain', 'steps', 'layout'), encoding='utf-8') as f:
        layout = dict(l.split('=', 1) for l in f.read().splitlines() if '=' in l)
    words = ['mir', '--library-crates', layout['LIBRARY'], '--crate-name', name, '--output', output]
    for d in layout['DEPS'].split(','):
        at = '%s/library/%s/%s' % (layout['BIN'], d, d)
        words += ['--interface', at + '.rti', '--codegen-interface', at + '.rtc']
    return words + [root]

def pairs(words, *options):
    """The given options of a step's words, each with its value."""
    return [w for i, o in enumerate(words) if o in options for w in (o, words[i + 1])]

def after(home, name, root, stem, more, threads):
    """The other steps, in two chains: (step, its words)."""
    theorem = arguments(home, 'theorem', name, root, stem, [], threads=threads)
    logic = pairs(theorem, '--threads', '--logic-hashes', '--logic', '--checked-logic')
    below = pairs(theorem, '--contracts')
    crate = pairs(theorem, '--interface') + below
    impls = [w for i, o in enumerate(more) if o == '--spec' for w in ('--antt', more[i + 1])]
    proofs = [w for i, o in enumerate(more) if o == '--antt' for w in (o, more[i + 1])]
    with open(os.path.join(home, 'toolchain', 'steps', 'layout'), encoding='utf-8') as f:
        library = re.search('^LIBRARY=(.*)', f.read(), re.M).group(1)
    own = ['--crate-name', name]
    out = lambda ending: ['--output', '%s.%s' % (stem, ending)]
    verdict = arguments(home, 'verdict', name, root, stem, more, threads=threads)
    verdict[verdict.index('--output') + 1] = stem + '.proved.mir'
    return [
        [('contracts', ['contracts'] + own + ['--library-crates', library] + out('contracts') + logic + crate + impls + [root]),
         ('untyped', ['theorem'] + own + out('untyped') + logic + crate + ['--contracts', stem + '.contracts'] + proofs + [root]),
         ('typing', ['typing'] + own + out('typing') + logic + below + ['--contracts', stem + '.contracts', stem + '.untyped'])],
        [('proved-mir', [verdict[0], '--mir'] + verdict[1:])],
        [('mir', mir_words(home, name, root, stem + '.mir')),
         ('interpret', ['interpret'] + own + out('outcome') + ['../../mir/%s.mir' % c for c in library.split(',')] + [stem + '.mir'])]]

def main():
    av, jobs, threads, only = sys.argv[1:], 0, 4, []
    while '--jobs' in av:
        i = av.index('--jobs'); jobs = int(av[i + 1]); del av[i:i + 2]
    while '--threads' in av:
        i = av.index('--threads'); threads = int(av[i + 1]); del av[i:i + 2]
    while '--only' in av:
        i = av.index('--only'); only.append(av[i + 1]); del av[i:i + 2]
    if len(av) != 3:
        raise SystemExit(__doc__)
    jobs = jobs or tuned('prove_jobs', 3)
    compiler, home, out = (os.path.abspath(a) for a in av)
    cwd = os.path.join(home, 'toolchain', 'root')
    os.makedirs(out, exist_ok=True)
    if os.listdir(out):
        raise SystemExit('prove: %s is not empty, and an old file could pass for a new one' % out)
    rel = lambda p: os.path.relpath(p, cwd).replace(os.sep, '/')
    cases = [c for c in sorted(os.listdir(os.path.join(home, 'cases'))) if not only or c in only]
    if not cases:
        raise SystemExit('prove: no cases')
    rows, lock, t0 = [], threading.Lock(), time.time()

    def case(c):
        crate, folder = os.path.join(home, 'cases', c), os.path.join(out, c)
        os.makedirs(folder)
        root = os.path.join(crate, 'src', 'main.rt')
        if not os.path.exists(root):
            root = os.path.join(crate, 'main.rt')
        stem, t = rel(os.path.join(folder, 'it')), time.time()
        name, more = crate_name(crate, c), extra(crate, rel)

        def chain(steps):
            """The step that failed, or None."""
            for s, words in steps:
                try:
                    r = launch.run([compiler] + words, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, timeout=600)
                    code, said = r.returncode, r.stdout
                except subprocess.TimeoutExpired:
                    code, said = -1, b'timeout'
                with open(os.path.join(folder, s + '.said'), 'wb') as f:
                    f.write(b'exit %d\n' % code + said)
                for d in os.listdir(folder):
                    if d.endswith('.cache'):
                        shutil.rmtree(os.path.join(folder, d), ignore_errors=True)
                if code:
                    return s
        came = chain([(s, arguments(home, s, name, rel(root), stem, more, threads=threads)) for s in STEPS])
        shared, proved, plain = after(home, name, rel(root), stem, more, threads)
        came = [came, chain(shared), chain(proved) if not came else 'no verdict', chain(plain)]
        came = ('verdict' if not came[0] else 'refused by ' + came[0]) + ''.join(', not ' + x for x in came[1:] if x and x != 'no verdict')
        with lock:
            rows.append((c, came, time.time() - t))
            print('%-44s %-40s %5.0f s' % rows[-1], flush=True)
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(case, cases))
    with open(os.path.join(out, 'result.tsv'), 'w', newline='\n') as f:
        f.writelines('%s\t%s\t%.0f\n' % r for r in sorted(rows))
    print('prove: programs=%d verdicts=%d secs=%.0f' % (len(rows), sum(r[1].startswith('verdict') for r in rows), time.time() - t0))

if __name__ == '__main__':
    main()
