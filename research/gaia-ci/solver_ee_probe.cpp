#include <CollisionDetector/ClothContactDetector.h>
#include <Parallelization/CPUParallelization.h>
#include <tbb/global_control.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <iostream>
#include <cmath>
#include <stdexcept>
namespace kyoto_gaia {
void begin_solver_ee(GAIA::ClothContactDetector&,std::size_t);
void end_solver_ee();
void abort_solver_ee() noexcept;
}
using namespace GAIA;
using Clock=std::chrono::steady_clock;
using Results=std::vector<std::vector<ClothEEContactQueryResult>>;
static Results make_results(ClothContactDetector& d){
 Results r(d.numSimMeshes);for(int m=0;m<d.numSimMeshes;++m)r[m].resize(d.targetMeshes[m]->numEdges());return r;
}
static void run(ClothContactDetector& d,Results& r,bool replacement){
 if(replacement)kyoto_gaia::begin_solver_ee(d,d.numSimMeshes);
 try{for(int m=0;m<d.numSimMeshes;++m)cpu_parallel_for(0,int(r[m].size()),[&](int i){d.contactQueryEE(m,i,&r[m][i]);});}
 catch(...){if(replacement)kyoto_gaia::abort_solver_ee();throw;}
 if(replacement)kyoto_gaia::end_solver_ee();
}
static std::string payload(Results& r){
 std::ostringstream o;o<<std::setprecision(17);
 for(size_t m=0;m<r.size();++m)for(size_t i=0;i<r[m].size();++i){auto& x=r[m][i];o<<m<<','<<i<<','<<x.found<<','<<x.minDisToPrimitives<<','<<x.contactPts.size()<<'\n';
 for(auto& p:x.contactPts){o<<p.contactMeshId1<<','<<p.contactEdgeId1<<','<<p.contactMeshId2<<','<<p.contactEdgeId2<<','<<p.d<<','<<p.mu1<<','<<p.mu2;for(int k=0;k<3;++k)o<<','<<p.c1(k)<<','<<p.c2(k);o<<'\n';}}
 return o.str();
}
int main(int argc,char** argv){try{
 if(argc!=5)throw std::runtime_error("usage: solver_ee_probe A.obj B.obj sim_count out.csv");
 std::vector<TriMeshFEM::SharedPtr> meshes;for(int i=1;i<=2;++i){auto p=std::make_shared<TriMeshParams>();p->path=argv[i];auto m=std::make_shared<TriMeshFEM>();m->initialize(p,true);meshes.push_back(m);}
 auto p=std::make_shared<ClothContactDetectorParameters>();p->maxQueryDis=.12f;p->supportFVQuery=true;ClothContactDetector d(p);d.initialize(meshes,std::stoi(argv[3]));
 std::vector<TVerticesMat> original;for(auto& m:meshes)original.emplace_back(m->positions());
 std::ofstream out(argv[4]);out<<"frame,workers,rep,baseline_ms,replacement_ms,exact\n";
 for(int f=0;f<8;++f){for(size_t m=0;m<meshes.size();++m){meshes[m]->positions()=original[m];for(int i=0;i<meshes[m]->numVertices();++i)meshes[m]->vertex(i)(2)+=.005f*f*std::sin(float(i+m));meshes[m]->updated=true;}d.updateBVH();
 for(int workers:{1,2,4,8}){tbb::global_control control(tbb::global_control::max_allowed_parallelism,workers);auto a=make_results(d),aa=make_results(d),b=make_results(d);run(d,a,false);run(d,aa,false);run(d,b,true);auto expected=payload(a);if(expected!=payload(aa)||expected!=payload(b))throw std::runtime_error("EE scope parity failure");
 for(int rep=0;rep<4;++rep){auto measure=[&](bool repl){auto r=make_results(d);auto t=Clock::now();run(d,r,repl);auto end=Clock::now();if(payload(r)!=expected)throw std::runtime_error("timed EE payload mismatch");return std::chrono::duration<double,std::milli>(end-t).count();};double a_ms,b_ms;if((f+rep)%2==0){a_ms=measure(false);b_ms=measure(true);}else{b_ms=measure(true);a_ms=measure(false);}out<<f<<','<<workers<<','<<rep<<','<<a_ms<<','<<b_ms<<",1\n";}
 std::cout<<"EE_SCOPE_PARITY "<<f<<' '<<workers<<std::endl;}}
 return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
