#include "intersections.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace rankline {

Corridor corridor(const Scene& s, const std::vector<int>& path, const Route& route,
                  std::size_t step) {
    const auto& node = s.boxes[path[step]];
    const auto& a = s.bands[node.layer];
    const auto& b = s.bands[node.layer + 1];
    const int x = step ? node.x : route.start;
    const int next = step + 2 == path.size() ? route.end : s.boxes[path[step + 1]].x;
    const auto middle = [](int x, int y) {
        return static_cast<int>((std::int64_t(x) + y) / 2);
    };
    const int mid = middle(a.exit, b.entry);
    const int start = a.exit + a.curve_inset;
    const int end = b.entry - a.curve_inset;
    if (route.via.empty() || route.via[step] < 0)
        return {{x, next, start, mid, end}, std::nullopt};
    const int via = route.via[step];
    const int half = s.label_depth[node.layer] / 2 + a.curve_inset;
    return {{x, via, start, middle(start, mid - half), mid - half},
            Curve{via, next, mid + half, middle(mid + half, end), end}};
}

namespace {

bool inverted(Curve a, Curve b) {
    return (a.x0 < b.x0 && a.x1 > b.x1) || (a.x0 > b.x0 && a.x1 < b.x1);
}

// Round a nonnegative fraction without multiplying its entire numerator
// by 1000. All x coordinates are nonnegative 32-bit canvas positions.
std::int64_t thousandths(std::int64_t p, std::int64_t q) {
    return 1000 * (p / q) + (1000 * (p % q) + q / 2) / q;
}

}  // namespace

CrossingPoint intersect(Curve a, Curve b) {
    if (!inverted(a, b) || a.y0 != b.y0 || a.mid != b.mid || a.y1 != b.y1)
        throw std::logic_error("crossing needs inverted cubics with common depths");

    // At the shared parameter t, the cross-axis displacement fraction is
    // u = t*t*(3 - 2*t). The endpoint gaps fix u exactly. Invert only the
    // smaller fraction to preserve precision near either end of a curve.
    const auto first = std::abs(std::int64_t(a.x0) - b.x0);
    const auto last = std::abs(std::int64_t(a.x1) - b.x1);
    const auto total = first + last;
    const auto across = thousandths(a.x0 * last + a.x1 * first, total);
    const long double u = static_cast<long double>(std::min(first, last)) / total;
    if (first > last) std::swap(a.y0, a.y1);
    long double lo = 0, hi = 0.5L;
    for (int i = 0; i < 60; ++i) {
        const long double t = (lo + hi) / 2;
        if (t * t * (3 - 2 * t) < u) lo = t;
        else hi = t;
    }
    const long double t = (lo + hi) / 2, v = 1 - t;
    const long double depth = a.y0 * v * v * v + 3.0L * a.mid * t * v + a.y1 * t * t * t;
    return {across, std::llround(1000 * depth)};
}

CrossingContact crossing_contact(const Layout& layout, const Scene& s, CrossingPair pair) {
    const auto curves = [&](int e) {
        const auto& path = layout.paths[e];
        const int step = pair.boundary - s.boxes[path.front()].layer;
        if (step < 0 || static_cast<std::size_t>(step + 1) >= path.size())
            throw std::logic_error("crossing lies outside path");
        return corridor(s, path, s.routes[e], static_cast<std::size_t>(step));
    };
    const auto a = curves(pair.edges.first);
    const auto b = curves(pair.edges.second);
    if (a.second.has_value() != b.second.has_value())
        throw std::logic_error("incompatible crossing corridors");
    const bool early = !a.second || inverted(a.first, b.first);
    const auto& active = early ? a.first : *a.second;
    const auto point = intersect(active, early ? b.first : *b.second);

    // Reuse the renderer's orientation, header and reflection convention.
    const auto origin = s.screen(0, 0);
    const auto across = s.screen(1, 0);
    const auto along = s.screen(0, 1);
    const CrossingPoint projected{
        1000LL * origin.x + (across.x - origin.x) * point.x + (along.x - origin.x) * point.y,
        1000LL * origin.y + (across.y - origin.y) * point.x + (along.y - origin.y) * point.y};
    const auto depth = [&](int y) {
        const auto p = s.screen(0, y);
        return s.horizontal() ? p.x : p.y;
    };
    const int start = depth(active.y0), end = depth(active.y1);
    return {projected, std::min(start, end), std::max(start, end)};
}

}  // namespace rankline
