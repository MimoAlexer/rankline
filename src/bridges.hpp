#pragma once

#include "gaps.hpp"
#include "render.hpp"

namespace rankline {

using BridgeGaps = std::vector<std::vector<Gap>>;

// Per-edge clipping windows in projected, local logical coordinates.
BridgeGaps bridge_gaps(const Layout& layout, const Scene& scene, const Metadata& meta,
                       Style style);

}  // namespace rankline
