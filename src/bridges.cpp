#include "bridges.hpp"

#include "intersections.hpp"

#include <algorithm>
#include <tuple>

namespace rankline {

BridgeGaps bridge_gaps(const Layout& layout, const Scene& scene, const Metadata& meta,
                       Style style) {
    const auto& pairs = meta.details->pairs->items;
    if (pairs.empty()) return {};

    // Prefer a continuous line, then a required or highlighted route.
    // Finally retain the usual paint order. A single total order also
    // gives one clear top edge when several lines meet at one point.
    const auto priority = [&](int edge) {
        const auto edit = meta.comparison ? meta.comparison->edge_state[edge] : Change::same;
        const bool dashed = (style.show_crossings && style.theme == Theme::mono)
                         || edit == Change::removed || edit == Change::relabeled;
        return std::make_tuple(!dashed, meta.route && meta.route->required.paths[edge],
                                meta.highlight && meta.highlight->paths[edge], edge);
    };

    BridgeGaps gaps(layout.paths.size());
    constexpr std::int64_t radius = 6000;
    for (const auto& pair : pairs) {
        const auto [a, b] = pair.edges;
        const auto under = priority(a) < priority(b) ? a : b;
        const auto contact = crossing_contact(layout, scene, pair);
        const auto [x, y] = contact.point;
        // Work with constant width across a rank. Constrain the depth to
        // the active curved run so a gap never clips a port or label stem.
        const auto across = scene.horizontal() ? y : x;
        const auto depth = scene.horizontal() ? x : y;
        gaps[under].push_back({across - radius,
            std::max(depth - radius, std::int64_t(contact.begin) * 1000),
            across + radius,
            std::min(depth + radius, std::int64_t(contact.end) * 1000)});
    }
    for (auto& edge : gaps) {
        if (edge.empty()) continue;
        if (edge.size() > 1) edge = disjoint_gaps(edge);
        if (scene.horizontal()) {
            for (auto& gap : edge) {
                std::swap(gap.left, gap.top);
                std::swap(gap.right, gap.bottom);
            }
        }
    }
    return gaps;
}

}  // namespace rankline
