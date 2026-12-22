#include "help.hpp"

namespace rankline {
namespace {

struct Topic {
    std::string_view key;
    std::string_view text;
};

constexpr Topic topics[] = {
    {"", R"(Rankline draws a directed graph as a layered SVG.

Usage: rankline [options] [INPUT]

Input and output
  -o, --output FILE           Write the result to FILE (default stdout)
      --input-format F        Read rank (default), dot, json, csv or auto
      --output-format F       Write svg (default), rank, dot, json, csv, report,
                              order, changes, corridor or walk
      --compare BASE          Compare the current graph with an older one
      --compare-view V        Draw before, after (default), or both
      --change-context N      Show edits and their neighbors within N hops
      --align-order           Keep shared nodes in baseline order on each layer
      --base-format F         Format of BASE (defaults to --input-format)
      --report FILE           Also write layout and crossing counts as JSON
      --geometry              Add paths, ports and text lines to a report
      --stats                 Send a one-line summary to stderr
  -h, --help [TOPIC]          Show this index or a topic below
      --version               Print the native CLI version

Layout
      --pack N                Tile components in N columns, auto or flow
      --compact-ranks         Minimize routing points without adding layers
      --compact-cycles        Shorten internal arcs by ordering SCC members
      --passes N              Crossing reduction sweeps (0..24, default 8)
      --sift N                Try moving blocks up to N slots (0..24, default 0)
      --sift-starts K         Search 1..8 starting orders with positive --sift
      --same-layer A B        Place two nodes on one layer (repeatable)
      --before A B            Order same-layer nodes A before B (repeatable)
      --order-file FILE       Set order with a < b and layers with a = b
      --reuse-order FILE      Keep saved order among surviving same-layer IDs
      --lower-bound           Measure unavoidable crossings (stats, check or report)
      --exact-budget N        Exact work limit (0..5000000, default 250000)
      --explain-crossings     Highlight crossing arrows and detail the counts
      --crossing-pairs N      Include 1..50000 crossing pairs in a report
      --mark-crossings N      Ring up to N crossings in the SVG (1..50000)
      --bridges N             Separate up to N crossings by small gaps (SVG)
      --crossing-offset O     Skip O final pairs first (default 0)
      --direction D           tb (default), bt, lr, rl or auto
                              Auto targets 4:3 or the best scale with --fit
      --fit WIDTHxHEIGHT      Fit into an exact SVG size, e.g. 1280x720
      --wrap N                Label columns (8..120) or auto with --fit
      --port-gap N            Minimum contact spacing (10..48, default 12)
      --spacing S             compact, normal (default) or roomy
      --theme T               SVG theme light (default), dark or mono
      --transparent           Omit the SVG canvas background

Choose at most one filter
      --focus ID              Show a neighborhood
      --hops N                Radius for --focus (0..9999, default 1)
      --walk W                Follow in, out or both (default both)
      --route A B             Show all shortest directed paths from A to B
      --corridor A B          Show links on directed walks from A to B
      --detour N              Allow N extra hops or cost units per walk
      --explain-corridor      Show the next detour and costs through each link
      --via-node ID           Recover a cheapest walk through a stop
      --via-edge A B          Recover one through a specific directed link
      --weighted              Use integer edge labels as route costs
      --explain-route         Identify nodes and links on every cheapest path
      --longest               Show all longest chains of components
      --highlight             Emphasize the selection within the full graph

Simplify after filtering
      --reduce-transitive     Remove shortcuts between components
      --keep-labeled          Protect labeled shortcuts during reduction
      --collapse-cycles       Draw a summary box for each cyclic component

Validation
      --check                 Compute the layout without primary output
      --unchanged             Fail on graph edits (requires --compare)
      --acyclic               Require no cycles, even in an overview
      --max-crossings N       Cap the final interlayer crossing count
      --max-edge-crossings N  Cap crossings along any one arrow
      --max-boundary-crossings N
                              Cap crossings between any two adjacent layers
      --min-label-px N        Require a fitted label font of at least N px
      --max-route-cost N      Limit the best route's cost or hop count
      --min-disjoint N        Require N best routes sharing no links
      --min-node-disjoint N   Require N sharing no intermediate stops
      --max-reversed-pairs N  Cap reversed node pairs between two layouts
      --max-layer-moves N     Cap shared nodes that change layer
      --require-optimal       Require a proven crossing minimum

File extensions do not select a format. Use --input-format auto to detect
Rank, DOT, JSON or CSV from the contents of each input, including stdin.
Add --stats to show the detected formats.
Omit INPUT or use - to read stdin. Use -- before a filename starting with -.
Example: printf 'build -> test -> ship\n' | rankline -o build.svg --stats

Help topics
  rank    dot    json    csv    auto    report
  layout  pack   selection  compare    checks  examples
Run rankline --help TOPIC for a guide. Validation conditions need --check.
)"},
    {"auto", R"(Detect a graph from its contents

Use --input-format auto for a file or pipe. Add --stats to see the selected
parser on stderr. The default stays Rank text, regardless of the filename.

  printf 'from,to\norder,ship\n' | rankline --input-format auto -o flow.svg
  rankline --input-format auto current.json --compare old.dot --stats

With --compare each input gets its own parser. Use --base-format F to set
the older graph separately. Only one input may come from stdin.

After a UTF-8 byte order mark, whitespace and leading # lines, look for
  JSON     { or [   (a graph must be an object)
  DOT      digraph, strict, or a / comment
  CSV      a known header field followed by a comma, e.g. "source",target
  Rank     everything else, including digraph -> strict

The selected parser checks the original text. Detection does not turn
comments into valid CSV or JSON. Pick a format explicitly to enforce it.
Use --help rank, dot, json or csv to see a complete graph in each format.
)"},
    {"report", R"(Read a layout report

Write a diagram and a report together
  rankline input.rank -o flow.svg --report layout.json --geometry

Write just the report to stdout
  printf 'a -> b -> c\na -> c\n' | rankline --output-format report

Use --output-format json for graph data that Rankline can import again.
The layout report has coordinates, routing vertices and analysis results.

Read the example above
  nodes       Array sorted by ID. Bounds are [x,y,width,height] in SVG units.
  layers      Ordered node and routing vertex indices in flow direction.
  components  Groups of mutually reachable nodes, including singletons.
  paths       One list per arrow, sorted by source then destination.
  edge_labels Same order as paths. An unlabeled arrow has a null entry.

Indices start at zero. For the example, nodes 0, 1 and 2 are a, b and c.
The shortcut a -> c has path [0,3,2]. Index 3 is a routing vertex because
it is at least the length of nodes. Each skipped layer gets one.

crossings_before and crossings_after count strict order reversals between
adjacent layers. Shared endpoints and internal cycle arcs are excluded.
optimal is true for a proven minimum under the current ranks and rules.
A false value means the minimum is unknown. Set --exact-budget explicitly
for search.proof, or --explain-crossings for per-edge and boundary counts.

Use --geometry for precise paths and text lines. For --compare-view both
each panels[i].layout has local indices and coordinates. Add panels[i].offset
to positions before applying the centered uniform scale from --fit.
For validation, use --check --report checks.json. Exit 3 means a requested
condition failed. The completed report includes checks.passed.
)"},
    {"rank", R"(Rankline text input

Read UTF-8 with one statement per line. Nodes mentioned in edges are implicit.
Use node ID "label" to name a node or declare it in isolation. Bare IDs start
with a letter or underscore and can contain digits, periods and hyphens.
Use double quotes for other IDs such as "120" or "Museum West". Put # before
a comment outside quotes. Inside quotes use \" for a quote and \\ for a
backslash. Labels also support \n and \t. A quoted label after an arrow's
target labels that arrow. A direction line sets tb, bt, lr, rl or auto.
Use --output-format rank to export the selected graph for editing.

Begin example
direction tb
title "Queue review"
node inbox "Inbox"
node review "Review"
node ship "Send"
inbox -> review "Check" -> ship "Ready"
review -> inbox "Retry"
End example

Run rankline input.rank -o result.svg --report result.json
)"},
    {"dot", R"(Directed DOT input

Use --input-format dot with a digraph. Quote names with spaces. Supported
features include strict graphs, numeric IDs, edge chains, comments, labels
and rankdir. Use {a b} -> {x y} for all four links. Anonymous groups may
contain node declarations, edges and nested groups up to 32 levels.
Only outer links get an outer label. Omit named subgraphs, group settings,
ports and HTML labels. Grouped links allow 1000000 candidate pairs in all.

Begin example
digraph review_flow {
  graph [label="Queue review", rankdir=TB]
  inbox [label="Inbox"]
  review [label="Review"]
  ship [label="Send"]
  inbox -> review [label="Check"]
  review -> ship [label="Ready"]
  review -> inbox [label="Retry"]
}
End example

Run rankline --input-format dot input.dot -o result.svg
)"},
    {"json", R"(Graph JSON

Supply --input-format json. Nodes are strings or objects with an id and an
optional label. Edges are arrays [from, to, optional label] or objects with
from, to and an optional label. IDs are strings. Use --output-format json to
export graph data. Use --output-format report for layout analysis.

Begin example
{
  "title": "Queue review",
  "nodes": [
    {"id":"inbox", "label":"Inbox"},
    {"id":"review", "label":"Review"},
    {"id":"ship", "label":"Send"}
  ],
  "edges": [["inbox","review","Check"], ["review","ship","Ready"],
            ["review","inbox","Retry"]]
}
End example

Run rankline --input-format json input.json --output-format dot -o graph.dot
)"},
    {"csv", R"(Graph CSV

Use --input-format csv with a from,to or source,target header. An optional
label column supplies edge captions. Add kind for graph metadata and isolated
nodes. A node's ID goes in from. Commas and line breaks need double quotes.
Double a literal quote inside a quoted field. Preserve all columns on export
with --output-format csv.

Begin example
kind,from,to,label,direction
graph,,,Queue review,tb
node,inbox,,Inbox,
node,review,,Review,
node,ship,,Send,
edge,inbox,review,Check,
edge,review,ship,Ready,
edge,review,inbox,Retry,
End example

Run rankline --input-format csv input.csv --output-format json -o graph.json
)"},
    {"pack", R"(Put independent workflows on a page

Use --pack auto to choose a uniform grid or --pack 3 for three tiles
per row. For mixed-size drawings, --pack flow chooses each row break.
All three keep the same component order, by smallest node ID.

  printf 'a->m\nb->m\nc->m\nd->m\ne->m\nf->m\ng->m\nh->m\np->q\nr->s\nt->u\n' |
    rankline --pack flow --fit 1920x1080 --output-format report

This example gives packing.row_lengths = [1, 3]. The first tile has
eight arrows into m. The three smaller tiles fit on the next row.
Each tiles[i].layout uses local layer and node numbers. Add the tile
offset before applying the single page scale and centering margins.

  rankline input.rank --pack flow --fit 1600x900 --wrap auto -o sheet.svg
  rankline input.rank --pack flow --fit 1600x900 --wrap auto --check --min-label-px 12

Both commands use the same geometry. A failed size check exits 3.
The page shares --exact-budget and --max-crossings. Per-edge and
per-boundary limits run inside each component. See --help layout.
)"},
    {"layout", R"(Ordering and drawing

--direction tb, bt, lr and rl set the reading direction. Auto chooses tb or
lr by proximity to 4:3. With --fit 1280x720 the SVG is centered and scaled
uniformly into that viewport. Each dimension accepts 1 to 1000000 pixels.
With --fit and auto, a single diagram maximizes text size and ties favor tb.
For two graphs the CLI fits both together. See --help compare.
--wrap auto with --fit maximizes rendered text scale across the defaults
and every common width from 8 to 120 columns. Ties favor the defaults,
then the widest common width. Both comparison panels use one setting.
Use --stats or the wrap_search report field to see the winning widths.

--spacing compact brings rows and neighbors closer for a small viewport.
Use --spacing roomy for extra space between branches. Neither option changes
label sizes, ordering, routing counts or the requested arrow contact gap.
--port-gap gives arrow contacts room on crowded nodes. Use --wrap N for both
node and arrow labels. Defaults are 34 and 26 columns. Titles use 52.
Use --theme mono for dashed cycle arcs or --theme dark on a dark slide.
--transparent removes just the backdrop.

--before A B puts A left of B for vertical flow or above B for horizontal
flow. Repeat to combine rules. The IDs must exist on the same visible layer.
By default members of a cycle keep ID order. With --compact-cycles
rules can also constrain the member order within that group. Exact search
charges the budget only for orders that satisfy every rule.

--order-file FILE combines saved rules with --before. Put one chain per
line, e.g. a < b < "Mix 1". Use # for comments and Rank quoting for IDs.
--output-format order saves consecutive pairs for visible nodes. Use it to
preserve their relative order on the next drawing, with routing points free.

Run rankline input.rank --output-format order -o saved.order
    rankline revised.rank --order-file saved.order -o revised.svg

Use a = b = c to put peers on a single layer and a < b to order them.
Write each kind of rule on its own line. Order export saves explicit
groups and visible node order. Keep --compact-ranks when replaying it.

For changed graphs use --reuse-order FILE with disjoint saved order chains.
Layer groups join before dropping missing IDs, so a = gone = b retains a = b.
Rankline drops missing IDs and keeps each chain's order within every current
layer. Reports list missing IDs and reused pairs. Use only one file option.
An explicit --before rule can still add constraints on visible IDs.

Use --pack auto for a page of independent drawings. Each weak component
gets its own layer numbering. Use --pack N to set 1..10000 columns.
Auto compares uniform grids. Use --pack flow to vary row lengths while
keeping the same tile order. Both maximize scale with --fit or a 4:3 page.
For flow, packing.row_lengths lists the size of each row, and columns
is the largest row length. --direction auto is decided per component.
Reports use tiles[i].layout with local indices and tiles[i].offset.
Add --wrap auto with --fit for one shared label width across the grid.
Supply a single unfiltered graph. Ordering files,
--before and --same-layer are unavailable in packed mode. The exact
budget and --max-crossings apply to the whole page. Other limits and
crossing pair pages apply to each component separately.

Rankline keeps each strongly connected component together. It counts pairs
of segments that reverse order across adjacent layers. Shared endpoints and
arcs inside components are excluded. --explain-crossings highlights the
participating arrows and adds per-edge and per-boundary totals to reports.
--crossing-pairs N implies --explain-crossings and lists up to N final pairs
in a requested report. Use --crossing-offset O to skip the first O pairs.
Each item identifies a zero-based boundary and two path indices. These
limits apply to each panel separately in a comparison.
For a visible ring and tooltip, use --mark-crossings N in place of
--crossing-pairs N. Marking requires SVG output. A report is optional.
Example: --mark-crossings 1 --crossing-offset 2 marks the third crossing.
Use --bridges N (1..50000) to interrupt the lower stroke instead. It works
on transparent SVGs. Add --explain-crossings for heavier crossing arrows.
Choose just one of --crossing-pairs, --mark-crossings or --bridges.
--geometry with --report FILE or --output-format report adds exact SVG paths,
node contacts, cycle panels and wrapped text in logical canvas coordinates.
Combine --geometry with --crossing-pairs for the [x,y] coordinates in
geometry.crossing_points. These match the page order and use local canvas
units to three decimal places, before panel offsets and viewport scaling.

--same-layer A B requires two distinct visible nodes. Repeat it to chain
groups. Every member of a cycle moves with its peers. Assigning layers does
not constrain order within a layer. Add --before A B if A must precede B.
A dependency that would force a group after itself is a graph error.

Use --compact-cycles to reduce the sum of member distances along internal
arrows. Each group of 2..12 members gets an exact minimum under its rules.
Larger groups use a deterministic heuristic. The cycle_span report records
these results separately from the interlayer crossing certificate. Keep
the same flag when reusing the order. Do not combine with --collapse-cycles.

Use --compact-ranks to minimize the total number of intermediate routing
points while keeping every edge and the same layer count. Components may
move to later layers. This runs before --before, saved-order projection
and crossing reduction, even at --passes 0. The global routing minimum
does not guarantee fewer crossings or a smaller drawing.

Try --sift 12 on larger graphs. After ordinary reduction, two sweeps test
moving whole blocks by up to 12 slots in either direction. Only moves that
remove crossings are accepted. Reports include the earlier count, trials,
moves and savings. A proven minimum or --passes 0 skips this extra work.
Add --sift-starts 2 to try the initial legal order too. Up to 8 starts
try reversed orders and local block permutations. The best result wins,
with ties favoring the earliest start. Search stops at zero crossings.

--passes 0 preserves the initial order. --exact-budget 0 keeps heuristic
passes while disabling exact enumeration. An explicit budget adds a search
record to the report. A zero count proves optimality at any budget.
A layer with just one legal block order splits the search into independent
sections. This includes layers fully ordered with --before or an order file.
With --lower-bound, complete two-by-two connections, fixed cycle order and
relative order rules can prove a minimum even at --passes 0. A positive gap
alone is inconclusive. The proof avoids counting forced crossings twice.

Run rankline input.rank --explain-crossings --report report.json -o result.svg
)"},
    {"selection", R"(Filter and simplify

Use --focus ID to keep nearby nodes and all links between them. Set --walk
in, out or both. --hops 0 keeps just the selected node and its self-loop.
Use --route A B instead to keep every shortest directed path from A to B.
Each link costs one hop by default. The report counts the paths exactly.
With --weighted, decimal edge labels from 1 through 1000000000 are costs.
An unlabeled link costs 1. All links in the queried graph must have valid
costs. The reported distance is the minimum total cost. Two cheapest routes
may take different numbers of hops. See min_hops and max_hops.

Use --corridor A B to include longer alternatives and retries. Each retained
node or arrow occurs on a directed walk from A to B. Add --detour N to limit
each witness walk to N hops beyond the shortest distance. The union can
contain longer walks. With --detour 0, the selected graph matches --route.
If A and B are the same, the unrestricted corridor is its cycle group.
Add --weighted to use the same costs as --route. A detour of N then allows
up to N extra cost units beyond the least cost. The count and hop range
describe cheapest paths only. See --help report for indices.
Add --explain-corridor with a report or --stats for the next allowance
that would add an item. The report includes all queried nodes and links.
Each extra value is the least detour needed. Null means unreachable.
Indices in corridor_analysis refer to its own nodes array. Follow previous
back to the start and next toward the target for a cheapest witness.

Use --output-format corridor for the analysis tables without layout. Choose
--via-node ID or --via-edge A B to add one witness walk. With --output-format
walk, only that walk is written. Omit --stats and --report to skip layout.
An over-budget walk still gives the cheapest cost and selected=false. A
queried item outside every possible walk gives null walk, cost and extra.

Run rankline input.rank --corridor A B --via-node C --output-format walk

Use --explain-route with --route for the common nodes and links of every
minimum route, in traversal order. Double outlines mark required nodes and
heavy arrows mark required links. The report includes branch points,
maximum sets of routes sharing no links or no intermediate nodes, and the
corresponding minimum cuts.

Use --longest for every chain reaching maximum depth. Each strongly connected
component is one step. The count uses distinct component sequences. Internal
loops and all links implementing a chosen transition remain visible.

After filtering, --reduce-transitive removes shortcuts between components
while preserving reachability. It can change distances. Use --keep-labeled
to keep labeled shortcuts. --collapse-cycles then summarizes feedback groups.
The optional report maps the displayed links back to original endpoints.

Add --highlight to keep the whole graph visible and emphasize the selection.
Geometry, crossings and validation still use the complete drawing. Highlight
queries run after optional shortcut removal and before cycle collapse.
The report contains the highlighted node and path indices, including original
indices when summarized. Use --highlight with --focus, --route,
--corridor, --longest or --change-context.

Run rankline input.rank --focus build --walk out --hops 2 --theme dark
    rankline input.rank --route start finish --highlight -o route.svg
    rankline fares.rank --route start finish --weighted --stats -o fares.svg
)"},
    {"compare", R"(Compare two graph revisions

Run rankline new.rank --compare old.rank -o revisions.svg --report layout.json
    rankline new.rank --compare old.rank --output-format changes > changes.json
    rankline new.rank --compare old.rank --check --unchanged

Use --input-format F for both graphs. --base-format F overrides just BASE.
Only one graph can use stdin. Rankline applies requested filters, reduction
and cycle collapse separately before comparing the two views.

Nodes match by ID. Directed links match by source and destination ID.
A label edit keeps the object. A reversed edge is one removal and one
addition. Input title and direction count too. Drawing overrides do not.
In JSON a null label side means the object is absent. An empty string is
a present edge without a label. Changes are ordered by original string IDs.

The default view shows current objects. Heavy solid strokes mark additions,
dashes mark edits, and the header counts removals. The report's comparison
object includes deleted IDs and old labels. A changes-only export skips
layout. Use --check --unchanged to return 3 if differences are found.

Use --compare-view before to inspect removals and old labels on the baseline.
Dotted strokes mark deleted objects. Layout and graph checks use the chosen
view. The change list always runs from BASE to the current input.

Use --compare-view both for a single SVG with both independent layouts.
--fit WxH chooses a side-by-side or stacked arrangement at one uniform scale.
When a direction is auto, both arrangements and all eligible directions are
tested together. Ties preserve independent directions when possible.
The JSON report includes panel offsets and individual layouts. --check tests
each revision, and --reuse-order projects the same saved order onto each.

Use --change-context N to select edited nodes, endpoints of edited links
and neighbors up to N hops away along either revision, in either direction.
Use 0 to see only the edits and links between those nodes. This selection
precedes reduction or collapse and replaces --focus, --route,
--corridor and --longest.
A title or direction edit alone keeps both graphs complete. A shared anchor
keeps a panel visible when it would otherwise be empty. N can be 0 to 10000.

The paired report counts changes of layer and reversed node pairs. A pair
must share a layer in each revision. A whole row may move together.
Add --align-order to retain the old relative order in the current drawing.
This can increase crossings. Choose --align-order or --reuse-order, never
both. Explicit rules also apply when computing the baseline order.

Run rankline new.rank --compare old.rank --compare-view both --align-order
    rankline new.rank --compare old.rank --compare-view both --fit 1280x720
    rankline new.rank --compare old.rank --compare-view both --check --acyclic
)"},
    {"checks", R"(Validation and exit codes

--check computes the drawing without producing a primary file. Add --report
FILE to inspect the result. Conditions can be combined and require --check.
--unchanged compares the current graph with --compare BASE. See --help compare.
--acyclic rejects directed cycles, including loops inside collapsed groups.
--max-crossings N tests the actual final count. --require-optimal asks for
a proven minimum under the chosen rank and component constraints.
--max-edge-crossings N limits any single arrow across its entire path.
--max-boundary-crossings N limits each gap between consecutive layers.
These caps test the final drawing. Each requested peak appears in --stats
and the report. A tie picks the lowest zero-based index. A zero peak has
no witness. An optimal total need not minimize individual peak counts.
With --fit WxH, --min-label-px N (1..1000000) tests the smallest displayed
node or arrow font at the exact fitted scale. The report gives the minimum
page dimensions for this layout. Both panels must pass on a comparison.
With --route, --max-route-cost N limits the minimum hop count or weighted
cost. --min-disjoint N requires at least N optimal routes that share no
directed links. Use --min-node-disjoint N to prohibit shared intermediate
nodes as well. A direct route counts once. Both counts are zero when the
source equals the destination. A side report includes both certificates.
With --compare BASE --compare-view both, --max-reversed-pairs N limits pairs
that swap relative order, and --max-layer-moves N limits nodes whose layer
number changes. Both allow exact equality. A failed reversal check includes
a witness pair in the combined report.

  0   Success
  1   Input, layout or I/O error
  2   Invalid command line
  3   A requested condition failed. The requested report is still written.

Run rankline input.rank --check --acyclic --max-crossings 0 --report check.json
    rankline input.rank --fit 1280x720 --wrap auto --check --min-label-px 12
    rankline new.rank --compare old.rank --compare-view both --check --max-reversed-pairs 0
)"},
    {"examples", R"(Examples for a POSIX shell

Draw a pipeline with a feedback loop
  printf 'build -> test -> ship\ntest -> build "Retry"\n' |
    rankline --direction lr -o pipeline.svg --report pipeline.json --stats

Convert a table to a graph and draw its outgoing neighborhood
  printf 'from,to\nA,B\nB,C\nA,C\n' |
    rankline --input-format csv --output-format json |
    rankline --input-format json --focus A --walk out -o focus.svg

Check for loops and require a crossing-free layout
  printf 'A -> B -> C\n' | rankline --check --acyclic --max-crossings 0

See rankline --help rank, dot, json or csv for equivalent input examples.
)"}
};

}  // namespace

std::string_view help(std::string_view topic) {
    for (const auto& entry : topics)
        if (topic == entry.key) return entry.text;
    return {};
}

}  // namespace rankline
