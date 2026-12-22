# Validating graphs in build scripts

Use `--check` to run the same parsing, selection, ranking and routing as a normal diagram. It produces no standard output. Without conditions it accepts cycles and crossings. Combine any of these conditions.

| Flag | Passes if |
| --- | --- |
| `--acyclic` | No strongly connected component contains a directed cycle, including a self-loop |
| `--require-optimal` | A minimum is proven under the fixed rank and SCC constraints |
| `--min-label-px N` | Every displayed node and arrow font reaches `N` px at the specified `--fit` size |
| `--max-crossings N` | The final number of crossings is at most the unsigned 64-bit limit `N` |
| `--max-edge-crossings N` | Every individual arrow crosses others at most `N` times in total |
| `--max-boundary-crossings N` | At most `N` crossings occur at each gap between adjacent layers |
| `--max-route-cost N` | The minimum hop count or weighted cost from `--route` is at most `N` |
| `--min-disjoint N` | At least `N` optimal routes can be chosen without sharing any directed link |
| `--min-node-disjoint N` | At least `N` optimal routes can be chosen with no shared intermediate nodes |
| `--unchanged` | The compared graphs, labels, titles and directions match |
| `--max-reversed-pairs N` | At most `N` comparable node pairs swap order between two drawings |
| `--max-layer-moves N` | At most `N` shared nodes change layer between two drawings |

The crossing count uses the order of adjacent layers. It excludes arcs inside a component. Set `--passes 0` to check the initial canonical order. A failed crossing limit measures the result of the current run. A different ordering may do better unless the report certifies optimality.

A cap measures the actual count. A certificate answers whether a lower count is possible. For instance, the patch bay passes a cap of 16 with the default search but fails `--require-optimal`. Increasing the [exact budget](ordering.md#control-exact-search) to 345,600 proves 11. A cap of 10 still fails. These conditions apply together and each failure produces a diagnostic.

Use `--lower-bound` with `--require-optimal` to accept an exact match to the [structural lower bound](ordering.md#unavoidable-crossings) as a proof. It is available even with `--passes 0`. This option does not by itself add a pass or fail condition.

## Limit crossings on one arrow or layer boundary

The [freight graph](../examples/freight.rank) has an express arrow that crosses one truck route near the start and a second route near the end. The total is two. Each gap between layers contains at most one crossing, yet someone tracing the express arrow has to follow it through **both** crossings.

![The express arrow crosses the two branches at opposite ends of the route.](freight.svg)

```sh
./rankline examples/freight.rank --passes 0 --check --max-crossings 2 \
  --max-edge-crossings 1 --max-boundary-crossings 1 --stats --report freight.json
```

Only the edge limit fails, so the command exits 3. The diagnostic names `"air" -> "west"`. In the [report](freight.json), `checks.edge_peak` points to path 0 with a count of 2. Boundaries 0 and 2 tie with one crossing each. The first wins, so `checks.boundary_peak.index` is 0.

```sh
./rankline examples/freight.rank --passes 0 --mark-crossings 2 -o marked.svg
./rankline examples/freight.rank --check --max-crossings 0 \
  --max-edge-crossings 0 --max-boundary-crossings 0 --stats --report clear.json
./rankline examples/freight.rank -o clear.svg
```

The [optimized report](freight-clear.json) passes all three zero limits.

![After ordering, the express arrow runs straight across the top.](freight-clear.svg)

Each local limit accepts an unsigned 64-bit integer and tests the **final drawing**. A long arrow accumulates crossings across all its segments. Two paths can cross again at another boundary. The tests use all crossings, even when `--crossing-pairs` requests only a page. With `--collapse-cycles` each visible bundle counts as one arrow. Both panels in a paired comparison must satisfy each limit independently.

A requested limit records its threshold and peak in `checks` and includes `crossing_details` without needing `--explain-crossings`. An edge index refers to `paths`. Boundary `i` lies between `layers[i]` and `layers[i+1]`. A positive tie chooses the lowest index. A zero peak uses a null index, even for a graph with no arrows or just one layer.

The crossing optimizer minimizes the total. A proof of minimum total does not guarantee minimum per-arrow or per-boundary peaks.

## Check label size on a fixed page

Suppose a portrait display needs at least 15 px for every node and arrow label. The first command checks [the standard layout](concert-page.svg) and exits 3. The second checks [automatic wrapping](concert-fit.svg) and passes on the same screen.

```sh
./rankline examples/concert.rank --direction auto --fit 600x1024 \
  --check --min-label-px 15 --report concert-small.json
./rankline examples/concert.rank --direction auto --fit 600x1024 --wrap auto \
  --check --min-label-px 15 --report concert-readable.json
```

| Layout report | Smallest font | Required width × height for that layout | Result |
| --- | ---: | ---: | --- |
| [Default widths](concert-small.json) | 10 px | 900 × 804 | Fails |
| [13 columns](concert-readable.json) | 4096/265 px, about 15.46 px | 573 × 994 | Passes |

`--min-label-px` accepts an integer from 1 to 1,000,000 and requires both `--check` and `--fit`. `--report` is optional. A diagnostic identifies the failing panel, the exact size and the minimum page dimensions for the current layout. Use `--stats` to print the size on a successful run too. Combine this test with any other applicable conditions.

The check covers the SVG font size of visible node labels and arrow captions at the requested viewport. Rank numbers, the title and comparison legends are excluded. Font choice, device pixel density and later resizing by a viewer can affect the apparent size. This test does not measure individual glyph heights.

In the report, `checks.min_label_px` records the threshold. The `checks.label_size` object contains the following fields.

- `base_px` is 12 when the drawing has a visible arrow caption and 14 otherwise. Collapsing a cycle can hide an arrow or generate a caption for a bundle.
- `actual_px` equals the base size times the exact [page scale](../README.md#reading-a-layout), as a reduced numerator and denominator pair. Equality passes. A 419 × 140 viewport fails a 14 px requirement for `node a` at 419/30 px. A 420 × 140 viewport passes.
- `minimum_viewport` gives each canvas dimension multiplied by the threshold and divided by `base_px`, rounded **up** independently. These dimensions describe the current drawing. A new page shape can change the automatic orientation, wrapping or panel placement. Dimensions above the CLI limit of 1,000,000 indicate that this drawing cannot meet the target within the accepted page range.

When comparing two panels, each layout records its own font result at the scale of the **combined** page. Both must pass. Take the larger of their reported minimum widths and heights for that arrangement. The [SVG readback test](../tests/legibility.py) calculates these results independently from the exported text groups and the outer and inner viewports.

## Shell example

```sh
./rankline examples/build.rank --check --acyclic --max-crossings 0 --report checks.json
```

The dependency example passes both conditions. For a graph that includes a feedback loop, handle error 3 separately.

```sh
if ./rankline examples/release.rank --check --acyclic --report checks.json; then
    echo "No cycles"
else
    status=$?
    if [ "$status" = 3 ]; then
        echo "A cycle is recorded in checks.json"
    else
        exit "$status"
    fi
fi
```

- Exit 0 means the graph passed the requested conditions.
- Exit 1 indicates invalid data, a layout limit or an I/O error.
- Exit 2 indicates incorrect options. All conditions require `--check`. Use `--report` instead of `-o` or `--output-format` for this mode.
- Exit 3 indicates a valid graph whose selected view failed a requested condition. A report requested via `--report` is still written.

A parse error leaves an existing report untouched. Inspect the exit status before consuming it. Selection happens before the checks. A cycle outside a filtered neighborhood does not affect its result. [Highlighting](highlights.md#check-the-full-drawing) leaves the entire graph in scope.

When a crossing cap fails, include `--explain-crossings --report FILE` to locate the edge pairs responsible. See [crossing diagnostics](ordering.md#diagnose-crossings).

## Check the best routes

```sh
./rankline examples/interchange.rank --check --route start end \
  --max-route-cost 4 --min-disjoint 2 --report connectivity.json
```

Both conditions pass. `--min-disjoint` automatically records a [route and cut certificate](costs.md#how-many-routes-can-avoid-sharing-links). Cost is the number of hops unless `--weighted` reads costs from edge labels. These limits require `--route` and `--check`, accept unsigned 64-bit integers, and are inclusive. If the destination cannot be reached, route selection itself fails with status 1. With two revision panels, each is checked separately.

Add `--min-node-disjoint 2` to the interchange check to require independent stops. It exits 3 because every fastest route passes through `hub`. Either disjointness option records [both certificates](costs.md#can-routes-avoid-sharing-stops) in the report. With the express example the following requirements all pass.

```sh
./rankline examples/express.rank --weighted --route start end --check \
  --max-route-cost 18 --min-disjoint 3 --min-node-disjoint 3
```

## Limit movement between revisions

Use `--check --compare BASE --compare-view both` for a stability check. The following example allows seven nodes to change layer while requiring every comparable pair to keep its relative order.

```sh
./rankline examples/lanes-next.rank --compare examples/lanes.rank \
  --compare-view both --check --max-reversed-pairs 0 --max-layer-moves 7 \
  --report movement-check.json
```

The command exits **3**. Both drawings pass their own checks, but three pairs reverse. In the [recorded failure](movement-check.json), `checks.reversal_witness` names `x` and `y`. They shared layer 2 in the baseline and share layer 3 in the new graph, with `y` now first. Report layer indices start at zero. For an offending layer change, inspect `order_comparison.moved_layers`.

Add `--align-order` and the same limits pass. The tradeoff in the [parcel diagram](aligned.svg) is three crossings. Add `--max-crossings 2` to make the current panel fail instead. Each requested limit is inclusive and accepts an unsigned 64-bit integer.

Only pairs that share a layer in both drawings can reverse. Added and removed IDs are excluded. A node moving several layers counts as one move. Either stability limit can fail the combined `checks.passed` even if both entries under `panels` pass individually. A failed reversal limit always records one actual pair. The witness is deterministic across equivalent input orderings.

## Read the witness

The [sample validation report](cycle-check.json) contains `checks.passed`, `acyclic_required`, `max_crossings` and `cycles`. The last field has one entry per cyclic component, in order, even without `--acyclic`. Each witness is a sequence of indices into `nodes`, or `overview.nodes` when [cycles are collapsed](overview.md). Convert it to human-readable IDs with

```sh
python3 - <<'PY'
import json
with open("docs/cycle-check.json", encoding="utf-8") as file:
    data = json.load(file)
nodes = data.get("overview", data)["nodes"]
for cycle in data["checks"]["cycles"]:
    print(" -> ".join(nodes[i]["id"] for i in cycle["witness"]))
PY
```

The sample prints `review -> revise -> review`. The first and last vertex are the smallest ID in that component. The witness takes the fewest edges back to this root, breaking ties lexicographically by the sequence of IDs. A loop on the root gives `[root,root]`. A shorter cycle elsewhere in the component may exist.

A reverse breadth-first search starts at every component root. It follows only edges internal to that component. For each node, the search records which outgoing neighbor reaches the root with the fewest remaining steps. This computes all witnesses in linear time and space in the graph size.
