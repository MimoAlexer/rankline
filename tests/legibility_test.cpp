#include "legibility.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <numeric>
#include <stdexcept>

namespace {

using namespace rankline;
using Wide = std::int64_t;
constexpr int limit = 1000000;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

// A ceiling must be sufficient, and decreasing it by one must fail.
// Bound reported values before multiplication so a faulty result cannot
// overflow the oracle even with a canvas dimension near INT_MAX.
void minimal(Wide pixels, Wide required, Wide base) {
    check(pixels > 0 && pixels <= required, "minimum viewport dimension out of range");
    check(pixels * base >= required, "minimum viewport is insufficient");
    check((pixels - 1) * base < required, "minimum viewport has a spare pixel");
}

LabelSize verify(Viewport canvas, Viewport target, bool edges, int minimum) {
    const auto result = label_size(canvas, target, edges, minimum);
    const Wide base = edges ? 12 : 14;
    check(result.base_px == base, "wrong base font size");
    const Wide p = result.numerator, q = result.denominator;
    check(p > 0 && p <= base * std::max(target.width, target.height) &&
          q > 0 && q <= std::max(canvas.width, canvas.height), "fraction out of range");
    check(std::gcd(p, q) == 1, "unreduced pixel size");

    // Independently bound the fraction by each axis. A uniform fit
    // attains equality on at least one, including both on aspect ties.
    const Wide x = base * target.width, y = base * target.height;
    const Wide sx = q * x - p * canvas.width, sy = q * y - p * canvas.height;
    check(sx >= 0 && sy >= 0 && (!sx || !sy), "wrong fitted pixel size");

    const Wide w = Wide(minimum) * canvas.width, h = Wide(minimum) * canvas.height;
    check(result.passed == (x >= w && y >= h), "wrong threshold decision");
    check(result.passed == (p >= q * minimum), "decision disagrees with exact pixel size");
    minimal(result.minimum_width, w, base);
    minimal(result.minimum_height, h, base);
    return result;
}

void exhaustive() {
    for (int w = 1; w <= 8; ++w) for (int h = 1; h <= 8; ++h)
        for (int x = 1; x <= 8; ++x) for (int y = 1; y <= 8; ++y)
            for (bool edges : {false, true}) for (int m = 1; m <= 17; ++m)
                verify({w,h}, {x,y}, edges, m);
}

void boundaries() {
    const auto fraction = verify({720,643}, {600,1024}, false, 12);
    check(fraction.numerator == 35 && fraction.denominator == 3 && !fraction.passed &&
          fraction.minimum_width == 618 && fraction.minimum_height == 552,
          "fractional label incorrectly rounded");
    check(verify({720,643}, {600,1024}, false, 11).passed &&
          !verify({720,643}, {600,1024}, true, 11).passed, "edge labels must lower the limit");

    // Against an exact integer tie, losing a single pixel on either
    // axis must fail even if the opposite dimension has room to spare.
    for (bool edges : {false, true}) {
        const int base = edges ? 12 : 14;
        for (int m : {1, 11, 12, 14, 41, 999999, limit}) {
            const int k = std::min(5000, limit / m);
            const int x = k * m, y = std::max(1, k / 2) * m;
            const Viewport canvas{base * k, base * std::max(1, k / 2)};
            const auto tie = verify(canvas, {x,y}, edges, m);
            check(tie.passed && tie.numerator == m && tie.denominator == 1 &&
                  tie.minimum_width == x && tie.minimum_height == y, "integer tie rejected");
            check(!verify(canvas, {x-1,limit}, edges, m).passed, "one pixel short in width");
            check(!verify(canvas, {limit,y-1}, edges, m).passed, "one pixel short in height");
        }
    }
}

void extremes() {
    constexpr int top = std::numeric_limits<int>::max();
    const Viewport canvases[]{{1,1}, {1,top}, {top,1}, {top,top}, {top-1,top-2}};
    const Viewport targets[]{{1,1}, {1,limit}, {limit,1}, {limit,limit}, {limit-1,limit}};
    for (bool edges : {false, true}) {
        for (auto canvas : canvases) for (auto target : targets)
            for (int m : {1, 12, 14, 999999, limit}) verify(canvas, target, edges, m);

        // The two scale cross-products differ by exactly one. Reversing
        // the dimensions reverses the limiting axis without changing size.
        constexpr int a = 2147 * limit + 1, b = 2147 * (limit - 1) + 1;
        const auto first = verify({a,b}, {limit,limit-1}, edges, 1);
        const auto other = verify({b,a}, {limit-1,limit}, edges, 1);
        check(first.numerator == other.numerator && first.denominator == other.denominator,
              "near-tie ratio changed when transposed");
        const auto huge = verify({top,top}, {limit,limit}, edges, limit);
        check(huge.minimum_width > top && huge.minimum_height > top && !huge.passed,
              "narrowed or clamped a large required viewport");
    }
}

}  // namespace

int main() {
    exhaustive();
    boundaries();
    extremes();
    std::cout << "Legibility passed on 139264 small cases, threshold ties and integer limits\n";
}
