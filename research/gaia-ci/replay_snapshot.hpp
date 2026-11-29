#pragma once
// Immutable query-keyed replay index. Construct at a quiescent geometry
// boundary, publish once, and retain until every reader has joined.
#include <array>
#include <map>
#include <stdexcept>
#include <tuple>
#include <utility>
#include <vector>

namespace kyoto_gaia_replay {
using Bounds = std::array<double, 6>;
using Primitive = std::pair<unsigned, unsigned>;
using Key = std::tuple<int, int, int, Bounds>;
using Candidates = std::vector<Primitive>;

class Snapshot {
    std::map<Key, Candidates> entries_;
public:
    explicit Snapshot(std::vector<std::pair<Key, Candidates>> entries) {
        for (auto& entry : entries) {
            auto it = entries_.find(entry.first);
            if (it != entries_.end()) {
                if (it->second != entry.second)
                    throw std::logic_error("conflicting replay candidates");
            } else {
                entries_.emplace(std::move(entry.first), std::move(entry.second));
            }
        }
    }
    const Candidates* find(const Key& key) const {
        auto it = entries_.find(key);
        return it == entries_.end() ? nullptr : &it->second;
    }
    std::size_t size() const noexcept { return entries_.size(); }
};
}
