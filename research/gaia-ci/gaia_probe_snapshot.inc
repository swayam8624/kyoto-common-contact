// Appended to the original detector translation unit by prepare_gaia.py.
#include <chrono>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <tuple>
#include <thread>
#include <exception>
namespace {
using namespace GAIA;
using Clock=std::chrono::steady_clock;
static void vector_out(std::ostream& o,const Vec3& v){for(int k=0;k<3;++k)o<<','<<v(k);}
static void vf_out(std::ostream& o,int kind,int m,int i,ClothVFContactQueryResult& r){
    o<<"Q,"<<kind<<','<<m<<','<<i<<','<<r.found<<','<<r.minDisToPrimitives<<','<<r.contactPts.size()<<'\n';
    for(size_t j=0;j<r.contactPts.size();++j){auto& p=r.contactPts[j];o<<"VF,"<<kind<<','<<m<<','<<i<<','<<p.contactVertexSideMeshId<<','<<p.contactVertexId<<','<<p.contactFaceSideMeshId<<','<<p.contactFaceId<<','<<int(p.closestPtType)<<','<<int(p.primitiveType)<<','<<p.primitiveId<<','<<p.d;vector_out(o,p.contactPoint);vector_out(o,p.contactPointNormal);vector_out(o,p.barycentrics);o<<'\n';}}
static void ee_out(std::ostream& o,int m,int i,ClothEEContactQueryResult& r){
    o<<"Q,2,"<<m<<','<<i<<','<<r.found<<','<<r.minDisToPrimitives<<','<<r.contactPts.size()<<'\n';
    for(size_t j=0;j<r.contactPts.size();++j){auto& p=r.contactPts[j];o<<"EE,"<<m<<','<<i<<','<<p.contactMeshId1<<','<<p.contactEdgeId1<<','<<p.contactMeshId2<<','<<p.contactEdgeId2<<','<<p.d<<','<<p.mu1<<','<<p.mu2;vector_out(o,p.c1);vector_out(o,p.c2);o<<'\n';}}
// Optional solver-facing output order contract; VF is untouched because face links
// contain indices into that array. Both baseline and replacement use this policy.
static bool canonical_order(){return std::getenv("KYOTO_CANONICAL_ORDER")!=nullptr;}
static void order_fv(ClothVFContactQueryResult& r){
    if(!canonical_order())return;
    auto key=[](const auto& p){return std::make_tuple(p.contactVertexSideMeshId,p.contactVertexId,p.contactFaceSideMeshId,p.contactFaceId,int(p.primitiveType),p.primitiveId,int(p.closestPtType));};
    std::sort(r.contactPts.begin(),r.contactPts.end(),[&](const auto& a,const auto& b){return key(a)<key(b);});
}
static void order_ee(ClothEEContactQueryResult& r){
    if(!canonical_order())return;
    auto key=[](const auto& p){return std::make_tuple(p.contactMeshId1,p.contactEdgeId1,p.contactMeshId2,p.contactEdgeId2);};
    std::sort(r.contactPts.begin(),r.contactPts.end(),[&](const auto& a,const auto& b){return key(a)<key(b);});
}
static void query_all(ClothContactDetector& d,std::ostream* o,int workers=1){
    if(workers<1 || workers>8)throw std::runtime_error("invalid worker count");
    if(workers>1 && kyoto_gaia::phase!=0 && kyoto_gaia::phase!=3)throw std::runtime_error("parallel mutable replay forbidden");
    for(int m=0;m<d.numSimMeshes;++m){auto& mesh=*d.targetMeshes[m];
        for(int i=0;i<mesh.numVertices();++i){ClothVFContactQueryResult r;d.contactQueryVF(m,i,&r);if(o)vf_out(*o,0,m,i,r);}
        for(int i=0;i<mesh.numFaces();++i){ClothVFContactQueryResult r;d.contactQueryFV(m,i,&r);order_fv(r);if(o)vf_out(*o,1,m,i,r);}
        // Only EE queries are parallelized; VF maintains indexed face-link order.
        if(workers>1){
            const int n=mesh.numEdges();
            std::vector<std::string> records(o?n:0);
            std::vector<std::exception_ptr> errors(workers);
            std::vector<std::thread> threads;
            for(int w=0;w<workers;++w)threads.emplace_back([&,w]{
                try{for(int i=w;i<n;i+=workers){
                    ClothEEContactQueryResult r;d.contactQueryEE(m,i,&r);order_ee(r);
                    if(o){std::ostringstream out;out<<std::setprecision(17);ee_out(out,m,i,r);records[i]=out.str();}
                }}catch(...){errors[w]=std::current_exception();}
            });
            for(auto& worker:threads)worker.join();
            for(auto& error:errors)if(error)std::rethrow_exception(error);
            if(o)for(auto& record:records)*o<<record;
        }else{
            for(int i=0;i<mesh.numEdges();++i){ClothEEContactQueryResult r;d.contactQueryEE(m,i,&r);order_ee(r);if(o)ee_out(*o,m,i,r);}
        }
    }
    if(o)for(unsigned m=0;m<d.targetMeshes.size();++m)for(int i=0;i<d.targetMeshes[m]->numFaces();++i){auto& links=d.getFaceContactInfo(m,i);*o<<"F,"<<m<<','<<i<<','<<d.getFaceMinDis(m,i)<<','<<links.size()<<'\n';for(size_t j=0;j<links.size();++j){auto& p=links[j];*o<<"L,"<<m<<','<<i<<','<<p.meshIdVSide<<','<<p.vertexId<<','<<p.contactId<<'\n';}}
}
}
int main(int argc,char** argv){
    try{if(argc!=5)throw std::runtime_error("usage: gaia_probe meshA.obj meshB.obj sim_count output_prefix");
        std::vector<GAIA::TriMeshFEM::SharedPtr> meshes;
        for(int i=1;i<=2;++i){auto p=std::make_shared<GAIA::TriMeshParams>();p->path=argv[i];auto m=std::make_shared<GAIA::TriMeshFEM>();m->initialize(p,true);if(!m->numFaces())throw std::runtime_error("empty mesh");meshes.push_back(m);}
        auto p=std::make_shared<GAIA::ClothContactDetectorParameters>();p->maxQueryDis=.12f;p->supportFVQuery=true;
        GAIA::ClothContactDetector d(p);d.initialize(meshes,std::stoi(argv[3]));kyoto_gaia::Selector sel;
        std::string prefix=argv[4];std::ofstream timing(prefix+".csv");timing<<"frame,baseline_query_ms,kyoto_capture_batch_replay_ms,strict_equal\n";bool all=true;
        std::ofstream scaling(prefix+"_scaling.csv");
        scaling<<"frame,measurement,workers,repetition,baseline_ms,snapshot_ms,publication_ms\\n";
        std::vector<GAIA::TVerticesMat> original;for(auto& m:meshes)original.emplace_back(m->positions());
        for(int f=0;f<8;++f){for(size_t m=0;m<meshes.size();++m){meshes[m]->positions()=original[m];for(int i=0;i<meshes[m]->numVertices();++i)meshes[m]->vertex(i)(2)+=.005f*f*std::sin(float(i+m));meshes[m]->updated=true;}d.updateBVH();
            bool stale_rejected=false;
            try{kyoto_gaia::begin_snapshot(d);}catch(const std::runtime_error&){stale_rejected=true;}
            if(!stale_rejected)throw std::runtime_error("stale snapshot accepted after geometry update");
            std::ostringstream a,b,aa;a<<std::setprecision(17);b<<std::setprecision(17);aa<<std::setprecision(17);
            d.resetFaceContactInfo();auto t=Clock::now();query_all(d,nullptr);auto t1=Clock::now();
            d.resetFaceContactInfo();kyoto_gaia::capture();auto t2=Clock::now();query_all(d,nullptr);kyoto_gaia::prepare(d,sel);d.resetFaceContactInfo();query_all(d,nullptr);kyoto_gaia::finish();auto t3=Clock::now();
            // Untimed full-payload audit. Do not run a second selector build here.
            d.resetFaceContactInfo();query_all(d,&a);d.resetFaceContactInfo();query_all(d,&aa);if(a.str()!=aa.str())throw std::runtime_error("baseline A/A control differs");d.resetFaceContactInfo();kyoto_gaia::phase=2;kyoto_gaia::cursor.fill(0);query_all(d,&b);kyoto_gaia::finish();
            // Matched worker counts and untimed payload checks. Geometry stays fixed.
            // Timings include thread creation and canonical detector order, but not
            // BVH updates, snapshot publication, capture or candidate selection.
            auto p0=Clock::now();kyoto_gaia::begin_snapshot(d);auto p1=Clock::now();
            bool update_rejected=false;
            try{d.updateBVH();}catch(const std::runtime_error&){update_rejected=true;}
            kyoto_gaia::end_snapshot();
            if(!update_rejected)throw std::runtime_error("geometry update accepted during replay");
            std::cout<<"frame "<<f<<" geometry epoch guards passed"<<std::endl;
            scaling<<f<<",publish_only,0,0,,,"<<std::chrono::duration<double,std::milli>(p1-p0).count()<<std::endl;
            for(int workers:{1,2,4,8}){
                std::ostringstream baseline_parallel,replay_parallel;
                baseline_parallel<<std::setprecision(17);replay_parallel<<std::setprecision(17);
                d.resetFaceContactInfo();query_all(d,&baseline_parallel,workers);
                if(baseline_parallel.str()!=a.str())throw std::runtime_error("parallel baseline differs from sequential baseline");
                d.resetFaceContactInfo();kyoto_gaia::begin_snapshot(d);
                query_all(d,&replay_parallel,workers);kyoto_gaia::end_snapshot();
                if(replay_parallel.str()!=b.str())throw std::runtime_error("snapshot replay differs from sequential replay");
                // Alternating A/B and B/A controls order effects. No serialization
                // is included in the timed passes; face-contact reset is excluded.
                auto run_ms=[&](bool use_snapshot){
                    d.resetFaceContactInfo();
                    if(use_snapshot)kyoto_gaia::begin_snapshot(d);
                    auto start=Clock::now();query_all(d,nullptr,workers);auto stop=Clock::now();
                    if(use_snapshot)kyoto_gaia::end_snapshot();
                    return std::chrono::duration<double,std::milli>(stop-start).count();
                };
                for(int rep=0;rep<4;++rep){
                    double baseline_ms,replay_ms;
                    if((f+rep)%2==0){baseline_ms=run_ms(false);replay_ms=run_ms(true);}
                    else{replay_ms=run_ms(true);baseline_ms=run_ms(false);}
                    scaling<<f<<",matched_query,"<<workers<<','<<rep<<','<<baseline_ms<<','<<replay_ms<<','<<std::endl;
                }
                std::cout<<"frame "<<f<<" workers "<<workers<<" baseline and snapshot parity 1"<<std::endl;
                if(workers==4)std::cout<<"frame "<<f<<" four-worker EE snapshot parity 1"<<std::endl;
            }
            std::ofstream(prefix+"_"+std::to_string(f)+"_baseline.txt")<<a.str();std::ofstream(prefix+"_"+std::to_string(f)+"_kyoto.txt")<<b.str();
            bool ok=a.str()==b.str();all&=ok;timing<<f<<','<<std::chrono::duration<double,std::milli>(t1-t).count()<<','<<std::chrono::duration<double,std::milli>(t3-t2).count()<<','<<ok<<'\n';std::cout<<"frame "<<f<<" strict parity "<<ok<<std::endl;
        }return all?0:2;
    }catch(const std::exception& e){std::cerr<<"FAIL: "<<e.what()<<'\n';return 1;}}
