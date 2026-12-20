#!/usr/bin/env python3
"""survey.py LIBDIR MIR... - list every construct mir2c refuses across the instances a crate
reaches, instead of stopping at the first. Lowering continues past a refused function, but that
function's callees after the refusal are not pulled in, so the list is a lower bound: fixing
these can expose more. Output: one line per distinct refusal, with a count and one example."""
import sys, os, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mir2c as C

def survey(mir, names):
    g = C.Gen(mir, names)
    mains = [i for i in g.crate_ids if g.funcs[i][0].endswith('::main') and g.funcs[i][1]['generics'][0] == 0]
    if len(mains) != 1:
        return {'expected one main': [mir]}, 0
    g.use_instance(mains[0], ())
    found, n = collections.OrderedDict(), 0
    while g.pending:
        key = g.pending.pop(0)
        n += 1
        try:
            g.function(key)
        except C.Unsupported as e:
            found.setdefault(str(e).splitlines()[0], []).append(g.funcs[key[0]][0])
    return found, n

if __name__ == '__main__':
    names = C.load_names(sys.argv[1])
    total = collections.OrderedDict()
    for mir in sys.argv[2:]:
        found, n = survey(mir, names)
        print('== %s: %d instances, %d refused' % (os.path.basename(mir), n, sum(len(v) for v in found.values())))
        for msg, fns in found.items():
            print('  %3d  %s   e.g. %s' % (len(fns), msg, fns[0]))
            total.setdefault(msg, set()).add(os.path.basename(mir))
    print('== distinct refusals: %d' % len(total))
