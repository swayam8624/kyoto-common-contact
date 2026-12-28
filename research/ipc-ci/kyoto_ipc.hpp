#pragma once
#include <ipc/broad_phase/broad_phase.hpp>
#include <algorithm>
#include <array>
#include <limits>
#include <memory>
#include <stdexcept>
#include <vector>

// Link the same frozen selector used by the Gaia experiment.
extern "C" void* make();
extern "C" void drop(void*);
extern "C" int run(void*,const double*,size_t,const double*,size_t,int,double,const unsigned**,size_t*,unsigned*,unsigned*);

class KyotoIPC final : public ipc::BroadPhase {
    using Context=std::unique_ptr<void,void(*)(void*)>;
    mutable std::array<Context,6> contexts{
        Context(make(),drop),Context(make(),drop),Context(make(),drop),
        Context(make(),drop),Context(make(),drop),Context(make(),drop)};
    static std::vector<double> flatten(const ipc::AABBs& boxes) {
        if(boxes.size()>std::numeric_limits<unsigned>::max())throw std::overflow_error("selector index domain");
        std::vector<double> out;out.reserve(boxes.size()*6);
        for(const auto& b:boxes){
            for(int k=0;k<3;++k)out.push_back(b.min[k]);
            for(int k=0;k<3;++k)out.push_back(b.max[k]);
        }
        return out;
    }
    template<class Candidate,class Filter>
    void detect(int kind,const ipc::AABBs& a,const ipc::AABBs& b,bool triangular,
                Filter filter,std::vector<Candidate>& out) const {
        if(a.empty()||b.empty())return;
        auto af=flatten(a),bf=flatten(b);
        const unsigned* pairs=nullptr;size_t n=0;unsigned path=0,hit=0;
        if(run(contexts[kind].get(),af.data(),a.size(),bf.data(),b.size(),6,.016,&pairs,&n,&path,&hit))
            throw std::runtime_error("Kyoto IPC selector failure");
        for(size_t k=0;k<n;++k){
            const auto i=pairs[2*k],j=pairs[2*k+1];
            if(i>=a.size()||j>=b.size())throw std::runtime_error("invalid selector pair");
            if(triangular && i>=j)continue;
            // Use IPC's actual inclusive overlap and topology/filter semantics.
            if(a[i].intersects(b[j])&&filter(i,j))out.emplace_back(i,j);
        }
        std::sort(out.begin(),out.end());
    }
public:
    KyotoIPC(){for(const auto& c:contexts)if(!c)throw std::runtime_error("selector context allocation failed");}
    std::string name()const override{return "KyotoFrozenBounded";}
    void detect_vertex_vertex_candidates(std::vector<ipc::VertexVertexCandidate>& c)const override{
        detect(0,vertex_boxes,vertex_boxes,true,[&](auto i,auto j){return can_vertices_collide(i,j);},c);}
    void detect_edge_vertex_candidates(std::vector<ipc::EdgeVertexCandidate>& c)const override{
        detect(1,edge_boxes,vertex_boxes,false,[&](auto i,auto j){return can_edge_vertex_collide(i,j);},c);}
    void detect_edge_edge_candidates(std::vector<ipc::EdgeEdgeCandidate>& c)const override{
        detect(2,edge_boxes,edge_boxes,true,[&](auto i,auto j){return can_edges_collide(i,j);},c);}
    void detect_face_vertex_candidates(std::vector<ipc::FaceVertexCandidate>& c)const override{
        detect(3,face_boxes,vertex_boxes,false,[&](auto i,auto j){return can_face_vertex_collide(i,j);},c);}
    void detect_edge_face_candidates(std::vector<ipc::EdgeFaceCandidate>& c)const override{
        detect(4,edge_boxes,face_boxes,false,[&](auto i,auto j){return can_edge_face_collide(i,j);},c);}
    void detect_face_face_candidates(std::vector<ipc::FaceFaceCandidate>& c)const override{
        detect(5,face_boxes,face_boxes,true,[&](auto i,auto j){return can_faces_collide(i,j);},c);}
};
