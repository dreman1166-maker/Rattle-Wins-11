import mirdump as M, bodiesdump as B
names={}; funcs={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        names[i]=name; funcs[name]=(src[0] if src else hdr)
for nm in ['std::os::linux::write','std::os::linux::exit_group','core::panicking::report']:
    d=funcs[nm]
    print('=====',nm,len(d)); print(d.hex())
    try:
        f=M.function(d); print(M.fmt(f['body'],1))
    except Exception as e: print('ERR',e)
