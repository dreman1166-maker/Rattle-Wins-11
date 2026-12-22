#!/usr/bin/env python3
"""test_args_file.py - RATTLE_WIN_ARGS, the file of further arguments (runtime/rattle_win_rt.h): the
program m4/env_inputs has to say the same with its arguments on the command line, in the file, and in
both; an argument may be longer than a whole command line; the program does not see the variable; and
a file that cannot be used is an error, never a shorter list.
usage: test_args_file.py [env_inputs.exe ...]     (default: the two that run-tests.ps1 and run_fast.py built)"""
import sys, os, json, subprocess, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = os.path.join(ROOT, 'out', 'tests')
want = json.load(open(os.path.join(ROOT, 'tests', 'm4', 'env_inputs.expect.json'), encoding='utf-8'))
bad = ran = 0

def check(exe, what, line, content, code, out):
    global bad, ran
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'args \u00fc')
        if content is not None:
            with open(path, 'wb') as f:
                f.write(content)
        r = subprocess.run([exe] + line, env=dict(os.environ, RATTLE_WIN_ARGS=path), capture_output=True, timeout=120)
    got = r.stdout.decode('utf-8', 'replace').replace('\r\n', '\n')
    ran += 1
    if r.returncode != code or not out(got):
        bad += 1
        print('FAIL %s: %s: exit=%d want=%d stdout=%r stderr=%r' % (exe, what, r.returncode, code, got[:300], r.stderr[:300]))

args = want['args']
packed = lambda words: b''.join(w.encode('utf-8') + b'\n' for w in words)
for exe in sys.argv[1:] or [os.path.join(T, 'm4', 'env_inputs.exe'), os.path.join(T, 'fast', 'm4', 'env_inputs', 'env_inputs.exe')]:
    same = lambda got: got == want['stdout']
    # the program itself checks that each variable it lists can be read back
    check(exe, 'all in the file', [], packed(args), want['exit'], same)
    check(exe, 'half in the file', args[:7], packed(args[7:]), want['exit'], same)
    check(exe, 'none in the file', args, b'', want['exit'], same)
    long = ['x' * 100000] + ['y%d' % i for i in range(20000)]
    check(exe, 'a long list', ['a'], packed(long), 1,
          lambda got: got.startswith('argc 20003\narg 1 [a]\narg 2 [%s]\narg 3 [y0]\n' % long[0]) and '\narg 20002 [y19999]\nvars ' in got)
    nothing = lambda got: got == ''
    check(exe, 'no file', args, None, 104, nothing)
    check(exe, 'no line feed at the end', args[:7], packed(args[7:])[:-1], 104, nothing)
    check(exe, 'a NUL', args[:7], packed(args[7:]) + b'a\0b\n', 104, nothing)
    vars_ = subprocess.run([exe] + args, capture_output=True).stdout
    if want['stdout'].encode() != vars_.replace(b'\r\n', b'\n'):
        bad += 1; print('FAIL %s: without the variable' % exe)
print('args_file: checks=%d fail=%d' % (ran, bad))
sys.exit(bad != 0 or not ran)
