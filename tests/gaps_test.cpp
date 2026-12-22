#include "gaps.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>

namespace {

using namespace rankline;
using Unit = std::int64_t;
using Boxes = std::vector<Gap>;
using Corner = std::array<Unit, 3>;
constexpr Unit extent = 2000000000000LL;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

// Products can exceed 64 bits. Store area in whole 10^12-unit squares
// and a remainder. Splitting each side at 10^6 keeps every term in range.
struct Area {
    Unit whole = 0, remainder = 0;
    void add(Gap box) {
        constexpr Unit m = 1000000, square = m * m;
        const Unit w = box.right - box.left, h = box.bottom - box.top;
        const Unit cross = (w / m) * (h % m) + (h / m) * (w % m);
        const Unit tail = remainder + cross * m + (w % m) * (h % m);
        whole += (w / m) * (h / m) + tail / square;
        remainder = tail % square;
    }
};

// The 2D prefix sum of the signed corners equals the number of rectangles
// covering each point (using half-open intervals). Equality with a known
// disjoint cover proves both coverage and multiplicity, even if the output
// uses completely different cut lines. No grid is needed for large inputs.
void verify(const Boxes& input, const Boxes& expected) {
    const auto output = disjoint_gaps(input);
    check(output.size() <= 8 * input.size(), "excessive number of gap pieces");
    std::vector<Corner> events;
    events.reserve(4 * (output.size() + expected.size()));
    const auto collect = [&](const Boxes& boxes, int sign) {
        Area total;
        for (const auto& b : boxes) {
            check(0 <= b.left && b.left < b.right && b.right <= extent &&
                  0 <= b.top && b.top < b.bottom && b.bottom <= extent,
                  "invalid gap bounds");
            total.add(b);
            events.push_back({b.left, b.top, sign});
            events.push_back({b.right, b.top, -sign});
            events.push_back({b.left, b.bottom, -sign});
            events.push_back({b.right, b.bottom, sign});
        }
        return total;
    };
    const auto actual = collect(output, 1), reference = collect(expected, -1);
    check(actual.whole == reference.whole && actual.remainder == reference.remainder,
          "wrong union area");
    std::sort(events.begin(), events.end());
    for (std::size_t i = 0; i < events.size();) {
        const auto start = i;
        Unit balance = 0;
        do { balance += events[i++][2]; }
        while (i < events.size() && events[i][0] == events[start][0] &&
               events[i][1] == events[start][1]);
        check(!balance, "union coverage or multiplicity changed");
    }

    if (input.size() > 32) return;
    for (std::size_t i = 0; i < output.size(); ++i)
        for (std::size_t j = 0; j < i; ++j) {
            const auto& a = output[i];
            const auto& b = output[j];
            check(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top,
                  "overlapping output interiors");
        }
}

// Input endpoints partition the plane into cells of constant coverage.
// Testing each minimum coordinate with half-open comparisons is exact.
void small(const Boxes& input) {
    std::vector<Unit> xs, ys;
    for (const auto& b : input) {
        xs.insert(xs.end(), {b.left, b.right});
        ys.insert(ys.end(), {b.top, b.bottom});
    }
    for (auto* axis : {&xs, &ys}) {
        std::sort(axis->begin(), axis->end());
        axis->erase(std::unique(axis->begin(), axis->end()), axis->end());
    }
    Boxes cells;
    for (std::size_t i = 1; i < xs.size(); ++i) for (std::size_t j = 1; j < ys.size(); ++j) {
        const Unit x = xs[i-1], y = ys[j-1];
        if (std::any_of(input.begin(), input.end(), [&](const Gap& b) {
                return b.left <= x && x < b.right && b.top <= y && y < b.bottom;
            })) cells.push_back({x,y,xs[i],ys[j]});
    }
    verify(input, cells);
}

void exhaustive() {
    // Four possible horizontal starts and three vertical intervals.
    // Different widths make neighbors disjoint, touching or overlapping.
    for (int width : {1, 2, 3, 4}) {
        Boxes choices;
        for (int x = 0; x < 4; ++x) for (int y = 0; y < 2; ++y)
            for (int end = y + 1; end <= 2; ++end)
                choices.push_back({x,y,x+width,end});
        for (int mask = 0; mask < 4096; ++mask) {
            Boxes input;
            for (int i = 0; i < 12; ++i)
                if (mask & (1 << i)) input.push_back(choices[i]);
            small(input);
        }
    }
}

void examples() {
    small({});
    small({{0,0,1,1}});
    small({{0,0,4,8}, {0,0,4,8}, {0,2,4,6}, {2,2,6,6}, {6,6,10,9}, {4,6,8,8}});
    // A short-lived bridge joins two islands. Several starts and ends
    // coincide exactly, and one interval outlasts its neighbor.
    small({{1,0,6,5}, {1,0,6,8}, {8,1,13,7}, {4,2,9,5}, {5,5,10,6}, {1,8,6,10}});
    small({{0,0,1,extent}, {1,0,2,1}, {1,extent-1,2,extent},
           {extent-1,extent-1,extent,extent}});
    small({{0,0,extent-1,extent}, {1,1,extent,extent-1}, {1,1,extent,extent-1}});
    small({{0,0,extent,extent}, {0,1,extent,extent-1}, {0,0,extent,extent}});
}

void randomized() {
    std::mt19937_64 rng(155);
    const auto below = [&](Unit n) { return static_cast<Unit>(rng() % n); };
    for (int i = 0; i < 400; ++i) {
        const Unit span = i % 2 ? 16 : extent;
        const Unit width = 1 + below(span);
        const int count = 1 + static_cast<int>(rng() % 20);
        Boxes input;
        for (int j = 0; j < count; ++j) {
            const Unit x = below(span - width + 1), y = below(span);
            const auto bottom = y + 1 + below(span - y);
            input.push_back({x, y, x+width, bottom});
            if (j % 5 == 0) input.push_back(input.back());
        }
        small(input);
        std::shuffle(input.begin(), input.end(), rng);
        small(input);
    }
}

void stress() {
    constexpr Unit n = 50000, w = 2*n;
    std::mt19937 rng(153);
    Boxes input, strips;
    for (Unit i = 0; i < n; ++i) input.push_back({1,i,extent-1,extent-i});
    std::shuffle(input.begin(), input.end(), rng);
    verify(input, {{1,0,extent-1,extent}});

    // All the squares meet. Before the last start the right edge grows
    // by one per row. After the first end the left edge follows it.
    input.clear();
    for (Unit i = 0; i < n; ++i) input.push_back({i,i,i+w,i+w});
    for (Unit i = 0; i < n-1; ++i) strips.push_back({0,i,i+w,i+1});
    strips.push_back({0,n-1,n-1+w,w});
    for (Unit i = 0; i < n-1; ++i) strips.push_back({i+1,w+i,n-1+w,w+i+1});
    std::shuffle(input.begin(), input.end(), rng);
    verify(input, strips);

    // Many simultaneous active components with distinct start and end
    // times. Re-emitting all active intervals on each event is quadratic.
    input.clear();
    for (Unit i = 0; i < n; ++i) input.push_back({3*i,i,3*i+2,w-i});
    verify(input, input);
}

}  // namespace

int main() {
    try {
        exhaustive();
        examples();
        randomized();
        stress();
    } catch (const std::exception& ex) {
        std::cerr << "Gap union test failed. " << ex.what() << '\n';
        return 1;
    }
    std::cout << "Gap unions passed on 16384 subsets, 400 shuffled cases and three 50000-box inputs\n";
}
