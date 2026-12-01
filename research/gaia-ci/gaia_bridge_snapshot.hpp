#pragma once
// Included inside the pinned Gaia detector .cpp, after its existing callbacks.
// This diagnostic adapter batches the original RTCPointQuery arguments. It never
// replaces the closest-feature tests, topology filters, or contact callbacks.
#include <dlfcn.h>
#include <atomic>
#include <tbb/global_control.h>
#include <iostream>
#include "replay_snapshot.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <limits>
#include <stdexcept>
#include <utility>
#include <vector>
namespace kyoto_gaia {
using Box=std::array<double,6>;
using Id=std::pair<unsigned,unsigned>;
using Make=void*(*)();using Drop=void(*)(void*);
using Run=int(*)(void*,const double*,size_t,const double*,size_t,int,double,const unsigned**,size_t*,unsigned*,unsigned*);
struct Selector {
    void* lib=nullptr; void* ctx[3]={}; Drop drop=nullptr; Run run=nullptr;
    Selector(){const char* p=std::getenv("KYOTO_SELECTOR_LIBRARY");if(!p)throw std::runtime_error("missing KYOTO_SELECTOR_LIBRARY");
        lib=dlopen(p,RTLD_NOW|RTLD_LOCAL);if(!lib)throw std::runtime_error(dlerror());
        auto make=reinterpret_cast<Make>(dlsym(lib,"make"));drop=reinterpret_cast<Drop>(dlsym(lib,"drop"));run=reinterpret_cast<Run>(dlsym(lib,"run"));
        if(!make||!drop||!run)throw std::runtime_error("missing selector API");for(auto& c:ctx)if(!(c=make()))throw std::runtime_error("selector initialization failed");}
    ~Selector(){if(drop)for(auto c:ctx)if(c)drop(c);if(lib)dlclose(lib);}
    Selector(const Selector&)=delete;Selector& operator=(const Selector&)=delete;
    std::vector<std::vector<Id>> query(int kind,const std::vector<Box>& a,const std::vector<Box>& b,const std::vector<Id>& ids){
        const unsigned* out=nullptr;size_t n=0;unsigned path=0,hit=0;
        // C ABI uses a flat six-double array. Copy explicitly instead of relying on array layout.
        std::vector<double> af,bf;af.reserve(a.size()*6);bf.reserve(b.size()*6);
        for(auto& x:a)af.insert(af.end(),x.begin(),x.end());for(auto& x:b)bf.insert(bf.end(),x.begin(),x.end());
        if(run(ctx[kind],af.data(),a.size(),bf.data(),b.size(),6,.016,&out,&n,&path,&hit))throw std::runtime_error("selector failed");
        std::vector<std::vector<Id>> result(a.size());for(size_t k=0;k<n;++k){auto i=out[2*k],j=out[2*k+1];if(i>=a.size()||j>=ids.size())throw std::runtime_error("invalid candidate index");result[i].push_back(ids[j]);}return result;}
};
struct Request {int mesh,id;Box bounds;};
static Box query_box(const RTCPointQuery& q){
    Box b{};const float p[3]={q.x,q.y,q.z};
    if(!std::isfinite(q.radius)||q.radius<0)throw std::runtime_error("invalid Gaia query radius");
    // Conservative cube around the actual original float-radius query.
    for(int k=0;k<3;++k){b[k]=std::nextafter(double(p[k])-double(q.radius),-std::numeric_limits<double>::infinity());b[k+3]=std::nextafter(double(p[k])+double(q.radius),std::numeric_limits<double>::infinity());}return b;
}
static int phase=0; // 0 original, 1 capture requests, 2 replay original callbacks
static std::array<std::vector<Request>,3> requests;
static std::array<std::vector<std::vector<Id>>,3> candidates;
static std::array<size_t,3> cursor{};
static GAIA::ClothContactDetector* prepared_detector=nullptr;
static std::uint64_t geometry_epoch=0, prepared_epoch=0;
static void geometry_will_update(GAIA::ClothContactDetector&){
    if(phase!=0)throw std::runtime_error("geometry update during active candidate phase");
    ++geometry_epoch;prepared_detector=nullptr;
}
static void capture(){prepared_detector=nullptr;for(auto& r:requests)r.clear();cursor.fill(0);phase=1;}
static void prepare(GAIA::ClothContactDetector& detector,Selector& selector){
    if(phase!=1)throw std::runtime_error("invalid capture phase");
    for(int kind=0;kind<3;++kind){std::vector<Box> a,b;std::vector<Id> ids;
        if(requests[kind].empty()){candidates[kind].clear();continue;}
        for(auto& q:requests[kind])a.push_back(q.bounds);
        for(unsigned mi=0;mi<detector.targetMeshes.size();++mi){auto& m=*detector.targetMeshes[mi];
            const int count=kind==0?m.numFaces():kind==1?m.numVertices():m.numEdges();
            for(int i=0;i<count;++i){int v[3]={i,i,i};int nv=1;
                if(kind==0){nv=3;for(int k=0;k<3;++k)v[k]=m.facePosVId(i,k);}else if(kind==2){nv=2;auto& e=m.pTopology->edgeInfos[i];v[0]=e.eV1;v[1]=e.eV2;}
                Box x{};for(int k=0;k<3;++k){x[k]=x[k+3]=double(m.vertex(v[0])(k));for(int j=1;j<nv;++j){double z=m.vertex(v[j])(k);x[k]=std::min(x[k],z);x[k+3]=std::max(x[k+3],z);}}
                b.push_back(x);ids.emplace_back(mi,unsigned(i));}}
        candidates[kind]=selector.query(kind,a,b,ids);
    }prepared_detector=&detector;prepared_epoch=geometry_epoch;cursor.fill(0);phase=2;
}
static void finish(){if(phase!=2)throw std::runtime_error("invalid replay phase");for(int k=0;k<3;++k)if(cursor[k]!=requests[k].size())throw std::runtime_error("incomplete replay");phase=0;}
// Experimental scope: exactly one detector, unchanged geometry, joined readers.
static kyoto_gaia_replay::EpochStore replay_store;
static std::shared_ptr<const kyoto_gaia_replay::Snapshot> active_snapshot;
static GAIA::ClothContactDetector* active_detector=nullptr;
static void begin_snapshot(GAIA::ClothContactDetector& d){
    if(phase!=0 || active_snapshot)throw std::runtime_error("invalid snapshot start");
    if(prepared_detector!=&d || prepared_epoch!=geometry_epoch)throw std::runtime_error("stale or absent prepared candidates");
    std::vector<std::pair<kyoto_gaia_replay::Key,kyoto_gaia_replay::Candidates>> entries;
    for(int k=0;k<3;++k)for(size_t i=0;i<requests[k].size();++i){
        auto& r=requests[k][i];entries.push_back({{k,r.mesh,r.id,r.bounds},candidates[k][i]});
    }
    auto e=replay_store.invalidate();
    if(!replay_store.publish(e,std::make_shared<const kyoto_gaia_replay::Snapshot>(std::move(entries))))throw std::runtime_error("snapshot publish failed");
    active_snapshot=replay_store.acquire(e);active_detector=&d;phase=3;
}
static void end_snapshot(){
    if(phase!=3)throw std::runtime_error("invalid snapshot end");
    phase=0;active_detector=nullptr;active_snapshot.reset();replay_store.invalidate();
}
// External entry points used only at the joined, fixed-geometry VBD batch.
// Dense EE query slots for a joined, fixed-geometry solver batch.
static std::vector<std::size_t> solver_offsets;
static void begin_indexed_ee(GAIA::ClothContactDetector& d) {
    if(phase!=0 || prepared_detector!=&d || prepared_epoch!=geometry_epoch)
        throw std::runtime_error("invalid indexed EE state");
    solver_offsets.assign(std::size_t(d.numSimMeshes)+1,0);
    for(int m=0;m<d.numSimMeshes;++m)
        solver_offsets[m+1]=solver_offsets[m]+d.targetMeshes[m]->numEdges();
    if(solver_offsets.back()!=requests[2].size() || candidates[2].size()!=requests[2].size())
        throw std::runtime_error("indexed EE domain mismatch");
    for(int m=0;m<d.numSimMeshes;++m)
        for(std::size_t i=solver_offsets[m];i<solver_offsets[m+1];++i)
            if(requests[2][i].mesh!=m || requests[2][i].id!=int(i-solver_offsets[m]))
                throw std::runtime_error("indexed EE order mismatch");
    active_detector=&d;phase=4;
}
static bool solver_batch=false;
static std::size_t solver_expected=0;
static std::atomic<std::size_t> solver_seen{0}, solver_candidates{0}, solver_contacts{0};
// Frozen pilot-trained policy. The held-out experiment must not tune these thresholds.
bool select_solver_ee(GAIA::ClothContactDetector& d, std::size_t simulated_meshes) {
    if(phase!=0 || simulated_meshes!=std::size_t(d.numSimMeshes))
        throw std::runtime_error("invalid adaptive EE scope");
    if(!std::getenv("KYOTO_VBD_EE_INDEXED"))
        throw std::runtime_error("adaptive EE requires indexed replay");
    std::size_t queries=0;
    for(std::size_t m=0;m<simulated_meshes;++m)
        queries+=d.targetMeshes[m]->numEdges();
    const auto workers=tbb::global_control::active_value(tbb::global_control::max_allowed_parallelism);
    const bool use_indexed=queries >= (workers==1 ? 300u : 700u);
    // One receipt per joined batch, never emitted from concurrent callbacks.
    std::cout<<"KYOTO_VBD_EE_ROUTE "<<int(use_indexed)<<' '<<queries<<' '<<workers<<'\n';
    return use_indexed;
}
void begin_solver_ee(GAIA::ClothContactDetector& d, std::size_t simulated_meshes){
    if(phase!=0 || simulated_meshes!=std::size_t(d.numSimMeshes))throw std::runtime_error("invalid solver EE batch");
    static Selector selector;
    try {
        capture();
        for(std::size_t m=0;m<simulated_meshes;++m)
            for(int i=0;i<d.targetMeshes[m]->numEdges();++i){
                GAIA::ClothEEContactQueryResult r;d.contactQueryEE(m,i,&r);
            }
        prepare(d,selector);
        // Capture and selection have no callbacks to replay until workers begin.
        phase=0;
        if(std::getenv("KYOTO_VBD_EE_INDEXED"))begin_indexed_ee(d);
        else begin_snapshot(d);
        solver_expected=requests[2].size();
        solver_seen.store(0,std::memory_order_relaxed);
        solver_candidates.store(0,std::memory_order_relaxed);
        solver_contacts.store(0,std::memory_order_relaxed);
        solver_batch=true;
    }catch(...){phase=0;prepared_detector=nullptr;throw;}
}
void abort_solver_ee() noexcept {
    solver_batch=false;
    if(phase==3)end_snapshot();
    else if(phase==4){phase=0;active_detector=nullptr;solver_offsets.clear();}
}
void end_solver_ee(){
    const auto seen=solver_seen.load(std::memory_order_relaxed);
    const auto count=solver_candidates.load(std::memory_order_relaxed);
    const auto contacts=solver_contacts.load(std::memory_order_relaxed);
    abort_solver_ee();
    if(!solver_expected || seen!=solver_expected)throw std::runtime_error("incomplete solver EE snapshot batch");
    std::cout<<"KYOTO_VBD_EE_BATCH "<<seen<<' '<<count<<' '<<contacts<<std::endl;
}
template<class Result>static bool dispatch(int kind,GAIA::ClothContactDetector* d,RTCPointQuery& query,RTCPointQueryContext& context,Result* result){
    if(!phase)return false;auto box=query_box(query);
    if(phase==1){requests[kind].push_back({int(result->queryMeshId),int(result->queryPrimitiveId),box});return true;}
    const std::vector<Id>* selected=nullptr;
    if(phase==4){
        const int m=int(result->queryMeshId), e=int(result->queryPrimitiveId);
        if(kind!=2 || d!=active_detector || m<0 || m>=d->numSimMeshes || e<0 ||
           std::size_t(e)>=solver_offsets[m+1]-solver_offsets[m])
            throw std::runtime_error("invalid indexed EE query");
        const auto i=solver_offsets[m]+std::size_t(e);
        const auto& r=requests[2][i];
        if(r.mesh!=m || r.id!=e || r.bounds!=box)throw std::runtime_error("indexed EE query changed");
        selected=&candidates[2][i];
    }else if(phase==3){
        if(d!=active_detector || !active_snapshot)throw std::runtime_error("snapshot detector mismatch");
        selected=active_snapshot->find({kind,int(result->queryMeshId),int(result->queryPrimitiveId),box});
        if(!selected)throw std::runtime_error("snapshot query missing");
    }else{
        const size_t i=cursor[kind]++;if(i>=requests[kind].size())throw std::runtime_error("extra query");auto& r=requests[kind][i];
        if(r.mesh!=result->queryMeshId||r.id!=result->queryPrimitiveId||r.bounds!=box)throw std::runtime_error("query changed between capture and replay");
        selected=&candidates[kind][i];
    }
    for(auto p:*selected){RTCPointQueryFunctionArguments args{};args.query=&query;args.context=&context;args.userPtr=result;args.geomID=p.first;args.primID=p.second;args.similarityScale=1.f;
        auto* mesh=d->targetMeshes[p.first].get();bool changed=false;
        if(kind==0){if(p.first>=unsigned(d->numSimMeshes))changed=triMeshVFRadiusQueryWithTopologyFilteringAndFaceMinDisCaculatingFuncCollider(&args);
            else if(!mesh->sewingVertices.empty())changed=triMeshVFRadiusQueryWithTopologyFilteringAndFaceMinDisCaculatingFuncWithSewing(&args);
            else changed=triMeshVFRadiusQueryWithTopologyFilteringAndFaceMinDisCaculatingFunc(&args);}
        else if(kind==1)changed=triMeshFVRadiusQueryWithTopologyFilteringFunc(&args);
        else changed=mesh->sewingVertices.empty()?triMeshEdgeContactQueryFunc(&args):triMeshEdgeContactQueryFuncWithSewing(&args);
        if(changed||query_box(query)!=box)throw std::runtime_error("unsupported shrinking radius");}
    if(solver_batch && kind==2 && (phase==3 || phase==4)){
        solver_seen.fetch_add(1,std::memory_order_relaxed);
        solver_candidates.fetch_add(selected->size(),std::memory_order_relaxed);
        solver_contacts.fetch_add(result->contactPts.size(),std::memory_order_relaxed);
    }
    return true;
}
}
