#include "graph.hpp"
#include "help.hpp"
#include "output.hpp"
#include "render.hpp"
#include "ranking.hpp"
#include "wrap_fit.hpp"

#include <algorithm>
#include <charconv>
#include <csignal>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <system_error>
#include <unistd.h>
#include <utility>
#include <vector>

namespace {
using std::runtime_error;
using std::string;

constexpr char version[] = "rankline 1.67.1";

struct Usage : runtime_error {
    using runtime_error::runtime_error;
};

enum class Output { svg, rank, dot, json, csv, report, order, changes, corridor, walk };

struct Options {
    string input = "-";
    string output = "-";
    string report;
    string baseline;
    std::optional<rankline::View> compare_view;
    std::optional<rankline::Format> base_format;
    string order_file;
    bool reuse_order = false;
    bool align_order = false;
    bool highlight = false;
    bool explain_route = false;
    string via;
    std::optional<string> via_to;
    std::optional<int> context;
    int passes = 8;
    std::optional<int> budget, sift_radius, sift_starts;
    std::vector<std::pair<string, string>> before, same_layer;
    std::optional<int> port_gap;
    std::optional<int> pack;  // Zero selects a uniform grid, -1 variable rows.
    std::optional<rankline::Spacing> spacing;
    std::optional<int> wrap;  // Explicit zero selects automatic width search.
    bool automatic_wrap() const { return wrap && *wrap == 0; }
    std::optional<rankline::Viewport> viewport;
    std::optional<rankline::Direction> direction;
    std::optional<rankline::Format> format;
    rankline::Selection selection;
    rankline::Checks checks;
    rankline::MovementChecks movement_checks;
    rankline::Style style;
    Output type = Output::svg;
    bool corridor_output() const { return type == Output::corridor || type == Output::walk; }
    bool explain = false;
    std::optional<int> crossing_pairs;
    std::optional<std::uint64_t> crossing_offset;
    bool geometry = false;
    bool compact = false;
    bool shorten_cycles = false;
    bool lower_bound = false;
    bool reduce = false;
    bool collapse = false;
    bool keep_labeled = false;
    bool stats = false;
    std::string_view help;
    bool show_version = false;
};

int bounded(const string& value, const string& option, int maximum, int minimum = 0) {
    int count = 0;
    const auto* end = value.data() + value.size();
    auto result = std::from_chars(value.data(), end, count);
    if (value.empty() || value[0] == '-' || result.ec != std::errc{} || result.ptr != end
        || count < minimum || count > maximum) {
        throw Usage(option + " needs an integer from " + std::to_string(minimum) + " to " + std::to_string(maximum));
    }
    return count;
}

Options arguments(int argc, char** argv) {
    Options opt;
    bool saw_theme = false, saw_type = false, saw_walk = false, saw_hops = false;
    auto& selection = opt.selection;
    using rankline::Mode;
    using rankline::Walk;
    bool positional = false, saw_input = false, saw_output = false, saw_passes = false;
    for (int i = 1; i < argc; ++i) {
        const string arg = argv[i];
        const auto value = [&]() -> string {
            if (++i == argc || !*argv[i]) throw Usage(arg + " requires a value");
            return argv[i];
        };
        const auto read_limit = [&](std::optional<std::uint64_t>& target) {
            if (target) throw Usage("duplicate " + arg);
            const auto text = value();
            const auto* end = text.data() + text.size();
            std::uint64_t limit;
            const auto parsed = std::from_chars(text.data(), end, limit);
            if (parsed.ec != std::errc{} || parsed.ptr != end)
                throw Usage(arg + " needs a nonnegative 64-bit integer");
            target = limit;
        };
        if (positional || arg == "-" || arg.empty() || arg[0] != '-') {
            if (saw_input) throw Usage("expected just one input file");
            if (arg.empty()) throw Usage("empty input path");
            saw_input = true;
            opt.input = arg;
        } else if (arg == "--") {
            positional = true;
        } else if (arg == "--help" || arg == "-h" || arg.rfind("--help=", 0) == 0) {
            if (!opt.help.empty()) throw Usage("duplicate --help");
            string topic;
            if (arg.rfind("--help=", 0) == 0) {
                topic = arg.substr(7);
                if (topic.empty()) throw Usage("expected a help topic after --help=");
            } else if (i + 1 < argc && argv[i + 1][0] != '-') {
                topic = value();
            }
            opt.help = rankline::help(topic);
            if (opt.help.empty()) throw Usage("unknown help topic");
        } else if (arg == "--version") {
            opt.show_version = true;
        } else if (arg == "--stats") {
            opt.stats = true;
        } else if (arg == "--output" || arg == "-o") {
            if (saw_output) throw Usage("duplicate output option");
            saw_output = true;
            opt.output = value();
        } else if (arg == "--report") {
            if (!opt.report.empty()) throw Usage("duplicate report option");
            opt.report = value();
            if (opt.report == "-") throw Usage("--report needs a filename. Use --output-format report for stdout");
        } else if (arg == "--order-file" || arg == "--reuse-order") {
            if (!opt.order_file.empty()) throw Usage("use only one --order-file or --reuse-order");
            opt.reuse_order = arg == "--reuse-order";
            opt.order_file = value();
            if (opt.order_file == "-") throw Usage(arg + " needs a filename");
        } else if (arg == "--via-node" || arg == "--via-edge") {
            if (!opt.via.empty()) throw Usage("use only one --via-node or --via-edge");
            opt.via = value();
            if (arg == "--via-edge") opt.via_to = value();
        } else if (arg == "--explain-corridor") {
            if (selection.explain_corridor) throw Usage("duplicate --explain-corridor");
            selection.explain_corridor = true;
        } else if (arg == "--explain-route") {
            if (opt.explain_route) throw Usage("duplicate --explain-route");
            opt.explain_route = true;
        } else if (arg == "--weighted") {
            if (selection.weighted) throw Usage("duplicate --weighted");
            selection.weighted = true;
        } else if (arg == "--highlight") {
            if (opt.highlight) throw Usage("duplicate --highlight");
            opt.highlight = true;
        } else if (arg == "--change-context") {
            if (opt.context) throw Usage("duplicate --change-context");
            opt.context = bounded(value(), arg, 10000);
        } else if (arg == "--align-order") {
            if (opt.align_order) throw Usage("duplicate --align-order");
            opt.align_order = true;
        } else if (arg == "--compare-view") {
            if (opt.compare_view) throw Usage("duplicate --compare-view");
            const auto v = value();
            if (v == "before") opt.compare_view = rankline::View::before;
            else if (v == "after") opt.compare_view = rankline::View::after;
            else if (v == "both") opt.compare_view = rankline::View::both;
            else throw Usage("--compare-view needs before, after or both");
        } else if (arg == "--compare") {
            if (!opt.baseline.empty()) throw Usage("duplicate --compare");
            opt.baseline = value();
        } else if (arg == "--input-format" || arg == "--base-format") {
            auto& format = arg == "--input-format" ? opt.format : opt.base_format;
            if (format) throw Usage("duplicate " + arg);
            const auto v = value();
            if (v == "dot") format = rankline::Format::dot;
            else if (v == "json") format = rankline::Format::json;
            else if (v == "csv") format = rankline::Format::csv;
            else if (v == "rank") format = rankline::Format::rank;
            else if (v == "auto") format = rankline::Format::automatic;
            else throw Usage(arg + " needs rank, dot, json, csv or auto");
        } else if (arg == "--output-format") {
            if (saw_type) throw Usage("duplicate --output-format");
            saw_type = true;
            const auto v = value();
            if (v == "rank") opt.type = Output::rank;
            else if (v == "dot") opt.type = Output::dot;
            else if (v == "json") opt.type = Output::json;
            else if (v == "csv") opt.type = Output::csv;
            else if (v == "report") opt.type = Output::report;
            else if (v == "order") opt.type = Output::order;
            else if (v == "changes") opt.type = Output::changes;
            else if (v == "corridor") opt.type = Output::corridor;
            else if (v == "walk") opt.type = Output::walk;
            else if (v != "svg") throw Usage("--output-format needs svg, rank, dot, json, csv, report, order, changes, corridor or walk");
        } else if (arg == "--pack") {
            if (opt.pack) throw Usage("duplicate --pack");
            const auto v = value();
            if (v == "flow") opt.pack = rankline::flow_columns;
            else opt.pack = v == "auto" ? 0 : bounded(v, arg, rankline::maximum_tiles, 1);
        } else if (arg == "--fit") {
            if (opt.viewport) throw Usage("duplicate --fit");
            const auto dimensions = value();
            const auto x = dimensions.find('x');
            if (x == string::npos) throw Usage("--fit needs WIDTHxHEIGHT");
            opt.viewport = rankline::Viewport{
                bounded(dimensions.substr(0, x), "--fit width", 1000000, 1),
                bounded(dimensions.substr(x + 1), "--fit height", 1000000, 1)};
        } else if (arg == "--wrap") {
            if (opt.wrap) throw Usage("duplicate --wrap");
            const auto width = value();
            opt.wrap = width == "auto" ? 0 : bounded(width, arg, 120, 8);
        } else if (arg == "--spacing") {
            if (opt.spacing) throw Usage("duplicate --spacing");
            const auto v = value();
            if (v == "compact") opt.spacing = rankline::Spacing::compact;
            else if (v == "normal") opt.spacing = rankline::Spacing::normal;
            else if (v == "roomy") opt.spacing = rankline::Spacing::roomy;
            else throw Usage("--spacing needs compact, normal or roomy");
        } else if (arg == "--port-gap") {
            if (opt.port_gap) throw Usage("duplicate --port-gap");
            opt.port_gap = bounded(value(), arg, 48, 10);
        } else if (arg == "--theme") {
            if (saw_theme) throw Usage("duplicate --theme");
            saw_theme = true;
            const auto v = value();
            if (v == "dark") opt.style.theme = rankline::Theme::dark;
            else if (v == "mono") opt.style.theme = rankline::Theme::mono;
            else if (v != "light") throw Usage("--theme needs light, dark or mono");
        } else if (arg == "--transparent") {
            if (opt.style.transparent) throw Usage("duplicate --transparent");
            opt.style.transparent = true;
        } else if (arg == "--direction") {
            if (opt.direction) throw Usage("duplicate --direction");
            opt.direction = rankline::parse_direction(value());
            if (!opt.direction) throw Usage("--direction needs tb, bt, lr, rl or auto");
        } else if (arg == "--before" || arg == "--same-layer") {
            const auto a = value();
            const auto b = value();
            auto& rules = arg == "--before" ? opt.before : opt.same_layer;
            rules.emplace_back(a, b);
        } else if (arg == "--compact-cycles") {
            if (opt.shorten_cycles) throw Usage("duplicate --compact-cycles");
            opt.shorten_cycles = true;
        } else if (arg == "--compact-ranks") {
            if (opt.compact) throw Usage("duplicate --compact-ranks");
            opt.compact = true;
        } else if (arg == "--lower-bound") {
            if (opt.lower_bound) throw Usage("duplicate --lower-bound");
            opt.lower_bound = true;
        } else if (arg == "--geometry") {
            if (opt.geometry) throw Usage("duplicate --geometry");
            opt.geometry = true;
        } else if (arg == "--crossing-pairs" || arg == "--mark-crossings" || arg == "--bridges") {
            if (opt.crossing_pairs) {
                const char* previous = opt.style.bridges ? "--bridges" :
                                      opt.style.mark_crossings ? "--mark-crossings" : "--crossing-pairs";
                if (arg == previous) throw Usage("duplicate " + arg);
                throw Usage("choose one of --crossing-pairs, --mark-crossings or --bridges");
            }
            opt.style.mark_crossings = arg == "--mark-crossings";
            opt.style.bridges = arg == "--bridges";
            opt.crossing_pairs = bounded(value(), arg, rankline::maximum_crossing_pairs, 1);
        } else if (arg == "--crossing-offset") {
            read_limit(opt.crossing_offset);
        } else if (arg == "--explain-crossings") {
            if (opt.explain) throw Usage("duplicate --explain-crossings");
            opt.explain = true;
        } else if (arg == "--collapse-cycles") {
            if (opt.collapse) throw Usage("duplicate --collapse-cycles");
            opt.collapse = true;
        } else if (arg == "--reduce-transitive") {
            if (opt.reduce) throw Usage("duplicate --reduce-transitive");
            opt.reduce = true;
        } else if (arg == "--keep-labeled") {
            if (opt.keep_labeled) throw Usage("duplicate --keep-labeled");
            opt.keep_labeled = true;
        } else if (arg == "--check") {
            if (opt.checks.enabled) throw Usage("duplicate --check");
            opt.checks.enabled = true;
        } else if (arg == "--unchanged") {
            if (opt.checks.unchanged_required) throw Usage("duplicate --unchanged");
            opt.checks.unchanged_required = true;
        } else if (arg == "--acyclic") {
            if (opt.checks.acyclic_required) throw Usage("duplicate --acyclic");
            opt.checks.acyclic_required = true;
        } else if (arg == "--require-optimal") {
            if (opt.checks.optimal_required) throw Usage("duplicate --require-optimal");
            opt.checks.optimal_required = true;
        } else if (arg == "--sift-starts") {
            if (opt.sift_starts) throw Usage("duplicate --sift-starts");
            opt.sift_starts = bounded(value(), arg, rankline::maximum_sift_starts, 1);
        } else if (arg == "--sift") {
            if (opt.sift_radius) throw Usage("duplicate --sift");
            opt.sift_radius = bounded(value(), arg, rankline::maximum_sift_radius);
        } else if (arg == "--exact-budget") {
            if (opt.budget) throw Usage("duplicate --exact-budget");
            opt.budget = bounded(value(), arg, rankline::maximum_exact_budget);
        } else if (arg == "--min-label-px") {
            if (opt.checks.min_label_px) throw Usage("duplicate --min-label-px");
            opt.checks.min_label_px = bounded(value(), arg, 1000000, 1);
        } else if (arg == "--max-crossings") {
            read_limit(opt.checks.max_crossings);
        } else if (arg == "--max-edge-crossings") {
            read_limit(opt.checks.max_edge_crossings);
        } else if (arg == "--max-boundary-crossings") {
            read_limit(opt.checks.max_boundary_crossings);
        } else if (arg == "--detour") {
            read_limit(selection.detour);
        } else if (arg == "--max-route-cost") {
            read_limit(opt.checks.max_route_cost);
        } else if (arg == "--min-node-disjoint") {
            read_limit(opt.checks.min_node_disjoint);
        } else if (arg == "--min-disjoint") {
            read_limit(opt.checks.min_disjoint);
        } else if (arg == "--max-reversed-pairs") {
            read_limit(opt.movement_checks.max_reversed_pairs);
        } else if (arg == "--max-layer-moves") {
            read_limit(opt.movement_checks.max_layer_moves);
        } else if (arg == "--passes") {
            if (saw_passes) throw Usage("duplicate --passes");
            saw_passes = true;
            opt.passes = bounded(value(), arg, 24);
        } else if (arg == "--longest" || arg == "--focus" || arg == "--route" || arg == "--corridor") {
            if (selection.mode != Mode::all) throw Usage("use only one of --focus, --route, --corridor or --longest");
            if (arg == "--longest") {
                selection.mode = Mode::longest;
                continue;
            }
            selection.mode = arg == "--focus" ? Mode::focus
                : arg == "--corridor" ? Mode::corridor : Mode::route;
            selection.start = value();
            if (selection.mode != Mode::focus) selection.target = value();
        } else if (arg == "--hops") {
            if (saw_hops) throw Usage("duplicate --hops");
            saw_hops = true;
            selection.hops = bounded(value(), arg, 9999);
        } else if (arg == "--walk") {
            if (saw_walk) throw Usage("duplicate --walk");
            saw_walk = true;
            auto w = value();
            if (w == "out") selection.walk = Walk::out;
            else if (w == "in") selection.walk = Walk::in;
            else if (w != "both") throw Usage("--walk needs in, out or both");
        } else {
            throw Usage("unrecognized option " + arg);
        }
    }
    if (opt.shorten_cycles && opt.collapse)
        throw Usage("--compact-cycles cannot be combined with --collapse-cycles");
    if (opt.pack) {
        if (!opt.baseline.empty() || selection.mode != Mode::all)
            throw Usage("--pack requires a single unfiltered graph");
        if (opt.type != Output::svg && opt.type != Output::report)
            throw Usage("--pack needs SVG, a layout report or --check");
        if (!opt.before.empty() || !opt.same_layer.empty() || !opt.order_file.empty())
            throw Usage("--pack cannot use cross-component ordering or layer rules");
    }
    const bool has_drawing = !opt.checks.enabled && (opt.type == Output::svg || opt.type == Output::report);
    if ((opt.movement_checks.max_reversed_pairs || opt.movement_checks.max_layer_moves)
        && (!opt.checks.enabled || opt.baseline.empty() || opt.compare_view != rankline::View::both))
        throw Usage("--max-reversed-pairs and --max-layer-moves require --check, --compare and --compare-view both");
    if (opt.checks.unchanged_required && (!opt.checks.enabled || opt.baseline.empty()))
        throw Usage("--unchanged requires --check and --compare");
    const bool route_limits = opt.checks.min_disjoint || opt.checks.min_node_disjoint || opt.checks.max_route_cost;
    if (route_limits && (!opt.checks.enabled || selection.mode != Mode::route))
        throw Usage("--min-disjoint, --min-node-disjoint and --max-route-cost require --check and --route");
    if (opt.checks.min_disjoint || opt.checks.min_node_disjoint) opt.explain_route = true;
    if (opt.explain_route) {
        if (selection.mode != Mode::route) throw Usage("--explain-route requires --route");
        if (!has_drawing && !opt.stats && opt.report.empty() && !route_limits)
            throw Usage("--explain-route needs a drawing, a layout report or --stats");
    }
    if (opt.type == Output::walk && opt.via.empty())
        throw Usage("--output-format walk needs --via-node or --via-edge");
    if (opt.corridor_output() && selection.mode != Mode::corridor)
        throw Usage("--output-format corridor and walk require --corridor");
    if (!opt.via.empty()) {
        if (selection.mode != Mode::corridor) throw Usage("--via-node and --via-edge require --corridor");
        if (!opt.corridor_output() && opt.report.empty() && opt.type != Output::report)
            throw Usage("--via-node and --via-edge need a report, --output-format corridor or --output-format walk");
    }
    if (opt.corridor_output() || !opt.via.empty()) selection.explain_corridor = true;
    if (selection.explain_corridor) {
        if (selection.mode != Mode::corridor) throw Usage("--explain-corridor requires --corridor");
        if (!opt.stats && opt.report.empty() && opt.type != Output::report && !opt.corridor_output())
            throw Usage("--explain-corridor requires a layout report, corridor export or --stats");
    }
    if (selection.detour && selection.mode != Mode::corridor)
        throw Usage("--detour requires --corridor");
    if (selection.weighted && selection.mode != Mode::route && selection.mode != Mode::corridor)
        throw Usage("--weighted requires --route or --corridor");
    if (opt.highlight) {
        if (!opt.context && selection.mode == Mode::all)
            throw Usage("--highlight needs --focus, --route, --corridor, --longest or --change-context");
        if (!has_drawing && !opt.corridor_output() && !opt.stats && !opt.checks.enabled && opt.report.empty())
            throw Usage("--highlight needs a drawing, a layout report, --stats or --check");
    }
    if (opt.context) {
        if (opt.baseline.empty()) throw Usage("--change-context requires --compare");
        if (selection.mode != Mode::all)
            throw Usage("choose one of --change-context, --focus, --route, --corridor or --longest");
    }
    if (opt.align_order) {
        if (opt.baseline.empty()) throw Usage("--align-order requires --compare");
        if (opt.compare_view == rankline::View::before)
            throw Usage("--align-order needs the current view or both views");
        if (opt.reuse_order) throw Usage("choose either --align-order or --reuse-order");
        if (!has_drawing && opt.type != Output::order && !opt.stats && !opt.checks.enabled && opt.report.empty())
            throw Usage("--align-order needs a drawing, layout report, order, --stats or --check");
    }
    if (opt.compare_view && opt.baseline.empty()) throw Usage("--compare-view requires --compare");
    if (opt.compare_view == rankline::View::both && opt.type != Output::svg
        && opt.type != Output::report && opt.type != Output::changes)
        throw Usage("choose before or after to export a single graph or order");
    if (opt.base_format && opt.baseline.empty()) throw Usage("--base-format requires --compare");
    if (opt.type == Output::changes && opt.baseline.empty()) throw Usage("--output-format changes requires --compare");
    if (opt.baseline == "-" && opt.input == "-") throw Usage("only one graph can use standard input");
    if (opt.crossing_offset && !opt.crossing_pairs)
        throw Usage("--crossing-offset requires --crossing-pairs, --mark-crossings or --bridges");
    if (opt.style.bridges && (opt.type != Output::svg || opt.checks.enabled))
        throw Usage("--bridges requires SVG output");
    if (opt.style.mark_crossings && (opt.type != Output::svg || opt.checks.enabled))
        throw Usage("--mark-crossings requires SVG output");
    if (opt.crossing_pairs) {
        opt.style.show_crossings = !opt.style.bridges || opt.explain;
        if (!opt.style.mark_crossings && !opt.style.bridges && opt.report.empty() && opt.type != Output::report)
            throw Usage("--crossing-pairs needs --report FILE or --output-format report");
        opt.explain = true;
    }
    if (opt.sift_starts && !opt.sift_radius.value_or(0))
        throw Usage("--sift-starts requires a positive --sift radius");
    if (opt.checks.min_label_px && (!opt.checks.enabled || !opt.viewport))
        throw Usage("--min-label-px requires --check and --fit WIDTHxHEIGHT");
    if (opt.automatic_wrap() && !opt.viewport) throw Usage("--wrap auto requires --fit WIDTHxHEIGHT");
    if (opt.report.empty() && !has_drawing) {
        if (opt.viewport && !opt.checks.min_label_px)
            throw Usage("--fit requires SVG output or a layout report or --check --min-label-px");
        if (opt.explain) throw Usage("--explain-crossings requires SVG output or a layout report");
    }
    if (opt.shorten_cycles && !has_drawing && opt.type != Output::order && !opt.checks.enabled
        && !opt.stats && opt.report.empty())
        throw Usage("--compact-cycles needs a drawing, layout report, order, --stats or --check");
    if ((!opt.before.empty() || !opt.same_layer.empty() || !opt.order_file.empty()) && !has_drawing && opt.type != Output::order
        && !opt.checks.enabled && !opt.stats && opt.report.empty()) {
        throw Usage("ordering rules need a drawing, layout report, order, --stats or --check");
    }
    if (opt.lower_bound && !opt.stats && !opt.checks.enabled && opt.report.empty() && opt.type != Output::report) {
        throw Usage("--lower-bound needs --stats, --check or a layout report");
    }
    if (opt.geometry && opt.report.empty() && opt.type != Output::report) {
        throw Usage("--geometry needs --report FILE or --output-format report");
    }
    if (opt.keep_labeled && !opt.reduce) throw Usage("--keep-labeled requires --reduce-transitive");
    if ((saw_walk || saw_hops) && selection.mode != Mode::focus) {
        throw Usage("--hops and --walk require --focus");
    }
    if (opt.type == Output::report && !opt.report.empty()) {
        throw Usage("use --output-format report or --report, not both");
    }
    if ((saw_theme || opt.style.transparent) && (opt.checks.enabled || opt.type != Output::svg)) {
        throw Usage("--theme and --transparent require SVG output");
    }
    if (opt.checks.enabled && (saw_output || saw_type)) {
        throw Usage("--check suppresses primary output. Use --report for a JSON result");
    }
    if (!opt.checks.enabled && opt.checks.optimal_required) throw Usage("--require-optimal requires --check");
    if (!opt.checks.enabled && opt.checks.needs_peaks())
        throw Usage("--max-edge-crossings and --max-boundary-crossings require --check");
    if (!opt.checks.enabled && (opt.checks.acyclic_required || opt.checks.max_crossings)) {
        throw Usage("--acyclic and --max-crossings require --check");
    }
    return opt;
}

void guide_terminal(rankline::Format format, bool baseline) {
    // No prompt is permitted on pipes, redirected diagnostics or named inputs.
    if (!::isatty(STDIN_FILENO) || !::isatty(STDERR_FILENO)) return;
    std::cerr << "rankline: Enter the " << (baseline ? "baseline" : "graph") << " ("
              << rankline::name(format) << "). Press Ctrl-D on an empty line to finish.\n"
              << "Example\n";
    switch (format) {
        case rankline::Format::dot: std::cerr << "digraph { start -> end }\n"; break;
        case rankline::Format::csv: std::cerr << "from,to\nstart,end\n"; break;
        case rankline::Format::json: std::cerr << "{\"edges\":[[\"start\",\"end\"]]}\n"; break;
        case rankline::Format::automatic:
        case rankline::Format::rank: std::cerr << "start -> end\n"; break;
    }
    if (!std::cerr.flush()) throw runtime_error("cannot write input guide to standard error");
}

rankline::Graph read_graph(const string& path, const std::optional<rankline::Format>& selected,
                           rankline::Format& resolved, const string& flag = "--input-format") {
    const auto format = selected.value_or(rankline::Format::rank);
    const bool from_stdin = path == "-";
    std::ifstream file;
    if (from_stdin) guide_terminal(format, flag == "--base-format");
    else {
        file.open(path, std::ios::binary);
        if (!file) throw runtime_error("cannot open " + path);
    }
    std::istream& stream = from_stdin ? std::cin : file;
    auto hint = rankline::Format::rank;
    try {
        return rankline::parse(stream, format, &resolved, selected ? nullptr : &hint);
    } catch (const runtime_error& e) {
        string message = (from_stdin ? string{} : path + ": ") + e.what();
        // A recognizable first line takes priority over a filename hint.
        if (!selected && !stream.bad()) {
            string suggestion;
            if (hint != rankline::Format::rank) suggestion = rankline::name(hint);
            else if (!from_stdin) {
                string ext = std::filesystem::path(path).extension().string();
                for (char& c : ext) if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
                if (ext == ".csv" || ext == ".json" || ext == ".dot") suggestion = ext.substr(1);
            }
            if (!suggestion.empty())
                message += "\nRankline reads Rank text by default. Try '" + flag + " " + suggestion + "'.";
        }
        throw runtime_error(message);
    }
}

void describe_changes(std::ostream& out, const rankline::Comparison& diff) {
    if (diff.equal()) {
        out << "graphs unchanged";
        return;
    }
    out << diff.nodes.size() << " node change" << (diff.nodes.size() == 1 ? "" : "s")
        << ", " << diff.edges.size() << " edge change" << (diff.edges.size() == 1 ? "" : "s");
    if (diff.before.title != diff.after.title) out << ", title changed";
    if (diff.before.direction != diff.after.direction) out << ", direction changed";
}

void write_label_size(std::ostream& out, const rankline::LabelSize& size) {
    out << size.numerator;
    if (size.denominator != 1) out << '/' << size.denominator;
    out << " px";
}

void validate(rankline::Drawing& view, rankline::Viewport canvas,
              const std::optional<rankline::Viewport>& target, int tile = -1) {
    auto& meta = view.meta;
    const auto& displayed = view.graph;
    const auto& layout = view.result;
    auto& checks = meta.checks;
    if (!checks.enabled) return;
    const string prefix = tile >= 0 ? "rankline component " + std::to_string(tile) + ": "
        : !meta.paired ? "rankline: "
        : meta.comparison->view == rankline::View::before ? "rankline before: " : "rankline after: ";
    if (checks.min_label_px) {
        // Judge what is drawn. Cycle collapse can hide a caption or create
        // one for a bundle. Both comparison panels share the outer scale.
        const auto& captions = view.scene.captions;
        const bool labeled = std::any_of(captions.begin(), captions.end(),
            [](const rankline::Caption& item) { return !item.lines.empty(); });
        checks.label_size = rankline::label_size(canvas, target.value(), labeled, *checks.min_label_px);
        const auto& size = *checks.label_size;
        if (!size.passed) {
            checks.passed = false;
            std::cerr << prefix << "--min-label-px failed. Smallest label font is ";
            write_label_size(std::cerr, size);
            std::cerr << ", minimum " << *checks.min_label_px << " px. This layout needs at least "
                      << size.minimum_width << 'x' << size.minimum_height << " px.\n";
        }
    }
    // A condensed graph is always acyclic. Check the selected graph before
    // collapse so an overview cannot suppress a cycle failure in CI.
    const auto& overview = meta.overview;
    const auto& graph = overview ? overview->original : displayed;
    const rankline::Components& groups = overview ? overview->groups : layout;
    checks.found = rankline::cycles(graph, groups);
    if (checks.unchanged_required && !meta.comparison->equal()) {
        checks.passed = false;
        if (!meta.paired || meta.comparison->view == rankline::View::after) {
            std::cerr << "rankline: --unchanged failed. ";
            describe_changes(std::cerr, *meta.comparison);
            std::cerr << '\n';
        }
    }
    if (checks.acyclic_required && !checks.found.empty()) {
        checks.passed = false;
        const auto& witness = checks.found.front().witness;
        std::cerr << prefix << "--acyclic failed. Cycle";
        for (std::size_t i = 0; i < witness.size(); ++i) {
            if (i == 12 && witness.size() > 14) {
                std::cerr << " -> ...";
                i = witness.size() - 1;
            }
            std::cerr << (i ? " -> " : " ") << std::quoted(graph.nodes[witness[i]].id);
        }
        std::cerr << '\n';
    }
    if (checks.optimal_required && !layout.optimal) {
        checks.passed = false;
        std::cerr << prefix << "--require-optimal failed. Minimum not certified for "
                  << layout.crossings_after << " crossing" << (layout.crossings_after == 1 ? "" : "s")
                  << " with exact budget " << layout.search.budget << '\n';
    }
    if (checks.max_route_cost && static_cast<std::uint64_t>(meta.selection.distance) > *checks.max_route_cost) {
        checks.passed = false;
        std::cerr << prefix << "--max-route-cost failed. Found " << meta.selection.distance
                  << ", limit " << *checks.max_route_cost << '\n';
    }
    if (checks.min_disjoint && meta.route->links.paths.size() < *checks.min_disjoint) {
        checks.passed = false;
        const auto& links = meta.route->links;
        std::cerr << prefix << "--min-disjoint failed. Found " << links.paths.size()
                  << ", minimum " << *checks.min_disjoint;
        if (!links.cut.empty())
            std::cerr << ". Minimum cut includes " << std::quoted(links.cut.front().first)
                      << " -> " << std::quoted(links.cut.front().second);
        std::cerr << '\n';
    }
    if (checks.min_node_disjoint && meta.route->nodes.paths.size() < *checks.min_node_disjoint) {
        checks.passed = false;
        const auto& nodes = meta.route->nodes;
        std::cerr << prefix << "--min-node-disjoint failed. Found " << nodes.paths.size()
                  << ", minimum " << *checks.min_node_disjoint;
        if (!nodes.cut_nodes.empty())
            std::cerr << ". Interior cut includes " << std::quoted(nodes.cut_nodes.front());
        if (nodes.direct_link) std::cerr << ". Includes the direct route";
        std::cerr << '\n';
    }
    if (checks.max_crossings && layout.crossings_after > *checks.max_crossings) {
        checks.passed = false;
        std::cerr << prefix << "--max-crossings failed. Found " << layout.crossings_after
                  << ", limit " << *checks.max_crossings << '\n';
    }
    if (checks.needs_peaks()) {
        // Local caps describe the finished drawing, even when a collapsed
        // overview bundles several original links into one visible arrow.
        checks.peaks = rankline::crossing_peaks(meta.details.value());
        const auto& edge = checks.peaks.edge;
        if (checks.max_edge_crossings && edge.count > *checks.max_edge_crossings) {
            checks.passed = false;
            const auto [u, v] = displayed.edges.at(edge.index);
            std::cerr << prefix << "--max-edge-crossings failed. Found " << edge.count
                      << ", limit " << *checks.max_edge_crossings << ". Edge " << edge.index
                      << " (zero-based) " << std::quoted(displayed.nodes[u].id) << " -> "
                      << std::quoted(displayed.nodes[v].id) << '\n';
        }
        const auto& boundary = checks.peaks.boundary;
        if (checks.max_boundary_crossings && boundary.count > *checks.max_boundary_crossings) {
            checks.passed = false;
            std::cerr << prefix << "--max-boundary-crossings failed. Found " << boundary.count
                      << ", limit " << *checks.max_boundary_crossings << ". Boundary " << boundary.index
                      << " (zero-based) between layers " << boundary.index << " and "
                      << boundary.index + 1 << '\n';
        }
    }
}

void validate_movement(rankline::Metadata& meta, const Options& opt) {
    auto& checks = meta.movement_checks;
    checks = opt.movement_checks;
    const auto& movement = *meta.movement;
    if (checks.max_reversed_pairs && movement.inversions > *checks.max_reversed_pairs) {
        checks.passed = false;
        const auto& pair = movement.witness.value();
        std::cerr << "rankline: --max-reversed-pairs failed. Found " << movement.inversions
                  << ", limit " << *checks.max_reversed_pairs << ". "
                  << std::quoted(pair.first) << " preceded " << std::quoted(pair.second)
                  << " in the baseline and now follows it\n";
    }
    if (checks.max_layer_moves && movement.moved_layers.size() > *checks.max_layer_moves) {
        checks.passed = false;
        const auto& move = movement.moved_layers.front();
        std::cerr << "rankline: --max-layer-moves failed. Found " << movement.moved_layers.size()
                  << ", limit " << *checks.max_layer_moves << ". " << std::quoted(move.id)
                  << " changed layer from " << move.before << " to " << move.after << " (zero-based)\n";
    }
}

// The route is analyzed at selection time. Map its required IDs onto the
// final set of edges only after optional shortcut removal renumbers them.
void mark_required(rankline::Drawing& view) {
    auto& info = *view.meta.route;
    const auto& graph = view.graph;
    auto& marks = info.required;
    marks.nodes.resize(graph.nodes.size());
    marks.paths.resize(graph.edges.size());
    for (const auto& id : info.facts.required_nodes)
        marks.nodes[rankline::node_index(graph, id)] = true;
    for (const auto& [a, b] : info.facts.required_edges) {
        const rankline::Edge edge{rankline::node_index(graph, a), rankline::node_index(graph, b)};
        auto it = std::lower_bound(graph.edges.begin(), graph.edges.end(), edge);
        if (it == graph.edges.end() || *it != edge)
            throw std::logic_error("a required route edge was removed");
        marks.paths[it - graph.edges.begin()] = true;
    }
}

void prepare(rankline::Drawing& current, rankline::Drawing& base, const Options& opt) {
    const auto each = [&](auto transform) {
        transform(current);
        if (opt.baseline.empty()) return;
        try {
            transform(base);
        } catch (const runtime_error& error) {
            throw runtime_error("baseline " + opt.baseline + ": " + error.what());
        }
    };
    const auto explain = [&](rankline::Drawing& view, const rankline::Graph& route) {
        if (!opt.explain_route) return;
        auto& info = view.meta.route.emplace();
        info.facts = rankline::route_facts(route);
        info.links = rankline::link_disjoint(route);
        info.nodes = rankline::node_disjoint(route);
    };
    const auto reduce = [&](rankline::Drawing& view) {
        view.meta.reduction = rankline::reduce_transitive(view.graph, opt.keep_labeled);
    };

    // Highlighting never affects layout. Query the graph that supplies the
    // visible paths, so a removed shortcut cannot be the only marked route.
    if (opt.highlight && opt.reduce) each(reduce);
    if (opt.context) {
        const auto select_changes = [&](rankline::Graph& before, rankline::Graph& after) {
            rankline::change_context(before, base.meta.selection, after, current.meta.selection, *opt.context);
        };
        if (opt.highlight) {
            auto before = base.graph, after = current.graph;
            select_changes(before, after);
            base.meta.highlight = rankline::highlight(base.graph, before);
            current.meta.highlight = rankline::highlight(current.graph, after);
        } else {
            select_changes(base.graph, current.graph);
        }
    } else {
        each([&](rankline::Drawing& view) {
            auto& selection = view.meta.selection;
            selection = opt.selection;
            if (opt.highlight) {
                auto subset = view.graph;
                rankline::select(subset, selection);
                view.meta.highlight = rankline::highlight(view.graph, subset);
                explain(view, subset);
            } else {
                rankline::select(view.graph, selection);
                explain(view, view.graph);
            }
            if (!opt.via.empty())
                selection.witness = rankline::corridor_witness(selection.analysis.value(), opt.via, opt.via_to);
        });
    }
    if (!opt.highlight && opt.reduce) each(reduce);
    if (opt.explain_route) each(mark_required);
    if (opt.collapse) each([](rankline::Drawing& view) {
        auto& meta = view.meta;
        meta.overview = rankline::collapse_cycles(view.graph);
        if (meta.highlight) rankline::collapse_highlight(*meta.highlight, *meta.overview, view.graph);
        if (meta.route) rankline::collapse_highlight(meta.route->required, *meta.overview, view.graph);
    });
}

// Read one immutable copy of the rules even when both revisions are drawn.
// Named pipes and files changed during rendering cannot yield different rules.
string order_source(const string& path) {
    if (path.empty()) return {};
    std::ifstream file(path, std::ios::binary);
    if (!file) throw runtime_error("cannot read order file " + path);
    string bytes;
    char buffer[16384];
    while (file) {
        file.read(buffer, sizeof(buffer));
        bytes.append(buffer, static_cast<std::size_t>(file.gcount()));
        if (bytes.size() > 8 * 1024 * 1024) throw runtime_error(path + ": input exceeds 8 MiB");
    }
    if (file.bad() || !file.eof()) throw runtime_error("cannot read order file " + path);
    return bytes;
}

rankline::Placement placement(const rankline::Metadata& meta, const Options& opt) {
    return {opt.port_gap.value_or(12), opt.wrap.value_or(0),
            meta.paired ? std::nullopt : opt.viewport,
            meta.comparison && !meta.paired ? meta.comparison->header_height() : 0,
            opt.spacing.value_or(rankline::Spacing::normal)};
}

void analyze(rankline::Drawing& view, const Options& opt, const string& order_text) {
    const auto& graph = view.graph;
    auto& meta = view.meta;
    auto& result = view.result;
    auto& scene = view.scene;
    meta.checks = opt.checks;
    if (opt.context && meta.comparison && !opt.highlight) {
        auto& diff = *meta.comparison;
        diff.context_hops = *opt.context;
        diff.context_anchor = !meta.selection.anchor.empty();
        diff.context_full = meta.selection.seeds.empty() && !diff.context_anchor;
    }
    meta.show_search = opt.budget.has_value() || opt.checks.optimal_required || opt.lower_bound;
    meta.show_geometry = opt.geometry;
    scene.direction = opt.direction.value_or(graph.direction);
    // Pure graph conversions need no routing vertices. Keep them usable even
    // for graphs whose complete layout would exceed the routing limit.
    if (opt.type == Output::svg || opt.type == Output::report || opt.type == Output::order
        || opt.stats || !opt.report.empty()
        || (opt.type != Output::changes && !opt.corridor_output()
            && scene.direction == rankline::Direction::automatic)) {
        std::vector<rankline::Edge> before, peers;
        const auto indices = [&](const string& a, const string& b) {
            const int u = rankline::node_index(graph, a);
            const int v = rankline::node_index(graph, b);
            return rankline::Edge{u, v};
        };
        const auto add_pair = [&](const string& a, const string& b) { before.push_back(indices(a, b)); };
        const auto share = [&](const string& a, const string& b) { peers.push_back(indices(a, b)); };
        for (const auto& [a, b] : opt.before) add_pair(a, b);
        for (const auto& [a, b] : opt.same_layer) share(a, b);
        if (!opt.order_file.empty()) {
            std::istringstream file(order_text);
            try {
                if (opt.reuse_order) meta.saved = rankline::read_saved_order(file, graph);
                else rankline::read_order(file, add_pair, share);
            } catch (const runtime_error& e) {
                throw runtime_error(opt.order_file + ": " + e.what());
            }
        }
        if (meta.saved) {
            const auto& pairs = meta.saved->layer_pairs;
            peers.insert(peers.end(), pairs.begin(), pairs.end());
        }
        const std::vector<std::vector<int>> no_chains;
        try {
            result = rankline::layout(static_cast<int>(graph.nodes.size()), graph.edges, opt.passes,
                                      opt.budget.value_or(rankline::default_exact_budget), before,
                                      meta.saved ? meta.saved->chains : no_chains, opt.sift_radius.value_or(0),
                                      opt.compact, peers, opt.sift_starts.value_or(1), opt.shorten_cycles);
        } catch (const rankline::LayerConflict& conflict) {
            std::ostringstream message;
            message << conflict.what() << ". Forced cycle includes ";
            for (std::size_t i = 0; i < conflict.links.size() && i < 4; ++i) {
                if (i) message << ", ";
                const auto [u, v] = conflict.links[i];
                message << std::quoted(graph.nodes[u].id) << " -> " << std::quoted(graph.nodes[v].id);
            }
            if (conflict.links.size() > 4) message << " and " << conflict.links.size() - 4 << " more";
            throw runtime_error(message.str());
        }
        if (!opt.automatic_wrap())
            scene = rankline::place(graph, result, scene.direction, placement(meta, opt));
    }

    if (opt.explain || meta.checks.needs_peaks())
        meta.details = rankline::crossing_details(result, opt.crossing_pairs.value_or(0),
                                                  opt.crossing_offset.value_or(0));
    if (opt.lower_bound) {
        meta.bound = rankline::crossing_bound(result);
        if (meta.bound->total() == result.crossings_after) result.optimal = true;
    }
}

rankline::Panels fit_pair(rankline::Drawing& before, rankline::Drawing& after, const Options& opt) {
    const auto& l = before.scene;
    const auto& r = after.scene;
    const auto choice = rankline::choose_panels({l.width, l.height}, {r.width, r.height},
                                                l.alternate_size, r.alternate_size,
                                                after.meta.comparison->header_height(), opt.viewport);
    const auto flip = [&](rankline::Drawing& drawing) {
        using rankline::Direction;
        auto& scene = drawing.scene;
        const auto size = scene.alternate_size.value();
        const auto direction = scene.direction == Direction::tb ? Direction::lr : Direction::tb;
        // Recreate only the winning alternate geometry. No SCC, ordering or
        // crossing work is repeated, and rejected scenes are never cached.
        scene = rankline::place(drawing.graph, drawing.result, direction, placement(drawing.meta, opt));
        if (scene.width != size.width || scene.height != size.height)
            throw std::logic_error("inconsistent panel dimensions");
    };
    if (choice.flip_before) flip(before);
    if (choice.flip_after) flip(after);
    return choice.panels;
}

// Select one width for a single diagram or both comparison panels. Keep
// only dimensions for rejected choices and render the winning width once.
std::optional<rankline::Panels> finish_layout(std::optional<rankline::Drawing>& prior,
                                              rankline::Drawing& current, const Options& opt) {
    if (!opt.automatic_wrap()) {
        if (prior) return fit_pair(*prior, current, opt);
        return std::nullopt;
    }
    const auto input = [&](const rankline::Drawing& d) {
        return rankline::WrapInput{d.graph, d.result, d.scene.direction, placement(d.meta, opt)};
    };
    const auto after = input(current);
    const auto plan = prior
        ? rankline::choose_width(input(*prior), *opt.viewport, &after, current.meta.comparison->header_height())
        : rankline::choose_width(after, *opt.viewport);
    Options chosen = opt;
    if (plan.choice.columns) chosen.wrap = plan.choice.columns;
    else chosen.wrap.reset();
    const auto draw = [&](rankline::Drawing& d) {
        d.scene = rankline::place(d.graph, d.result, d.scene.direction, placement(d.meta, chosen));
    };
    if (prior) draw(*prior);
    draw(current);
    std::optional<rankline::Panels> pair;
    rankline::Viewport canvas{current.scene.width, current.scene.height};
    if (prior) {
        pair = fit_pair(*prior, current, chosen);
        canvas = {pair->width, pair->height};
        prior->scene.wrap_search = plan.choice;
    }
    if (rankline::fit_cost(canvas, *opt.viewport) != plan.cost)
        throw std::logic_error("measured wrap scale differs from drawn scale");
    current.scene.wrap_search = plan.choice;
    return pair;
}

void wrap_statistics(const rankline::Scene& scene) {
    if (scene.wrap_search) {
        const auto& search = *scene.wrap_search;
        std::cerr << ", automatic wrap ";
        if (search.columns) std::cerr << search.columns << " columns";
        else std::cerr << "default widths";
        std::cerr << ", " << search.measured << " settings measured";
    }
}

void statistics(const rankline::Drawing& view) {
    const auto& graph = view.graph;
    const auto& meta = view.meta;
    const auto& result = view.result;
    const auto& selection = meta.selection;
    const auto& reduction = meta.reduction;
    const auto plural = [](std::size_t count) { return count == 1 ? "" : "s"; };
    std::cerr << graph.nodes.size() << " node" << plural(graph.nodes.size()) << ", "
              << graph.edges.size() << " edge" << plural(graph.edges.size()) << ", "
              << result.components.size() << " SCC" << plural(result.components.size()) << ", "
              << result.layers.size() << " layer" << plural(result.layers.size())
              << ", crossings " << result.crossings_before << " -> "
              << result.crossings_after;
    if (meta.comparison && (!meta.paired || meta.comparison->view == rankline::View::after)) {
        std::cerr << ", ";
        describe_changes(std::cerr, *meta.comparison);
        if (meta.comparison->view == rankline::View::before) std::cerr << ", baseline view";
    }
    if (meta.movement) {
        const auto& move = *meta.movement;
        std::cerr << ", " << move.moved_layers.size() << " node" << plural(move.moved_layers.size()) << " moved layers"
                  << ", " << move.inversions << " of " << move.comparable_pairs << " pairs reversed";
    }
    if (meta.saved) {
        const auto& saved = *meta.saved;
        std::cerr << ", matched " << saved.matched << " of " << saved.matched + saved.missing.size()
                  << " saved IDs, reused " << result.reused.size() << " pair" << plural(result.reused.size());
        if (!saved.layer_pairs.empty())
            std::cerr << ", restored " << saved.layer_pairs.size() << " same-layer pair"
                      << plural(saved.layer_pairs.size());
    }
    wrap_statistics(view.scene);
    if (meta.details && meta.details->pairs) {
        const auto& page = *meta.details->pairs;
        std::cerr << ", " << page.items.size() << " crossing pair" << plural(page.items.size())
                  << " from offset " << page.offset << ", " << page.remaining << " remaining";
    }
    if (meta.checks.max_edge_crossings)
        std::cerr << ", edge peak " << meta.checks.peaks.edge.count;
    if (meta.checks.max_boundary_crossings)
        std::cerr << ", boundary peak " << meta.checks.peaks.boundary.count;
    if (meta.checks.label_size) {
        std::cerr << ", smallest label font ";
        write_label_size(std::cerr, *meta.checks.label_size);
    }
    if (view.scene.spacing != rankline::Spacing::normal)
        std::cerr << ", " << rankline::name(view.scene.spacing) << " spacing";
    if (!result.layer_groups.empty())
        std::cerr << ", " << result.layer_groups.size() << " same-layer group" << plural(result.layer_groups.size());
    if (result.cycle_span)
        std::cerr << ", cycle span " << result.cycle_span->before << " -> " << result.cycle_span->after;
    if (result.compaction) {
        const auto& ranks = *result.compaction;
        std::cerr << ", routing vertices " << ranks.routing_before << " -> " << ranks.routing_after
                  << ", " << ranks.moved_components << " SCC" << plural(ranks.moved_components)
                  << " moved to later layers";
    }
    if (result.sifting.radius) {
        const auto& sift = result.sifting;
        const auto removed = sift.crossings_before - result.crossings_after;
        std::cerr << ", sift radius " << sift.radius << ", " << sift.trials << " trial" << plural(sift.trials)
                  << ", " << sift.moves << " move" << plural(sift.moves) << ", "
                  << removed << " crossing" << plural(removed) << " removed by sifting";
        if (sift.starts > 1) {
            std::cerr << ", " << sift.runs.size() << " of " << sift.starts << " starts";
            if (sift.winner) std::cerr << ", best start " << sift.winner;
        }
    }
    if (meta.show_search) {
        std::cerr << ", exact work " << result.search.work << " of " << result.search.budget
                  << (result.optimal ? ", optimal" : ", minimum unproven");
    }
    if (meta.bound) {
        const auto bound = meta.bound->total();
        std::cerr << ", lower bound " << bound << ", bound gap " << result.crossings_after - bound;
    }
    if (meta.details) {
        const auto& edges = meta.details->edges;
        const auto involved = std::count_if(edges.begin(), edges.end(),
            [](const rankline::Counts& n) { return n.after > 0; });
        std::cerr << ", " << involved << " edge" << plural(involved) << " involved in crossings";
    }
    if (meta.highlight) {
        const auto count = [](const auto& mask) { return std::count(mask.begin(), mask.end(), true); };
        std::cerr << ", highlighted " << count(meta.highlight->nodes) << " of " << graph.nodes.size()
                  << " nodes and " << count(meta.highlight->paths) << " of " << graph.edges.size() << " edges";
    } else if (selection.mode != rankline::Mode::all) {
        std::cerr << ", selected from " << selection.original_nodes << " node"
                  << plural(selection.original_nodes) << " and "
                  << selection.original_edges << " edge" << plural(selection.original_edges);
    }
    if (reduction) {
        std::cerr << ", removed " << reduction->removed.size() << " transitive edge"
                  << plural(reduction->removed.size());
        if (reduction->retained_labeled) {
            std::cerr << ", kept " << reduction->retained_labeled << " labeled shortcut"
                      << plural(reduction->retained_labeled);
        }
    }
    if (meta.overview) {
        const auto& info = *meta.overview;
        std::cerr << ", collapsed " << info.cycles << " cyclic group" << plural(info.cycles)
                  << " from " << info.original.nodes.size() << " node" << plural(info.original.nodes.size())
                  << " and " << info.original.edges.size() << " edge" << plural(info.original.edges.size());
    }
    if (meta.route) {
        const auto& facts = meta.route->facts;
        std::cerr << ", required on every route " << facts.required_nodes.size() << " node"
                  << plural(facts.required_nodes.size()) << " and " << facts.required_edges.size()
                  << " edge" << plural(facts.required_edges.size())
                  << ", " << facts.branch_nodes.size() << " branch point" << plural(facts.branch_nodes.size())
                  << ", " << meta.route->links.paths.size() << " link-disjoint route"
                  << plural(meta.route->links.paths.size())
                  << ", " << meta.route->nodes.paths.size() << " internally node-disjoint route"
                  << plural(meta.route->nodes.paths.size());
    }
    if (selection.mode == rankline::Mode::changes) {
        if (selection.seeds.empty() && selection.anchor.empty()) std::cerr << ", no local edits";
        else {
            std::cerr << ", change context " << selection.hops << " hop" << plural(selection.hops);
            if (!selection.anchor.empty()) std::cerr << ", anchor " << std::quoted(selection.anchor);
        }
    } else if (selection.mode == rankline::Mode::longest) {
        std::cerr << ", longest paths " << selection.longest_paths << ", component hops "
                  << selection.distance;
    } else if (selection.mode == rankline::Mode::corridor) {
        if (selection.weighted) {
            std::cerr << ", corridor, cheapest paths " << selection.shortest_paths
                      << ", total cost " << selection.distance << ", hops " << selection.min_hops;
            if (selection.max_hops != selection.min_hops) std::cerr << ".." << selection.max_hops;
        } else {
            std::cerr << ", corridor, shortest paths " << selection.shortest_paths
                      << ", distance " << selection.distance;
        }
        if (selection.detour) std::cerr << ", detour " << *selection.detour;
        else std::cerr << ", unlimited detour";
        if (selection.analysis) {
            const auto next = selection.analysis->next_detour;
            std::cerr << ", next detour ";
            if (next < 0) std::cerr << "none";
            else std::cerr << next;
        }
    } else if (selection.mode == rankline::Mode::route && selection.weighted) {
        std::cerr << ", cheapest paths " << selection.shortest_paths << ", total cost " << selection.distance
                  << ", hops " << selection.min_hops;
        if (selection.max_hops != selection.min_hops) std::cerr << ".." << selection.max_hops;
    } else if (selection.mode == rankline::Mode::route) {
        std::cerr << ", shortest paths " << selection.shortest_paths << ", distance "
                  << selection.distance;
    }
}

int run_sheet(const Options& opt, rankline::Graph graph, rankline::Format format, const string& output) {
    rankline::Sheet sheet;
    sheet.automatic = *opt.pack <= 0;
    sheet.title = std::move(graph.title);
    sheet.heading = rankline::heading(sheet.title);
    sheet.heading.viewport = opt.viewport;
    sheet.max_crossings = opt.checks.max_crossings;
    auto components = rankline::pack_graphs(std::move(graph));
    sheet.tiles.reserve(components.size());
    std::vector<rankline::Viewport> sizes;

    // Rank and place each component in its own coordinates. Shared limits
    // belong to the whole sheet. Applying --fit here would scale twice.
    auto local = opt;
    local.viewport.reset();
    local.checks.max_crossings.reset();
    std::size_t budget = opt.budget.value_or(rankline::default_exact_budget);
    std::size_t routing = 0, node_count = 0, edge_count = 0;
    std::uint64_t bound = 0, span_before = 0, span_after = 0;
    for (auto& component : components) {
        auto& tile = sheet.tiles.emplace_back();
        tile.graph = std::move(component);
        rankline::Drawing unused;
        local.budget = static_cast<int>(budget);
        try {
            prepare(tile, unused, local);
            analyze(tile, local, {});
        } catch (const runtime_error& e) {
            throw runtime_error("component " + std::to_string(sheet.tiles.size() - 1) + ": " + e.what());
        }
        tile.meta.show_search = opt.budget.has_value() || opt.checks.optimal_required || opt.lower_bound;
        const auto& result = tile.result;
        if (result.search.reserved > budget) throw std::logic_error("exceeded shared sheet budget");
        budget -= result.search.reserved;
        for (const auto& path : result.paths) routing += path.size() - 2;
        if (routing > 150000) throw runtime_error("packed layout exceeds 150000 routing vertices");
        node_count += tile.graph.nodes.size();
        edge_count += tile.graph.edges.size();
        sheet.before += result.crossings_before;
        sheet.after += result.crossings_after;
        if (tile.meta.bound) bound += tile.meta.bound->total();
        if (result.cycle_span) {
            span_before += result.cycle_span->before;
            span_after += result.cycle_span->after;
        }
        sheet.optimal = sheet.optimal && result.optimal;
    }
    std::optional<rankline::WrapPlan> plan;
    if (opt.automatic_wrap()) {
        std::vector<rankline::WrapInput> inputs;
        inputs.reserve(sheet.tiles.size());
        for (const auto& tile : sheet.tiles)
            inputs.push_back({tile.graph, tile.result, tile.scene.direction, placement(tile.meta, local)});
        plan = rankline::choose_sheet_width(inputs, *opt.pack, sheet.heading.header,
                                            sheet.heading.width, *opt.viewport);
        sheet.heading.wrap_search = plan->choice;
        if (plan->choice.columns) local.wrap = plan->choice.columns;
        else local.wrap.reset();
    }
    sizes.reserve(sheet.tiles.size());
    for (auto& tile : sheet.tiles) {
        if (plan)
            tile.scene = rankline::place(tile.graph, tile.result, tile.scene.direction, placement(tile.meta, local));
        sizes.push_back({tile.scene.width, tile.scene.height});
    }
    sheet.grid = rankline::arrange_sheet(sizes, *opt.pack, sheet.heading.header, sheet.heading.width, opt.viewport);
    const rankline::Viewport canvas{sheet.grid.width, sheet.grid.height};
    if (plan && rankline::fit_cost(canvas, *opt.viewport) != plan->cost)
        throw std::logic_error("measured sheet scale differs from drawn scale");
    for (std::size_t i = 0; i < sheet.tiles.size(); ++i) {
        validate(sheet.tiles[i], canvas, opt.viewport, static_cast<int>(i));
        if (!sheet.tiles[i].meta.checks.passed) sheet.passed = false;
    }
    if (sheet.max_crossings && sheet.after > *sheet.max_crossings) {
        sheet.passed = false;
        std::cerr << "rankline: --max-crossings failed. Found " << sheet.after
                  << " across components, limit " << *sheet.max_crossings << '\n';
    }
    const auto report = [&](std::ostream& out) { rankline::write_sheet_report(out, sheet); };
    const auto primary = [&](std::ostream& out) {
        if (opt.type == Output::report) report(out);
        else rankline::draw_sheet(out, sheet, opt.style);
    };
    rankline::write_outputs(output, opt.report, primary, report);
    if (opt.stats) {
        const auto rows = sheet.grid.rows();
        std::cerr << node_count << " node" << (node_count == 1 ? "" : "s")
                  << ", " << edge_count << " edge" << (edge_count == 1 ? "" : "s")
                  << ", " << sheet.tiles.size() << " component" << (sheet.tiles.size() == 1 ? "" : "s");
        if (sheet.grid.row_lengths.empty())
            std::cerr << ", grid " << sheet.grid.columns << 'x' << rows;
        else
            std::cerr << ", flow " << rows << " row" << (rows == 1 ? "" : "s");
        std::cerr << ", crossings " << sheet.before << " -> " << sheet.after;
        if (opt.budget || opt.lower_bound || opt.checks.optimal_required)
            std::cerr << (sheet.optimal ? ", optimal" : ", minimum unproven");
        if (opt.lower_bound) std::cerr << ", lower bound " << bound;
        if (opt.shorten_cycles) std::cerr << ", cycle span " << span_before << " -> " << span_after;
        wrap_statistics(sheet.heading);
        const rankline::LabelSize* smallest = nullptr;
        std::uint64_t edge_peak = 0, boundary_peak = 0;
        for (const auto& tile : sheet.tiles) {
            const auto& checks = tile.meta.checks;
            edge_peak = std::max(edge_peak, checks.peaks.edge.count);
            boundary_peak = std::max(boundary_peak, checks.peaks.boundary.count);
            if (checks.label_size && (!smallest || checks.label_size->base_px < smallest->base_px))
                smallest = &*checks.label_size;
        }
        if (opt.checks.max_edge_crossings) std::cerr << ", edge peak " << edge_peak;
        if (opt.checks.max_boundary_crossings) std::cerr << ", boundary peak " << boundary_peak;
        if (smallest) {
            std::cerr << ", smallest label font ";
            write_label_size(std::cerr, *smallest);
        }
        if (opt.format == rankline::Format::automatic) std::cerr << ", input " << rankline::name(format);
        std::cerr << '\n';
        if (!std::cerr.flush()) throw runtime_error("cannot write statistics to standard error");
    }
    return sheet.passed ? 0 : 3;
}

int run(const Options& opt) {
    using rankline::View;
    const string output = opt.checks.enabled ? string{} : opt.output;
    rankline::check_paths(opt.input, output, opt.report, opt.order_file, opt.baseline);
    rankline::Drawing current;
    rankline::Format current_input{}, baseline_input{};
    current.graph = read_graph(opt.input, opt.format, current_input);
    if (opt.pack) return run_sheet(opt, std::move(current.graph), current_input, output);
    rankline::Drawing base;
    const auto base_format = opt.base_format ? opt.base_format : opt.format;
    if (!opt.baseline.empty())
        base.graph = read_graph(opt.baseline, base_format, baseline_input, "--base-format");
    prepare(current, base, opt);
    std::optional<rankline::Drawing> prior;
    if (!opt.baseline.empty()) {
        const auto side = opt.compare_view.value_or(View::after);
        if (side == View::before) {
            base.meta.comparison = rankline::compare(base.graph, current.graph, View::before);
            current = std::move(base);
        } else {
            current.meta.comparison = rankline::compare(base.graph, current.graph, View::after);
            // A standalone changes document requires no view or routing.
            if (side == View::both && (opt.type != Output::changes || opt.stats || !opt.report.empty())) {
                base.meta.comparison = rankline::compare(base.graph, current.graph, View::before);
                base.meta.paired = current.meta.paired = true;
                prior.emplace(std::move(base));
            } else if (opt.align_order) {
                prior.emplace(std::move(base));
            }
        }
    }
    const auto order_text = order_source(opt.order_file);
    const auto layout_view = [&](rankline::Drawing& drawing, const Options& settings, bool baseline) {
        try {
            analyze(drawing, settings, order_text);
        } catch (const runtime_error& error) {
            if (opt.baseline.empty()) throw;
            throw runtime_error(string(baseline ? "baseline layout: " : "current layout: ") + error.what());
        }
    };
    if (prior) {
        if (prior->meta.paired) {
            layout_view(*prior, opt, true);
        } else {
            // The old graph supplies ordering only. Conditions and reporting
            // options apply to the requested current view.
            auto anchor = opt;
            anchor.type = Output::order;
            anchor.checks = {};
            anchor.explain = anchor.lower_bound = anchor.geometry = anchor.stats = false;
            anchor.report.clear();
            layout_view(*prior, anchor, true);
        }
        if (opt.align_order)
            current.meta.saved = rankline::alignment(prior->graph, prior->result, current.graph);
        if (!prior->meta.paired) prior.reset();
    }
    layout_view(current, opt, opt.compare_view == View::before);
    if (prior) {
        current.meta.movement = rankline::stability(prior->graph, prior->result, current.graph, current.result);
        if (opt.align_order && current.meta.movement->inversions)
            throw std::logic_error("aligned layout contains a reversed pair");
    }

    const auto& graph = current.graph;
    const auto& meta = current.meta;
    const auto& result = current.result;
    const auto& scene = current.scene;
    const auto pair = finish_layout(prior, current, opt);
    // A malformed second layout is an input failure. Do not emit a partial
    // set of gate failures for a comparison that could not be produced.
    const rankline::Viewport canvas = pair ? rankline::Viewport{pair->width, pair->height}
                                           : rankline::Viewport{scene.width, scene.height};
    if (prior) validate(*prior, canvas, opt.viewport);
    validate(current, canvas, opt.viewport);
    if (prior) validate_movement(current.meta, opt);
    const auto report = [&](std::ostream& out) {
        if (pair) return rankline::write_pair_report(out, *prior, current, *pair, opt.viewport);
        return rankline::write_report(out, graph, result, scene, meta);
    };
    const auto write = [&](std::ostream& out) {
        switch (opt.type) {
            case Output::svg:
                if (pair) return rankline::draw_pair(out, *prior, current, *pair, opt.viewport, opt.style);
                return rankline::draw_svg(out, graph, result, scene, meta, opt.style);
            case Output::report: return report(out);
            case Output::corridor: return rankline::write_corridor(out, meta.selection);
            case Output::walk: return rankline::write_walk(out, meta.selection);
            case Output::changes: return rankline::write_changes(out, *meta.comparison);
            case Output::order: return rankline::write_order(out, graph, result);
            case Output::rank: return rankline::write_rank(out, graph, scene.direction);
            case Output::dot: return rankline::write_dot(out, graph, scene.direction);
            case Output::json: return rankline::write_graph_json(out, graph, scene.direction);
            case Output::csv: return rankline::write_csv(out, graph, scene.direction);
        }
    };
    rankline::write_outputs(output, opt.report, write, report);
    if (opt.stats) {
        if (prior) {
            std::cerr << "before ";
            statistics(*prior);
            std::cerr << " | after ";
        }
        statistics(current);
        if (opt.format == rankline::Format::automatic)
            std::cerr << ", input " << rankline::name(current_input);
        if (!opt.baseline.empty() && base_format == rankline::Format::automatic)
            std::cerr << ", baseline " << rankline::name(baseline_input);
        std::cerr << '\n';
        if (!std::cerr.flush()) throw runtime_error("cannot write statistics to standard error");
    }
    return meta.checks.passed && meta.movement_checks.passed && (!prior || prior->meta.checks.passed) ? 0 : 3;
}

}  // namespace

int main(int argc, char** argv) {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::signal(SIGPIPE, SIG_IGN);
#ifdef SIGXFSZ
    // Surface EFBIG as a normal I/O failure and let staged files unwind.
    std::signal(SIGXFSZ, SIG_IGN);
#endif
    try {
        auto options = arguments(argc, argv);
        if (!options.help.empty() || options.show_version) {
            if (rankline::message_collision(argc, argv, rankline::Message::information)) return 1;
        }
        if (!options.help.empty()) std::cout << options.help;
        else if (options.show_version) std::cout << version << '\n';
        else return run(options);
        if (!std::cout.flush()) throw runtime_error("cannot write standard output");
        return 0;
    } catch (const Usage& e) {
        if (rankline::message_collision(argc, argv, rankline::Message::usage)) return 1;
        std::cerr << "rankline: " << e.what() << "\nTry 'rankline --help'.\n";
        return 2;
    } catch (const std::exception& e) {
        std::cerr << "rankline: " << e.what() << '\n';
        return 1;
    }
}

