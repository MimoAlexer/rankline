#pragma once

#include <cstdint>
#include <limits>

namespace rankline {

// Compare multiplicative distances from 4:3 for positive canvas dimensions.
// The first candidate wins ties. Two products of int dimensions fit in int64,
// but multiplying both sides by the aspect factors directly can overflow.
constexpr bool prefer_four_three(int aw, int ah, int bw, int bh) {
    using Wide = std::int64_t;
    static_assert(std::numeric_limits<int>::max() <= 2147483647);
    const bool wide_a = 3LL * aw >= 4LL * ah, wide_b = 3LL * bw >= 4LL * bh;
    if (wide_a == wide_b) {
        const Wide left = Wide(aw) * bh, right = Wide(bw) * ah;
        return wide_a ? left <= right : left >= right;
    }
    // Opposite sides of the target. Compare 9*aw*bw with 16*ah*bh.
    const Wide widths = Wide(aw) * bw, heights = Wide(ah) * bh;
    const Wide floor = (heights / 9) * 16 + (heights % 9) * 16 / 9;
    // 16 is coprime to 9. The ratio is integral exactly when 9 divides heights.
    return wide_a ? widths <= floor : widths >= floor + (heights % 9 != 0);
}

}  // namespace rankline
