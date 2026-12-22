#pragma once

#include "graph.hpp"

namespace rankline {

struct Overview {
    Graph original;                // Selected graph after any edge reduction.
    Components groups;             // In the same order as the displayed nodes.
    std::vector<int> path;         // Original edge -> visible edge, -1 if internal.
    std::vector<bool> cyclic;      // Also includes singletons with a self-loop.
    int cycles = 0;
};

// Replace a graph by its condensation DAG and retain the full provenance.
Overview collapse_cycles(Graph& graph);

}  // namespace rankline
