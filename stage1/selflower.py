#!/usr/bin/env python3
"""selflower.py - lower the Rattle compiler's own crates: for each crate below compiler/cli/rattle, in
dependency order, the steps interface, codegen-interface, bodies (with --export-output) and mir.
The same script with the same relative arguments runs on Linux (the reference) and on Windows, so
that the files of the two runs can be compared byte for byte (compare.py).

usage: selflower.py COMPILER TREE OUT [--jobs N] [--only CRATE]...
  TREE  holds compiler/, library/, build/compiler/ (the generated sources) and lib/ (std's .rti, .rtc)
  OUT   a new or empty folder, at the same place relative to TREE in both runs; it gets
        NAME.{interface,codegen-interface,bodies,rtg,mir} and result.tsv (crate, step, exit code, ms)
Exit = number of failed steps."""
import sys, os, re, subprocess, time, threading
from concurrent.futures import ThreadPoolExecutor

LIB = ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']

def tuned(field, otherwise):
    """A number from the tuner's plan (tools/winenv.py) for this PC now; a fixed one on Linux."""
    if os.name != 'nt':
        return otherwise
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
    import winenv
    return getattr(winenv.plan(), field)

def name(c):
    return re.split('[/:]', c)[-1]

def main():
    av, jobs, only = sys.argv[1:], 0, []
    while '--jobs' in av:
        i = av.index('--jobs'); jobs = int(av[i + 1]); del av[i:i + 2]
    while '--only' in av:
        i = av.index('--only'); only.append(av[i + 1]); del av[i:i + 2]
    if len(av) != 3:
        raise SystemExit(__doc__)
    jobs = jobs or tuned('lower_jobs', 8)
    compiler, tree, out = (os.path.abspath(a) for a in av)
    os.makedirs(out, exist_ok=True)
    if os.listdir(out) and not only:
        raise SystemExit('selflower: %s is not empty, and an old file could pass for a new one' % out)
    rel = os.path.relpath(out, tree).replace(os.sep, '/')

    def root(c):
        d = c.split(':')[0]
        for f in (d + '/src/lib.rt', d + '/src/main.rt', 'build/' + d + '/src/lib.rt'):
            if os.path.exists(os.path.join(tree, f)):
                return f
        raise SystemExit('selflower: no root module for ' + c)

    def deps(c):       # as dependencies() in upstream's bootstrap/steps.sh
        with open(os.path.join(tree, c.split(':')[0], 'BUILD.bazel'), encoding='utf-8') as f:
            found = re.findall(r'^ *(?:deps = \[)?"//([^"]*)', f.read(), re.M)
        return ([] if c == 'library/core' else ['library/core']) + found

    order, seen = [], set()
    def visit(c):
        seen.add(c)
        for d in deps(c):
            if d not in seen:
                visit(d)
        order.append(c)
    visit('compiler/cli/rattle')
    order = [c for c in order if not c.startswith('library/') and (not only or name(c) in only)]
    flags = ['--library-crates', 'core,os,access,heap,global,alloc,std']
    for c in LIB:
        if os.path.exists(os.path.join(tree, 'lib', c + '.rti')):
            flags += ['--interface', 'lib/%s.rti' % c, '--codegen-interface', 'lib/%s.rtc' % c]
    rows, lock, t0 = [], threading.Lock(), time.time()
    ready = {c: threading.Event() for c in order}

    def step(c, s, extra=()):
        n, dep = name(c), []
        for d in deps(c):
            if not d.startswith('library/'):
                dep += ['--interface', '%s/%s.interface' % (rel, name(d)),
                        '--codegen-interface', '%s/%s.codegen-interface' % (rel, name(d))]
        t = time.time()
        r = subprocess.run([compiler, s] + flags + ['--crate-name', n, '--output', '%s/%s.%s' % (rel, n, s)] + list(extra) + dep + [root(c)],
                           cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        with lock:
            rows.append((n, s, r.returncode, int(1000 * (time.time() - t))))
            if r.returncode or r.stdout:
                print('%s %s %s exit=%d %s' % ('FAIL' if r.returncode else 'note', n, s, r.returncode, r.stdout[-600:].decode('utf-8', 'replace')), flush=True)
            if len(rows) % 100 == 0:
                print('selflower: %d of %d steps, %.0f s' % (len(rows), 4 * len(order), time.time() - t0), flush=True)
        return r.returncode == 0

    def wait_for(c):
        for d in deps(c):
            if d in ready:
                ready[d].wait()

    def interfaces(c):
        try:
            wait_for(c)
            for s in ('interface', 'codegen-interface'):
                step(c, s)
        finally:
            ready[c].set()

    def rest(c, s):
        wait_for(c)
        step(c, s, ['--export-output', '%s/%s.rtg' % (rel, name(c))] if s == 'bodies' else ())

    # both queues are in dependency order, so a waiting job never keeps the one it waits for out
    with ThreadPoolExecutor(max(1, jobs // 2)) as a, ThreadPoolExecutor(max(1, jobs - jobs // 2)) as b:
        fs = [a.submit(interfaces, c) for c in order] + [b.submit(rest, c, s) for c in order for s in ('bodies', 'mir')]
        for f in fs:
            f.result()
    with open(os.path.join(out, 'result.tsv'), 'w', newline='\n') as f:
        f.writelines('%s\t%s\t%d\t%d\n' % r for r in sorted(rows))
    bad = sum(1 for r in rows if r[2])
    print('selflower: crates=%d steps=%d failed=%d secs=%.0f' % (len(order), len(rows), bad, time.time() - t0), flush=True)
    sys.exit(min(bad, 250))

if __name__ == '__main__':
    main()
