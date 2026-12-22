#include "layout.hpp"

#include <algorithm>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>

namespace {

using namespace rankline;
using Row = std::vector<int>;
using Rows = std::vector<Row>;
using Edges = std::vector<Edge>;
using Count = std::uint64_t;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

// Small-graph reference. Find SCCs by mutual reachability, then retain
// one constraint and one cost term per original intercomponent link.
struct Oracle {
    Rows groups;
    Row owner, initial, least;
    Edges links;
    int depth;
    Count before, after;

    Count cost(const Row& heights) const {
        Count total = 0;
        for (auto [u, v] : links) {
            check(heights[v] > heights[u], "infeasible reference heights");
            total += heights[v] - heights[u] - 1;
        }
        return total;
    }

    Oracle(int n, const Edges& edges) {
        std::vector<std::vector<bool>> reach(n, std::vector<bool>(n));
        for (int i = 0; i < n; ++i) reach[i][i] = true;
        for (auto [u, v] : edges) reach[u][v] = true;
        for (int k = 0; k < n; ++k) for (int i = 0; i < n; ++i)
            for (int j = 0; j < n; ++j)
                if (reach[i][k] && reach[k][j]) reach[i][j] = true;
        for (int v = 0; v < n; ++v) {
            int root = 0;
            while (!reach[root][v] || !reach[v][root]) ++root;
            if (root == v) groups.emplace_back();
            owner.push_back(root == v ? static_cast<int>(groups.size()) - 1 : owner[root]);
            groups[owner[v]].push_back(v);
        }
        for (auto [u, v] : edges)
            if (owner[u] != owner[v]) links.emplace_back(owner[u], owner[v]);

        // Repeated relaxation computes the global depth independently of
        // the layout solver. Every link advances in this enumeration order.
        initial.resize(groups.size());
        for (std::size_t pass = 0; pass < groups.size(); ++pass)
            for (auto [u, v] : links) initial[v] = std::max(initial[v], initial[u] + 1);
        depth = *std::max_element(initial.begin(), initial.end());
        before = after = cost(initial);
        least = initial;
        Row order(groups.size()), candidate(groups.size());
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(), [&](int a, int b) { return initial[a] < initial[b]; });

        // Enumerate every feasible assignment in [0, depth]. Take the
        // coordinatewise minimum over all assignments of minimum cost.
        auto visit = [&](auto&& self, std::size_t i) -> void {
            if (i == order.size()) {
                const auto score = cost(candidate);
                if (score < after) {
                    after = score;
                    least = candidate;
                } else if (score == after) {
                    for (std::size_t j = 0; j < least.size(); ++j)
                        least[j] = std::min(least[j], candidate[j]);
                }
                return;
            }
            const int v = order[i];
            int low = 0;
            for (auto [a, b] : links) if (b == v) low = std::max(low, candidate[a] + 1);
            for (int h = low; h <= depth; ++h) {
                candidate[v] = h;
                self(self, i + 1);
            }
        };
        visit(visit, 0);
        check(cost(least) == after, "no least minimum");
    }
};

void geometry(const Layout& l, const Oracle& o, const Edges& edges, const Row& height, Count routing) {
    check(l.component_of == o.owner && l.components == o.groups, "changed SCC membership");
    check(l.paths.size() == edges.size(), "changed edge count");
    Rows expected(o.depth + 1);
    for (std::size_t c = 0; c < o.groups.size(); ++c)
        for (int v : o.groups[c]) expected[height[c]].push_back(v);
    int next = static_cast<int>(o.owner.size());
    for (std::size_t i = 0; i < edges.size(); ++i) {
        const auto [u, v] = edges[i];
        Row path{u};
        for (int r = height[o.owner[u]] + 1; r < height[o.owner[v]]; ++r) {
            expected[r].push_back(next);
            path.push_back(next++);
        }
        path.push_back(v);
        check(l.paths[i] == path, "lost edge endpoint or intermediate routing vertex");
    }
    check(next - o.owner.size() == routing, "wrong number of routing vertices");
    check(l.layers == expected, "wrong ranks, block order or routing IDs");
    check(l.crossings_before == l.crossings_after, "unexpected ordering pass");
}

void metadata(const Layout& l, const Row& initial, Count before, Count after, int moved) {
    check(l.compaction.has_value(), "missing compaction data");
    const auto& c = *l.compaction;
    check(c.initial_ranks == initial, "incorrect earliest ranks");
    check(c.routing_before == before && c.routing_after == after, "incorrect routing totals");
    check(c.moved_components == moved, "incorrect moved component count");
    check(c.warm_components >= 0 && c.warm_components <= moved, "invalid warm start count");
    check(c.shifts >= 0 && c.shifts < static_cast<int>(l.layers.size()), "invalid shift count");
    check((moved > 0) == (c.warm_components > 0 || c.shifts > 0), "inconsistent shift activity");
}

Layout verify(int n, Edges edges) {
    std::sort(edges.begin(), edges.end());
    const Oracle o(n, edges);
    const auto base = layout(n, edges, 0, 0);
    check(!base.compaction, "default compaction must be disabled");
    geometry(base, o, edges, o.initial, o.before);
    auto result = layout(n, edges, 0, 0, {}, {}, 0, true);
    geometry(result, o, edges, o.least, o.after);
    int moved = 0;
    for (std::size_t c = 0; c < o.groups.size(); ++c) moved += o.initial[c] != o.least[c];
    metadata(result, o.initial, o.before, o.after, moved);
    check(result.layers.size() == base.layers.size(), "changed global depth");
    return result;
}

void exhaustive() {
    for (int mask = 0; mask < 4096; ++mask) {
        Edges edges;
        int bit = 1;
        for (int u = 0; u < 4; ++u) for (int v = 0; v < 4; ++v) {
            if (u == v) continue;
            if (mask & bit) edges.emplace_back(u, v);
            bit <<= 1;
        }
        verify(4, edges);
    }
}

// Every six-node DAG admits some ordering in which all links point
// forward. Cover all forward edge subsets, including shared bottlenecks.
void dag_exhaustive() {
    int improved = 0, shifted = 0;
    for (int mask = 0; mask < (1 << 15); ++mask) {
        Edges edges;
        int bit = 1;
        for (int u = 0; u < 6; ++u) for (int v = u + 1; v < 6; ++v) {
            if (mask & bit) edges.emplace_back(u, v);
            bit <<= 1;
        }
        const auto result = verify(6, edges);
        improved += result.compaction->moved_components > 0;
        shifted += result.compaction->shifts > 0;
    }
    check(shifted > 0 && improved > shifted, "both rank phases should run");
    std::cout << "32768 forward DAGs compared with exhaustive heights, " << improved
              << " improved, " << shifted << " used collective moves\n";
}

void targeted() {
    verify(1, {{0,0}});
    verify(6, {{0,3},{3,0},{1,1},{4,5},{5,4}});
    // Both links leaving {5,6} count. Deduplicating them would leave
    // the group at rank 1 instead of moving it to rank 3.
    Edges parallel{{0,1},{1,2},{2,3},{3,4},{0,5},{5,6},{6,5},{6,6},{5,4}};
    const auto tied = verify(7, parallel);
    check(tied.compaction->moved_components == 0, "nonleast equal-cost assignment");
    parallel.emplace_back(6,4);
    const auto weighted = verify(7, parallel);
    check(weighted.compaction->routing_before == 4 && weighted.compaction->routing_after == 2 &&
          weighted.compaction->moved_components == 1, "SCC link multiplicity");

    // Moving 7 alone costs as much as it saves. Moving 6 and 7 together
    // removes all slack in the short branch.
    verify(8, {{0,1},{1,2},{2,3},{3,4},{4,5},{6,7},{7,5}});

    Edges pieces{{0,1},{1,2},{3,2},{3,4},{4,5}};
    const auto shallow = verify(6, pieces);
    check(shallow.compaction->routing_after == 1, "local depth forces slack");
    // An unrelated longer path supplies room to shift {3,4,5} together.
    pieces.insert(pieces.end(), {{6,7},{7,8},{8,9},{10,10}});
    const auto deep = verify(11, pieces);
    check(deep.compaction->routing_after == 0 && deep.compaction->moved_components == 3,
          "independent components must use the global depth");
}

void constraints() {
    const Edges edges{{0,1},{1,2},{2,3},{4,5},{5,3},{5,4},{6,3}};
    const auto baseline = verify(8, edges);
    // Members 4,5 and node 6 move from rank 0 to rank 2. The saved chain
    // now skips 0, and a rule on the non-owner orders the whole SCC.
    const auto l = layout(8, edges, 8, default_exact_budget, {{5,2}}, {{6,0,4}}, 2, true);
    check(l.reused == Edges{{6,4}} && l.precedence == Edges{{5,2},{6,4}}, "saved projection");
    check(l.layers[2] == Row{6,4,5,2} && l.initial_layers[2] == l.layers[2], "compact precedence");
    check(l.paths == baseline.paths && l.sifting.radius == 2, "ordering changed compact paths");
    for (bool compact : {false, true}) {
        const Edge invalid = compact ? Edge{5,0} : Edge{5,2};
        bool rejected = false;
        try { layout(8, edges, 0, 0, {invalid}, {}, 0, compact); }
        catch (const std::runtime_error& e) {
            rejected = std::string(e.what()).find("share a layer") != std::string::npos;
        }
        check(rejected, "rule checked against the wrong ranks");
    }
}

void large() {
    constexpr int n = 10000, depth = 5000;
    Edges edges;
    Row initial(n);
    for (int i = 1; i <= depth; ++i) {
        edges.emplace_back(i-1, i);
        initial[i] = i;
    }
    for (int i = depth + 1; i < n; ++i) edges.emplace_back(i, depth);
    bool capped = false;
    try { layout(n, edges, 0, 0); }
    catch (const std::runtime_error& e) {
        capped = std::string(e.what()).find("150000") != std::string::npos;
    }
    check(capped, "default graph should exceed the routing limit");
    const auto l = layout(n, edges, 0, 0, {}, {}, 0, true);
    metadata(l, initial, 24990001, 0, 4999);
    check(l.layers.size() == depth + 1 && l.paths.size() == edges.size(), "large dimensions");
    check(l.layers[depth-1].size() == 5000 && l.layers[depth] == Row{depth}, "large sink fan-in");
    for (std::size_t i = 0; i < edges.size(); ++i)
        check(l.paths[i] == Row{edges[i].first,edges[i].second}, "unexpected routing after compaction");
}

}  // namespace

int main() {
    exhaustive();
    dag_exhaustive();
    targeted();
    constraints();
    large();
    std::cout << "Rank compaction passed on 4096 directed graphs, SCCs and a 24990001-vertex saving\n";
}
