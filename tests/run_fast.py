#!/usr/bin/env python3
"""run_fast.py - the m2, m3 and m4 programs through the Stage-1 backend (tools/cgen.py, split units,
/MT) instead of mir2c.py: same expected exit code and stdout. Uses the MIR that run_native.py left in
out/tests/native, or that of the Linux compiler in mir/ if it is there.
usage: run_fast.py [--tune=native | --portable] [suite/name ...]      Exit = number of failed programs."""
import sys, os, json, subprocess, glob
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import winenv
MODE = next(filter(None, map(winenv.tune_option, sys.argv[1:])), 'native')
sys.argv = [a for a in sys.argv if not winenv.tune_option(a)]

def one(exp):
    suite, name = os.path.basename(os.path.dirname(exp)), os.path.basename(exp)[:-len('.expect.json')]
    out = os.path.join(ROOT, 'out', 'tests', 'fast' if MODE == 'native' else 'fast-portable', suite, name)
    os.makedirs(out, exist_ok=True)
    mir = os.path.join(ROOT, 'mir', name + '.mir')
    if not os.path.exists(mir):
        mir = os.path.join(ROOT, 'out', 'tests', 'native', suite, name, name + '.mir')
    if not os.path.exists(mir):
        return suite, name, 'no MIR (run tests/run_native.py first)'
    exe = os.path.join(out, name + '.exe')
    if os.path.exists(exe):
        os.remove(exe)
    b = subprocess.run([sys.executable, os.path.join(ROOT, 'stage1', 'build.py'), '--tune=' + MODE, '--jobs', '1', name, mir, out], capture_output=True, text=True)
    if b.returncode or not os.path.exists(exe):
        return suite, name, 'build: ' + (b.stdout + b.stderr)[-1500:]
    want = json.load(open(exp, encoding='utf-8'))
    # the file tests create nothing unless their directory ends in out/tests/<suite>; one each, so
    # that programs running at the same time do not see each other's files
    cwd = os.path.join(out, 'out', 'tests', suite)
    os.makedirs(cwd, exist_ok=True)
    cmd = '"%s" %s' % (exe, want['cmdline']) if 'cmdline' in want else [exe]
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        return suite, name, 'timeout'
    got = r.stdout.decode('utf-8', 'replace').replace('\r\n', '\n')
    if r.returncode != want['exit'] or got != want['stdout']:
        return suite, name, 'exit=%d want=%d stdout=%r want %r stderr=%r' % (r.returncode, want['exit'], got[:300], want['stdout'][:300], r.stderr[:300])
    return suite, name, None

def main():
    exps = sorted(e for s in ('m2', 'm3', 'm4') for e in glob.glob(os.path.join(ROOT, 'tests', s, '*.expect.json')))
    if sys.argv[1:]:
        exps = [e for e in exps if '%s/%s' % (os.path.basename(os.path.dirname(e)), os.path.basename(e)[:-12]) in sys.argv[1:]]
    with ThreadPoolExecutor(winenv.plan(400 << 20, ROOT).compile_jobs) as ex:
        res = list(ex.map(one, exps))
    bad = [r for r in res if r[2]]
    for s, n, m in bad:
        print('FAIL %s/%s: %s' % (s, n, m))
    print('suite=fast-' + MODE + ' pass=%d fail=%d' % (len(res) - len(bad), len(bad)))
    sys.exit(len(bad))

if __name__ == '__main__':
    main()
