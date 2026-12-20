import mirdump as M, bodiesdump as B
names={}; funcs={}; decls={}; dnames={}
for lib in ['core','access','alloc','os','heap','global','std']:
    h,fns,ds,roots,foreign,linked,pos,n=B.parse_bodies(lib+'.rtb')
    for i,name,hdr,src in fns+linked:
        names[i]=name; funcs[i]=(name, src[0] if src else hdr)
    for i,name,data in ds: dnames[i]=name; decls[i]=data
bad_f=[]; bad_d=[]
for i,(nm,d) in funcs.items():
    if d is None: continue
    try: M.function(d)
    except Exception as e: bad_f.append((nm,str(e)))
for i,d in decls.items():
    try: M.declaration(d)
    except Exception as e: bad_d.append((dnames[i],str(e)))
print('funcs',len(funcs),'bad',len(bad_f)); 
from collections import Counter
print(Counter(e for _,e in bad_f).most_common(10))
print('decls',len(decls),'bad',len(bad_d)); print(Counter(e for _,e in bad_d).most_common(10))
for nm,e in bad_f[:8]: print(' ',nm,e)
for nm,e in bad_d[:8]: print(' ',nm,e)
