#include "checks.hpp"

#include <algorithm>
#include <utility>

namespace rankline {

CrossingPeaks crossing_peaks(const CrossingDetails& details) {
    const auto maximum = [](const auto& entries) {
        CrossingPeak peak;
        for (std::size_t i = 0; i < entries.size(); ++i)
            if (entries[i].after > peak.count)
                peak = {static_cast<int>(i), entries[i].after};
        return peak;
    };
    return {maximum(details.edges), maximum(details.boundaries)};
}

std::vector<Cycle> cycles(const Graph& graph, const Components& groups) {
    // Restrict the reverse graph to internal edges. One multi-source BFS
    // then computes distances to each component's own smallest vertex.
    const auto n = graph.nodes.size();
    std::vector<std::vector<int>> incoming(n);
    for (auto [u, v] : graph.edges) {
        if (groups.component_of[u] == groups.component_of[v]) incoming[v].push_back(u);
    }

    std::vector<int> distance(n, -1), successor(n, -1), queue;
    queue.reserve(n);
    // The visible order can start anywhere under --compact-cycles.
    // Keep the witness rooted at the smallest original ID in each SCC.
    for (const auto& group : groups.components) {
        const int root = *std::min_element(group.begin(), group.end());
        distance[root] = 0;
        queue.push_back(root);
    }
    for (std::size_t i = 0; i < queue.size(); ++i) {
        int v = queue[i];
        for (int u : incoming[v]) {
            if (distance[u] < 0) {
                distance[u] = distance[v] + 1;
                queue.push_back(u);
            }
            // Include edges leaving the root even though it was seeded.
            // For ties, choosing the least next vertex minimizes the first
            // differing position in a shortest witness, regardless of BFS order.
            int& next = successor[u];
            if (next < 0 || std::pair{distance[v], v} < std::pair{distance[next], next})
                next = v;
        }
    }

    std::vector<Cycle> found;
    for (std::size_t c = 0; c < groups.components.size(); ++c) {
        const int root = queue[c];  // The queue starts with every root in SCC order.
        if (successor[root] < 0) continue;  // Singleton without a loop.
        Cycle cycle{static_cast<int>(c), {root}};
        // After the first hop, every successor decreases distance by one.
        // A root loop therefore gives [root, root] immediately.
        for (int v = successor[root]; v != root; v = successor[v])
            cycle.witness.push_back(v);
        cycle.witness.push_back(root);
        found.push_back(std::move(cycle));
    }
    return found;
}

}  // namespace rankline
