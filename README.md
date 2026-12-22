# Rankline

Turn a directed graph into a layered SVG offline. Rankline keeps every node and edge visible by default and groups cycles. Add `--stats` to see how many crossings the layout removed. Shuffling the input statements leaves the SVG and JSON unchanged.

[Build and run](#build-and-run) · [Graph format](#graph-format) · [DOT](docs/dot.md) · [JSON](docs/json.md) · [CSV](docs/csv.md) · [Compare revisions](docs/comparison.md) · [Command reference](#command-reference) · [Reading a layout](#reading-a-layout) · [Ordering](docs/ordering.md) · [Tests and benchmarks](#verify-and-benchmark)

## Build and run

Use a POSIX system with GNU Make and a C++17 compiler that supports `std::filesystem`. This release was built with GCC 14.2 on Linux. The executable works offline and includes its own format parsers and help. The standard tests, benchmarks and packaging also use Python 3.9+ and its standard library. Optional renderer checks use local tools as described [below](#verify-and-benchmark).

If you downloaded a source archive, start in its directory and adjust `release` to match your version. Skip this step if you already have the extracted folder open.

```sh
release=rankline-1.67.1
tar -xzf "$release-source.tar.gz"
cd "$release"
```

Run these commands in the folder containing `Makefile`. If GNU Make is installed as `gmake`, use that command throughout.

```sh
make -j2
./rankline examples/release.rank -o release.svg --stats --report release.json
```

Open `release.svg` in an SVG viewer. The terminal should show this summary.

```text
10 nodes, 12 edges, 9 SCCs, 5 layers, crossings 6 -> 0
```

![A release pipeline. Two sources feed four checks, a review loop and a final publish step.](docs/release.svg)

The teal boxes are sources, pale green boxes are sinks, and orange arcs mark cycles. The numbers in the margin identify layers. The [matching report](docs/release.json) includes the two directions of the review loop and the routing vertices that carry long edges through intermediate layers.

The default input format is Rank text, regardless of the filename. Use `--input-format dot`, `--input-format json` or `--input-format csv` for other formats, or [detect the format](#detect-the-input-format) with `--input-format auto`. Omit the input path to read from a pipe. When both standard input and standard error are terminals, Rankline shows a short example on standard error before reading the graph. Finish the last line with Enter and press Ctrl-D on an empty line.

```sh
./rankline --help
./rankline --help auto
./rankline --help report
./rankline --help pack
printf 'fetch -> compile -> ship\ncompile -> test -> compile\n' | ./rankline -o flow.svg
./rankline --input-format csv examples/handoff.csv -o handoff.svg
make demo
```

`make demo` writes a set of SVG examples and JSON reports under `build/`. To see the effect of ordering on the same five edges, compare these two outputs.

| Canonical order, 10 crossings | Optimized order, 0 crossings |
| --- | --- |
| ![All five edges cross one another](docs/braid-before.svg) | ![All five channels line up](docs/braid-after.svg) |

### Shorten feedback loops

```sh
./rankline examples/tram.rank --compact-cycles --stats --report tram.json -o tram.svg
```

The two-way tram line forms one strongly connected group. [Ordering its stops](docs/cycles.md) cuts the sum of internal arrow spans from 132 to 22 and the panel height from 1,036 to 280 drawing units.

![A two-way tram line ordered by consecutive stops with travel times on the links](docs/tram.svg)

### Fit disconnected workflows on one page

```sh
./rankline examples/festival.rank --pack auto --fit 1280x720 --stats \
  --report festival.json -o festival.svg
```

Rankline places the six independent workflows in a 3 × 2 grid and reduces two crossings to zero. With the same page size the smallest label grows from 9.68 to 12.99 pixels. See [the two drawings and the 12-pixel acceptance check](docs/packing.md). For longer labels, [add `--wrap auto`](docs/packing.md#fit-longer-labels) to choose one width for all tiles.

For mixed sizes, [`--pack flow`](docs/packing.md#vary-the-number-of-tiles-per-row) can give a wide component its own row and share the next row among several narrow ones.

![A broadcast checklist with one wide mixer and three smaller workflows](docs/broadcast.svg)

### Install the standalone command

```sh
make install PREFIX="$HOME/.local"
"$HOME/.local/bin/rankline" --help examples
"$HOME/.local/bin/rankline" --help csv
```

The install target copies the executable into `PREFIX/bin`. Add `$HOME/.local/bin` to your `PATH` to run the example commands by name. The default prefix is `/usr/local`. Set `DESTDIR` to stage an installation elsewhere. The binary has built-in guides for `rank`, `dot`, `json`, `csv`, `auto`, `report`, `layout`, `pack`, `selection`, `compare`, `checks` and `examples`. Run `rankline --help TOPIC` or `rankline --help=TOPIC`. Each format guide includes the same example in that format, so you can compare them without any files from the source tree.

### Compare two revisions

```sh
./rankline examples/release-next.rank --compare examples/release.rank \
  --report revised.json -o revised.svg --stats
./rankline examples/release-next.rank --compare examples/release.rank --output-format changes
./rankline examples/release-next.rank --compare examples/release.rank \
  --compare-view both --fit 1280x720 -o review.svg
```

The [revised workflow](docs/release-changes.svg) marks the new signing step and the renamed approval step. Use `--compare-view before` to inspect [removed objects](docs/baseline.svg) in their original graph. Choose `--compare-view both` for a [paired diagram](docs/pair.svg) with one shared legend. The [change list](docs/changes.json) gives old and new labels, including removals. Use `--check --unchanged` with `--compare` to fail a build when two graphs differ. See [revision comparison](docs/comparison.md) for mixed input formats and ID matching.

To review a small change in a larger graph, use `--change-context 1`. This [film-restoration diagram](docs/context-review.svg) keeps all five edits and one hop of surrounding work, shrinking an 18-node workflow to five nodes.

In this [parcel-routing example](docs/lanes.svg), three bays reverse order to avoid crossings. Add `--align-order` to [keep the original order](docs/aligned.svg) and inspect the three crossed routes. Each paired report counts reversed node pairs and lists IDs that changed layer.

### Make crossing arrows easier to follow

```sh
./rankline examples/studio-live.rank --fit 960x620 --direction auto --bridges 3 -o bridges.svg
```

![Live and backup broadcast arrows separated at three crossings](docs/bridges.svg)

[Small gaps at crossings](docs/geometry.md#separate-crossing-arrows) reveal which line continues underneath. They work on transparent backgrounds and leave the paths, labels and counts intact.

### Find which edges cross

```sh
./rankline examples/biclique.rank --explain-crossings --stats --report crossings.json -o crossings.svg
```

![Broadcast channels with four crossing edges emphasized in magenta](docs/crossings.svg)

Four arrows account for the three crossings in this example. Their tooltips show how many times each one crossed. The [report](docs/crossings.json) gives per-edge counts and one concrete pair for every layer boundary that still has crossings. See [crossing diagnostics](docs/ordering.md#diagnose-crossings).

For a [ring around one crossing](docs/marked-single.svg), set `--mark-crossings 1` and a zero-based offset. Each tooltip names both arrows. This works without a report.

```sh
./rankline examples/studio-live.rank --fit 960x620 --direction auto --theme dark \
  --mark-crossings 1 --crossing-offset 1 -o marked.svg
```

For individual pairs, ask for a [first page](docs/studio-page.json) and then [the rest](docs/studio-tail.json). Each item identifies two original path indices and the layer boundary where they cross.

```sh
./rankline examples/biclique.rank --crossing-pairs 2 --output-format report
./rankline examples/biclique.rank --crossing-pairs 2 --crossing-offset 2 --output-format report
```

To [locate each crossing on the exported page](docs/geometry.md#locate-crossings-on-the-page), add `--geometry`. This example prints the arrow IDs and the positions of all three crossings on a fitted page.

```sh
./rankline examples/studio-live.rank --direction auto --fit 960x620 --geometry \
  --crossing-pairs 3 --report studio-live.json -o studio-live.svg
python3 scripts/crossing_pixels.py studio-live.json
```

### Keep names in a chosen order

```sh
./rankline examples/braid.rank --before a b --before x y --explain-crossings \
  --report routing.json -o routing.svg
```

The [instrument routing diagram](docs/pinned.svg) keeps Piano before Guitar and Channel 4 before Channel 5. Those rules require one crossing. Rankline removes the other nine. Repeat `--before A B` to set relative order within a layer. See [ordering rules](docs/ordering.md#order-nodes-within-a-layer).

Save the final node order to reuse it when the connections change. This [channel list](examples/channels.order) fixes the mixer strip and lets three instruments move. You can edit the saved pairs to free up more nodes.

```sh
./rankline examples/braid.rank --order-file examples/channels.order --output-format order -o stage.order
./rankline examples/braid.rank --order-file stage.order -o stage.svg --stats
./rankline examples/second-show.rank --reuse-order stage.order -o show.svg --stats
```

[Order files](docs/ordering.md#save-and-reuse-node-order) keep relative positions across the layer. Edges can still take different routes. For a [revised graph](examples/second-show.rank), `--reuse-order` preserves the order of nodes that remain together. The [second show](docs/second-show.svg) keeps eight of ten saved IDs. The [report](docs/second-show.json) lists the two that disappeared.

To line up nodes that start on different layers, use `--same-layer`. This [opening-night example](docs/ranks.md#align-nodes-on-one-layer) places three tasks in the last stage before opening. The two `--before` rules set their order.

```sh
./rankline examples/gala.rank --same-layer proofs rehearsal --same-layer rehearsal crew \
  --before proofs rehearsal --before rehearsal crew -o gala.svg
```

You can save both kinds of rules in [one order file](examples/gala.order). [Restore the surviving group](docs/ordering.md#save-an-aligned-group) when a revision removes a task.

### Shorten long arrows

```sh
./rankline examples/book.rank --compact-ranks --stats --report book.json -o book.svg
```

The [book production example](docs/ranks.md) starts cover and barcode preparation closer to the printer. All ten links fit into the same six layers with no intermediate routing points. This option minimizes the total number of those points before ordering nodes within each layer.

### Improve a large drawing

```sh
./rankline examples/deliveries.rank --sift 12 --stats --report deliveries.json -o deliveries.svg
```

The [delivery network](docs/ordering.md#move-a-block-several-places) has 35 crossings in its initial order. Default sweeps reach nine. Trying moves across several neighbors reaches five without exact enumeration. Use `--sift 12` when you have a little more time for layout.

On the [audio patch bay](docs/ordering.md#try-several-starting-orders), one start stops at 16. Three starts reach 11 without exact enumeration. A separate [exact search](docs/patchbay.json) proves that this count is optimal.

```sh
./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 \
  --sift-starts 8 --stats --report starts.json -o starts.svg
```

### Prove a minimum crossing count

```sh
./rankline examples/cells.rank --passes 0 --lower-bound --explain-crossings --stats --report bound.json -o cells.svg
./rankline examples/cells.rank --passes 0 --lower-bound --check --require-optimal
```

The [assembly cells](docs/bound.svg) have seven interlayer crossings in their initial order. The [report](docs/bound.json) proves that no legal reorder can reduce the count. The [lower bound](docs/ordering.md#unavoidable-crossings) is useful when exact search would be too expensive. It also recognizes [crossings forced by order rules](docs/ordering.md#crossings-forced-by-order-rules).

```sh
./rankline examples/docks.rank --order-file examples/docks.order --lower-bound \
  --exact-budget 0 --check --require-optimal --max-crossings 5 --stats
```

### Choose a reading direction

```sh
./rankline examples/order.rank --direction lr -o order.svg
```

![Left-to-right order processing with a retry path and cancellation](docs/order.svg)

Use `tb` for top to bottom (the default), `bt` for bottom to top, `lr` for left to right or `rl` for right to left. Text remains upright. `--direction auto` lays out both `tb` and `lr`, then chooses the canvas whose aspect ratio is proportionally closest to 4:3. A tie selects `tb`. Changing direction leaves the graph order and crossing counts intact.

### Fit a slide or print area

```sh
./rankline examples/order.rank --fit 960x540 --direction auto --theme dark --report slide.json -o slide.svg
```

The [slide](docs/slide.svg) has exactly the requested dimensions. Rankline centers the complete drawing with equal horizontal and vertical scales. The theme fills any remaining space unless you request `--transparent`.

For a single diagram with `--fit`, automatic direction chooses whichever of `tb` and `lr` gives the larger text size. A tie selects `tb`. The example uses `lr` for 960×540 and `tb` for 540×960. Use an explicit direction to lock the reading order. See the [slide report](docs/slide.json) for the exact scale.

For [two revisions on one page](docs/comparison.md#fit-two-graphs-on-a-page), `--direction auto --fit 1600x400` compares all eligible direction and arrangement combinations. This [wide-page example](docs/wide-pair.svg) uses left-to-right flow in both panels.

For the same page size, `--spacing compact` can leave room for larger text. Try `--spacing roomy` for extra space between branches. [Compare the two layouts](docs/geometry.md#space-boxes-and-layers).

### Separate arrows at busy nodes

```sh
./rankline examples/ports.rank --direction lr --port-gap 18 -o router.svg
```

![A telemetry router with separate contacts for six inputs, six outputs, feedback and a self-loop](docs/ports.svg)

Rankline reserves at least 12 SVG units between arrow contacts on the same side of a box. Set `--port-gap` to 10–48 for a tighter layout or a larger printout. A self-loop moves outside the range of incoming or outgoing arrows that share its side. Busy nodes can grow to leave enough space. The option preserves graph order and crossing counts.

### Check label size before export

To keep the smallest node or arrow font at 15 px on a 600 × 1024 page, run the same layout options with `--check --min-label-px 15`. This [concert check](docs/checks.md#check-label-size-on-a-fixed-page) passes with automatic wrapping. Removing `--wrap auto` produces exit code 3 and reports the dimensions needed for the current drawing.

```sh
./rankline examples/concert.rank --direction auto --fit 600x1024 --wrap auto \
  --check --min-label-px 15 --report readable.json
```

### Set the label width

For a fixed page, combine `--wrap auto` with `--fit`. In [the concert example](docs/geometry.md#choose-a-width-for-the-page), 13 columns make the text 54.6% larger. You can also set a specific width.

```sh
./rankline examples/concert.rank --direction auto --fit 600x1024 --wrap auto --stats -o page.svg
./rankline examples/concert.rank --wrap 19 --direction lr --geometry --report concert.json -o concert.svg
```

The [concert diagram](docs/concert.svg) keeps “instruments” together and wraps a delivery label onto two lines. The [geometry report](docs/concert.json) shows how the text fits each box. By default, nodes use 34 estimated display columns and arrows use 26. Set `--wrap` to a target from 8 to 120 for both. The title keeps a separate 52-column target. [How line breaks work](docs/geometry.md#text-wrapping)

### Choose colors for a screen or printout

```sh
./rankline --input-format dot examples/retry.dot --theme dark -o slides.svg
./rankline --input-format dot examples/retry.dot --theme mono -o print.svg
```

![Message delivery with a retry loop on a dark canvas](docs/retry-dark.svg)

![The same diagram in grayscale with dashed feedback arcs](docs/retry-mono.svg)

The default theme is `light`. For black-and-white printing, `mono` uses dashed feedback arcs and grayscale fills. Add `--transparent` to remove just the canvas background. Keep a light surface under `light` and `mono` diagrams, and a dark surface under `dark`. Node and label backgrounds stay opaque. These options affect SVG only and leave geometry and JSON reports unchanged.

### Graph format

Write one statement per UTF-8 line. A declaration can appear before or after edges that mention its ID.

```text
title "Recovering a failed job"
node enqueue "Queue #1"
node retry "Retry < 3"
node worker "Fetch & verify"
node done "Save \"result\""
node fallback "Manual\nreview"
enqueue -> worker -> retry -> worker -> done
retry -> fallback
fallback -> fallback  # self-loop
```

- `node ID` declares an isolated or unlabeled node. `node ID "label"` supplies display text. Referencing an ID in an edge creates the node implicitly. Its default label is the ID.
- IDs are case-sensitive. Bare IDs match `[A-Za-z_][A-Za-z0-9_.-]*`. The two characters `->` start an arrow. If an ID ends in a hyphen, write a space before its outgoing arrow.
- Double-quote names with spaces, Unicode, punctuation or leading digits. `"Main Hall" -> "02" "Walk"` labels an edge between two quoted IDs. An ID contains 1–96 decoded UTF-8 bytes without tabs or line breaks.
- An optional `direction tb`, `direction bt`, `direction lr`, `direction rl` or `direction auto` line sets the reading direction. `--direction` overrides it.
- Separate chained IDs with `->`. Repeating an edge has no effect. A reversed edge is a different edge. A second explicit declaration for the same ID or a second title is an error.
- Blank lines and `#` comments outside quotes are ignored. Inside quotes use `\"`, `\\`, `\n` and `\t`. Text must be nonempty and contain valid XML characters. Labels and titles are escaped as text in SVG.
- DEL and C1 control characters (U+007F–U+009F) are rejected in all input formats, including JSON escapes.
- Input is limited to 8 MiB, 65,536 bytes per line, 96 bytes per ID, 2,048 decoded bytes and 32 explicit lines per text value. A graph can have 1–10,000 nodes and up to 50,000 distinct edges. Routes can use up to 150,000 extra vertices. `--compact-ranks` applies before this limit.

### Save an editable graph

```sh
./rankline --input-format csv examples/handoff.csv --output-format rank -o handoff.rank
./rankline handoff.rank -o handoff.svg
./rankline examples/transfer.rank --output-format rank -o ordered.rank
```

The [transfer map](examples/transfer.rank) uses numeric stop codes and place names with spaces and accents. See its [rendered diagram](docs/transfer.svg). The [text format guide](docs/rank.md) explains the output order, quoting and how to convert from other formats.

### Label an edge

Place optional quoted text immediately after a destination. Each arrow in a chain can have its own label.

```text
audit -> sign "€500 or more" -> pay "Approved"
audit -> pay "Under €500"
sign -> revise "Needs changes"
revise -> sign "Resubmit"
```

[See the full invoice diagram](docs/decisions.svg), including a labeled self-loop, a feedback path and an edge that skips a layer. An unlabeled duplicate and a labeled copy merge into one labeled edge regardless of input order. Two distinct labels for the same directed edge produce an error.

### Detect the input format

Use `--input-format auto` when a pipe or a folder contains more than one input format. Each file gets its own parser. This example reads the current version as CSV from standard input and the older version as a Rank file.

```sh
./rankline examples/lanes-next.rank --output-format csv |
  ./rankline --input-format auto --compare examples/lanes.rank --compare-view both \
    --stats --report mixed.json -o mixed.svg
```

The summary includes `input csv, baseline rank`. The [paired SVG](docs/lanes.svg) and [report](docs/lanes.json) match the two original Rank files byte for byte. Set `--base-format` to pick the earlier file's parser separately.

Rankline looks past a UTF-8 byte order mark, whitespace and leading `#` lines to recognize these signatures.

| Start of the graph | Parser |
| --- | --- |
| `{` or `[` | JSON. The graph must be an object. |
| `digraph`, `strict` or a leading `/` comment | Directed DOT, except for Rank edges such as `digraph -> strict` |
| A known CSV column followed by a comma | CSV, including quoted column names and reordered headers |
| Everything else | Rank |

If the default Rank reader fails on a recognizable first statement, the error suggests a format flag. An explicit parser choice suppresses this hint. A file extension can also supply a hint when the first statement is inconclusive.

The selected parser validates the original input, including any comments and whitespace. Detection does not relax the syntax or try another parser after an error. To enforce a particular format, name it explicitly.

### Import DOT

```sh
./rankline --input-format dot examples/retry.dot -o retry.svg --stats
```

![Message delivery with an acknowledge path, retry loop and dead letter queue](docs/retry.svg)

The [supported DOT subset](docs/dot.md) covers named or anonymous directed graphs, quoted and numeric IDs, labels, chains, [anonymous endpoint groups](docs/dot.md#connect-whole-groups), comments and `rankdir`. Set `--direction` to override the file's orientation. The importer is built into Rankline and works without Graphviz.

### Use JSON and convert between formats

```sh
./rankline --input-format json examples/backup.json -o backup.svg
./rankline --input-format json examples/backup.json --output-format dot -o backup.dot
./rankline --input-format dot backup.dot --output-format report > layout.json
```

[View the backup diagram](docs/backup.svg) or [read the JSON format guide](docs/json.md). Choose `--output-format json` for reusable graph data. Choose `--output-format report` to inspect node coordinates, paths, layers and crossing counts directly on standard output.

### Read a CSV edge list

```sh
printf 'source,target,label\nOrders,Queue,New\nQueue,Worker,Ready\n' |
  ./rankline --input-format csv -o queue.svg
./rankline --input-format csv examples/handoff.csv --output-format json -o handoff.json
./rankline examples/release.rank --output-format csv -o release.csv
```

A [simple table](examples/transfers.csv) needs `from,to` or `source,target`. Add a `label` column for arrow text. The [full CSV format](docs/csv.md) also records graph titles, node labels, isolated nodes and direction. See the [handoff example](docs/handoff.svg) with quoted and multiline fields.

### Inspect part of a graph

```sh
./rankline examples/transit.rank --route west gate --direction lr --stats --report route.json -o route.svg
./rankline examples/transit.rank --focus market --walk both --hops 1 -o focus.svg
```

![Three shortest routes from West Station to East Gate](docs/route.svg)

Each shortest route from West Station to East Gate uses three directed edges. The diagram preserves all three choices. It omits detours, cycles and disconnected stations. By default, distance is the number of edges. Use `--weighted` to interpret integer edge labels as costs. A route from a node to itself has length zero and contains only that node.

Use `--highlight` to see those same routes in the [complete transit network](docs/highlight.svg). Its [report](docs/highlight.json) identifies six matching stations and seven directed links. See [highlighting](docs/highlights.md) for examples with collapsed cycles and edited graphs.

Use a [corridor](docs/corridors.md) to include longer alternatives and return links. A one-hop allowance adds North End and Library. The unrestricted view also includes the return from Market to Bridge.

```sh
./rankline examples/transit.rank --corridor west gate --detour 1 --report corridor.json -o corridor.svg
./rankline examples/transit.rank --corridor west gate --highlight -o corridor-full.svg
```

In the [airport example](docs/weighted.svg), the direct trip costs 28 minutes. [Weighted routing](docs/costs.md) finds two 18-minute alternatives with different numbers of stops.

```sh
./rankline examples/connections.rank --route center terminal --weighted \
  --highlight --stats --report travel.json -o travel.svg
```

Allow up to eight extra minutes with `--corridor center terminal --weighted --detour 8` to include [a 26-minute option through Depot](docs/corridors.md#allow-extra-minutes).

For a [single walk through a stop or link](docs/corridors.md#query-the-native-cli), ask the native CLI directly. The return from Station to Park needs 14 extra minutes, so the result includes the 32-minute walk with `selected` set to false.

```sh
./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 \
  --via-edge station park --output-format walk
```

Use [`--explain-corridor`](docs/corridors.md#trace-a-specific-walk) with `--stats` or a report to find the next useful allowance and inspect the cheapest walk through a specific stop or arrow.

To see where all four fastest routes share a single crossing, try `--explain-route` on the [harbor network](docs/harbor.svg). Double outlines show the shared stops. The thick arrow marks the ferry link.

In the [interchange](docs/interchange.svg) example, two of the four best routes share no directed link. Both still need the same intermediate stop. The [express network](docs/express.svg) has three 18-minute routes with no shared intermediate stop. Use [route checks](docs/costs.md#can-routes-avoid-sharing-stops) to enforce either requirement.

The [neighborhood view](docs/focus.svg) outlines Market in purple. It includes every edge between the chosen nodes, even an edge that was unnecessary to reach them. Follow incoming edges with `--walk in`, outgoing edges with `--walk out`, or use `both` to ignore direction during the search. Original edge directions remain visible in every view.

These filters accept node IDs, including quoted shell arguments for DOT names with spaces. They run after parsing and before ranking, so the layout, crossing counts and routing limit apply to the selected graph. A missing ID or unreachable route produces a diagnostic and exit code 1.

### Find the longest dependency chains

```sh
./rankline examples/exhibition.rank --longest --stats --report chains.json -o chains.svg
./rankline examples/exhibition.rank --longest --collapse-cycles --report overview.json -o overview.svg
```

The exhibition has four longest chains. Each passes through either Budget or Loan agreements, then through the design and review loop, then through either Wall text or Lighting. The shorter press campaign, direct shortcuts and isolated notes drop out. See the [overview diagram](docs/longest.svg) and [report](docs/longest.json).

Rankline counts transitions between strongly connected components. A cycle counts as one group and retains all its internal arrows. Two links between the same pair of groups count once, even though both remain in the detailed drawing. All ties survive, including those in disconnected parts. When there are no links between groups, each group counts as one zero-hop chain. The metric measures unweighted dependency depth. It does not estimate elapsed time.

Choose one filter from `--longest`, `--route`, `--corridor`, `--focus` and `--change-context`. Filtering happens before transitive reduction, cycle collapse and validation. With `--highlight`, the complete graph stays in view and the query runs after any shortcut removal.

### Simplify a dependency manifest

```sh
./rankline examples/dependencies.rank --reduce-transitive --report reduced.json -o reduced.svg
```

| All 15 dependencies | 8 after transitive reduction |
| --- | --- |
| ![Dependency manifest with shortcut links](docs/dependencies.svg) | ![Only essential links and the original cycle remain](docs/reduced.svg) |

The reduced drawing preserves which packages can reach each other. Every internal cycle edge stays visible. Reduction can remove labeled edges too. Add `--keep-labeled` to retain the [Trace ID shortcut](docs/trace.svg). A [report](docs/reduced.json) records each removed edge, its original label and a surviving first step on an alternative route. See [transitive reduction](docs/reduction.md) for the algorithm, ordering with filters and limits.

### See the groups behind a complicated cycle

```sh
./rankline examples/services.rank --collapse-cycles --report overview.json -o overview.svg
```

![Request processing summarized as five components with two multi-node cycles and one self-loop](docs/overview.svg)

The [original graph](examples/services.rank) has ten nodes and sixteen edges. Its overview has five nodes and six links. A count on an arrow indicates several original edges. The [report](docs/overview.json) maps every edge back to the original nodes, including the edges hidden inside groups. See [cycle overviews](docs/overview.md) for how to follow a link or combine this with other options.

### Validate a graph in a build

```sh
./rankline examples/build.rank --check --acyclic --max-crossings 0 --report checks.json
```

Use `--check` to parse, select and lay out a graph without producing a diagram. Add `--acyclic` to reject cycles, `--max-crossings N` to cap the final count or `--require-optimal` to insist on a proven minimum. For [local crossing limits](docs/checks.md#limit-crossings-on-one-arrow-or-layer-boundary), cap the crossings along an arrow or between two consecutive layers. A failed condition exits with status 3 and still writes a requested report. For two revisions, the [validation guide](docs/checks.md#limit-movement-between-revisions) also shows how to limit node movement and read a failed check.

The [audio patch bay](examples/patchbay.rank) has 36 crossings in canonical order. The default run reaches 16. Raising the [exact-search budget](docs/ordering.md#control-exact-search) to 345,600 work units proves that [11 is the minimum](docs/patchbay.json). If Drums (`a`) must precede Guitar (`b`), the legal search space halves. The default budget then proves 11 crossings under that rule.

```sh
./rankline examples/patchbay.rank --check --require-optimal --max-crossings 11 --exact-budget 345600
./rankline examples/patchbay.rank --before a b --check --require-optimal --max-crossings 11
```

### Command reference

```text
rankline [--input-format F] [--compare BASE [--base-format F] [--compare-view V] [--align-order] [--change-context N]] [--output-format F] [--compact-ranks] [--passes N] [--sift N [--sift-starts K]] [--same-layer A B] [--before A B] [--order-file FILE | --reuse-order FILE] [--exact-budget N] [--direction D] [--fit WxH] [--port-gap N] [--spacing S] [--wrap N|auto] [--explain-crossings] [--crossing-pairs N | --mark-crossings N | --bridges N] [--crossing-offset O] [--lower-bound] [--theme T] [--transparent] [--stats] [--report FILE] [--geometry] [--check [--min-label-px N]] [FILTER [--highlight]] [--reduce-transitive [--keep-labeled]] [--collapse-cycles] [-o FILE] [INPUT]
```

| Option | Behavior |
| --- | --- |
| `INPUT` | File to read. Omit or use `-` for standard input. |
| `-o FILE`, `--output FILE` | Main destination. Omit or use `-` for standard output. |
| `--input-format F` | Use `rank` (default), `dot`, `json`, `csv` or [automatic detection](#detect-the-input-format) with `auto`. File extensions do not change parsing. |
| `--output-format F` | Emit `svg` (default), graph data as `rank`, `json`, `dot` or `csv`, `order` for reusable constraints, `changes` for a comparison, `report` for layout JSON, or [`corridor` and `walk`](docs/corridors.md#query-the-native-cli) for routing data. |
| `--change-context N` | With `--compare`, select [the edits and N hops around them](docs/comparison.md#show-the-neighborhood-of-an-edit). N is 0 through 10,000. |
| `--align-order` | Keep [shared nodes in their previous order](docs/comparison.md#keep-the-earlier-node-order) in the current drawing. Requires `--compare`. |
| `--compare BASE` | Compare matching IDs with an older graph. The same input format applies by default. |
| `--compare-view V` | Choose `before` for the baseline, `after` (default) for the current graph or `both` for the [paired review](docs/comparison.md#draw-both-revisions). |
| `--base-format F` | Read BASE as `rank`, `dot`, `json`, `csv` or `auto`. Inherits `--input-format` when omitted. |
| `--report FILE` | Write a separate JSON file with the layout and counts. Omit with `--output-format report`. |
| `--pack N` | Put disconnected [components on one sheet](docs/packing.md). Choose `auto` for uniform columns, `flow` for variable rows or 1 through 10,000 for a fixed column count. |
| `--compact-cycles` | [Shorten arrows inside cycles](docs/cycles.md) while keeping every node and link. |
| `--compact-ranks` | [Minimize intermediate routing points](docs/ranks.md) without adding layers or removing links. |
| `--passes N` | Set the pass limit to any integer from 0 through 24. Default is 8. Zero preserves the initial order and disables exact search. |
| `--sift N` | After ordinary reduction, test moving whole blocks up to 0–24 places in either direction. Default is 0. See [sifting](docs/ordering.md#move-a-block-several-places). |
| `--sift-starts K` | [Try 1–8 starting orders](docs/ordering.md#try-several-starting-orders) with a positive `--sift` radius. Default is 1. |
| `--exact-budget N` | Limit exact work to 0–5,000,000 units. Default is 250,000. Zero keeps only heuristic passes. |
| `--direction D` | Select `tb`, `bt`, `lr`, `rl` or `auto`. |
| `--fit WxH` | Set a 1–1,000,000 px width and height. Use with SVG output, a layout report or `--check --min-label-px N`. |
| `--spacing S` | [Select gaps between boxes and layers](docs/geometry.md#space-boxes-and-layers) with `compact`, `normal` (default) or `roomy`. |
| `--port-gap N` | Set minimum contact spacing on a node side to 10–48 SVG units. Default is 12. |
| `--same-layer A B` | [Align two visible nodes](docs/ranks.md#align-nodes-on-one-layer). Repeat for larger groups. |
| `--before A B` | Require A before B on the same layer. Repeat for multiple rules. |
| `--order-file FILE` | Read chains such as `a < b < c` from a named file. Combine with `--before`. |
| `--reuse-order FILE` | Reapply [saved chains](docs/ordering.md#reuse-order-after-a-graph-change) to surviving nodes. Use one order file option. |
| `--lower-bound` | Bound unavoidable crossings using rectangles, SCCs and ordering rules. Requires `--stats`, `--check` or a layout report. |
| `--wrap N` or `--wrap auto` | Choose 8–120 estimated columns for nodes and arrows or [maximize text scale](docs/geometry.md#choose-a-width-for-the-page) with `--fit`. |
| `--geometry` | Include arrow paths, ports, cycle panels, wrapped text and coordinates of requested crossing pairs in a report. |
| `--bridges N` | [Leave small gaps in the lower arrow](docs/geometry.md#separate-crossing-arrows) at up to `N` crossings in the SVG. |
| `--mark-crossings N` | [Ring up to N crossings](docs/geometry.md#mark-crossings-in-the-svg) in the SVG, optionally starting at `--crossing-offset O`. |
| `--crossing-pairs N`, `--crossing-offset O` | [List a page of crossing arrow pairs](docs/ordering.md#list-crossing-pairs) in a report. Skip `O` items, then return up to `N` (1–50,000). |
| `--explain-crossings` | Highlight participating SVG arrows and give per-boundary and per-edge counts in layout reports. |
| `--theme T` | Select `light`, `dark` or `mono` for SVG output. |
| `--transparent` | Omit the solid SVG canvas background. |
| `--focus ID` | Draw a neighborhood. Use `--hops N` (0–9999, default 1) and `--walk in\|out\|both` (default both) to adjust it. |
| `--highlight` | [Keep the full drawing](docs/highlights.md) and emphasize a focus, route, corridor, longest chain or change neighborhood. |
| `--corridor A B`, `--detour N` | Show [links on directed walks](docs/corridors.md) from A to B. Optionally allow at most `N` extra hops or cost units per witness walk. |
| `--via-node ID`, `--via-edge U V` | With `--corridor`, [recover a cheapest walk](docs/corridors.md#query-the-native-cli) in a report, `corridor` export or `walk` export. |
| `--explain-corridor` | With `--corridor` and `--stats` or a report, [explain detour requirements](docs/corridors.md#trace-a-specific-walk), including excluded stops. |
| `--route A B` | Draw the union of all shortest directed routes. |
| `--explain-route` | [Show required links and branch points](docs/costs.md#find-the-links-shared-by-every-best-route) for a `--route` query. |
| `--weighted` | With `--route` or `--corridor`, read [costs from integer edge labels](docs/costs.md). An unlabeled edge costs one. |
| `--longest` | Keep all chains of maximum length between strongly connected components. |
| `--reduce-transitive` | Remove shortcuts between SCCs after filtering. Includes labeled shortcuts by default. |
| `--keep-labeled` | Retain labeled shortcuts during reduction. |
| `--collapse-cycles` | Draw a summary node for each cyclic group. See [overview indices](docs/overview.md) for reports and checks. |
| `--max-edge-crossings N`, `--max-boundary-crossings N` | With `--check`, [cap crossings](docs/checks.md#limit-crossings-on-one-arrow-or-layer-boundary) along each arrow or across each gap between layers. |
| `--max-route-cost N`, `--min-disjoint N` | With `--check --route`, [limit cost or require routes that share no links](docs/costs.md#how-many-routes-can-avoid-sharing-links). |
| `--min-label-px N` | With `--check --fit WxH`, [require a minimum font size](docs/checks.md#check-label-size-on-a-fixed-page) for node and arrow labels. |
| `--min-node-disjoint N` | Require at least `N` optimal routes with [no common intermediate nodes](docs/costs.md#can-routes-avoid-sharing-stops) using `--check --route`. |
| `--max-reversed-pairs N`, `--max-layer-moves N` | Set [movement limits](docs/checks.md#limit-movement-between-revisions) with `--check --compare BASE --compare-view both`. |
| `--check` | Validate without primary output. See the [validation conditions](docs/checks.md) for cycles, crossings, routes, readability and comparisons. |
| `--stats` | Send one line of statistics to standard error. |
| `-h`, `--help [TOPIC]`, `--version` | Display an offline guide, command index or version. |
| `--` | Treat the remaining argument as a filename even if it starts with a dash. |

Exit codes are 0 for success, 1 for input, layout or I/O errors, 2 for usage errors and 3 for failed validation conditions. Two graph inputs may share a path. Keep the order file and output destinations distinct from one another and from all graph inputs. The check also covers hard links and regular files used for redirected input, output or diagnostics. If the diagnostic stream points at a protected file the command exits 1 silently. A malformed command may fail before reaching a filename. For usage errors, help and version output, the CLI conservatively treats every argument matching an existing file as a possible protected path. A failed statistics write also exits 1 and may occur after successful outputs. Output symlinks and nonregular files are rejected. The CLI streams each named output through a 64 KiB buffer to a staging file in its destination directory before replacing the requested file atomically. Two destinations are committed separately, so an I/O failure during commit can leave only the first one updated. Shell redirection can truncate a file before the program starts. Use `-o` for an existing file.

## Reading a layout

Run `rankline --help report` to read a worked example offline. In this triangle the direct edge from `a` to `c` skips the layer occupied by `b`. Look for `[0,3,2]` in `paths`. The extra index 3 is the invisible point that steers the edge around `b`.

```sh
printf 'a -> b -> c\na -> c\n' | ./rankline --output-format report
```

The report uses zero-based indices into `nodes`, sorted by ID in UTF-8 byte order. `components` lists strongly connected components (SCCs), including singletons. In an SCC every node can reach every other node. Its members stay together on one layer in ascending ID order by default. With `--compact-cycles` the member list follows the optimized visible order. `layers` lists layers in the direction of flow. Members of a layer run left to right for vertical flow and top to bottom for horizontal flow.

Filtered reports add `selection` with the query and original node and edge counts. For routes, `distance` is the minimum hop count or the minimum total cost with `--weighted`. The `shortest_paths` count is an exact decimal string. For `--longest`, `component_hops` gives the maximum number of intergroup transitions and `longest_paths` counts distinct group sequences. Rankline counts paths without enumerating them, including totals too large for a 64-bit integer. When `--collapse-cycles` is active, the top-level drawing fields describe the visible graph. `overview` retains the original selected nodes for edge provenance, cycle checks and reduction records.

The resolved `direction` and `canvas` dimensions describe the drawing. Each node has `bounds` in the form `[x, y, width, height]` in SVG units, with the origin at the top left. These coordinates match the rectangles inside the logical canvas.

Only `--fit` adds `viewport` to the report. The outer SVG has the requested `width` and `height`. Its inner drawing uses the logical `canvas` as its viewBox. The report gives the exact scale `[a, b]` in lowest terms. With `s = a / b`, map a logical point `(x, y)` to viewport pixels as follows.

```text
px = (viewport.width  - s * canvas.width)  / 2 + s * x
py = (viewport.height - s * canvas.height) / 2 + s * y
```

Each entry in `paths` starts and ends with the original edge endpoints. Paths are sorted by source and target. Indices at least as large as `nodes.length` denote invisible routing vertices, one per skipped layer, assigned in edge order. Each appears in exactly one path. A self-loop is `[v,v]`.

`edge_labels` is aligned with `paths`. Each entry is either `null` or an object with `text` and screen-space `bounds`. Edge labels wrap at a default width of 26 display columns. The renderer reserves space for each one. Within an interlayer gap, the positions of labels follow the order of their original segment midpoints, preserving the crossing count.

Use `--geometry` with `--report FILE` or `--output-format report` to retrieve the exact SVG path commands and contact points. The [geometry guide](docs/geometry.md) pairs an [invoice diagram](docs/decisions.svg) with its [detailed report](docs/geometry.json).

`crossings_before` and `crossings_after` count pairs of segments that swap relative order between neighboring layers. Shared endpoints and arcs inside SCCs are excluded. A long edge can participate in several crossings. The count measures interlayer ordering, so a zero count can coexist with intersecting arcs inside an orange group. `optimal: true` certifies a minimum under these fixed ranks and SCC constraints. A false value leaves optimality unknown.

### How it works

1. Iterative Kosaraju traversal finds SCCs. Longest paths in the condensation graph, after joining any `--same-layer` groups for ranking, assign an initial layer to each component. Optional `--compact-ranks` shortens routes while preserving global depth.
2. The initial order sorts SCCs by smallest member, followed by routing vertices. Requested `--before` rules adjust this order before counting. A Fenwick tree counts strict inversions with 64-bit totals.
3. Downward and upward sweeps order blocks by their neighbors' average position, breaking ties by the current order. Adjacent swaps are scored against both neighboring rows. The best order seen, including the initial order, is retained.
4. A zero count proves optimality. Smaller layouts can also use exact dynamic programming. The solver can split the problem at fixed layers or between disconnected groups under one shared work limit. See [ordering and certificates](docs/ordering.md) for the budget, proof and an example.
5. Optional `--sift N` tests whole-block insertions over a fixed number of places. Each accepted move strictly decreases the total across the two adjacent boundaries.
6. Constrained alignment preserves box gaps. Cubic curves use common control depths between layers. Internal arcs occupy lanes on the sides of a component. Inside a dense cycle, arcs can still intersect one another. Their labels reserve clear space between contacts.

Node labels default to a target of 34 monospaced columns. Tabs become four spaces. Use explicit line breaks to tune wrapping for unusual glyphs, complex scripts or fallback fonts. The SVG preserves the full text in each node's `<title>`, and the JSON preserves the original label.

## Verify and benchmark

```sh
make test
make check-demo
make format-audit
make audit
make spacing-audit
python3 tests/oracle.py ./rankline --exhaustive
make bench
make sift-bench
make starts-bench
make pairs-bench
make bridges-bench
make compact-bench
make wrap-bench
make route-bench
make corridor-bench
make weighted-corridor-bench
make witness-bench
make reduction-bench
make package
make distcheck
```

The normal suite covers parser and file safety, XML, geometry, large graphs and crossing counts above 32-bit signed range. It checks lower bounds for all 65,536 four-by-four link patterns in each of three SCC arrangements. It checks 343 bipartite graphs against brute-force optima and verifies cycle witnesses and both transitive reduction policies for all 65,536 four-node graphs including self-loops. An independent Python oracle tests fixed and seeded graphs as fresh CLI processes. Its optional exhaustive run compares all 4,096 loop-free directed graphs on four labeled nodes against all legal orders.

| Example | What to check | Initial | Final |
| --- | --- | ---: | ---: |
| [Release](examples/release.rank) | Feedback and bypasses | 6 | 0 |
| [Instrument routing](examples/braid.rank) | Reversed matching | 10 | 0 |
| [Instrument routing](examples/braid.rank) | `--before a b --before x y` | 10 | 1 |
| [Job recovery](examples/feedback.rank) | Escaping, multiline labels and a self-loop | 1 | 0 |
| [Order processing](examples/order.rank) | Horizontal flow and a retry | 2 | 0 |
| [Invoice review](examples/decisions.rank) | Labeled decisions and retries | 0 | 0 |
| [Message delivery](examples/retry.dot) | DOT import and direction | 1 | 0 |
| [Transit](examples/transit.rank) | `--route west gate` preserves three alternatives | 0 | 0 |
| [Exhibition](examples/exhibition.rank) | `--longest` keeps four longest chains and a review loop | 2 | 0 |
| [Nightly backup](examples/backup.json) | JSON → DOT → SVG | 0 | 0 |
| [Library dependencies](examples/build.rank) | Cycle and crossing checks | 0 | 0 |
| [Package manifest](examples/dependencies.rank) | All edges | 11 | 3 |
| [Package manifest](examples/dependencies.rank) | `--reduce-transitive` | 0 | 0 |
| [Request processing](examples/services.rank) | `--collapse-cycles`, 10 original nodes → 5 groups | 0 | 0 |
| [Help desks](examples/desks.rank) | Two independent service queues | 8 | 0 |
| [Patch bay](examples/patchbay.rank) | `--exact-budget 345600` | 36 | 11 |
| [Concert logistics](examples/concert.rank) | [Word wrapping](docs/geometry.md#text-wrapping) at 19 columns | 0 | 0 |
| [Channel routing](examples/channels.rank) | [Grouped connections](docs/ordering.md#connections-between-whole-groups) prove one crossing | 1 | 1 |
| [Dock assignments](examples/docks.rank) | [Ordering rules](examples/docks.order) with the exact search disabled | 6 | 5 |
| [Assembly cells](examples/cells.rank) | `--passes 0 --lower-bound` proves all seven crossings | 7 | 7 |
| [Repair approvals](examples/repair.rank) | [Cycle caption clearance](docs/geometry.md#keep-cycle-labels-clear) | 0 | 0 |
| [Festival relay](examples/relay.rank) | [Two ordered feeds](docs/ordering.md#when-rules-fix-an-entire-layer) with `--before n m --exact-budget 498` | 7 | 4 |
| [Regional dispatch](examples/dispatch.rank) | [Fixed layer](docs/ordering.md#fixed-layers) proves the minimum in 474 units | 4 | 1 |
| [Telemetry router](examples/ports.rank) | Separate contacts and a self-loop, `--port-gap 18` | 0 | 0 |
| [Transfer map](examples/transfer.rank) | Quoted station IDs and stored reading direction | 0 | 0 |
| [Incident handoff](examples/handoff.csv) | CSV quoting and multilines | 0 | 0 |
| [Broadcast channels](examples/biclique.rank) | Unavoidable crossings | 3 | 3 |

`make format-audit` sends every example graph and several tricky inputs through pipes in their original spelling and all four exported formats. It compares automatic and explicit parsing byte for byte, checks mixed-format revisions and exercises invalid inputs.

`make audit` independently reads back the actual SVG curves, labels and node rectangles for 128 graphs in all four directions at two pass counts. It checks 1,024 drawings for label overlaps and compares curve intersections with the reported crossings. The audit also checks 512 additional drawings for feedback and self-loop captions obscuring other arrows. If Graphviz with `dot -Tdot_json` is already installed, `make dot-reference` also compares the importer with it on 129 graphs.

The optional `make bridge-audit` uses Inkscape and Pillow to compare transparent rendered pixels around single and coincident crossings. It covers all four directions. The normal suite checks the SVG clip regions directly using the standard library.

For release verification, `make distcheck` builds a fresh source archive, unpacks it into a temporary directory, checks local documentation links, builds and stages a private installation, then runs the installed binary with only its own directory on `PATH`. It checks the four built-in format examples, runs the normal test and demo suites from the extraction, and compares the repacked archive byte for byte. It does not install anything into the system prefix.

The [benchmark notes](docs/benchmark.md) include the environment, measured timings and a Linux memory benchmark. Use `make order-bench` for the festival relay, `make bound-bench` for a 50,000-edge proof and `make memory` on Linux to reproduce the large-output check. See the [release history](docs/changes.md) for changes by version. `make package` creates a reproducible source archive under `build/`. The generated diagrams in `docs/` are viewable immediately after extraction.

