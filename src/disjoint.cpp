#include "disjoint.hpp"

#include <algorithm>
#include <stdexcept>

namespace rankline {
namespace {

struct Step {
    int to;
    std::size_t edge;
    bool reverse;

    // A unit link can be traversed forward when free, backward when used.
    bool available(const std::vector<bool>& used) const { return used[edge] == reverse; }
};

using Network = std::vector<std::vector<Step>>;

std::pair<int, int> endpoints(const Network& graph) {
    std::vector<int> indegree(graph.size()), order;
    int sink = -1, sinks = 0;
    for (int u = 0; u < static_cast<int>(graph.size()); ++u) {
        bool outgoing = false;
        for (const auto& step : graph[u]) {
            if (step.reverse) ++indegree[u];
            else outgoing = true;
        }
        if (!indegree[u]) order.push_back(u);
        if (!outgoing) {
            sink = u;
            ++sinks;
        }
    }
    if (order.size() != 1 || sinks != 1)
        throw std::runtime_error("route graph needs a single source and a single target");
    for (std::size_t i = 0; i < order.size(); ++i)
        for (const auto& step : graph[order[i]])
            if (!step.reverse && --indegree[step.to] == 0) order.push_back(step.to);
    if (order.size() != graph.size())
        throw std::runtime_error("route graph contains a directed cycle");
    return {order.front(), sink};
}

// Compute the complete residual source side as well as the level graph.
// After the last failed search this is the source side of a minimum cut.
void levels(const Network& graph, const std::vector<bool>& used, int source,
            std::vector<int>& level) {
    std::fill(level.begin(), level.end(), -1);
    level[source] = 0;
    std::vector<int> queue{source};
    for (std::size_t i = 0; i < queue.size(); ++i) {
        const int u = queue[i];
        for (const auto& step : graph[u]) {
            if (level[step.to] >= 0 || !step.available(used)) continue;
            level[step.to] = level[u] + 1;
            queue.push_back(step.to);
        }
    }
}

// Iterative blocking flow. Each successful path exhausts all its steps.
// Newly available reverse steps go down a level, so the cursors never
// have to revisit a failed or exhausted step within this phase.
std::size_t augment(const Network& graph, std::vector<bool>& used, int source, int sink,
                    const std::vector<int>& level) {
    std::vector<std::size_t> cursor(graph.size());
    std::vector<Step> path;
    std::size_t count = 0;
    for (;;) {
        const int u = path.empty() ? source : path.back().to;
        const auto& steps = graph[u];
        auto& i = cursor[u];
        while (i < steps.size() && (level[steps[i].to] != level[u] + 1 || !steps[i].available(used)))
            ++i;
        if (i == steps.size()) {
            if (path.empty()) return count;
            path.pop_back();
            continue;
        }
        path.push_back(steps[i++]);
        if (path.back().to == sink) {
            for (const auto& step : path) used[step.edge] = !step.reverse;
            ++count;
            path.clear();
        }
    }
}

struct Packing {
    std::vector<std::vector<std::string>> paths;
    std::vector<std::size_t> cut;  // Indices in the flow network's edge list
};

Packing pack(const Graph& route, std::size_t vertices, const std::vector<Edge>& edges) {
    Network graph(vertices);
    for (std::size_t i = 0; i < edges.size(); ++i) {
        const auto [u, v] = edges[i];
        graph.at(u).push_back({v, i, false});
        graph.at(v).push_back({u, i, true});
    }
    const auto [source, sink] = endpoints(graph);
    if (source == sink) return {};

    std::vector<bool> used(edges.size());
    std::vector<int> level(graph.size());
    std::size_t count = 0;
    for (;;) {
        levels(graph, used, source, level);
        if (level[sink] < 0) break;
        count += augment(graph, used, source, sink, level);
    }

    Packing result;
    for (std::size_t i = 0; i < edges.size(); ++i) {
        const auto [u, v] = edges[i];
        if (level[u] >= 0 && level[v] < 0) result.cut.push_back(i);
    }
    if (result.cut.size() != count) throw std::logic_error("route flow and cut sizes differ");

    // In the original DAG every unit of flow leads to the sink. Consume
    // outgoing links once in ID order. Distinct first hops order the paths.
    std::vector<std::size_t> cursor(graph.size());
    for (std::size_t k = 0; k < count; ++k) {
        auto& path = result.paths.emplace_back();
        int u = source;
        path.push_back(route.nodes[u].id);
        while (u != sink) {
            auto& i = cursor[u];
            const auto& steps = graph[u];
            while (i < steps.size() && (steps[i].reverse || !used[steps[i].edge])) ++i;
            if (i == steps.size()) throw std::logic_error("incomplete route flow path");
            u = steps[i++].to;
            // Extra vertices are the outgoing halves of split nodes.
            if (static_cast<std::size_t>(u) < route.nodes.size()) path.push_back(route.nodes[u].id);
        }
    }
    return result;
}

}  // namespace

Disjoint link_disjoint(const Graph& route) {
    auto flow = pack(route, route.nodes.size(), route.edges);
    Disjoint result;
    result.paths = std::move(flow.paths);
    for (auto i : flow.cut) {
        const auto [u, v] = route.edges[i];
        result.cut.emplace_back(route.nodes[u].id, route.nodes[v].id);
    }
    return result;
}

NodeDisjoint node_disjoint(const Graph& route) {
    const auto n = route.nodes.size();
    std::vector<bool> incoming(n), outgoing(n);
    for (auto [u, v] : route.edges) {
        incoming.at(v) = true;
        outgoing.at(u) = true;
    }

    // The original vertex receives incoming links. A new outgoing half
    // must be reached through a single unit link, except at the endpoints.
    std::vector<Edge> edges = route.edges;
    std::vector<int> out(n);
    int vertices = static_cast<int>(n);
    for (int v = 0; v < static_cast<int>(n); ++v) {
        out[v] = v;
        if (incoming[v] && outgoing[v]) {
            out[v] = vertices++;
            edges.emplace_back(v, out[v]);
        }
    }
    for (std::size_t i = 0; i < route.edges.size(); ++i)
        edges[i].first = out[edges[i].first];

    auto flow = pack(route, vertices, edges);
    NodeDisjoint result;
    result.paths = std::move(flow.paths);
    // A cut through an original link can be replaced by either internal
    // endpoint. Only a direct route lacks one and needs its own cut link.
    std::vector<bool> removed(n);
    for (auto i : flow.cut) {
        if (i >= route.edges.size()) {
            removed[edges[i].first] = true;
        } else {
            const auto [u, v] = route.edges[i];
            if (out[v] != v) removed[v] = true;
            else if (out[u] != u) removed[u] = true;
            else result.direct_link = true;
        }
    }
    // The disjoint paths prove that no two cut entries can collapse to
    // one removed node. Scanning canonical indices yields sorted IDs.
    for (std::size_t v = 0; v < n; ++v)
        if (removed[v]) result.cut_nodes.push_back(route.nodes[v].id);
    if (result.cut_nodes.size() + result.direct_link != result.paths.size())
        throw std::logic_error("route flow and node cut sizes differ");
    return result;
}

}  // namespace rankline
