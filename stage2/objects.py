#!/usr/bin/env python3
"""objects.py - the code generation steps on the compiler's own crates: `object` for each crate below
compiler/cli/rattle and `imports`, then `link` of the bootstrap compiler, which has no foreign code.
The same script with the same relative arguments runs on Linux (the reference) and on Windows, so
that the files of the two runs can be compared byte for byte (same.py).

usage: objects.py COMPILER TREE BODIES OUT [--jobs N] [--only CRATE]... [-- OPTION...]
  TREE    as for stage1/selflower.py, and lib/ also holds std's .rtb
  BODIES  a finished output folder of selflower.py, below TREE's parent
  OUT     a new or empty folder, at the same place relative to TREE in both runs
  OPTION  goes to each `object` step, such as -O3 or --baseline
Exit = number of failed steps."""
import sys, os, re, subprocess, time, threading
from concurrent.futures import ThreadPoolExecutor

LIBRARY = 'core,os,access,heap,global,alloc,std'
NOTE = b'no theorem covers it'          # what `object` says of every file that it writes

def name(c):
    return re.split('[/:]', c)[-1]

def main():
    av, options, jobs, only = sys.argv[1:], [], 6, []
    if '--' in av:
        i = av.index('--'); options, av = av[i + 1:], av[:i]
    while '--jobs' in av:
        i = av.index('--jobs'); jobs = int(av[i + 1]); del av[i:i + 2]
    while '--only' in av:
        i = av.index('--only'); only.append(av[i + 1]); del av[i:i + 2]
    if len(av) != 4:
        raise SystemExit(__doc__)
    compiler, tree, bodies, out = (os.path.abspath(a) for a in av)
    os.makedirs(out, exist_ok=True)
    if os.listdir(out):
        raise SystemExit('objects: %s is not empty, and an old file could pass for a new one' % out)
    rel, src = (os.path.relpath(p, tree).replace(os.sep, '/') for p in (out, bodies))

    def deps(c):       # as dependencies() in upstream's bootstrap/steps.sh
        with open(os.path.join(tree, c.split(':')[0], 'BUILD.bazel'), encoding='utf-8') as f:
            found = re.findall(r'^ *(?:deps = \[)?"//([^"]*)', f.read(), re.M)
        return ([] if c == 'library/core' else ['library/core']) + found

    def below(c):      # each crate after its dependencies, c last
        order, seen = [], set()
        def visit(c):
            seen.add(c)
            for d in deps(c):
                if d not in seen:
                    visit(d)
            order.append(c)
        visit(c)
        return order

    def body(c):
        if name(c) == 'bootstrap':      # selflower.py lowers what is below rattle, and this isn't
            return rel + '/bootstrap.bodies'
        return 'lib/%s.rtb' % name(c) if c.startswith('library/') else '%s/%s.bodies' % (src, name(c))

    rows, lock, t0 = [], threading.Lock(), time.time()

    def step(n, s, words, output):
        t = time.time()
        r = subprocess.run([compiler, s, '--library-crates', LIBRARY, '--crate-name', n, '--output', output] + words,
                           cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        said = b'\n'.join(l for l in r.stdout.splitlines() if NOTE not in l)
        with lock:
            rows.append((n, s, r.returncode, int(1000 * (time.time() - t))))
            if r.returncode or said:
                print('%s %s %s exit=%d %s' % ('FAIL' if r.returncode else 'note', n, s, r.returncode, said[-600:].decode('utf-8', 'replace')), flush=True)
            if len(rows) % 50 == 0:
                print('objects: %d steps, %.0f s' % (len(rows), time.time() - t0), flush=True)

    whole = [c for c in below('compiler/cli/rattle') if not only or name(c) in only]
    boot = below('compiler/cli/bootstrap')
    todo = whole + ([] if only else [boot[-1]])
    if not only:
        words = []
        for c in ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']:
            words += ['--interface', 'lib/%s.rti' % c, '--codegen-interface', 'lib/%s.rtc' % c]
        for d in deps(boot[-1]):
            if not d.startswith('library/'):
                words += ['--interface', '%s/%s.interface' % (src, name(d)), '--codegen-interface', '%s/%s.codegen-interface' % (src, name(d))]
        step('bootstrap', 'bodies', words + ['compiler/cli/bootstrap/src/main.rt'], rel + '/bootstrap.bodies')

    def one(c):
        b = [body(d) for d in below(c)]
        if '--baseline' in options:     # it takes the crate's root module and interfaces, and no bodies
            raise SystemExit('objects: use selflower.py for --baseline')
        step(name(c), 'object', options + [b[-1]] + b[:-1], '%s/%s.object' % (rel, name(c)))
    # the largest first, so that none of them is left to run alone at the end
    size = lambda c: os.path.getsize(os.path.join(tree, body(c)))
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, sorted(todo, key=size, reverse=True)))
    if not only:
        obj = lambda cs: ['%s/%s.object' % (rel, name(c)) for c in cs]
        step('rattle', 'imports', obj(whole), rel + '/rattle.imports')
        step('bootstrap', 'link', ['--unproved'] + obj(boot), rel + '/bootstrap.link')
    with open(os.path.join(out, 'result.tsv'), 'w', newline='\n') as f:
        f.writelines('%s\t%s\t%d\t%d\n' % r for r in sorted(rows))
    bad = sum(1 for r in rows if r[2])
    print('objects: steps=%d failed=%d secs=%.0f' % (len(rows), bad, time.time() - t0), flush=True)
    sys.exit(min(bad, 250))

if __name__ == '__main__':
    main()
