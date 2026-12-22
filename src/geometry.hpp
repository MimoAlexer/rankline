#pragma once

#include "graph.hpp"

#include <optional>
#include <utility>

namespace rankline {

enum class Spacing { compact, normal, roomy };
const char* name(Spacing spacing);

struct Point {
    int x, y;
};

struct Rectangle {
    int left, top, width, height;
};

struct Box {
    // Relative to the layout axes, before projection to SVG coordinates.
    int x = 0, width = 0, length = 0;
    int layer = 0, order = 0;
    std::vector<std::string> lines;
};

struct Band {
    int top = 0, bottom = 0;
    int entry = 0, exit = 0;
    int curve_inset = 0;  // Straight clearance in the following corridor.
};

struct Caption {
    std::vector<std::string> lines;
    Rectangle rect{};             // Relative to the layout axes
    int segment = -1;             // Boundary along the route, if interlayer
};

struct Route {
    int start = 0, end = 0;       // Port x coordinates
    int lane = -1;                // Only for edges within an SCC
    bool above = false;
    std::vector<int> via;         // Optional waypoint for each captioned boundary
};

struct Viewport {
    int width, height;
    // Exact, reduced ratio for uniform scaling into the requested viewport.
    std::pair<int, int> scale(int canvas_width, int canvas_height) const;
};

struct Enclosure {
    int component;
    Rectangle rect;
};

struct WrapSearch {
    int columns = 0;  // Zero means retain the two separate defaults.
    int measured = 0;
};

struct Scene {
    std::optional<WrapSearch> wrap_search;
    std::optional<Viewport> viewport;
    // A paired automatic layout may reconsider this alternative once the
    // other panel's dimensions are known. Never retain both full scenes.
    std::optional<Viewport> alternate_size;
    Direction direction = Direction::tb;
    Spacing spacing = Spacing::normal;
    int header = 0, depth_offset = 0;
    int width = 0, height = 0;
    std::vector<Box> boxes;       // Indexed by real and virtual vertex ID
    std::vector<Band> bands;
    std::vector<Route> routes;    // Indexed by original edge index
    std::vector<Caption> captions;
    std::vector<int> label_depth; // Space reserved between this layer and the next
    std::vector<Enclosure> enclosures;
    std::vector<std::string> title;

    bool horizontal() const;
    Point screen(int across, int along) const;
    Rectangle project(Rectangle rect) const;
    Rectangle bounds(int vertex) const;
};

struct Placement {
    int port_gap = 12;
    int wrap_columns = 0;   // 0 keeps separate node and edge defaults
    std::optional<Viewport> viewport;
    int comparison_height = 0;
    Spacing spacing = Spacing::normal;
};

// Shared heading line breaks and minimum width for one drawing or a sheet.
Scene heading(std::string_view title);

// Exact extent for a fixed direction, skipping coordinates that cannot
// affect the canvas. Combine text break thresholds in next_width.
Viewport measure(const Graph& graph, const Layout& result, Direction direction,
                 const Placement& options, int& next_width);

Scene place(const Graph& graph, const Layout& result, Direction direction, const Placement& options);

}  // namespace rankline

