#pragma once

#include "geometry.hpp"

#include <cstdint>
#include <numeric>

namespace rankline {

inline constexpr int node_label_px = 14;
inline constexpr int edge_label_px = 12;

struct LabelSize {
    int base_px;
    std::int64_t numerator, denominator;
    // The smallest integer viewport that works for this exact layout.
    // Either dimension can exceed the CLI's maximum accepted page size.
    std::int64_t minimum_width, minimum_height;
    bool passed;
};

inline LabelSize label_size(Viewport canvas, Viewport target, bool has_edge_labels, int minimum) {
    const int base = has_edge_labels ? edge_label_px : node_label_px;
    const auto [p, q] = target.scale(canvas.width, canvas.height);
    const std::int64_t font = std::int64_t(base) * p;
    const auto divisor = std::gcd(font, q);
    const auto required = [&](int extent) {
        return (std::int64_t(extent) * minimum + base - 1) / base;
    };
    return {base, font / divisor, q / divisor, required(canvas.width), required(canvas.height),
            font >= std::int64_t(q) * minimum};
}

}  // namespace rankline
