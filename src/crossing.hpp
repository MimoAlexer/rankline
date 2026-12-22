#pragma once

#include "layout.hpp"

#include <optional>

namespace rankline {

struct Counts {
    std::uint64_t before = 0;
    std::uint64_t after = 0;
};

struct BoundaryCounts : Counts {
    // Final edge indices. {-1,-1} marks a boundary with no crossings.
    Edge example{-1, -1};
};

inline constexpr int maximum_crossing_pairs = 50000;

struct CrossingPair {
    int boundary;
    Edge edges;  // Path indices, source on the earlier side first.
};

struct CrossingPage {
    int limit;
    std::uint64_t offset, remaining;
    std::vector<CrossingPair> items;
};

struct CrossingDetails {
    std::optional<CrossingPage> pairs;
    std::vector<BoundaryCounts> boundaries;
    std::vector<Counts> edges;
};

// Count strict inversions on each boundary and each incident path. An
// optional page addresses final pairs in boundary order. Omitted pairs
// require no enumeration. Uses the canonical IDs assigned by layout().
CrossingDetails crossing_details(const Layout& layout, int limit = 0, std::uint64_t offset = 0);

}  // namespace rankline
