#include "feature_pairs.hpp"
#include <iostream>
#include <random>
#include <cstdlib>
#include <limits>
#include <cstddef>
extern "C" void* make();
extern "C" void drop(void*);
extern "C" int run(void*,const double*,size_t,const double*,size_t,int,double,const unsigned**,size_t*,unsigned*,unsigned*);
using namespace kyoto;
static void require(bool x){if(!x)std::abort();}
static Box interval(int l,int h){return {{double(l),0,0},{double(h),0,0}};}
int main(){
    // Exhaust all closed 1-D intervals over an eight-point domain, and all
    // pairs of contained subintervals. Axis conjunction extends the lemma to 3D.
    std::vector<Box> intervals;
    for(int l=-4;l<4;++l)for(int h=l;h<4;++h)intervals.push_back(interval(l,h));
    size_t cases=0,overlaps=0;
    for(const auto& ea:intervals)for(const auto& eb:intervals)
        for(const auto& a:intervals)if(contains(ea,a))
            for(const auto& b:intervals)if(contains(eb,b)){
                ++cases;
                if(overlap(a,b)){++overlaps;require(overlap(ea,eb));}
            }
    // Execute the actual frozen C ABI, with independent direct endpoint oracle.
    auto* ctx=make();require(ctx!=nullptr);std::mt19937 rng(912377);
    size_t comparisons=0,records=0,calls=0,hits=0;
    for(int seed=0;seed<8;++seed){
        size_t na=360+seed*3,nb=350+seed*5;
        std::vector<double> a(6*na),b(6*nb);
        auto fill=[&](auto& v){for(size_t i=0;i<v.size()/6;++i)for(int k=0;k<3;++k){double x=double(int(rng()%200000)-100000)/65536.;v[6*i+k]=x;v[6*i+k+3]=x+double(rng()%512)/65536.;}};
        fill(a);fill(b);for(size_t i=0;i<nb/4;++i)for(int k=0;k<6;++k)b[6*i+k]=a[6*i+k];
        for(int f=0;f<10;++f){
            if(f==7)for(auto& v:a)v+=.25;
            else for(auto& v:a)v+=1./65536.;
            const unsigned* ptr=nullptr;size_t n=0;unsigned path=0,hit=0;
            require(run(ctx,a.data(),na,b.data(),nb,6,.016,&ptr,&n,&path,&hit)==0);
            size_t out=0;
            for(size_t i=0;i<na;++i)for(size_t j=0;j<nb;++j){
                ++comparisons;bool yes=true;
                for(int k=0;k<3;++k)yes &= a[6*i+k]<=b[6*j+k+3] && b[6*j+k]<=a[6*i+k+3];
                if(yes){require(out<n&&ptr[2*out]==i&&ptr[2*out+1]==j);++out;}
            }
            require(out==n);records+=n;++calls;hits+=hit;
        }
    }
    drop(ctx);
    std::cout<<"containment_cases="<<cases<<" overlap_cases="<<overlaps<<" selector_calls="<<calls<<" exact_pair_checks="<<comparisons<<" returned_pairs="<<records<<" cache_hits="<<hits<<'\n';
}
