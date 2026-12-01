#include "replay_snapshot.hpp"
#include <atomic>
#include <cassert>
#include <iostream>
#include <limits>
#include <thread>
using namespace kyoto_gaia_replay;
int main() {
    const Bounds b{0,0,0,1,1,1};
    const Key a{2,0,4,b}, c{2,1,4,b}, missing{2,0,5,b};
    const Candidates ca{{1,7},{0,9}}, cb{{0,2}};
    auto snap = std::make_shared<const Snapshot>(
        std::vector<std::pair<Key,Candidates>>{{a,ca},{c,cb},{a,ca}});
    assert(snap->size()==2 && *snap->find(a)==ca && !snap->find(missing));
    bool conflict=false;
    try { Snapshot x({{a,ca},{a,cb}}); } catch(const std::logic_error&) { conflict=true; }
    assert(conflict);
    bool invalid=false;
    auto nan=b; nan[0]=std::numeric_limits<double>::quiet_NaN();
    try { Snapshot x({{Key{2,0,4,nan},ca}}); } catch(const std::invalid_argument&) { invalid=true; }
    assert(invalid);
    EpochStore store;
    const auto e=store.epoch();
    assert(store.publish(e,snap) && !store.publish(e,snap));
    std::atomic<unsigned> checks{0};
    std::vector<std::thread> workers;
    for(unsigned t=0;t<8;++t) workers.emplace_back([&,t]{
        for(unsigned i=0;i<10000;++i) {
            auto held=store.acquire(e);
            assert(held);
            const bool pick=(i+t)%2;
            assert(*held->find(pick?a:c)==(pick?ca:cb));
            assert(!held->find(missing));
            ++checks;
        }
    });
    for(auto& t:workers)t.join();
    auto held=store.acquire(e);
    const auto next=store.invalidate();
    assert(next!=e && !store.acquire(e) && !store.acquire(next));
    assert(!store.publish(e,snap));
    assert(*held->find(a)==ca); // old readers own lifetime, not current geometry
    assert(store.publish(next,snap) && store.acquire(next));
    std::cout<<"snapshot checks "<<checks.load()<<" passed; stale publication rejected\n";
}
