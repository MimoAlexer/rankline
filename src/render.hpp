#pragma once

#include "geometry.hpp"
#include "select.hpp"
#include "highlight.hpp"
#include "route.hpp"
#include "disjoint.hpp"
#include "checks.hpp"
#include "reduce.hpp"
#include "overview.hpp"
#include "crossing.hpp"
#include "bound.hpp"
#include "compare.hpp"
#include "panels.hpp"
#include "pack.hpp"
#include "stability.hpp"

#include <iosfwd>
#include <optional>

namespace rankline {

enum class Theme { light, dark, mono };

struct Style {
    Theme theme = Theme::light;
    bool transparent = false;
    bool mark_crossings = false;
    bool bridges = false;
    bool show_crossings = true;  // Bridges can leave normal edge colors intact.
};

struct RouteDetails {
    RouteFacts facts;
    Disjoint links;
    NodeDisjoint nodes;
    Highlight required;
};

struct Metadata {
    Selection selection;
    std::optional<Highlight> highlight;
    std::optional<RouteDetails> route;
    Checks checks;
    MovementChecks movement_checks;
    std::optional<Reduction> reduction;
    std::optional<Overview> overview;
    std::optional<CrossingDetails> details;
    std::optional<CrossingBound> bound;
    std::optional<SavedOrder> saved;
    std::optional<Comparison> comparison;
    std::optional<Stability> movement;
    bool show_search = false;
    bool show_geometry = false;
    bool paired = false;
};

struct Drawing {
    Graph graph;
    Metadata meta;
    Layout result;
    Scene scene;
};

struct Sheet {
    std::string title;
    Scene heading;
    std::vector<Drawing> tiles;
    Packed grid{};
    bool automatic = false;
    bool optimal = true, passed = true;
    std::uint64_t before = 0, after = 0;
    std::optional<std::uint64_t> max_crossings;
};

void draw_sheet(std::ostream& out, const Sheet& sheet, Style style);
void write_sheet_report(std::ostream& out, const Sheet& sheet);

void draw_pair(std::ostream& out, const Drawing& before, const Drawing& after,
               const Panels& panels, const std::optional<Viewport>& viewport, Style style);
void write_pair_report(std::ostream& out, const Drawing& before, const Drawing& after,
                       const Panels& panels, const std::optional<Viewport>& viewport);

void write_pair_checks(std::ostream& out, bool panels_passed, const MovementChecks& checks,
                       const Stability& movement);
void write_stability(std::ostream& out, const Stability& movement);
void write_changes(std::ostream& out, const Comparison& diff);
void write_order(std::ostream& out, const Graph& graph, const Layout& result);
void write_rank(std::ostream& out, const Graph& graph, Direction direction);
void write_csv(std::ostream& out, const Graph& graph, Direction direction);
void write_graph_json(std::ostream& out, const Graph& graph, Direction direction);
void write_dot(std::ostream& out, const Graph& graph, Direction direction);
void draw_svg(std::ostream& out, const Graph& graph, const Layout& result,
              const Scene& scene, const Metadata& meta, Style style = {}, std::string_view prefix = {});
void draw_revision_key(std::ostream& out, const Scene& scene, const Comparison& diff, Theme theme);
void write_corridor(std::ostream& out, const Selection& selection);
void write_walk(std::ostream& out, const Selection& selection);
void write_report(std::ostream& out, const Graph& graph, const Layout& result,
                  const Scene& scene, const Metadata& meta);

}  // namespace rankline
