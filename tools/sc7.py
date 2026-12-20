import mirdump as M, bodiesdump as B
funcs={}
h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies('std.rtb')
for i,name,hdr,src in fns+linked: funcs[name]=(src[0] if src else hdr)
d=funcs['std::os::linux::write']
p=M.P(d)
g=(p.cu32(),p.items(M.term)); params=p.items(M.ty); res=M.ty(p); vs=p.items(M.ty); e=p.byte()
n,data=p.lst()
print(data[76:].hex())
q=M.P(data); q.p=76
print(q.byte(), q.cu32(), q.byte(), M.intrinsic(q))
print('list first', data[q.p], 'pos', q.p)
print(M.operand(M.P(data[q.p+5:])))
