#!/usr/bin/env python3
"""libmir.py - the `mir` step on the seven crates of the standard library, which prove.py's
interpreter runs read. The same relative arguments on Linux and on Windows.
usage: libmir.py COMPILER TREE OUT      (TREE as for stage1/selflower.py; OUT gets NAME.mir)
Exit = number of failed crates."""
import sys, os, subprocess
ORDER = ['core', 'os', 'access', 'global', 'alloc', 'heap', 'std']      # each after what it uses

def main():
    compiler, tree, out = (os.path.abspath(a) for a in sys.argv[1:4])
    os.makedirs(out, exist_ok=True)
    bad = 0
    for i, c in enumerate(ORDER):
        words = ['mir', '--library-crates', ','.join(ORDER), '--crate-name', c, '--output', os.path.join(out, c + '.mir').replace(os.sep, '/')]
        for d in ORDER[:i]:
            words += ['--interface', 'lib/%s.rti' % d, '--codegen-interface', 'lib/%s.rtc' % d]
        r = subprocess.run([compiler] + words + ['library/%s/src/lib.rt' % c], cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print('%s exit=%d %s' % (c, r.returncode, r.stdout[-400:].decode('utf-8', 'replace')), flush=True)
        bad += r.returncode != 0
    sys.exit(bad)

if __name__ == '__main__':
    main()
