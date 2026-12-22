#pragma once

#include "layout.hpp"

#include <stdexcept>

namespace rankline {

struct LayerConflict : std::runtime_error {
    // An original graph edge for each step of a cycle in the rank constraints.
    std::vector<Edge> links;
    explicit LayerConflict(std::vector<Edge> witness)
        : std::runtime_error("--same-layer conflicts with directed dependencies"),
          links(std::move(witness)) {}
};

// Returns one rank per actual SCC. Equality groups affect rank assignment
// only, so crossing minimization still sees the individual SCCs.
std::vector<int> assign_ranks(Layout& graph, const std::vector<Edge>& edges,
                              bool compact, const std::vector<Edge>& same_layer);

}  // namespace rankline
