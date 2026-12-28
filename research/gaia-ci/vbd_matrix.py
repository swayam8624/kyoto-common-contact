#!/usr/bin/env python3
"""Balanced, randomized-order VBD experiment; preserve failures and all raw receipts."""
import argparse
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys

ARMS=("baseline","repeat","replacement","indexed")
# Williams design: each arm appears once in each position and follows every
# other arm once across the four blocks.
ORDERS=((0,1,3,2),(1,2,0,3),(2,3,1,0),(3,0,2,1))
SCENES=tuple(f"grid{n}{suffix}" for n in (4,8,12) for suffix in ("","-shear"))
WORKERS=(1,2,4,8)
SEED=318701

def timing(log, frames, workers):
    txt=log.read_text()
    rows=re.findall(r"^KYOTO_VBD_COMPLETE (\d+) (\d+) ([0-9.eE+-]+)$",txt,re.M)
    steps=re.findall(r"^KYOTO_VBD_SOLVER_MS (\d+) ([0-9.eE+-]+)$",txt,re.M)
    if len(rows)!=1 or len(steps)!=1:
        raise ValueError(f"{log}: missing or duplicate timing receipts")
    f,w,t=rows[0]; n,s=steps[0]
    t,s=float(t),float(s)
    if (int(f),int(w),int(n))!=(frames,workers,frames) or not (
        math.isfinite(t) and math.isfinite(s) and 0<s<=t):
        raise ValueError(f"{log}: invalid timing receipt")
    return {"wall_ms":t,"solver_ms":s}

def geomean(xs):
    return math.exp(statistics.mean(math.log(x) for x in xs))

def make_plan(configurations, cycles=1):
    rng=random.Random(SEED)
    blocks=[]
    for scene,workers in configurations:
        for cycle in range(cycles):
            labels=list(ARMS)
            rng.shuffle(labels)
            order=list(ORDERS)
            rng.shuffle(order)
            for rep,indices in enumerate(order):
                blocks.append({"scene":scene,"workers":workers,"rep":cycle*4+rep,
                               "order":[labels[i] for i in indices]})
    rng.shuffle(blocks)
    return blocks

def main():
    global ARMS, SCENES, SEED
    p=argparse.ArgumentParser()
    for name in ("binary","selector","fixtures","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--frames",type=int,default=20)
    p.add_argument("--heldout",action="store_true")
    p.add_argument("--stress",action="store_true",help="16 blocks for each of the three previously failed configurations")
    args=p.parse_args()
    if args.heldout:
        ARMS=("baseline","repeat","indexed","adaptive")
        SCENES=tuple(f"grid{n}{suffix}" for n in (6,10,16) for suffix in ("","-shear"))
        SEED=478911
    replacements=ARMS[2:]
    configurations=list(itertools.product(SCENES,WORKERS))
    cycles=1
    if args.stress:
        if not args.heldout:p.error("--stress requires --heldout")
        configurations=[("grid10",4),("grid10-shear",8),("grid16",4)]
        cycles=4
        SEED=910347
    if args.frames<1:p.error("frames must be positive")
    args.output.mkdir(parents=True,exist_ok=False)
    plan=make_plan(configurations,cycles)
    (args.output/"plan.json").write_text(json.dumps({"seed":SEED,"frames":args.frames,"blocks":plan},indent=2)+"\n")
    env0=os.environ.copy()
    for k in ("KYOTO_CANONICAL_ORDER","KYOTO_VBD_EE_SNAPSHOT","KYOTO_VBD_EE_INDEXED","KYOTO_VBD_EE_ADAPTIVE","KYOTO_VBD_RAW_ORDER"):
        env0.pop(k,None)
    env0["KYOTO_SELECTOR_LIBRARY"]=str(args.selector.resolve(strict=True))
    audit=Path(__file__).with_name("audit_vbd_trajectory.py")
    all_rows=[]
    for block in plan:
        scene,w,rep=block["scene"],block["workers"],block["rep"]
        root=args.output/f"{scene}-w{w}-r{rep}"
        root.mkdir()
        config=args.fixtures/scene
        row={**block,"arms":{},"audits":{}}
        for arm in block["order"]:
            env=env0.copy()
            if arm in replacements:env["KYOTO_VBD_EE_SNAPSHOT"]="1"
            if arm in ("indexed","adaptive"):env["KYOTO_VBD_EE_INDEXED"]="1"
            if arm=="adaptive":env["KYOTO_VBD_EE_ADAPTIVE"]="1"
            log=root/(arm+".log")
            cmd=[str(args.binary.resolve(strict=True)),str(config/"Models.json"),
                 str(config/"Parameters.json"),str(root/arm),str(args.frames),str(w)]
            try:
                with log.open("w") as out:
                    rc=subprocess.run(cmd,env=env,stdout=out,stderr=subprocess.STDOUT,timeout=180).returncode
                row["arms"][arm]={"returncode":rc}
                if rc==0:row["arms"][arm].update(timing(log,args.frames,w))
            except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
                row["arms"][arm]={"error":str(exc)}
        for arm in replacements:
            cmd=[sys.executable,str(audit),str(root/"baseline"),str(root/"repeat"),str(root/arm),
                 "--frames",str(args.frames),"--logs",str(root/"baseline.log"),str(root/"repeat.log"),str(root/(arm+".log"))]
            if arm=="adaptive":cmd.append("--adaptive")
            with (root/(arm+"-audit.json")).open("w") as out,(root/(arm+"-audit.stderr")).open("w") as err:
                rc=subprocess.run(cmd,stdout=out,stderr=err).returncode
            row["audits"][arm]=rc
        row["valid"]=(all(x.get("returncode")==0 and "solver_ms" in x for x in row["arms"].values())
                      and all(x==0 for x in row["audits"].values()))
        all_rows.append(row)
        (root/"result.json").write_text(json.dumps(row,indent=2)+"\n")
        print(f"{scene} workers={w} repetition={rep} valid={row['valid']}",flush=True)
    groups=[]
    for scene,w in configurations:
        group=[r for r in all_rows if r["scene"]==scene and r["workers"]==w]
        valid=[r for r in group if r["valid"]]
        item={"scene":scene,"workers":w,"blocks":len(group),"valid_blocks":len(valid)}
        # No favorable-subset performance estimate: require all complete,
        # numerically exact blocks before reporting a configuration speedup.
        if len(valid)==4*cycles:
            for field in ("wall_ms","solver_ms"):
                for arm in replacements:
                    ratios=[statistics.mean([r["arms"]["baseline"][field],r["arms"]["repeat"][field]])/r["arms"][arm][field] for r in valid]
                    item[f"{field}_{arm}_geomean"]=geomean(ratios)
                    item[f"{field}_{arm}_wins"]=sum(x>1 for x in ratios)
                item[f"{field}_aa_geomean"]=geomean([r["arms"]["baseline"][field]/r["arms"]["repeat"][field] for r in valid])
        groups.append(item)
    summary={"scope":"actual VBD runStep and full simulate wall time, balanced process order; singleton coloring, two-layer grids",
             "blocks":len(all_rows),"valid_blocks":sum(r["valid"] for r in all_rows),
             "processes":sum(len(r["arms"]) for r in all_rows),"frames_per_process":args.frames,
             "groups":groups,"rows":all_rows}
    (args.output/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k!="rows"},indent=2))
    return 0 if all(r["valid"] for r in all_rows) else 2

if __name__=="__main__":raise SystemExit(main())
