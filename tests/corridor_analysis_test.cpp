#include "select.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using namespace rankline;
using Cost = std::int64_t;
using Limit = std::optional<std::uint64_t>;
using Matrix = std::vector<std::vector<Cost>>;
constexpr Cost missing = Cost{1} << 55;
constexpr auto unlimited = std::numeric_limits<std::uint64_t>::max();

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

Graph graph(int n) {
    Graph g;
    g.title = "Costs & witnesses";
    g.direction = Direction::lr;
    for (int v = 0; v < n; ++v) {
        auto id = "id " + std::to_string(100 + v);
        g.nodes.push_back({id, "Label " + id});
    }
    return g;
}

void add(Graph& g, int u, int v, int amount) {
    g.edges.emplace_back(u, v);
    g.edge_labels.push_back(amount == 1 ? "" : "000" + std::to_string(amount));
}

void same(const Graph& a, const Graph& b) {
    check(a.title == b.title && a.direction == b.direction && a.nodes.size() == b.nodes.size(),
          "graph metadata or vertex count changed");
    for (std::size_t i = 0; i < a.nodes.size(); ++i)
        check(a.nodes[i].id == b.nodes[i].id && a.nodes[i].label == b.nodes[i].label,
              "wrong projected ID or label");
    check(a.edges == b.edges && a.edge_labels == b.edge_labels, "wrong projected arcs or labels");
}

// Keep the direct costs separate from the closure. A positive self-loop
// remains a valid edge even though the diagonal distance is zero.
struct Oracle {
    const Graph& g;
    const bool weighted;
    const int n;
    Matrix arc, dist;

    Oracle(const Graph& input, bool costs)
        : g(input), weighted(costs), n(static_cast<int>(g.nodes.size())),
          arc(n, std::vector<Cost>(n, missing)) {
        for (std::size_t i = 0; i < g.edges.size(); ++i) {
            const auto [u,v] = g.edges[i];
            const auto& label = g.edge_labels[i];
            arc[u][v] = weighted && !label.empty() ? std::stoll(label) : 1;
        }
        dist = arc;
        for (int i = 0; i < n; ++i) dist[i][i] = 0;
        for (int k = 0; k < n; ++k) for (int i = 0; i < n; ++i) for (int j = 0; j < n; ++j)
            dist[i][j] = std::min(dist[i][j], dist[i][k] + dist[k][j]);
    }

    // Follow actual pointers through original directed links. Every step
    // must be the smallest-index tight choice, even off the selected graph.
    Cost trace(const CorridorAnalysis& report, int start, int end, bool prefix) const {
        const Cost expected = prefix ? dist[end][start] : dist[start][end];
        int v = start;
        Cost sum = 0;
        for (int steps = 0; steps < n; ++steps) {
            const auto& node = report.nodes[v];
            const int actual = prefix ? node.previous : node.next;
            if (expected == missing || v == end) {
                check(actual == -1, "unexpected terminal or unreachable pointer");
                if (expected == missing) return -1;
                check(sum == expected, "pointer walk cost mismatch");
                return sum;
            }
            int smallest = -1;
            for (int i = 0; i < n; ++i) {
                const bool tight = prefix ? dist[end][i] + arc[i][v] == dist[end][v]
                                          : arc[v][i] + dist[i][end] == dist[v][end];
                if (tight) {
                    smallest = i;
                    break;
                }
            }
            check(smallest >= 0 && actual == smallest, "wrong predecessor or successor");
            sum += prefix ? arc[actual][v] : arc[v][actual];
            v = actual;
        }
        throw std::runtime_error("cyclic analysis pointer chain");
    }

    // Count cheapest routes by exact hop count using the closure. All
    // positive-cost optima are simple, so n-1 steps suffice.
    void statistics(const Selection& s, int a, int b) const {
        std::vector<int> ways(n);
        ways[a] = 1;
        int count = 0, low = n, high = -1;
        for (int hops = 0; hops < n; ++hops) {
            if (ways[b]) {
                count += ways[b];
                low = std::min(low, hops);
                high = hops;
            }
            std::vector<int> next(n);
            for (auto [u,v] : g.edges)
                if (dist[a][u] + arc[u][v] == dist[a][v]) next[v] += ways[u];
            ways = std::move(next);
        }
        check(s.distance == dist[a][b] && s.shortest_paths == std::to_string(count),
              "wrong optimum or cheapest path count");
        if (weighted) check(s.min_hops == low && s.max_hops == high, "wrong optimum hop range");
    }

    void inspect(const Selection& s, const Graph& result, int a, int b, Limit limit) const {
        check(s.analysis && s.explain_corridor && s.mode == Mode::corridor && s.weighted == weighted &&
              s.start == g.nodes[a].id && s.target == g.nodes[b].id && s.detour == limit,
              "missing analysis or changed request");
        const auto& report = *s.analysis;
        check(report.nodes.size() == g.nodes.size() && report.edges.size() == g.edges.size() &&
              s.original_nodes == n && s.original_edges == static_cast<int>(g.edges.size()),
              "analysis must cover the original graph");
        statistics(s, a, b);

        std::vector<Cost> from(n), to(n);
        for (int v = 0; v < n; ++v) {
            from[v] = trace(report, v, a, true);
            to[v] = trace(report, v, b, false);
        }
        const auto extra = [&](int u, int v, Cost step) -> Cost {
            if (from[u] < 0 || to[v] < 0) return -1;
            return from[u] + step + to[v] - dist[a][b];
        };
        const auto keep = [&](Cost value) {
            return value >= 0 && (!limit || static_cast<std::uint64_t>(value) <= *limit);
        };
        // The next useful threshold can come from a missing link even
        // when all reachable nodes are already present in the corridor.
        Cost next = missing;
        const auto consider = [&](Cost cost) {
            if (cost >= 0 && !keep(cost)) next = std::min(next, cost);
        };
        Graph expected = graph(0);
        std::vector<int> index(n, -1);
        for (int v = 0; v < n; ++v) {
            const auto& row = report.nodes[v];
            const auto cost = extra(v, v, 0);
            check(row.id == g.nodes[v].id && row.from_start == from[v] && row.to_target == to[v] &&
                  row.extra == cost && row.selected == keep(cost), "wrong node analysis");
            consider(cost);
            if (!keep(cost)) continue;
            index[v] = static_cast<int>(expected.nodes.size());
            expected.nodes.push_back(g.nodes[v]);
        }
        for (std::size_t i = 0; i < g.edges.size(); ++i) {
            const auto [u,v] = g.edges[i];
            const auto& row = report.edges[i];
            const auto cost = extra(u, v, arc[u][v]);
            check(row.from == u && row.to == v && row.cost == arc[u][v] &&
                  row.extra == cost && row.selected == keep(cost), "wrong edge analysis");
            consider(cost);
            if (!keep(cost)) continue;
            check(index[u] >= 0 && index[v] >= 0, "selected edge lacks endpoint");
            expected.edges.emplace_back(index[u], index[v]);
            expected.edge_labels.push_back(g.edge_labels[i]);
        }
        check(report.next_detour == (next == missing ? -1 : next),
              "wrong threshold for adding a reachable node or edge");
        same(result, expected);
    }

    void exercise(int a, int b, Limit limit) const {
        Selection s;
        s.mode = Mode::corridor;
        s.start = g.nodes[a].id;
        s.target = g.nodes[b].id;
        s.detour = limit;
        s.weighted = weighted;
        s.explain_corridor = true;
        if (dist[a][b] == missing) {
            auto result = g;
            try { select(result, s); }
            catch (const std::runtime_error&) {
                same(result, g);
                return;
            }
            throw std::runtime_error("unreachable query accepted");
        }
        // Both executions must reproduce the same uniquely determined
        // report, including on reuse of an already populated Selection.
        for (int i = 0; i < 2; ++i) {
            auto result = g;
            select(result, s);
            inspect(s, result, a, b, limit);
        }
        auto result = g;
        s.explain_corridor = false;
        select(result, s);
        check(!s.analysis, "disabled explanation left a stale analysis");
        statistics(s, a, b);
        auto explained = g;
        s.explain_corridor = true;
        select(explained, s);
        same(result, explained);
    }
};

void exhaustive() {
    for (int mask = 0; mask < 512; ++mask) {
        auto g = graph(3);
        for (int i = 0; i < 9; ++i)
            if (mask & (1 << i)) add(g, i/3, i%3, 1 + (i/3 + 2*(i%3)) % 3);
        for (bool weighted : {false, true}) {
            const Oracle oracle(g, weighted);
            for (int a = 0; a < 3; ++a) for (int b = 0; b < 3; ++b) {
                oracle.exercise(a, b, std::nullopt);
                oracle.exercise(a, b, 0);
                oracle.exercise(a, b, 2);
            }
        }
    }
}

void ties() {
    // Both BFS directions encounter the larger tied index first. Node 0
    // can only reach the target, 7 and 8 only have prefixes, 9 has neither.
    auto g = graph(10);
    for (auto [u,v] : std::vector<Edge>{{0,6},{1,4},{2,3},{3,5},{4,5},{5,7},
                                       {6,1},{6,2},{7,8},{8,8},{9,9}})
        add(g, u, v, 7);
    g.edge_labels[1] = "route, not a weight";
    Oracle(g, false).exercise(6, 5, 0);

    // The direct arc ties two two-hop alternatives. Swap their costs
    // so the smallest valid predecessor or successor settles last.
    for (int k : {1, 5}) {
        auto tie = graph(8);
        add(tie, 0, 4, 8);
        add(tie, 1, 5, 6-k);
        add(tie, 2, 5, k);
        add(tie, 3, 1, 7);
        add(tie, 4, 1, k);
        add(tie, 4, 2, 6-k);
        add(tie, 4, 5, 6);
        add(tie, 5, 1, 10);
        add(tie, 5, 6, 1);
        add(tie, 6, 7, 1);
        add(tie, 7, 7, 500);
        const Oracle oracle(tie, true);
        for (Limit cap : {Limit{0}, Limit{11}, Limit{unlimited}, Limit{}}) {
            oracle.exercise(4, 5, cap);
            oracle.exercise(5, 5, cap);
        }
    }
}

void large_costs() {
    auto g = graph(9);
    for (int v = 0; v < 9; ++v) add(g, v, (v+1)%9, 1000000000);
    const Oracle ring(g, true);
    for (auto limit : {0ULL, 8999999999ULL, 9000000000ULL}) {
        ring.exercise(1, 6, limit);
        ring.exercise(2, 2, limit);
    }

    std::mt19937 rng(161);
    const int amounts[]{1, 2, 3, 5, 999999999, 1000000000};
    for (int i = 0; i < 512; ++i) {
        const int n = 4 + static_cast<int>(rng() % 6);
        auto varied = graph(n);
        for (int u = 0; u < n; ++u) for (int v = 0; v < n; ++v)
            if (rng() % 3 == 0) add(varied, u, v, amounts[rng() % 6]);
        const int a = static_cast<int>(rng() % n), b = static_cast<int>(rng() % n);
        for (bool weighted : {false, true}) {
            const Oracle oracle(varied, weighted);
            oracle.exercise(a, b, 0);
            oracle.exercise(a, b, 1000000001);
            oracle.exercise(a, b, unlimited);
        }
    }
}

}  // namespace

int main() {
    try {
        exhaustive();
        ties();
        large_costs();
    } catch (const std::exception& ex) {
        std::cerr << "Corridor analysis test failed. " << ex.what() << '\n';
        return 1;
    }
    std::cout << "Corridor analysis passed on 27648 exhaustive queries, pointer ties and 64-bit costs\n";
}
