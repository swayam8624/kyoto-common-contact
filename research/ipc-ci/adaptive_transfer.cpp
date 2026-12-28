#include "adaptive_ipc.hpp"
#include <array>
#include <random>
#include <numeric>
#include <ipc/broad_phase/brute_force.hpp>
#include <ipc/broad_phase/lbvh.hpp>
#include <ipc/candidates/candidates.hpp>
#include <ipc/collisions/normal/normal_collisions.hpp>
#include <ipc/potentials/barrier_potential.hpp>
#include <tbb/global_control.h>
#include <chrono>
#include <cmath>
#include <iostream>
#include <set>
#include <iomanip>

using Clock=std::chrono::steady_clock;
template<class C> void equal(std::vector<C> a,std::vector<C> b){
    std::sort(a.begin(),a.end());std::sort(b.begin(),b.end());
    if(a!=b)throw std::runtime_error("candidate mismatch");
    if(std::adjacent_find(a.begin(),a.end())!=a.end())throw std::runtime_error("duplicate candidates");
}
template<class C> size_t check(ipc::BroadPhase& a,ipc::BroadPhase& b,ipc::BroadPhase& c,
                              void(ipc::BroadPhase::*method)(std::vector<C>&)const){
    std::vector<C> x,y,z;(a.*method)(x);(b.*method)(y);(c.*method)(z);
    equal(x,z);
    // LBVH rounds double bounds outward to float. Its extra conservative
    // candidates are permitted, but it must contain every exact overlap.
    std::sort(x.begin(),x.end());std::sort(y.begin(),y.end());
    if(!std::includes(y.begin(),y.end(),x.begin(),x.end()))
        throw std::runtime_error("LBVH missed exact candidate");
    return x.size();
}
int main(){try{
 std::cout<<std::setprecision(17);
 std::cout<<"size,workers,frame,swept,filter,rep,route,candidates,lbvh_ms,repeat_ms,kyoto_ms,adaptive_ms,ccd_safe,step,ipc_active,ogc_active,grad_max,hessian_max\n";
 std::mt19937 rng(891257);
 for(int n:{4,6,10,12})for(int workers:{1,2,4,8}){
  tbb::global_control limit(tbb::global_control::max_allowed_parallelism,workers);
  Eigen::MatrixXd V(2*n*n,3);std::vector<std::array<int,3>> tris;std::set<std::pair<int,int>> edges;
  for(int l=0;l<2;++l)for(int y=0;y<n;++y)for(int x=0;x<n;++x){
   int i=l*n*n+y*n+x;V.row(i)<<x*.25+l*.035,y*.25+l*.019,l*.075+.001*std::sin(x+y);
   if(x+1<n&&y+1<n){tris.push_back({i,i+1,i+n+1});tris.push_back({i,i+n+1,i+n});}
  }
  for(auto t:tris)for(int k=0;k<3;++k){auto i=t[k],j=t[(k+1)%3];edges.emplace(std::min(i,j),std::max(i,j));}
  Eigen::MatrixXi E(edges.size(),2),F(tris.size(),3);int i=0;
  for(auto e:edges){E.row(i++)<<e.first,e.second;}
  for(int j=0;j<int(tris.size());++j)F.row(j)<<tris[j][0],tris[j][1],tris[j][2];
  ipc::CollisionMesh mesh(V,E,F);
  ipc::BruteForce brute;ipc::LBVH base,repeat;KyotoIPC kyoto;AdaptiveKyotoIPC adaptive;
  for(int filter=0;filter<2;++filter)for(int f=0;f<6;++f)for(int swept=0;swept<2;++swept){
   Eigen::MatrixXd A=V,B=V;
   for(int j=n*n;j<A.rows();++j){A(j,0)+=.004*f;B(j,0)+=.004*f+.02;B(j,2)-=f%2?.13:.01;}
   auto pred=ipc::CollisionFilter([=](size_t a,size_t b){return !filter || (a/size_t(n*n)!=b/size_t(n*n));});
   brute.can_vertices_collide=pred;base.can_vertices_collide=pred;repeat.can_vertices_collide=pred;kyoto.can_vertices_collide=pred;adaptive.can_vertices_collide=pred;mesh.can_collide=pred;
   auto build=[&](ipc::BroadPhase& p){if(swept)p.build(A,B,E,F,.05);else p.build(A,E,F,.05);};
   build(brute);build(base);build(kyoto);
   size_t total=0;
   total+=check(brute,base,kyoto,&ipc::BroadPhase::detect_vertex_vertex_candidates);
   total+=check(brute,base,kyoto,&ipc::BroadPhase::detect_edge_vertex_candidates);
   total+=check(brute,base,kyoto,&ipc::BroadPhase::detect_edge_edge_candidates);
   total+=check(brute,base,kyoto,&ipc::BroadPhase::detect_face_vertex_candidates);
   total+=check(brute,base,kyoto,&ipc::BroadPhase::detect_edge_face_candidates);
   total+=check(brute,base,kyoto,&ipc::BroadPhase::detect_face_face_candidates);
   ipc::Candidates a,b,c,d;
   std::array<ipc::BroadPhase*,4> methods{&base,&repeat,&kyoto,&adaptive};
   std::array<ipc::Candidates*,4> outputs{&a,&b,&c,&d};
   auto run=[&](ipc::BroadPhase& p,ipc::Candidates& out){
       auto start=Clock::now();build(p);p.detect_collision_candidates(out);
       return std::chrono::duration<double,std::milli>(Clock::now()-start).count();
   };
   // Warm all four independent contexts symmetrically. Each subsequent arm
   // appears in every execution position once (balanced cyclic rotation).
   for(int k=0;k<4;++k)run(*methods[k],*outputs[k]);
   std::array<int,4> order{0,1,2,3};
   std::shuffle(order.begin(),order.end(),rng);
   const bool expected=V.rows()<=32 || (workers==1 && V.rows()<=128);
   ipc::Candidates oracle;build(brute);brute.detect_collision_candidates(oracle);
   std::array<std::array<double,4>,4> timings{};
   for(int rep=0;rep<4;++rep){
       for(int i=0;i<4;++i){int k=order[(i+rep)%4];timings[rep][k]=run(*methods[k],*outputs[k]);}
       if(adaptive.selected_kyoto()!=expected)throw std::runtime_error("route mismatch");
       equal(a.ee_candidates,b.ee_candidates);equal(a.fv_candidates,b.fv_candidates);
       equal(oracle.ee_candidates,c.ee_candidates);equal(oracle.fv_candidates,c.fv_candidates);
       if(expected){equal(c.ee_candidates,d.ee_candidates);equal(c.fv_candidates,d.fv_candidates);}
       else{equal(a.ee_candidates,d.ee_candidates);equal(a.fv_candidates,d.fv_candidates);}
   }
   for(auto p:outputs){std::sort(p->ee_candidates.begin(),p->ee_candidates.end());std::sort(p->fv_candidates.begin(),p->fv_candidates.end());}
   bool safe=true;double step=1;
   if(swept){safe=a.is_step_collision_free(mesh,A,B);step=a.compute_collision_free_stepsize(mesh,A,B);
    for(auto p:{&b,&c,&d})if(safe!=p->is_step_collision_free(mesh,A,B)||step!=p->compute_collision_free_stepsize(mesh,A,B))throw std::runtime_error("CCD mismatch");
    if(!std::isfinite(step)||step<0||step>1)throw std::runtime_error("invalid step");}
   // Actual upstream IPC and OGC contact assembly and barrier derivatives.
   // Both receive the same mesh and topology filtering through the upstream API.
   mesh.can_collide=pred;
   size_t active[2]={};double energy[2]={},grad_max=0,hessian_max=0;
   ipc::BarrierPotential barrier(.10,1.0);
   for(int type=0;type<2;++type){
      ipc::NormalCollisions ca,cb;
      auto set=type==0?ipc::NormalCollisions::CollisionSetType::IPC:ipc::NormalCollisions::CollisionSetType::OGC;
      ca.set_collision_set_type(set);cb.set_collision_set_type(set);
      ca.build(mesh,A,.10,0,&base);cb.build(mesh,A,.10,0,&adaptive);
      if(ca.size()!=cb.size()||ca.empty())throw std::runtime_error("active contact mismatch or vacuous case");
      active[type]=ca.size();
      double ea=barrier(ca,mesh,A),eb=barrier(cb,mesh,A);
      auto ga=barrier.gradient(ca,mesh,A),gb=barrier.gradient(cb,mesh,A);
      Eigen::MatrixXd ha=barrier.hessian(ca,mesh,A),hb=barrier.hessian(cb,mesh,A);
      if(!std::isfinite(ea)||!std::isfinite(eb)||!ga.allFinite()||!gb.allFinite()||!ha.allFinite()||!hb.allFinite())
          throw std::runtime_error("nonfinite barrier output");
      double g=(ga-gb).cwiseAbs().maxCoeff(),h=(ha-hb).cwiseAbs().maxCoeff();
      if(std::abs(ea-eb)>1e-10*std::max(1.,std::abs(ea)) ||
          g>1e-10*std::max(1.,ga.cwiseAbs().maxCoeff()) ||
          h>1e-10*std::max(1.,ha.cwiseAbs().maxCoeff()))
          throw std::runtime_error("barrier derivative mismatch");
      energy[type]=ea;grad_max=std::max(grad_max,g);hessian_max=std::max(hessian_max,h);
   }
   for(int rep=0;rep<4;++rep){
      auto t=timings[rep];
      std::cout<<n<<','<<workers<<','<<f<<','<<swept<<','<<filter<<','<<rep<<','<<int(expected)<<','<<total
       <<','<<t[0]<<','<<t[1]<<','<<t[2]<<','<<t[3]<<','<<safe<<','<<step<<','<<active[0]<<','<<active[1]<<','<<grad_max<<','<<hessian_max<<'\n'<<std::flush;
   }
  }
 }
 std::cout<<"IPC_ADAPTIVE_COMPLETE 1536\n";return 0;
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
