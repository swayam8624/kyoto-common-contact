#!/usr/bin/env python3
"""Generate small VBD scenes from pinned upstream parameter defaults and grid OBJ fixtures."""
import argparse
import copy
import json
from pathlib import Path

TEMPLATE = Path("Simulator/VBDCloth/ParameterGen/Parameters/S01_Twisting/C50_Twist_ContactR0.2_CStif100000.0_bd20_damping3e-05_relaxiation0.42_thick0.01_CDPerIter")

def save(path,obj):
    path.write_text(json.dumps(obj,indent=2)+"\n")

def build(upstream, fixtures, output, sizes=(4,8,12)):
    template=upstream/TEMPLATE
    original=json.loads((template/"Models.json").read_text())["Models"][0]
    parameters=json.loads((template/"Parameters.json").read_text())
    output.mkdir(parents=True,exist_ok=False)
    for n in sizes:
        root=output/f"grid{n}"
        root.mkdir()
        color=root/"vertex-colors.json"
        # Singleton colors are deliberately conservative for this correctness pilot.
        save(color,[[i] for i in range(n*n)])
        meshes=[]
        for layer in (0,1):
            mesh=copy.deepcopy(original)
            path=(fixtures/f"grid{n}_{layer}.obj").resolve(strict=True)
            mesh.update(path=str(path),verticesColoringCategoriesPath=str(color.resolve()),
                        tetsColoringCategoriesPath="",shuffleParallelizationGroup=False,
                        fixedPoints=list(range(n*n)) if layer==0 else [],
                        initialVelocity=[0.,0.,0.] if layer==0 else [0.,0.,-.1])
            meshes.append(mesh)
        save(root/"Models.json",{"Models":meshes})
        p=copy.deepcopy(parameters)
        p["Deformers"]=[]
        p["ColliderParams"]={"ColliderMeshes":[]}
        p["MeshClosestPointQueryParams"]={}
        p["ViewerParams"]["enableViewer"]=False
        p["ContactDetectorParams"].update(maxQueryDis=.12,supportFVQuery=False)
        p["PhysicsParams"].update(
            useNewton=False,handleCollision=True,applyAcceleration=False,
            usePlaneGround=False,useBowlGround=False,gravity=[0.,0.,0.],
            numSubsteps=2,iterations=3,numFrames=10,contactRadius=.1,thickness=.01,
            outputExt="obj",saveOutputs=True,outputRecoveryState=True,
            outputRecoveryStateStep=1,outputRecoveryStateBinary=False,
            outputStatistics=True,outputStatisticsStep=1,
            saveIntermediateResults=False,showSubstepProgress=False)
        save(root/"Parameters.json",p)
        # Preserve the original closing workload. Add a tangential-motion case
        # with the same initial geometry, material and contact settings.
        shear=output/f"grid{n}-shear"
        shear.mkdir()
        shear_meshes=copy.deepcopy(meshes)
        shear_meshes[1]["initialVelocity"]=[.15,0.,-.06]
        save(shear/"Models.json",{"Models":shear_meshes})
        save(shear/"Parameters.json",p)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("upstream","fixtures","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument('--sizes',type=int,nargs='+',default=[4,8,12])
    args=parser.parse_args()
    build(args.upstream,args.fixtures,args.output,args.sizes)
