#include "highlight.hpp"

#include <stdexcept>
#include <utility>

namespace rankline {

Highlight highlight(const Graph& full, const Graph& subset) {
    Highlight marked;
    marked.nodes.resize(full.nodes.size());
    marked.paths.resize(full.edges.size());
    std::vector<int> index(subset.nodes.size(), -1);
    std::size_t node = 0;
    for (std::size_t i = 0; i < subset.nodes.size(); ++i) {
        const auto& id = subset.nodes[i].id;
        while (node < full.nodes.size() && full.nodes[node].id < id) ++node;
        if (node == full.nodes.size() || full.nodes[node].id != id) continue;
        index[i] = static_cast<int>(node);
        marked.nodes[node++] = true;
    }

    // The ID merge preserves the order of surviving indices, so translated
    // edge pairs remain sorted even when the graphs use different indices.
    std::size_t edge = 0;
    for (auto [a, b] : subset.edges) {
        if (index[a] < 0 || index[b] < 0) continue;
        const Edge wanted{index[a], index[b]};
        while (edge < full.edges.size() && full.edges[edge] < wanted) ++edge;
        if (edge < full.edges.size() && full.edges[edge] == wanted) marked.paths[edge++] = true;
    }
    return marked;
}

void collapse_highlight(Highlight& marked, const Overview& overview, const Graph& visible) {
    const auto& group = overview.groups.component_of;
    if (marked.nodes.size() != group.size() || marked.paths.size() != overview.path.size())
        throw std::logic_error("highlight masks do not match the overview graph");
    marked.original_nodes = std::move(marked.nodes);
    marked.original_edges = std::move(marked.paths);
    marked.nodes.assign(visible.nodes.size(), false);
    marked.paths.assign(visible.edges.size(), false);
    for (std::size_t i = 0; i < group.size(); ++i)
        if (marked.original_nodes[i]) marked.nodes[group[i]] = true;
    for (std::size_t i = 0; i < overview.path.size(); ++i) {
        const int path = overview.path[i];
        if (path >= 0 && marked.original_edges[i]) marked.paths[path] = true;
    }
}

}  // namespace rankline
