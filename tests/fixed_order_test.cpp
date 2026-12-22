#include "layout.hpp"

#include <algorithm>
#include <initializer_list>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {

using namespace rankline;
using Edges = std::vector<Edge>;
using Row = std::vector<int>;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

void complete(Edges& edges, std::initializer_list<int> from, std::initializer_list<int> to) {
    for (int u : from)
        for (int v : to) edges.emplace_back(u, v);
}

// Every reserved section in these fixtures has a positive minimum.
void search(const Layout& l, bool proven, std::size_t work, int runs, int sections, int parts = 0) {
    const auto& s = l.search;
    if (l.optimal != proven || s.reserved != work || s.work != work ||
        s.exact_runs != runs || s.sections != sections || s.parts != parts) {
        throw std::runtime_error("unexpected search accounting at budget " +
                                 std::to_string(s.budget) + " for " +
                                 std::to_string(l.paths.size()) + " edges");
    }
}

const Edges squares{{0, 2}, {0, 3}, {1, 2}, {1, 3}, {2, 4}, {2, 5}, {3, 4}, {3, 5}};

void two_squares() {
    // Two K2,2 boundaries force one crossing apiece. The middle rank admits
    // just [3,2], so each side costs 2 * 1 * (2 + 2 + 4) = 16.
    const Edges before{{3, 2}};
    auto baseline = layout(6, squares, 0, maximum_exact_budget, before);
    search(baseline, false, 0, 0, 0);
    check(baseline.layers == baseline.initial_layers && baseline.layers.at(1) == Row{3, 2},
          "zero passes must preserve the constrained order");

    for (int budget : {15, 16, 31, 32, 250000}) {
        auto l = layout(6, squares, 8, budget, before);
        int runs = std::min(2, budget / 16);
        search(l, runs == 2, 16 * runs, runs, 2);
        check(l.crossings_before == 2 && l.crossings_after == 2 && l.layers == baseline.layers,
              "wrong cost or duplicate shared rank");
    }
    // Saved chains can impose the same order after projecting away vertex 0.
    auto saved = layout(6, squares, 8, 32, {}, {{3, 0, 2}});
    search(saved, true, 32, 2, 2);
    check(saved.reused == before && saved.layers == baseline.layers, "projected saved order");
}

void partial_search() {
    // Left section costs 432 + 66. The first boundary has a K2,2 lower
    // bound of one, attained by [2,0,1] facing [3,4,5]. The full K3,2
    // forces three more. The right K2,5 costs 2040 and always contributes ten.
    Edges edges{{0, 3}, {0, 4}, {1, 3}, {1, 4}, {1, 5}, {2, 3}};
    complete(edges, {3, 4, 5}, {6, 7});
    complete(edges, {6, 7}, {8, 9, 10, 11, 12});
    const Edges before{{7, 6}};
    auto early = layout(13, edges, 8, 497, before);
    search(early, false, 0, 0, 2);
    check(early.crossings_before == 17 && early.crossings_after >= 14 &&
          early.crossings_after <= 15, "unexpected heuristic result");
    for (int budget : {498, 2537, 2538}) {
        auto l = layout(13, edges, 8, budget, before);
        bool full = budget == 2538;
        search(l, full, full ? 2538 : 498, full ? 2 : 1, 2);
        check(l.crossings_before == 17 && l.crossings_after == 14 &&
              l.layers.size() == 4 && l.layers[2] == Row{7, 6},
              "failed to optimize an affordable section");
    }
}

void free_routing_vertex() {
    // Every real row is totally ordered. The long edge 0->5 still gives
    // the middle rank three placements. With k nodes before its dummy, the
    // boundaries cost 1+k and 1+(2-k). Splitting would falsely certify two.
    auto edges = squares;
    edges.insert(edges.begin() + 2, Edge{0, 5});
    const Edges before{{0, 1}, {2, 3}, {4, 5}};
    for (int budget : {30, 59, 60}) {
        auto l = layout(6, edges, 8, budget, before);
        bool full = budget == 60;
        search(l, full, full ? 60 : 0, full ? 1 : 0, 0);
        check(l.paths.at(2) == Row{0, 6, 5} && l.crossings_after == 4,
              "lost coupling through routing vertex");
    }
}

void member_rules() {
    // Two interleaved SCCs {2,4} and {3,5}. Compare the non-owner members.
    // Work counts all four members but just one middle order, so 28 per side.
    Edges edges{{2, 4}, {3, 5}, {4, 2}, {5, 3}};
    complete(edges, {0, 1}, {2, 3, 4, 5});
    complete(edges, {2, 3, 4, 5}, {6, 7});
    std::sort(edges.begin(), edges.end());
    for (int budget : {55, 56}) {
        auto l = layout(8, edges, 8, budget, {{5, 4}});
        int runs = budget / 28;
        search(l, runs == 2, 28 * runs, runs, 2);
        check(l.layers.at(1) == Row{3, 5, 2, 4} && l.crossings_after == 12,
              "non-owner rule failed to order whole SCCs");
    }
}

void partial_order() {
    // Two rules on three blocks are insufficient when 3 and 4 are incomparable.
    Edges edges;
    complete(edges, {0, 1}, {2, 3, 4});
    complete(edges, {2, 3, 4}, {5, 6});
    const Edges before{{2, 3}, {2, 4}};
    search(layout(7, edges, 8, 44, before), false, 0, 0, 0);
    auto l = layout(7, edges, 8, 88, before);
    search(l, true, 88, 1, 0);
    check(l.crossings_after == 6, "wrong fork minimum");
}

void projected_cut() {
    // Rank {3,4,5} has three legal orders globally, but removing the independent
    // chain 2->5->8 leaves one order in each part. Its two sections cost zero.
    const Edges edges{{0, 3}, {0, 4}, {1, 3}, {1, 4}, {2, 5},
                      {3, 6}, {3, 7}, {4, 6}, {4, 7}, {5, 8}};
    const Edges before{{4, 3}};
    search(layout(9, edges, 8, 16, before), false, 16, 1, 4, 2);
    auto l = layout(9, edges, 8, 32, before);
    search(l, true, 32, 2, 4, 2);
    check(l.crossings_after == 2 && l.layers.at(1) == Row{4, 3, 5},
          "fixedness was not recomputed after projection");
}

}  // namespace

int main() {
    try {
        two_squares();
        partial_search();
        free_routing_vertex();
        member_rules();
        partial_order();
        projected_cut();
        std::cout << "Fixed-order sections passed for six constrained fixtures\n";
    } catch (const std::exception& error) {
        std::cerr << "Fixed-order test failed: " << error.what() << '\n';
        return 1;
    }
}
