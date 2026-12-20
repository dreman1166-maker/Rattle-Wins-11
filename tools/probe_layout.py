#!/usr/bin/env python3
"""probe_layout.py MIR LIBDIR - compute the layout of every local of every crate function and
report the first type declaration that fails, with its decoded declaration."""
import sys, os, pprint
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mirdump as M
import bodiesdump as B
import layout as L

mir, libdir = sys.argv[1], sys.argv[2]
decls, names = [], {}
for lib in ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']:
    h, fns, ds, roots, foreign, linked, pos, n = B.parse_bodies(os.path.join(libdir, lib + '.rtb'))
    decls += ds
    for i, nm, d in ds:
        names[i] = nm
header, depth, foreign, crates, pos, n = M.parse_mir(mir)
fns, cdecls = crates[0]
for i, nm, d in cdecls:
    names[i] = nm
types = L.collect_types(cdecls + decls, M.declaration)

class Tracing(L.Layouts):
    def named(self, nid, key, args):
        try:
            return L.Layouts.named(self, nid, key, args)
        except L.LayoutError as e:
            if not getattr(e, 'shown', False):
                e.shown = True
                print('FAILED in type %s (%x): %s' % (names.get(nid, '?'), nid, e))
                pprint.pprint(types.get(nid), width=160)
            raise

lay = Tracing(types)
for i, nm, data in fns:
    f = M.function(data)
    g = f['generics'][1]
    for j, t in enumerate(f['params'] + f['vars']):
        try:
            lay.of(t, g)
        except L.LayoutError as e:
            print('  -> %s local %d %s %s' % (nm, j, t, g[int(t[5:-1])] if t.startswith('Term(') else ''))
