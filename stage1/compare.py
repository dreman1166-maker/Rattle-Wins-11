#!/usr/bin/env python3
"""compare.py - are the files of two selflower.py runs the same, byte for byte?
usage: compare.py REFERENCE OUT [--crates N]
Both folders must hold exactly the same names, none of them empty, five for each crate; N (202) is
how many crates there have to be. Exit 0 only if every file is identical."""
import sys, os, hashlib, collections

KINDS = ('interface', 'codegen-interface', 'bodies', 'rtg', 'mir')

def files(d):
    return {f for f in os.listdir(d) if f != 'result.tsv'}

def read(d, f):
    with open(os.path.join(d, f), 'rb') as h:
        return h.read()

def main():
    av, crates = sys.argv[1:], 202
    if '--crates' in av:
        i = av.index('--crates'); crates = int(av[i + 1]); del av[i:i + 2]
    ref, out = av
    a, b = files(ref), files(out)
    bad = ['only in one run: ' + f for f in sorted(a ^ b)]
    if len(a) != crates * len(KINDS):
        bad.append('the reference has %d files, not %d' % (len(a), crates * len(KINDS)))
    same, size, total = collections.Counter(), 0, hashlib.sha256()
    for f in sorted(a & b):
        x, y = read(ref, f), read(out, f)
        kind = f.split('.', 1)[1]
        if not x:
            bad.append('empty: ' + f)
        elif x == y:
            same[kind] += 1
            size += len(x)
            total.update(hashlib.sha256(x).digest())
        else:
            at = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            bad.append('differs: %s (%d and %d bytes, first at %d)' % (f, len(x), len(y), at))
    for k in KINDS:
        print('%-18s identical %d of %d' % (k, same[k], crates))
    for m in bad[:40]:
        print(m)
    print('compare: identical=%d bytes=%d problems=%d digest=%s' % (sum(same.values()), size, len(bad), total.hexdigest()[:16]))
    sys.exit(1 if bad else 0)

if __name__ == '__main__':
    main()
