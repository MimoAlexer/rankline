#include "select.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using namespace rankline;
using Bits = std::uint64_t;
using Limit = std::optional<std::uint64_t>;
constexpr Bits maximum = std::numeric_limits<Bits>::max();

void check(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

Graph fixture(int n, std::vector<Edge> edges) {
    Graph g;
    g.title = "Milestones & return links";
    g.direction = Direction::rl;
    for (int i = 0; i < n; ++i) {
        const auto id = "n" + std::to_string(10000 + i);
        g.nodes.push_back({id, "Node " + id});
    }
    g.edges = std::move(edges);
    for (auto [u, v] : g.edges)
        g.edge_labels.push_back(u == v ? "0" : (u+v) % 3 == 0 ? "" :
                                g.nodes[u].id + " → " + g.nodes[v].id);
    return g;
}

void same(const Graph& a, const Graph& b) {
    check(a.title == b.title && a.direction == b.direction && a.nodes.size() == b.nodes.size(),
          "graph metadata or node count changed");
    for (std::size_t i = 0; i < a.nodes.size(); ++i)
        check(a.nodes[i].id == b.nodes[i].id && a.nodes[i].label == b.nodes[i].label,
              "wrong node, order or label");
    check(a.edges == b.edges && a.edge_labels == b.edge_labels, "wrong links, order or labels");
}

Selection query(const Graph& g, int source, int target, Limit limit) {
    Selection s;
    s.mode = Mode::corridor;
    s.start = g.nodes.at(source).id;
    s.target = g.nodes.at(target).id;
    s.detour = limit;
    return s;
}

void rejected(const Graph& g, Selection request) {
    auto actual = g;
    try { select(actual, request); }
    catch (const std::runtime_error&) {
        same(actual, g);
        return;
    }
    throw std::runtime_error("unknown or unreachable corridor accepted");
}

Graph run(const Graph& g, Selection request, int distance, const std::string& paths) {
    auto actual = g;
    const auto input = request;
    select(actual, request);
    check(request.mode == input.mode && request.start == input.start && request.target == input.target &&
          request.detour == input.detour, "query changed during selection");
    check(request.original_nodes == static_cast<int>(g.nodes.size()) &&
          request.original_edges == static_cast<int>(g.edges.size()), "wrong input size");
    check(request.distance == distance && request.shortest_paths == paths,
          "wrong shortest distance or count");
    return actual;
}

struct Walks {
    Bits nodes = 0, edges = 0, count = 0;
};

// If a walk visits an edge, erase cycles on either side of that edge.
// Its shortest witness uses at most (n-1) + 1 + (n-1) steps. Enumerating
// all walks through that length therefore also solves the unbounded case.
void enumerate(const Graph& g, int source, int target) {
    check(g.nodes.size() <= 6 && g.edges.size() <= 64, "walk fixture too large");
    std::vector<Walks> lengths(2*g.nodes.size());
    const auto visit = [&](auto&& self, int u, std::size_t depth, Bits nodes, Bits edges) -> void {
        nodes |= Bits{1} << u;
        if (u == target) {
            auto& at = lengths[depth];
            at.nodes |= nodes;
            at.edges |= edges;
            ++at.count;
            // A valid walk may leave the target again and return later.
        }
        if (depth + 1 == lengths.size()) return;
        for (std::size_t i = 0; i < g.edges.size(); ++i)
            if (g.edges[i].first == u)
                self(self, g.edges[i].second, depth+1, nodes, edges | (Bits{1} << i));
    };
    visit(visit, source, 0, 0, 0);

    const auto first = std::find_if(lengths.begin(), lengths.end(),
                                    [](const Walks& w) { return w.count != 0; });
    if (first == lengths.end()) {
        for (Limit limit : {Limit{}, Limit{0}, Limit{maximum}}) rejected(g, query(g, source, target, limit));
        return;
    }
    const auto shortest = static_cast<int>(first - lengths.begin());
    const auto paths = std::to_string(first->count);
    const auto test = [&](Limit limit) {
        Bits nodes = 0, edges = 0;
        for (auto it = first; it != lengths.end(); ++it) {
            if (limit && static_cast<Bits>(it - first) > *limit) break;
            nodes |= it->nodes;
            edges |= it->edges;
        }
        const auto s = query(g, source, target, limit);
        const auto result = run(g, s, shortest, paths);
        check(result.title == g.title && result.direction == g.direction, "lost graph attributes");

        // Compare by original node identities, independently of the
        // production renumbering used to form the selected graph.
        std::size_t n = 0, m = 0;
        for (std::size_t i = 0; i < g.nodes.size(); ++i) if (nodes & (Bits{1} << i)) {
            const auto& node = result.nodes.at(n++);
            check(node.id == g.nodes[i].id && node.label == g.nodes[i].label, "wrong walk vertex");
        }
        for (std::size_t i = 0; i < g.edges.size(); ++i) if (edges & (Bits{1} << i)) {
            const auto [u,v] = g.edges[i];
            const auto [a,b] = result.edges.at(m);
            check(result.nodes.at(a).id == g.nodes[u].id && result.nodes.at(b).id == g.nodes[v].id &&
                  result.edge_labels.at(m) == g.edge_labels[i], "wrong directed walk edge");
            ++m;
        }
        check(n == result.nodes.size() && m == result.edges.size() && m == result.edge_labels.size(),
              "retained a vertex or link with no qualifying walk");
        if (limit && !*limit) {
            auto route = s;
            route.mode = Mode::route;
            route.detour.reset();
            same(result, run(g, route, shortest, paths));
        }
    };
    test(std::nullopt);
    test(Bits{1} << 32);  // Truncation to a 32-bit detour would keep only shortest paths.
    test(maximum);
    for (std::size_t extra = 0; extra < lengths.size(); ++extra) test(extra);
}

void exhaustive() {
    for (unsigned mask = 0; mask < 512; ++mask) {
        std::vector<Edge> edges;
        for (int i = 0; i < 9; ++i) if (mask & (1u << i)) edges.emplace_back(i/3, i%3);
        const auto g = fixture(3, std::move(edges));
        for (int a = 0; a < 3; ++a) for (int b = 0; b < 3; ++b) enumerate(g, a, b);
    }
    for (unsigned mask = 0; mask < 4096; ++mask) {
        std::vector<Edge> edges;
        int bit = 0;
        for (int u = 0; u < 4; ++u) for (int v = 0; v < 4; ++v)
            if (u != v && (mask & (1u << bit++))) edges.emplace_back(u, v);
        enumerate(fixture(4, std::move(edges)), 1, 3);
    }
}

void examples() {
    // Either loop can be taken within one extra hop. Their union also
    // admits walks that take both, which is intentional.
    const auto loops = fixture(4, {{0,1},{1,1},{1,2},{2,2},{2,3}});
    same(run(loops, query(loops, 0, 3, 1), 3, "1"), loops);
    enumerate(loops, 0, 3);

    // The tail reachable from 1 cannot return to the destination, while
    // node 0 reaches the destination but cannot be reached from 1.
    const auto g = fixture(6, {{0,1},{1,2},{1,3},{1,4},{2,1},{2,3},{3,2},{3,3},{4,5},{5,5}});
    enumerate(g, 1, 3);
    enumerate(g, 3, 3);
    enumerate(g, 1, 1);
    enumerate(g, 5, 0);
    auto missing = query(g, 1, 3, std::nullopt);
    missing.start = "missing";
    rejected(g, missing);
    missing = query(g, 1, 3, 0);
    missing.target = "missing";
    rejected(g, missing);
}

// Consecutive levels are completely connected. Closing the graph with
// one back edge produces a cycle of length distance+1. That edge becomes
// eligible at exactly that much extra distance, even for start == target.
void layered(int width, int levels, const std::string& paths) {
    const int target = 1 + width*levels, distance = levels+1;
    std::vector<Edge> edges;
    for (int u = 0; u < target; ++u) {
        const int next = u ? 1 + width*((u-1)/width + 1) : 1;
        const int size = next == target ? 1 : width;
        for (int i = 0; i < size; ++i) edges.emplace_back(u, next+i);
    }
    const auto forward = fixture(target+1, edges);
    edges.emplace_back(target, 0);
    const auto cycle = fixture(target+1, std::move(edges));
    same(run(cycle, query(cycle, 0, target, distance), distance, paths), forward);
    same(run(cycle, query(cycle, 0, target, distance+1), distance, paths), cycle);
    same(run(cycle, query(cycle, 0, target, std::nullopt), distance, paths), cycle);
    same(run(cycle, query(cycle, 0, target, maximum-distance+1), distance, paths), cycle);
    same(run(cycle, query(cycle, 0, target, maximum), distance, paths), cycle);
    same(run(cycle, query(cycle, 0, 0, distance), 0, "1"), fixture(1, {}));
    same(run(cycle, query(cycle, 0, 0, distance+1), 0, "1"), cycle);
}

}  // namespace

int main() {
    try {
        exhaustive();
        examples();
        layered(2, 100, "1267650600228229401496703205376");  // 2^100
        layered(1, 9998, "1");
    } catch (const std::exception& e) {
        std::cerr << "Corridor test failed. " << e.what() << '\n';
        return 1;
    }
    std::cout << "Corridors passed on 8704 exhaustive queries, detours, cycles and 10000-node depth\n";
}
