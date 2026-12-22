#include "intersections.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>

namespace {

using namespace rankline;
using Real = long double;
constexpr int billion = 1000000000;

// The common horizontal weight is r = 3t^2 - 2t^3. The triple-angle
// identity gives this inverse on [0, 1/2]. Reflecting larger ratios
// avoids evaluating asin near 1 or subtracting two nearly equal inputs.
Real parameter(int source_gap, int target_gap) {
    const Real r = std::min(source_gap, target_gap) / (Real(source_gap) + target_gap);
    const Real u = std::asin(std::sqrt(r)) / 3;
    const Real t = 2 * std::sin(u) * std::sin(u + std::acos(-1.L) / 3);
    return source_gap <= target_gap ? t : 1 - t;
}

// Evaluate the original four controls by de Casteljau interpolation.
Real cubic(Real a, Real b, Real c, Real d, Real t) {
    const auto mix = [t](Real p, Real q) { return p + t * (q - p); };
    const auto middle = mix(b, c);
    return mix(mix(mix(a, b), middle), mix(middle, mix(c, d)));
}

void close(CrossingPoint point, Real x, Real y) {
    const auto dx = Real(point.x) - 1000 * x, dy = Real(point.y) - 1000 * y;
    if (!(std::abs(dx) <= 0.51L && std::abs(dy) <= 0.51L)) {
        std::cerr << "Difference in thousandths (" << dx << ", " << dy << ")\n";
        throw std::runtime_error("intersection exceeds 0.00051 units on an axis");
    }
}

void verify(Curve a, Curve b) {
    if (!(a.x0 < b.x0 && b.x1 < a.x1))
        throw std::runtime_error("fixture lacks a strict inversion");
    const Real t = parameter(b.x0 - a.x0, a.x1 - b.x1);
    const auto point = intersect(a, b);
    const auto reversed = intersect(b, a);
    for (const Curve& curve : {a, b}) {
        const Real x = cubic(curve.x0, curve.x0, curve.x1, curve.x1, t);
        const Real y = cubic(curve.y0, curve.mid, curve.mid, curve.y1, t);
        close(point, x, y);
        close(reversed, x, y);
    }
}

void known(Curve a, Curve b, std::int64_t x, std::int64_t y) {
    for (const auto p : {intersect(a, b), intersect(b, a)}) {
        if (p.x == x && p.y == y) continue;
        std::cerr << "Expected (" << x << ", " << y << "), got (" << p.x << ", " << p.y << ")\n";
        throw std::runtime_error("wrong exact intersection");
    }
    verify(a, b);
}

void analytic() {
    // t = 1/2. With odd height, the depth is a weighted combination
    // of the actual controls and differs from the integer control depth.
    known({0,100,0,20,100}, {10,90,0,20,100}, 50000, 27500);
    known({9,4,4,43,83}, {10,3,4,43,83}, 6500, 43125);

    // t = 1/4 and r = 5/32. Both paths move right, almost in parallel.
    known({0,320,8,40,88}, {5,293,8,40,88}, 50000, 27250);
    known({0,320,0,1,3}, {5,293,0,1,3}, 50000, 609);

    // For t = k/1000, setting the first horizontal span to 1000^3
    // makes the crossing with a vertical path occur at an integer x.
    // A centered billion-unit depth likewise gives an exact integer y.
    for (std::int64_t k : {1, 2, 17, 499, 500, 501, 983, 998, 999}) {
        const int x = static_cast<int>(k * k * (3000 - 2*k));
        const auto y = k * (1500000 - 1500*k + k*k);
        known({0,billion,0,billion/2,billion}, {x,x,0,billion/2,billion}, 1000LL*x, 1000*y);
    }
}

void extremes() {
    // A centered curve must still hit its exact midpoint on either side
    // of the signed 32-bit limit for three times the control depth.
    for (int mid : {715827882, 715827883, billion-1})
        known({0,2,mid-1,mid,mid+1}, {2,0,mid-1,mid,mid+1}, 1000, 1000LL*mid);

    // One-unit separation at either end gives a root near a flat
    // endpoint of the horizontal cubic, magnifying any parameter error.
    for (int mid : {1, billion/2, billion-1}) {
        const Curve diagonal{0,billion,0,mid,billion};
        verify(diagonal, {1,0,0,mid,billion});
        verify(diagonal, {billion,billion-1,0,mid,billion});
        verify(diagonal, {billion,0,0,mid,billion});
        verify({billion-1,billion-2,0,mid,billion}, {billion,0,0,mid,billion});
        verify({0,1,0,mid,billion}, {billion,0,0,mid,billion});
    }
    // Very shallow depth and large offsets in both coordinates.
    verify({0,billion,billion-3,billion-2,billion},
           {billion-3,1,billion-3,billion-2,billion});
    verify({billion-5,billion,billion-2,billion-1,billion},
           {billion,billion-1,billion-2,billion-1,billion});
}

void large_corridor() {
    // Every midpoint sum here exceeds INT_MAX. The two symmetric paths
    // cross at t=1/2, so the exact depth is (start + 6*mid + end)/8.
    constexpr int top = 1900000000;
    Layout l;
    l.paths = {{0,3}, {1,2}};
    Scene s;
    s.boxes.resize(4);
    s.boxes[2].layer = s.boxes[3].layer = 1;
    s.bands.resize(2);
    s.bands[0].exit = top;
    s.bands[0].curve_inset = 4;
    s.bands[1].entry = top + 203;
    s.routes.resize(2);
    s.routes[0].start = s.routes[1].end = 100;
    s.routes[1].start = s.routes[0].end = 300;
    const auto expect = [&](int depth) {
        const auto p = crossing_point(l, s, {0,{0,1}});
        if (p.x != 200000 || p.y != 1000LL * top + depth)
            throw std::runtime_error("incorrect large corridor intersection");
    };
    expect(101125);  // Offset controls 4, 101, 101, 199.
    s.label_depth = {34};
    s.routes[0].via = {300};
    s.routes[1].via = {100};
    expect(42000);   // Inversion before the label, 4, 42, 42, 80.
    s.routes[0].via = {100};
    s.routes[1].via = {300};
    expect(160125);  // Inversion after the label, 122, 160, 160, 199.
}

void grid() {
    for (int a = 0; a < 8; ++a) for (int b = a + 1; b <= 8; ++b)
        for (int c = 0; c < 8; ++c) for (int d = c + 1; d <= 8; ++d)
            for (int mid : {1, 50, 100})
                verify({a,d,0,mid,101}, {b,c,0,mid,101});

    std::mt19937 gen(153);
    const auto below = [&](int n) { return static_cast<int>(gen() % n); };
    for (int i = 0; i < 1000; ++i) {
        const int a = below(billion), b = a + 1 + below(billion-a);
        const int c = below(billion), d = c + 1 + below(billion-c);
        const int y = below(billion-1), height = 2 + below(billion-y-1);
        const int mid = y + (i % 2 ? height/2 : 1 + below(height-1));
        verify({a,d,y,mid,y+height}, {b,c,y,mid,y+height});
    }
}

}  // namespace

int main() {
    try {
        analytic();
        extremes();
        large_corridor();
        grid();
    } catch (const std::exception& ex) {
        std::cerr << ex.what() << '\n';
        return 1;
    }
    std::cout << "Intersection tests passed for exact roots, endpoint limits and 4888 grid and random cases\n";
}
