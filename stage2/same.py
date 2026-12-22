#!/usr/bin/env python3
"""same.py - do two folders hold the same files, byte for byte?
usage: same.py REFERENCE OUT --files N [--skip NAME]...
N is how many files there have to be, so that an empty or a partial run cannot pass. result.tsv
(times) is never compared. Exit 0 only if both folders hold the same N names, none of the files is
empty, and each pair is identical."""
import sys, os, hashlib

def files(d, skip):
    out = {}
    for base, _, names in os.walk(d):
        for n in names:
            p = os.path.join(base, n)
            r = os.path.relpath(p, d).replace(os.sep, '/')
            if r != 'result.tsv' and r not in skip:
                out[r] = p
    return out

def main():
    av, want, skip = sys.argv[1:], None, set()
    while '--files' in av:
        i = av.index('--files'); want = int(av[i + 1]); del av[i:i + 2]
    while '--skip' in av:
        i = av.index('--skip'); skip.add(av[i + 1]); del av[i:i + 2]
    if len(av) != 2 or want is None:
        raise SystemExit(__doc__)
    a, b = (files(d, skip) for d in av)
    bad = ['only in %s: %s' % (av[0] if f in a else av[1], f) for f in sorted(set(a) ^ set(b))]
    if len(a) != want:
        bad.append('the reference has %d files, not %d' % (len(a), want))
    same = size = 0
    total = hashlib.sha256()
    for f in sorted(set(a) & set(b)):
        with open(a[f], 'rb') as x, open(b[f], 'rb') as y:
            p, q = x.read(), y.read()
        if not p:
            bad.append('empty: ' + f)
        elif p == q:
            same += 1
            size += len(p)
            total.update(hashlib.sha256(p).digest())
        else:
            at = next((i for i in range(0, min(len(p), len(q)), 4096) if p[i:i + 4096] != q[i:i + 4096]), 0)
            at = next((i for i in range(at, min(len(p), len(q))) if p[i] != q[i]), min(len(p), len(q)))
            bad.append('differs: %s (%d and %d bytes, first at %d)' % (f, len(p), len(q), at))
    for m in bad[:40]:
        print(m)
    print('same: identical=%d of %d bytes=%d problems=%d digest=%s' % (same, want, size, len(bad), total.hexdigest()[:16]))
    sys.exit(1 if bad else 0)

if __name__ == '__main__':
    main()
