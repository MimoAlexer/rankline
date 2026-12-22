#pragma once

#include "geometry.hpp"

namespace rankline {

inline constexpr int tile_gap = 24;
inline constexpr int maximum_tiles = 10000;
inline constexpr int flow_columns = -1;

struct Packed {
    int width, height, columns;
    std::vector<Point> offsets;
    std::vector<int> row_lengths;  // Empty for a fixed-column grid.

    std::size_t rows() const {
        return row_lengths.empty() ? (offsets.size() + columns - 1) / columns : row_lengths.size();
    }
};

// Each component follows canonical node and edge order. The overall
// drawing retains the graph's title, leaving individual titles empty.
std::vector<Graph> pack_graphs(Graph graph);

// Zero columns selects the best uniform scale, then area and column count.
Packed pack_scenes(const std::vector<Viewport>& sizes, int columns, int header, int min_width,
                   const std::optional<Viewport>& fit);

// Variable row lengths, preserving component order. Maximize uniform
// scale, then prefer shorter canvases and longer rows from the end.
Packed flow_scenes(const std::vector<Viewport>& sizes, int header, int min_width,
                   const std::optional<Viewport>& fit);

inline Packed arrange_sheet(const std::vector<Viewport>& sizes, int columns, int header,
                            int min_width, const std::optional<Viewport>& fit) {
    if (columns == flow_columns) return flow_scenes(sizes, header, min_width, fit);
    return pack_scenes(sizes, columns, header, min_width, fit);
}

}  // namespace rankline
