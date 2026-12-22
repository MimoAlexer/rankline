#pragma once

#include <cstdint>
#include <vector>

namespace rankline {

struct Gap {
    std::int64_t left, top, right, bottom;
};

// Exact union of equal-width rectangles (nonnegative, in thousandths of
// a logical unit). Heights may vary. Output interiors never overlap.
std::vector<Gap> disjoint_gaps(const std::vector<Gap>& boxes);

}  // namespace rankline
