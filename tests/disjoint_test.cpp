#include "disjoint.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <set>
#include <stdexcept>

namespace {

using namespace rankline;
using Link = std::pair<std::string, std::string>;
using Path = std::vector<std::string>;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

std::string id(int i) { return std::to_string(10000 + i); }

Graph nodes(int n) {
    Graph g;
    for (int i = 0; i < n; ++i) g.nodes.push_back({id(i), "same label"});
    return g;
}

void edge(Graph& g, int a, int b, int cost = 1) {
    g.edges.emplace_back(a, b);
    g.edge_labels.push_back(std::to_string(cost));
}

// Enumerate all source-side subsets independently of the residual network.
// Demand both the optimal cardinality and an actual directed cut.
Disjoint verify(const Graph& g, int source, int sink) {
    const auto result = link_disjoint(g);
    const auto again = link_disjoint(g);
    check(result.paths == again.paths && result.cut == again.cut, "unstable certificate");
    check(std::is_sorted(result.paths.begin(), result.paths.end()), "unordered paths");
    check(std::is_sorted(result.cut.begin(), result.cut.end()), "unordered cut");

    std::size_t best = g.edges.size() + 1;
    bool valid = false;
    for (unsigned side = 0; side < (1u << g.nodes.size()); ++side) {
        if (!(side & (1u << source)) || (side & (1u << sink))) continue;
        std::vector<Link> cut;
        for (auto [u, v] : g.edges)
            if ((side & (1u << u)) && !(side & (1u << v)))
                cut.emplace_back(g.nodes[u].id, g.nodes[v].id);
        best = std::min(best, cut.size());
        if (cut == result.cut) valid = true;
    }
    check(valid && result.cut.size() == best && result.paths.size() == best, "wrong minimum cut");

    std::set<Link> available;
    for (auto [u, v] : g.edges) available.emplace(g.nodes[u].id, g.nodes[v].id);
    for (const auto& path : result.paths) {
        check(path.size() >= 2 && path.front() == id(source) && path.back() == id(sink),
              "wrong path endpoints");
        for (std::size_t i = 1; i < path.size(); ++i)
            check(available.erase({path[i-1], path[i]}) == 1, "missing or reused directed link");
    }
    return result;
}

// Remove the direct link, then try every subset of internal vertices.
// Reachability is computed in the original graph, without splitting.
NodeDisjoint verify_nodes(const Graph& g, int source, int sink) {
    const auto result = node_disjoint(g);
    const auto again = node_disjoint(g);
    check(result.paths == again.paths && result.cut_nodes == again.cut_nodes &&
          result.direct_link == again.direct_link, "unstable node certificate");
    check(std::is_sorted(result.paths.begin(), result.paths.end()), "unordered node paths");
    std::set<Link> links;
    for (auto [a, b] : g.edges) links.emplace(id(a), id(b));
    const bool direct = links.count({id(source), id(sink)}) != 0;
    check(result.direct_link == direct, "wrong direct link flag");

    const unsigned start = 1u << source, end = 1u << sink;
    std::size_t best = g.nodes.size();
    bool valid = false;
    for (unsigned mask = 0; mask < (1u << g.nodes.size()); ++mask) {
        if (mask & (start | end)) continue;
        unsigned reached = start, previous;
        do {
            previous = reached;
            for (auto [a, b] : g.edges) {
                if (a == source && b == sink) continue;
                if ((reached & (1u << a)) && !(mask & (1u << b))) reached |= 1u << b;
            }
        } while (previous != reached);
        if (reached & end) continue;
        std::vector<std::string> removed;
        for (std::size_t i = 0; i < g.nodes.size(); ++i)
            if (mask & (1u << i)) removed.push_back(g.nodes[i].id);
        best = std::min(best, removed.size());
        if (removed == result.cut_nodes) valid = true;
    }
    check(valid && result.cut_nodes.size() == best && result.paths.size() == best + direct,
          "wrong minimum node separator");

    std::set<std::string> occupied{id(source), id(sink)};
    int direct_paths = 0;
    for (const auto& path : result.paths) {
        check(path.size() >= 2 && path.front() == id(source) && path.back() == id(sink),
              "wrong node path endpoints");
        if (path.size() == 2) ++direct_paths;
        for (std::size_t i = 1; i < path.size(); ++i) {
            check(links.count({path[i-1], path[i]}) != 0, "nonexistent node path step");
            if (i+1 < path.size()) check(occupied.insert(path[i]).second, "shared internal node");
        }
    }
    check(direct_paths == static_cast<int>(direct), "direct route count");
    return result;
}

void exhaustive() {
    // All forward DAGs on six positions with one source and one sink.
    // Assign external IDs out of topological order.
    const std::array<int, 6> rank{3, 1, 5, 4, 0, 2};
    int cases = 0;
    for (int mask = 0; mask < (1 << 15); ++mask) {
        int incoming = 0, outgoing = 0;
        for (int i = 0; i < 6; ++i) for (int j = i + 1; j < 6; ++j) {
            if (!(mask & (1 << (j * (j - 1) / 2 + i)))) continue;
            outgoing |= 1 << i;
            incoming |= 1 << j;
        }
        if (outgoing != 31 || incoming != 62) continue;
        Graph g = nodes(6);
        for (int a = 0; a < 6; ++a) for (int b = 0; b < 6; ++b) {
            const int i = rank[a], j = rank[b];
            if (i < j && (mask & (1 << (j * (j - 1) / 2 + i)))) edge(g, a, b, j-i);
        }
        verify(g, 4, 2);
        verify_nodes(g, 4, 2);
        ++cases;
    }
    check(cases == 3346, "missing DAG cases");
}

void traps() {
    const auto trivial = link_disjoint(nodes(1));
    check(trivial.paths.empty() && trivial.cut.empty(), "zero-hop route");

    const auto empty = node_disjoint(nodes(1));
    check(empty.paths.empty() && empty.cut_nodes.empty() && !empty.direct_link, "zero-hop node route");
    auto direct = nodes(2);
    edge(direct, 1, 0);
    const auto only = verify_nodes(direct, 1, 0);
    check(only.paths.size() == 1 && only.direct_link && only.cut_nodes.empty(), "only direct link");

    // The first greedy path uses 1->3. A second unit requires canceling
    // that step via the residual arc 3->1 and redirecting 1 to 4.
    auto trap = nodes(6);
    for (auto [u, v] : std::vector<Edge>{{0,1},{0,2},{1,3},{1,4},{2,3},{3,5},{4,5}})
        edge(trap, u, v);
    const auto rerouted = verify(trap, 0, 5);
    check(rerouted.paths == std::vector<Path>{{id(0),id(1),id(4),id(5)},
                                             {id(0),id(2),id(3),id(5)}}, "residual rerouting");

    check(verify_nodes(trap, 0, 5).paths == rerouted.paths, "node flow rerouting");

    auto hub = nodes(7);
    for (auto [u, v] : std::vector<Edge>{{0,1},{0,2},{1,3},{2,3},{3,4},{3,5},{4,6},{5,6}})
        edge(hub, u, v);
    const auto shared = verify(hub, 0, 6);
    check(shared.paths.size() == 2 && shared.paths[0][2] == id(3) && shared.paths[1][2] == id(3),
          "disjoint links may share an intermediate node");
    const auto bottleneck = verify_nodes(hub, 0, 6);
    check(bottleneck.paths.size() == 1 && bottleneck.cut_nodes == Path{id(3)}, "shared hub cut");
    hub.edges.insert(hub.edges.begin()+2, Edge{0,6});
    hub.edge_labels.insert(hub.edge_labels.begin()+2, "4");
    const auto bypass = verify_nodes(hub, 0, 6);
    check(bypass.paths.size() == 2 && bypass.direct_link && bypass.cut_nodes == Path{id(3)},
          "direct bypass of shared hub");
}

void stress() {
    auto chain = nodes(10000);
    for (int i = 1; i < 10000; ++i) edge(chain, i, i-1);
    const auto deep = link_disjoint(chain);
    check(deep.paths.size() == 1 && deep.paths[0].size() == 10000 &&
          deep.cut == std::vector<Link>{{id(9999),id(9998)}}, "deep chain");
    for (int i = 0; i < 10000; ++i) check(deep.paths[0][i] == id(9999-i), "deep route order");

    const auto deep_nodes = node_disjoint(chain);
    check(deep_nodes.paths == deep.paths && deep_nodes.cut_nodes == Path{id(9998)} &&
          !deep_nodes.direct_link, "deep split chain");

    // All routes cost 9999. The direct link and all two-hop routes
    // saturate every source and target edge, even with 30003 extra arcs.
    auto wide = nodes(10000);
    for (int i = 1; i <= 9999; ++i) edge(wide, 0, i, i);
    int extra = 30003;
    for (int i = 1; i < 9999; ++i) {
        for (int j = i+1; j < 9999 && j <= i+4 && extra; ++j, --extra) edge(wide, i, j, j-i);
        edge(wide, i, 9999, 9999-i);
    }
    const auto many = link_disjoint(wide);
    check(wide.edges.size() == 50000 && many.paths.size() == 9999 && many.cut.size() == 9999,
          "high flow");
    const auto separated = node_disjoint(wide);
    check(separated.paths == many.paths && separated.direct_link &&
          separated.cut_nodes.size() == 9998, "high node flow");
    for (int i = 1; i < 9999; ++i)
        check(separated.cut_nodes[i-1] == id(i), "sorted internal separator");
    for (int i = 1; i <= 9999; ++i) {
        Path expected{id(0), id(i)};
        if (i != 9999) expected.push_back(id(9999));
        check(many.paths[i-1] == expected && many.cut[i-1] == Link{id(0),id(i)}, "wide certificate");
    }
}

}  // namespace

int main() {
    exhaustive();
    traps();
    stress();
    std::cout << "Link- and node-disjoint paths and cuts passed on 3346 DAGs, reroutes and 9999 units of flow\n";
}
