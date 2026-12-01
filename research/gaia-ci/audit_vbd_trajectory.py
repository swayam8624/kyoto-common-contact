#!/usr/bin/env python3
"""Audit Gaia's actual text recovery-state trajectories, including baseline A/A."""
import argparse
import json
import math
import re
from pathlib import Path

def load(root, frame):
    p = root / "RecoveryStates" / f"A{frame:08d}.json"
    data = json.loads(p.read_text())
    if data["frameId"] != frame or data.get("format", "text") != "text":
        raise ValueError(f"{p}: incorrect frame or non-text state")
    time = data["curTime"]
    if not isinstance(time, (float,int)) or not math.isfinite(time):
        raise ValueError(f"{p}: nonfinite time")
    meshes = data["meshesState"]
    if not isinstance(meshes,list) or not meshes:
        raise ValueError(f"{p}: missing meshes")
    state = []
    for mesh in meshes:
        pos, vel = mesh["position"],mesh["velocities"]
        if not pos or len(pos)!=len(vel):
            raise ValueError(f"{p}: inconsistent vertex domain")
        for vec in pos+vel:
            if len(vec)!=3 or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in vec):
                raise ValueError(f"{p}: invalid state vector")
        state.append((pos,vel))
    return time,state

def errors(a,b):
    if len(a)!=len(b):
        raise ValueError("mesh count mismatch")
    out = []
    for field in (0,1):
        diffs=[]
        for x,y in zip(a,b):
            if len(x[field])!=len(y[field]):
                raise ValueError("vertex count mismatch")
            for u,v in zip(x[field],y[field]):
                diffs.extend(abs(i-j) for i,j in zip(u,v))
        out.append((max(diffs),math.sqrt(math.fsum(d*d for d in diffs)/len(diffs))))
    return out

def main():
    p=argparse.ArgumentParser()
    for name in ("baseline","repeat","replacement"):
        p.add_argument(name,type=Path)
    p.add_argument("--frames",type=int,required=True)
    p.add_argument("--adaptive",action="store_true",help="audit frozen route and permit verified original-detector fallback")
    p.add_argument("--logs",type=Path,nargs=3,required=True,metavar=("BASELINE","REPEAT","REPLACEMENT"))
    args=p.parse_args()
    if args.frames<1:
        p.error("at least one simulated frame is required")
    roots=(args.baseline,args.repeat,args.replacement)
    expected={f"A{f:08d}.json" for f in range(args.frames+1)}
    for root in roots:
        found={x.name for x in (root/"RecoveryStates").glob("A*.json")}
        if found!=expected:
            raise ValueError(f"{root}: missing or extra recovery states")
    coverage=[]
    for arm,log in enumerate(args.logs):
        text=log.read_text()
        completed=re.findall(r"^KYOTO_VBD_COMPLETE (\d+) (\d+) ([0-9.eE+-]+)$",text,re.M)
        if len(completed)!=1 or int(completed[0][0])!=args.frames:
            raise ValueError(f"{log}: missing/invalid solver completion marker")
        timing=float(completed[0][2])
        if not math.isfinite(timing) or timing<=0: raise ValueError(f"{log}: invalid elapsed time")
        batches=[tuple(map(int,x)) for x in re.findall(r"^KYOTO_VBD_EE_BATCH (\d+) (\d+) (\d+)$",text,re.M)]
        if arm<2 and batches: raise ValueError("baseline unexpectedly used replacement")
        routes=[tuple(map(int,x)) for x in re.findall(r"^KYOTO_VBD_EE_ROUTE (\d+) (\d+) (\d+)$",text,re.M)]
        if arm<2 and routes: raise ValueError("baseline unexpectedly routed queries")
        if arm==2 and args.adaptive:
            if not routes: raise ValueError("missing adaptive route receipts")
            if any(q<=0 or w!=int(completed[0][1]) or k!=int(q >= (300 if w==1 else 700)) for k,q,w in routes):
                raise ValueError("adaptive route disagrees with frozen rule")
            if [q for k,q,w in routes if k] != [q for q,c,n in batches]:
                raise ValueError("adaptive selected batch coverage mismatch")
        elif routes:
            raise ValueError("unexpected adaptive route")
        if arm==2 and (not args.adaptive or any(k for k,q,w in routes)) and (not batches or any(q<=0 or c<=0 for q,c,_ in batches) or sum(x[2] for x in batches)<=0):
            raise ValueError("replacement missing nonzero actual contact coverage")
        coverage.append({"workers":int(completed[0][1]),"elapsed_ms":timing,
                         "routes":len(routes),"fallback_batches":sum(k==0 for k,q,w in routes),
                         "batches":len(batches),"queries":sum(x[0] for x in batches),
                         "candidates":sum(x[1] for x in batches),"contacts":sum(x[2] for x in batches)})
    if len({x["workers"] for x in coverage})!=1:
        raise ValueError("worker counts differ")
    rows=[]; all_equal=True; initial=None; moved=False
    for f in range(args.frames+1):
        a,aa,b=(load(root,f) for root in roots)
        if a[0]!=aa[0] or a[0]!=b[0]:
            raise ValueError(f"frame {f}: time mismatch")
        control=errors(a[1],aa[1]); test=errors(a[1],b[1])
        exact_aa=a==aa; exact_ab=a==b
        if f==0 and not(exact_aa and exact_ab):
            raise ValueError("different initial conditions")
        if f==0: initial=a[1]
        else: moved |= errors(initial,a[1])[0][0]>0
        all_equal &= exact_aa and exact_ab
        rows.append({"frame":f,"time":a[0],"aa_exact":exact_aa,"ab_exact":exact_ab,
                     "aa_position_max_rms":control[0],"aa_velocity_max_rms":control[1],
                     "ab_position_max_rms":test[0],"ab_velocity_max_rms":test[1]})
    if not moved: raise ValueError("baseline never moved")
    print(json.dumps({"coverage":coverage,"scope":"recorded position/velocity text states; not independent penetration or force validation","strict_equal":all_equal,"frames":rows},indent=2,allow_nan=False))
    return 0 if all_equal else 2

if __name__=="__main__":
    raise SystemExit(main())
