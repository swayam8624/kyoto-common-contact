"""Exact binary64 interval comparisons, independent from selector tree/cache code."""
import ctypes as C, math, sys, json, random, collections
from pathlib import Path
D=C.POINTER(C.c_double); U=C.POINTER(C.c_uint)
lib=C.CDLL(sys.argv[1]);lib.make.restype=C.c_void_p;lib.drop.argtypes=[C.c_void_p]
lib.run.argtypes=[C.c_void_p,D,C.c_size_t,D,C.c_size_t,C.c_int,C.c_double,C.POINTER(U),C.POINTER(C.c_size_t),C.POINTER(C.c_uint),C.POINTER(C.c_uint)];lib.run.restype=C.c_int
ctx=lib.make(); assert ctx
rows=[]
def check(name,a,b,skin):
    # Ordering of finite binary64 endpoints is exact; no subtraction or rounding.
    expected=[(i,j) for i,x in enumerate(a) for j,y in enumerate(b) if all(x[k]<=y[k+3] and y[k]<=x[k+3] for k in range(3))]
    af=(C.c_double*(len(a)*6))(*(x for box in a for x in box)); bf=(C.c_double*(len(b)*6))(*(x for box in b for x in box));p=U();n=C.c_size_t();path=C.c_uint();hit=C.c_uint()
    rc=lib.run(ctx,af,len(a),bf,len(b),6,skin,C.byref(p),C.byref(n),C.byref(path),C.byref(hit));assert rc==0,(name,rc)
    actual=[(p[2*i],p[2*i+1]) for i in range(n.value)];assert actual==expected,(name,len(actual),len(expected))
    rows.append(dict(case=name,checks=len(a)*len(b),pairs=len(actual),path=path.value,hit=hit.value))
def point(x,y,z):return (x,y,z,x,y,z)
try:
    # Mix signs and signed zero, subnormal values, large finite normal values,
    # adjacent representable coordinates and exact face contact.
    for e in (-1074,-1022,-500,-50,0,50,500,1000,1013):
        scale=math.ldexp(1.,e)
        a=[];b=[]
        for i in range(-192,192):
            x=i*scale; y=math.nextafter(x,math.inf)
            a.append((x,0.,-0.,y,0.,0.)); b.append(point(y,-0.,0.))
        for f in range(3):check(f'ulp_{e}_{f}',a,b,0.0 if f==0 else scale)
        check(f'reverse_{e}',a[::-1],b[::-1],scale)
    # Sparse coordinates near DBL_MAX and a huge skin cause envelope overflow.
    # Exact tree fallback must still return the reference set.
    hi=sys.float_info.max; low=-hi
    a=[point(hi,i*1.,0.) for i in range(384)]
    b=[point(hi,i*1.,0.) for i in range(384)]
    check('positive_overflow',a,b,hi)
    check('negative_overflow',[point(low,i*1.,0.) for i in range(384)],[point(low,i*1.,0.) for i in range(384)],hi)
    # Skin varies across calls; containment must be checked against the actual current bounds.
    a=[point(i*1.,0.,0.) for i in range(384)]; b=[point(i*1.,0.,0.) for i in range(384)]
    for s in (1.,.1,0.,100.,.001):check(f'skin_{s}',a,b,s)
finally:lib.drop(ctx)
summary={'cases':len(rows),'checks':sum(r['checks'] for r in rows),'pairs':sum(r['pairs'] for r in rows),'paths':dict(collections.Counter(r['path'] for r in rows)),'rows':rows}
Path(sys.argv[2]).write_text(json.dumps(summary,indent=2)+'\n');print({k:v for k,v in summary.items() if k!='rows'})
