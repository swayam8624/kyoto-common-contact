"""Independent receipts and fixed-suite statistical audit; no reruns hidden."""
import argparse, csv, io, json, math, hashlib, itertools, zipfile, pathlib, collections
import numpy as np
P=pathlib.Path

def gm(v):return float(np.exp(np.mean(np.log(v))))
def metric(groups,seed=726481):
    # Equal configuration weight, and bootstrap matched blocks within each
    # fixed configuration. Not a population CI over arbitrary new scenes.
    g=[np.log(np.asarray(v,dtype=float)) for v in groups.values()];rng=np.random.default_rng(seed)
    point=float(np.exp(np.mean([x.mean() for x in g])))
    boot=np.zeros(10000)
    for x in g:boot+=x[rng.integers(0,len(x),(10000,len(x)))].mean(1)/len(g)
    ci=np.exp(np.quantile(boot,[.025,.975]));return dict(geomean=point,fixed_suite_bootstrap_95=[float(x) for x in ci],groups=len(g),blocks=sum(map(len,g)),wins=sum(int((x>0).sum()) for x in g),worst_group=float(np.exp(min(x.mean() for x in g))),best_group=float(np.exp(max(x.mean() for x in g))))

def gaia(path,prefix):
    with zipfile.ZipFile(path) as z:
        s=json.loads(z.read(prefix+'/summary.json'));counts=collections.Counter();failed=[];groups=collections.defaultdict(list);aa=collections.defaultdict(list);allgroups=collections.defaultdict(list)
        for r in s['rows']:
            key=(r['scene'],r['workers']);root=f"{prefix}/{r['scene']}-w{r['workers']}-r{r['rep']}";arms=list(r['arms']); fcount=s['frames_per_process']+1
            sha={}
            for a in arms:
                if r['arms'][a].get('returncode')!=0:continue
                sha[a]=[hashlib.sha256(z.read(f'{root}/{a}/RecoveryStates/A{f:08d}.json')).digest() for f in range(fcount)]
            for a,b in itertools.combinations(sorted(sha),2):
                label=f'{a} vs {b}';counts[label+' states']+=fcount;counts[label+' exact']+=sum(x==y for x,y in zip(sha[a],sha[b]))
            if not r['valid']:failed.append(dict(scene=r['scene'],workers=r['workers'],rep=r['rep'],arms=r['arms'],audits=r['audits'],exact_pair_counts={f'{a} vs {b}':sum(x==y for x,y in zip(sha[a],sha[b])) for a,b in itertools.combinations(sorted(sha),2)}))
            for arm in set(arms)-{'baseline','repeat'}:
                if not r['valid']:continue
                t=r['arms'];ratio=(t['baseline']['solver_ms']+t['repeat']['solver_ms'])/2/t[arm]['solver_ms'];allgroups[(key,arm)].append(ratio)
            if r['valid']:aa[key].append(r['arms']['baseline']['solver_ms']/r['arms']['repeat']['solver_ms'])
        # Exclude entire configuration if even one block failed, as original design.
        good={(r['scene'],r['workers']) for r in s['groups'] if r['valid_blocks']==r['blocks']}
        out={arm:metric({key:v for (key,a),v in allgroups.items() if a==arm and key in good}) for arm in sorted({a for _,a in allgroups})}
        return dict(archive=path.name,scope=s['scope'],blocks=s['blocks'],valid_blocks=s['valid_blocks'],processes=s['processes'],attempted_simulation_frames=s['processes']*s['frames_per_process'],byte_comparisons=dict(counts),failed=failed,solver_timing=out,aa_timing=metric({k:v for k,v in aa.items() if k in good}))

def ipc(path):
    with zipfile.ZipFile(path) as z:
        lines=z.read('adaptive.csv').decode().splitlines();assert lines[-1]=='IPC_ADAPTIVE_COMPLETE 1536'
        rows=list(csv.DictReader(lines[:-1]));assert len(rows)==1536
    groups={arm:collections.defaultdict(list) for arm in ['kyoto','adaptive','aa']};seen=set();coverage=collections.Counter();maxg=maxh=0
    for r in rows:
        key=(int(r['size']),int(r['workers']),int(r['swept']),int(r['filter']),int(r['frame']));rep=int(r['rep']);assert (key,rep) not in seen;seen.add((key,rep));assert rep in range(4)
        selected=2*key[0]**2<=32 or (key[1]==1 and 2*key[0]**2<=128);assert int(r['route'])==selected;coverage['kyoto' if selected else 'LBVH']+=1
        b,br,k,a=[float(r[x]) for x in ['lbvh_ms','repeat_ms','kyoto_ms','adaptive_ms']];assert min(b,br,k,a)>0
        groups['kyoto'][key].append((b+br)/2/k);groups['adaptive'][key].append((b+br)/2/a);groups['aa'][key].append(b/br)
        assert int(r['ipc_active'])>0 and int(r['ogc_active'])>0 and 0<=float(r['step'])<=1
        maxg=max(maxg,float(r['grad_max']));maxh=max(maxh,float(r['hessian_max']))
    assert len(seen)==384*4 and all(len(v)==4 for v in groups['adaptive'].values())
    return dict(rows=len(rows),timed_arms=4*len(rows),configurations=384,route_counts=dict(coverage),max_gradient_difference=maxg,max_hessian_difference=maxh,statistics={k:metric(v) for k,v in groups.items()})

def moving(root):
    rows=json.loads((root/'moving_trajectories.json').read_text());s=json.loads((root/'moving_results.json').read_text());prev={};pairs=0;checks=0;mingap=10**30;digests=0
    for r in rows:
        k=(r['n'],r['scene']);p=np.array(r['ticks'],dtype=np.int64);n=k[0];assert p.shape==(2,n*n,3)
        if r['step']==-1:assert k not in prev;prev[k]=(-1,p);continue
        step,a=prev[k];assert step+1==r['step'];assert np.max(abs(p-a))<=round(.035*2**24)
        digest=hashlib.sha256(np.asarray(p,dtype='<i8').tobytes()).hexdigest();assert set(r['arm_sha256'])=={'brute','tree','bounded'} and all(x==digest for x in r['arm_sha256'].values());digests+=3
        f=np.array([t for y in range(n-1) for x in range(n-1) for i in [y*n+x] for t in [(i,i+1,i+n+1),(i,i+n+1,i+n)]])
        # Independent axis loop: every cross-body pair must have the same
        # strict orientation on at least one axis at both endpoint states.
        A=a[0][f];B=a[1][f];C=p[0][f];D=p[1][f]
        for i in range(0,len(f),64):
            gap=np.zeros((len(A[i:i+64]),len(f)),dtype=np.int64)
            for j in range(3):
                for sign in [-1,1]:
                    x0=(sign*A[i:i+64,:,j]).max(1);y0=(sign*B[:,:,j]).min(1);x1=(sign*C[i:i+64,:,j]).max(1);y1=(sign*D[:,:,j]).min(1)
                    gap=np.maximum(gap,np.minimum(y0[None,:]-x0[:,None],y1[None,:]-x1[:,None]))
            assert np.all(gap>=1);mingap=min(mingap,int(gap.min()));pairs+=gap.size
        prev[k]=(r['step'],p);checks+=1
    assert checks==216 and pairs==s['certified_triangle_paths'] and all(step==23 for step,_ in prev.values())
    return dict(steps=checks,simulations=len(prev),arm_digest_checks=digests,independent_triangle_path_checks=pairs,minimum_separation_ticks=mingap,minimum_separation=mingap/s['lattice_scale'],performance=s['performance'])

def main():
    ap=argparse.ArgumentParser();ap.add_argument('archive_dir',type=P);ap.add_argument('output',type=P);a=ap.parse_args();d=a.archive_dir;root=P(__file__).resolve().parent
    results={}
    for name,prefix,filename in [('gaia_expanded','matrix','gaia-vbd-expanded-matrix.zip'),('gaia_repeat','matrix','gaia-vbd-heldout-receipts.zip'),('gaia_heldout','heldout','gaia-vbd-heldout-receipts.zip'),('gaia_deterministic','stress','gaia-vbd-deterministic-stress.zip')]:
        results[name]=gaia(d/filename,prefix);print(name,results[name]['valid_blocks'],results[name]['blocks'],flush=True)
    results['ipc_heldout']=ipc(d/'kyoto-ipc-adaptive-receipts.zip');print('ipc',results['ipc_heldout']['rows'],flush=True)
    results['moving_regions']=moving(root);print('moving',results['moving_regions']['steps'],flush=True)
    a.output.write_text(json.dumps(results,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':main()
