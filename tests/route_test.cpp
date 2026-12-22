#include "route.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>

namespace {

using namespace rankline;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

std::string id(int i) { return std::to_string(10000 + i); }

Graph nodes(int n) {
    Graph graph;
    for (int i = 0; i < n; ++i) graph.nodes.push_back({id(i), "same label"});
    return graph;
}

// Number the 15 possible forward edges in a six-position topological order.
int bit(int from, int to) { return 1 << (to * (to - 1) / 2 + from); }

void exhaustive() {
    // Scramble the external IDs so traversal and lexicographic order differ.
    const std::array<int, 6> vertex{4, 1, 5, 0, 3, 2};
    std::array<int, 6> rank{};
    for (int i = 0; i < 6; ++i) rank[vertex[i]] = i;
    int cases = 0, routes = 0;
    for (int mask = 0; mask < (1 << 15); ++mask) {
        int used = 0, needed = 63, required_edges = mask, paths = 0;
        // Each subset of the four intermediate positions specifies one
        // possible source-to-target path. Intersect every path that exists.
        for (int middle = 0; middle < 16; ++middle) {
            const int path = 1 | (middle << 1) | (1 << 5);
            int last = 0, arcs = 0;
            for (int v = 1; v < 6; ++v) {
                if (!(path & (1 << v))) continue;
                arcs |= bit(last, v);
                last = v;
            }
            if ((mask & arcs) != arcs) continue;
            used |= path;
            needed &= path;
            required_edges &= arcs;
            ++paths;
        }
        if (used != 63) continue;
        ++cases;
        routes += paths;

        Graph g = nodes(6);
        for (int a = 0; a < 6; ++a) for (int b = 0; b < 6; ++b) {
            if (rank[a] >= rank[b] || !(mask & bit(rank[a], rank[b]))) continue;
            g.edges.emplace_back(a, b);
            // Every complete route costs five, regardless of hop count.
            g.edge_labels.push_back(std::to_string(rank[b] - rank[a]));
        }
        RouteFacts expected;
        for (int u = 0; u < 6; ++u) {
            const auto here = id(vertex[u]);
            if (needed & (1 << u)) expected.required_nodes.push_back(here);
            int degree = 0;
            for (int v = u + 1; v < 6; ++v) {
                if (mask & bit(u, v)) ++degree;
                if (required_edges & bit(u, v)) expected.required_edges.emplace_back(here, id(vertex[v]));
            }
            if (degree > 1) expected.branch_nodes.push_back(here);
        }
        std::sort(expected.branch_nodes.begin(), expected.branch_nodes.end());
        const auto facts = route_facts(g);
        check(facts.query_nodes == 6 && facts.query_edges == g.edges.size(), "query size");
        check(facts.required_nodes == expected.required_nodes, "required node intersection");
        check(facts.required_edges == expected.required_edges, "required edge intersection");
        check(facts.branch_nodes == expected.branch_nodes, "branch IDs and order");
    }
    check(cases == 3346 && routes == 21041, "missing exhaustive cases");
}

void rejects(int n, const std::vector<Edge>& edges) {
    auto g = nodes(n);
    g.edges = edges;
    g.edge_labels.resize(edges.size());
    try { route_facts(g); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("accepted a malformed route graph");
}

void boundaries() {
    const auto facts = route_facts(nodes(1));
    check(facts.query_nodes == 1 && !facts.query_edges && facts.required_nodes.size() == 1 &&
          facts.required_nodes.front() == id(0) && facts.required_edges.empty() &&
          facts.branch_nodes.empty(), "one empty route");
    rejects(0, {});
    rejects(3, {{0,2},{1,2}});
    rejects(3, {{0,1},{0,2}});
    rejects(4, {{0,1},{1,2},{2,1},{2,3}});
    rejects(3, {{0,1},{1,1},{1,2}});
    rejects(2, {{0,2}});
}

void stress() {
    auto chain = nodes(10000);
    for (int i = 1; i < 10000; ++i) chain.edges.emplace_back(i, i-1);
    chain.edge_labels.resize(chain.edges.size());
    const auto path = route_facts(chain);
    check(path.required_nodes.size() == 10000 && path.required_edges.size() == 9999 &&
          path.branch_nodes.empty(), "deep chain");
    for (int i = 0; i < 10000; ++i) {
        check(path.required_nodes[i] == id(9999-i), "chain node order");
        if (i < 9999)
            check(path.required_edges[i] == std::make_pair(id(9999-i), id(9998-i)), "chain edge order");
    }

    auto many = nodes(10000);
    for (int i = 0; i < 10000; ++i) {
        const int span = i < 15 ? 6 : 5;
        for (int j = 1; j <= span && i+j < 10000; ++j) {
            many.edges.emplace_back(i, i+j);
            many.edge_labels.push_back(std::to_string(j));
        }
    }
    const auto f = route_facts(many);
    check(f.query_nodes == 10000 && f.query_edges == 50000, "large route union");
    check(f.required_nodes == std::vector<std::string>{id(0), id(9999)} &&
          f.required_edges.empty() && f.branch_nodes.size() == 9998, "overlapping bypasses");
    for (int i = 0; i < 9998; ++i) check(f.branch_nodes[i] == id(i), "large branch order");
}

}  // namespace

int main() {
    exhaustive();
    boundaries();
    stress();
    std::cout << "Route facts passed on 3346 DAGs, 21041 paths, a deep chain and 50000 edges\n";
}
