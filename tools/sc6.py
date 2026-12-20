import mirdump as M, bodiesdump as B
funcs={}
h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies('std.rtb')
for i,name,hdr,src in fns+linked: funcs[name]=(src[0] if src else hdr)
d=funcs['std::os::linux::write']
p=M.P(d)
g=(p.cu32(),p.items(M.term)); params=p.items(M.ty); res=M.ty(p); vs=p.items(M.ty); e=p.byte()
n,data=p.lst()
q=M.P(data)
def show():
    print('at',q.p, data[q.p:q.p+12].hex())
while q.p < len(data):
    show()
    st=M.statement(q)
    print('  ',st)
