#include "bound.hpp"

#include <algorithm>
#include <iostream>
#include <stdexcept>

namespace {

using namespace rankline;

void check(bool value, const char* why) {
    if (!value) throw std::runtime_error(why);
}

// Direct enumeration of endpoint quadruples, independent of the path
// counter, coordinate compression and degree orientation in the solver.
void exhaustive(int size) {
    for (int mask = 0; mask < 65536; ++mask) {
        const auto has = [mask](int i, int j) { return (mask >> (4 * i + j)) & 1; };
        std::vector<Edge> edges;
        for (int i = 0; i < 4; ++i)
            for (int j = 0; j < 4; ++j)
                if (has(i, j)) edges.emplace_back(i, j + 4);
        // Group consecutive vertices in directed cycles on each side.
        if (size > 1) {
            for (int v = 0; v < 8; ++v)
                edges.emplace_back(v, size * (v / size) + (v + 1) % size);
        }
        std::sort(edges.begin(), edges.end());
        const auto graph = layout(8, edges, 0, 0);
        const auto bound = crossing_bound(graph);
        std::uint64_t r = 0, f = 0, overlap = 0, actual = 0;
        int raw[4] = {}, projected[4] = {};
        bool links[4][4][4] = {};
        for (int i = 0; i < 4; ++i) for (int j = 0; j < 4; ++j) {
            if (!has(i, j)) continue;
            links[0][i / size][j / size] = true;  // Both aggregated
            links[1][i][j / size] = true;         // Same source block
            links[2][i / size][j] = true;         // Same target block
        }
        for (int i = 0; i < 4; ++i) for (int k = i + 1; k < 4; ++k) {
            for (int j = 0; j < 4; ++j) for (int l = j + 1; l < 4; ++l) {
                for (int kind = 0; kind < 3; ++kind) {
                    const auto& link = links[kind];
                    if (kind == 1 && i / size != k / size) continue;
                    if (kind == 2 && j / size != l / size) continue;
                    if (link[i][j] && link[i][l] && link[k][j] && link[k][l]) ++projected[kind];
                }
                if (!has(i, l) || !has(k, j)) continue;
                ++actual;
                const bool frozen = i / size == k / size && j / size == l / size;
                const bool rectangle = has(i, j) && has(k, l);
                const int kind = (i / size == k / size) + 2 * (j / size == l / size);
                if (rectangle) ++raw[kind];
                r += rectangle;
                f += frozen;
                overlap += frozen && rectangle;
            }
        }
        check(graph.crossings_after == actual, "canonical inversion count");
        check(bound.rectangles == r, "incomplete rectangle count");
        check(bound.fixed_pairs == f, "incorrect fixed pair count");
        check(bound.overlap == overlap, "incorrect overlap count");
        std::uint64_t bonus = 0;
        for (int kind = 0; kind < 3; ++kind) bonus += std::max(0, projected[kind] - raw[kind]);
        check(bound.group_bonus == bonus, "incorrect grouped rectangles");
        check(bound.total() == r + f - overlap + bonus && bound.total() <= actual, "invalid bound");
        if (size == 4) check(bound.total() == actual, "fixed layers must be certified");
    }
}

void dense() {
    std::vector<Edge> edges;
    for (int i = 0; i < 200; ++i)
        for (int j = 0; j < 250; ++j)
            edges.emplace_back(i, 200 + j);
    auto graph = layout(450, edges, 0, 0);
    const auto bound = crossing_bound(graph);
    constexpr std::uint64_t expected = (200ull * 199 / 2) * (250ull * 249 / 2);
    check(bound.total() == expected && bound.rectangles == expected, "complete graph bound");
    check(bound.total() == graph.crossings_after && !graph.search.work, "dense proof");
}

}  // namespace

int main() {
    for (int size : {1, 2, 4}) exhaustive(size);
    dense();
    std::cout << "Crossing bound passed on 196608 four-by-four graphs and a 50000-edge complete graph\n";
}
