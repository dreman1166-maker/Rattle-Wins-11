import mirdump as M, bodiesdump as B
funcs={}
for lib in ['std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        funcs[name]=(src[0] if src else hdr)
d=funcs['std::os::linux::exit_group']
p=M.P(d)
g=(p.cu32(),p.items(M.term)); params=p.items(M.ty); res=M.ty(p); vs=p.items(M.ty); e=p.byte()
n,data=p.lst()
print(data.hex())
q=M.P(data)
print('stmt',q.byte(),'local',q.cu32(),'rv',q.byte(),'intr',q.byte(), 'name', q.counted())
print('rest', data[q.p:].hex())
