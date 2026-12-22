#include "ranking.hpp"

#include "compact.hpp"

#include <algorithm>
#include <numeric>

namespace rankline {
namespace {

using Rows = std::vector<std::vector<int>>;

class Groups {
    std::vector<int> parent;

public:
    explicit Groups(int count) : parent(count, -1) {}

    int root(int u) {
        int v = u;
        while (parent[v] >= 0) v = parent[v];
        while (u != v) {
            const int next = parent[u];
            parent[u] = v;
            u = next;
        }
        return v;
    }

    void join(int u, int v) {
        u = root(u);
        v = root(v);
        if (u == v) return;
        if (parent[v] < parent[u]) std::swap(u, v);
        parent[u] += parent[v];
        parent[v] = u;
    }
};

struct Projection {
    std::vector<int> group;   // SCC -> equality group.
    std::vector<int> weight;  // Number of SCCs moving as one.
};

Projection project(Layout& graph, const std::vector<Edge>& rules) {
    const int count = static_cast<int>(graph.components.size());
    Projection result;
    result.group.resize(count);
    if (rules.empty()) {
        std::iota(result.group.begin(), result.group.end(), 0);
        result.weight.assign(count, 1);
        return result;
    }
    const auto& component = graph.component_of;
    const int n = static_cast<int>(component.size());
    Groups sets(count);
    for (auto [a, b] : rules) {
        if (a < 0 || b < 0 || a >= n || b >= n)
            throw std::runtime_error("unknown --same-layer node");
        if (a == b) throw std::runtime_error("--same-layer requires two distinct nodes");
        sets.join(component[a], component[b]);
    }

    // Canonical group IDs follow the smallest member, independently of
    // declaration order, transitive duplicates or the union tree's root.
    std::vector<int> id(count, -1);
    for (int c = 0; c < count; ++c) {
        int& group = id[sets.root(c)];
        if (group < 0) {
            group = static_cast<int>(result.weight.size());
            result.weight.push_back(0);
        }
        result.group[c] = group;
        ++result.weight[group];
    }
    std::vector<int> requested(result.weight.size(), -1);
    for (const auto& rule : rules) requested[result.group[component[rule.first]]] = 0;
    for (auto& i : requested) if (i == 0) {
        i = static_cast<int>(graph.layer_groups.size());
        graph.layer_groups.emplace_back();
    }
    for (int v = 0; v < n; ++v) {
        const int i = requested[result.group[component[v]]];
        if (i >= 0) graph.layer_groups[i].push_back(v);
    }
    return result;
}

// Kahn's remaining vertices have a predecessor among the remaining vertices.
// Follow one incoming original link per group until a group repeats. A link
// between different SCCs merged into one group yields a one-edge witness.
std::vector<Edge> conflict(const Layout& graph, const std::vector<Edge>& edges,
                           const std::vector<int>& group, const std::vector<int>& indegree) {
    std::vector<int> prior(indegree.size(), -1), seen(indegree.size(), -1);
    const auto& component = graph.component_of;
    for (int i = 0; i < static_cast<int>(edges.size()); ++i) {
        const auto [u, v] = edges[i];
        if (component[u] == component[v]) continue;
        const int a = group[component[u]], b = group[component[v]];
        if (a == b) return {edges[i]};
        if (indegree[a] && indegree[b] && prior[b] < 0) prior[b] = i;
    }
    int at = 0;
    while (!indegree.at(at)) ++at;
    std::vector<Edge> path;
    while (seen[at] < 0) {
        seen[at] = static_cast<int>(path.size());
        path.push_back(edges.at(prior[at]));
        at = group[component[path.back().first]];
    }
    path.erase(path.begin(), path.begin() + seen[at]);
    std::reverse(path.begin(), path.end());
    return path;
}

std::vector<int> expand_ranks(const std::vector<int>& depth, const std::vector<int>& group) {
    std::vector<int> result;
    result.reserve(group.size());
    for (int v : group) result.push_back(depth[v]);
    return result;
}

}  // namespace

std::vector<int> assign_ranks(Layout& graph, const std::vector<Edge>& edges,
                              bool compact, const std::vector<Edge>& same_layer) {
    const auto [group, weight] = project(graph, same_layer);
    const int count = static_cast<int>(weight.size());
    Rows next(count);
    std::vector<int> indegree(count), depth(count), ready;
    for (auto [u, v] : edges) {
        const int a = graph.component_of[u], b = graph.component_of[v];
        if (a == b) continue;
        // Parallel links between components enter and leave the count together.
        next[group[a]].push_back(group[b]);
        ++indegree[group[b]];
    }
    for (int c = 0; c < count; ++c)
        if (!indegree[c]) ready.push_back(c);
    for (std::size_t i = 0; i < ready.size(); ++i) {
        const int a = ready[i];
        for (int b : next[a]) {
            depth[b] = std::max(depth[b], depth[a] + 1);
            if (--indegree[b] == 0) ready.push_back(b);
        }
    }
    if (ready.size() != weight.size()) throw LayerConflict(conflict(graph, edges, group, indegree));
    if (compact) {
        graph.compaction = compact_ranks(next, ready, depth, weight);
        auto& initial = graph.compaction->initial_ranks;
        if (!same_layer.empty()) initial = expand_ranks(initial, group);
    }
    if (same_layer.empty()) return depth;
    return expand_ranks(depth, group);
}

}  // namespace rankline
