#pragma once
// Immutable query-keyed replay index. Construct at a quiescent geometry
// boundary, publish once, and retain until every reader has joined.
#include <array>
#include <cmath>
#include <cstdint>
#include <memory>
#include <mutex>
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

inline bool valid(const Key& key) noexcept {
    const auto& b = std::get<3>(key);
    for (int i=0; i<3; ++i)
        if (!std::isfinite(b[i]) || !std::isfinite(b[i+3]) || b[i]>b[i+3]) return false;
    return std::get<0>(key)>=0 && std::get<0>(key)<3 && std::get<1>(key)>=0 && std::get<2>(key)>=0;
}

class Snapshot {
    std::map<Key, Candidates> entries_;
public:
    explicit Snapshot(std::vector<std::pair<Key, Candidates>> entries) {
        for (auto& entry : entries) {
            if (!valid(entry.first)) throw std::invalid_argument("invalid replay key");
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
        if (!valid(key)) throw std::invalid_argument("invalid replay lookup");
        auto it = entries_.find(key);
        return it == entries_.end() ? nullptr : &it->second;
    }
    std::size_t size() const noexcept { return entries_.size(); }
};

// One store per detector. Geometry mutation and publication require solver
// quiescence: this store owns candidate lifetimes, not the geometry itself.
class EpochStore {
    mutable std::mutex mutex_;
    std::uint64_t epoch_ = 0;
    std::shared_ptr<const Snapshot> current_;
public:
    std::uint64_t invalidate() {
        std::lock_guard<std::mutex> lock(mutex_);
        current_.reset();
        return ++epoch_;
    }
    std::uint64_t epoch() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return epoch_;
    }
    bool publish(std::uint64_t epoch, std::shared_ptr<const Snapshot> snapshot) {
        if (!snapshot) throw std::invalid_argument("null replay snapshot");
        std::lock_guard<std::mutex> lock(mutex_);
        if (epoch != epoch_ || current_) return false;
        current_ = std::move(snapshot);
        return true;
    }
    std::shared_ptr<const Snapshot> acquire(std::uint64_t epoch) const {
        std::lock_guard<std::mutex> lock(mutex_);
        return epoch == epoch_ ? current_ : nullptr;
    }
};
}
