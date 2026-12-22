#pragma once

#include "overview.hpp"

#include <vector>

namespace rankline {

struct Highlight {
    std::vector<bool> nodes, paths;                    // Indexed in the displayed graph
    std::vector<bool> original_nodes, original_edges;  // Populated only after collapse
};

// Match node IDs and directed edges independently. A route may omit links
// even when both endpoint nodes are selected.
Highlight highlight(const Graph& full, const Graph& subset);

// Preserve the original masks and project them onto SCCs and link bundles.
void collapse_highlight(Highlight& marked, const Overview& overview, const Graph& visible);

}  // namespace rankline
