#pragma once

#include "crossing.hpp"
#include "geometry.hpp"

namespace rankline {

// In the layout axes the cubic controls are (x0, y0), (x0, mid),
// (x1, mid), (x1, y1). The y coordinates agree across one corridor.
struct Curve {
    int x0, x1, y0, mid, y1;
};

struct Corridor {
    Curve first;
    std::optional<Curve> second;  // Present when passing a caption band.
};

struct CrossingPoint {
    std::int64_t x, y;  // Thousandths of a logical unit.
};

Corridor corridor(const Scene& scene, const std::vector<int>& path, const Route& route,
                  std::size_t step);
CrossingPoint intersect(Curve first, Curve second);
struct CrossingContact {
    CrossingPoint point;
    // Range of screen x (horizontal diagram) or y (vertical diagram)
    // occupied by the intersecting cubics, in whole logical units.
    int begin, end;
};

CrossingContact crossing_contact(const Layout& layout, const Scene& scene, CrossingPair pair);

inline CrossingPoint crossing_point(const Layout& layout, const Scene& scene, CrossingPair pair) {
    return crossing_contact(layout, scene, pair).point;
}

}  // namespace rankline
