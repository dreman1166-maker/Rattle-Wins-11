import mirdump as M, bodiesdump as B
funcs={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        funcs[name]=(src[0] if src else hdr)
for nm in ['std::os::linux::write','std::os::linux::exit_group','std::process::exit','std::io::streams::impl-Write-for-Stdout::write_all','std::rt::enter_main','std::rt::leave_main','std::process::impl-ExitCode::to_u8']:
    d=funcs[nm]; f=M.function(d)
    print('=====',nm,'g',f['generics'][0],'params',f['params'],'->',f['result'],'vars',f['vars'])
    print(M.fmt(f['body'],1))
