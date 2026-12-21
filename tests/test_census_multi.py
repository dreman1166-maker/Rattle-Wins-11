#!/usr/bin/env python3
"""test_census_multi.py MIR LIBDIR - check mir2c's --census report on tests/census/multi_refusal.rt.

The census contract (census_main in tools/mir2c.py): every refused function is recorded once with
its message and pull chain; callees reached after a refusal point are not walked, so counts are a
lower bound; by_pattern groups messages with numbers and hex ids folded, with a count and a sample.
The refusals are calls of foreign declarations with no body (the pattern Stage-1 meets at antt's
facade; until M4A/M4B this fixture used f64 and u128 operations, which are lowered now).
Checks (all must hold):
  1. normal mode still fails fast: exit 3, one "mir2c: unsupported:" refusal, no C file written
  2. --census exits 0 with no fatal refusal and an integer functions_lowered > 0
  3. ext_a, ext_b, ext_shared and ext_f are each refused exactly once (ext_shared has two callers);
     no function is listed twice
  4. a_ext, b_ext, c_shared, d_shared, f_after, e_ok and main are not refused
  5. the no-body refusals, each with its own id, share one pattern whose count equals their number
  6. pattern counts sum to the number of refused entries, and each sample folds to its pattern
  7. every chain is a list; ext_a, ext_b and ext_f are pulled in by their caller and then main
Reported, not asserted (lower bound): whether ext_late, called by only_after, which f_after reaches
only after its own refusal point, appears. Exit 0 = all checks hold."""
import sys, os, json, re, subprocess, tempfile

here = os.path.dirname(os.path.abspath(__file__))
MIR2C = os.path.join(here, '..', 'tools', 'mir2c.py')
TOP = ['ext_a', 'ext_b', 'ext_shared', 'ext_f']
CALLER = {'ext_a': 'a_ext', 'ext_b': 'b_ext', 'ext_f': 'f_after'}
NOT_REFUSED = ['a_ext', 'b_ext', 'c_shared', 'd_shared', 'f_after', 'e_ok', 'main']

def fold(msg):
    return re.sub(r'0x[0-9a-f]+|\b\d+\b', '#', msg)       # the same folding census_main uses

def main():
    mir, libdir = sys.argv[1], sys.argv[2]
    fails = []
    tmp = tempfile.mkdtemp(prefix='census-multi-')
    # 1. normal mode is unchanged: fail fast at the first refusal, no C output
    cpath = os.path.join(tmp, 'out.c')
    r = subprocess.run([sys.executable, MIR2C, mir, libdir, cpath], capture_output=True, text=True)
    n_unsup = r.stderr.count('mir2c: unsupported:')
    print('normal: exit', r.returncode, 'unsupported lines', n_unsup, 'c written', os.path.exists(cpath))
    if r.returncode != 3 or n_unsup != 1:
        fails.append('normal mode: exit %d, %d refusals, stderr %r' % (r.returncode, n_unsup, r.stderr[:200]))
    if os.path.exists(cpath):
        fails.append('normal mode: C file written despite a refusal')
    # 2. census mode
    report = os.path.join(tmp, 'census.json')
    r = subprocess.run([sys.executable, MIR2C, '--census', mir, libdir, report], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(report):
        fails.append('census mode: exit %d, stderr %r' % (r.returncode, r.stderr[:300]))
        rep = {}
    else:
        rep = json.load(open(report))
    refused = rep.get('refused', [])
    groups = rep.get('by_pattern', [])
    names = [e.get('function', '') for e in refused]
    short = [n.rsplit('::', 1)[-1] for n in names]
    lowered = rep.get('functions_lowered')
    print('census: exit', r.returncode, 'fatal', rep.get('fatal'), 'functions_lowered', lowered,
          'refused', len(refused), 'patterns', len(groups))
    for e in refused:
        print('  R', e.get('function'), '|', e.get('message'), '| chain', ' <- '.join(e.get('chain') or []))
    for g in groups:
        print('  P', g.get('count'), '|', g.get('pattern'))
    if rep and rep.get('fatal') is not None:
        fails.append('census: fatal %r' % rep.get('fatal'))
    if not isinstance(lowered, int) or lowered <= 0:
        fails.append('census: functions_lowered %r' % (lowered,))
    # 3. exact membership of the known refusals, no duplicates
    for t in TOP:
        if short.count(t) != 1:
            fails.append('census: %s listed %d times' % (t, short.count(t)))
    if len(set(names)) != len(names):
        fails.append('census: duplicate function entries')
    # 4. supported functions are not refused
    for t in NOT_REFUSED:
        if t in short:
            fails.append('census: %s refused' % t)
    # 5. grouping with numbers folded
    body_pat = [g for g in groups if 'no body' in g.get('pattern', '')]
    n_body = sum(1 for e in refused if 'no body' in e.get('message', ''))
    if len(body_pat) != 1 or body_pat[0].get('count') != n_body or n_body < len(TOP) \
            or '#' not in body_pat[0].get('pattern', ''):
        fails.append('census: no-body pattern %r vs %d no-body messages' % ([g.get('count') for g in body_pat], n_body))
    # 6. group bookkeeping
    if sum(g.get('count', 0) for g in groups) != len(refused):
        fails.append('census: pattern counts do not sum to the refused count')
    for g in groups:
        if fold(g.get('sample', {}).get('message', '')) != g.get('pattern'):
            fails.append('census: sample does not fold to its pattern %r' % g.get('pattern'))
    # 7. chains
    if not all(isinstance(e.get('chain'), list) for e in refused):
        fails.append('census: an entry has no pull chain')
    for s, e in zip(short, refused):
        if s in CALLER and [c.rsplit('::', 1)[-1] for c in e.get('chain', [])] != [CALLER[s], 'main']:
            fails.append('census: %s chain %r' % (s, e.get('chain')))
    print('observed (lower bound, not asserted): ext_late', 'present' if 'ext_late' in short else 'absent')
    for f in fails:
        print('FAIL', f)
    print('PASS' if not fails else 'FAIL')
    sys.exit(0 if not fails else 1)

if __name__ == '__main__':
    main()
