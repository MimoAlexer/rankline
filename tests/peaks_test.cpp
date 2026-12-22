#include "checks.hpp"
#include "crossing.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>

namespace {

using namespace rankline;
using Count = std::uint64_t;
using Totals = std::vector<Count>;
using Edges = std::vector<Edge>;
constexpr Count maximum = std::numeric_limits<Count>::max();

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

void expect(const CrossingPeaks& peaks, int edge, Count incident, int boundary, Count crossings) {
    check(peaks.edge.index == edge && peaks.edge.count == incident, "wrong busiest edge");
    check(peaks.boundary.index == boundary && peaks.boundary.count == crossings,
          "wrong busiest boundary");
}

void counts() {
    CrossingDetails d;
    expect(crossing_peaks(d), -1, 0, -1, 0);

    constexpr Count high = (Count{1} << 63) + 7;
    d.edges = {{maximum,0}, {0,high-1}, {0,high}, {maximum,high}, {0,0}};
    expect(crossing_peaks(d), 2, high, -1, 0);
    d.boundaries.resize(5);
    d.boundaries[0].before = maximum;
    d.boundaries[1].after = maximum;
    d.boundaries[3].after = maximum;
    expect(crossing_peaks(d), 2, high, 1, maximum);
    d.edges.clear();
    expect(crossing_peaks(d), -1, 0, 1, maximum);

    d.edges.resize(50000);
    d.boundaries.assign(9999, {});
    d.edges.front().before = d.boundaries.front().before = maximum;
    expect(crossing_peaks(d), -1, 0, -1, 0);
    d.edges.back().after = maximum;
    d.boundaries.back().after = (Count{1} << 32) + 1;
    expect(crossing_peaks(d), 49999, maximum, 9998, (Count{1} << 32) + 1);
}

void compare(CrossingPeak actual, const Totals& expected) {
    const auto best = std::max_element(expected.begin(), expected.end());
    const Count value = best == expected.end() ? 0 : *best;
    const int index = value ? static_cast<int>(best - expected.begin()) : -1;
    check(actual.index == index && actual.count == value, "peak disagrees with direct enumeration");
}

// Count each pair of original paths on every shared boundary directly.
// The oracle never reads a production edge count, boundary count or witness.
CrossingPeaks verify(const Layout& l, int limit = 0, Count offset = 0) {
    std::size_t vertices = 0;
    for (const auto& row : l.layers) vertices += row.size();
    std::vector<int> rank(vertices), slot(vertices);
    for (int r = 0; r < static_cast<int>(l.layers.size()); ++r) {
        int pos = 0;
        for (int v : l.layers[r]) {
            rank.at(v) = r;
            slot.at(v) = pos++;
        }
    }
    Totals edges(l.paths.size()), boundaries(l.layers.size() - 1);
    Count total = 0;
    for (std::size_t i = 0; i < l.paths.size(); ++i) {
        const auto& a = l.paths[i];
        for (std::size_t j = 0; j < i; ++j) {
            const auto& b = l.paths[j];
            for (std::size_t s = 1; s < a.size(); ++s) {
                const int u = a[s-1], v = a[s];
                if (rank[u] == rank[v]) continue;
                for (std::size_t t = 1; t < b.size(); ++t) {
                    const int x = b[t-1], y = b[t];
                    if (rank[u] != rank[x] || rank[v] != rank[y]) continue;
                    if ((slot[u] < slot[x] && slot[v] > slot[y]) ||
                        (slot[u] > slot[x] && slot[v] < slot[y])) {
                        ++edges[i];
                        ++edges[j];
                        ++boundaries.at(rank[u]);
                        ++total;
                    }
                }
            }
        }
    }
    check(total == l.crossings_after, "full crossing count mismatch");
    const auto actual = crossing_peaks(crossing_details(l, limit, offset));
    compare(actual.edge, edges);
    compare(actual.boundary, boundaries);
    return actual;
}

void examples() {
    expect(verify(layout(1, {}, 0)), -1, 0, -1, 0);
    expect(verify(layout(3, {{0,0},{0,1},{1,2},{2,0}}, 0)), -1, 0, -1, 0);

    // The long edge crosses on boundaries 0 and 2. It shares the
    // destination of edge 3, so that pair contributes no extra crossing.
    const Edges bypass{{0,4},{1,2},{2,3},{3,4},{3,5}};
    expect(verify(layout(6, bypass, 0)), 0, 2, 0, 1);
    const auto clear = layout(6, bypass, 8);
    check(clear.crossings_before == 2, "expected nonempty initial crossing counts");
    expect(verify(clear), -1, 0, -1, 0);

    // Three edges tie at the last boundary. Neither a single-pair page
    // nor an empty page beyond the end should narrow the peak query.
    const auto fan = layout(8, {{0,1},{1,2},{1,3},{1,4},{2,7},{3,6},{4,5}}, 0);
    expect(verify(fan), 4, 2, 2, 3);
    expect(verify(fan, 1, 1), 4, 2, 2, 3);
    expect(verify(fan, 1, maximum), 4, 2, 2, 3);
}

void subsets(int n, Edges possible) {
    std::sort(possible.begin(), possible.end());
    for (unsigned mask = 0; mask < (1u << possible.size()); ++mask) {
        Edges edges;
        for (std::size_t bit = 0; bit < possible.size(); ++bit)
            if (mask & (1u << bit)) edges.push_back(possible[bit]);
        verify(layout(n, edges, 0));
        verify(layout(n, edges, 3));
    }
}

void exhaustive() {
    Edges directed, acyclic;
    for (int a = 0; a < 4; ++a) for (int b = 0; b < 4; ++b)
        if (a != b) directed.emplace_back(a, b);
    // This topological order deliberately differs from canonical ID order.
    const int order[]{3, 0, 4, 2, 1};
    for (int i = 0; i < 5; ++i) for (int j = i + 1; j < 5; ++j)
        acyclic.emplace_back(order[i], order[j]);
    subsets(4, directed);
    subsets(5, acyclic);
}

}  // namespace

int main() {
    try {
        counts();
        examples();
        exhaustive();
    } catch (const std::exception& error) {
        std::cerr << "Crossing peak test failed. " << error.what() << '\n';
        return 1;
    }
    std::cout << "Crossing peaks passed on 10240 layouts, long routes, tied maxima and 64-bit limits\n";
}
