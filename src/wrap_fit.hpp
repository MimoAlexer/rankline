#pragma once

#include "geometry.hpp"

namespace rankline {

// Reuse the graph and rank ordering for every candidate width.
struct WrapInput {
    const Graph& graph;
    const Layout& layout;
    Direction direction;
    Placement options;
};

struct WrapPlan {
    WrapSearch choice;
    std::int64_t cost;
};

std::int64_t fit_cost(Viewport canvas, Viewport target);
WrapPlan choose_width(const WrapInput& first, Viewport target,
                      const WrapInput* second = nullptr, int key_height = 0);

// Each tile keeps the same direction rule as a manual packed rendering.
// Every candidate width is scored on the final grid at a uniform scale.
WrapPlan choose_sheet_width(const std::vector<WrapInput>& inputs, int columns, int header,
                            int min_width, Viewport target);

}  // namespace rankline
