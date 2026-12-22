#include "bound.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>

namespace {

using namespace rankline;
using Edges = std::vector<Edge>;
using Count = std::uint64_t;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

void chain(Edges& before, int first, int end) {
    for (int i = first + 1; i < end; ++i) before.emplace_back(i - 1, i);
}

void wide() {
    Edges edges, before;
    for (int i = 0; i < 5000; ++i) edges.emplace_back(i, 9999 - i);
    chain(before, 0, 5000);
    chain(before, 5000, 10000);
    const auto graph = layout(10000, edges, 0, 0, before);
    const auto bound = crossing_bound(graph);
    constexpr Count inversions = 12497500;
    check(bound.order_pairs == inversions && !bound.order_overlap &&
          bound.order_bonus == inversions && bound.total() == inversions,
          "fully reversed matching");
    check(graph.crossings_after == inversions && !graph.search.work, "matching proof without search");
}

void dense() {
    // Two reversed complete bipartite graphs. All inter-group pairs cross,
    // while every intra-group crossing belongs to exactly one rectangle.
    Edges edges, before;
    for (int i = 0; i < 200; ++i)
        for (int j = 0; j < 250; ++j)
            edges.emplace_back(i, (i < 100 ? 450 : 200) + j);
    chain(before, 0, 200);
    chain(before, 200, 700);
    const auto graph = layout(700, edges, 0, 0, before);
    const auto bound = crossing_bound(graph);
    constexpr Count rectangles = 2ull * (100 * 99 / 2) * (250 * 249 / 2);
    constexpr Count extra = 25000ull * 25000;
    check(bound.rectangles == rectangles && bound.order_overlap == rectangles,
          "dense overlap across tiles");
    check(bound.order_pairs == rectangles + extra && bound.order_bonus == extra &&
          bound.total() == rectangles + extra && bound.total() == graph.crossings_after,
          "dense crossing count with shared endpoints");
}

void boundaries() {
    // The first boundary has a projected rectangle on two target SCCs.
    // The second has a forced inversion and no rectangle. Crediting a
    // group bonus against the entire graph would lose the second proof.
    const Edges edges{{0,1},{0,2},{0,4},{1,0},{1,3},{1,5},
                      {2,3},{2,7},{3,2},{3,6},{4,5},{5,4}};
    for (bool ordered : {false, true}) {
        Edges before{{6,7}};
        if (ordered) before.emplace_back(3, 5);
        const auto bound = crossing_bound(layout(8, edges, 0, 0, before));
        check(bound.boundaries.size() == 2, "two boundaries expected");
        const auto& first = bound.boundaries[0];
        const auto& second = bound.boundaries[1];
        check(first.group_bonus == 1 && first.order_pairs == Count(ordered) &&
              !first.order_bonus && first.total() == 1, "group and order overlap");
        check(!second.group_bonus && second.order_pairs == 1 &&
              second.order_bonus == 1 && second.total() == 1, "independent order bonus");
        check(bound.order_pairs == 1u + ordered && bound.order_bonus == 1 &&
              bound.group_bonus == 1 && bound.total() == 2, "boundary sum");
    }
    // The first segment of 0->4 crosses 1->2 in the initial order, but
    // its private routing vertex can move freely.
    const auto graph = layout(6, {{0,4},{1,2},{2,3},{3,4},{3,5}}, 0, 0, {{0,1},{4,5}});
    check(graph.crossings_after && !crossing_bound(graph).total(), "free routing vertices");
}

// Four members in three blocks per rank. Members 0 and 3 are contiguous
// in that order. The right rank is an identical copy offset by four.
using Positions = std::array<int, 4>;

std::vector<Positions> legal(const Edges& rules) {
    std::vector<Positions> result;
    std::array<int, 3> blocks{0, 1, 2};
    do {
        Positions pos{};
        int i = 0;
        for (int block : blocks) {
            pos[block] = i++;
            if (!block) pos[3] = i++;
        }
        bool valid = true;
        for (auto [a, b] : rules) if (pos[a] >= pos[b]) valid = false;
        if (valid) result.push_back(pos);
    } while (std::next_permutation(blocks.begin(), blocks.end()));
    return result;
}

void exhaustive() {
    // Vary all eight links outside the complete pair of two-member SCCs.
    // Keep both singleton targets on the second rank. Include branching,
    // partial and transitive rules, addressed through non-owner members.
    const std::vector<Edges> rules{{}, {{3,1}}, {{2,3}}, {{1,3},{3,2}},
                                   {{2,1},{1,3}}, {{3,2},{1,2}}};
    int checked = 0;
    for (const auto& left : rules) for (const auto& right : rules) {
        Edges before = left;
        for (auto [a, b] : right) before.emplace_back(a + 4, b + 4);
        const auto sources = legal(left), targets = legal(right);
        for (int mask = 1; mask < 512; mask += 2) {
            if (((mask | (mask >> 3) | (mask >> 6)) & 7) != 7) continue;
            Edges links{{0,4},{0,7},{3,4},{3,7}};
            for (int i = 1; i < 9; ++i)
                if (mask & (1 << i)) links.emplace_back(i / 3, i % 3 + 4);
            Edges edges = links;
            edges.insert(edges.end(), {{0,3},{3,0},{4,7},{7,4}});
            std::sort(edges.begin(), edges.end());
            const auto bound = crossing_bound(layout(8, edges, 0, 0, before));

            // A pair is forced iff it crosses in every legal drawing.
            // The first four links have both endpoint blocks in common.
            Count pairs = 0, overlap = 0, minimum = 100;
            std::vector<Count> crossings(sources.size() * targets.size());
            for (std::size_t i = 0; i < links.size(); ++i) {
                const auto [a, b] = links[i];
                for (std::size_t j = 0; j < i; ++j) {
                    const auto [c, d] = links[j];
                    bool forced = true;
                    std::size_t k = 0;
                    for (const auto& s : sources) for (const auto& t : targets) {
                        const bool cross = (s[a] - s[c]) * (t[b - 4] - t[d - 4]) < 0;
                        forced &= cross;
                        crossings[k++] += cross;
                    }
                    if (!forced || i < 4) continue;
                    ++pairs;
                    if (std::binary_search(edges.begin(), edges.end(), Edge{a,d}) &&
                        std::binary_search(edges.begin(), edges.end(), Edge{c,b})) ++overlap;
                }
            }
            for (auto count : crossings) minimum = std::min(minimum, count);
            check(bound.fixed_pairs == 1 && bound.overlap == 1, "fixed SCC rectangle");
            check(bound.order_pairs == pairs && bound.order_overlap == overlap,
                  "forced pair enumeration");
            const Count bonus = pairs - overlap > bound.group_bonus
                ? pairs - overlap - bound.group_bonus : 0;
            check(bound.order_bonus == bonus && bound.total() <= minimum, "invalid order bound");
            ++checked;
        }
    }
    check(checked == 7056, "missing exhaustive cases");
}

}  // namespace

int main() {
    exhaustive();
    boundaries();
    wide();
    dense();
    std::cout << "Order bound passed on 7056 constrained SCC graphs, multiple boundaries, "
                 "a 5000-wide matching and 50000 dense links\n";
}
