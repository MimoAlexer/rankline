#include "layout.hpp"

#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

using rankline::Edge;
using rankline::layout;
using Rows = std::vector<std::vector<int>>;

void check(bool ok, const std::string& reason) {
    if (!ok) throw std::runtime_error(reason);
}

void test_components() {
    const std::vector<Edge> edges{
        {0, 3}, {0, 5}, {0, 6}, {0, 9}, {1, 4}, {2, 6}, {3, 0}, {3, 5},
        {3, 6}, {4, 1}, {4, 8}, {5, 7}, {6, 7}, {7, 9}, {8, 9}, {9, 9}
    };
    auto l = layout(10, edges, 0);
    check(l.components == Rows{{0, 3}, {1, 4}, {2}, {5}, {6}, {7}, {8}, {9}},
          "component ordering");
    check(l.component_of == std::vector<int>{0, 1, 2, 0, 1, 3, 4, 5, 6, 7},
          "component membership");
    check(l.layers == Rows{{0, 3, 1, 4, 2}, {5, 6, 8, 10}, {7, 11, 12}, {9}},
          "longest paths and initial ranks");
    check(l.paths[3] == std::vector<int>{0, 10, 11, 9} &&
          l.paths[14] == std::vector<int>{8, 12, 9} &&
          l.paths.back() == std::vector<int>{9, 9}, "routing vertex IDs and self-loop");
    check(l.crossings_before == 7 && l.crossings_after == 7 && !l.optimal,
          "zero passes changed order or certified a crossing");
    // {0,3} to {5,6} is a complete biclique, so one crossing is unavoidable.
    auto reduced = layout(10, edges, 8);
    check(reduced.crossings_after == 1 && reduced.optimal, "joint rank optimization");
    check(reduced.layers == Rows{{0, 3, 2, 1, 4}, {10, 5, 6, 8}, {11, 7, 12}, {9}} ||
          reduced.layers == Rows{{1, 4, 0, 3, 2}, {8, 10, 5, 6}, {12, 11, 7}, {9}},
          "expected one of the two minimizing block orders");
}

// Independent quadratic count for a two-layer graph. Shared endpoints yield
// a zero factor, so contribute nothing without any special treatment.
std::uint64_t pairs(const Rows& layers, const std::vector<Edge>& edges) {
    std::vector<int> pos(layers.at(0).size() + layers.at(1).size());
    for (const auto& row : layers)
        for (int i = 0; i < static_cast<int>(row.size()); ++i) pos.at(row[i]) = i;
    std::uint64_t total = 0;
    for (std::size_t i = 0; i < edges.size(); ++i) {
        auto [a, b] = edges[i];
        for (std::size_t j = 0; j < i; ++j) {
            auto [c, d] = edges[j];
            total += (pos[a] - pos[c]) * (pos[b] - pos[d]) < 0;
        }
    }
    return total;
}

bool advance(std::vector<int>& row) {
    return std::next_permutation(row.begin(), row.end());
}

void test_small_graphs() {
    // Every 3-by-3 bipartite graph with all three targets on the second rank.
    // Enumerate all 36 permutations independently of the bounded exact solver.
    int tested = 0;
    for (int mask = 0; mask < 512; ++mask) {
        if (((mask | (mask >> 3) | (mask >> 6)) & 7) != 7) continue;
        std::vector<Edge> edges;
        for (int bit = 0; bit < 9; ++bit)
            if (mask & (1 << bit)) edges.emplace_back(bit / 3, bit % 3 + 3);
        Rows initial{{0, 1, 2}, {3, 4, 5}};
        const auto baseline = pairs(initial, edges);
        auto minimum = baseline;
        Rows order = initial;
        do {
            do {
                minimum = std::min(minimum, pairs(order, edges));
            } while (advance(order[1]));
        } while (advance(order[0]));
        for (int passes : {0, 1, 2, 8, 24}) {
            auto l = layout(6, edges, passes);
            check(l.crossings_before == baseline, "wrong baseline");
            check(l.crossings_after == pairs(l.layers, edges), "wrong final count");
            check(l.crossings_after == (passes ? minimum : baseline),
                  "unexpected result for 3x3 mask " + std::to_string(mask));
            check(l.optimal == (passes > 0 || l.crossings_after == 0),
                  "incorrect exact certification");
        }
        ++tested;
    }
    check(tested == 343, "missing bipartite graphs");
    std::cout << "3x3 graphs reaching the exact minimum: " << tested << "/343\n";
}

void test_heuristic() {
    // Three disjoint reversed bicliques exceed the global exact budget.
    // Each piece has one unavoidable crossing, which can be proven locally.
    std::vector<Edge> edges;
    for (int u = 0; u < 6; ++u) {
        int v = 10 - 2 * (u / 2);
        edges.emplace_back(u, v);
        edges.emplace_back(u, v + 1);
    }
    auto split = layout(12, edges, 8);
    check(split.crossings_before == 51 && split.crossings_after == 3 && split.optimal,
          "missing independent biclique certificate");
    check(pairs(split.layers, edges) == 3, "wrong independent biclique order");

    // In the reverse graph, ordering pieces by their least member would
    // reverse the source groups. Preserve the global sweep order on a tie.
    auto reversed = edges;
    for (auto& e : reversed) std::swap(e.first, e.second);
    std::sort(reversed.begin(), reversed.end());
    auto tie = layout(12, reversed, 8);
    check(tie.optimal && tie.crossings_after == 3 &&
          tie.layers == Rows{{6, 7, 8, 9, 10, 11}, {4, 5, 2, 3, 0, 1}},
          "equal local optimum replaced global order");

    // These bridges make the problem connected and too wide to certify.
    edges.emplace_back(1, 9);
    edges.emplace_back(3, 7);
    std::sort(edges.begin(), edges.end());
    auto joined = layout(12, edges, 8);
    check(joined.crossings_before == 68 && joined.crossings_after == 3 && !joined.optimal,
          "unexpected connected heuristic result");
    check(pairs(joined.layers, edges) == 3, "wrong connected heuristic order");
}

void test_independent_orders() {
    // Together these two trees trap the global sweeps at two crossings.
    const std::vector<Edge> edges{
        {0, 3}, {0, 4}, {0, 5}, {1, 4}, {2, 3},
        {6, 9}, {6, 10}, {6, 11}, {7, 10}, {8, 9}
    };
    const Rows initial{{0, 1, 2, 6, 7, 8}, {3, 4, 5, 9, 10, 11}};
    auto baseline = layout(12, edges, 0);
    check(baseline.layers == initial && baseline.crossings_before == 8 &&
          baseline.crossings_after == 8 && !baseline.optimal, "zero-pass independent trees");
    for (int passes : {1, 2, 8, 24}) {
        auto l = layout(12, edges, passes);
        check(l.crossings_before == 8 && l.crossings_after == 0 && l.optimal &&
              pairs(l.layers, edges) == 0, "independent trees should be planar");
    }
}

void test_interleaved_components() {
    // Three copies. Each starts with a two-node SCC feeding a complete
    // biclique. Two long edges per copy cross both intermediate ranks.
    std::vector<Edge> edges;
    for (int u = 0; u < 6; ++u) {
        const int copy = u % 3;
        edges.emplace_back(u, u < 3 ? u + 3 : u - 3);
        edges.emplace_back(u, 6 + copy);
        edges.emplace_back(u, 9 + copy);
        edges.emplace_back(u, 15 + copy);
    }
    for (int u = 6; u < 12; ++u) edges.emplace_back(u, 12 + u % 3);
    for (int u = 12; u < 15; ++u) edges.emplace_back(u, u + 3);

    const Rows initial{{0, 3, 1, 4, 2, 5}, {6, 7, 8, 9, 10, 11, 18, 20, 22, 24, 26, 28},
                       {12, 13, 14, 19, 21, 23, 25, 27, 29}, {15, 16, 17}};
    auto baseline = layout(18, edges, 0);
    // The three boundaries contribute 48, 3 and 9 crossings respectively.
    check(baseline.layers == initial && baseline.crossings_before == 60 &&
          baseline.crossings_after == 60 && !baseline.optimal, "interleaved baseline");
    for (int u = 0; u < 6; ++u) {
        const int d = 18 + 2 * u;
        check(baseline.paths.at(4 * u + 3) == std::vector<int>{u, d, d + 1, 15 + u % 3},
              "unexpected canonical routing IDs");
    }
    auto l = layout(18, edges, 8);
    check(l.paths == baseline.paths && l.components == baseline.components &&
          l.component_of == baseline.component_of, "renumbered paths or SCCs");
    check(l.crossings_before == 60 && l.crossings_after == 3 && l.optimal,
          "one forced crossing per component");
    // At the minimum, each SCC's two long edges flank the biclique on
    // opposite sides. The order of the two middle real vertices is free.
    for (int i = 0; i < 3; ++i) {
        const int copy = l.layers.at(0).at(2 * i);
        const int d = 18 + 2 * copy;
        check(copy >= 0 && copy < 3 && l.layers[0].at(2 * i + 1) == copy + 3,
              "split or reordered SCC members");
        const auto& middle = l.layers.at(1);
        auto a = middle.at(4 * i + 1), b = middle.at(4 * i + 2);
        check(middle.at(4 * i) == d && middle.at(4 * i + 3) == d + 6 &&
              std::min(a, b) == 6 + copy && std::max(a, b) == 9 + copy,
              "invalid first routing rank");
        const auto& lower = l.layers.at(2);
        check(lower.at(3 * i) == d + 1 && lower.at(3 * i + 1) == 12 + copy &&
              lower.at(3 * i + 2) == d + 7 && l.layers.at(3).at(i) == 15 + copy,
              "invalid second routing rank or sink");
    }
}

void test_large_count() {
    // 500 SCCs contain mirrored pairs of IDs. Each higher member links to
    // 96 targets in one of 10 groups, with 50 sources per group. A separate
    // two-hop fan forces these 48000 links to each use a routing vertex.
    std::vector<Edge> edges;
    for (int i = 0; i < 500; ++i) {
        int source = 999 - i;
        edges.emplace_back(i, source);
        edges.emplace_back(source, i);
        for (int j = 0; j < 96; ++j)
            edges.emplace_back(source, 1002 + 96 * (i / 50) + j);
    }
    edges.emplace_back(1000, 1001);
    for (int j = 0; j < 960; ++j) edges.emplace_back(1001, 1002 + j);
    std::sort(edges.begin(), edges.end());
    auto choose2 = [](std::uint64_t x) { return x * (x - 1) / 2; };
    // Reversed source order + fan stem. Then reversed target groups,
    // inversions within each group, and crossings with the fan branches.
    auto first = choose2(500) * 96 * 96 + 48000;
    auto second = choose2(10) * 4800 * 4800 + 10 * choose2(50) * choose2(96)
                  + 50 * choose2(960);
    check(first + second == 2265420000ULL, "overflow fixture");
    check(layout(1962, edges, 0).crossings_before == first + second,
          "count above signed 32-bit range");
}

void test_limits() {
    std::vector<Edge> chain;
    for (int i = 0; i < 9999; ++i) chain.emplace_back(i, i + 1);
    check(layout(10000, chain, 8).layers.size() == 10000, "deep DAG");
    chain.emplace_back(9999, 0);
    check(layout(10000, chain, 8).components.size() == 1, "deep SCC");

    chain.resize(1150);
    for (int i = 0; i < 150; ++i) chain.emplace_back(i, i + 1001);
    std::sort(chain.begin(), chain.end());
    auto l = layout(1151, chain, 0);
    std::size_t count = 0;
    for (const auto& row : l.layers) count += row.size();
    check(count == 1151 + 150000, "exact routing limit");
    chain.insert(chain.begin() + 1, Edge{0, 2});
    try {
        layout(1151, chain, 0);
    } catch (const std::runtime_error& error) {
        check(std::string(error.what()).find("150000") != std::string::npos,
              "routing limit diagnostic");
        return;
    }
    throw std::runtime_error("accepted 150001 routing vertices");
}

}  // namespace

int main() {
    try {
        test_components();
        test_small_graphs();
        test_heuristic();
        test_independent_orders();
        test_interleaved_components();
        test_large_count();
        test_limits();
        std::cout << "Layout tests passed\n";
    } catch (const std::exception& error) {
        std::cerr << "Layout test failed: " << error.what() << '\n';
        return 1;
    }
}
