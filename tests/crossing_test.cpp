#include "crossing.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {

using namespace rankline;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

struct Segment {
    int edge, left, right;
};

using Bands = std::vector<std::vector<Segment>>;

// Extract each original edge's endpoints on every boundary it traverses.
Bands segments(const Layout& l) {
    std::size_t vertices = 0;
    for (const auto& layer : l.layers) vertices += layer.size();
    std::vector<int> rank(vertices), pos(vertices);
    for (int r = 0; r < static_cast<int>(l.layers.size()); ++r) {
        int order = 0;
        for (int v : l.layers[r]) {
            rank.at(v) = r;
            pos.at(v) = order++;
        }
    }
    Bands bands(l.layers.size() - 1);
    for (int e = 0; e < static_cast<int>(l.paths.size()); ++e) {
        const auto& path = l.paths[e];
        for (std::size_t j = 1; j < path.size(); ++j) {
            int a = path[j - 1], b = path[j];
            if (rank[a] == rank[b]) continue;
            check(rank[b] == rank[a] + 1, "unexpected rank gap");
            bands.at(rank[a]).push_back({e, pos[a], pos[b]});
        }
    }
    return bands;
}

bool cross(Segment a, Segment b) {
    return (a.left < b.left && a.right > b.right) ||
           (a.left > b.left && a.right < b.right);
}

void examples(const Bands& bands, const CrossingDetails& d) {
    check(bands.size() == d.boundaries.size(), "wrong boundary count");
    for (std::size_t r = 0; r < bands.size(); ++r) {
        auto [a, b] = d.boundaries[r].example;
        if (!d.boundaries[r].after) {
            check(a == -1 && b == -1, "witness on a clear boundary");
            continue;
        }
        auto find = [&](int id) {
            for (auto s : bands[r])
                if (s.edge == id) return s;
            throw std::runtime_error("witness edge missing on this boundary");
        };
        check(cross(find(a), find(b)), "witness segments do not cross");
    }
}

// Compare every pair directly, attributing an intersection once to the
// boundary and once to each incident edge. A shared endpoint contributes zero.
void compare(const Layout& l, const CrossingDetails& d, bool final) {
    const auto bands = segments(l);
    if (final) examples(bands, d);
    std::vector<std::uint64_t> per_edge(l.paths.size());
    check(per_edge.size() == d.edges.size(), "wrong edge count");
    std::uint64_t total = 0;
    for (std::size_t r = 0; r < bands.size(); ++r) {
        std::uint64_t count = 0;
        const auto& row = bands[r];
        for (std::size_t i = 0; i < row.size(); ++i) {
            for (std::size_t j = 0; j < i; ++j) {
                if (!cross(row[i], row[j])) continue;
                ++per_edge[row[i].edge];
                ++per_edge[row[j].edge];
                ++count;
            }
        }
        const auto& b = d.boundaries.at(r);
        check(count == (final ? b.after : b.before), "incorrect boundary attribution");
        total += count;
    }
    for (std::size_t i = 0; i < per_edge.size(); ++i)
        check(per_edge[i] == (final ? d.edges[i].after : d.edges[i].before),
              "incorrect edge attribution");
    check(total == l.crossings_after, "wrong total");
}

CrossingDetails verify(int n, const std::vector<Edge>& edges) {
    const auto initial = layout(n, edges, 0);
    const auto result = layout(n, edges, 8);
    auto details = crossing_details(result);
    check(initial.crossings_after == result.crossings_before, "baseline changed");
    compare(initial, details, false);
    compare(result, details, true);
    return details;
}

void small_graphs() {
    verify(1, {});
    verify(3, {{0, 0}, {0, 1}, {1, 2}, {2, 0}});
    verify(7, {{0, 3}, {1, 3}, {2, 3}, {3, 4}, {3, 5}, {3, 6}});
    // Distinct endpoints in the same SCC must remain distinct when counting.
    const auto scc = verify(5, {{0, 0}, {0, 1}, {0, 3}, {0, 4}, {1, 4},
                                {3, 0}, {3, 1}, {3, 4}, {4, 1}});
    check(scc.edges.at(3).after == 1 && scc.edges.at(6).after == 1,
          "lost crossing between SCC members");

    // 0 -> 4 crosses 1 -> 2 on its first hop and 3 -> 5 on its last hop.
    // It meets 3 -> 4 at the target but never crosses it.
    const std::vector<Edge> edges{{0, 4}, {1, 2}, {2, 3}, {3, 4}, {3, 5}};
    const auto bypass = verify(6, edges);
    check(bypass.edges.at(0).before == 2 && bypass.edges[0].after == 0,
          "lost a long-edge crossing");
    const auto original = layout(6, edges, 0);
    compare(original, crossing_details(original), true);

    for (int mask = 0; mask < 512; ++mask) {
        std::vector<Edge> graph;
        for (int bit = 0; bit < 9; ++bit)
            if (mask & (1 << bit)) graph.emplace_back(bit / 3, bit % 3 + 3);
        verify(6, graph);
    }
}

void large_graph() {
    // Mirrored SCCs reverse source order for 48000 long edges. A separate
    // fan through vertex 1001 forces each long edge to use one routing vertex.
    std::vector<Edge> edges;
    for (int i = 0; i < 500; ++i) {
        const int source = 999 - i;
        edges.emplace_back(i, source);
        edges.emplace_back(source, i);
        for (int j = 0; j < 96; ++j)
            edges.emplace_back(source, 1002 + 96 * (i / 50) + j);
    }
    edges.emplace_back(1000, 1001);
    for (int j = 0; j < 960; ++j) edges.emplace_back(1001, 1002 + j);
    std::sort(edges.begin(), edges.end());
    const auto l = layout(1962, edges, 0);
    const auto d = crossing_details(l);
    examples(segments(l), d);
    check(d.boundaries.at(0).before == 1149744000ULL &&
          d.boundaries.at(1).before == 1115676000ULL, "large boundary counts");
    for (const auto& b : d.boundaries) check(b.before == b.after, "zero-pass count changed");
    check(l.crossings_after == 2265420000ULL && l.crossings_before == l.crossings_after,
          "signed 32-bit total overflow");

    std::uint64_t incident = 0;
    check(d.edges.size() == edges.size(), "large edge count");
    for (std::size_t e = 0; e < edges.size(); ++e) {
        auto [u, v] = edges[e];
        std::uint64_t count = 0;
        if (u == 1000) count = 48000;                        // Fan stem
        else if (u == 1001) count = 50 * (v - 1002);       // Fan branches
        else if (v >= 1002) {
            // First boundary: all other sources and the fan stem.
            // Second: nine other groups, same-group sources whose target
            // order is inverted, and the fan branches with larger targets.
            const int k = (999 - u) % 50, j = (v - 1002) % 96;
            count = 499 * 96 + 1 + 9 * 50 * 96 +
                    (49 - k) * (95 - j) + k * j + (1961 - v);
        }
        check(d.edges[e].before == count && d.edges[e].after == count,
              "large per-edge count");
        incident += count;
    }
    check(incident == 4530840000ULL && incident == 2 * l.crossings_after,
          "unsigned 32-bit incidence overflow");
}

}  // namespace

int main() {
    try {
        small_graphs();
        large_graph();
        std::cout << "Crossing attribution passed for 512 bipartite graphs and edge cases\n";
    } catch (const std::exception& error) {
        std::cerr << "Crossing test failed: " << error.what() << '\n';
        return 1;
    }
}
