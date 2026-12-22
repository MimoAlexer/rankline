#include "layout.hpp"

#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using namespace rankline;
using Row = std::vector<int>;
using Rows = std::vector<Row>;
using Edges = std::vector<Edge>;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

void closure(Rows& relation) {
    for (std::size_t k = 0; k < relation.size(); ++k)
        for (auto& row : relation) if (row[k])
            for (std::size_t j = 0; j < row.size(); ++j) row[j] |= relation[k][j];
}

std::uint64_t cost(const Row& h, const Edges& edges) {
    std::uint64_t total = 0;
    for (auto [u, v] : edges) total += std::max(0, h[v] - h[u] - 1);
    return total;
}

// Enumerate heights on the original nodes, with no quotient graph or flow.
// The first feasible depth is global. Intersect all minimizing assignments
// coordinate by coordinate to obtain the least optimum at that depth.
struct Oracle {
    Rows components, groups;
    Row owner, earliest, least;
    std::uint64_t best = 0;

    Oracle(int n, const Edges& edges, const Edges& peers) : owner(n, -1) {
        Rows reach(n, Row(n)), equal(n, Row(n));
        for (int i = 0; i < n; ++i) reach[i][i] = 1;
        for (auto [u, v] : edges) reach[u][v] = 1;
        closure(reach);
        for (int i = 0; i < n; ++i) {
            if (owner[i] == -1) components.emplace_back();
            for (int j = 0; j < n; ++j) {
                if (!reach[i][j] || !reach[j][i]) continue;
                equal[i][j] = 1;
                if (owner[j] != -1) continue;
                owner[j] = static_cast<int>(components.size()) - 1;
                components.back().push_back(j);
            }
        }
        Row touched(n), seen(n);
        for (auto [u, v] : peers) {
            touched[u] = touched[v] = 1;
            equal[u][v] = equal[v][u] = 1;
        }
        closure(equal);
        for (int i = 0; i < n; ++i) if (!seen[i]) {
            Row group;
            bool active = false;
            for (int j = 0; j < n; ++j) if (equal[i][j]) {
                group.push_back(j);
                active |= touched[j] != 0;
                seen[j] = 1;
            }
            if (active) groups.push_back(group);
        }

        Row h(n);
        const auto intersect = [&](Row& minimum) {
            if (minimum.empty()) minimum = h;
            for (int j = 0; j < n; ++j) minimum[j] = std::min(minimum[j], h[j]);
        };
        for (int depth = 0; depth < n && earliest.empty(); ++depth) {
            auto visit = [&](auto&& self, int i) -> void {
                if (i == n) {
                    intersect(earliest);
                    const auto score = cost(h, edges);
                    if (least.empty() || score < best) {
                        least = h;
                        best = score;
                    } else if (score == best) intersect(least);
                    return;
                }
                int lo = 0, hi = depth;
                for (int j = 0; j < i; ++j) {
                    if (equal[i][j]) {
                        lo = std::max(lo, h[j]);
                        hi = std::min(hi, h[j]);
                    }
                    if (owner[i] == owner[j]) continue;
                    if (reach[j][i]) lo = std::max(lo, h[j] + 1);
                    if (reach[i][j]) hi = std::min(hi, h[j] - 1);
                }
                for (int r = lo; r <= hi; ++r) {
                    h[i] = r;
                    self(self, i + 1);
                }
            };
            visit(visit, 0);
        }
    }
};

void reject(int n, const Edges& edges, const Edges& peers) {
    for (bool compact : {false, true}) {
        try {
            layout(n, edges, 0, 0, {}, {}, 0, compact, peers);
        } catch (const std::runtime_error& ex) {
            check(std::string(ex.what()).find("--same-layer") != std::string::npos,
                  "missing same-layer diagnostic");
            continue;
        }
        throw std::runtime_error("accepted conflicting same-layer rules");
    }
}

void verify(int n, const Edges& edges, const Edges& peers) {
    const Oracle oracle(n, edges, peers);
    if (oracle.earliest.empty()) return reject(n, edges, peers);
    for (bool compact : {false, true}) {
        const auto result = layout(n, edges, 0, 0, {}, {}, 0, compact, peers);
        check(result.components == oracle.components && result.component_of == oracle.owner,
              "rank equality changed graph connectivity");
        check(result.layer_groups == oracle.groups, "noncanonical layer groups");
        const auto& h = compact ? oracle.least : oracle.earliest;
        Rows rows(1 + *std::max_element(h.begin(), h.end())), paths;
        Row initial;
        int moved = 0;
        for (const auto& block : oracle.components) {
            const int u = block.front();
            initial.push_back(oracle.earliest[u]);
            moved += h[u] != oracle.earliest[u];
            for (int v : block) rows[h[v]].push_back(v);
        }
        int next = n;
        for (auto [u, v] : edges) {
            Row path{u};
            for (int r = h[u] + 1; r < h[v]; ++r) {
                rows[r].push_back(next);
                path.push_back(next++);
            }
            path.push_back(v);
            paths.push_back(path);
        }
        check(result.layers == rows && result.paths == paths, "wrong ranks or changed route");
        check(result.compaction.has_value() == compact, "wrong compaction mode");
        if (compact) {
            const auto& c = *result.compaction;
            check(c.initial_ranks == initial && c.moved_components == moved, "wrong SCC statistics");
            check(c.routing_before == cost(oracle.earliest, edges) && c.routing_after == oracle.best,
                  "wrong routing optimum");
        }
    }
}

void exhaustive() {
    int cases = 0;
    for (int n : {3, 4, 5}) {
        // All directed graphs on three nodes, all forward DAGs on four and
        // five. Try every pair subset at n<=4 and each single pair at n=5.
        Edges links, pairs;
        for (int u = 0; u < n; ++u) for (int v = 0; v < n; ++v) {
            if (u < v || (n == 3 && u > v)) links.emplace_back(u, v);
            if (u < v) pairs.emplace_back(u, v);
        }
        auto subset = [](const Edges& all, unsigned mask) {
            Edges out;
            for (std::size_t i = 0; i < all.size(); ++i)
                if (mask & (1u << i)) out.push_back(all[i]);
            return out;
        };
        const unsigned limit = n == 5 ? 10u : (1u << pairs.size());
        for (unsigned i = 0; i < (1u << links.size()); ++i) {
            const auto edges = subset(links, i);
            for (unsigned j = 0; j < limit; ++j) {
                const unsigned mask = n == 5 ? (1u << j) : j;
                try {
                    verify(n, edges, subset(pairs, mask));
                } catch (const std::exception& ex) {
                    throw std::runtime_error("n=" + std::to_string(n) + " graph=" + std::to_string(i)
                        + " pairs=" + std::to_string(mask) + " " + ex.what());
                }
                ++cases;
            }
        }
    }
    check(cases == 14848, "incomplete enumeration");
}

void rules() {
    reject(2, {}, {{1,1}});
    reject(3, {{0,1},{1,2}}, {{2,0}});
    // Each individual pair is legal. The three equalities create a cycle.
    reject(6, {{0,1},{2,3},{4,5}}, {{1,2},{3,4},{5,0}});

    // Link two peers through distinct members of {1,4}. The pair {9,10}
    // is entirely redundant within its SCC, but still has to be reported.
    const Edges edges{{0,4},{0,7},{1,4},{2,5},{3,5},{4,1},{5,6},{7,5},{9,10},{10,9},{10,10}};
    Edges peers{{1,2},{3,4},{5,8},{9,10}};
    verify(11, edges, peers);
    const Edges before{{1,7},{3,4},{7,2}};
    const Rows groups{{1,2,3,4},{5,8},{9,10}};
    const Row middle{3,1,4,7,2};  // An unrelated block may separate peers.
    do {
        auto repeated = peers;
        for (auto [u, v] : peers) repeated.emplace_back(v, u);
        repeated.push_back(peers.front());
        for (bool compact : {false, true}) {
            const auto result = layout(11, edges, 8, default_exact_budget, before, {{1,0,2}},
                                       3, compact, repeated);
            check(result.layer_groups == groups && result.reused == Edges{{1,2}},
                  "permuted groups or projected order");
            check(result.initial_layers.at(1) == middle && result.layers.at(1) == middle,
                  "peer equality merged ordering blocks or lost precedence");
        }
    } while (std::next_permutation(peers.begin(), peers.end()));

    // Counting both original links from peers to 4 forces both SCCs to
    // move to rank 3. With just one link the least optimum stays at 1.
    verify(7, {{0,1},{0,5},{1,2},{2,3},{3,4},{5,4},{6,4}}, {{5,6}});
    verify(7, {{0,1},{0,5},{1,2},{2,3},{3,4},{5,4}}, {{5,6}});
    // Joining 7 and 8 supplies global depth three. The other component
    // can now move 3,4,5 one step and remove its last routing vertex.
    verify(11, {{0,1},{1,2},{3,2},{3,4},{4,5},{6,7},{8,9},{9,10}}, {{7,8}});
}

void late_start() {
    // K2,2 begins at depth two. Its unavoidable crossing prevents an early
    // zero certificate and exercises independent ordering with no exact work.
    const Edges edges{{0,1},{1,2},{3,5},{3,6},{4,5},{4,6},{7,8}};
    const Edges peers{{2,3},{3,4}};
    for (bool compact : {false, true}) {
        const auto result = layout(9, edges, 8, 0, {}, {}, 2, compact, peers);
        auto rows = result.layers;
        for (auto& row : rows) std::sort(row.begin(), row.end());
        check(rows == Rows{{0,7},{1,8},{2,3,4},{5,6}} && result.crossings_after == 1,
              "bad placement of late weak component");
        check(result.paths == Rows{{0,1},{1,2},{3,5},{3,6},{4,5},{4,6},{7,8}},
              "changed late component links");
    }
}

void deep_chain() {
    // Join the end of each disconnected link to the start of the next.
    constexpr int n = 10000;
    Edges edges, peers;
    Rows expected{{0}};
    for (int i = 0; i < n; i += 2) {
        edges.emplace_back(i, i + 1);
        if (i) {
            peers.emplace_back(i, i - 1);
            expected.push_back({i - 1, i});
        }
    }
    auto groups = Rows(expected.begin() + 1, expected.end());
    expected.push_back({n - 1});
    const auto result = layout(n, edges, 0, 0, {}, {}, 0, true, peers);
    check(result.layers == expected && result.layer_groups == groups, "lost levels on deep chain");
    check(result.components.size() == n && result.paths.size() == edges.size()
          && result.compaction && result.compaction->routing_after == 0, "changed deep graph");
    peers.emplace_back(n - 1, 0);
    reject(n, edges, peers);
}
}  // namespace

int main() {
    try {
        exhaustive();
        rules();
        late_start();
        deep_chain();
        std::cout << "Same-layer checks passed for 14848 graph/rule combinations and 5001 levels\n";
    } catch (const std::exception& ex) {
        std::cerr << "Same-layer test failed: " << ex.what() << '\n';
        return 1;
    }
}
