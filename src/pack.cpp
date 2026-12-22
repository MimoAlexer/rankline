#include "pack.hpp"

#include <algorithm>
#include <cstdint>
#include <limits>
#include <set>
#include <stdexcept>
#include <tuple>
#include <utility>

namespace rankline {

std::vector<Graph> pack_graphs(Graph graph) {
    const auto n = graph.nodes.size();
    if (!n || n > maximum_tiles || graph.edges.size() != graph.edge_labels.size())
        throw std::runtime_error("invalid graph for component packing");
    std::vector<std::vector<int>> neighbors(n);
    for (auto [u, v] : graph.edges) {
        if (u < 0 || v < 0 || u >= int(n) || v >= int(n))
            throw std::runtime_error("invalid packed edge endpoint");
        neighbors[u].push_back(v);
        neighbors[v].push_back(u);
    }
    std::vector<int> group(n, -1), queue;
    int count = 0;
    for (int first = 0; first < int(n); ++first) {
        if (group[first] >= 0) continue;
        group[first] = count;
        queue.assign(1, first);
        for (std::size_t i = 0; i < queue.size(); ++i) {
            for (int v : neighbors[queue[i]]) {
                if (group[v] >= 0) continue;
                group[v] = count;
                queue.push_back(v);
            }
        }
        ++count;
    }

    // BFS labels components by first occurrence. A separate stable pass
    // determines local indices even when traversal order is different.
    std::vector<Graph> tiles(count);
    std::vector<int> local(n);
    for (std::size_t i = 0; i < n; ++i) {
        auto& tile = tiles[group[i]];
        tile.direction = graph.direction;
        local[i] = static_cast<int>(tile.nodes.size());
        tile.nodes.push_back(std::move(graph.nodes[i]));
    }
    for (std::size_t i = 0; i < graph.edges.size(); ++i) {
        const auto [u, v] = graph.edges[i];
        auto& tile = tiles[group[u]];
        tile.edges.emplace_back(local[u], local[v]);
        tile.edge_labels.push_back(std::move(graph.edge_labels[i]));
    }
    return tiles;
}

Packed pack_scenes(const std::vector<Viewport>& sizes, int columns, int header, int min_width,
                   const std::optional<Viewport>& fit) {
    using Wide = std::int64_t;
    const auto target = fit.value_or(Viewport{4, 3});
    if (sizes.empty() || sizes.size() > maximum_tiles || columns < 0 || columns > maximum_tiles
        || header < 0 || min_width < 0 || target.width <= 0 || target.height <= 0)
        throw std::runtime_error("invalid component grid dimensions");

    // Prefix sums give any row width in constant time. The tallest tile of
    // the row is the maximum of two (possibly overlapping) power-of-two
    // ranges. Across all column counts only O(n log n) rows are queried.
    const int n = static_cast<int>(sizes.size());
    std::vector<Wide> prefix(n + 1);
    std::vector<int> level(n + 1);
    for (int i = 2; i <= n; ++i) level[i] = level[i / 2] + 1;
    std::vector<std::vector<int>> height(level[n] + 1, std::vector<int>(n));
    for (int i = 0; i < n; ++i) {
        if (sizes[i].width <= 0 || sizes[i].height <= 0)
            throw std::runtime_error("invalid component tile dimensions");
        prefix[i + 1] = prefix[i] + sizes[i].width;
        height[0][i] = sizes[i].height;
    }
    for (int k = 1; k <= level[n]; ++k) {
        const int half = 1 << (k - 1);
        for (int i = 0; i + 2 * half <= n; ++i)
            height[k][i] = std::max(height[k - 1][i], height[k - 1][i + half]);
    }
    const auto row = [&](int begin, int end) {
        const int len = end - begin, k = level[len];
        const auto width = prefix[end] - prefix[begin] + (len - 1) * tile_gap;
        return std::make_pair(width, std::max(height[k][begin], height[k][end - (1 << k)]));
    };
    Packed best{};
    std::tuple<Wide, Wide, int> score;
    const int fixed = std::min(n, columns);
    for (int c = fixed ? fixed : 1; c <= (fixed ? fixed : n); ++c) {
        Wide w = min_width, h = Wide(header) + tile_gap;
        for (int i = 0; i < n; i += c) {
            const auto [width, tallest] = row(i, std::min(n, i + c));
            w = std::max(w, width + 2 * tile_gap);
            h += Wide(tallest) + tile_gap;
        }
        if (w > std::numeric_limits<int>::max() || h > std::numeric_limits<int>::max()) continue;
        // Minimize inverse scale times the constant page area. All products
        // fit signed 64 bits because canvas and viewport dimensions fit int.
        const auto candidate = std::make_tuple(std::max(w * target.height, h * target.width), w * h, c);
        if (!best.columns || candidate < score) {
            best = {int(w), int(h), c, {}, {}};
            score = candidate;
        }
    }
    if (!best.columns) throw std::runtime_error("packed canvas exceeds the supported dimensions");

    best.offsets.reserve(n);
    int y = header + tile_gap;
    for (int i = 0; i < n; i += best.columns) {
        const int end = std::min(n, i + best.columns);
        const auto [width, tallest] = row(i, end);
        int x = (best.width - int(width)) / 2;
        for (int j = i; j < end; ++j) {
            best.offsets.push_back({x, y + (tallest - sizes[j].height) / 2});
            x += sizes[j].width + tile_gap;
        }
        y += tallest + tile_gap;
    }
    return best;
}

Packed flow_scenes(const std::vector<Viewport>& sizes, int header, int min_width,
                   const std::optional<Viewport>& fit) {
    using Wide = std::int64_t;
    constexpr Wide limit = std::numeric_limits<int>::max();
    const auto target = fit.value_or(Viewport{4, 3});
    if (sizes.empty() || sizes.size() > maximum_tiles || header < 0 || min_width < 0
        || target.width <= 0 || target.height <= 0)
        throw std::runtime_error("invalid component flow dimensions");

    // Bound each axis by the widest single row or tallest single column.
    Wide min_w = min_width, max_w = tile_gap;
    Wide min_h = 0, max_h = Wide(header) + tile_gap;
    for (auto size : sizes) {
        if (size.width <= 0 || size.height <= 0)
            throw std::runtime_error("invalid component tile dimensions");
        min_w = std::max(min_w, Wide(size.width) + 2 * tile_gap);
        min_h = std::max(min_h, Wide(size.height) + header + 2 * tile_gap);
        max_w += Wide(size.width) + tile_gap;
        max_h += Wide(size.height) + tile_gap;
    }
    max_w = std::min(limit, std::max(max_w, Wide(min_width)));
    max_h = std::min(limit, max_h);
    if (min_w > max_w || min_h > max_h)
        throw std::runtime_error("packed canvas exceeds the supported dimensions");

    // For a given width, height[i] is the least height for the first i
    // tiles. For every start j that fits the last row ending at i, add
    // max(sizes[j..i].height) to height[j] and one gap. Prefix optima
    // cannot decrease. Thus only the earliest j in each interval with
    // the same maximum can win, also resolving ties toward longer rows.
    struct Group { int start, tallest; };
    const int n = static_cast<int>(sizes.size());
    std::vector<Group> groups(n);
    std::vector<Wide> height(n + 1);
    std::vector<int> previous(n + 1);
    height[0] = Wide(header) + tile_gap;
    const auto solve = [&](Wide width) {
        using Choice = std::pair<Wide, int>;
        const auto key = [&](Group g) { return Choice{height[g.start] + g.tallest, g.start}; };
        std::set<Choice> choices;
        // groups[front..end) is a deque ordered by decreasing row height.
        // Each iteration adds one group and removes a prefix or suffix.
        int left = 0, front = 0, end = 0;
        Wide used = tile_gap;
        for (int i = 0; i < n; ++i) {
            used += Wide(sizes[i].width) + tile_gap;
            while (used > width) used -= Wide(sizes[left++].width) + tile_gap;

            int start = i;
            while (front < end && groups[end - 1].tallest <= sizes[i].height) {
                start = groups[--end].start;
                choices.erase(key(groups[end]));
            }
            groups[end++] = {start, sizes[i].height};
            choices.insert(key(groups[end - 1]));
            while (front + 1 < end && groups[front + 1].start <= left)
                choices.erase(key(groups[front++]));
            if (groups[front].start < left) {
                choices.erase(key(groups[front]));
                groups[front].start = left;
                choices.insert(key(groups[front]));
            }
            const auto [best, j] = *choices.begin();
            height[i + 1] = best + tile_gap;
            previous[i + 1] = j;
        }
        return height[n];
    };

    // A score S permits width floor(S / page_height) and height
    // floor(S / page_width). Feasibility is monotone. Integer search
    // makes even ties at the largest supported dimensions reproducible.
    const auto fits = [&](Wide score) {
        return solve(std::min(max_w, score / target.height)) <= std::min(max_h, score / target.width);
    };
    Wide low = std::max(min_w * target.height, min_h * target.width);
    Wide high = std::max(max_w * target.height, max_h * target.width);
    while (low < high) {
        const Wide mid = low + (high - low) / 2;
        if (fits(mid)) high = mid;
        else low = mid + 1;
    }
    if (!fits(low)) throw std::runtime_error("packed canvas exceeds the supported dimensions");

    Packed result{min_width, static_cast<int>(height[n]), 0, {}, {}};
    for (int end = n; end; end = previous[end]) {
        const int length = end - previous[end];
        result.row_lengths.push_back(length);
        result.columns = std::max(result.columns, length);
        Wide width = tile_gap;
        for (int i = previous[end]; i < end; ++i) width += Wide(sizes[i].width) + tile_gap;
        result.width = std::max(result.width, static_cast<int>(width));
    }
    std::reverse(result.row_lengths.begin(), result.row_lengths.end());
    result.offsets.reserve(n);
    int first = 0, y = header + tile_gap;
    for (int length : result.row_lengths) {
        int tallest = 0, row_width = -tile_gap;
        for (int i = first; i < first + length; ++i) {
            tallest = std::max(tallest, sizes[i].height);
            row_width += sizes[i].width + tile_gap;
        }
        int x = (result.width - row_width) / 2;
        for (int i = first; i < first + length; ++i) {
            result.offsets.push_back({x, y + (tallest - sizes[i].height) / 2});
            x += sizes[i].width + tile_gap;
        }
        first += length;
        y += tallest + tile_gap;
    }
    return result;
}

}  // namespace rankline
