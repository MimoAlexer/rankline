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
using Cost = std::int64_t;
using Limit = std::optional<std::uint64_t>;
using Row = std::vector<int>;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

Graph graph(int n) {
    Graph g;
    for (int i = 0; i < n; ++i)
        g.nodes.push_back({"vertex " + std::to_string(10000+i), "Repeated display label"});
    return g;
}

CorridorAnalysis analyze(Graph g, int source, int target, bool weighted, Limit limit) {
    Selection s;
    s.mode = Mode::corridor;
    s.start = g.nodes[source].id;
    s.target = g.nodes[target].id;
    s.weighted = weighted;
    s.detour = limit;
    s.explain_corridor = true;
    select(g, s);
    check(s.analysis.has_value(), "missing analysis");
    return std::move(*s.analysis);
}

struct Paths {
    Cost cost = -1;
    Row forward, backward;
};

using Table = std::vector<std::vector<Paths>>;

Cost weight(const Graph& g, std::size_t i, bool weighted) {
    return weighted && !g.edge_labels[i].empty() ? std::stoll(g.edge_labels[i]) : 1;
}

// Positive costs make every minimum prefix and suffix simple. Enumerate
// all simple paths independently of the reported predecessor trees. Keep
// both tie orders: from the first vertex and from the last vertex.
Table enumerate(const Graph& g, bool weighted) {
    const int n = static_cast<int>(g.nodes.size());
    Table table(n, std::vector<Paths>(n));
    Row path;
    const auto visit = [&](auto&& self, int v, Cost cost) -> void {
        path.push_back(v);
        auto& best = table[path.front()][v];
        if (best.cost < 0 || cost < best.cost) best = {cost, path, path};
        else if (cost == best.cost) {
            if (path < best.forward) best.forward = path;
            if (std::lexicographical_compare(path.rbegin(), path.rend(),
                                             best.backward.rbegin(), best.backward.rend()))
                best.backward = path;
        }
        for (std::size_t i = 0; i < g.edges.size(); ++i) {
            const auto [a,b] = g.edges[i];
            if (v == a && std::find(path.begin(), path.end(), b) == path.end())
                self(self, b, cost + weight(g, i, weighted));
        }
        path.pop_back();
    };
    for (int i = 0; i < n; ++i) visit(visit, i, 0);
    return table;
}

void verify(const Graph& g, const Table& table, int a, int b, bool weighted, Limit limit) {
    const auto info = analyze(g, a, b, weighted, limit);
    const auto test = [&](int u, int v, Cost step) {
        const auto& from = g.nodes[u].id;
        const auto actual = step ? corridor_witness(info, from, g.nodes[v].id)
                                 : corridor_witness(info, from);
        const auto& prefix = table[a][u];
        const auto& suffix = table[v][b];
        if (prefix.cost < 0 || suffix.cost < 0) {
            check(actual.walk.empty() && actual.cost == -1 && actual.extra == -1 && !actual.selected,
                  "unavailable witness needs empty walk and missing costs");
            return;
        }
        Row expected = prefix.backward;
        // A vertex appears at the junction once. For an edge the suffix
        // begins at its destination, even if a loop repeats the vertex.
        expected.insert(expected.end(), suffix.forward.begin() + (step ? 0 : 1), suffix.forward.end());
        const Cost cost = prefix.cost + step + suffix.cost;
        const Cost extra = cost - table[a][b].cost;
        const bool eligible = !limit || static_cast<std::uint64_t>(extra) <= *limit;
        check(actual.walk == expected, "wrong canonical witness sequence");
        check(actual.cost == cost && actual.extra == extra && actual.selected == eligible,
              "wrong witness cost, detour or budget status");
    };
    for (int v = 0; v < static_cast<int>(g.nodes.size()); ++v) test(v, v, 0);
    for (std::size_t i = 0; i < g.edges.size(); ++i)
        test(g.edges[i].first, g.edges[i].second, weight(g, i, weighted));
}

int exhaustive() {
    int queries = 0;
    for (int mask = 0; mask < 512; ++mask) {
        auto g = graph(3);
        for (int i = 0; i < 9; ++i) if (mask & (1 << i)) {
            g.edges.emplace_back(i/3, i%3);
            g.edge_labels.push_back(i % 4 == 0 ? "" : i % 2 ? "002" : "5");
        }
        for (bool weighted : {false, true}) {
            const auto table = enumerate(g, weighted);
            for (int a = 0; a < 3; ++a) for (int b = 0; b < 3; ++b) {
                if (table[a][b].cost < 0) continue;
                for (Limit limit : {Limit{0}, Limit{2}, Limit{}}) {
                    verify(g, table, a, b, weighted, limit);
                    ++queries;
                }
            }
        }
    }
    return queries;
}

void ties() {
    // Enter 5 via 2,3 (smallest predecessor 3), leave via 6,9
    // (smallest successor 6). The return link revisits the whole chain.
    auto g = graph(11);
    g.edges = {{0,1},{0,2},{1,4},{2,3},{3,5},{4,5},{5,5},{5,6},
               {5,7},{6,9},{7,8},{8,10},{9,10},{10,0}};
    g.edge_labels.resize(g.edges.size());
    g.edge_labels[6] = "1000000000";
    for (bool weighted : {false, true}) {
        const auto table = enumerate(g, weighted);
        verify(g, table, 0, 10, weighted, 0);
        verify(g, table, 0, 10, weighted, std::numeric_limits<std::uint64_t>::max());
        verify(g, table, 5, 5, weighted, 1);
    }
    const auto info = analyze(g, 0, 10, true, 0);
    const auto& id = g.nodes[5].id;
    const auto loop = corridor_witness(info, id, id);
    check(loop.walk == Row{0,2,3,5,5,6,9,10} && !loop.selected &&
          loop.cost == 1000000006 && loop.extra == 1000000000, "over-budget loop was lost");
}

void errors() {
    auto g = graph(6);
    g.edges = {{0,1},{1,2},{1,3},{3,3},{4,5},{5,2}};
    g.edge_labels.resize(g.edges.size(), "arbitrary label");
    verify(g, enumerate(g, false), 1, 2, false, std::nullopt);
    const auto info = analyze(g, 1, 2, false, std::nullopt);
    const auto reject = [&](const std::string& u, const std::optional<std::string>& v = std::nullopt) {
        try { corridor_witness(info, u, v); }
        catch (const std::runtime_error&) { return; }
        throw std::runtime_error("unknown vertex or directed edge was accepted");
    };
    reject("absent");
    reject("absent", g.nodes[1].id);
    reject(g.nodes[1].id, "absent");
    reject(g.nodes[2].id, g.nodes[1].id);  // Only the reverse edge exists.
    reject(g.nodes[1].id, g.nodes[1].id);
}

void deep() {
    constexpr int n = 10000;
    constexpr Cost unit = 1000000000;
    auto g = graph(n);
    for (int u = 0; u < n; ++u) g.edges.emplace_back(u, (u+1)%n);
    g.edge_labels.resize(n, std::to_string(unit));
    const auto& first = g.nodes.front().id;
    const auto& last = g.nodes.back().id;
    // The closing edge needs both a full n-1 link prefix and suffix.
    for (Cost cap : {n*unit-1, n*unit}) {
        const auto info = analyze(g, 0, n-1, true, cap);
        const auto cycle = corridor_witness(info, last, first);
        check(cycle.walk.size() == 2*n && cycle.cost == (2*n-1)*unit &&
              cycle.extra == n*unit && cycle.selected == (cap == n*unit), "deep return walk");
        for (int i = 0; i < 2*n; ++i)
            check(cycle.walk[i] == i % n, "deep witness lost a repeated visit");
        const auto direct = corridor_witness(info, g.nodes[n/2].id);
        check(direct.walk.size() == n && direct.cost == (n-1)*unit &&
              !direct.extra && direct.selected, "deep through-node witness");
        for (int i = 0; i < n; ++i) check(direct.walk[i] == i, "deep direct witness order");
    }
}

}  // namespace

int main() {
    try {
        const auto count = exhaustive();
        ties();
        errors();
        deep();
        std::cout << "Witnesses passed on " << count
                  << " reachable queries, loops, ties and a 20000-vertex walk\n";
    } catch (const std::exception& e) {
        std::cerr << "Witness test failed. " << e.what() << '\n';
        return 1;
    }
}
