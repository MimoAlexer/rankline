#include "render.hpp"
#include "theme.hpp"
#include "section.hpp"

#include <ostream>

namespace rankline {
namespace {

void panel_svg(std::ostream& out, const Drawing& d, Point offset, Style style) {
    const bool old = d.meta.comparison->view == View::before;
    const auto& p = palette(style.theme);
    const auto* view = old ? "before" : "after";
    const auto count = d.graph.nodes.size(), links = d.graph.edges.size();
    out << "<g class=\"revision-heading\" data-view=\"" << view << "\" transform=\"translate("
        << offset.x << ' ' << offset.y - 48 << ")\" fill=\"" << p.node.text << "\">\n"
        << "  <path d=\"M32 4 H" << d.scene.width - 32 << "\" stroke=\"" << p.rule << "\"/>\n"
        << "  <text x=\"32\" y=\"34\" font-size=\"16\" font-weight=\"bold\">"
        << (old ? "Baseline" : "Current") << "</text>\n"
        << "  <text x=\"" << d.scene.width - 32 << "\" y=\"33\" text-anchor=\"end\" font-size=\"12\">"
        << count << (count == 1 ? " node" : " nodes") << " · " << links
        << (links == 1 ? " link" : " links") << "</text>\n</g>\n"
        << "<g class=\"revision-panel\" data-view=\"" << view << "\" transform=\"translate("
        << offset.x << ' ' << offset.y << ")\">\n";
    // The outer canvas already provides the backdrop. Prefix every fragment
    // ID so marker references remain local to the intended drawing.
    style.transparent = true;
    draw_svg(out, d.graph, d.result, d.scene, d.meta, style, old ? "before-" : "after-");
    out << "</g>\n";
}

}  // namespace

void draw_pair(std::ostream& out, const Drawing& before, const Drawing& after,
               const Panels& panels, const std::optional<Viewport>& viewport, Style style) {
    const auto page = viewport.value_or(Viewport{panels.width, panels.height});
    const auto& p = palette(style.theme);
    const auto& diff = *after.meta.comparison;
    out << "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        << "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" << page.width << "\" height=\""
        << page.height << "\" viewBox=\"0 0 " << page.width << ' ' << page.height
        << "\" role=\"img\" aria-labelledby=\"pair-title pair-desc\" font-family=\"DejaVu Sans Mono, monospace\">\n"
        << "<title id=\"pair-title\">Graph revision comparison</title>\n"
        << "<desc id=\"pair-desc\">Baseline and current graph "
        << (panels.stacked ? "stacked vertically" : "side by side")
        << ". The counts combine nodes and directed links. Dotted strokes mark removals, heavy solid strokes"
        << " mark additions and dashed strokes mark label changes.";
    if (style.mark_crossings) out << " Rings locate requested crossings in each panel.";
    out << "</desc>\n";
    if (!style.transparent)
        out << "<rect width=\"" << page.width << "\" height=\"" << page.height
            << "\" fill=\"" << p.canvas << "\"/>\n";
    if (viewport)
        out << "<svg width=\"" << page.width << "\" height=\"" << page.height
            << "\" viewBox=\"0 0 " << panels.width << ' ' << panels.height
            << "\" preserveAspectRatio=\"xMidYMid meet\">\n";
    Scene legend;
    legend.header = diff.header_height();
    legend.width = panels.width;
    draw_revision_key(out, legend, diff, style.theme);
    if (!panels.stacked) {
        const int center = panels.after.x - 12;
        out << "<path d=\"M" << center << ' ' << legend.header + 4 << " V" << panels.height - 24
            << "\" stroke=\"" << p.rule << "\"/>\n";
    }
    panel_svg(out, before, panels.before, style);
    panel_svg(out, after, panels.after, style);
    if (viewport) out << "</svg>\n";
    out << "</svg>\n";
}

void write_pair_report(std::ostream& out, const Drawing& before, const Drawing& after,
                       const Panels& panels, const std::optional<Viewport>& viewport) {
    out << "{\n  \"schema\": 1,\n  \"comparison_view\": \"both\",\n  \"arrangement\": \""
        << (panels.stacked ? "stacked" : "side-by-side")
        << "\",\n  \"canvas\": {\"width\": " << panels.width << ", \"height\": " << panels.height << "}";
    if (viewport) {
        const auto [a, b] = viewport->scale(panels.width, panels.height);
        out << ",\n  \"viewport\": {\"width\": " << viewport->width << ", \"height\": " << viewport->height
            << ", \"scale\": [" << a << ", " << b << "]}";
    }
    if (after.meta.checks.enabled) {
        const bool passed = before.meta.checks.passed && after.meta.checks.passed;
        out << ",\n  \"checks\": ";
        write_pair_checks(out, passed, after.meta.movement_checks, *after.meta.movement);
    }
    out << ",\n  \"order_comparison\": ";
    write_stability(out, *after.meta.movement);
    out << ",\n  \"comparison\": ";
    section(out, 2, [&](auto& stream) { write_changes(stream, *after.meta.comparison); });
    const auto panel = [&](const char* name, Point offset, const Drawing& d) {
        out << "\n    {\n      \"view\": \"" << name << "\",\n      \"offset\": [" << offset.x << ", "
            << offset.y << "],\n      \"layout\": ";
        section(out, 6, [&](auto& stream) { write_report(stream, d.graph, d.result, d.scene, d.meta); });
        out << "\n    }";
    };
    out << ",\n  \"panels\": [";
    panel("before", panels.before, before);
    out << ',';
    panel("after", panels.after, after);
    out << "\n  ]\n}\n";
}

}  // namespace rankline
