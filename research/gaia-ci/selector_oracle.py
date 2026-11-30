"""Independent exact dyadic AABB oracle. Compile frozen selector separately."""
import ctypes as C, numpy as np, json, sys, collections
from pathlib import Path
lib=C.CDLL(sys.argv[1]); lib.make.restype=C.c_void_p; lib.drop.argtypes=[C.c_void_p]; D=C.POINTER(C.c_double); U=C.POINTER(C.c_uint)
lib.run.argtypes=[C.c_void_p,D,C.c_size_t,D,C.c_size_t,C.c_int,C.c_double,C.POINTER(U),C.POINTER(C.c_size_t),C.POINTER(C.c_uint),C.POINTER(C.c_uint)];lib.run.restype=C.c_int
ctx=lib.make(); assert ctx
SCALE=2**20
rng=np.random.default_rng(604819)
rows=[]
def run(name,a,b,skin=.016):
    # Integer arithmetic only for oracle; conversion to binary64 is exact.
    a=np.asarray(a,dtype=np.int64).reshape(-1,6); b=np.asarray(b,dtype=np.int64).reshape(-1,6)
    aa=np.ascontiguousarray(a/SCALE);bb=np.ascontiguousarray(b/SCALE)
    truth=np.argwhere(((a[:,None,:3]<=b[None,:,3:]) & (b[None,:,:3]<=a[:,None,3:])).all(axis=2))
    ptr=U();n=C.c_size_t();path=C.c_uint();hit=C.c_uint()
    rc=lib.run(ctx,aa.ctypes.data_as(D),len(a),bb.ctypes.data_as(D),len(b),6,skin,C.byref(ptr),C.byref(n),C.byref(path),C.byref(hit))
    assert rc==0,(name,rc)
    got=np.ctypeslib.as_array(ptr,shape=(2*n.value,)).copy().reshape(-1,2) if n.value else np.empty((0,2),dtype=np.uint32)
    assert np.array_equal(got,truth),(name,len(got),len(truth))
    rows.append(dict(case=name,na=len(a),nb=len(b),pairs=n.value,path=path.value,hit=hit.value))
def box(lo,hi):return np.c_[lo,hi]
try:
    run('empty',[],[])
    run('one_empty',[[0,0,0,1,1,1]],[])
    for seed in range(12):
        # Sparse workloads over threshold: coherent motion, envelope escape,
        # identity permutations, topology size changes and reversals.
        n=384+seed*3; m=360+seed*2
        lo=rng.integers(-SCALE,SCALE,(n,3)); blo=rng.integers(-SCALE,SCALE,(m,3))
        a=box(lo,lo+rng.integers(0,30000,(n,3))); b=box(blo,blo+rng.integers(0,30000,(m,3)))
        b[:min(n,m)//4]=a[:min(n,m)//4]
        for f in range(10):
            d=np.array([f*100,-f*70,f*30]*2)
            run(f'sparse_{seed}_{f}',a+d,b-d)
        run(f'escape_{seed}',a+np.array([30000,0,0]*2),b)
        run(f'permuted_{seed}',a[::-1],b[::-1]);run(f'resize_{seed}',a[:-1],b)
    # Exact overlaps at inclusive endpoints; zero-volume boxes; negative coords.
    a=np.array([[i,0,0,i+1,0,0] for i in range(-200,200)])
    b=np.array([[i,0,0,i,0,0] for i in range(-200,200)])
    run('touching_and_zero_volume',a,b,0)
    run('touching_envelopes_cap',a,b,.016)
    # Disjoint point boxes within the envelope skin: cap must trigger without
    # relying on the dense-overlap sample.
    a=np.array([[2*i,0,0,2*i,0,0] for i in range(400)])
    b=np.array([[2*i+1,0,0,2*i+1,0,0] for i in range(400)])
    run('forced_cap',a,b,.016)
    run('forced_cap_repeat',a,b,.016)
    a=np.tile(np.array([0,0,0,1,1,1]),(400,1));b=a.copy()
    run('dense_fallback',a,b)
    # Cache after dense reset: new sparse geometry and exact boundary reuse.
    a=np.array([[i*10000,0,0,i*10000+1,1,1] for i in range(400)])
    run('rebuild_after_dense',a,a);run('reuse_after_dense',a,a)
    run('zero_skin',a,a,0)
    # Invalid bounds and nonfinite coordinates must fail closed.
    for bad in ([1,0,0,0,0,0],[float('nan'),0,0,1,1,1],[0,0,0,float('inf'),1,1]):
        x=np.array(bad,dtype=np.float64); p=U();n=C.c_size_t();path=C.c_uint();hit=C.c_uint()
        assert lib.run(ctx,x.ctypes.data_as(D),1,x.ctypes.data_as(D),1,6,.016,C.byref(p),C.byref(n),C.byref(path),C.byref(hit))!=0
finally:lib.drop(ctx)
summary={'cases':len(rows),'exact_pair_tests':sum(x['na']*x['nb'] for x in rows),'returned_pairs':sum(x['pairs'] for x in rows),'paths':dict(collections.Counter(str(x['path']) for x in rows)),'cache_hits':sum(x['hit'] for x in rows),'invalid_inputs_rejected':3,'rows':rows}
assert all(str(p) in summary['paths'] for p in (0,2,3,5)),summary['paths']
Path(sys.argv[2]).write_text(json.dumps(summary,indent=2)+'\n');print({k:v for k,v in summary.items() if k!='rows'})
