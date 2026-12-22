#include "wrap_fit.hpp"

#include "aspect.hpp"
#include "pack.hpp"
#include "panels.hpp"

#include <algorithm>
#include <stdexcept>

namespace rankline {
namespace {

struct Sizes {
    Viewport primary;
    std::optional<Viewport> alternate;
};

Sizes dimensions(const WrapInput& input, int width, int& next) {
    Placement options = input.options;
    options.wrap_columns = width;
    const auto size = [&](Direction direction) {
        return measure(input.graph, input.layout, direction, options, next);
    };
    if (input.direction != Direction::automatic) return {size(input.direction), std::nullopt};
    // Only the best scale matters here. The winning manual placement will
    // resolve direction and arrangement ties exactly as in a normal run.
    return {size(Direction::tb), size(Direction::lr)};
}

template<class Score>
WrapPlan search_width(const Score& score) {
    // Zero selects distinct defaults for nodes and arrows. Prefer those on
    // a tie, then the widest common width attaining the same scale.
    int unused = 121;
    WrapPlan best{{0, 1}, score(0, unused)};
    for (int width = 8; width <= 120;) {
        int next = 121;
        const auto cost = score(width, next);
        if (next <= width || next > 121) throw std::logic_error("invalid wrap threshold");
        ++best.choice.measured;
        // Every limit in [width,next) produces identical lines. Take the
        // last one to implement the tie break without any extra measurements.
        if (cost < best.cost || (cost == best.cost && best.choice.columns)) {
            best.cost = cost;
            best.choice.columns = next - 1;
        }
        width = next;
    }
    return best;
}

}  // namespace

std::int64_t fit_cost(Viewport canvas, Viewport target) {
    // Inverse scale multiplied by the (constant) area of the target.
    return std::max(std::int64_t(canvas.width) * target.height,
                    std::int64_t(canvas.height) * target.width);
}

WrapPlan choose_width(const WrapInput& first, Viewport target,
                      const WrapInput* second, int key_height) {
    const auto score = [&](int width, int& next) {
        const auto a = dimensions(first, width, next);
        if (!second) {
            const auto cost = fit_cost(a.primary, target);
            return a.alternate ? std::min(cost, fit_cost(*a.alternate, target)) : cost;
        }
        const auto b = dimensions(*second, width, next);
        const auto choice = choose_panels(a.primary, b.primary, a.alternate, b.alternate,
                                          key_height, target);
        return fit_cost({choice.panels.width, choice.panels.height}, target);
    };
    return search_width(score);
}

WrapPlan choose_sheet_width(const std::vector<WrapInput>& inputs, int columns, int header,
                            int min_width, Viewport target) {
    // Remeasure only tiles whose next line-break event is due. A single
    // long caption can trigger many grid scores without affecting the
    // placement of thousands of shorter, unrelated workflows.
    std::vector<Viewport> sizes(inputs.size());
    std::vector<int> thresholds(inputs.size(), 8);
    const auto score = [&](int width, int& next) {
        for (std::size_t i = 0; i < inputs.size(); ++i) {
            if (width == 0 || width >= thresholds[i]) {
                int event = 121;
                const auto bounds = dimensions(inputs[i], width, event);
                auto size = bounds.primary;
                if (bounds.alternate && !prefer_four_three(size.width, size.height,
                        bounds.alternate->width, bounds.alternate->height))
                    size = *bounds.alternate;
                sizes[i] = size;
                if (width) thresholds[i] = event;
            }
            next = std::min(next, thresholds[i]);
        }
        const auto grid = arrange_sheet(sizes, columns, header, min_width, target);
        return fit_cost({grid.width, grid.height}, target);
    };
    return search_width(score);
}

}  // namespace rankline
