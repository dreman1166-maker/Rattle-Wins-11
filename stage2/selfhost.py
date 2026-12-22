#!/usr/bin/env python3
"""selfhost.py - Stage-2: a native rattle.exe builds the next one, with nothing from Linux but upstream's
source tree and the library's files.

usage: selfhost.py [--jobs N] [--tune=native | --portable] COMPILER TREE LOW OUT ANTT.lib
  COMPILER  the native rattle.exe to start from
  TREE      as for stage1/selflower.py
  LOW       a new or empty folder beside TREE: COMPILER lowers its own 202 crates into it (stage1/compare.py)
  OUT       gets bootstrap.mir, and rattle/rattle.exe and bootstrap/bootstrap.exe, made by stage1/build.py
Then OUT's rattle.exe is a compiler that a compiler on Windows built. Exit 0 if every step ran."""
import sys, os, re, subprocess, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import winenv

def main():
    av, jobs, tune = sys.argv[1:], 0, 'native'
    for a in [a for a in av if a.startswith(('--tune=', '--portable'))]:
        tune = winenv.tune_option(a); av.remove(a)
    if '--jobs' in av:
        i = av.index('--jobs'); jobs = int(av[i + 1]); del av[i:i + 2]
    if len(av) != 5:
        raise SystemExit(__doc__)
    jobs = jobs or winenv.plan().lower_jobs
    compiler, tree, low, out, lib = (os.path.abspath(a) for a in av)
    t0 = time.time()
    def run(what, words, cwd=ROOT):
        r = subprocess.run(words, cwd=cwd)
        print('selfhost: %s exit=%d, %.0f s' % (what, r.returncode, time.time() - t0), flush=True)
        if r.returncode:
            sys.exit(1)
    py, rel = sys.executable, os.path.relpath(low, tree).replace(os.sep, '/')
    run('lower', [py, os.path.join('stage1', 'selflower.py'), compiler, tree, low, '--jobs', str(jobs)])

    # bootstrap is above none of the 202, so selflower.py leaves it out
    with open(os.path.join(tree, 'compiler', 'cli', 'bootstrap', 'BUILD.bazel'), encoding='utf-8') as f:
        deps = [d for d in re.findall(r'^ *(?:deps = \[)?"//([^"]*)', f.read(), re.M) if not d.startswith('library/')]
    words = ['mir', '--library-crates', 'core,os,access,heap,global,alloc,std', '--crate-name', 'bootstrap', '--output', os.path.relpath(out, tree).replace(os.sep, '/') + '/bootstrap.mir']
    for c in ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']:
        words += ['--interface', 'lib/%s.rti' % c, '--codegen-interface', 'lib/%s.rtc' % c]
    for n in (re.split('[/:]', d)[-1] for d in deps):
        words += ['--interface', '%s/%s.interface' % (rel, n), '--codegen-interface', '%s/%s.codegen-interface' % (rel, n)]
    os.makedirs(out, exist_ok=True)
    run('bootstrap.mir', [compiler] + words + ['compiler/cli/bootstrap/src/main.rt'], tree)

    # build.py's @ORDER names the crates; the file goes beside the bodies
    done, order = set(), []
    def visit(c):
        done.add(c)
        with open(os.path.join(tree, c.split(':')[0], 'BUILD.bazel'), encoding='utf-8') as f:
            found = re.findall(r'^ *(?:deps = \[)?"//([^"]*)', f.read(), re.M)
        for d in ([] if c == 'library/core' else ['library/core']) + found:
            if d not in done:
                visit(d)
        order.append(c)
    visit('compiler/cli/rattle')
    at = os.path.join(low, 'order.txt')
    with open(at, 'w', newline='\n') as f:
        f.write('\n'.join(order) + '\n')
    build = [py, os.path.join('stage1', 'build.py'), '--tune=' + tune]
    run('build rattle', build + ['--shims', os.path.join('bridge', 'antt-win', 'antt.shims'), '--link', lib, 'rattle',
                                 os.path.join(low, 'rattle.mir'), os.path.join(out, 'rattle'), '@' + at])
    run('build bootstrap', build + ['bootstrap', os.path.join(out, 'bootstrap.mir'), os.path.join(out, 'bootstrap'), '@' + at])
    os.remove(at)

if __name__ == '__main__':
    main()
