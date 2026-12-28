#pragma once
#include "kyoto_ipc.hpp"
#include <ipc/broad_phase/lbvh.hpp>
#include <tbb/global_control.h>

// Frozen from the 3/5/8 grid pilot, before held-out 4/6/10/12 trials.
// No runtime timing feedback or ground-truth access is used in routing.
class AdaptiveKyotoIPC final: public ipc::BroadPhase {
    mutable KyotoIPC kyoto_;
    mutable ipc::LBVH baseline_;
    bool selected_=false;
    bool built_=false;
    ipc::BroadPhase& active() const {
        if(!built_)throw std::logic_error("adaptive IPC queried before build");
        auto& p=selected_?static_cast<ipc::BroadPhase&>(kyoto_):static_cast<ipc::BroadPhase&>(baseline_);
        p.can_vertices_collide=can_vertices_collide;
        return p;
    }
    template<class Build> void route(size_t nv,uint8_t d,Build build) {
        built_=false;
        const auto workers=tbb::global_control::active_value(tbb::global_control::max_allowed_parallelism);
        selected_=d==3 && (nv<=32 || (workers==1 && nv<=128));
        dim=d;
        auto& p=selected_?static_cast<ipc::BroadPhase&>(kyoto_):static_cast<ipc::BroadPhase&>(baseline_);
        p.can_vertices_collide=can_vertices_collide;
        build(p);
        built_=true;
    }
public:
    std::string name() const override{return "AdaptiveKyotoIPC";}
    bool selected_kyoto() const {if(!built_)throw std::logic_error("route unavailable");return selected_;}
    void clear() override {built_=false;kyoto_.clear();baseline_.clear();ipc::BroadPhase::clear();}
    void build(Eigen::ConstRef<Eigen::MatrixXd> v,Eigen::ConstRef<Eigen::MatrixXi> e,
               Eigen::ConstRef<Eigen::MatrixXi> f,double r=0)override{
        route(v.rows(),v.cols(),[&](auto& p){p.build(v,e,f,r);});
    }
    void build(Eigen::ConstRef<Eigen::MatrixXd> a,Eigen::ConstRef<Eigen::MatrixXd> b,
               Eigen::ConstRef<Eigen::MatrixXi> e,Eigen::ConstRef<Eigen::MatrixXi> f,double r=0)override{
        route(a.rows(),a.cols(),[&](auto& p){p.build(a,b,e,f,r);});
    }
    void build(const ipc::AABBs& v,Eigen::ConstRef<Eigen::MatrixXi> e,
               Eigen::ConstRef<Eigen::MatrixXi> f,uint8_t d)override{
        route(v.size(),d,[&](auto& p){p.build(v,e,f,d);});
    }
    void detect_vertex_vertex_candidates(std::vector<ipc::VertexVertexCandidate>& c)const override{active().detect_vertex_vertex_candidates(c);}
    void detect_edge_vertex_candidates(std::vector<ipc::EdgeVertexCandidate>& c)const override{active().detect_edge_vertex_candidates(c);}
    void detect_edge_edge_candidates(std::vector<ipc::EdgeEdgeCandidate>& c)const override{active().detect_edge_edge_candidates(c);}
    void detect_face_vertex_candidates(std::vector<ipc::FaceVertexCandidate>& c)const override{active().detect_face_vertex_candidates(c);}
    void detect_edge_face_candidates(std::vector<ipc::EdgeFaceCandidate>& c)const override{active().detect_edge_face_candidates(c);}
    void detect_face_face_candidates(std::vector<ipc::FaceFaceCandidate>& c)const override{active().detect_face_face_candidates(c);}
};
