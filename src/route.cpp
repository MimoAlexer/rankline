#include "route.hpp"

#include <algorithm>
#include <stdexcept>

namespace rankline {

RouteFacts route_facts(const Graph& route) {
    RouteFacts result;
    result.query_nodes = route.nodes.size();
    result.query_edges = route.edges.size();
    const int n = static_cast<int>(route.nodes.size());
    std::vector<std::vector<int>> next(n);
    std::vector<int> indegree(n);
    for (auto [u, v] : route.edges) {
        if (u < 0 || v < 0 || u >= n || v >= n)
            throw std::runtime_error("invalid route edge endpoint");
        next[u].push_back(v);
        ++indegree[v];
    }

    // The graph's dense indices already follow lexicographic ID order.
    std::vector<int> order;
    int sinks = 0;
    for (int u = 0; u < n; ++u) {
        if (!indegree[u]) order.push_back(u);
        if (next[u].empty()) ++sinks;
        if (next[u].size() > 1) result.branch_nodes.push_back(route.nodes[u].id);
    }
    if (order.size() != 1 || sinks != 1)
        throw std::runtime_error("route graph needs a single source and a single target");

    std::vector<int> position(n);
    for (std::size_t i = 0; i < order.size(); ++i) {
        const int u = order[i];
        position[u] = static_cast<int>(i);
        for (int v : next[u])
            if (--indegree[v] == 0) order.push_back(v);
    }
    if (order.size() != route.nodes.size())
        throw std::runtime_error("route graph contains a directed cycle");

    // Every edge lies on a route. A route skips position i exactly when
    // some step jumps across it. Track the furthest destination of all
    // edges starting strictly before i, then add this node's edges.
    int furthest = 0;
    for (int u : order) {
        if (furthest <= position[u]) {
            const auto& id = route.nodes[u].id;
            result.required_nodes.push_back(id);
            if (next[u].size() == 1)
                result.required_edges.emplace_back(id, route.nodes[next[u].front()].id);
        }
        for (int v : next[u]) furthest = std::max(furthest, position[v]);
    }
    return result;
}

}  // namespace rankline
