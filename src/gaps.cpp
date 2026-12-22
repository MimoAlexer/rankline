#include "gaps.hpp"

#include <algorithm>
#include <set>
#include <stdexcept>
#include <tuple>

namespace rankline {
namespace {

using Coordinate = std::int64_t;

struct Event {
    Coordinate strip, y, endpoint;
    bool from_left, enter;
};

}  // namespace

std::vector<Gap> disjoint_gaps(const std::vector<Gap>& boxes) {
    if (boxes.empty()) return {};
    const auto& first = boxes.front();
    if (std::all_of(boxes.begin() + 1, boxes.end(), [&](const Gap& box) {
        return box.left == first.left && box.top == first.top &&
               box.right == first.right && box.bottom == first.bottom;
    })) return {first};

    // An even-odd clip would open the stroke again in the intersection
    // of two holes. Cut the union into nonoverlapping rectangles first.
    // Divide the plane into strips of the input width. A box meets at
    // most two strips and touches one side of each. Within a strip, all
    // active coverage is just a left prefix and a right suffix.
    const auto width = boxes.front().right - boxes.front().left;
    std::vector<Event> events;
    events.reserve(boxes.size() * 4);
    for (const auto& box : boxes) {
        if (width <= 0 || box.right - box.left != width || box.top >= box.bottom)
            throw std::logic_error("invalid bridge gap");
        const auto strip = box.left - box.left % width;
        const auto add = [&](Coordinate start, Coordinate endpoint, bool from_left) {
            events.push_back({start, box.top, endpoint, from_left, true});
            events.push_back({start, box.bottom, endpoint, from_left, false});
        };
        add(strip, box.left, false);
        if (box.right > strip + width) add(strip + width, box.right, true);
    }
    std::sort(events.begin(), events.end(), [](const Event& a, const Event& b) {
        return std::tie(a.strip, a.y) < std::tie(b.strip, b.y);
    });

    std::vector<Gap> result;
    std::multiset<Coordinate> left, right;
    Coordinate strip = events.front().strip, top = events.front().y;
    for (const auto& event : events) {
        if (event.strip != strip) {
            if (!left.empty() || !right.empty()) throw std::logic_error("unfinished bridge gap");
            strip = event.strip;
            top = event.y;
        }
        if (event.y != top) {
            const auto a = left.empty() ? strip : *left.rbegin();
            const auto b = right.empty() ? strip + width : *right.begin();
            if (a >= b) {
                result.push_back({strip, top, strip + width, event.y});
            } else {
                if (a > strip) result.push_back({strip, top, a, event.y});
                if (b < strip + width) result.push_back({b, top, strip + width, event.y});
            }
            top = event.y;
        }
        auto& active = event.from_left ? left : right;
        if (event.enter) active.insert(event.endpoint);
        else active.erase(active.find(event.endpoint));
    }
    return result;
}

}  // namespace rankline
