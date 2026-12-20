import mirdump as M, bodiesdump as B
from collections import Counter
names={}; funcs={}; decls={}; dnames={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        names[i]=name; funcs[i]=src[0] if src else hdr
    for i,name,data in ds: dnames[i]=name; decls[i]=data
kinds=Counter(); syscalls=Counter(); missing=Counter(); problems=Counter()
def walk_rv(rv, out):
    pass
def visit_body(body, calls, st, who):
    for s in body:
        kinds[s[0]]+=1
        if s[0]=='Call':
            calls.append(s[2])
        if s[0]=='Assign' and s[2][0]=='Intrinsic' and s[2][1][0]=='SystemCall':
            syscalls[s[2][1][1]]+=1
        if s[0]=='Assign':
            rv=s[2]
            kinds['rv:'+rv[0]]+=1
            if rv[0]=='Intrinsic': kinds['intr:'+str(rv[1][0])]+=1
        for a in s[1:]:
            if isinstance(a,list):
                if a and isinstance(a[0],tuple) and a[0] and a[0][0]=='Arm':
                    for arm in a: visit_body(arm[2],calls,st,who)
                elif a and isinstance(a[0],tuple) and a[0] and a[0][0] in M.STMTS: visit_body(a,calls,st,who)
for f in ['fib.mir','hello.mir']:
    header, depth, foreign, crates, pos, n = M.parse_mir(f)
    fns,ds=crates[0]
    for i,name,data in fns: names[i]=name; funcs[i]=data
    for i,name,data in ds: dnames[i]=name; decls[i]=data
    seen=set(); order=[]
    methods=Counter()
    def visit(i):
        if i in seen: return
        seen.add(i)
        d=funcs.get(i)
        if d is None: missing[names.get(i,hex(i))]+=1; return
        try: fn=M.function(d)
        except Exception as e: problems[names.get(i,'?')+' '+str(e)]+=1; return
        calls=[]; visit_body(fn['body'],calls,None,i)
        for fr in calls:
            if fr[0]=='Function': visit(fr[1])
            elif fr[0]=='Method': methods[(names.get(fr[2],hex(fr[2])), fr[3])]+=1
            else: methods[fr[0]]+=1
    for i,name,data in fns:
        if name.endswith('::main'): visit(i)
    print('=====',f,'reached',len(seen))
    print(' methods:', methods.most_common(40))
print('kinds', sorted(kinds.items()))
print('syscalls', syscalls)
print('missing', missing.most_common(20))
print('problems', problems.most_common(20))
