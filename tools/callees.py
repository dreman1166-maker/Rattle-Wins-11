#!/usr/bin/env python3
"""callees.py MIR LIBDIR [NAME...] - list the library functions a crate's MIR calls,
and (with NAMEs) dump the decoded library bodies of those functions from the .rtb files."""
import sys, os, pprint
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mirdump as M
import bodiesdump as B

def walk(stmts, out):
    for s in stmts:
        k = s[0]
        if k == 'Call' and s[2][0] == 'Function':
            out.add(s[2][1])
        for part in s[1:]:
            if isinstance(part, list) and part and isinstance(part[0], tuple):
                walk(part, out)
            if isinstance(part, list):
                for arm in part:
                    if isinstance(arm, tuple) and len(arm) == 3 and isinstance(arm[2], list):
                        walk(arm[2], out)

def main():
    mir, libdir = sys.argv[1], sys.argv[2]
    want = sys.argv[3:]
    names, bodies = {}, {}
    for lib in ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']:
        p = os.path.join(libdir, lib + '.rtb')
        h, fns, ds, roots, foreign, linked, pos, n = B.parse_bodies(p)
        for i, name, hdr, src in fns + linked:
            names[i] = name
            bodies[i] = (lib, hdr)
    header, depth, foreign, crates, pos, n = M.parse_mir(mir)
    fns, decls = crates[0]
    for i, name, data in fns:
        f = M.function(data)
        out = set()
        walk(f['body'], out)
        print('%s calls:' % name)
        for c in sorted(out, key=lambda x: names.get(x, '')):
            lib, hdr = bodies.get(c, ('?', None))
            print('   %-60s %s body=%s' % (names.get(c, hex(c)), lib, 'yes' if hdr else 'no'))
    for w in want:
        for i, nm in names.items():
            if nm == w:
                lib, hdr = bodies[i]
                print('==== %s (%s) hdr bytes=%s' % (w, lib, len(hdr) if hdr else None))
                if hdr:
                    try:
                        pprint.pprint(M.function(hdr), width=140)
                    except Exception as e:
                        print('decode failed:', repr(e))

if __name__ == '__main__':
    main()
