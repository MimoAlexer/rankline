#pragma once

#include "layout.hpp"

namespace rankline {

struct BoundCounts {
    std::uint64_t rectangles = 0;
    std::uint64_t fixed_pairs = 0;
    std::uint64_t overlap = 0;
    std::uint64_t group_bonus = 0;

    std::uint64_t order_pairs = 0;
    std::uint64_t order_overlap = 0;
    std::uint64_t order_bonus = 0;

    std::uint64_t total() const { return rectangles + fixed_pairs - overlap + group_bonus + order_bonus; }
};

struct CrossingBound : BoundCounts {
    std::vector<BoundCounts> boundaries;
};

// A lower bound for any permutation respecting SCCs and requested order.
CrossingBound crossing_bound(const Layout& layout);

}  // namespace rankline
