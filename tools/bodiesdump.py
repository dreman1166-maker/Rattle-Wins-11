
import struct, sys
import mirdump as M

def opt(r, f):
    t=r.byte()
    if t==0: return None
    if t==1: return f()
    raise Exception('opt %d at %d'%(t,r.p))

def parse_bodies(path):
    b=open(path,'rb').read()
    nl=b.index(b'\n'); header=b[:nl].decode()
    r=M.R(b,nl+1)
    vlen=r.u64(); r.arr(vlen)
    depth=r.u32(); r.arr(8)
    fns=[]
    for _ in range(r.compact()):
        i=r.u64(); name=r.short().decode('utf8','replace')
        hdr=opt(r, lambda: r.bytes_())
        src=opt(r, lambda: (r.bytes_(), (r.byte(),r.byte(),r.byte(), opt(r, r.u32), r.u32(), r.bytes_())))
        fns.append((i,name,hdr,src))
    decls=[]
    for _ in range(r.compact()):
        i=r.u64(); name=r.short().decode('utf8','replace'); data=r.bytes_()
        decls.append((i,name,data))
    roots=[r.u64() for _ in range(r.compact())]
    foreign=[r.short().decode() for _ in range(r.compact())]
    linked=[]
    for _ in range(r.compact()):
        i=r.u64(); name=r.short().decode('utf8','replace')
        hdr=opt(r, lambda: r.bytes_())
        src=opt(r, lambda: (r.bytes_(), (r.byte(),r.byte(),r.byte(), opt(r, r.u32), r.u32(), r.bytes_())))
        linked.append((i,name,hdr,src))
    return header, fns, decls, roots, foreign, linked, r.p, len(b)

if __name__=='__main__':
    header, fns, decls, roots, foreign, linked, pos, n = parse_bodies(sys.argv[1])
    print(header, 'fns', len(fns), 'decls', len(decls), 'roots', len(roots), 'foreign', foreign, 'linked', len(linked), 'pos', pos, 'size', n)
    for i,name,hdr,src in fns[:int(sys.argv[2]) if len(sys.argv)>2 else 15]:
        print(hex(i), name, 'hdr' if hdr else '-', 'src' if src else '-')
