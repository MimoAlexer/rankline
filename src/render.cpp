#include "render.hpp"
#include "theme.hpp"
#include "section.hpp"
#include "geometry.hpp"
#include "intersections.hpp"
#include "bridges.hpp"

#include <algorithm>
#include <ostream>
#include <string_view>

namespace rankline {
namespace {

using std::ostream;
using std::string;
using std::string_view;

string xml(string_view value) {
    string result;
    for (char c : value) {
        switch (c) {
            case '&': result += "&amp;"; break;
            case '<': result += "&lt;"; break;
            case '>': result += "&gt;"; break;
            case '"': result += "&quot;"; break;
            case '\'': result += "&apos;"; break;
            default: result += c;
        }
    }
    return result;
}

void json(ostream& out, string_view value) {
    out << '"';
    for (char c : value) {
        switch (c) {
            case '\\': out << "\\\\"; break;
            case '"': out << "\\\""; break;
            case '\n': out << "\\n"; break;
            case '\t': out << "\\t"; break;
            default: out << c;
        }
    }
    out << '"';
}

void selected_indices(ostream& out, const std::vector<bool>& mask) {
    out << '[';
    bool first = true;
    for (std::size_t i = 0; i < mask.size(); ++i) {
        if (!mask[i]) continue;
        if (!first) out << ", ";
        out << i;
        first = false;
    }
    out << ']';
}

void corridor_json(ostream& out, const CorridorAnalysis& info) {
    const auto number = [&](std::int64_t value) {
        if (value < 0) out << "null";
        else out << value;
    };
    const auto finish = [&](const auto& item) {
        out << ", \"extra\": ";
        number(item.extra);
        out << ", \"selected\": " << (item.selected ? "true" : "false") << '}';
    };
    out << "{\n    \"next_detour\": ";
    number(info.next_detour);
    out << ",\n    \"nodes\": [";
    for (std::size_t i = 0; i < info.nodes.size(); ++i) {
        if (i) out << ',';
        const auto& node = info.nodes[i];
        out << "\n      {\"id\": ";
        json(out, node.id);
        out << ", \"from_start\": ";
        number(node.from_start);
        out << ", \"to_target\": ";
        number(node.to_target);
        out << ", \"previous\": ";
        number(node.previous);
        out << ", \"next\": ";
        number(node.next);
        finish(node);
    }
    out << "\n    ],\n    \"edges\": [";
    for (std::size_t i = 0; i < info.edges.size(); ++i) {
        if (i) out << ',';
        const auto& edge = info.edges[i];
        out << "\n      {\"from\": " << edge.from << ", \"to\": " << edge.to << ", \"cost\": " << edge.cost;
        finish(edge);
    }
    if (!info.edges.empty()) out << "\n    ";
    out << "]\n  }";
}

void route_json(ostream& out, const RouteDetails& route) {
    const auto& info = route.facts;
    const auto ids = [&](const std::vector<std::string>& values) {
        out << '[';
        for (std::size_t i = 0; i < values.size(); ++i) {
            if (i) out << ", ";
            json(out, values[i]);
        }
        out << ']';
    };
    const auto edges = [&](const std::vector<std::pair<std::string, std::string>>& pairs) {
        out << '[';
        for (std::size_t i = 0; i < pairs.size(); ++i) {
            if (i) out << ", ";
            out << "{\"from\": ";
            json(out, pairs[i].first);
            out << ", \"to\": ";
            json(out, pairs[i].second);
            out << '}';
        }
        out << ']';
    };
    out << "{\"query_nodes\": " << info.query_nodes << ", \"query_edges\": " << info.query_edges
        << ", \"required_nodes\": ";
    ids(info.required_nodes);
    out << ", \"required_edges\": ";
    edges(info.required_edges);
    out << ", \"branch_nodes\": ";
    ids(info.branch_nodes);
    out << ", \"visible_nodes\": ";
    selected_indices(out, route.required.nodes);
    out << ", \"visible_paths\": ";
    selected_indices(out, route.required.paths);
    const auto paths = [&](const auto& list) {
        out << "{\"count\": " << list.size() << ", \"paths\": [";
        for (std::size_t i = 0; i < list.size(); ++i) {
            if (i) out << ", ";
            ids(list[i]);
        }
        out << ']';
    };
    out << ", \"link_disjoint\": ";
    paths(route.links.paths);
    out << ", \"cut\": ";
    edges(route.links.cut);
    out << "}, \"node_disjoint\": ";
    paths(route.nodes.paths);
    out << ", \"cut_nodes\": ";
    ids(route.nodes.cut_nodes);
    out << ", \"direct_link\": " << (route.nodes.direct_link ? "true" : "false");
    out << "}}";
}

void matrix(ostream& out, const std::vector<std::vector<int>>& rows, const char* indent = "  ") {
    out << '[';
    for (std::size_t i = 0; i < rows.size(); ++i) {
        if (i) out << ',';
        out << '\n' << indent << "  [";
        for (std::size_t j = 0; j < rows[i].size(); ++j) {
            if (j) out << ',';
            out << rows[i][j];
        }
        out << ']';
    }
    if (!rows.empty()) out << '\n' << indent;
    out << ']';
}

void marker(ostream& out, string_view prefix, const char* id, const char* color) {
    out << "  <marker id=\"" << prefix << id << "\" markerUnits=\"userSpaceOnUse\" markerWidth=\"11\""
        << " markerHeight=\"10\" refX=\"10\" refY=\"5\" orient=\"auto\">"
        << "<path d=\"M0 0 L10 5 L0 10 L2 5 Z\" fill=\"" << color << "\"/></marker>\n";
}

void background(ostream& out, const Scene& s, const Palette& p, bool transparent) {
    // Paint the entire destination, including the margins around the scaled drawing.
    const auto page = s.viewport.value_or(Viewport{s.width, s.height});
    if (!transparent) {
        out << "<rect width=\"" << page.width << "\" height=\"" << page.height
            << "\" fill=\"" << p.canvas << "\"/>\n";
    }
    if (s.viewport) {
        out << "<svg width=\"" << page.width << "\" height=\"" << page.height
            << "\" viewBox=\"0 0 " << s.width << ' ' << s.height
            << "\" preserveAspectRatio=\"xMidYMid meet\">\n";
    }
    if (!s.title.empty()) {
        int y = 47;
        out << "<g font-family=\"DejaVu Sans, sans-serif\" fill=\"" << p.node.text
            << "\" font-size=\"24\" font-weight=\"bold\" xml:space=\"preserve\">\n";
        for (const auto& line : s.title) {
            out << "  <text x=\"32\" y=\"" << y << "\">" << xml(line) << "</text>\n";
            y += 32;
        }
        out << "</g>\n<path d=\"M32 " << y - 11 << " H" << s.width - 32 << "\" stroke=\"" << p.rule << "\"/>\n";
    }
    out << "<g aria-hidden=\"true\" font-size=\"12\" fill=\"" << p.guide << "\" text-anchor=\"end\">\n";
    for (std::size_t i = 0; i < s.bands.size(); ++i) {
        const auto& band = s.bands[i];
        const auto guide = s.screen(47, (band.top + band.bottom) / 2);
        out << "  <text x=\"" << guide.x << "\" y=\"" << guide.y + 4 << "\""
            << (s.horizontal() ? " text-anchor=\"middle\"" : "") << ">"
            << (i < 9 ? "0" : "") << i + 1 << "</text>\n";
    }
    out << "</g>\n";
    for (const auto& enclosure : s.enclosures) {
        auto panel = s.project(enclosure.rect);
        out << "<rect class=\"cycle\" x=\"" << panel.left << "\" y=\"" << panel.top
            << "\" width=\"" << panel.width << "\" height=\"" << panel.height
            << "\" rx=\"16\" stroke=\"" << p.panel.stroke << "\" fill=\"" << p.panel.fill << "\"/>\n";
    }
}

// Output absolute coordinates, including the reflected orientations. This
// keeps marker directions and path coordinates usable by non-browser readers.
struct Pen {
    ostream& out;
    const Scene& scene;

    void point(int a, int d) const {
        auto [x, y] = scene.screen(a, d);
        out << x << ' ' << y;
    }
    void start(int a, int d) const {
        out << 'M';
        point(a, d);
    }
    void along(int d) const {
        auto [x, y] = scene.screen(0, d);
        if (scene.horizontal()) out << " H" << x;
        else out << " V" << y;
    }
    void across(int a) const {
        auto [x, y] = scene.screen(a, 0);
        if (scene.horizontal()) out << " V" << y;
        else out << " H" << x;
    }
    void turn(int a1, int d1, int a2, int d2) const {
        out << " Q";
        point(a1, d1);
        out << ' ';
        point(a2, d2);
    }
    void curve(int a1, int a2, int mid, int end) const {
        out << " C";
        point(a1, mid);
        out << ' ';
        point(a2, mid);
        out << ' ';
        point(a2, end);
    }
};

void internal(Pen pen, const Route& r, const Band& band) {
    const int turn = r.above ? -1 : 1;
    const int side = r.start < r.end ? 1 : -1;
    const int y = r.above ? band.top : band.bottom;
    const int h = y + turn * r.lane;
    pen.start(r.start, y);
    pen.along(h - turn * 10);
    pen.turn(r.start, h, r.start + side * 10, h);
    pen.across(r.end - side * 10);
    pen.turn(r.end, h, r.end, h - turn * 10);
    pen.along(y + turn * 2);
}

// Sharing a midpoint depth and tangent axis for each interlayer corridor
// makes two cubics cross exactly when their endpoint order is inverted.
void external(ostream& out, const Scene& s, const Route& r, const std::vector<int>& path) {
    const auto& first = s.bands[s.boxes[path.front()].layer];
    Pen pen{out, s};
    pen.start(r.start, first.bottom);
    const auto draw = [&](Curve curve) {
        pen.along(curve.y0);
        pen.curve(curve.x0, curve.x1, curve.mid, curve.y1);
    };
    for (std::size_t step = 0; step + 1 < path.size(); ++step) {
        const auto segment = corridor(s, path, r, step);
        draw(segment.first);
        if (segment.second) draw(*segment.second);
    }
    pen.along(s.bands[s.boxes[path.back()].layer].top - 2);
}

// Emit the identical absolute path into SVG and optional JSON geometry.
// The command alphabet is fixed. Every coordinate is an integer.
void path_data(ostream& out, const Layout& layout, const Scene& s, std::size_t i) {
    const auto& r = s.routes[i];
    const auto& path = layout.paths[i];
    if (r.lane >= 0) internal({out, s}, r, s.bands[s.boxes[path.front()].layer]);
    else external(out, s, r, path);
}

void revision_key(ostream& out, const Scene& scene, const Palette& p, const Comparison& diff) {
    const auto count = [&](Change change) {
        const auto is = [&](const Edit& e) { return e.change() == change; };
        return std::count_if(diff.nodes.begin(), diff.nodes.end(), is)
             + std::count_if(diff.edges.begin(), diff.edges.end(), is);
    };
    const int y = scene.header - diff.header_height() + 39;
    out << "<g class=\"revision-key\" font-size=\"12\" font-weight=\"bold\">\n";
    const auto entry = [&](int slot, Change change, const char* color, const char* prefix,
                           const char* text) {
        out << "  <text x=\"" << 32 + slot * (scene.width - 64) / 3 << "\" y=\"" << y
            << "\" fill=\"" << color << "\" data-change=\"" << name(change) << "\">"
            << prefix << ' ' << count(change) << ' ' << text << "</text>\n";
    };
    entry(0, Change::added, p.added.stroke, "+", "added");
    entry(1, Change::relabeled, p.edited.stroke, "~", "edited");
    entry(2, Change::removed, p.removed.stroke, "−", "removed");
    const bool baseline = diff.view == View::before;
    if (baseline || diff.metadata_changed()) {
        const bool title = diff.before.title != diff.after.title;
        const bool flow = diff.before.direction != diff.after.direction;
        out << "  <text x=\"32\" y=\"" << y + 21 << "\" fill=\"" << p.node.text << "\">";
        if (baseline) out << (diff.metadata_changed() ? "Baseline · " : "Baseline");
        if (title || flow)
            out << (title && flow ? "Title and direction changed" : title ? "Title changed" : "Direction changed");
        out << "</text>\n";
    }
    if (diff.context_hops >= 0) {
        const int label_y = y + (baseline || diff.metadata_changed() ? 43 : 21);
        out << "  <text class=\"change-context\" x=\"32\" y=\"" << label_y << "\" fill=\""
            << p.node.text << "\">";
        if (diff.context_full) out << "Full graph · no node or link edits";
        else {
            out << "Edits + " << diff.context_hops << (diff.context_hops == 1 ? " hop" : " hops");
            if (diff.context_anchor) out << " · one shared anchor";
        }
        out << "</text>\n";
    }
    out << "</g>\n";
}

const Paint& change_paint(Change edit, const Palette& p, const Paint& usual) {
    if (edit == Change::removed) return p.removed;
    if (edit == Change::added) return p.added;
    if (edit == Change::relabeled) return p.edited;
    return usual;
}

void edges(ostream& out, const Graph& graph, const Layout& result, const Scene& s,
           const Palette& p, Style style, const Metadata& meta, string_view prefix,
           const BridgeGaps& gaps) {
    const auto* details = style.show_crossings && meta.details ? &*meta.details : nullptr;
    const bool dashed = style.theme == Theme::mono;
    out << "<g fill=\"none\" stroke-width=\"1.8\" stroke-linecap=\"round\" stroke-linejoin=\"round\">\n";
    for (std::size_t i = 0; i < graph.edges.size(); ++i) {
        auto [a, b] = graph.edges[i];
        const auto& r = s.routes[i];
        const bool cycle = r.lane >= 0;
        const auto hits = details ? details->edges[i].after : 0;
        const auto edit = meta.comparison ? meta.comparison->edge_state[i] : Change::same;
        const auto mark = change_paint(edit, p, p.node).stroke;
        const bool selected = meta.highlight && meta.highlight->paths[i];
        const bool required = meta.route && meta.route->required.paths[i];
        const char* color = hits ? p.crossing : edit != Change::same ? mark :
                            required ? p.required.stroke : selected ? p.highlighted.stroke : cycle ? p.arc : p.edge;
        const char* arrow = hits ? "crossing" : edit != Change::same ? name(edit) :
                            required ? "required" : selected ? "highlight" : cycle ? "return" : "arrow";
        out << "  <path class=\"edge\" data-from=\"" << xml(graph.nodes[a].id)
            << "\" data-to=\"" << xml(graph.nodes[b].id) << "\" stroke=\"" << color << "\"";
        if (meta.comparison) out << " data-change=\"" << name(edit) << "\"";
        if (details) out << " data-crossings=\"" << hits << "\"";
        if (meta.highlight) {
            out << " data-highlight=\"" << (selected ? "true" : "false") << "\"";
            if (!selected) out << " opacity=\"0.43\"";
        }
        if (meta.route) out << " data-required=\"" << (required ? "true" : "false") << "\"";
        if (required) out << " stroke-width=\"4.5\"";
        else if (selected) out << " stroke-width=\"3.2\"";
        else if (hits || edit != Change::same) out << " stroke-width=\"2.8\"";
        if (hits && dashed) out << " stroke-dasharray=\"10 3 2 3\"";
        else if (edit == Change::removed) out << " stroke-dasharray=\"2 5\"";
        else if (edit == Change::relabeled) out << " stroke-dasharray=\"8 4\"";
        else if (cycle && dashed) out << " stroke-dasharray=\"6 5\"";
        if (!gaps.empty() && !gaps[i].empty())
            out << " clip-path=\"url(#" << prefix << "gap-" << i << ")\"";
        out << " marker-end=\"url(#" << prefix << arrow << ")\" d=\"";
        path_data(out, result, s, i);
        if (details || meta.comparison || required) {
            out << "\"><title>" << xml(graph.nodes[a].id) << " → " << xml(graph.nodes[b].id);
            if (details) out << " (" << hits << " crossing" << (hits == 1 ? "" : "s") << ")";
            if (meta.comparison) out << " (" << name(edit) << ")";
            if (required) out << " (required route link)";
            out << "</title></path>\n";
        } else {
            out << "\"/>\n";
        }
    }
    out << "</g>\n";
}

// Avoid stream precision and locale differences. These projected
// coordinates always lie on the nonnegative logical canvas.
void coordinate(ostream& out, std::int64_t value) {
    out << value / 1000 << '.' << value / 100 % 10 << value / 10 % 10 << value % 10;
}

void bridge_clips(ostream& out, const BridgeGaps& gaps, const Scene& scene, string_view prefix) {
    for (std::size_t i = 0; i < gaps.size(); ++i) {
        if (gaps[i].empty()) continue;
        out << "<clipPath id=\"" << prefix << "gap-" << i << "\" clipPathUnits=\"userSpaceOnUse\">\n"
            << "  <path clip-rule=\"evenodd\" fill-rule=\"evenodd\" d=\"M0 0 H" << scene.width
            << " V" << scene.height << " H0 Z";
        for (const auto& gap : gaps[i]) {
            out << " M";
            coordinate(out, gap.left);
            out << ' ';
            coordinate(out, gap.top);
            out << " H";
            coordinate(out, gap.right);
            out << " V";
            coordinate(out, gap.bottom);
            out << " H";
            coordinate(out, gap.left);
            out << " Z";
        }
        out << "\"/>\n</clipPath>\n";
    }
}

void crossing_marks(ostream& out, const Graph& graph, const Layout& layout,
                    const Scene& scene, const CrossingPage& page, const Palette& p) {
    // Include the full ID even if a long label is omitted. Repeated tooltip
    // text stays bounded independently of the maximum node label length.
    const auto node = [&](int index) {
        const auto& n = graph.nodes[index];
        if (n.label != n.id && n.label.size() <= 96)
            out << xml(n.label) << " (" << xml(n.id) << ')';
        else out << xml(n.id);
    };
    const auto arrow = [&](int e) {
        node(graph.edges[e].first);
        out << " → ";
        node(graph.edges[e].second);
    };
    out << "<g class=\"crossing-marks\" fill=\"none\" data-offset=\"" << page.offset
        << "\" data-limit=\"" << page.limit << "\" data-remaining=\"" << page.remaining << "\">\n";
    for (std::size_t i = 0; i < page.items.size(); ++i) {
        const auto& pair = page.items[i];
        const auto point = crossing_point(layout, scene, pair);
        out << "  <g class=\"crossing-mark\" data-offset=\"" << page.offset + i
            << "\" data-boundary=\"" << pair.boundary << "\" data-edges=\"" << pair.edges.first
            << ' ' << pair.edges.second << "\" pointer-events=\"all\">\n"
            << "    <title>Crossing offset " << page.offset + i << " · ";
        arrow(pair.edges.first);
        out << " × ";
        arrow(pair.edges.second);
        out << "</title>\n";
        const auto circle = [&](const char* stroke, const char* width) {
            out << "    <circle cx=\"";
            coordinate(out, point.x);
            out << "\" cy=\"";
            coordinate(out, point.y);
            out << "\" r=\"7\" stroke=\"" << stroke << "\" stroke-width=\"" << width << "\"/>\n";
        };
        circle(p.canvas, "4.5");
        circle(p.highlighted.stroke, "2.2");
        out << "  </g>\n";
    }
    out << "</g>\n";
}

void captions(ostream& out, const Graph& graph, const Scene& scene, const Palette& p, const Metadata& meta) {
    for (std::size_t e = 0; e < scene.captions.size(); ++e) {
        const auto& label = scene.captions[e];
        if (label.lines.empty()) continue;
        const auto box = scene.project(label.rect);
        const auto [u, v] = graph.edges[e];
        const auto edit = meta.comparison ? meta.comparison->edge_state[e] : Change::same;
        const bool selected = meta.highlight && meta.highlight->paths[e];
        const bool required = meta.route && meta.route->required.paths[e];
        const auto& base = scene.routes[e].lane >= 0 ? p.feedback : p.caption;
        const auto& normal = !meta.highlight ? base : selected ? p.highlighted : p.muted;
        const auto& paint = change_paint(edit, p, required ? p.required : normal);
        out << "<g class=\"edge-label\" data-from=\"" << xml(graph.nodes[u].id)
            << "\" data-to=\"" << xml(graph.nodes[v].id) << "\"";
        if (meta.comparison) out << " data-change=\"" << name(edit) << "\"";
        if (meta.highlight) out << " data-highlight=\"" << (selected ? "true" : "false") << "\"";
        if (meta.route) out << " data-required=\"" << (required ? "true" : "false") << "\"";
        out << " text-anchor=\"middle\" font-size=\"" << edge_label_px << "\" fill=\"" << paint.text
            << "\">\n  <title>" << xml(graph.edge_labels[e]) << "</title>\n"
            << "  <rect x=\"" << box.left << "\" y=\"" << box.top << "\" width=\"" << box.width
            << "\" height=\"" << box.height << "\" rx=\"6\" stroke=\""
            << paint.stroke << "\" fill=\"" << paint.fill
            << "\"/>\n";
        int y = box.top + 17;
        for (const auto& line : label.lines) {
            out << "  <text xml:space=\"preserve\" x=\"" << box.left + box.width / 2
                << "\" y=\"" << y << "\">" << xml(line) << "</text>\n";
            y += 16;
        }
        out << "</g>\n";
    }
}

void nodes(ostream& out, const Graph& graph, const Scene& s,
           const Metadata& meta, const Palette& p) {
    const auto& selection = meta.selection;
    const auto& overview = meta.overview;
    std::vector<bool> incoming(graph.nodes.size()), outgoing(graph.nodes.size());
    for (auto [a, b] : graph.edges) {
        incoming[b] = true;
        outgoing[a] = true;
    }
    for (std::size_t v = 0; v < graph.nodes.size(); ++v) {
        const auto& b = s.boxes[v];
        const auto rect = s.bounds(static_cast<int>(v));
        const bool source = !incoming[v] && outgoing[v];
        const bool sink = incoming[v] && !outgoing[v];
        const bool group = overview && overview->cyclic[v];
        const auto edit = meta.comparison ? meta.comparison->node_state[v] : Change::same;
        const bool selected = meta.highlight && meta.highlight->nodes[v];
        const bool required = meta.route && meta.route->required.nodes[v];
        const auto& base = group ? p.panel : source ? p.source : sink ? p.sink : p.node;
        const auto& normal = !meta.highlight ? base : selected ? p.highlighted : p.muted;
        const auto& paint = change_paint(edit, p, required ? p.required : normal);
        const auto& node = graph.nodes[v];
        const auto contains = [&](const string& id) {
            if (!group) return id == node.id;
            const auto& members = overview->groups.components[v];
            return std::any_of(members.begin(), members.end(), [&](int i) {
                return id == overview->original.nodes[i].id;
            });
        };
        const bool focus = selection.mode == Mode::focus && contains(selection.start);
        const bool start = selection.mode == Mode::corridor && contains(selection.start);
        const bool target = selection.mode == Mode::corridor && contains(selection.target);
        const bool featured = focus || start || target;
        out << "<g class=\"node\" data-id=\"" << xml(node.id) << "\" text-anchor=\"middle\""
            << (focus ? " data-focus=\"true\"" : "");
        if (start || target)
            out << " data-endpoint=\"" << (start && target ? "both" : start ? "start" : "target") << "\"";
        if (meta.comparison) out << " data-change=\"" << name(edit) << "\"";
        if (meta.highlight) out << " data-highlight=\"" << (selected ? "true" : "false") << "\"";
        if (meta.route) out << " data-required=\"" << (required ? "true" : "false") << "\"";
        if (group) out << " data-members=\"" << overview->groups.components[v].size() << "\"";
        out << " fill=\"" << paint.text << "\" font-size=\"" << node_label_px << "\">\n"
            << "  <title>" << xml(node.label) << "</title>\n"
            << "  <rect x=\"" << rect.left << "\" y=\"" << rect.top << "\" width=\""
            << rect.width << "\" height=\"" << rect.height
            << "\" rx=\"9\" fill=\"" << paint.fill
            << "\" stroke=\"" << (featured ? p.focus : paint.stroke)
            << "\" stroke-width=\"" << (featured || selected || required || edit != Change::same ? "3" : "1.4") << "\"";
        if (edit == Change::relabeled) out << " stroke-dasharray=\"8 4\"";
        if (edit == Change::removed) out << " stroke-dasharray=\"2 5\"";
        out << "/>\n";
        if (required) {
            out << "  <rect class=\"required-outline\" x=\"" << rect.left + 5 << "\" y=\"" << rect.top + 5
                << "\" width=\"" << rect.width - 10 << "\" height=\"" << rect.height - 10
                << "\" rx=\"5\" fill=\"none\" stroke=\"" << paint.stroke << "\"/>\n";
        }
        int y = rect.top + rect.height / 2 + 5 - 10 * (static_cast<int>(b.lines.size()) - 1);
        for (const auto& line : b.lines) {
            out << "  <text xml:space=\"preserve\" x=\"" << rect.left + rect.width / 2 << "\" y=\"" << y << "\">"
                << xml(line) << "</text>\n";
            y += 20;
        }
        out << "</g>\n";
    }
}

}  // namespace

static void rank_id(ostream& out, const string& value) {
    if (bare_identifier(value)) out << value;
    else json(out, value);
}

void write_order(ostream& out, const Graph& graph, const Layout& result) {
    out << "# Rankline node order\n";
    if (!result.layer_groups.empty()) {
        out << "\n# Shared layers\n";
        for (const auto& ids : result.layer_groups) {
            for (std::size_t i = 1; i < ids.size(); ++i) {
                rank_id(out, graph.nodes[ids[i - 1]].id);
                out << " = ";
                rank_id(out, graph.nodes[ids[i]].id);
                out << '\n';
            }
        }
    }
    const int n = static_cast<int>(graph.nodes.size());
    for (std::size_t r = 0; r < result.layers.size(); ++r) {
        int previous = -1;
        bool first = true;
        for (int v : result.layers[r]) {
            if (v >= n) continue;  // Virtual routing positions remain flexible.
            if (previous >= 0) {
                if (first) out << "\n# Layer " << (r + 1) << '\n';
                first = false;
                // One pair per line keeps every output within the input limit.
                rank_id(out, graph.nodes[previous].id);
                out << " < ";
                rank_id(out, graph.nodes[v].id);
                out << '\n';
            }
            previous = v;
        }
    }
}

void write_rank(ostream& out, const Graph& graph, Direction direction) {
    const auto id = [&](const string& value) { rank_id(out, value); };
    out << "direction " << name(direction) << '\n';
    if (!graph.title.empty()) {
        out << "title ";
        json(out, graph.title);
        out << '\n';
    }
    out << '\n';
    for (const auto& node : graph.nodes) {
        out << "node ";
        id(node.id);
        if (node.label != node.id) {
            out << ' ';
            json(out, node.label);
        }
        out << '\n';
    }
    if (!graph.edges.empty()) out << '\n';
    for (std::size_t i = 0; i < graph.edges.size(); ++i) {
        const auto [a, b] = graph.edges[i];
        id(graph.nodes[a].id);
        out << " -> ";
        id(graph.nodes[b].id);
        if (!graph.edge_labels[i].empty()) {
            out << ' ';
            json(out, graph.edge_labels[i]);
        }
        out << '\n';
    }
}

void write_graph_json(ostream& out, const Graph& graph, Direction direction) {
    out << "{\n";
    if (!graph.title.empty()) {
        out << "  \"title\": ";
        json(out, graph.title);
        out << ",\n";
    }
    out << "  \"direction\": \"" << name(direction) << "\",\n  \"nodes\": [";
    for (std::size_t i = 0; i < graph.nodes.size(); ++i) {
        const auto& node = graph.nodes[i];
        if (i) out << ',';
        out << "\n    {\"id\": ";
        json(out, node.id);
        out << ", \"label\": ";
        json(out, node.label);
        out << '}';
    }
    out << "\n  ],\n  \"edges\": [";
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        const auto [u, v] = graph.edges[e];
        if (e) out << ',';
        out << "\n    {\"from\": ";
        json(out, graph.nodes[u].id);
        out << ", \"to\": ";
        json(out, graph.nodes[v].id);
        if (!graph.edge_labels[e].empty()) {
            out << ", \"label\": ";
            json(out, graph.edge_labels[e]);
        }
        out << '}';
    }
    if (!graph.edges.empty()) out << "\n  ";
    out << "]\n}\n";
}

void write_dot(ostream& out, const Graph& graph, Direction direction) {
    string dir = name(direction);
    for (auto& c : dir) c -= 'a' - 'A';
    out << "strict digraph rankline {\n  rankdir=" << dir << ";\n";
    // The supported DOT dialect and graph JSON use the same string escapes.
    if (!graph.title.empty()) {
        out << "  label=";
        json(out, graph.title);
        out << ";\n";
    }
    const auto label = [&](const string& text) {
        if (text.empty()) return;
        out << " [label=";
        json(out, text);
        out << ']';
    };
    for (const auto& node : graph.nodes) {
        out << "  ";
        json(out, node.id);
        if (node.label != node.id) label(node.label);
        out << ";\n";
    }
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        auto [u, v] = graph.edges[e];
        out << "  ";
        json(out, graph.nodes[u].id);
        out << " -> ";
        json(out, graph.nodes[v].id);
        label(graph.edge_labels[e]);
        out << ";\n";
    }
    out << "}\n";
}

void draw_revision_key(ostream& out, const Scene& scene, const Comparison& diff, Theme theme) {
    revision_key(out, scene, palette(theme), diff);
}

static const char* plural(std::size_t count) { return count == 1 ? "" : "s"; }

void draw_svg(ostream& out, const Graph& graph, const Layout& result,
              const Scene& scene, const Metadata& meta, Style style, string_view prefix) {
    const auto& selection = meta.selection;
    const auto& p = palette(style.theme);
    const bool dashed = style.theme == Theme::mono;
    const auto page = scene.viewport.value_or(Viewport{scene.width, scene.height});
    if (prefix.empty()) out << "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n";
    out << "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" << page.width << "\" height=\""
        << page.height << "\" viewBox=\"0 0 " << page.width << ' ' << page.height
        << "\" role=\"img\" aria-labelledby=\"" << prefix << "title " << prefix
        << "desc\" font-family=\"DejaVu Sans Mono, monospace\">\n"
        << "<title id=\"" << prefix << "title\">" << (graph.title.empty() ? "Directed graph" : xml(graph.title)) << "</title>\n"
        << "<desc id=\"" << prefix << "desc\">" << graph.nodes.size() << " node" << plural(graph.nodes.size())
        << " and " << graph.edges.size() << " directed edge" << plural(graph.edges.size())
        << " in " << result.layers.size() << " layer" << plural(result.layers.size());
    if (meta.overview && meta.overview->cycles) {
        out << ". Summary boxes represent " << meta.overview->cycles << " cyclic group"
            << plural(meta.overview->cycles) << ".";
    } else if (meta.comparison) {
        out << ". Arcs within each layer connect nodes in a cycle.";
    } else {
        out << (dashed ? ". Dashed" : ". Orange") << " arcs connect nodes within a cycle.";
    }
    if (meta.paired) {
        out << (meta.comparison->view == View::before ? " Baseline revision. Dotted marks indicate removals."
                                                       : " Current revision. Solid heavy marks indicate additions.")
            << " Dashed marks indicate label edits.";
    } else if (meta.comparison && meta.comparison->view == View::before) {
        out << " Baseline revision. Dotted marks indicate removals and dashed marks indicate label"
            << " edits. Counts combine nodes and edges. Added items appear only in the count and report.";
    } else if (meta.comparison) {
        out << " Current revision. Thick solid marks indicate additions and dashed marks indicate label"
            << " edits. Counts combine nodes and edges. Removed items appear only in the count and report.";
    }
    if (style.show_crossings && meta.details) {
        out << " " << result.crossings_after << " interlayer crossing" << plural(result.crossings_after)
            << ". Heavier arrows mark the edges involved.";
    }
    if (style.bridges && !meta.details->pairs->items.empty()) {
        const auto& page = *meta.details->pairs;
        out << " Gaps indicate " << page.items.size() << " crossing" << plural(page.items.size())
            << " from offset " << page.offset << ".";
    }
    if (style.mark_crossings) {
        const auto& page = *meta.details->pairs;
        out << " " << page.items.size() << " crossing ring" << plural(page.items.size())
            << " from offset " << page.offset << ".";
    }
    if (selection.mode == Mode::changes) {
        if (selection.seeds.empty() && selection.anchor.empty())
            out << " No node or link edits. The full graph is selected.";
        else {
            out << " Changes and neighbors within " << selection.hops << " hop"
                << plural(selection.hops) << " of the edits.";
            if (!selection.anchor.empty()) out << " Shared anchor " << xml(selection.anchor) << ".";
        }
    } else if (selection.mode == Mode::focus) {
        out << " The outlined focus node is " << xml(selection.start) << ".";
    } else if (selection.mode == Mode::longest) {
        out << " Longest dependency chains have " << selection.distance << " component hop"
            << plural(selection.distance) << ".";
    } else if (selection.mode == Mode::corridor) {
        out << " Directed walks from " << xml(selection.start) << " to " << xml(selection.target);
        if (selection.weighted) out << ". Minimum cost " << selection.distance << ".";
        else out << ". Shortest distance " << selection.distance << " hop" << plural(selection.distance) << ".";
        if (selection.detour) {
            out << " Each selected link permits a walk with at most " << *selection.detour;
            if (selection.weighted) out << " extra cost units.";
            else out << " extra hops.";
        }
    } else if (selection.mode == Mode::route && selection.weighted) {
        out << " Cheapest directed paths from " << xml(selection.start) << " to " << xml(selection.target)
            << " cost " << selection.distance << " and use " << selection.min_hops;
        if (selection.max_hops != selection.min_hops) out << " to " << selection.max_hops;
        out << " link" << plural(selection.max_hops) << ".";
    } else if (selection.mode == Mode::route) {
        out << " Shortest directed paths from " << xml(selection.start) << " to "
            << xml(selection.target) << " have " << selection.distance << " edge" << plural(selection.distance) << ".";
    }
    if (meta.route) {
        out << " Double outlines and heavy arrows mark required stops and links common to all best routes.";
    }
    if (meta.highlight) {
        const auto n = std::count(meta.highlight->nodes.begin(), meta.highlight->nodes.end(), true);
        const auto e = std::count(meta.highlight->paths.begin(), meta.highlight->paths.end(), true);
        out << " Highlighted " << n << " node" << plural(n) << " and " << e << " directed link"
            << plural(e) << " within the complete drawing.";
    }
    out << "</desc>\n<defs>\n";
    marker(out, prefix, "arrow", p.edge);
    marker(out, prefix, "return", p.arc);
    if (meta.comparison) {
        if (meta.comparison->view == View::before) marker(out, prefix, "removed", p.removed.stroke);
        else marker(out, prefix, "added", p.added.stroke);
        marker(out, prefix, "relabeled", p.edited.stroke);
    }
    if (style.show_crossings && meta.details) marker(out, prefix, "crossing", p.crossing);
    if (meta.highlight) marker(out, prefix, "highlight", p.highlighted.stroke);
    if (meta.route) marker(out, prefix, "required", p.required.stroke);
    const auto gaps = style.bridges ? bridge_gaps(result, scene, meta, style) : BridgeGaps{};
    bridge_clips(out, gaps, scene, prefix);
    out << "</defs>\n";
    background(out, scene, p, style.transparent);
    if (meta.comparison && !meta.paired) revision_key(out, scene, p, *meta.comparison);
    edges(out, graph, result, scene, p, style, meta, prefix, gaps);
    if (style.mark_crossings)
        crossing_marks(out, graph, result, scene, *meta.details->pairs, p);
    captions(out, graph, scene, p, meta);
    nodes(out, graph, scene, meta, p);
    if (scene.viewport) out << "</svg>\n";
    out << "</svg>\n";
}

namespace {

void text_lines(ostream& out, const std::vector<string>& lines) {
    out << '[';
    for (std::size_t i = 0; i < lines.size(); ++i) {
        if (i) out << ", ";
        json(out, lines[i]);
    }
    out << ']';
}

void write_geometry(ostream& out, const Layout& layout, const Scene& s,
                    const std::optional<CrossingDetails>& details) {
    out << ",\n  \"geometry\": {\n    \"title_lines\": ";
    text_lines(out, s.title);
    out << ",\n    \"node_lines\": [";
    for (std::size_t i = 0; i < layout.component_of.size(); ++i) {
        out << (i ? ",\n      " : "\n      ");
        text_lines(out, s.boxes[i].lines);
    }
    out << "\n    ],\n    \"panels\": [";
    for (std::size_t i = 0; i < s.enclosures.size(); ++i) {
        const auto& panel = s.enclosures[i];
        const auto rect = s.project(panel.rect);
        out << (i ? ",\n      " : "\n      ") << "{\"component\": " << panel.component
            << ", \"bounds\": [" << rect.left << ',' << rect.top << ',' << rect.width << ',' << rect.height << "]}";
    }
    if (!s.enclosures.empty()) out << "\n    ";
    out << "],\n    \"edges\": [";
    for (std::size_t i = 0; i < layout.paths.size(); ++i) {
        const auto& path = layout.paths[i];
        const auto& route = s.routes[i];
        const auto& a = s.bands[s.boxes[path.front()].layer];
        const auto& b = s.bands[s.boxes[path.back()].layer];
        const bool internal = route.lane >= 0;
        const int side = route.above ? a.top : a.bottom;
        const auto start = s.screen(route.start, internal ? side : a.bottom);
        const auto end = s.screen(route.end, internal ? side : b.top);
        const auto kind = path.front() == path.back() ? "loop" : internal ? "feedback" : "forward";
        out << (i ? ",\n      " : "\n      ") << "{\"kind\": \"" << kind
            << "\", \"from_port\": [" << start.x << ',' << start.y
            << "], \"to_port\": [" << end.x << ',' << end.y << "], \"d\": \"";
        path_data(out, layout, s, i);
        out << "\", \"label_lines\": ";
        text_lines(out, s.captions[i].lines);
        out << "}";
    }
    if (!layout.paths.empty()) out << "\n    ";
    out << ']';
    if (details && details->pairs) {
        const auto& pairs = details->pairs->items;
        out << ",\n    \"crossing_points\": [";
        for (std::size_t i = 0; i < pairs.size(); ++i) {
            const auto point = crossing_point(layout, s, pairs[i]);
            out << (i ? ",\n      [" : "\n      [");
            coordinate(out, point.x);
            out << ',';
            coordinate(out, point.y);
            out << ']';
        }
        if (!pairs.empty()) out << "\n    ";
        out << ']';
    }
    out << "\n  }";
}

void write_bound(ostream& out, const CrossingBound& bound, std::uint64_t actual) {
    const auto fields = [&](const BoundCounts& row) {
        out << "\"rectangles\": " << row.rectangles << ", \"fixed_pairs\": " << row.fixed_pairs
            << ", \"overlap\": " << row.overlap;
        if (row.group_bonus) out << ", \"group_bonus\": " << row.group_bonus;
        if (row.order_pairs) {
            out << ", \"order_pairs\": " << row.order_pairs
                << ", \"order_overlap\": " << row.order_overlap
                << ", \"order_bonus\": " << row.order_bonus;
        }
        out << ", \"total\": " << row.total();
    };
    out << ",\n  \"lower_bound\": {";
    fields(bound);
    out << ", \"gap\": " << actual - bound.total() << ", \"boundaries\": [";
    for (std::size_t r = 0; r < bound.boundaries.size(); ++r) {
        out << (r ? ",\n    {" : "\n    {");
        fields(bound.boundaries[r]);
        out << "}";
    }
    if (!bound.boundaries.empty()) out << "\n  ";
    out << "]}";
}

void write_details(ostream& out, const CrossingDetails& details) {
    out << ",\n  \"crossing_details\": {\n    \"boundaries\": [";
    for (std::size_t r = 0; r < details.boundaries.size(); ++r) {
        const auto& item = details.boundaries[r];
        if (r) out << ',';
        out << "\n      {\"before\": " << item.before << ", \"after\": " << item.after
            << ", \"example\": ";
        if (!item.after) out << "null";
        else out << "[" << item.example.first << "," << item.example.second << "]";
        out << "}";
    }
    if (!details.boundaries.empty()) out << "\n    ";
    out << "],\n    \"edges\": [";
    for (std::size_t e = 0; e < details.edges.size(); ++e) {
        const auto& item = details.edges[e];
        if (e) out << ',';
        out << "\n      {\"before\": " << item.before << ", \"after\": " << item.after << "}";
    }
    if (!details.edges.empty()) out << "\n    ";
    out << ']';
    if (details.pairs) {
        const auto& page = *details.pairs;
        out << ",\n    \"pairs\": {\"limit\": " << page.limit << ", \"offset\": " << page.offset
            << ", \"remaining\": " << page.remaining << ", \"items\": [";
        for (std::size_t i = 0; i < page.items.size(); ++i) {
            const auto& pair = page.items[i];
            if (i) out << ',';
            out << "\n      {\"boundary\": " << pair.boundary << ", \"edges\": ["
                << pair.edges.first << ',' << pair.edges.second << "]}";
        }
        if (!page.items.empty()) out << "\n    ";
        out << "]}";
    }
    out << "\n  }";
}

void write_overview(ostream& out, const Overview& info) {
    const auto& graph = info.original;
    out << ",\n  \"overview\": {\n    \"nodes\": [";
    for (std::size_t i = 0; i < graph.nodes.size(); ++i) {
        if (i) out << ',';
        out << "\n      {\"id\": ";
        json(out, graph.nodes[i].id);
        out << ", \"label\": ";
        json(out, graph.nodes[i].label);
        out << "}";
    }
    out << "\n    ],\n    \"components\": ";
    matrix(out, info.groups.components, "    ");
    out << ",\n    \"edges\": [";
    for (std::size_t i = 0; i < graph.edges.size(); ++i) {
        if (i) out << ',';
        auto [u, v] = graph.edges[i];
        out << "\n      {\"from\": " << u << ", \"to\": " << v << ", \"label\": ";
        if (graph.edge_labels[i].empty()) out << "null";
        else json(out, graph.edge_labels[i]);
        out << ", \"path\": ";
        if (info.path[i] < 0) out << "null";
        else out << info.path[i];
        out << "}";
    }
    if (!graph.edges.empty()) out << "\n    ";
    out << "]\n  }";
}

}  // namespace

namespace {

void comparison_json(ostream& out, const Comparison& diff, const string& indent) {
    const auto revision = [&](const Revision& r) {
        out << "{\"title\": ";
        json(out, r.title);
        out << ", \"direction\": \"" << name(r.direction) << "\", \"nodes\": " << r.nodes
            << ", \"edges\": " << r.edges << "}";
    };
    const auto label = [&](const std::optional<string>& value) {
        if (value) json(out, *value);
        else out << "null";
    };
    const auto edits = [&](const std::vector<Edit>& items) {
        out << '[';
        for (std::size_t i = 0; i < items.size(); ++i) {
            const auto& e = items[i];
            if (i) out << ',';
            out << '\n' << indent << "    {\"" << (e.to.empty() ? "id" : "from") << "\": ";
            json(out, e.from);
            if (!e.to.empty()) {
                out << ", \"to\": ";
                json(out, e.to);
            }
            out << ", \"change\": \"" << name(e.change()) << "\", \"before\": ";
            label(e.before);
            out << ", \"after\": ";
            label(e.after);
            out << '}';
        }
        if (!items.empty()) out << '\n' << indent << "  ";
        out << ']';
    };
    out << "{\n" << indent << "  \"schema\": 1,\n" << indent << "  \"equal\": "
        << (diff.equal() ? "true" : "false") << ",\n" << indent << "  \"before\": ";
    revision(diff.before);
    out << ",\n" << indent << "  \"after\": ";
    revision(diff.after);
    out << ",\n" << indent << "  \"nodes\": ";
    edits(diff.nodes);
    out << ",\n" << indent << "  \"edges\": ";
    edits(diff.edges);
    out << '\n' << indent << '}';
}

}  // namespace

void write_pair_checks(ostream& out, bool panels_passed, const MovementChecks& checks,
                       const Stability& movement) {
    out << "{\"passed\": " << (panels_passed && checks.passed ? "true" : "false");
    if (checks.max_reversed_pairs) out << ", \"max_reversed_pairs\": " << *checks.max_reversed_pairs;
    if (checks.max_layer_moves) out << ", \"max_layer_moves\": " << *checks.max_layer_moves;
    if (checks.max_reversed_pairs && movement.inversions > *checks.max_reversed_pairs) {
        const auto& pair = movement.witness.value();
        out << ", \"reversal_witness\": {\"first\": ";
        json(out, pair.first);
        out << ", \"second\": ";
        json(out, pair.second);
        out << ", \"before_layer\": " << pair.before_layer << ", \"after_layer\": " << pair.after_layer << '}';
    }
    out << "}";
}

void write_stability(ostream& out, const Stability& movement) {
    out << "{\"shared_nodes\": " << movement.shared_nodes
        << ", \"comparable_pairs\": " << movement.comparable_pairs
        << ", \"inversions\": " << movement.inversions << ", \"moved_layers\": [";
    for (std::size_t i = 0; i < movement.moved_layers.size(); ++i) {
        const auto& move = movement.moved_layers[i];
        if (i) out << ',';
        out << "\n    {\"id\": ";
        json(out, move.id);
        out << ", \"before\": " << move.before << ", \"after\": " << move.after << '}';
    }
    if (!movement.moved_layers.empty()) out << "\n  ";
    out << "]}";
}

void write_changes(ostream& out, const Comparison& diff) {
    comparison_json(out, diff, "");
    out << '\n';
}

void draw_sheet(ostream& out, const Sheet& sheet, Style style) {
    const auto& p = palette(style.theme);
    const auto& grid = sheet.grid;
    Scene heading = sheet.heading;
    heading.width = grid.width;
    heading.height = grid.height;
    const auto page = heading.viewport.value_or(Viewport{grid.width, grid.height});
    out << "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        << "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" << page.width << "\" height=\""
        << page.height << "\" viewBox=\"0 0 " << page.width << ' ' << page.height
        << "\" role=\"img\" aria-labelledby=\"sheet-title sheet-desc\" font-family=\"DejaVu Sans Mono, monospace\">\n"
        << "<title id=\"sheet-title\">" << (sheet.title.empty() ? "Directed graph components" : xml(sheet.title))
        << "</title>\n<desc id=\"sheet-desc\">" << sheet.tiles.size() << " independent component"
        << plural(sheet.tiles.size()) << " in ";
    if (grid.row_lengths.empty()) out << grid.columns << " column" << plural(grid.columns);
    else out << grid.rows() << " row" << plural(grid.rows());
    out << ". Each diagram has its own layer numbering.</desc>\n";
    background(out, heading, p, style.transparent);
    const char* panel = style.transparent ? "none" : p.node.fill;
    style.transparent = true;
    for (std::size_t i = 0; i < sheet.tiles.size(); ++i) {
        const auto& d = sheet.tiles[i];
        const auto offset = grid.offsets[i];
        out << "<g class=\"component-tile\" data-component=\"" << i << "\" transform=\"translate("
            << offset.x << ' ' << offset.y << ")\">\n"
            << "  <rect x=\"0.5\" y=\"0.5\" width=\"" << d.scene.width - 1 << "\" height=\""
            << d.scene.height - 1 << "\" rx=\"14\" fill=\"" << panel << "\" stroke=\"" << p.rule << "\"/>\n";
        draw_svg(out, d.graph, d.result, d.scene, d.meta, style, "tile-" + std::to_string(i) + "-");
        out << "</g>\n";
    }
    if (heading.viewport) out << "</svg>\n";
    out << "</svg>\n";
}

static void write_wrap_search(ostream& out, const Scene& scene) {
    if (scene.wrap_search) {
        const auto& search = *scene.wrap_search;
        out << ",\n  \"wrap_search\": {\"node_columns\": " << (search.columns ? search.columns : 34)
            << ", \"edge_columns\": " << (search.columns ? search.columns : 26)
            << ", \"measured\": " << search.measured << '}';
    }
}

void write_sheet_report(ostream& out, const Sheet& sheet) {
    const auto& grid = sheet.grid;
    const auto rows = grid.rows();
    out << "{\n  \"schema\": 1,\n  \"title\": ";
    json(out, sheet.title);
    out << ",\n  \"packing\": {\"columns\": " << grid.columns << ", \"rows\": " << rows
        << ", \"automatic\": " << (sheet.automatic ? "true" : "false") << ", \"gap\": " << tile_gap
        << ", \"header\": " << sheet.heading.header << ", \"minimum_width\": " << sheet.heading.width;
    if (!grid.row_lengths.empty()) {
        out << ", \"row_lengths\": [";
        for (std::size_t i = 0; i < rows; ++i) {
            if (i) out << ", ";
            out << grid.row_lengths[i];
        }
        out << ']';
    }
    out << "},\n  \"canvas\": {\"width\": " << grid.width << ", \"height\": " << grid.height << '}';
    write_wrap_search(out, sheet.heading);
    if (sheet.heading.viewport) {
        const auto& viewport = *sheet.heading.viewport;
        const auto [a, b] = viewport.scale(grid.width, grid.height);
        out << ",\n  \"viewport\": {\"width\": " << viewport.width << ", \"height\": " << viewport.height
            << ", \"scale\": [" << a << ", " << b << "]}";
    }
    out << ",\n  \"crossings_before\": " << sheet.before << ",\n  \"crossings_after\": " << sheet.after
        << ",\n  \"optimal\": " << (sheet.optimal ? "true" : "false");
    if (sheet.tiles.front().meta.checks.enabled) {
        out << ",\n  \"checks\": {\"passed\": " << (sheet.passed ? "true" : "false")
            << ", \"max_crossings\": ";
        if (sheet.max_crossings) out << *sheet.max_crossings;
        else out << "null";
        out << '}';
    }
    out << ",\n  \"tiles\": [";
    for (std::size_t i = 0; i < sheet.tiles.size(); ++i) {
        if (i) out << ',';
        const auto& d = sheet.tiles[i];
        const auto offset = grid.offsets[i];
        out << "\n    {\n      \"offset\": [" << offset.x << ", " << offset.y << "],\n      \"layout\": ";
        section(out, 6, [&](auto& stream) { write_report(stream, d.graph, d.result, d.scene, d.meta); });
        out << "\n    }";
    }
    out << "\n  ]\n}\n";
}

static void walk_json(ostream& out, const Selection& selection) {
    const auto& witness = selection.witness.value();
    out << "{\"walk\": ";
    if (witness.walk.empty()) {
        out << "null, \"cost\": null, \"extra\": null";
    } else {
        const auto& nodes = selection.analysis.value().nodes;
        out << '[';
        for (std::size_t i = 0; i < witness.walk.size(); ++i) {
            if (i) out << ", ";
            json(out, nodes.at(witness.walk[i]).id);
        }
        out << "], \"cost\": " << witness.cost << ", \"extra\": " << witness.extra;
    }
    out << ", \"selected\": " << (witness.selected ? "true" : "false") << '}';
}

static void selection_fields(ostream& out, const Selection& selection) {
    if (selection.mode == Mode::changes) {
        out << ",\n  \"selection\": {\"mode\": \"changes\", \"original_nodes\": " << selection.original_nodes
            << ", \"original_edges\": " << selection.original_edges << ", \"hops\": " << selection.hops
            << ", \"seeds\": [";
        for (std::size_t i = 0; i < selection.seeds.size(); ++i) {
            if (i) out << ", ";
            json(out, selection.seeds[i]);
        }
        out << "], \"anchor\": ";
        if (selection.anchor.empty()) out << "null";
        else json(out, selection.anchor);
        out << "}";
    } else if (selection.mode == Mode::longest) {
        out << ",\n  \"selection\": {\"mode\": \"longest\", \"original_nodes\": " << selection.original_nodes
            << ", \"original_edges\": " << selection.original_edges
            << ", \"component_hops\": " << selection.distance << ", \"longest_paths\": ";
        json(out, selection.longest_paths);
        out << "}";
    } else if (selection.mode != Mode::all) {
        out << ",\n  \"selection\": {\"mode\": \""
            << (selection.mode == Mode::focus ? "focus" : selection.mode == Mode::corridor ? "corridor" : "route") << "\", \"start\": ";
        json(out, selection.start);
        out << ", \"original_nodes\": " << selection.original_nodes
            << ", \"original_edges\": " << selection.original_edges;
        if (selection.mode == Mode::focus) {
            const char* w = selection.walk == Walk::both ? "both" : selection.walk == Walk::out ? "out" : "in";
            out << ", \"hops\": " << selection.hops << ", \"walk\": \"" << w << "\"";
        } else {
            out << ", \"target\": ";
            json(out, selection.target);
            if (selection.mode == Mode::corridor) {
                out << ", \"detour\": ";
                if (selection.detour) out << *selection.detour;
                else out << "null";
            }
            if (selection.weighted) {
                out << ", \"cost_model\": \"edge_labels\", \"min_hops\": " << selection.min_hops
                    << ", \"max_hops\": " << selection.max_hops;
            }
            out << ", \"distance\": " << selection.distance << ", \"shortest_paths\": ";
            json(out, selection.shortest_paths);
        }
        out << "}";
    }
    if (selection.analysis) {
        out << ",\n  \"corridor_analysis\": ";
        corridor_json(out, *selection.analysis);
    }
    if (selection.witness) {
        out << ",\n  \"corridor_witness\": ";
        walk_json(out, selection);
    }
}

void write_corridor(ostream& out, const Selection& selection) {
    out << "{\n  \"schema\": 1";
    selection_fields(out, selection);
    out << "\n}\n";
}

void write_walk(ostream& out, const Selection& selection) {
    walk_json(out, selection);
    out << '\n';
}

void write_report(ostream& out, const Graph& graph, const Layout& result,
                  const Scene& scene, const Metadata& meta) {
    const auto& selection = meta.selection;
    const auto& checks = meta.checks;
    const auto& reduction = meta.reduction;
    out << "{\n  \"schema\": 1,\n  \"title\": ";
    json(out, graph.title);
    out << ",\n  \"direction\": \"" << name(scene.direction) << "\",\n  \"canvas\": {\"width\": "
        << scene.width << ", \"height\": " << scene.height << "}";
    write_wrap_search(out, scene);
    if (scene.spacing != Spacing::normal)
        out << ",\n  \"spacing\": \"" << name(scene.spacing) << '"';
    if (scene.viewport) {
        const auto [a, b] = scene.viewport->scale(scene.width, scene.height);
        out << ",\n  \"viewport\": {\"width\": " << scene.viewport->width
            << ", \"height\": " << scene.viewport->height << ", \"scale\": [" << a << ", " << b << "]}";
    }
    selection_fields(out, selection);
    if (meta.route) {
        out << ",\n  \"route_analysis\": ";
        route_json(out, *meta.route);
    }
    if (meta.highlight) {
        const auto& marked = *meta.highlight;
        out << ",\n  \"highlight\": {\"nodes\": ";
        selected_indices(out, marked.nodes);
        out << ", \"paths\": ";
        selected_indices(out, marked.paths);
        if (meta.overview) {
            out << ", \"original_nodes\": ";
            selected_indices(out, marked.original_nodes);
            out << ", \"original_edges\": ";
            selected_indices(out, marked.original_edges);
        }
        out << "}";
    }
    if (meta.comparison && !meta.paired) {
        out << ",\n  \"comparison\": ";
        comparison_json(out, *meta.comparison, "  ");
        if (meta.comparison->view == View::before) out << ",\n  \"comparison_view\": \"before\"";
    }
    if (meta.saved) {
        const auto& saved = *meta.saved;
        out << ",\n  \"order_reuse\": {\"chains\": " << saved.chains.size()
            << ", \"matched\": " << saved.matched << ", \"missing\": [";
        for (std::size_t i = 0; i < saved.missing.size(); ++i) {
            if (i) out << ", ";
            json(out, saved.missing[i]);
        }
        out << "], \"pairs\": [";
        for (std::size_t i = 0; i < result.reused.size(); ++i) {
            const auto [a, b] = result.reused[i];
            if (i) out << ", ";
            out << '[' << a << ',' << b << ']';
        }
        out << ']';
        if (!saved.layer_pairs.empty()) {
            out << ", \"layer_pairs\": [";
            for (std::size_t i = 0; i < saved.layer_pairs.size(); ++i) {
                if (i) out << ", ";
                const auto [a, b] = saved.layer_pairs[i];
                out << '[' << a << ',' << b << ']';
            }
            out << ']';
        }
        out << '}';
    }
    if (!result.precedence.empty()) {
        out << ",\n  \"precedence\": [";
        for (std::size_t i = 0; i < result.precedence.size(); ++i) {
            if (i) out << ',';
            const auto [a, b] = result.precedence[i];
            out << "\n    [" << a << ',' << b << ']';
        }
        out << "\n  ],\n  \"initial_layers\": ";
        matrix(out, result.initial_layers);
    }
    if (!result.layer_groups.empty()) {
        out << ",\n  \"layer_groups\": ";
        matrix(out, result.layer_groups);
    }
    if (result.cycle_span) {
        const auto& span = *result.cycle_span;
        out << ",\n  \"cycle_span\": {\"before\": " << span.before
            << ", \"after\": " << span.after << ", \"components\": [";
        for (std::size_t i = 0; i < span.components.size(); ++i) {
            if (i) out << ',';
            const auto& c = span.components[i];
            out << "\n    {\"component\": " << c.component << ", \"before\": " << c.before
                << ", \"after\": " << c.after << ", \"optimal\": " << (c.optimal ? "true" : "false") << '}';
        }
        if (!span.components.empty()) out << "\n  ";
        out << "]}";
    }
    if (result.compaction) {
        const auto& c = *result.compaction;
        out << ",\n  \"compaction\": {\"routing_before\": " << c.routing_before
            << ", \"routing_after\": " << c.routing_after
            << ", \"moved_components\": " << c.moved_components
            << ", \"warm_components\": " << c.warm_components
            << ", \"shifts\": " << c.shifts << ", \"initial_ranks\": [";
        for (std::size_t i = 0; i < c.initial_ranks.size(); ++i) {
            if (i) out << ',';
            out << c.initial_ranks[i];
        }
        out << "]}";
    }
    if (result.sifting.radius) {
        const auto& s = result.sifting;
        out << ",\n  \"sifting\": {\"radius\": " << s.radius << ", \"trials\": " << s.trials
            << ", \"moves\": " << s.moves << ", \"crossings_before\": " << s.crossings_before
            << ", \"crossings_removed\": " << s.crossings_before - result.crossings_after;
        if (s.starts > 1) {
            out << ", \"starts\": " << s.starts << ", \"winner\": ";
            if (s.winner) out << s.winner;
            else out << "null";
            out << ", \"runs\": [";
            for (std::size_t i = 0; i < s.runs.size(); ++i) {
                const auto& run = s.runs[i];
                out << (i ? ", " : "") << "{\"crossings_before\": " << run.crossings_before
                    << ", \"crossings_after\": " << run.crossings_after
                    << ", \"trials\": " << run.trials << ", \"moves\": " << run.moves << '}';
            }
            out << ']';
        }
        out << '}';
    }
    if (meta.show_search) {
        const auto& search = result.search;
        out << ",\n  \"search\": {\"budget\": " << search.budget << ", \"reserved\": " << search.reserved
            << ", \"work\": " << search.work << ", \"exact_runs\": " << search.exact_runs
            << ", \"parts\": " << search.parts;
        if (search.sections) out << ", \"sections\": " << search.sections;
        out << ", \"proof\": ";
        if (!result.optimal) out << "null";
        else if (!result.crossings_after) out << "\"zero\"";
        else if (meta.bound && meta.bound->total() == result.crossings_after) out << "\"lower_bound\"";
        else out << (search.parts ? "\"components\"" : "\"global\"");
        out << "}";
    }
    if (meta.bound) write_bound(out, *meta.bound, result.crossings_after);
    if (meta.show_geometry) write_geometry(out, result, scene, meta.details);
    if (meta.details) write_details(out, *meta.details);
    if (meta.overview) write_overview(out, *meta.overview);
    if (reduction) {
        out << ",\n  \"reduction\": {\n    \"input_edges\": " << reduction->input_edges
            << ",\n    \"keep_labeled\": " << (reduction->keep_labeled ? "true" : "false")
            << ",\n    \"retained_labeled\": " << reduction->retained_labeled
            << ",\n    \"removed\": [";
        for (std::size_t i = 0; i < reduction->removed.size(); ++i) {
            const auto& edge = reduction->removed[i];
            if (i) out << ',';
            out << "\n      {\"from\": " << edge.from << ", \"to\": " << edge.to
                << ", \"via_component\": " << edge.via_component << ", \"label\": ";
            if (edge.label.empty()) out << "null";
            else json(out, edge.label);
            out << "}";
        }
        if (!reduction->removed.empty()) out << "\n    ";
        out << "]\n  }";
    }
    if (checks.enabled) {
        out << ",\n  \"checks\": {\n    \"passed\": " << (checks.passed ? "true" : "false")
            << ",\n    \"acyclic_required\": " << (checks.acyclic_required ? "true" : "false");
        if (checks.label_size) {
            const auto& size = *checks.label_size;
            out << ",\n    \"min_label_px\": " << *checks.min_label_px
                << ",\n    \"label_size\": {\"base_px\": " << size.base_px
                << ", \"actual_px\": [" << size.numerator << ", " << size.denominator
                << "], \"minimum_viewport\": {\"width\": " << size.minimum_width
                << ", \"height\": " << size.minimum_height << "}}";
        }
        if (checks.unchanged_required) out << ",\n    \"unchanged_required\": true";
        if (checks.optimal_required) out << ",\n    \"optimal_required\": true";
        if (checks.max_route_cost) out << ",\n    \"max_route_cost\": " << *checks.max_route_cost;
        if (checks.min_disjoint) out << ",\n    \"min_disjoint\": " << *checks.min_disjoint;
        if (checks.min_node_disjoint) out << ",\n    \"min_node_disjoint\": " << *checks.min_node_disjoint;
        out << ",\n    \"max_crossings\": ";
        if (checks.max_crossings) out << *checks.max_crossings;
        else out << "null";
        const auto peak = [&](const char* kind, std::uint64_t limit, const CrossingPeak& item) {
            out << ",\n    \"max_" << kind << "_crossings\": " << limit
                << ",\n    \"" << kind << "_peak\": {\"index\": ";
            if (item.index < 0) out << "null";
            else out << item.index;
            out << ", \"count\": " << item.count << '}';
        };
        if (checks.max_edge_crossings)
            peak("edge", *checks.max_edge_crossings, checks.peaks.edge);
        if (checks.max_boundary_crossings)
            peak("boundary", *checks.max_boundary_crossings, checks.peaks.boundary);
        out << ",\n    \"cycles\": [";
        for (std::size_t i = 0; i < checks.found.size(); ++i) {
            const auto& cycle = checks.found[i];
            if (i) out << ',';
            out << "\n      {\"component\": " << cycle.component << ", \"witness\": [";
            for (std::size_t j = 0; j < cycle.witness.size(); ++j) {
                if (j) out << ',';
                out << cycle.witness[j];
            }
            out << "]}";
        }
        if (!checks.found.empty()) out << "\n    ";
        out << "]\n  }";
    }
    out << ",\n  \"nodes\": [";
    for (std::size_t i = 0; i < graph.nodes.size(); ++i) {
        if (i) out << ',';
        out << "\n    {\"id\": ";
        json(out, graph.nodes[i].id);
        out << ", \"label\": ";
        json(out, graph.nodes[i].label);
        const auto box = scene.bounds(static_cast<int>(i));
        out << ", \"bounds\": [" << box.left << ',' << box.top << ',' << box.width << ',' << box.height << "]}";
    }
    out << "\n  ],\n  \"components\": ";
    matrix(out, result.components);
    out << ",\n  \"layers\": ";
    matrix(out, result.layers);
    out << ",\n  \"paths\": ";
    matrix(out, result.paths);
    out << ",\n  \"edge_labels\": [";
    for (std::size_t e = 0; e < graph.edges.size(); ++e) {
        if (e) out << ',';
        if (e % 8 == 0 || !graph.edge_labels[e].empty()) out << "\n    ";
        else out << ' ';
        if (graph.edge_labels[e].empty()) {
            out << "null";
            continue;
        }
        const auto rect = scene.project(scene.captions[e].rect);
        out << "{\"text\": ";
        json(out, graph.edge_labels[e]);
        out << ", \"bounds\": [" << rect.left << ',' << rect.top << ',' << rect.width
            << ',' << rect.height << "]}";
    }
    if (!graph.edges.empty()) out << "\n  ";
    out << ']';
    out << ",\n  \"crossings_before\": " << result.crossings_before
        << ",\n  \"crossings_after\": " << result.crossings_after
        << ",\n  \"optimal\": " << (result.optimal ? "true" : "false") << "\n}\n";
}

}  // namespace rankline

