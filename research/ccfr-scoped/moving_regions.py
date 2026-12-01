"""Restricted independent convex-region reconstruction, not author CCFR.
Two moving spring cloth layers, interbody collision only. Integer lattice
coordinates, linear paths, conservative coordinate trust boxes and shared
axis-separating halfspaces. Both bodies move; same-body contact excluded.
"""
import ctypes as C, numpy as np, json, time, sys, itertools, math, hashlib
from pathlib import Path
D=C.POINTER(C.c_double);U=C.POINTER(C.c_uint)
lib=C.CDLL(sys.argv[1]);lib.make.restype=C.c_void_p;lib.drop.argtypes=[C.c_void_p]
lib.run.argtypes=[C.c_void_p,D,C.c_size_t,D,C.c_size_t,C.c_int,C.c_double,C.POINTER(U),C.POINTER(C.c_size_t),C.POINTER(C.c_uint),C.POINTER(C.c_uint)];lib.run.restype=C.c_int
S=2**24; R=round(.035*S); DT=.05
MODES=(0,2,6); NAMES={0:'brute',2:'tree',6:'bounded'}

def query(ctx,a,b,mode):
    t=time.perf_counter_ns();aa=np.ascontiguousarray(a/S);bb=np.ascontiguousarray(b/S)
    p=U();n=C.c_size_t();path=C.c_uint();hit=C.c_uint()
    if lib.run(ctx,aa.ctypes.data_as(D),len(a),bb.ctypes.data_as(D),len(b),mode,.016,C.byref(p),C.byref(n),C.byref(path),C.byref(hit)):raise RuntimeError('selector failed')
    pairs=np.ctypeslib.as_array(p,shape=(2*n.value,)).copy().reshape(-1,2) if n.value else np.empty((0,2),np.uint32)
    return pairs,(time.perf_counter_ns()-t)/1e6,int(path.value),int(hit.value)

def oracle(a,b):
    chunks=[]
    for i in range(0,len(a),128):
        x=a[i:i+128];p=np.argwhere(((x[:,None,:3]<=b[None,:,3:])&(b[None,:,:3]<=x[:,None,3:])).all(2));p[:,0]+=i;chunks.append(p)
    return np.concatenate(chunks) if chunks else np.empty((0,2),int)

def fixture(n,scenario):
    points=[];faces=[]
    for l in range(2):
        for y in range(n):
            for x in range(n):
                points.append([x*.16+l*.012,y*.16+l*.009,l*.12+.002*math.sin(x+y+l)])
                if x+1<n and y+1<n:
                    i=y*n+x;faces.extend([(i,i+1,i+n+1),(i,i+n+1,i+n)]) if l==0 else None
    e=sorted({tuple(sorted((f[i],f[(i+1)%3]))) for f in faces for i in range(3)})
    p=np.rint(np.array(points).reshape(2,n*n,3)*S).astype(np.int64)
    faces=np.array(faces);e=np.array(e);v=np.zeros_like(p,dtype=float);v[0,:,2]=.30;v[1,:,2]=-.30
    if scenario=='shear':v[0,:,0]=.09;v[1,:,0]=-.09
    if scenario=='ripple':v[:,:,2]+=np.sin(np.arange(n*n))[None,:]*.025
    rest=np.linalg.norm((p[:,e[:,0]]-p[:,e[:,1]])/S,axis=2)
    return p,v,faces,e,rest

def bounds(p,ids):
    x=p[ids];return np.c_[x.min(1),x.max(1)]

def advance(p,v,e,rest,scenario):
    # Explicit mass-spring prediction; deterministic unit masses and damping.
    x=p/S;d=x[:,e[:,1]]-x[:,e[:,0]];length=np.linalg.norm(d,axis=2)
    force=18*(length-rest)[:,:,None]*d/np.maximum(length[:,:,None],1e-12)
    a=np.zeros_like(v)
    for l in range(2):np.add.at(a[l],e[:,0],force[l]);np.add.at(a[l],e[:,1],-force[l])
    a[0,:,2]+=.12;a[1,:,2]-=.12
    if scenario=='ripple':a[:,:,2]+=.04*np.cos(np.arange(p.shape[1]))
    pred=np.rint((.995*v+DT*a)*DT*S).astype(np.int64)
    return p+np.clip(pred,-R,R)

def project(p,desired,families,boxsets,outputs):
    lo=p-R;hi=p+R; constraints=0;min_gap=10**18
    for (ia,ib),(a,b),pairs in zip(families,boxsets,outputs):
        if not len(pairs):continue
        i,j=pairs.T;A=a[i];B=b[j]
        # For any potentially interacting pair, select a fixed axis with a
        # strictly positive current gap; fail closed if no such axis exists.
        gaps=np.concatenate([B[:,:3]-A[:,3:],A[:,:3]-B[:,3:]],axis=1)
        k=np.argmax(gaps,axis=1);g=gaps[np.arange(len(i)),k]
        if np.any(g<1):raise RuntimeError('initial pair lacks axis separator')
        min_gap=min(min_gap,int(g.min()));axis=k%3;forward=k<3
        # One lattice tick of strict separation; midpoint remains between endpoints.
        for direction in (True,False):
            mask=forward==direction
            if not np.any(mask):continue
            ax=axis[mask];ii=i[mask];jj=j[mask]
            lower=A[mask,ax+3] if direction else B[mask,ax+3]
            upper=B[mask,ax] if direction else A[mask,ax]
            cut=lower+(upper-lower-1)//2
            lowbody=0 if direction else 1;highbody=1-lowbody
            lowids=ia[ii] if direction else ib[jj];highids=ib[jj] if direction else ia[ii]
            np.minimum.at(hi[lowbody],(lowids.ravel(),np.repeat(ax,lowids.shape[1])),np.repeat(cut,lowids.shape[1]))
            np.maximum.at(lo[highbody],(highids.ravel(),np.repeat(ax,highids.shape[1])),np.repeat(cut+1,highids.shape[1]))
        constraints+=len(pairs)
    assert np.all(lo<=p) and np.all(p<=hi) and np.all(lo<=hi)
    return np.clip(desired,lo,hi),constraints,min_gap

def verify_all_paths(p,q,f):
    # Independent certificate: for each cross-body triangle pair, there is a
    # strictly separating coordinate axis at BOTH endpoints with the same sign.
    # Linear interpolation preserves that positive gap for the complete step.
    a,b=bounds(p[0],f),bounds(p[1],f);c,d=bounds(q[0],f),bounds(q[1],f)
    min_gap=10**18
    for i in range(0,len(a),128):
        A=a[i:i+128];C=c[i:i+128]
        g0=np.concatenate([b[None,:,:3]-A[:,None,3:],A[:,None,:3]-b[None,:,3:]],2)
        g1=np.concatenate([d[None,:,:3]-C[:,None,3:],C[:,None,:3]-d[None,:,3:]],2)
        g=np.minimum(g0,g1).max(2)
        if np.any(g<1):raise RuntimeError('independent swept separator failed')
        min_gap=min(min_gap,int(g.min()))
    return min_gap

def main():
    rows=[]; trajectories=[];rng=np.random.default_rng(274119)
    for n,scene in itertools.product((6,10,14),('closing','shear','ripple')):
        p,v,f,e,rest=fixture(n,scene);pinitial=p.copy();trajectories.append(dict(n=n,scene=scene,step=-1,ticks=p.tolist()));vid=np.arange(n*n).reshape(-1,1)
        families=((f,f),(e,e),(vid,f),(f,vid));ctx={(m,k):lib.make() for m in MODES for k in range(4)};assert all(ctx.values())
        try:
            for step in range(24):
                desired=advance(p,v,e,rest,scene);boxsets=[(bounds(p[0],a),bounds(p[1],b)) for a,b in families]
                trust=[(a+np.array([-R]*3+[R]*3),b+np.array([-R]*3+[R]*3)) for a,b in boxsets]
                truths=[oracle(a,b) for a,b in trust]
                results={};timings={};routes={};order=list(MODES);rng.shuffle(order)
                for m in order:
                    begin=time.perf_counter_ns();out=[];qt=0;hits=0;paths=[]
                    for k,(a,b) in enumerate(trust):
                        pairs,t,path,hit=query(ctx[m,k],a,b,m);qt+=t;hits+=hit;paths.append(path)
                        assert np.array_equal(pairs,truths[k]),(n,scene,step,m,k);out.append(pairs)
                    q,cnt,gap=project(p,desired,families,boxsets,out)
                    timings[NAMES[m]]={'query_ms':qt,'region_ms':(time.perf_counter_ns()-begin)/1e6};routes[NAMES[m]]={'paths':paths,'hits':hits};results[m]=(q,cnt,gap)
                q,cnt,gap=results[0]
                for m in MODES[1:]:assert np.array_equal(q,results[m][0]) and (cnt,gap)==results[m][1:]
                assert np.all(abs(q-p)<=R)
                # Compare actual motion certificate separately from candidate generation.
                cg=verify_all_paths(p,q,f)
                clipped=int(np.count_nonzero(np.any(q!=desired,axis=2)))
                rows.append(dict(n=n,scene=scene,step=step,order=order,pairs=[len(x) for x in truths],pair_checks=sum(len(a)*len(b) for a,b in trust),triangle_path_checks=len(f)**2,clipped=clipped,minimum_path_gap_ticks=cg,timings=timings,routes=routes))
                v=(q-p)/(S*DT);p=q
                trajectories.append(dict(n=n,scene=scene,step=step,ticks=p.tolist(),arm_sha256={NAMES[m]:hashlib.sha256(np.asarray(results[m][0],dtype="<i8").tobytes()).hexdigest() for m in MODES}))
            assert np.any(p[0]!=pinitial[0]) and np.any(p[1]!=pinitial[1]);print(n,scene,'24 steps passed',flush=True)
        finally:
            for c in ctx.values():lib.drop(c)
    def gm(v):return math.exp(sum(math.log(x) for x in v)/len(v))
    perf={}
    for field in ('query_ms','region_ms'):
        for base in ('brute','tree'):
            ratios=[r['timings'][base][field]/r['timings']['bounded'][field] for r in rows]
            perf[base+'_over_bounded_'+field]={'geomean':gm(ratios),'wins':sum(x>1 for x in ratios),'total':len(ratios)}
    summary=dict(scope='independent restricted CCFR-inspired interbody spring cloth reconstruction; not author code, no self collision, axis-separated trust regions and lattice endpoints',steps=len(rows),simulations=9,primitive_pair_checks=sum(r['pair_checks'] for r in rows),certified_triangle_paths=sum(r['triangle_path_checks'] for r in rows),candidate_pairs_by_family=np.sum([r['pairs'] for r in rows],axis=0).tolist(),clipped_vertices=sum(r['clipped'] for r in rows),min_gap_ticks=min(r['minimum_path_gap_ticks'] for r in rows),lattice_scale=S,performance=perf,cache_hits=sum(r['routes']['bounded']['hits'] for r in rows),rows=rows)
    Path(sys.argv[2]).write_text(json.dumps(summary,indent=2)+'\n');Path(sys.argv[2]).with_name('moving_trajectories.json').write_text(json.dumps(trajectories));print({k:v for k,v in summary.items() if k!='rows'})
if __name__=='__main__':main()
