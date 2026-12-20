import mirdump as M, bodiesdump as B
funcs={}
for lib in ['std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        funcs[name]=(src[0] if src else hdr)
d=funcs['std::os::linux::write']
p=M.P(d)
g=(p.cu32(),p.items(M.term)); params=p.items(M.ty); res=M.ty(p); vs=p.items(M.ty); e=p.byte()
print(g,params,res,vs)
n,data=p.lst()
print(data.hex())
