import mirdump as M, bodiesdump as B
names={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked: names[i]=name
    for i,name,data in ds: names[i]=name
def rep(x):
    if isinstance(x,tuple):
        if x and x[0] in ('Function',) : return ('Function', names.get(x[1],hex(x[1])), x[2])
        if x and x[0]=='Method': return ('Method', x[1], names.get(x[2],hex(x[2])), x[3], x[4])
        if x and x[0]=='StaticPointer': return ('StaticPointer', names.get(x[1],hex(x[1])))
        return tuple(rep(i) for i in x)
    if isinstance(x,list): return [rep(i) for i in x]
    return x
for f in ['fib.mir','hello.mir','arith.mir']:
    try: header, depth, foreign, crates, pos, n = M.parse_mir(f)
    except Exception as e: print(f,e); continue
    fns,ds=crates[0]
    for i,name,data in fns:
        if '::main' in name or name.startswith(f.split('.')[0]):
            fn=M.function(data)
            print('=====',name,'params',fn['params'],'->',fn['result'],'vars',fn['vars'])
            print(M.fmt(rep(fn['body']),1))
    for i,name,data in ds:
        print('DECL',name,rep(M.declaration(data)[0]))
