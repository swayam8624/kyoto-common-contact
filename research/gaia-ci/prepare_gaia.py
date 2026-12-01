#!/usr/bin/env python3
"""Patch only the pinned Gaia detector, in a disposable checkout."""
import hashlib,pathlib,subprocess,sys,shutil
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('root')
parser.add_argument('--canonical-probe', action='store_true')
parser.add_argument('--solver-order', action='store_true', help='Sort actual FV/EE detector results, not just probe output')
parser.add_argument('--snapshot-probe', action='store_true')
parser.add_argument('--vbd-hook', action='store_true', help='Patch actual VBD EE batch; no diagnostic main')
parser.add_argument('--deterministic-vbd', action='store_true', help='Independent solver determinism control; canonical face-link accumulation and race-free refresh flag')
args=parser.parse_args()
if args.deterministic_vbd and not args.vbd_hook:
    parser.error('--deterministic-vbd requires --vbd-hook')
if args.vbd_hook:
    args.snapshot_probe=True
    args.solver_order=True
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
        if args.vbd_hook:
            # Explicit uncanonicalized Embree control; never enabled for replacement.
            sort = "\n\tif (!std::getenv(\"KYOTO_VBD_RAW_ORDER\")) {" + sort + "\n\t}"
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
p.write_text(s if args.vbd_hook else s+'\n'+(here/probe).read_text())
if args.vbd_hook:
    v=root/'Simulator/Modules/VBDCloth/VBDClothPhysics.cpp'
    src=v.read_text()
    marker='void GAIA::VBDClothSimulationFramework::applyCollisionDetection()'
    start=src.index(marker)
    a=src.index('// only do ee collision detection if the mesh is simulated',start)
    b=src.index('\n\tfor (size_t iMesh = 0; iMesh < baseTriMeshesForSimulation.size(); iMesh++)',a)
    c=src.index('\n\tfor (size_t iMesh = 0; iMesh < baseTriMeshesForSimulation.size(); iMesh++)',b+1)
    assert src[b:c].count('pClothContactDetector->contactQueryEE(')==1
    src=src[:b]+'\n\t{\n\t\tkyoto_gaia::SolverEEScope kyotoScope(*pClothContactDetector, baseTriMeshesForSimulation.size());'+src[b:c]+'\n\t\tkyotoScope.finish();\n\t}'+src[c:]
    declaration = """
#include <cstdlib>
#include <stdexcept>
namespace kyoto_gaia {
bool select_solver_ee(GAIA::ClothContactDetector&, std::size_t);
void begin_solver_ee(GAIA::ClothContactDetector&, std::size_t);
void end_solver_ee();
void abort_solver_ee() noexcept;
struct SolverEEScope {
    bool enabled;
    SolverEEScope(GAIA::ClothContactDetector& d, std::size_t n)
        : enabled(std::getenv("KYOTO_VBD_EE_SNAPSHOT") != nullptr) {
        if(enabled && std::getenv("KYOTO_VBD_RAW_ORDER")) throw std::runtime_error("raw order is a baseline-only control");
        if(std::getenv("KYOTO_VBD_EE_ADAPTIVE")) {
            if(!enabled)throw std::runtime_error("adaptive EE requires snapshot scope");
            enabled=select_solver_ee(d,n);
        }
        if(enabled) begin_solver_ee(d,n);
    }
    void finish(){if(enabled){enabled=false;end_solver_ee();}}
    ~SolverEEScope(){if(enabled) abort_solver_ee();}
    SolverEEScope(const SolverEEScope&)=delete;
    SolverEEScope& operator=(const SolverEEScope&)=delete;
};
}
"""
    anchor='using namespace GAIA;'
    assert src.count(anchor)==1
    src=src.replace(anchor,anchor+'\n'+declaration)
    if args.deterministic_vbd:
        # The original VF callbacks append face links concurrently. Canonicalize
        # only the reverse links after all workers join; never reorder the VF
        # payload itself because contactId indexes it.
        marker='// only do ee collision detection if the mesh is simulated'
        start=src.index('void GAIA::VBDClothSimulationFramework::applyCollisionDetection()')
        pos=src.index(marker,start)
        src=src[:pos]+'''// Deterministic reverse-link accumulation; shared by every arm.
    for(size_t m=0;m<triMeshesAll.size();++m) {
        const auto n=getMesh(m).numFaces();
        cpu_parallel_for(0,n,[&](int f) {
            auto& links=pClothContactDetector->getFaceContactInfo(m,f);
            if(links.size()<2)return;
            std::vector<FVContactInfo> ordered;
            ordered.reserve(links.size());
            for(size_t j=0;j<links.size();++j)ordered.push_back(links[j]);
            std::sort(ordered.begin(),ordered.end(),[](const auto& a,const auto& b){
                return std::tie(a.meshIdVSide,a.vertexId,a.contactId) <
                       std::tie(b.meshIdVSide,b.vertexId,b.contactId);
            });
            for(size_t j=0;j<ordered.size();++j)links[j]=ordered[j];
        });
    }
    '''+src[pos:]
        src='#include <algorithm>\n#include <tuple>\n'+src
        # A false truncation from a later worker must not cancel a true request.
        for flag in ('truncationNeeded','truncationHappened'):
            old='collisionDetectionRequired = '+flag+';'
            assert src.count(old)==1
            src=src.replace(old,'if ('+flag+') collisionDetectionRequired.store(true, std::memory_order_relaxed);')
        h=v.with_suffix('.h')
        hs=h.read_text()
        old='bool collisionDetectionRequired = true;'
        assert hs.count(old)==1
        h.write_text('#include <atomic>\n'+hs.replace(old,'std::atomic<bool> collisionDetectionRequired{true};'))
    v.write_text(src)

print('Patched only original detector translation unit; all original callbacks retained.')
