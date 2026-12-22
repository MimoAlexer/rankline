#include "select.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

using namespace rankline;
using Cost = std::uint64_t;
using Limit = std::optional<Cost>;
constexpr Cost infinity = std::numeric_limits<Cost>::max();
constexpr int billion = 1000000000;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

Graph nodes(int n) {
    Graph g;
    g.title = "Weighted walks";
    g.direction = Direction::bt;
    for (int i = 0; i < n; ++i) {
        auto id = "v" + std::to_string(10000 + i);
        g.nodes.push_back({id, "Node " + id});
    }
    return g;
}

void link(Graph& g, int a, int b, int cost) {
    g.edges.emplace_back(a, b);
    if (cost == 1 && a != b) g.edge_labels.emplace_back();
    else g.edge_labels.push_back((a % 2 ? "000" : "") + std::to_string(cost));
}

void same(const Graph& a, const Graph& b) {
    check(a.title == b.title && a.direction == b.direction && a.nodes.size() == b.nodes.size(),
          "wrong graph properties or node count");
    for (std::size_t i = 0; i < a.nodes.size(); ++i)
        check(a.nodes[i].id == b.nodes[i].id && a.nodes[i].label == b.nodes[i].label,
              "wrong node ID, order or label");
    check(a.edges == b.edges && a.edge_labels == b.edge_labels, "wrong edge, order or cost text");
}

struct Optimum {
    Cost cost;
    int shortest, longest;
    std::string count;
};

Selection query(const Graph& g, int start, int target, Limit limit) {
    Selection q;
    q.mode = Mode::corridor;
    q.weighted = true;
    q.start = g.nodes[start].id;
    q.target = g.nodes[target].id;
    q.detour = limit;
    return q;
}

void verify(const Graph& g, Selection q, const Optimum& optimum, const Graph& expected) {
    const auto run = [&](Selection input) {
        auto result = g;
        auto request = input;
        select(result, request);
        check(request.mode == input.mode && request.weighted && request.detour == input.detour &&
              request.start == input.start && request.target == input.target, "query changed");
        check(request.original_nodes == static_cast<int>(g.nodes.size()) &&
              request.original_edges == static_cast<int>(g.edges.size()), "wrong original size");
        check(request.distance == static_cast<std::int64_t>(optimum.cost) &&
              request.min_hops == optimum.shortest && request.max_hops == optimum.longest &&
              request.shortest_paths == optimum.count, "wrong cheapest route statistics");
        same(result, expected);
    };
    run(q);
    if (q.detour && !*q.detour) {
        q.mode = Mode::route;
        q.detour.reset();
        run(q);
    }
}

void reject(const Graph& g, Selection q, bool malformed) {
    auto result = g;
    try { select(result, q); }
    catch (const std::runtime_error& ex) {
        const std::string message = ex.what();
        if (malformed) {
            check(message.find(g.nodes[2].id) != std::string::npos &&
                  message.find(g.nodes[3].id) != std::string::npos,
                  "invalid cost on disconnected link was not diagnosed");
        } else check(message.find("no directed path") != std::string::npos, "unexpected query failure");
        same(result, g);
        return;
    }
    throw std::runtime_error("invalid cost or unreachable query accepted");
}

// Erasing cycles before and after a chosen edge preserves that edge and
// never raises cost. Every least-cost witness therefore needs at most
// 2n-1 hops. Record minima from actual walks, without a shortest-path search.
void enumerate(const Graph& g, int start, int target) {
    const int n = static_cast<int>(g.nodes.size());
    check(n <= 4, "walk fixture too large");
    std::vector<Cost> nodes_at(n, infinity), edges_at(g.edges.size(), infinity), weight;
    for (const auto& text : g.edge_labels) weight.push_back(text.empty() ? 1 : std::stoull(text));
    std::vector<std::size_t> path;
    Cost best = infinity;
    int low = 0, high = 0, count = 0;
    const auto walk = [&](auto&& self, int v, Cost value) -> void {
        const int hops = static_cast<int>(path.size());
        if (v == target) {
            if (value < best) {
                best = value;
                low = high = hops;
                count = 0;
            }
            if (value == best) {
                low = std::min(low, hops);
                high = std::max(high, hops);
                ++count;
            }
            nodes_at[start] = std::min(nodes_at[start], value);
            for (auto e : path) {
                const int u = g.edges[e].second;
                nodes_at[u] = std::min(nodes_at[u], value);
                edges_at[e] = std::min(edges_at[e], value);
            }
            // Continue after arrival to include return walks and loops.
        }
        if (hops == 2*n - 1) return;
        for (std::size_t e = 0; e < g.edges.size(); ++e) if (g.edges[e].first == v) {
            path.push_back(e);
            self(self, g.edges[e].second, value + weight[e]);
            path.pop_back();
        }
    };
    walk(walk, start, 0);
    if (!count) {
        reject(g, query(g, start, target, std::nullopt), false);
        reject(g, query(g, start, target, infinity), false);
        return;
    }

    const Optimum optimum{best, low, high, std::to_string(count)};
    const auto test = [&](Limit limit) {
        const auto eligible = [&](Cost cost) {
            return cost != infinity && (!limit || cost - best <= *limit);
        };
        Graph expected = nodes(0);
        std::vector<int> remap(n, -1);
        for (int i = 0; i < n; ++i) if (eligible(nodes_at[i])) {
            remap[i] = static_cast<int>(expected.nodes.size());
            expected.nodes.push_back(g.nodes[i]);
        }
        for (std::size_t i = 0; i < g.edges.size(); ++i) if (eligible(edges_at[i])) {
            const auto [a,b] = g.edges[i];
            expected.edges.emplace_back(remap[a], remap[b]);
            expected.edge_labels.push_back(g.edge_labels[i]);
        }
        verify(g, query(g, start, target, limit), optimum, expected);
    };
    test(std::nullopt);
    std::vector<Cost> thresholds{0, infinity};
    for (const auto& values : {&nodes_at, &edges_at}) for (Cost c : *values) {
        if (c == infinity || c == best) continue;
        thresholds.push_back(c - best - 1);
        thresholds.push_back(c - best);
    }
    std::sort(thresholds.begin(), thresholds.end());
    thresholds.erase(std::unique(thresholds.begin(), thresholds.end()), thresholds.end());
    for (Cost limit : thresholds) test(limit);
}

void small_graphs() {
    // Every non-loop arc is absent or costs one, two or three units.
    // Include loops at all vertices with distinct positive costs.
    for (int code = 0; code < 4096; ++code) {
        auto g = nodes(3);
        int state = code;
        for (int a = 0; a < 3; ++a) for (int b = 0; b < 3; ++b) {
            if (a == b) link(g, a, b, 1+a);
            else {
                if (state % 4) link(g, a, b, state % 4);
                state /= 4;
            }
        }
        for (int s = 0; s < 3; ++s) for (int t = 0; t < 3; ++t) enumerate(g, s, t);
    }
    std::mt19937 random(160);
    const int costs[]{1, 2, 7, 42, billion-1, billion};
    for (int i = 0; i < 512; ++i) {
        auto g = nodes(4);
        for (int a = 0; a < 4; ++a) for (int b = 0; b < 4; ++b)
            if (random() % 2) link(g, a, b, costs[random() % 6]);
        enumerate(g, i % 4, i / 4 % 4);
    }
}

void malformed() {
    auto g = nodes(4);
    link(g, 0, 1, 1);
    link(g, 2, 3, 1);
    for (const std::string cost : {"0", "000", "1000000001", "9999999999999999999999",
                                   "-1", "+1", " 1", "1 ", "1.0", "2e3", "１", "x"}) {
        g.edge_labels.back() = cost;
        reject(g, query(g, 0, 1, std::nullopt), true);
        reject(g, query(g, 0, 1, 0), true);
        reject(g, query(g, 0, 0, infinity), true);
        reject(g, query(g, 0, 3, 1), true);
    }
    g.edge_labels.back() = std::string(2038, '0') + "1000000000";
    enumerate(g, 2, 3);
}

// One 10^9-cost direct step or two half-cost steps per stage yield
// 2^100 equally cheap routes spanning 100 to 200 hops. A return link
// first becomes eligible at a detour of exactly one full cycle.
void cycle(bool choices) {
    const int stages = choices ? 100 : 9999;
    const int stride = choices ? 2 : 1;
    const int target = stages * stride;
    auto forward = nodes(target+1);
    for (int i = 0; i < target; i += stride) {
        if (choices) link(forward, i, i+1, billion/2);
        link(forward, i, i+stride, billion);
        if (choices) link(forward, i+1, i+2, billion/2);
    }
    const Optimum optimum{Cost(stages)*billion, stages, target,
                          choices ? "1267650600228229401496703205376" : "1"};
    const Cost lap = optimum.cost + billion;
    auto graph = forward;
    link(graph, target, 0, billion);
    for (Cost cap : {Cost{0}, Cost{1} << 32, lap-1})
        verify(graph, query(graph, 0, target, cap), optimum, forward);
    for (Cost cap : {lap, infinity - optimum.cost + 1, infinity})
        verify(graph, query(graph, 0, target, cap), optimum, graph);
    verify(graph, query(graph, 0, target, std::nullopt), optimum, graph);
    const Optimum empty{0,0,0,"1"};
    verify(graph, query(graph, 0, 0, lap-1), empty, nodes(1));
    verify(graph, query(graph, 0, 0, lap), empty, graph);
}

}  // namespace

int main() {
    try {
        small_graphs();
        malformed();
        cycle(true);
        cycle(false);
    } catch (const std::exception& error) {
        std::cerr << "Weighted corridor test failed. " << error.what() << '\n';
        return 1;
    }
    std::cout << "Weighted corridors passed 37376 small queries, cost bounds and 2^100 alternatives\n";
}
