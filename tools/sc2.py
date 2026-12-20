import mirdump as M, bodiesdump as B
names={}; funcs={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        funcs[name]=(src[0] if src else hdr)
d=funcs['std::os::linux::exit_group']
p=M.P(d)
g=(p.cu32(),p.items(M.term)); params=p.items(M.ty); res=M.ty(p); vs=p.items(M.ty); e=p.byte()
print(g,params,res,vs,e, 'pos',p.p)
n,data=p.lst(); print('body count',n,'len',len(data), 'rest', len(d)-p.p)
print(data.hex())
