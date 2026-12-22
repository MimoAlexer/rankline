#pragma once

#include "geometry.hpp"

#include <algorithm>
#include <cstdint>
#include <limits>
#include <optional>
#include <stdexcept>

namespace rankline {

struct Panels {
    int width, height;
    Point before, after;
    bool stacked;
};

struct PanelChoice {
    Panels panels;
    bool flip_before;
    bool flip_after;
};

namespace panel_detail {

// A valid pair of scenes can exceed the integer coordinate range in
// both arrangements. A different pair of scene directions may still fit.
inline std::optional<Panels> arrange(Viewport first, Viewport second, int key_height,
                                     const std::optional<Viewport>& fit) {
    auto valid = [](Viewport v) { return v.width > 0 && v.height > 0; };
    if (!valid(first) || !valid(second) || key_height < 0 || (fit && !valid(*fit)))
        throw std::runtime_error("invalid comparison panel dimensions");

    using Wide = std::int64_t;
    constexpr Wide limit = std::numeric_limits<int>::max();
    static_assert(limit <= 2147483647, "panel arithmetic assumes at most 32-bit dimensions");
    constexpr Wide heading = 48, gap = 24;
    const Wide top = key_height + heading;
    const Wide side_w = first.width + gap + second.width;
    const Wide side_h = top + std::max(first.height, second.height);
    const Wide stack_w = std::max(first.width, second.width);
    const Wide lower = top + first.height + gap + heading;
    const Wide stack_h = lower + second.height;
    const bool side_ok = side_w <= limit && side_h <= limit;
    const bool stack_ok = stack_h <= limit;
    if (!side_ok && !stack_ok) return std::nullopt;

    bool stacked = !side_ok;
    if (side_ok && stack_ok) {
        if (fit) {
            // Side by side is always wider, stacking always taller. Only
            // these two scale limits can make one candidate lose.
            stacked = fit->width * stack_h < fit->height * side_w;
        } else {
            // The 4:3 target is closer to the narrower aspect ratio iff
            // it falls below the geometric mean of the two aspect ratios.
            // Test 9 * widths > 16 * heights. Divide before multiplying
            // and keep the remainder so even near-limit ties are exact.
            const Wide widths = side_w * stack_w, heights = side_h * stack_h;
            stacked = widths > (heights / 9) * 16 + (heights % 9) * 16 / 9;
        }
    }
    const Point before{0, int(top)};
    if (stacked)
        return Panels{int(stack_w), int(stack_h), before, {0, int(lower)}, true};
    return Panels{int(side_w), int(side_h), before, {int(first.width + gap), int(top)}, false};
}

}  // namespace panel_detail

inline Panels arrange_panels(Viewport first, Viewport second, int key_height,
                             const std::optional<Viewport>& fit) {
    auto result = panel_detail::arrange(first, second, key_height, fit);
    if (!result) throw std::runtime_error("comparison canvas exceeds the supported dimensions");
    return *result;
}

inline PanelChoice choose_panels(Viewport first, Viewport second,
                                 std::optional<Viewport> alternate_first,
                                 std::optional<Viewport> alternate_second,
                                 int key_height, const std::optional<Viewport>& fit) {
    if (!fit) return {arrange_panels(first, second, key_height, fit), false, false};

    std::optional<PanelChoice> best;
    std::int64_t best_cost = 0;
    const auto consider = [&](Viewport a, Viewport b, bool flip_a, bool flip_b) {
        const auto p = panel_detail::arrange(a, b, key_height, fit);
        if (!p) return;
        // Multiplying inverse scale by the common viewport area leaves
        // only products of two positive int dimensions, exact in int64_t.
        const auto cost = std::max(std::int64_t(p->width) * fit->height,
                                   std::int64_t(p->height) * fit->width);
        if (!best || cost < best_cost) {
            best = PanelChoice{*p, flip_a, flip_b};
            best_cost = cost;
        }
    };
    // Strict improvement preserves independent directions on a tie, then
    // favors keeping the baseline direction if one flip is sufficient.
    consider(first, second, false, false);
    if (alternate_second) consider(first, *alternate_second, false, true);
    if (alternate_first) consider(*alternate_first, second, true, false);
    if (alternate_first && alternate_second) consider(*alternate_first, *alternate_second, true, true);
    if (!best) throw std::runtime_error("comparison canvas exceeds the supported dimensions");
    return *best;
}

}  // namespace rankline
