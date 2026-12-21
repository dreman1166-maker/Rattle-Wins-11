#!/usr/bin/env python3
"""linux_ref.py - differential reference: run tests/<suite>/*.rt on the Linux WSL toolchain
(`rattle-run --unproved`, the upstream x86-64 Linux backend) and compare exit code and stdout with
<name>.expect.json, the file tests/run-tests.ps1 checks the native Windows MSVC build against.
Together the two give Linux == expect == Windows.

Run inside WSL:  python3 tests/linux_ref.py SUITE [FILTER] [--write]
  --write  (re)write <name>.expect.json from the Linux run instead of comparing.
An expect file may carry "args" (argv[1..], passed to the Linux program after --); the Windows
runner then passes its "cmdline" (the same arguments as one raw Win32 command line).
Exit status: the number of mismatches.
"""
import fnmatch, json, os, subprocess, sys

def run(rt, args):
    p = subprocess.run([os.path.expanduser('~/.rattle/bin/rattle-run'), '--unproved', rt, '--'] + args,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=os.path.expanduser('~'))
    return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8', 'replace')

def main():
    argv = [a for a in sys.argv[1:] if a != '--write']
    write = '--write' in sys.argv[1:]
    suite = argv[0] if argv else 'm4'
    pat = argv[1] if len(argv) > 1 else '*'
    here = os.path.dirname(os.path.abspath(__file__))
    d = os.path.join(here, suite)
    bad = 0
    for f in sorted(os.listdir(d)):
        if not f.endswith('.rt') or not fnmatch.fnmatch(f[:-3], pat):
            continue
        name = f[:-3]
        ej = os.path.join(d, name + '.expect.json')
        exp = json.load(open(ej, encoding='utf-8')) if os.path.exists(ej) else {}
        code, out, err = run(os.path.join(d, f), exp.get('args', []))
        if write:
            new = dict(exp)
            new['exit'], new['stdout'] = code, out
            keys = ['exit', 'stdout'] + [k for k in exp if k not in ('exit', 'stdout')]
            with open(ej, 'w', encoding='utf-8', newline='\n') as fh:
                fh.write(json.dumps({k: new[k] for k in keys}, separators=(',', ':')) + '\n')
            print('%-24s wrote exit=%d stdout=%s' % (name, code, json.dumps(out)[:80]))
            continue
        ok = code == exp.get('exit') and out == exp.get('stdout')
        if not ok:
            bad += 1
        print('%-24s %s exit=%d want=%s%s' % (name, 'PASS' if ok else 'FAIL', code, exp.get('exit'),
                                            '' if ok else ' stdout=%s err=%s' % (json.dumps(out)[:200], err[-300:])))
    print('linux-ref suite=%s mismatches=%d' % (suite, bad))
    sys.exit(bad)

if __name__ == '__main__':
    main()
