
import struct, sys

class R:
    def __init__(s, b, p=0): s.b=b; s.p=p
    def byte(s): v=s.b[s.p]; s.p+=1; return v
    def arr(s,n): v=s.b[s.p:s.p+n]; s.p+=n; return v
    def u32(s): return struct.unpack('<I', s.arr(4))[0]
    def u64(s): return struct.unpack('<Q', s.arr(8))[0]
    def compact(s):
        f=s.byte()
        return f if f<255 else s.u32()
    def c_u32(s):  # packed compact u32
        f=s.byte()
        return f if f<255 else s.u32()
    def bytes_(s):
        n=s.u32(); return s.arr(n)
    def short(s):
        n=s.compact(); return s.arr(n)
    def list_(s, f):
        n=s.compact(); return [f() for _ in range(n)]

class P:
    def __init__(s, b): s.b=b; s.p=0
    def byte(s): v=s.b[s.p]; s.p+=1; return v
    def arr(s,n): v=s.b[s.p:s.p+n]; s.p+=n; return bytes(v)
    def cu32(s):
        f=s.byte(); return f if f<255 else struct.unpack('<I', s.arr(4))[0]
    def u64(s): return struct.unpack('<Q', s.arr(8))[0]
    def u128(s):
        t=s.byte()
        if t==1: return s.u64()
        if t==2:
            lo=s.u64(); hi=s.u64(); return lo+(hi<<64)
        return s.cu32()
    def i64(s):
        neg=s.byte(); d=s.u64(); return -1-d if neg else d
    def counted(s):
        n=struct.unpack('<I', s.arr(4))[0]; return s.arr(n)
    def lst(s):
        first=s.cu32()
        if first==0: return (0,b'')
        return (first-1, s.counted())
    def items(s, f):
        n, data = s.lst()
        q = P(data); out=[]
        for _ in range(n): out.append(f(q))
        if q.p != len(data): raise Exception('list trailing %d/%d'%(q.p,len(data)))
        return out

INTTY=['U8','U16','U32','U64','U128','I8','I16','I32','I64','I128']
def ty(p):
    t=p.byte()
    names=['Unit','Bool','Usize','Isize','RawPointer','NonNull']
    if t<6: return names[t]
    if t==6: return 'Int(%s)'%INTTY[p.byte()]
    if t==7: return 'Float(%d)'%p.byte()
    if t==8: return 'MaybeNan(%d)'%p.byte()
    if t==9: return 'Term(%d)'%p.cu32()
    raise Exception('ty tag %d at %d'%(t,p.p))

def term(p):
    t=p.byte()
    if t==0: return ('Type',ty(p))
    if t==1: return ('FixedArray',ty(p),p.u64())
    if t==2: return ('FixedSimd',ty(p),p.cu32())
    if t==3: return ('MaybeUninit',ty(p))
    if t==4: return ('Named',p.u64(),p.items(lambda q:q.cu32()))
    if t==5: return ('Const',p.u64())
    if t==6: return ('Array',p.cu32(),p.cu32())
    if t==7: return ('Simd',p.cu32(),p.cu32())
    if t==8: return ('Impl',p.u64(),p.items(lambda q:q.cu32()))
    if t==9: return ('Part',p.cu32(),p.cu32())
    if t==10: return ('Apply',p.cu32(),p.items(lambda q:q.cu32()))
    raise Exception('term %d'%t)

def operand(p):
    t=p.byte()
    if t==0: return ('Copy',p.cu32())
    if t==1: return ('Const',ty(p),p.u64())
    if t==2: return ('Wide',ty(p),p.u128())
    raise Exception('operand %d'%t)

def projection(p):
    t=p.byte()
    if t==0: return ('Field',p.cu32(),p.cu32())
    if t==1: return ('Element',operand(p))
    if t==2: return ('Further',operand(p))
    if t==3: return ('Unaligned',)
    raise Exception('proj %d'%t)

def place(p):
    return ('Place', operand(p), ty(p), p.items(projection))

MODES=['Strict','Wrapping','Saturating','AnyNan']
def mode(p): return MODES[p.byte()]
UNARY=['Neg','Not',None,'LeadingZeros','TrailingZeros','CountOnes','SwapBytes','ReverseBits','IsNan','Canonical']
def unary(p):
    t=p.byte()
    if t==2: return ('Abs',mode(p))
    if t==10: return ('Sqrt',mode(p))
    if t==11:
        m=mode(p); r=p.byte(); return ('ToWhole',m,r)
    return UNARY[t]
BIN=['Add','Sub','Mul','Div','Rem','Min','Max','Minimum','Maximum']
BIN2={10:'BitAnd',11:'BitOr',12:'BitXor',13:'BitNand',16:'RotateLeft',17:'RotateRight',18:'BitDeposit',19:'BitExtract',20:'CarrylessMul',21:'Eq',22:'Ne',23:'Lt',24:'Le',25:'Gt',26:'Ge',27:'ThreeWay'}
def binary(p):
    t=p.byte()
    if t<9: return (BIN[t],mode(p))
    if t==9: return ('CopySign',)
    if t==14: return ('Shl',mode(p))
    if t==15: return ('Shr',mode(p))
    return (BIN2[t],)

def garg(p):
    t=p.byte()
    if t==0: return ('Known',p.cu32())
    if t==1: return ('FromTable',operand(p))
    if t==2: return ('TablePart',operand(p),p.cu32())
    raise Exception('garg %d'%t)

def fref(p):
    t=p.byte()
    if t==0: return ('Function',p.u64(),p.items(garg))
    if t==1: return ('Method',garg(p),p.u64(),p.cu32(),p.items(garg))
    if t==2: return ('Indirect',operand(p))
    if t==3: return ('IndirectC',operand(p))
    raise Exception('fref %d'%t)

WIDE=['OverflowingAdd','OverflowingSub','OverflowingMul','WideningMul','WideningCarrylessMul']
ORD=['AcquireRelease','SeqCst']
def intrinsic(p):
    t=p.byte()
    if t==0: return ('Wide',WIDE[p.byte()],ty(p))
    simple={1:'FunnelShl',2:'FunnelShr',7:'Prefetch',8:'SpinLoop',9:'Offset',10:'Distance',11:'Addr',12:'WithAddr',13:'ExposeProvenance',14:'WithExposedProvenance',15:'MapPages',16:'UnmapPages',22:'Fence',23:'Spawn',24:'Wait',25:'Wake'}
    if t in simple: return (simple[t],)
    if t in (3,4,5): return (['Select','Repeat','BlackBox'][t-3],ty(p))
    if t==6: return ('Transmute',ty(p),ty(p))
    if t in (17,18,19,20): return (['AtomicLoad','AtomicStore','Swap','CompareExchange'][t-17],ORD[p.byte()],ty(p))
    if t==21: return ('Fetch',binary(p),ORD[p.byte()],ty(p))
    if t==26: return ('SystemCall',p.counted().decode())
    if t==27: return ('RemapPages',)
    raise Exception('intrinsic %d'%t)

def rvalue(p):
    t=p.byte()
    if t==0: return ('Operand',operand(p))
    if t==1: return ('Unary',unary(p),ty(p),operand(p))
    if t==2: return ('Binary',binary(p),ty(p),operand(p),operand(p))
    if t==3: return ('MulAdd',mode(p),ty(p),operand(p),operand(p),operand(p))
    if t in (4,5,6,7): return (['Cast','TruncatingCast','SaturatingCast','BitCast'][t-4],ty(p),ty(p),operand(p))
    if t==8: return ('RoundingCast',mode(p),ty(p),ty(p),operand(p))
    if t==9: return ('ChooseBits',p.byte(),operand(p))
    if t==10: return ('Construct',ty(p),p.cu32(),p.items(operand))
    if t==11: return ('Extract',operand(p),p.cu32(),p.cu32())
    if t==12: return ('VariantOf',operand(p))
    if t==13: return ('Load',place(p))
    if t==14: return ('AddressOf',place(p))
    if t==15: return ('VariantAt',place(p))
    if t==16: return ('SizeOf',ty(p))
    if t==17: return ('AlignOf',ty(p))
    if t==18: return ('SizeFrom',garg(p))
    if t==19: return ('AlignFrom',garg(p))
    if t==20: return ('ConstValue',p.cu32())
    if t==21: return ('IsSame',garg(p),garg(p))
    if t==22: return ('FunctionPointer',fref(p))
    if t==23: return ('CFunctionPointer',p.u64())
    if t==24: return ('TablePointer',p.cu32())
    if t==25: return ('StaticPointer',p.u64())
    if t==26: return ('ThreadLocalPointer',p.u64())
    if t==27: return ('Intrinsic',intrinsic(p),p.items(operand))
    raise Exception('rvalue %d at %d'%(t,p.p))

MASKS=['TrueLanes','TopBits','SetBits','FirstLanes']
def mask(p):
    t=p.byte()
    if t<4: return (MASKS[t],operand(p))
    raise Exception('mask %d'%t)

def vector_op(p):
    """VectorOp (compiler/mir/src/rvalue.rt); u32 fields are compact, Option<u32> is a 0/1 byte
    then a compact u32."""
    t=p.byte()
    if t==0: return ('EachLane',rvalue(p))
    if t==1: return ('AllOnesIf',rvalue(p))
    if t==2: return ('LaneIndices',)
    if t==3: return ('Select',mask(p),operand(p),operand(p))
    if t==4: return ('Fold',binary(p),operand(p),operand(p))
    if t==5: return ('GetLane',operand(p),operand(p))
    if t==6: return ('SetLane',operand(p),operand(p),operand(p))
    if t==7: return ('Shuffle',operand(p),operand(p),p.items(lambda q:q.cu32()))
    if t==8: return ('ShuffleBy',operand(p),operand(p),operand(p))
    if t==9:
        has=p.byte()
        if has not in (0,1): raise Exception('option tag %d'%has)
        block=p.cu32() if has else None
        return ('Swizzle',block,operand(p),operand(p))
    if t==10: return ('ToBools',mask(p))
    if t in (11,12,13,14): return (['ToBitmask','FromArray','ToArray','Reinterpret'][t-11],operand(p))
    if t in (15,16,17,18): return (['MaskedLoad','Gather','MaskedStore','Scatter'][t-15],mask(p),operand(p),operand(p))
    if t==19: return ('Sha256Rounds',operand(p),operand(p))
    if t==20: return ('Sha256Schedule',operand(p))
    raise Exception('vector op %d'%t)

def body(p):
    return p.items(statement)

def arm(p):
    return ('Arm', p.items(lambda q:q.u128()), body(p))

STMTS=['Assign','Store','Vector','Bulk','Call','ReadConstant','WithStorage','WithWitness','Cond','Switch','Block','Loop','Exit','Return','Label','Abort','Unreachable']
def statement(p):
    t=p.byte()
    if t==0: return ('Assign',p.cu32(),rvalue(p))
    if t==1: return ('Store',place(p),operand(p))
    if t==2: return ('Vector',p.cu32(),vector_op(p))
    if t==3: return ('Bulk',p.cu32(),p.byte(),p.items(operand))
    if t==4: return ('Call',p.cu32(),fref(p),p.items(operand))
    if t==5: return ('ReadConstant',p.cu32(),garg(p),p.u64(),p.cu32())
    if t==6: return ('WithStorage',p.cu32(),ty(p),body(p))
    if t==7: return ('WithWitness',operand(p),p.u64(),p.items(term),p.items(ty),body(p))
    if t==8: return ('Cond',operand(p),body(p),body(p))
    if t==9: return ('Switch',operand(p),p.items(arm),body(p))
    if t==10: return ('Block',body(p))
    if t==11: return ('Loop',body(p))
    if t==12: return ('Exit',p.cu32())
    if t==13: return ('Return',operand(p))
    if t==14: return ('Label',p.cu32())
    if t==15: return ('Abort',p.byte())
    if t==16: return ('Unreachable',)
    raise Exception('stmt %d at %d'%(t,p.p))

def function(data):
    p=P(data)
    gcount=p.cu32(); gterms=p.items(term)
    params=p.items(ty); result=ty(p); variables=p.items(ty)
    e=p.byte()
    entry='Start' if e==0 else ('Resume',place(p),p.cu32(),p.cu32())
    b=body(p)
    if p.p!=len(data): raise Exception('fn trailing %d/%d'%(p.p,len(data)))
    return dict(generics=(gcount,gterms),params=params,result=result,vars=variables,entry=entry,body=b)

def constants(p):
    first=p.cu32()
    if first==0: return []
    data=p.counted()
    if first==1: return [('Bytes', data)]
    q=P(data); out=[]
    for _ in range(first-1): out.append(constant(q))
    if q.p != len(data): raise Exception('constants trailing %d/%d'%(q.p,len(data)))
    return out

def constant(p):
    t=p.byte()
    if t==0: return ('Scalar',ty(p),p.u128())
    if t==1: return ('Aggregate',ty(p),p.cu32(),constants(p))
    if t==2: return ('Function',p.u64(),p.items(lambda q:q.cu32()))
    if t==3: return ('Table',p.cu32())
    if t==4: return ('Static',p.u64(),p.u64())
    if t==5: return ('Repeat',ty(p),p.u64(),p.items(constant))
    raise Exception('const %d'%t)

def declaration(data):
    p=P(data); t=p.byte()
    if t==0:
        g=(p.cu32(),p.items(term)); variants=p.items(lambda q:q.items(ty))
        orders=p.items(lambda q:q.items(lambda r:r.cu32()))
        disc=p.items(lambda q:q.i64())
        tag=p.byte(); tagv=INTTY[p.byte()] if tag==1 else None
        align=p.u64(); v=p.byte(); valid=(p.u64(),p.u64()) if v==1 else None
        hides=p.byte()
        d=('Type',g,variants,dict(orders=orders,disc=disc,tag=tagv,align=align,valid=valid,hides=hides))
    elif t==1:
        # full layout per docs/upstream/generics.md section 9
        trait=p.u64(); g=(p.cu32(),p.items(term)); parts=p.items(lambda q:q.cu32())
        def impl_const(q):
            t=q.byte()
            if t==0: return ('InStatic',q.u64())
            if t==1: return ('Forwarded',q.cu32(),q.u64(),q.cu32())
            if t==2: return ('ConstParameter',q.cu32())
            raise Exception('impl constant %d'%t)
        consts=p.items(impl_const)
        methods=p.items(lambda q:(q.u64(),q.items(lambda r:r.cu32())))
        d=('Impl',dict(trait=trait,generics=g,parts=parts,constants=consts,methods=methods))
    elif t==2:
        d=('ThreadLocal',p.items(term),ty(p))
    elif t==3:
        d=('Static',p.u64(),p.items(term),ty(p),constant(p),p.byte())
    else: raise Exception('decl %d'%t)
    return d, p.p, len(data)

def parse_mir(path):
    b=open(path,'rb').read()
    nl=b.index(b'\n'); header=b[:nl].decode()
    r=R(b,nl+1)
    vlen=r.u64(); versions=r.arr(vlen)
    depth=r.u32(); lim_sum=r.arr(8)
    fns=[]; decls=[]
    for _ in range(r.compact()):
        i=r.u64(); name=r.short().decode(); data=r.bytes_()
        fns.append((i,name,data))
    for _ in range(r.compact()):
        i=r.u64(); name=r.short().decode(); data=r.bytes_()
        decls.append((i,name,data))
    foreign=[r.short().decode() for _ in range(r.compact())]
    crates=[(fns,decls)]
    return header, depth, foreign, crates, r.p, len(b)

def fmt(x, ind=0):
    pad='  '*ind
    if isinstance(x,list):
        return '\n'.join(fmt(i,ind) for i in x)
    if isinstance(x,tuple) and x and isinstance(x[0],str):
        k=x[0]
        if k in STMTS or k in ('Arm',):
            parts=[]
            s=pad+k
            for a in x[1:]:
                if isinstance(a,list):
                    parts.append('\n'+fmt(a,ind+1))
                else:
                    parts.append(' '+repr(a) if not isinstance(a,tuple) else ' '+repr(a))
            return s+''.join(parts)
    return pad+repr(x)

if __name__=='__main__':
    header, depth, main, crates, pos, n = parse_mir(sys.argv[1])
    print(header, 'depth', depth, 'foreign', main, 'crates', len(crates), 'end', pos, 'size', n)
    for ci,(fns,decls) in enumerate(crates):
        print('crate',ci,'functions',len(fns),'decls',len(decls))
        for i,name,data in fns:
            print('FN',name,hex(i),len(data))
            try:
                f=function(data)
                print('  generics',f['generics'],'params',f['params'],'->',f['result'],'vars',f['vars'],'entry',f['entry'])
                print(fmt(f['body'],2))
            except Exception as e:
                print('  decode error',e)
        for i,name,data in decls:
            try:
                print('DECL',name,hex(i),declaration(data))
            except Exception as e:
                print('DECL',name,hex(i),'decode error',e, data[:40].hex())
