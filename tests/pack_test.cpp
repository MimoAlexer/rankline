#include "pack.hpp"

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
using Sizes = std::vector<Viewport>;
using Fit = std::optional<Viewport>;
using Wide = std::int64_t;
constexpr int top = std::numeric_limits<int>::max();

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

struct Candidate {
    Wide width, height, numerator, denominator;
    int columns;
};

// Compare actual uniform scaling fractions, independently of the
// implementation's inverse scale. Every factor fits a positive int.
bool better(const Candidate& a, const Candidate& b) {
    const auto left = a.numerator * b.denominator, right = b.numerator * a.denominator;
    if (left != right) return left > right;
    const auto x = a.width * a.height, y = b.width * b.height;
    return x == y ? a.columns < b.columns : x < y;
}

Candidate reference(const Sizes& sizes, int columns, int header, int floor, Fit fit) {
    const int n = static_cast<int>(sizes.size());
    const auto target = fit.value_or(Viewport{4,3});
    std::optional<Candidate> best;
    // Descending order makes ties exercise the explicit column rule.
    for (int c = n; c >= 1; --c) {
        if (columns && c != std::min(n, columns)) continue;
        const int rows = (n+c-1)/c;
        std::vector<Wide> widths(rows, 24), heights(rows);
        for (int i = 0; i < n; ++i) {
            widths[i/c] += 24LL + sizes[i].width;
            heights[i/c] = std::max<Wide>(heights[i/c], sizes[i].height);
        }
        const Wide w = std::max<Wide>(floor, *std::max_element(widths.begin(), widths.end()));
        Wide h = 24LL + header;
        for (Wide value : heights) h += value + 24;
        if (w > top || h > top) continue;
        const bool width_limited = target.width * h <= target.height * w;
        const Candidate next{w, h, width_limited ? target.width : target.height,
                             width_limited ? w : h, c};
        if (!best || better(next, *best)) best = next;
    }
    check(best.has_value(), "oracle expected a valid arrangement");
    return *best;
}

// Derive row spans from actual positions. Exact centering means the
// trailing margin is equal to the leading margin or one unit larger.
void positions(const Sizes& sizes, const Packed& p, int header) {
    check(p.offsets.size() == sizes.size(), "wrong number of scene positions");
    const int count = static_cast<int>(sizes.size());
    Wide previous = header;
    for (int i = 0; i < count; i += p.columns) {
        const int end = std::min(i+p.columns, count);
        Wide low = top, high = 0, right = 0, tallest = 0;
        for (int j = i; j < end; ++j) {
            const auto pos = p.offsets[j];
            if (j > i) check(pos.x == right + 24, "wrong horizontal gap");
            right = Wide(pos.x) + sizes[j].width;
            low = std::min<Wide>(low, pos.y);
            high = std::max(high, Wide(pos.y) + sizes[j].height);
            tallest = std::max<Wide>(tallest, sizes[j].height);
        }
        const Wide left = p.offsets[i].x, spare = p.width - right - left;
        check(left >= 24 && (spare == 0 || spare == 1), "row not horizontally centered");
        check(low == previous + 24 && high-low == tallest, "wrong row spacing or height");
        for (int j = i; j < end; ++j) {
            const Wide above = p.offsets[j].y - low;
            const Wide below = high - p.offsets[j].y - sizes[j].height;
            check(below == above || below == above+1, "scene not vertically centered");
        }
        previous = high;
    }
    check(previous+24 == p.height, "wrong lower padding");
}

int verify(const Sizes& sizes, int columns = 0, int header = 0, int floor = 0, Fit fit = {}) {
    const auto expected = reference(sizes, columns, header, floor, fit);
    const auto actual = pack_scenes(sizes, columns, header, floor, fit);
    check(actual.columns == expected.columns && actual.width == expected.width &&
          actual.height == expected.height, "wrong grid or canvas extent");
    positions(sizes, actual, header);
    return actual.columns;
}

void exhaustive() {
    const Viewport samples[]{{1,1},{8,131},{202,6},{21,28}};
    for (int n = 1; n <= 5; ++n) {
        for (int code = 0; code < (1 << (2*n)); ++code) {
            Sizes sizes;
            for (int i = 0; i < n; ++i) sizes.push_back(samples[(code >> (2*i)) & 3]);
            for (int c = 0; c <= n+1; ++c) {
                verify(sizes, c);
                verify(sizes, c, 53, 421, Viewport{390,844});
                verify(sizes, c, 74, 0, Viewport{1280,720});
            }
        }
    }
}

void reject(const Sizes& sizes, int columns, int header = 0, int floor = 0, Fit fit = {}) {
    try { pack_scenes(sizes, columns, header, floor, fit); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("invalid or overflowing pack request accepted");
}

void limits() {
    check(verify({{100,100},{100,100}}, 0, 0, 0, Viewport{1,1}) == 1,
          "equal scale and area must favor fewer columns");
    check(verify({{80,120},{80,120}}, 0, 0, 0, Viewport{232,312}) == 2,
          "smaller area must win an exact scale tie");

    // Width of the two-column grid is INT_MAX. Height of the one-column
    // grid is INT_MAX-1. Their limiting cross-products differ by one
    // on the second viewport, reversing the winner despite its larger area.
    const int x = (top-72)/2;
    const Sizes close{{x,1},{x+1,top-74}};
    check(verify(close, 0, 0, 0, Viewport{top,top-1}) == 1, "large exact scale tie");
    check(verify(close, 0, 0, 0, Viewport{top-1,top-2}) == 2, "large near-tie rounded");

    const Sizes wide{{top-48,1},{1,1}}, tall{{1,top-48},{1,1}};
    check(verify(wide) == 1 && verify(tall) == 2, "did not skip overflowing arrangements");
    verify({{1,1}}, 10000, top-49, top);
    reject(wide, 2);
    reject(tall, 1);
    reject({{top-48,top-48},{1,1}}, 0);
    reject({{1,1}}, 0, top-48);
    reject({}, 0);
    reject({{1,1}}, -1);
    reject({{1,1}}, 10001);
    reject({{1,1}}, 1, -1);
    reject({{1,1}}, 1, 0, -1);
    reject({{1,1},{0,100}}, 0);
    reject({{1,-1}}, 1);
    reject({{1,1}}, 0, 0, 0, Viewport{0,3});
    reject({{1,1}}, 1, 0, 0, Viewport{3,-1});
}

Graph graph(int n) {
    Graph g;
    g.title = "Keep this on the outer canvas";
    g.direction = Direction::rl;
    for (int i = 0; i < n; ++i) {
        auto id = "id " + std::to_string(10000+i);
        g.nodes.push_back({id, "Label " + id});
    }
    return g;
}

// Compute undirected transitive closure, then read each equivalence
// class directly in original ID order, independent of graph traversal.
void split(Graph g) {
    const int n = static_cast<int>(g.nodes.size());
    std::vector<std::vector<int>> connected(n, std::vector<int>(n));
    for (int i = 0; i < n; ++i) connected[i][i] = 1;
    for (auto [a,b] : g.edges) {
        connected[a][b] = connected[b][a] = 1;
        g.edge_labels.push_back((a+b)%3 ? g.nodes[a].id + " → " + g.nodes[b].id : "");
    }
    for (int k = 0; k < n; ++k) for (auto& row : connected)
        if (row[k]) for (int j = 0; j < n; ++j) row[j] |= connected[k][j];

    const auto parts = pack_graphs(g);
    std::size_t part = 0;
    for (int i = 0; i < n; ++i) {
        const auto& row = connected[i];
        if (std::find(row.begin(), row.end(), 1) != row.begin()+i) continue;
        const auto& local = parts.at(part++);
        check(local.title.empty() && local.direction == g.direction, "wrong part metadata");
        std::vector<int> index(n, -1);
        int count = 0;
        for (int v = 0; v < n; ++v) if (row[v]) {
            index[v] = count++;
            const auto& node = local.nodes.at(index[v]);
            check(node.id == g.nodes[v].id && node.label == g.nodes[v].label, "wrong component order");
        }
        check(static_cast<int>(local.nodes.size()) == count, "extra component nodes");
        std::size_t edge = 0;
        for (std::size_t j = 0; j < g.edges.size(); ++j) {
            const auto [u,v] = g.edges[j];
            if (!row[u]) continue;
            check(local.edges.at(edge) == Edge{index[u],index[v]} &&
                  local.edge_labels.at(edge) == g.edge_labels[j], "wrong remapping or link label");
            ++edge;
        }
        check(edge == local.edges.size() && edge == local.edge_labels.size(), "extra local edges");
    }
    check(part == parts.size(), "extra components");
}

void components() {
    for (int n : {3, 4}) {
        const int count = n == 3 ? 512 : 4096;
        for (int mask = 0; mask < count; ++mask) {
            auto g = graph(n);
            int bit = 0;
            for (int u = 0; u < n; ++u) for (int v = 0; v < n; ++v) {
                if (n == 4 && u == v) continue;
                if (mask & (1 << bit++)) g.edges.emplace_back(u, v);
            }
            split(std::move(g));
        }
    }
    auto mixed = graph(11);
    mixed.direction = Direction::automatic;
    mixed.edges = {{0,6},{1,5},{2,2},{3,5},{4,6},{5,3},{8,6},{9,3}};
    split(std::move(mixed));
}

void large() {
    // For identical unit scenes, each occupied row or column contributes
    // 25 units plus an outer 24. Only a 100 by 100 grid minimizes both
    // limiting dimensions of a square fit at this item count.
    const Sizes sizes(10000, {1,1});
    const auto p = pack_scenes(sizes, 0, 0, 0, Viewport{1,1});
    check(p.columns == 100 && p.width == 2524 && p.height == 2524, "wrong large automatic pack");
    positions(sizes, p, 0);
    const auto parts = pack_graphs(graph(10000));
    check(parts.size() == sizes.size(), "lost isolated vertices");
    for (std::size_t i = 0; i < parts.size(); ++i) {
        const auto& piece = parts[i];
        check(piece.nodes.size() == 1 && piece.nodes[0].id == "id " + std::to_string(10000+i) &&
              piece.edges.empty() && piece.title.empty(), "isolated graph order");
    }
}

}  // namespace

int main() {
    try {
        exhaustive();
        limits();
        components();
        large();
    } catch (const std::exception& ex) {
        std::cerr << "Packing test failed. " << ex.what() << '\n';
        return 1;
    }
    std::cout << "Packing passed on 1364 size sequences, 4608 graph masks, ties and 10000 scenes\n";
}
