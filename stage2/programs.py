#!/usr/bin/env python3
"""programs.py - do proved programs behave the same as native Windows programs? For each program of a
prove.py run that got a verdict: the Linux executable that the verdict step wrote, which the theorem
is about, against an .exe made from the same program's MIR by stage1/build.py.

usage, on Linux:    programs.py run PROVED CASES RUNS.json
       on Windows:  programs.py compare PROVED CASES RUNS.json WORK [--jobs N] [--only CASE]...
  PROVED  an output folder of prove.py; CASES  its HOME/cases
Each program gets the arguments and variables of its BUILD.bazel, an empty standard input and an empty
current folder. Exit status and standard output are compared. A program that ends by a signal or that
takes 20 s is recorded as that. Exit = number of programs that differ or don't build."""
import sys, os, re, ast, json, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def attribute(cases, c, key, default):
    build = os.path.join(cases, c, 'BUILD.bazel')
    if not os.path.exists(build):
        return default
    with open(build, encoding='utf-8') as f:
        call = [n for n in ast.walk(ast.parse(f.read())) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'program_test']
    for k in (call[0].keywords if call else []):
        if k.arg == key:
            return ast.literal_eval(k.value)
    return default

def execute(exe, cases, c):
    args, env = attribute(cases, c, 'arguments', []), dict(os.environ, **attribute(cases, c, 'variables', {}))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as cwd:
        try:
            r = subprocess.run([exe] + args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        except subprocess.TimeoutExpired:
            return {'exit': 'timeout', 'stdout': ''}
    return {'exit': r.returncode, 'stdout': r.stdout.decode('latin-1')}

def verdicts(proved, only=()):
    return [c for c in sorted(os.listdir(proved)) if os.path.exists(os.path.join(proved, c, 'it.verdict')) and (not only or c in only)]

def main():
    av, jobs, only = sys.argv[1:], 4, []
    while '--jobs' in av:
        i = av.index('--jobs'); jobs = int(av[i + 1]); del av[i:i + 2]
    while '--only' in av:
        i = av.index('--only'); only.append(av[i + 1]); del av[i:i + 2]
    if av[:1] == ['run'] and len(av) == 4:
        proved, cases = (os.path.abspath(a) for a in av[1:3])
        got = {}
        for c in verdicts(proved):
            got[c] = execute(os.path.join(proved, c, 'it.verdict'), cases, c)
            want = attribute(cases, c, 'status', 0)
            print('%-44s exit=%s%s' % (c, got[c]['exit'], '' if got[c]['exit'] == want or c == 'examples_width' else '   (upstream wants %s)' % want), flush=True)
        with open(av[3], 'w', newline='\n') as f:
            json.dump(got, f, indent=1, sort_keys=True)
        print('programs: ran %d' % len(got))
        return 0
    if av[:1] != ['compare'] or len(av) != 5:
        raise SystemExit(__doc__)
    proved, cases, work = (os.path.abspath(a) for a in (av[1], av[2], av[4]))
    with open(av[3]) as f:
        want = json.load(f)

    def one(c):
        d = os.path.join(work, c)
        exe = os.path.join(d, 'it.exe')
        if os.path.exists(exe):
            os.remove(exe)
        b = subprocess.run([sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), '--jobs', '1', 'it', os.path.join(proved, c, 'it.mir'), d],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if b.returncode or not os.path.exists(exe):
            said = b.stdout.decode('utf-8', 'replace')
            return c, 'not built: ' + ' | '.join([l for l in said.splitlines() if 'refused ' in l or 'rror' in l][:3])[:400]
        got = execute(exe, cases, c)
        return c, None if got == want[c] else 'got %r, not %r' % (got, want[c])
    todo = verdicts(proved, only)
    if not only and sorted(want) != todo:
        raise SystemExit('programs: the two runs have different programs')
    with ThreadPoolExecutor(jobs) as ex:
        res = list(ex.map(one, todo))
    bad = [r for r in res if r[1]]
    for r in bad:
        print('FAIL %s: %s' % r)
    print('programs: same=%d of %d' % (len(res) - len(bad), len(res)))
    return len(bad)

if __name__ == '__main__':
    sys.exit(main())
