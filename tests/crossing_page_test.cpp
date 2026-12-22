#include "crossing.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>

namespace {

using namespace rankline;
using Count = std::uint64_t;
using Edges = std::vector<Edge>;
using Key = std::array<int, 6>;
using Keys = std::vector<Key>;
constexpr Count largest = std::numeric_limits<Count>::max();

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

// Enumerate ordered pairs of segments directly. The strict inequalities
// select one orientation, excluding shared sources and shared targets.
// Sorting the full six-field keys is independent of any paging algorithm.
Keys enumerate(const Layout& l) {
    struct Segment { int rank, source, target, path; };
    std::size_t n = 0;
    for (const auto& row : l.layers) n += row.size();
    std::vector<int> rank(n), slot(n);
    for (int r = 0; r < static_cast<int>(l.layers.size()); ++r) {
        int i = 0;
        for (int v : l.layers[r]) {
            rank.at(v) = r;
            slot.at(v) = i++;
        }
    }
    std::vector<Segment> segments;
    for (int e = 0; e < static_cast<int>(l.paths.size()); ++e) {
        const auto& path = l.paths[e];
        for (std::size_t j = 1; j < path.size(); ++j) {
            const int a = path[j-1], b = path[j];
            if (rank[a] == rank[b]) continue;
            check(rank[a] + 1 == rank[b], "nonconsecutive route segment");
            segments.push_back({rank[a], slot[a], slot[b], e});
        }
    }
    Keys keys;
    for (auto a : segments) for (auto b : segments)
        if (a.rank == b.rank && a.source < b.source && a.target > b.target)
            keys.push_back({a.rank, b.source, b.path, a.target, a.source, a.path});
    std::sort(keys.begin(), keys.end());
    return keys;
}

void unchanged(const CrossingDetails& base, const CrossingDetails& d) {
    check(d.edges.size() == base.edges.size() && d.boundaries.size() == base.boundaries.size(),
          "paging changed attribution dimensions");
    for (std::size_t i = 0; i < d.edges.size(); ++i) {
        const auto& a = base.edges[i];
        const auto& b = d.edges[i];
        check(a.before == b.before && a.after == b.after, "paging changed incident counts");
    }
    for (std::size_t r = 0; r < d.boundaries.size(); ++r) {
        const auto& a = base.boundaries[r];
        const auto& b = d.boundaries[r];
        check(a.before == b.before && a.after == b.after && a.example == b.example,
              "paging changed a boundary count or witness");
    }
}

void verify(const Layout& l, bool every_offset = false) {
    const auto keys = enumerate(l);
    const auto base = crossing_details(l);
    check(!base.pairs && keys.size() == l.crossings_after, "unexpected default page or pair count");
    const auto page = [&](int limit, Count offset) {
        const auto d = crossing_details(l, limit, offset);
        unchanged(base, d);
        check(d.pairs.has_value(), "missing requested page");
        const auto& p = *d.pairs;
        const auto start = static_cast<std::size_t>(std::min<Count>(offset, keys.size()));
        const auto count = std::min<std::size_t>(limit, keys.size() - start);
        check(p.limit == limit && p.offset == offset && p.items.size() == count &&
              p.remaining == keys.size() - start - count, "wrong page bounds or remaining count");
        for (std::size_t i = 0; i < count; ++i) {
            const auto& k = keys[start + i];
            check(p.items[i].boundary == k[0] && p.items[i].edges == Edge{k[5], k[2]},
                  "wrong crossing pair, orientation or order");
        }
    };
    page(13, 0);
    page(1, keys.size() / 2);
    page(2, keys.size());
    page(3, keys.size() + 1);
    page(4, largest);
    if (keys.size() > 50000) {
        page(50000, 0);
        page(50000, 50000);
    }
    if (every_offset) {
        for (Count offset = 0; offset <= keys.size(); ++offset)
            for (int limit : {1, 2, 7, 19}) page(limit, offset);
        page(50000, largest - 3);
        page(50000, Count{1} << 63);
    }
}

void exhaustive() {
    for (int mask = 0; mask < 4096; ++mask) {
        Edges edges;
        int bit = 0;
        for (int i = 0; i < 4; ++i) for (int j = 0; j < 4; ++j)
            if (i != j && (mask & (1 << bit++))) edges.emplace_back(i, j);
        verify(layout(4, edges, 0));
        verify(layout(4, edges, 2));
    }
    for (int mask = 0; mask < 512; ++mask) {
        Edges edges;
        for (int i = 0; i < 9; ++i)
            if (mask & (1 << i)) edges.emplace_back(i / 3, 3 + i % 3);
        verify(layout(6, edges, 0), true);
        verify(layout(6, edges, 2, 0, {}, {}, 2, false, {}, 3));
    }
}

void examples() {
    verify(layout(1, {}, 0), true);
    verify(layout(3, {{0,0},{0,1},{1,2},{2,0}}, 0), true);
    // Distinct source and target members of the same two SCCs still
    // cross. Loops and internal feedback never contribute segments.
    verify(layout(5, {{0,0},{0,1},{0,3},{0,4},{1,4},{3,0},{3,1},{3,4},{4,1}}, 0), true);

    // Reverse both rows so path index order disagrees with source and
    // target slot order. Many earlier paths end at the same target.
    Edges dense;
    for (int u = 0; u < 5; ++u) for (int v = 5; v < 10; ++v) dense.emplace_back(u, v);
    verify(layout(10, dense, 1, 0, {}, {{4,3,2,1,0},{9,8,7,6,5}}), true);

    // The same two long paths cross on three consecutive boundaries.
    // Change only final slots, keeping their canonical routing IDs.
    auto repeated = layout(7, {{0,5},{1,6},{2,3},{3,4},{4,5},{4,6}}, 0);
    std::swap(repeated.layers[1][1], repeated.layers[1][2]);
    std::swap(repeated.layers[3][0], repeated.layers[3][1]);
    const auto keys = enumerate(repeated);
    repeated.crossings_after = keys.size();
    Edges directions;
    for (const auto& k : keys)
        if (k[5] <= 1 && k[2] <= 1) directions.emplace_back(k[5], k[2]);
    check(directions == Edges{{0,1},{1,0},{0,1}}, "missing repeated crossing fixture");
    verify(repeated, true);

    // A reversed matching supplies just over one maximum-size page.
    Edges matching;
    for (int i = 0; i < 317; ++i) matching.emplace_back(i, 633-i);
    const auto full = layout(634, matching, 0);
    check(full.crossings_after == 50086, "wrong matching fixture");
    verify(full);
}

constexpr Count pairs(Count n) { return n * (n - 1) / 2; }

void huge_offset() {
    // 30 disjoint 40-by-40 groups. A separate three-vertex chain and
    // fan force all 48000 original links to span four boundaries.
    constexpr int side = 1200, width = 40, groups = side / width, links = side * width;
    Edges edges{{0,side}};
    for (int u = 0; u < side; ++u) for (int j = 0; j < width; ++j)
        edges.emplace_back(u, side + 3 + (u / width) * width + j);
    edges.emplace_back(side, side+1);
    edges.emplace_back(side+1, side+2);
    for (int j = 0; j < side; ++j) edges.emplace_back(side+2, side+3+j);
    auto l = layout(2*side + 3, edges, 0);
    for (int r : {1, 3}) {
        auto& row = l.layers.at(r);
        check(row.size() == links + 1, "missing long-link routing vertices");
        std::reverse(row.begin() + 1, row.end());
    }
    // First boundary reverses source groups. Both internal boundaries
    // reverse every route. On the last, all between-group pairs cross.
    // Within a group count each source's own reversal, plus inversions
    // between sources. The fan also crosses all lower target slots.
    constexpr Count first = pairs(side) * width * width;
    constexpr Count last = pairs(groups) * width * width * width * width +
        groups * (width * pairs(width) + pairs(width) * pairs(width)) + width * pairs(side);
    l.crossings_after = first + 2 * pairs(links) + last;
    check(l.crossings_after == 4616556000ULL, "wrong 64-bit fixture");

    // The last path in source order on boundary 3 is edge 1. Its last
    // target group is the fan's final edge, then the 40 long paths to
    // that target in descending original index order.
    const Count offset = l.crossings_after - (width + 1);
    const auto d = crossing_details(l, 50, offset);
    check(d.pairs && d.pairs->offset == offset && !d.pairs->remaining &&
          d.pairs->items.size() == width + 1, "wrong page beyond uint32");
    for (int i = 0; i <= width; ++i) {
        const int earlier = i ? links - (i-1)*width : static_cast<int>(edges.size()) - 1;
        const auto& p = d.pairs->items[i];
        check(p.boundary == 3 && p.edges == Edge{earlier,1}, "wrong tail of large crossing page");
    }
    const auto head = crossing_details(l, 1, 0);
    check(head.pairs && head.pairs->items.size() == 1 &&
          head.pairs->remaining == l.crossings_after - 1, "narrowed remaining count");
}

void invalid_pages() {
    const auto l = layout(2, {{0,1}}, 0);
    check(!crossing_details(l, 0, 0).pairs, "zero limit should omit the page");
    for (auto [limit, offset] : Edges{{-1,0},{50001,0},{0,1}}) {
        bool rejected = false;
        try { crossing_details(l, limit, offset); }
        catch (const std::invalid_argument&) { rejected = true; }
        check(rejected, "invalid crossing page accepted");
    }
}

}  // namespace

int main() {
    exhaustive();
    examples();
    invalid_pages();
    huge_offset();
    std::cout << "Crossing pages passed on 4608 graphs, repeated pairs and 64-bit offsets\n";
}
