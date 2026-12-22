#include "pack.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <random>
#include <stdexcept>
#include <vector>

namespace {

using namespace rankline;
using Sizes = std::vector<Viewport>;
using Rows = std::vector<int>;
using Fit = std::optional<Viewport>;
using Wide = std::int64_t;
constexpr int limit = std::numeric_limits<int>::max();
int cases = 0, partitions = 0;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

struct Plan {
    Wide width = 0, height = 0, score = 0;
    Rows rows;
};

bool wins(const Plan& a, const Plan& b) {
    if (a.score != b.score) return a.score < b.score;
    if (a.height != b.height) return a.height < b.height;
    return std::lexicographical_compare(b.rows.rbegin(), b.rows.rend(),
                                        a.rows.rbegin(), a.rows.rend());
}

// Each internal tile boundary independently ends a row or continues it.
// This checks all ordered partitions directly, without a width search.
Plan reference(const Sizes& sizes, int header, int floor, Viewport target) {
    const int n = static_cast<int>(sizes.size());
    std::optional<Plan> best;
    Plan p;
    for (int mask = 0; mask < (1 << (n-1)); ++mask) {
        ++partitions;
        p.rows.clear();
        p.width = floor;
        p.height = Wide(header) + 24;
        Wide span = 24;
        int tallest = 0, length = 0;
        for (int i = 0; i < n; ++i) {
            span += Wide(sizes[i].width) + 24;
            tallest = std::max(tallest, sizes[i].height);
            ++length;
            if (i+1 < n && !(mask & (1 << i))) continue;
            p.width = std::max(p.width, span);
            p.height += Wide(tallest) + 24;
            p.rows.push_back(length);
            span = 24;
            tallest = length = 0;
        }
        if (p.width > limit || p.height > limit) continue;
        p.score = std::max(p.width * target.height, p.height * target.width);
        if (!best || wins(p, *best)) best = p;
    }
    check(best.has_value(), "no feasible reference partition");
    return *best;
}

// Recover row bounds from the actual offsets. With floor centering, the
// far margin has either the same size as the near margin or one more.
void positions(const Packed& actual, const Sizes& sizes, int header) {
    check(actual.offsets.size() == sizes.size(), "missing scene offset");
    Wide base = header;
    int start = 0;
    for (int count : actual.row_lengths) {
        const int end = start + count;
        Wide lo = limit, hi = 0, right = 0, tallest = 0;
        for (int i = start; i < end; ++i) {
            const auto [x,y] = actual.offsets[i];
            if (i > start) check(x == right + 24, "wrong gap within row");
            right = Wide(x) + sizes[i].width;
            lo = std::min(lo, Wide(y));
            hi = std::max(hi, Wide(y) + sizes[i].height);
            tallest = std::max(tallest, Wide(sizes[i].height));
        }
        const Wide left = actual.offsets[start].x, margin = actual.width - right;
        check(left >= 24 && (margin == left || margin == left+1), "row not centered");
        check(lo == base+24 && hi-lo == tallest, "wrong gap or row height");
        for (int i = start; i < end; ++i) {
            const Wide above = actual.offsets[i].y - lo;
            const Wide below = hi - actual.offsets[i].y - sizes[i].height;
            check(above == below || above+1 == below, "tile not vertically centered");
        }
        base = hi;
        start = end;
    }
    check(base + 24 == actual.height, "wrong lower margin");
}

Rows verify(const Sizes& sizes, int header = 0, int floor = 0, Fit fit = {}) {
    const auto target = fit.value_or(Viewport{4,3});
    const auto best = reference(sizes, header, floor, target);
    const auto actual = flow_scenes(sizes, header, floor, fit);
    const auto score = std::max(Wide(actual.width) * target.height, Wide(actual.height) * target.width);
    check(score == best.score, "suboptimal fit");
    check(actual.width == best.width && actual.height == best.height, "wrong flow dimensions");
    check(actual.row_lengths == best.rows, "wrong partition or reverse row tie");
    check(actual.columns == *std::max_element(best.rows.begin(), best.rows.end()), "wrong widest row count");
    positions(actual, sizes, header);
    ++cases;
    return best.rows;
}

void exhaustive() {
    const Viewport choices[]{{1,1},{9,131},{202,6},{21,28}};
    for (int n = 1; n <= 5; ++n) {
        for (int code = 0; code < (1 << (2*n)); ++code) {
            Sizes sizes;
            for (int i = 0; i < n; ++i) sizes.push_back(choices[(code >> (2*i)) & 3]);
            verify(sizes);
            verify(sizes, 53, 421, Viewport{390,844});
            verify(sizes, 74, 0, Viewport{1280,720});
        }
    }
    std::mt19937 random(165);
    for (int trial = 0; trial < 120; ++trial) {
        const auto sample = [&](int range) { return int(random() % range); };
        Sizes sizes(6 + trial%6);
        for (auto& tile : sizes) tile = {1+sample(500), 1+sample(300)};
        const int header = sample(128), floor = sample(900);
        const Viewport fit{1+sample(1800), 1+sample(1800)};
        verify(sizes, header, floor, fit);
    }
}

void reject(const Sizes& sizes, int header = 0, int floor = 0, Fit fit = {}) {
    try { flow_scenes(sizes, header, floor, fit); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("invalid or unrepresentable sheet accepted");
}

void limits_and_ties() {
    check(verify(Sizes(2, {100,100}), 0, 0, Viewport{1,1}) == Rows{2},
          "equal score must favor shorter sheet");
    // [2,1] is narrower at the same score and height, but its last row loses.
    check(verify({{1,1},{1,1},{10,1}}, 0, 0, Viewport{83,74}) == Rows{1,2},
          "an area tie break displaced the longer last row");
    check(verify(Sizes(5, {1,1}), 0, 0, Viewport{74,99}) == Rows{1,2,2},
          "penultimate row tie lost");
    check(verify({{100,1},{100,300},{100,300}}, 0, 0, Viewport{272,373}) == Rows{1,2},
          "tall adjacent panels should share their row");

    // Single-row width is INT_MAX-1 and single-column height is INT_MAX.
    // The second target favors the taller sheet by exactly one score unit.
    const int x = (limit-73)/2;
    const Sizes close{{x,1},{x,limit-73}};
    check(verify(close, 0, 0, Viewport{limit-1,limit}) == Rows{2}, "exact scale tie");
    check(verify(close, 0, 0, Viewport{limit-2,limit-1}) == Rows{1,1}, "large score rounded");
    verify({{limit-48,1},{1,1}}, 0, 0, Viewport{limit,1});
    verify({{1,limit-48},{1,1}}, 0, 0, Viewport{1,limit});
    verify({{1,1}}, limit-49, limit);
    reject({{limit-48,limit-48},{1,1}});
    reject({{1,1}}, limit-48);
    reject({{limit-47,1}});
    reject({});
    reject(Sizes(10001, {1,1}));
    reject({{1,1}}, -1);
    reject({{1,1}}, 0, -1);
    reject({{2,3},{0,14}});
    reject({{1,-1}});
    reject({{1,1}}, 0, 0, Viewport{0,1});
    reject({{1,1}}, 0, 0, Viewport{1,-1});
}

void large() {
    // At unit scale at most 103 tiles fit per row and at most 98 rows
    // fit. Neither dimension can decrease. Resolve ties from the end.
    constexpr int size = 10000000, header = 13;
    const Sizes sizes(10000, {size,size});
    const Viewport fit{24 + 103*(size+24), header + 24 + 98*(size+24)};
    const auto actual = flow_scenes(sizes, header, 0, fit);
    Rows expected(98, 103);
    expected.front() = 9;
    check(actual.width == fit.width && actual.height == fit.height && actual.columns == 103,
          "large sheet exceeded its optimal bounds");
    check(actual.row_lengths == expected, "wrong large tie order");
    positions(actual, sizes, header);
}

}  // namespace

int main() {
    try {
        exhaustive();
        limits_and_ties();
        large();
    } catch (const std::exception& e) {
        std::cerr << "Flow test failed after " << cases << " cases. " << e.what() << '\n';
        return 1;
    }
    std::cout << "Flow passed on " << cases << " sheets, " << partitions
              << " ordered partitions, exact ties, limits and 10000 tiles\n";
}
