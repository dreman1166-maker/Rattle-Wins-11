#!/usr/bin/env python3
"""test_decode_all.py LIBDIR - every function body in the library .rtb files must decode with
tools/mirdump.py, with no bytes left over. Prints the totals and the failure reasons; exit 0
only if nothing fails. (Before the Statement::Vector decoder: 580 of 18,366 bodies failed,
all with 'vector unsupported'.)"""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', 'tools'))
import bodiesdump as B
import mirdump as M

LIBS = ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']

def main():
    libdir = sys.argv[1]
    total = ok = 0
    reasons = collections.Counter()
    vector_bodies = 0
    for lib in LIBS:
        h, fns, ds, roots, foreign, linked, pos, n = B.parse_bodies(os.path.join(libdir, lib + '.rtb'))
        for i, name, hdr, src in fns + linked:
            if not src:
                continue
            total += 1
            try:
                f = M.function(src[0])
            except Exception as e:
                reasons[str(e)[:60]] += 1
                continue
            ok += 1
            if "'Vector'" in repr(f['body']):
                vector_bodies += 1
    print('bodies %d decode %d fail %d vector-bodies %d' % (total, ok, total - ok, vector_bodies))
    for r, c in reasons.most_common(10):
        print('  %5d  %s' % (c, r))
    return 0 if ok == total else 1

if __name__ == '__main__':
    sys.exit(main())
