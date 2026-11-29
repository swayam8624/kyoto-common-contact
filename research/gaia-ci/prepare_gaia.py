#!/usr/bin/env python3
"""Patch only the pinned Gaia detector, in a disposable checkout."""
import hashlib,pathlib,subprocess,sys,shutil
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('root')
parser.add_argument('--canonical-probe', action='store_true')
parser.add_argument('--solver-order', action='store_true', help='Sort actual FV/EE detector results, not just probe output')
parser.add_argument('--snapshot-probe', action='store_true')
args=parser.parse_args()
root=pathlib.Path(args.root).resolve(); here=pathlib.Path(__file__).resolve().parent
pin='c229692045465a76233f9fba9197fb22bbfb3694'
assert subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()==pin
p=root/'Simulator/Modules/CollisionDetector/ClothContactDetector.cpp'
raw=p.read_bytes();blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
assert blob=='2ca1cd78d08a89aa6efcaa97614a071a4aacb2d9',('unexpected source',blob)
s=raw.decode();anchor='bool GAIA::ClothContactDetector::contactQueryVF('
assert s.count(anchor)==1
s=s.replace(anchor,'#include "kyoto_gaia_bridge.hpp"\n\n'+anchor)
for kind,name in enumerate(('targetMeshFacesScene','targetMeshVerticesScene','targetMeshEdgesScene')):
    call=f'rtcPointQuery({name}, &query, &context, nullptr, (void*)pResult);'
    assert s.count(call)==1,(name,s.count(call))
    s=s.replace(call,f'if (!kyoto_gaia::dispatch({kind}, this, query, context, pResult))\n\t\t{call}')
if args.solver_order:
    # Keep VF arrays intact: face contact links index their original order.
    keys = {
        'targetMeshVerticesScene': 'p.contactVertexSideMeshId,p.contactVertexId,p.contactFaceSideMeshId,p.contactFaceId,int(p.primitiveType),p.primitiveId,int(p.closestPtType)',
        'targetMeshEdgesScene': 'p.contactMeshId1,p.contactEdgeId1,p.contactMeshId2,p.contactEdgeId2',
    }
    s = '#include <algorithm>\n#include <tuple>\n' + s
    for name, key in keys.items():
        call = f'rtcPointQuery({name}, &query, &context, nullptr, (void*)pResult);'
        assert s.count(call) == 1
        sort = ('\n\tauto key = [](const auto& p){return std::make_tuple(' + key +
                ');};\n\tstd::sort(pResult->contactPts.begin(), pResult->contactPts.end(),'
                '[&](const auto& a,const auto& b){return key(a)<key(b);});')
        s = s.replace(call, call + sort)
if args.snapshot_probe:
    update_anchor = 'void GAIA::ClothContactDetector::updateBVH(RTCBuildQuality sceneQuality)\n{'
    assert s.count(update_anchor) == 1
    s = s.replace(update_anchor, update_anchor + '\n\tkyoto_gaia::geometry_will_update(*this);')
bridge = 'gaia_bridge_snapshot.hpp' if args.snapshot_probe else 'gaia_bridge.hpp'
probe = 'gaia_probe_snapshot.inc' if args.snapshot_probe else ('gaia_probe_canonical.inc' if args.canonical_probe else 'gaia_probe.inc')
shutil.copy2(here/bridge,p.parent/'kyoto_gaia_bridge.hpp')
if args.snapshot_probe:
    shutil.copy2(here/'replay_snapshot.hpp',p.parent/'replay_snapshot.hpp')
p.write_text(s+'\n'+(here/probe).read_text())
print('Patched only original detector translation unit; all original callbacks retained.')
