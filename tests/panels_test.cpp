#include "panels.hpp"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {

using namespace rankline;

void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

// Directly evaluate each candidate on small canvases. A larger score is
// better for both the uniform scale and the reciprocal aspect penalty.
struct Score {
    std::int64_t num, den;
};

Score score(int w, int h, const std::optional<Viewport>& fit) {
    if (!fit) return {std::min(3 * w, 4 * h), std::max(3 * w, 4 * h)};
    if (fit->width * h < fit->height * w) return {fit->width, w};
    return {fit->height, h};
}

void compare(Viewport a, Viewport b, int key, const std::optional<Viewport>& fit) {
    const auto p = arrange_panels(a, b, key, fit);
    const int sw = a.width + b.width + 24, sh = key + 48 + std::max(a.height, b.height);
    const int tw = std::max(a.width, b.width), th = key + 120 + a.height + b.height;
    const auto side = score(sw, sh, fit), stack = score(tw, th, fit);
    check(p.stacked == (stack.num * side.den > side.num * stack.den), "wrong orientation");
    check(p.width == (p.stacked ? tw : sw) && p.height == (p.stacked ? th : sh),
          "canvas dimensions");
    check(p.before.x == 0 && p.before.y == key + 48, "first panel origin");
    check(p.after.x == (p.stacked ? 0 : a.width + 24) &&
          p.after.y == (p.stacked ? key + 120 + a.height : key + 48), "second panel origin");
    check(p.before.x + a.width <= p.width && p.before.y + a.height <= p.height &&
          p.after.x + b.width <= p.width && p.after.y + b.height <= p.height,
          "panel outside canvas");
}

void choices() {
    const Viewport sizes[]{{1,1}, {71,520}, {900,33}, {420,420}, {600,350}, {176,78}};
    for (auto a : sizes) for (auto b : sizes) for (int key : {52, 74}) {
        compare(a, b, key, std::nullopt);
        for (auto box : sizes) compare(a, b, key, box);
    }
    // 800x450 and 600x600 have equal multiplicative distance to 4:3.
    const Viewport a{600,350}, b{176,78};
    check(!arrange_panels(a, b, 52, std::nullopt).stacked, "aspect tie");
    check(arrange_panels(a, {177,78}, 52, std::nullopt).stacked, "aspect just past tie");
    check(!arrange_panels(a, b, 52, Viewport{800,600}).stacked, "scale tie");
    check(arrange_panels(a, b, 52, Viewport{799,600}).stacked, "scale just past tie");
}

void rejects(Viewport a, Viewport b, int key, const std::optional<Viewport>& fit) {
    try { arrange_panels(a, b, key, fit); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("accepted invalid or unrepresentable comparison canvas");
}

void limits() {
    constexpr int m = std::numeric_limits<int>::max();
    // The two fit limits differ by exactly one in the comparison
    // (m-2)*m < (m-1)*(m-1). Both canvas dimensions are representable.
    const auto close = arrange_panels({m-26,m-173}, {1,1}, 52, Viewport{m-2,m-1});
    check(close.stacked && close.height == m && close.after.y == m-1, "near-limit scale");

    // 9 * side_w * stack_w and 16 * side_h * stack_h both exceed uint64_t.
    // Raising the larger width by one and lowering the smaller by two
    // puts the product just above the exact tie.
    const Viewport large{1999999872,1499999804};
    check(!arrange_panels(large, {104,24}, 52, std::nullopt).stacked, "large aspect tie");
    check(arrange_panels({large.width+1,large.height}, {102,24}, 52, std::nullopt).stacked,
          "large aspect just past tie");
    check(arrange_panels({1500000000,799999900}, {499999976,199999928}, 52, std::nullopt).stacked,
          "only width product overflows");

    const auto tall = arrange_panels({100,m-100}, {100,80}, 52, Viewport{1,m});
    check(!tall.stacked && tall.height == m, "only side by side fits");
    const auto wide = arrange_panels({m,1}, {80,20}, 74, Viewport{m,1});
    check(wide.stacked && wide.width == m, "only stacking fits");
    rejects({m,m-100}, {100,80}, 52, std::nullopt);
    rejects({1,m}, {100,80}, 52, std::nullopt);
    rejects({0,1}, {100,80}, 52, std::nullopt);
    rejects({1,1}, {100,80}, -1, std::nullopt);
    rejects({1,1}, {100,80}, 74, Viewport{10,0});
}

// Enumerate all eight actual canvases, using the direct scale fractions
// above instead of the production inverse-scale comparison.
void joint_grid() {
    const Viewport sizes[]{{1,1}, {800,100}, {120,680}, {117,203}, {611,362}};
    for (auto a : sizes) for (auto b : sizes) for (auto alt_a : sizes) for (auto alt_b : sizes)
        for (auto fit : sizes) for (int key : {52, 74}) {
            Score best{0,1};
            int winner = -1;
            for (int i = 0; i < 8; ++i) {
                const auto x = (i & 4) ? alt_a : a;
                const auto y = (i & 2) ? alt_b : b;
                const int w = (i & 1) ? std::max(x.width, y.width) : x.width + y.width + 24;
                const int h = (i & 1) ? key + 120 + x.height + y.height
                                      : key + 48 + std::max(x.height, y.height);
                const auto s = score(w, h, fit);
                if (s.num * best.den > best.num * s.den) {
                    winner = i;
                    best = s;
                }
            }
            const auto c = choose_panels(a, b, alt_a, alt_b, key, fit);
            const auto& p = c.panels;
            check(4 * c.flip_before + 2 * c.flip_after + p.stacked == winner, "joint winner");
            const auto chosen = score(p.width, p.height, fit);
            check(chosen.num * best.den == best.num * chosen.den, "joint canvas scale");
        }
}

void joint_ties() {
    const Viewport lr{420,210}, tb{420,140};
    const auto both = choose_panels(lr, lr, tb, tb, 52, Viewport{864,240});
    check(both.flip_before && both.flip_after && !both.panels.stacked &&
          both.panels.width == 864 && both.panels.height == 240, "joint improvement");
    const auto tied = choose_panels(lr, lr, tb, tb, 52, Viewport{420,592});
    check(!tied.flip_before && !tied.flip_after && tied.panels.stacked, "retain default directions");
    const auto single = choose_panels(lr, lr, tb, tb, 52, Viewport{420,550});
    check(!single.flip_before && single.flip_after && single.panels.after.y == 382,
          "retain the baseline when three choices tie");
    const auto pinned = choose_panels(lr, lr, tb, std::nullopt, 52, Viewport{420,550});
    check(pinned.flip_before && !pinned.flip_after && pinned.panels.after.y == 312,
          "retain explicit current direction");
    const auto legacy = choose_panels(lr, lr, tb, tb, 52, std::nullopt);
    const auto original = arrange_panels(lr, lr, 52, std::nullopt);
    check(!legacy.flip_before && !legacy.flip_after && legacy.panels.width == original.width &&
          legacy.panels.height == original.height, "no fit keeps independent choices");
}

void joint_limits() {
    constexpr int m = std::numeric_limits<int>::max();
    // Only side-by-side is representable. The alternate improves scale
    // from (m-2)/(m-1) to (m-1)/m, a difference lost in double precision.
    const Viewport tiny{1,1}, huge{m,m}, fit{m-2,m-1};
    const auto close = choose_panels({m-26,m-101}, tiny, Viewport{m-27,m-100},
                                     std::nullopt, 52, fit);
    check(close.flip_before && !close.flip_after && close.panels.width == m-2 &&
          close.panels.height == m, "near-limit direction improvement");
    const auto only = choose_panels(huge, huge, tiny, tiny, 52, fit);
    check(only.flip_before && only.flip_after, "skip unrepresentable pairs");

    bool rejected = false;
    try { choose_panels(huge, tiny, std::nullopt, tiny, 52, fit); }
    catch (const std::runtime_error&) { rejected = true; }
    check(rejected, "all pairs exceed coordinate limits");
    rejected = false;
    try { choose_panels(tiny, tiny, Viewport{0,1}, std::nullopt, 52, fit); }
    catch (const std::runtime_error&) { rejected = true; }
    check(rejected, "malformed dimensions must not be skipped");
}

}  // namespace

int main() {
    choices();
    limits();
    joint_grid();
    joint_ties();
    joint_limits();
    std::cout << "Panel geometry passed on 504 arrangements, 6250 joint cases, exact ties and limits\n";
}
