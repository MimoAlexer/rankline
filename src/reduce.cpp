#include "reduce.hpp"

#include <algorithm>
#include <cstdint>

namespace rankline {
namespace {

using Word = std::uint64_t;

void include(Word* row, int v) {
    row[v / 64] |= Word{1} << (v % 64);
}

// Return a retained direct successor of the source that is also a strict
// ancestor of the target. Break ties by the canonical component index.
int first_witness(const std::vector<Word>& successors, const Word* ancestors) {
    for (std::size_t i = 0; i < successors.size(); ++i) {
        Word common = successors[i] & ancestors[i];
        if (!common) continue;
        int v = static_cast<int>(i) * 64;
        while ((common & 1) == 0) {
            common >>= 1;
            ++v;
        }
        return v;
    }
    return -1;
}

std::vector<int> shortcuts(const Components& scc, const std::vector<Edge>& edges) {
    const int count = static_cast<int>(scc.components.size());
    const int words = (count + 63) / 64;
    const auto& part = scc.component_of;
    std::vector<std::vector<int>> next(count), incoming(count), ordered(count);
    std::vector<int> indegree(count), order;
    for (std::size_t e = 0; e < edges.size(); ++e) {
        auto [u, v] = edges[e];
        const int a = part[u], b = part[v];
        if (a == b) continue;
        next[a].push_back(b);
        incoming[b].push_back(static_cast<int>(e));
        ++indegree[b];
    }
    for (int a = 0; a < count; ++a)
        if (!indegree[a]) order.push_back(a);

    // Kahn traversal gives every predecessor a completed row before a
    // component is visited. The full matrix needs at most 12,560,000 bytes.
    std::vector<Word> ancestors(static_cast<std::size_t>(count) * words);
    const auto row = [&](int a) { return ancestors.data() + a * words; };
    for (std::size_t i = 0; i < order.size(); ++i) {
        const int a = order[i];
        // Bucket input edges by target topological order in linear time.
        for (int e : incoming[a]) ordered[part[edges[e].first]].push_back(e);
        for (int b : next[a]) {
            include(row(b), a);
            for (int w = 0; w < words; ++w) row(b)[w] |= row(a)[w];
            if (--indegree[b] == 0) order.push_back(b);
        }
    }

    std::vector<int> via(edges.size(), -1);
    std::vector<Word> essential(words);
    for (int a : order) {
        std::fill(essential.begin(), essential.end(), 0);
        for (int e : ordered[a]) {
            int b = part[edges[e].second];
            // If a route exists through a predecessor of b, that route
            // starts with an essential successor already seen in this row.
            // Strict ancestry never makes parallel a -> b links witnesses.
            via[e] = first_witness(essential, row(b));
            if (via[e] < 0) include(essential.data(), b);
        }
    }
    return via;
}

}  // namespace

Reduction reduce_transitive(Graph& graph, bool keep_labeled) {
    auto scc = components(static_cast<int>(graph.nodes.size()), graph.edges);
    auto via = shortcuts(scc, graph.edges);
    Reduction result{static_cast<int>(graph.edges.size()), keep_labeled, 0, {}};
    std::vector<Edge> edges;
    std::vector<std::string> labels;
    edges.reserve(graph.edges.size());
    labels.reserve(graph.edges.size());
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        auto& label = graph.edge_labels[e];
        if (via[e] >= 0 && !(keep_labeled && !label.empty())) {
            const auto [u, v] = graph.edges[e];
            result.removed.push_back({u, v, via[e], std::move(label)});
            continue;
        }
        if (via[e] >= 0) ++result.retained_labeled;
        edges.push_back(graph.edges[e]);
        labels.push_back(std::move(label));
    }
    graph.edges = std::move(edges);
    graph.edge_labels = std::move(labels);
    return result;
}

}  // namespace rankline
