#!/usr/bin/env python3
"""test_census.py MIR LIBDIR - check mir2c's --census mode on tests/census/float_and_u128.rt.

Normal mode must still stop at the first refusal (exit 3, "mir2c: unsupported:"). --census MIR
LIBDIR REPORT must exit 0 and write a JSON report listing every refused function, so both the
float case and the 128-bit case appear, each with its function name and pull chain.
Exit 0 = all checks hold."""
import sys, os, json, re, subprocess, tempfile

here = os.path.dirname(os.path.abspath(__file__))
MIR2C = os.path.join(here, '..', 'tools', 'mir2c.py')

def main():
    mir, libdir = sys.argv[1], sys.argv[2]
    fails = []
    tmp = tempfile.mkdtemp(prefix='census-')
    # 1. normal mode is unchanged: fail fast
    r = subprocess.run([sys.executable, MIR2C, mir, libdir, os.path.join(tmp, 'out.c')],
                       capture_output=True, text=True)
    if r.returncode != 3 or 'mir2c: unsupported:' not in r.stderr:
        fails.append('normal mode: exit %d, stderr %r' % (r.returncode, r.stderr[:200]))
    # 2. census mode keeps going and reports every refusal
    report = os.path.join(tmp, 'census.json')
    r = subprocess.run([sys.executable, MIR2C, '--census', mir, libdir, report],
                       capture_output=True, text=True)
    if r.returncode != 0:
        fails.append('census mode: exit %d, stderr %r' % (r.returncode, r.stderr[:300]))
    elif not os.path.exists(report):
        fails.append('census mode: no report written')
    else:
        rep = json.load(open(report))
        refused = rep.get('refused', [])
        funcs = {e.get('function', '') for e in refused}
        msgs = ' | '.join(e.get('message', '') for e in refused)
        print('refused:', len(refused), 'functions:', sorted(funcs))
        print('messages:', msgs)
        if not any(f.endswith('float_case') or f.endswith('::vf') for f in funcs):
            fails.append('census: no float function refused')
        if not any(f.endswith('wide_case') or f.endswith('::vw') for f in funcs):
            fails.append('census: no 128-bit function refused')
        if not re.search(r'Float', msgs):
            fails.append('census: no float message')
        if not re.search(r'Int\(4\)|128|wide', msgs):
            fails.append('census: no 128-bit message')
        if not all(isinstance(e.get('chain'), list) for e in refused):
            fails.append('census: an entry has no pull chain')
        if not isinstance(rep.get('functions_lowered'), int):
            fails.append('census: no functions_lowered count')
    for f in fails:
        print('FAIL', f)
    print('PASS' if not fails else 'FAIL')
    sys.exit(0 if not fails else 1)

if __name__ == '__main__':
    main()
