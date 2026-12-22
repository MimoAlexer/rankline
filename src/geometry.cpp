#include "geometry.hpp"
#include "aspect.hpp"
#include "text.hpp"

#include <algorithm>
#include <array>
#include <cstdlib>
#include <functional>
#include <numeric>
#include <queue>
#include <stdexcept>
#include <tuple>

namespace rankline {

const char* name(Spacing spacing) {
    if (spacing == Spacing::compact) return "compact";
    if (spacing == Spacing::roomy) return "roomy";
    return "normal";
}

namespace {

using Rows = std::vector<std::vector<int>>;
using std::vector;


constexpr int left = 74;
constexpr int right = 36;
constexpr int lane_step = 16;
constexpr int curve_height = 32;

struct Distances {
    int blocks, members, channels, mixed, layers;
};

Distances distances(Spacing spacing) {
    // Enclosures extend 12 units into neighboring gaps. Compact mode still
    // leaves six units between panels, seven before a routing channel.
    if (spacing == Spacing::compact) return {30, 20, 12, 19, 36};
    if (spacing == Spacing::roomy) return {68, 40, 22, 36, 96};
    return {44, 26, 15, 25, 62};
}

int gap(int a, int b, const Layout& result, const Distances& gaps) {
    const int n = static_cast<int>(result.component_of.size());
    if (a >= n && b >= n) return gaps.channels;
    if (a >= n || b >= n) return gaps.mixed;
    return result.component_of[a] == result.component_of[b] ? gaps.members : gaps.blocks;
}

struct Pool {
    int first;
    std::int64_t sum, count;
};

// A packed coordinate plus a nondecreasing slack value preserves order and
// every minimum gap. Project a row's preferred offsets onto those constraints
// by merging neighboring averages when they appear in decreasing order.
void constrain(vector<int>& offsets, int slack) {
    vector<Pool> pools;
    pools.reserve(offsets.size());
    for (int i = 0; i < static_cast<int>(offsets.size()); ++i) {
        pools.push_back({i, offsets[i], 1});
        while (pools.size() > 1) {
            const auto b = pools.back();
            auto& a = pools[pools.size() - 2];
            if (a.sum * b.count <= b.sum * a.count) break;
            a.sum += b.sum;
            a.count += b.count;
            pools.pop_back();
        }
    }
    int end = static_cast<int>(offsets.size());
    for (auto p = pools.rbegin(); p != pools.rend(); ++p) {
        int value = static_cast<int>((p->sum + p->count / 2) / p->count);
        while (end > p->first) offsets[--end] = std::clamp(value, 0, slack);
    }
}

void align(const Rows& neighbors, const vector<int>& packed, const vector<int>& row,
           int slack, vector<Box>& boxes) {
    if (!slack) return;
    vector<int> offsets;
    offsets.reserve(row.size());
    for (int v : row) {
        std::int64_t target = 0;
        for (int adj : neighbors[v]) target += boxes[adj].x;
        if (neighbors[v].empty()) target = boxes[v].x;
        else target /= static_cast<int>(neighbors[v].size());
        offsets.push_back(static_cast<int>(target) - packed[v]);
    }
    constrain(offsets, slack);
    for (std::size_t i = 0; i < row.size(); ++i) {
        const int v = row[i];
        boxes[v].x = packed[v] + offsets[i];
    }
}

// A feedback label has one clear interval between consecutive member boxes.
// Store its minimum separation and left inset until final box positions exist.
struct Gap {
    int before, distance, edge, inset;
};
using Gaps = vector<vector<Gap>>;

int slot_width(const Caption& label, int step) {
    return label.segment == step ? label.rect.width + 16 : 4;
}

// Contact positions are planned relative to box centers before arranging
// the rows. Endpoints on a given physical side must be distinct even when
// a self-loop, internal feedback and an external fan all touch that side.
struct Ports {
    vector<Edge> middle;   // Interlayer edges, ordered by adjacent position.
    vector<Edge> low, high; // Internal arcs, ordered by distance to endpoint.
    int loop = -1;

    int sides() const { return static_cast<int>(std::max(low.size(), high.size())); }

    int loop_radius(int step, const Scene& scene) const {
        int label = loop < 0 ? 0 : scene.captions[loop].rect.width;
        return std::max({11, (step + 1) / 2, label ? (label + 31) / 2 : 0});
    }

    // On a busy side a symmetric loop would cut through every interlayer
    // stem. Put it beyond the less crowded end of the incident edges.
    bool shifted() const { return loop >= 0 && !middle.empty(); }

    int loop_span(int step, const Scene& scene) const {
        return 2 * loop_radius(step, scene);
    }

    int loop_space(bool lower, int step, const Scene& scene) const {
        return shifted() && lower == (low.size() <= high.size()) ? loop_span(step, scene) + step : 0;
    }

    int outer_space(int step, const Scene& scene) const {
        int lower = static_cast<int>(low.size()) * step + loop_space(true, step, scene);
        int upper = static_cast<int>(high.size()) * step + loop_space(false, step, scene);
        return std::max(lower, upper);
    }

    int minimum_half(int step, const Scene& scene) const {
        int inner = middle.empty() ? 0 : ((static_cast<int>(middle.size()) - 1) * step + 1) / 2;
        if (loop >= 0 && !shifted()) inner = loop_radius(step, scene);
        if (loop < 0 && middle.empty() && sides()) inner = (step + 1) / 2 - step;
        return inner + outer_space(step, scene) + 8;
    }
};

void place_ports(Scene& s, const Graph& graph, int v, Ports& ports, int step) {
    const int width = s.boxes[v].width;
    const int limit = width / 2 - 8;
    const auto attach = [&](int e, int offset) {
        auto& route = s.routes[e];
        (graph.edges[e].first == v ? route.start : route.end) = offset;
    };

    // Preserve the usual center spread on a roomy node. If that would crowd
    // any neighboring contacts, fall back to a regular minimum-spacing grid.
    auto& center = ports.middle;
    std::sort(center.begin(), center.end());
    const int count = static_cast<int>(center.size());
    const int max_radius = limit - ports.outer_space(step, s);
    const auto usual = [&](int i) {
        return static_cast<int>((2LL * i + 1 - count) * width / (5 * count));
    };
    bool regular = count && std::abs(usual(0)) > max_radius;
    for (int i = 1; i < count && !regular; ++i)
        regular = usual(i) - usual(i - 1) < step;
    int radius = 0;
    for (int i = 0; i < count; ++i) {
        int offset = regular ? i * step - (count - 1) * step / 2 : usual(i);
        attach(center[i].second, offset);
        radius = std::max(radius, std::abs(offset));
    }

    if (ports.shifted()) {
        auto& loop = s.routes[ports.loop];
        const int span = ports.loop_span(step, s);
        loop.start = ports.low.size() <= ports.high.size() ? -limit : limit - span;
        loop.end = loop.start + span;
    } else if (ports.loop >= 0) {
        const int lower = ports.loop_radius(step, s);
        radius = std::clamp(width / 4, lower, limit - ports.sides() * step);
        auto& loop = s.routes[ports.loop];
        loop.start = -radius;
        loop.end = radius;
    }
    const int first = (count || ports.loop >= 0) ? radius + step : (step + 1) / 2;
    const auto spread = [&](vector<Edge>& side, int sign) {
        if (side.empty()) return;
        std::sort(side.rbegin(), side.rend());
        int span = (static_cast<int>(side.size()) - 1) * step;
        const int upper = limit - ports.loop_space(sign < 0, step, s) - span;
        int offset = std::clamp(width / 3 - span / 2, first, upper);
        for (auto item : side) {
            attach(item.second, sign * offset);
            offset += step;
        }
    };
    spread(ports.low, -1);
    spread(ports.high, 1);
}

void plan_ports(Scene& s, const Graph& graph, const Layout& layout, int step) {
    vector<std::array<Ports, 2>> nodes(graph.nodes.size());
    s.routes.resize(graph.edges.size());
    for (int e = 0; e < static_cast<int>(graph.edges.size()); ++e) {
        auto [a, b] = graph.edges[e];
        const auto& u = s.boxes[a];
        const auto& v = s.boxes[b];
        if (u.layer != v.layer) {
            const auto& path = layout.paths[e];
            nodes[a][1].middle.emplace_back(s.boxes[path[1]].order, e);
            nodes[b][0].middle.emplace_back(s.boxes[path[path.size() - 2]].order, e);
        } else if (a != b) {
            const bool above = u.order < v.order;
            s.routes[e].above = above;
            const int distance = std::abs(u.order - v.order);
            (above ? nodes[a][0].high : nodes[a][1].low).emplace_back(distance, e);
            (above ? nodes[b][0].low : nodes[b][1].high).emplace_back(distance, e);
        }
    }
    for (int e = 0; e < static_cast<int>(graph.edges.size()); ++e) {
        auto [a, b] = graph.edges[e];
        if (a != b) continue;
        const bool above = nodes[a][0].middle.size() <= nodes[a][1].middle.size();
        s.routes[e].above = above;
        nodes[a][above ? 0 : 1].loop = e;
    }
    for (int v = 0; v < static_cast<int>(nodes.size()); ++v) {
        auto& width = s.boxes[v].width;
        for (const auto& side : nodes[v]) width = std::max(width, 2 * side.minimum_half(step, s));
        for (auto& side : nodes[v]) place_ports(s, graph, v, side, step);
    }
}

struct Extent {
    int low, high;

    void include(int x) {
        low = std::min(low, x);
        high = std::max(high, x);
    }
};

// Stems from all lanes on a side, including interlayer edges and both ends
// of a loop. Empty intervals permit the full width of an unused box side.
vector<std::array<Extent, 2>> contact_extents(const Scene& s, const Graph& graph) {
    vector<std::array<Extent, 2>> result(graph.nodes.size());
    for (std::size_t v = 0; v < result.size(); ++v) {
        const int half = s.boxes[v].width / 2;
        for (auto& range : result[v]) range = {half, -half};
    }
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        const auto [a, b] = graph.edges[e];
        const auto& r = s.routes[e];
        const bool internal = s.boxes[a].layer == s.boxes[b].layer;
        const int side = r.above ? 0 : 1;
        result[a][internal ? side : 1].include(r.start);
        result[b][internal ? side : 0].include(r.end);
    }
    return result;
}

// A labeled interlayer edge owns one slot near the middle of its route.
// Unlabeled edges crossing the same boundary need room to pass the text.
Gaps measure_labels(Scene& s, const Graph& graph, const Layout& layout, const Placement& options,
                    int* next_width) {
    Gaps gaps(graph.nodes.size());
    s.captions.resize(graph.edges.size());
    s.label_depth.resize(layout.layers.size());
    bool labeled = false;
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        if (graph.edge_labels[e].empty()) continue;
        labeled = true;
        auto [a, b] = graph.edges[e];
        auto& tag = s.captions[e];
        int cols = wrap(graph.edge_labels[e], options.wrap_columns ? options.wrap_columns : 26, tag.lines, next_width);
        tag.rect.width = std::max(36, cols * 8 + 18);
        tag.rect.height = 16 * static_cast<int>(tag.lines.size()) + 10;
        if (s.horizontal()) std::swap(tag.rect.width, tag.rect.height);
        if (a == b) {
            auto& width = s.boxes[a].width;
            width = std::max(width, 2 * (tag.rect.width + 30));
        } else if (layout.component_of[a] != layout.component_of[b]) {
            tag.segment = (static_cast<int>(layout.paths[e].size()) - 2) / 2;
            int& length = s.label_depth[s.boxes[a].layer + tag.segment];
            length = std::max(length, tag.rect.height);
        }
    }
    plan_ports(s, graph, layout, options.port_gap);
    if (!labeled) return gaps;
    const auto contacts = contact_extents(s, graph);
    vector<int> needed(layout.layers.size());
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        auto [a, b] = graph.edges[e];
        const auto& tag = s.captions[e];
        if (layout.component_of[a] == layout.component_of[b]) {
            if (a == b || tag.lines.empty()) continue;
            // Choose the central gap along this arc. All SCC members are
            // consecutive and have fixed order. Keep 15 units clear of each
            // stem for its 10-unit turn, stroke and a little white space.
            const auto& u = s.boxes[a];
            const auto& v = s.boxes[b];
            const auto& row = layout.layers[u.layer];
            const int mid = (u.order + v.order - 1) / 2;
            const int before = row[mid], after = row[mid + 1];
            const int side = s.routes[e].above ? 0 : 1;
            const int inset = contacts[before][side].high + 15;
            const int limit = contacts[after][side].low - 15;
            const int space = inset + tag.rect.width - limit;
            gaps[after].push_back({before, space, static_cast<int>(e), inset});
            continue;
        }
        const int r = s.boxes[a].layer;
        for (int step = 0; step < static_cast<int>(layout.paths[e].size()) - 1; ++step) {
            if (s.label_depth[r + step]) needed[r + step] += slot_width(tag, step);
        }
    }
    s.width = std::max(s.width, left + right + *std::max_element(needed.begin(), needed.end()));
    return gaps;
}

void arrange(Scene& s, const Layout& result, const Gaps& gaps, bool measuring) {
    const auto spaces = distances(s.spacing);
    vector<int> packed(s.boxes.size()), widths;
    int span = s.width - left - right;
    for (const auto& row : result.layers) {
        int x = left;
        int prev = -1;
        for (int v : row) {
            if (prev >= 0) x += gap(prev, v, result, spaces);
            packed[v] = x + s.boxes[v].width / 2;
            if (v < static_cast<int>(gaps.size())) {
                for (const auto& slot : gaps[v]) {
                    packed[v] = std::max(packed[v], packed[slot.before] + slot.distance);
                }
            }
            x = packed[v] + s.boxes[v].width / 2;
            prev = v;
        }
        widths.push_back(x - left);
        span = std::max(span, widths.back());
    }
    s.width = left + span + right;
    // Lane heights depend on block order and label extents alone. A size
    // probe can omit neighbor lists and all coordinate refinement.
    if (measuring) return;
    Rows neighbors(s.boxes.size());
    for (const auto& path : result.paths) {
        if (result.component_of[path.front()] == result.component_of[path.back()]) continue;
        for (std::size_t j = 1; j < path.size(); ++j) {
            neighbors[path[j - 1]].push_back(path[j]);
            neighbors[path[j]].push_back(path[j - 1]);
        }
    }
    const int size = static_cast<int>(result.layers.size());
    for (int r = 0; r < size; ++r) {
        const auto& row = result.layers[r];
        for (int i = 0; i < static_cast<int>(row.size()); ++i) {
            auto& b = s.boxes[row[i]];
            b.x = packed[row[i]] + (span - widths[r]) / 2;
        }
    }
    for (int pass = 0; pass < 6; ++pass) {
        for (int j = 0; j < size; ++j) {
            const int r = pass % 2 == 0 ? j : size - 1 - j;
            align(neighbors, packed, result.layers[r], span - widths[r], s.boxes);
        }
    }
    // The isotonic alignment only enlarges gaps in the packed order.
    // Keep a centered caption whenever it is inside its clear interval.
    for (std::size_t after = 0; after < gaps.size(); ++after) {
        for (const auto& slot : gaps[after]) {
            const auto& path = result.paths[slot.edge];
            const auto& route = s.routes[slot.edge];
            auto& rect = s.captions[slot.edge].rect;
            const int a = s.boxes[path.front()].x + route.start;
            const int b = s.boxes[path.back()].x + route.end;
            const int lo = s.boxes[slot.before].x + slot.inset;
            const int hi = s.boxes[after].x - slot.distance + slot.inset;
            rect.left = std::clamp((a + b - rect.width) / 2, lo, hi);
        }
    }
}

struct Lanes {
    int above = 0, below = 0;
};

using Interval = std::tuple<int, int, int>; // left, right, edge

// Assign overlapping spans to distinct lanes. Intervals are closed so two
// internal edges touching a node have distinct horizontal runs.
int assign(vector<Interval>& arcs, Scene& s) {
    if (arcs.empty()) return 0;
    std::sort(arcs.begin(), arcs.end());
    std::priority_queue<Edge, vector<Edge>, std::greater<Edge>> busy;
    std::priority_queue<int, vector<int>, std::greater<int>> free;
    int total = 0;
    for (auto [lo, hi, edge] : arcs) {
        while (!busy.empty() && busy.top().first < lo) {
            free.push(busy.top().second);
            busy.pop();
        }
        if (free.empty()) free.push(total++);
        auto& route = s.routes[edge];
        route.lane = free.top();
        free.pop();
        busy.emplace(hi, route.lane);
    }
    vector<int> half(total), centers(total);
    for (const auto& arc : arcs) {
        const auto e = std::get<2>(arc);
        const int lane = s.routes[e].lane;
        half[lane] = std::max(half[lane], s.captions[e].rect.height / 2);
    }
    centers[0] = curve_height + half[0];
    for (int i = 1; i < total; ++i) {
        centers[i] = centers[i - 1] + lane_step + half[i - 1] + half[i];
    }
    for (const auto& arc : arcs) {
        auto& route = s.routes[std::get<2>(arc)];
        route.lane = centers[route.lane];
    }
    return centers.back() + half.back() + 14;
}

vector<Lanes> route_edges(Scene& s, const Graph& g, const Layout& result) {
    vector<vector<Interval>> top(result.components.size()), bottom(result.components.size());
    for (std::size_t e = 0; e < g.edges.size(); ++e) {
        const auto [a, b] = g.edges[e];
        const auto& u = s.boxes[a];
        const auto& v = s.boxes[b];
        auto& route = s.routes[e];
        route.start += u.x;
        route.end += v.x;
        if (u.layer == v.layer) {
            auto& arcs = (route.above ? top : bottom)[result.component_of[a]];
            arcs.emplace_back(std::min(u.order, v.order), std::max(u.order, v.order), static_cast<int>(e));
        }
    }
    vector<Lanes> lanes;
    for (std::size_t i = 0; i < result.components.size(); ++i) {
        lanes.push_back({assign(top[i], s), assign(bottom[i], s)});
    }
    return lanes;
}

int padding(int extent) { return extent ? extent : 12; }

void vertical(Scene& s, const Layout& result, const vector<Lanes>& lanes) {
    const int space = distances(s.spacing).layers;
    int y = (s.horizontal() ? 0 : s.header) + 32;
    for (const auto& row : result.layers) {
        int length = 52, above = 0, below = 0;
        for (int v : row) {
            if (v >= static_cast<int>(result.component_of.size())) continue;
            const auto& count = lanes[result.component_of[v]];
            above = std::max(above, count.above);
            below = std::max(below, count.below);
            length = std::max(length, s.boxes[v].length);
        }
        const int top = y + padding(above);
        const int bottom = top + length;
        s.bands.push_back({top, bottom, y, bottom + padding(below)});
        int label = s.label_depth[s.bands.size() - 1];
        y = s.bands.back().exit + space + (label ? 20 + label : 0);
    }
    s.height = s.bands.back().exit + 32;
    for (std::size_t i = 0; i < result.components.size(); ++i) {
        const auto& count = lanes[i];
        if (!count.above && !count.below) continue;
        const auto& comp = result.components[i];
        const auto& a = s.boxes[comp.front()];
        const auto& b = s.boxes[comp.back()];
        const auto& band = s.bands[a.layer];
        const int x = a.x - a.width / 2 - 12;
        const int top = band.top - padding(count.above);
        const Rectangle panel{x, top, b.x + b.width / 2 + 12 - x, band.bottom + padding(count.below) - top};
        s.enclosures.push_back({static_cast<int>(i), panel});
    }
}

// A very wide cubic can brush a neighboring label or enclosure even when
// its centerline clears the box. Combined half-strokes are at most 2.75.
// There are >= 7 units of lateral clearance at a stem. For t <= 1/n the
// lateral change is <= 3 * span / n^2. Beyond that point both axial controls
// are >= n+1 from the endpoint, giving >= 3(1 - 1/n^2) axial clearance
// at t=1/n (n >= 13). Otherwise extend every stem on this boundary by four
// units. Matching controls across all routes preserve the crossing count.
void guard_curve(Scene& s, std::size_t r, int span) {
    auto& band = s.bands[r];
    if (band.curve_inset) return;
    int run = s.bands[r + 1].entry - band.exit;
    if (s.label_depth[r]) run = (run - s.label_depth[r]) / 2;
    const int n = run / 2 - 1;
    if (std::int64_t(3) * span > 4 * n * n) band.curve_inset = 4;
}

// Sort slots by the midpoint of the original segment, then constrain their
// spacing. Edges whose endpoints do not invert cannot acquire a crossing.
// Each inverted pair crosses once, on one side of the label band.
void place_labels(Scene& s, const Layout& layout) {
    struct Slot {
        int start, end, edge, step, packed = 0;
    };
    vector<vector<Slot>> rows(s.bands.size());
    for (int e = 0; e < static_cast<int>(s.routes.size()); ++e) {
        auto& route = s.routes[e];
        const auto& path = layout.paths[e];
        const int rank = s.boxes[path.front()].layer;
        auto& tag = s.captions[e];
        if (route.lane >= 0) {
            if (tag.lines.empty()) continue;
            const auto& band = s.bands[rank];
            const int mid = route.above ? band.top - route.lane : band.bottom + route.lane;
            tag.rect.top = mid - tag.rect.height / 2;
            // Self-loop ports already enclose a private span. Other feedback
            // labels were placed between the nearest stems during arrangement.
            if (path.front() == path.back()) tag.rect.left = (route.start + route.end - tag.rect.width) / 2;
            continue;
        }
        const int steps = static_cast<int>(path.size()) - 1;
        for (int j = 0; j < steps; ++j) {
            const int a = j == 0 ? route.start : s.boxes[path[j]].x;
            const int b = j == steps - 1 ? route.end : s.boxes[path[j + 1]].x;
            if (!s.label_depth[rank + j]) {
                guard_curve(s, rank + j, std::abs(a - b));
                continue;
            }
            if (route.via.empty()) route.via.assign(steps, -1);
            rows[rank + j].push_back({a, b, e, j});
        }
    }
    for (std::size_t r = 0; r < rows.size(); ++r) {
        auto& slots = rows[r];
        if (slots.empty()) continue;
        const auto key = [](const Slot& s) {
            return std::make_tuple(s.start + s.end, s.start, s.end, s.edge);
        };
        std::sort(slots.begin(), slots.end(), [&](const Slot& a, const Slot& b) {
            return key(a) < key(b);
        });
        int cursor = left;
        vector<int> offsets;
        for (auto& slot : slots) {
            const int width = slot_width(s.captions[slot.edge], slot.step);
            slot.packed = cursor + width / 2;
            offsets.push_back((slot.start + slot.end) / 2 - slot.packed);
            cursor += width;
        }
        constrain(offsets, s.width - right - cursor);
        const int mid = (s.bands[r].exit + s.bands[r + 1].entry) / 2;
        for (std::size_t j = 0; j < slots.size(); ++j) {
            const auto& slot = slots[j];
            const int x = slot.packed + offsets[j];
            guard_curve(s, r, std::max(std::abs(slot.start - x), std::abs(slot.end - x)));
            s.routes[slot.edge].via[slot.step] = x;
            auto& tag = s.captions[slot.edge];
            if (tag.segment == slot.step) {
                tag.rect.left = x - tag.rect.width / 2;
                tag.rect.top = mid - tag.rect.height / 2;
            }
        }
    }
}

}  // namespace

bool Scene::horizontal() const {
    return direction == Direction::lr || direction == Direction::rl;
}

// The ordering and routing engines use "across a rank" and "along an edge"
// coordinates. Project their results once, leaving glyphs upright in every view.
Point Scene::screen(int across, int along) const {
    if (horizontal()) {
        int x = along + depth_offset;
        return {direction == Direction::lr ? x : width - x, header + across};
    }
    return {across, direction == Direction::tb ? along : header + height - along};
}

Rectangle Scene::project(Rectangle rect) const {
    auto p = screen(rect.left, rect.top);
    auto q = screen(rect.left + rect.width, rect.top + rect.height);
    return {std::min(p.x, q.x), std::min(p.y, q.y),
            std::abs(q.x - p.x), std::abs(q.y - p.y)};
}

Rectangle Scene::bounds(int vertex) const {
    const auto& box = boxes[vertex];
    const auto& band = bands[box.layer];
    return project({box.x - box.width / 2, band.top, box.width, band.bottom - band.top});
}

std::pair<int, int> Viewport::scale(int canvas_width, int canvas_height) const {
    const bool by_width = std::int64_t(width) * canvas_height <= std::int64_t(height) * canvas_width;
    const int a = by_width ? width : height;
    const int b = by_width ? canvas_width : canvas_height;
    const int divisor = std::gcd(a, b);
    return {a / divisor, b / divisor};
}

Scene heading(std::string_view title) {
    Scene s;
    s.width = 420;
    if (!title.empty()) {
        wrap(title, 52, s.title);
        for (const auto& line : s.title) {
            // Reserve extra space for wide glyphs in the proportional heading.
            int width = 0;
            for (unsigned char c : line) {
                if ((c & 0xc0) == 0x80) continue;
                if (c >= 128 || c == 'W' || c == 'M' || c == 'm' || c == 'w' || c == '@' || c == '%') width += 28;
                else if (c == ' ' || c == 'i' || c == 'l' || c == 't') width += 12;
                else width += 21;
            }
            s.width = std::max(s.width, 74 + width);
        }
    }
    s.header = s.title.empty() ? 0 : 27 + static_cast<int>(s.title.size()) * 32;
    return s;
}

static Scene fixed_scene(const Graph& graph, const Layout& result, Direction direction,
                         const Placement& options, int* next_width) {
    Scene s = heading(graph.title);
    s.direction = direction;
    s.spacing = options.spacing;
    s.viewport = options.viewport;
    s.header += options.comparison_height;
    const int min_width = s.width;
    if (s.horizontal()) s.width = left + right + 100;
    std::size_t count = 0;
    for (const auto& row : result.layers) count += row.size();
    s.boxes.resize(count);
    for (std::size_t i = 0; i < graph.nodes.size(); ++i) {
        auto& box = s.boxes[i];
        int cols = wrap(graph.nodes[i].label, options.wrap_columns ? options.wrap_columns : 34, box.lines, next_width);
        box.width = std::max(112, 2 * ((cols * 9 + 45) / 2));
        box.length = static_cast<int>(box.lines.size()) * 20 + 32;
        if (s.horizontal()) std::swap(box.width, box.length);
    }
    for (int r = 0; r < static_cast<int>(result.layers.size()); ++r) {
        const auto& row = result.layers[r];
        for (int i = 0; i < static_cast<int>(row.size()); ++i) {
            auto& box = s.boxes[row[i]];
            box.layer = r;
            box.order = i;
        }
    }
    const auto gaps = measure_labels(s, graph, result, options, next_width);
    arrange(s, result, gaps, next_width != nullptr);
    const auto lanes = route_edges(s, graph, result);
    vertical(s, result, lanes);
    if (!next_width) place_labels(s, result);
    if (s.horizontal()) {
        std::swap(s.width, s.height);
        s.depth_offset = std::max(0, min_width - s.width) / 2;
        s.width = std::max(s.width, min_width);
        s.height += s.header;
    }
    return s;
}

Viewport measure(const Graph& graph, const Layout& result, Direction direction,
                 const Placement& options, int& next_width) {
    if (direction == Direction::automatic) throw std::invalid_argument("measure needs a fixed direction");
    const auto s = fixed_scene(graph, result, direction, options, &next_width);
    return {s.width, s.height};
}

Scene place(const Graph& graph, const Layout& result, Direction direction, const Placement& options) {
    const auto& viewport = options.viewport;
    if (direction == Direction::automatic) {
        auto tb = place(graph, result, Direction::tb, options);
        auto lr = place(graph, result, Direction::lr, options);
        if (viewport) {
            // Pick the larger rendered text size. Products of two positive
            // 32-bit dimensions fit exactly in signed 64-bit arithmetic.
            const auto [a, b] = viewport->scale(tb.width, tb.height);
            const auto [c, d] = viewport->scale(lr.width, lr.height);
            if (std::int64_t(a) * d >= std::int64_t(c) * b) return tb;
            return lr;
        }
        if (prefer_four_three(tb.width, tb.height, lr.width, lr.height)) {
            tb.alternate_size = Viewport{lr.width, lr.height};
            return tb;
        }
        lr.alternate_size = Viewport{tb.width, tb.height};
        return lr;
    }
    return fixed_scene(graph, result, direction, options, nullptr);
}

}  // namespace rankline

