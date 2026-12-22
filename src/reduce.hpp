#pragma once

#include "graph.hpp"

namespace rankline {

struct RemovedEdge {
    int from, to, via_component;
    std::string label;
};

struct Reduction {
    int input_edges;
    bool keep_labeled;
    int retained_labeled = 0;
    std::vector<RemovedEdge> removed;
};

// Reduce the condensation DAG. Within SCCs preserve every edge. If several
// original edges realize an essential component link, keep every one.
Reduction reduce_transitive(Graph& graph, bool keep_labeled);

}  // namespace rankline
