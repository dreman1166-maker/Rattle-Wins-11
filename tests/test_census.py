#!/usr/bin/env python3
"""test_census.py MIR LIBDIR - check mir2c's --census mode on tests/census/no_body.rt.

Normal mode must still stop at the first refusal (exit 3, "mir2c: unsupported:"). --census MIR
LIBDIR REPORT must exit 0 and write a JSON report listing every refused function, so both calls of
a function with no body (ext_first, ext_second) appear, each with its message and pull chain.
(Until M4A/M4B the two cases were an f64 add and a u128 add; both are lowered now.)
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
        for f, caller in (('ext_first', 'first_case'), ('ext_second', 'second_case')):
            e = [e for e in refused if e.get('function', '').endswith('::' + f)]
            if len(e) != 1:
                fails.append('census: %s refused %d times' % (f, len(e)))
            elif [c.rsplit('::', 1)[-1] for c in e[0].get('chain') or []] != [caller, 'main']:
                fails.append('census: %s chain %r' % (f, e[0].get('chain')))
        if len(re.findall(r'no body', msgs)) != len(refused) or len(refused) != 2:
            fails.append('census: expected exactly the two no-body refusals, got %d' % len(refused))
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
