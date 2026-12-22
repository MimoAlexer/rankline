# Release history

## 1.67.1

- Run `rankline --help pack` to try a variable-row example using only the installed executable. The installation tests run the command from the guide and verify the four tiles.
- Check the next useful corridor allowance against every excluded reachable node and arrow in the native reference suite.

## 1.67.0

- [Shorten arrows inside cycles](cycles.md) with `--compact-cycles`. Respect saved and explicit member order rules. Solve groups of up to 12 members exactly.
- Keep cycle witnesses rooted at the least ID and certify crossings against the visible order. Compare [12 and 10,000 stops](benchmark.md#cycle-span-in-1670).

## 1.66.0

- [Connect whole groups in DOT](dot.md#connect-whole-groups) with `{a b} -> {x y}`. Nested groups preserve internal links and labels, and duplicate members count once.
- Compare the [episode archive](../examples/episode.dot) with the [expanded Rank input](../examples/episode.rank) and [73 Graphviz reference cases](dot.md#validate-the-importer).

## 1.65.0

- [Vary the number of components per row](packing.md#vary-the-number-of-tiles-per-row) with `--pack flow`. The CLI maximizes fitted scale among ordered row partitions, with optional automatic wrapping.
- Use the [broadcast example and 1,200-component benchmark](benchmark.md#variable-rows-in-1650) to measure gains of 32.4% and 60.2% over uniform columns.

## 1.64.0

- Use [`--wrap auto` on a packed sheet](packing.md#fit-longer-labels) to choose one width and grid for the final page. Cache each tile up to its next line break.
- Compare [an exhibition checklist on four pages](benchmark.md#sheet-wrapping-in-1640) against 114 width settings. All four pass a 14 px minimum after wrapping.

## 1.63.0

- Arrange disconnected workflows on a single page with [`--pack auto` or a fixed column count](packing.md). Use one fit scale and inspect each component in its own coordinates.
- Check the total crossing count, font size and shared search budget across the page. Compare the scale of [19 and 768 independent workflows](benchmark.md#component-packing-in-1630).

## 1.62.0

- [Export a corridor table or a single walk](corridors.md#query-the-native-cli) directly from the executable. Use `--via-node` or `--via-edge` to reconstruct a cheapest walk and check it against the current allowance.
- Test direct queries on [two 10,000-node fixtures](benchmark.md#native-witness-exports-in-1620), including a graph too large to draw.

## 1.61.0

- [Explain a corridor](corridors.md#trace-a-specific-walk) with the next useful detour allowance, per-item thresholds and reusable shortest-path trees.
- Reconstruct a cheapest walk through a stop or link from a saved report with [`scripts/corridor_walk.py`](../scripts/corridor_walk.py). An unreachable item returns a null walk.

## 1.60.0

- [Add a cost allowance to a corridor](corridors.md#allow-extra-minutes) with `--weighted --detour N`. Recover every eligible link, including returns after the first arrival. The shortest-path count and hop range refer to the cheapest routes.
- Verify cumulative costs at large thresholds with [a 2,400-stage benchmark](benchmark.md#weighted-corridors-in-1600).

## 1.59.0

- [Select directed walk corridors](corridors.md) between endpoints. Use `--detour N` for a bounded allowance above the shortest distance and `--highlight` for context.
- Verify the result with independent walk enumeration and [a 50,000-edge benchmark](benchmark.md#corridor-selection-in-1590).

## 1.58.0

- [Limit crossings per arrow and per boundary](checks.md#limit-crossings-on-one-arrow-or-layer-boundary) with `--check --max-edge-crossings N` and `--max-boundary-crossings N`. Failure messages identify the worst arrow or gap. A report contains the full counts and a deterministic witness.
- Trace the express arrow on [a freight diagram](freight.svg) before and [after optimization](freight-clear.svg).

## 1.57.0

- Get an input example when entering graphs interactively. A recognizable first statement now supplies a parser hint for pipes and files if the default Rank reader fails.
- Read `--help auto` or `--help report` from the installed binary. The [report walkthrough](../README.md#reading-a-layout) traces an edge through its routing point.

## 1.56.0

- [Detect Rank, CSV, JSON or directed DOT](../README.md#detect-the-input-format) in files and pipes with `--input-format auto`. Compare different encodings in the same invocation and confirm the chosen parsers with `--stats`.
- Exercise detection on nonseekable streams, ambiguous identifiers and malformed input. Run `make format-audit` to check every shipped graph and each of its four exports.

## 1.55.0

- Use [`--bridges N`](geometry.md#separate-crossing-arrows) to separate arrows at actual crossings. The gaps preserve transparency, original path data, arrow styles and labels.
- Check overlapping cuts, coincident crossings and painted pixels in all four directions. Compare output size and runtime with [`make bridges-bench`](benchmark.md#svg-bridges-in-1550).

## 1.54.0

- [Mark individual crossings](geometry.md#mark-crossings-in-the-svg) on a single or paired SVG. Inspect arrow names and offsets from the tooltips, with an optional matching report.
- Clarify when `--fit` works in validation mode and how `--direction auto` chooses an orientation on a fixed page.

## 1.53.0

- [Locate crossing pairs](geometry.md#locate-crossings-on-the-page) with `--geometry` in the same order as the report page. Map to fitted pixels with a local Python script, including both panels in a comparison.
- Share the cubic definition with the SVG writer. Verify coordinates against the actual path commands and independent curve calculations at large coordinate values.

## 1.52.0

- [List crossing pairs](ordering.md#list-crossing-pairs) by boundary and path index. Jump directly to the requested range with `--crossing-offset`. Use independent pages in paired comparison reports.
- Verify all small four-node and three-by-three bipartite patterns, repeated pairs and 64-bit offsets. Run [`make pairs-bench`](benchmark.md#crossing-pages-in-1520) on a 50,000-edge diagram.

## 1.51.0

- [Try up to eight starting orders](ordering.md#try-several-starting-orders) with `--sift-starts K`. Keep the earliest best layout and inspect each run without spending any extra exact search budget.
- Verify all eight winners and 5,616 search prefixes, including constraints and early termination. Measure [timings and crossings](benchmark.md#multiple-starts-in-1510) with `make starts-bench`.

## 1.50.0

- [Check label size](checks.md#check-label-size-on-a-fixed-page) with `--check --min-label-px N --fit WxH`. Inspect the exact font size and minimum page for the selected layout even on failure.
- Test both panels at the combined page scale, including generated bundle captions. Verify actual SVG sizes against reports and exact boundaries with 64-bit arithmetic.

## 1.49.0

- Use [`--wrap auto` with `--fit`](geometry.md#choose-a-width-for-the-page) to maximize text scale across default widths and every common width from 8 to 120 columns. Pair it with automatic direction for single or paired diagrams.
- Verify canvas measurements against full placements, compare manual SVGs byte for byte and reproduce [page-size benchmarks](benchmark.md#automatic-wrapping-in-1490) with `make wrap-bench`.

## 1.48.0

- Choose [compact or roomy spacing](geometry.md#space-boxes-and-layers) while keeping labels, arrow contacts and node order. Compare the scale on a fixed-size page.
- Prevent wide turns from grazing caption and cycle outlines, including at normal spacing. Verify 48 painted-stroke cases and audit 3,072 SVGs for crossing agreement.

## 1.47.0

- [Save layer groups](ordering.md#save-an-aligned-group) with `=` alongside ordinary `<` rules. Export both and retain relationships through missing intermediate IDs on revision replay.
- Verify 65,536 saved-group projections, strict and partial replay, order round trips, combined ID and pair limits and the [matinee revision](matinee.svg).

## 1.46.0

- [Align peers across branches](ranks.md#align-nodes-on-one-layer) with repeatable `--same-layer` rules. Keep SCCs intact, allow independent within-layer order and report original links that make a request impossible.
- Support late starts for disconnected branches. Test 14,848 graph and rule combinations, a 5,001-layer case and paired diagrams with compaction.

## 1.45.0

- [Shorten long arrows](ranks.md) with `--compact-ranks`. The exact solver minimizes routing points before the expansion limit and preserves every link and the global layer count.
- Verify least optimal ranks across 4,096 directed graphs and 32,768 forward DAGs. Include a [book workflow](book.svg), saved-order projection, cycle multiplicity and [10,000-node benchmarks](benchmark.md#rank-compaction-in-1450).

## 1.44.0

- [Move whole blocks across multiple neighbors](ordering.md#move-a-block-several-places) with `--sift N`. Two deterministic scans accept only strict improvements and respect SCCs, order rules and saved chains.
- Record trials, moves and savings. Compare ordinary sweeps with sifting on [four benchmark graphs](benchmark.md#block-sifting-in-1440) and verify the crossing counts independently.

## 1.43.0

- [Find routes with independent intermediate stops](costs.md#can-routes-avoid-sharing-stops). Check their maximum count with `--min-node-disjoint` and verify the paths against a minimum set of stops and any direct link.
- Test every subset of intermediate nodes on 3,346 small optimal-route graphs and check 41 CLI queries against independent deletion and distance calculations.

## 1.42.0

- [Certify the maximum number of link-disjoint best routes](costs.md#how-many-routes-can-avoid-sharing-links) with explicit paths and a matching minimum cut. Test both route cost and disjoint count in build scripts.
- Verify directed cuts across 3,346 small DAGs and stress a 9,999-route network. Check alternate input orders, cycles, collapsed bundles and weighted ties.

## 1.41.0

- [Identify required nodes and links](costs.md#find-the-links-shared-by-every-best-route) across every best route. Show double outlines, heavy arrows and original IDs through reduction and cycle collapse.
- Check the linear-time analysis against 21,041 paths on 3,346 small DAGs, deep chains, 50,000 links and independently enumerated weighted and unweighted cases.

## 1.40.0

- Find [all minimum-cost routes](costs.md) with `--route FROM TO --weighted`. Preserve original labels and report the exact number of ties, total cost and minimum and maximum hop counts.
- Verify 102,400 queries on 8,192 small graphs. Add a [10,000-node benchmark](benchmark.md#weighted-routing-in-1400) and check four input formats, large costs, huge counts and invalid labels.

## 1.39.0

- [Highlight a selection in the full drawing](highlights.md). Use it for shortest paths, longest chains, focus neighborhoods or edited regions. Keep geometry, comparisons and validation on the complete graph.
- Map selected objects through SCC collapse and bundled links. Check 29,763 native projections, 56 independent layouts and a 50,000-edge stress case.

## 1.38.0

- [Limit node movement across revisions](checks.md#limit-movement-between-revisions) with two inclusive thresholds. Report a pair of original IDs and both layer indices when their order reverses.
- Verify witness choice across 99,856 small layout pairs, stress a 10,000-node reversal and exercise passing and failing comparisons through the installed CLI.

## 1.37.0

- [Fit both revision panels together](comparison.md#fit-two-graphs-on-a-page) by testing up to eight combinations of reading direction and arrangement. Preserve the independent directions on equal scales.
- Compare dimensions with exact integer arithmetic. Check 131,072 aspect choices, 6,250 paired configurations and independently generated CLI scenarios.

## 1.36.0

- Select [changes and nearby dependencies](comparison.md#show-the-neighborhood-of-an-edit) with `--change-context N`. Preserve edit identity on both sides, report original counts and label the selected scope.
- Make the default current view consistent with `--compare-view after` for validation and graph export. Identify which revision has a layout error before reporting any validation failures.
- Protect file arguments from accidental diagnostic writes even when argument parsing fails. Test append redirects, hard links, help and version output.

## 1.35.0

- [Keep shared nodes in their previous order](comparison.md#keep-the-earlier-node-order) with `--align-order`. Compare the parcel-routing example with and without this option.
- Count layer moves and reversed pairs across revisions. Check 99,856 small cases, a 10,000-node reversal and the equivalence of alignment to explicit snapshot replay.

## 1.34.0

- [Draw two real revisions in one SVG](comparison.md#draw-both-revisions). Choose side by side or stacked to suit the viewport. Keep one scale, one legend and distinct marker references.
- Stream the paired JSON report with offsets, independent layouts and per-view checks. Verify both panels against standalone reports, including geometry, cycles and upper-limit dimensions.

## 1.33.0

- Inspect [removed objects in the earlier graph](comparison.md#inspect-the-earlier-graph) with `--compare-view before`. Compare the original and current labels while preserving the direction of the change list.
- Test baseline filters, cycle checks, order rules, dotted strokes, file formats and the unchanged default view.

## 1.32.0

- [Compare two revisions](comparison.md) by stable IDs across Rank, DOT, CSV and JSON. Mark additions and label changes in SVG. Include old and new labels in a compact JSON change list.
- Add `--check --unchanged`, independent baseline format selection and protected file handling. Verify all 16 input-format combinations, both pipe directions, unrelated ID shifts and all SVG themes and orientations.

## 1.31.0

- Count [crossings forced by order rules](ordering.md#crossings-forced-by-order-rules), including indirect and branching constraints. Avoid double counting rectangle and SCC evidence.
- Certify the [dock example](docks.svg) with zero exact work. Include a [50,000-link benchmark](benchmark.md#ordered-crossings-in-1310) with a closed-form count and independent native and CLI tests.

## 1.30.0

- Split exact search at [layers with a unique legal order](ordering.md#when-rules-fix-an-entire-layer), including multiple fixed blocks. Avoid repeated sweeps on those layers. A movable routing point still prevents a cut.
- Certify four crossings in the [festival relay](relay.svg) with 498 work units. Exercise budget cutoffs, partial constraints, SCCs, independent groups and long links.
- Add `make order-bench` for repeatable measurements, including optional [paired timing](benchmark.md#ordered-feeds-in-1300) of two builds.

## 1.29.0

- [Reuse saved order after a graph change](ordering.md#reuse-order-after-a-graph-change). Retain the order of surviving IDs in each current layer, including across gaps left by removals. Report missing IDs and applied pairs.
- Compare replay on edited graphs with independent projections and verify the [second-show example](second-show.svg) through the installed command.

## 1.28.0

- [Save visible node order](ordering.md#save-and-reuse-node-order) as a small text file with `--output-format order` and reuse it with `--order-file FILE`. Combine chains, comments, quoted IDs and individual `--before` rules.
- Check file aliases before opening the order file. Exercise replay from an installed binary and test selected views, invalid chains and files at the input limits.

## 1.27.0

- Count and enumerate only [legal block orders](ordering.md#how-order-rules-affect-the-budget). A fully specified order on each of two 5,000-node layers now requires just one comparison of their orders.
- Test exact budget cutoffs against independent enumeration, including SCCs, routed links, disconnected groups and wide layers with few choices.

## 1.26.0

- Preserve [same-layer order rules](ordering.md#order-nodes-within-a-layer) throughout heuristic and exact optimization. Reject cyclic, cross-layer and contradictory requests.
- Show the initial legal order and requested pairs in the report. Keep independent groups together when constraints connect them.
- Add the [instrument routing example](pinned.svg) and 123,480 independent checks against constrained brute-force minima.

## 1.25.0

- Recognize crossing constraints between whole SCCs even when individual links do not form a complete rectangle. See the [six-node channel example](ordering.md#connections-between-whole-groups).
- Preserve the required C++17 and header flags when the caller provides custom compiler options. Exercise these overrides in the clean build.
- Include archive extraction instructions and a format hint for CSV, JSON or DOT files that fail default parsing.

## 1.24.0

- Report a [lower bound on interlayer crossings](ordering.md#unavoidable-crossings), including fixed cycle orders and complete two-by-two connections.
- Use a matching lower bound to certify a layout even with zero optimization passes. Record the amount of overlap and the remaining gap on the [assembly example](bound.json).
- Verify the bound across 196,608 four-by-four layouts and a complete graph at the 50,000-edge input limit.

## 1.23.0

- Prefer word breaks in text and use `--wrap N` to adjust the target for node and arrow labels. Preserve common combining marks, paired regional indicators and joined emoji across line breaks.
- Add [concert logistics](geometry.md#text-wrapping), plus tests for width limits, whitespace, explicit line breaks and fitted output in all orientations.

## 1.22.0

- Reserve clear space for labels on arrows inside cycles. Keep captions away from the other arrows' contacts, including both ends of a self-loop.
- Add a [repair approval diagram](geometry.md#keep-cycle-labels-clear) and tests for rounded caption intersections with lines, quadratic turns and cubic connectors.

## 1.21.0

- Include exact [arrow geometry](geometry.md), node contacts, cycle backgrounds and displayed text lines with `--geometry`.
- Emit SVG and report paths from a common writer, with matching coordinates for all four orientations and fitted viewports.

## 1.20.0

- Write the selected graph as [editable text](rank.md) with `--output-format rank`. Preserve direction, Unicode IDs, labels and isolated nodes across all four graph formats.
- Read quoted IDs and an optional `direction` line. Include a [transfer map](../examples/transfer.rank) with numeric codes and accented place names.
- Run every built-in format example through a canonical text round trip using the installed command during `make distcheck`.

## 1.19.0

- Split connected layouts at [fixed layers](ordering.md#fixed-layers) and share the exact budget across all resulting sections. Keep original indices and the whole-graph layout on ties.
- Show the number of sections in search diagnostics. The [dispatch example](dispatch.svg) now reaches its proven minimum of one crossing with 474 work units.

## 1.18.0

- Fit a complete SVG into an exact viewport with `--fit WIDTHxHEIGHT`. Combine with `--direction auto` to maximize text size for the destination.
- Include the logical canvas and an exact rational scale in the [report](slide.json). Center the [drawing](slide.svg), keep its aspect ratio and paint the whole background unless transparent.

## 1.17.0

- Select the union of all longest dependency chains with `--longest`. Count distinct sequences of strongly connected components with arbitrary-precision arithmetic.
- Keep all links on those chains, including parallel group transitions and arrows inside cycles. Include the original graph size, hop count and exact path total in the report.
- Add an [exhibition plan](../examples/exhibition.rank), its [cycle overview](longest.svg) and an independent path enumeration test.

## 1.16.0

- Install one executable with `make install`, including support for `PREFIX` and a staging `DESTDIR`.
- Bundle eight offline help topics in the binary. All four format guides contain equivalent graphs verified as byte-identical SVGs.
- Add `make distcheck` for clean extraction, documentation validation, isolated installation, real command tests and a byte-for-byte source repack.

## 1.15.0

- Read [CSV edge lists and typed graph tables](csv.md), including quoted delimiters, double quotes, embedded line breaks and Unicode.
- Export stable CSV with direction, graph title, node labels, isolated nodes and directed links. Cross-check conversions through JSON, DOT and Python's CSV reader.
- Add a complete [handoff diagram](handoff.svg) and a [short edge list](../examples/transfers.csv).

## 1.14.0

- Assign distinct contacts to incoming, outgoing and feedback arrows, including both ends of each self-loop. Keep contacts clear of rounded corners and move loops away from interlayer stems.
- Adjust minimum spacing with `--port-gap`. Expand a box only when needed to fit the requested spacing. Preserve crossing counts and routing IDs.
- Test projected contact positions and outward stem directions on dense cyclic and high-degree graphs in all four orientations.

## 1.13.0

- [Set an exact work cap](ordering.md#control-exact-search) and inspect reservations, executed work and proof type in the report.
- Enforce `--check --require-optimal` separately from crossing caps and cycle checks.
- Schedule independent exact searches by increasing cost so a larger budget cannot displace smaller solutions. Keep display order unchanged.

## 1.12.0

- [Explain crossings](ordering.md#diagnose-crossings) in the SVG and layout report. Identify participating arrows, their counts and an example pair at every affected boundary.
- Compare all 49,961 path counts in an analytic 2,265,420,000-crossing graph. Check repeated pairs across long routes and all 512 three-by-three bipartite graphs.

## 1.11.0

- Improve [disconnected graph ordering](ordering.md) by combining independent solutions under a single exact-search budget.
- Certify a global minimum when each part is exact. Keep the whole-graph result on ties and preserve zero-pass ordering.
- Test interleaved node IDs, long edges, cyclic groups and unavoidable crossings. Add a 3,600-node disconnected benchmark.

## 1.10.0

- [Collapse cyclic groups](overview.md) to summary boxes with a complete per-edge mapping in the layout report. Preserve original cycle witnesses and check crossings on the visible graph.
- Reject raw and JSON-escaped DEL and C1 control characters consistently.
- Guard files against accidental diagnostic redirection. Return an I/O failure if requested statistics cannot be written.

## 1.9.0

- [Reduce transitive links](reduction.md) between strongly connected components before routing, optionally keeping all labeled edges.
- Explain each removed link in the report, including its original label and an alternate first hop.
- Validate both policies across all 65,536 directed four-node graphs. Benchmark a dense 49,770-edge dependency manifest with `make reduction-bench`.

## 1.8.0

- Choose a light, dark or monochrome SVG. Dashed arcs mark feedback edges in monochrome.
- Remove the canvas background with `--transparent` while retaining filled boxes and labels.
- Increase the contrast of the light theme's layer numbers. Tests check text against its background, including every layer guide, and compare all coordinates and JSON between themes.

## 1.7.0

- Stream named outputs through a 64 KiB buffer to keep the entire SVG and report out of memory.
- Reject aliases with redirected regular files as well as collisions between named files.
- Test short writes by limiting one test process, verifying both existing outputs survive, and checking temporary files are removed.

## 1.6.0

- Validate graphs in build scripts with `--check`, `--acyclic` and `--max-crossings`.
- Include deterministic closed paths for all cyclic components in optional validation reports.
- Compare the witnesses against direct enumeration on all four-node directed graphs, including self-loops.

## 1.5.0

- Read and write [graph JSON](json.md), export DOT and stream a layout report with `--output-format report`.
- Convert or filter graphs without constructing a drawing unless the command requests layout information.
- Test round trips across all input formats, Unicode escapes and a graph too large to expand into routing vertices.

## 1.4.0

- Inspect an induced neighborhood with `--focus`, `--walk` and `--hops`.
- Draw the union of all shortest directed paths with `--route`. Reports include their exact count as a decimal string.
- Verify selected graph geometry against independently generated subsets.

## 1.3.0

- Import a [directed DOT subset](dot.md), including quoted IDs, chain labels and orientation.
- Compare node and edge semantics with an optional local Graphviz reference.
- Audit rendered SVG curves and label placement across 1,024 drawings.

## 1.2.0

- Add an optional label to each directed edge, including self-loops and edges inside strongly connected components.
- Reserve space for labels and route neighboring edges through the same interlayer gap.

## 1.1.0

- Choose from four flow directions or fit a 4:3 canvas automatically.
- Report screen-space coordinates for every node.

## 1.0.0

- Render the line-oriented Rankline graph format as deterministic layered SVG.
- Find strongly connected components, route long edges, reduce crossings and certify small optima with bounded dynamic programming.
- Include examples, a reproducible benchmark and independent crossing-count oracles.
