import mirdump as M, bodiesdump as B
names={}; funcs={}; decls={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        names[i]=name
        data = src[0] if src else hdr
        funcs[i]=data
    for i,name,data in ds:
        names[i]=name; decls[i]=data
print('total names',len(names))
def calls(body, out):
    for s in body:
        k=s[0]
        if k=='Call':
            fr=s[2]
            if fr[0]=='Function': out.append(('Function', fr[1], fr[2]))
            else: out.append((fr[0], fr, None))
        for a in s[1:]:
            if isinstance(a,list):
                if a and isinstance(a[0],tuple) and a[0] and a[0][0]=='Arm':
                    for arm in a: calls(arm[2],out)
                elif a and isinstance(a[0],tuple) and a[0] and a[0][0] in M.STMTS: calls(a,out)
for f in ['fib.mir','hello.mir']:
    header, depth, foreign, crates, pos, n = M.parse_mir(f)
    fns,ds=crates[0]
    for i,name,data in fns: names[i]=name; funcs[i]=data
    for i,name,data in ds: names[i]=name; decls[i]=data
    print('=====',f)
    seen=set()
    def visit(i, d=0):
        if i in seen or d>7: return
        seen.add(i)
        nm=names.get(i,'?')
        data=funcs.get(i)
        if data is None:
            print('  '*d+'MISSING', hex(i), nm); return
        try: fn=M.function(data)
        except Exception as e:
            print('  '*d+'DECODE ERR', nm, e); return
        out=[]; calls(fn['body'], out)
        print('  '*d+nm, 'params', fn['params'], '->', fn['result'], 'g', fn['generics'][0])
        for kind,fid,args in out:
            if kind=='Function':
                print('  '*d+'  call', names.get(fid,hex(fid)), args)
                visit(fid,d+1)
            else:
                print('  '*d+'  ', kind, fid)
    for i,name,data in fns:
        if name.endswith('::main'): visit(i)
