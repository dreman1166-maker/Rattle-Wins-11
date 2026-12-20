#!/usr/bin/env python3
"""probe_body.py LIBDIR NAME|0xID - show both body records of a library function from the .rtb files."""
import sys, os, pprint
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mirdump as M
import bodiesdump as B

libdir, want = sys.argv[1], sys.argv[2]
wid = int(want, 16) if want.startswith('0x') else None
for lib in ['core', 'access', 'alloc', 'os', 'heap', 'global', 'std']:
    h, fns, ds, roots, foreign, linked, pos, n = B.parse_bodies(os.path.join(libdir, lib + '.rtb'))
    for kind, rows in (('fn', fns), ('linked', linked)):
        for i, name, hdr, src in rows:
            if name == want or i == wid:
                print('==== %s %s %s id=%s hdr=%s src=%s' % (lib, kind, name, hex(i), len(hdr) if hdr else None,
                      None if not src else (len(src[0]), src[1][:5], len(src[1][5]))))
                if src:
                    for label, data in (('src[0]', src[0]), ('src[1][5]', src[1][5])):
                        try:
                            pprint.pprint((label, M.function(data)), width=150)
                        except Exception as e:
                            print(label, 'not a function:', repr(e)[:200], data[:48].hex())
    for i, name, data in ds:
        if name == want or i == wid:
            print('==== %s decl %s id=%s len=%d' % (lib, name, hex(i), len(data)))
