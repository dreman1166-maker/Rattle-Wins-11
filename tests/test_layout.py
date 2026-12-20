#!/usr/bin/env python3
"""test_layout.py MIR LIBDIR - check tools/layout.py against the sizes the Linux reference build
printed for tests/m2/layout_sizes.rt (16 8 16 8 4 48 8 16), using the SizeOf/AlignOf rvalues
of that program's main, in order. Exit 0 = all agree."""
import sys, os
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', 'tools'))
import mirdump as M
import bodiesdump as B
import layout as L

WANT = [16, 8, 16, 8, 4, 48, 8, 16]

SIZE_FNS = {}  # function id -> 'SizeOf' | 'AlignOf', filled from the library names

def rvalues(stmts, out):
    for s in stmts:
        if s[0] == 'Assign' and s[2][0] in ('SizeOf', 'AlignOf'):
            out.append((s[2][0], ('type', s[2][1])))
        if s[0] == 'Call' and s[2][0] == 'Function' and s[2][1] in SIZE_FNS:
            g = s[2][2][0]
            assert g[0] == 'Known', g
            out.append((SIZE_FNS[s[2][1]], ('term', g[1])))
        for part in s[1:]:
            if isinstance(part, list):
                for x in part:
                    if isinstance(x, tuple) and x and x[0] == 'Arm':
                        rvalues(x[2], out)
                if part and isinstance(part[0], tuple) and part[0] and isinstance(part[0][0], str) and part[0][0] != 'Arm':
                    rvalues(part, out)

def main():
    mir, libdir = sys.argv[1], sys.argv[2]
    decls = []
    for lib in ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']:
        h, fns, ds, roots, foreign, linked, pos, n = B.parse_bodies(os.path.join(libdir, lib + '.rtb'))
        decls += ds
        for i, name, hdr, src in fns + linked:
            if name == 'core::mem::size_of':
                SIZE_FNS[i] = 'SizeOf'
            elif name == 'core::mem::align_of':
                SIZE_FNS[i] = 'AlignOf'
    header, depth, foreign, crates, pos, n = M.parse_mir(mir)
    fns, cdecls = crates[0]
    lay = L.Layouts(L.collect_types(cdecls + decls, M.declaration))
    got = []
    for i, name, data in fns:
        if name.endswith('::main'):
            f = M.function(data)
            rvs = []
            rvalues(f['body'], rvs)
            for kind, (how, what) in rvs:
                try:
                    g = f['generics'][1]
                    l = lay.of(what, g) if how == 'type' else lay.term(what, g)
                    got.append(l.size if kind == 'SizeOf' else l.align)
                except L.LayoutError as e:
                    got.append('ERR(%s)' % e)
    print('want', WANT)
    print('got ', got)
    ok = got == WANT
    print('PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
