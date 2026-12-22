# Compare graph revisions

Identify a changed dependency or label by comparing an older graph with its replacement. The positional input is the current graph. `--compare` takes the baseline.

```sh
./rankline examples/release-next.rank --compare examples/release.rank \
  --report comparison.json -o comparison.svg --stats
./rankline examples/release-next.rank --compare examples/release.rank --output-format changes
```

![A shipping workflow marks the added signing step in green and the edited approval step in purple](release-changes.svg)

In the [current graph](../examples/release-next.rank), a signing step sits between Build image and Approval. The [older graph](../examples/release.rank) called the approval step Review. The drawing gives counts for nodes and arrows together.

| Change | Nodes | Arrows | Total |
| --- | ---: | ---: | ---: |
| Added | 1 | 2 | 3 |
| Relabeled | 1 | 1 | 2 |
| Removed | 1 | 3 | 4 |

The default diagram shows the current graph. Added objects have heavy solid strokes. Label changes use dashed strokes. The header counts removals, and the [full report](release-changes.json) records deleted IDs and their previous labels. Removed links cannot create phantom cycles or affect crossing counts. If `--explain-crossings` is active, its emphasis takes priority on crossing arrows. Each node, edge and edge label also has a `data-change` value in the SVG.

## Inspect the earlier graph

```sh
./rankline examples/release-next.rank --compare examples/release.rank \
  --compare-view before --report baseline.json -o baseline.svg
```

![Previous release workflow with the removed scan and three links marked by dotted lines](baseline.svg)

The [baseline report](baseline.json) has five layers and twelve arrows. The [current view](release-changes.json) has six layers and eleven arrows. Each is a real graph with its own SCCs, routes and counts. Dotted strokes identify removed objects on the earlier graph. An edited object shows its original label in this view.

`--compare-view before` chooses the baseline for layout, order rules, graph exports, statistics and checks such as `--acyclic`. The report includes `comparison_view` set to `before`. `--compare-view after` is the default. The change list always describes the transition from the baseline to the current input. The result of `--unchanged` is independent of the view.

## Draw both revisions

```sh
./rankline examples/release-next.rank --compare examples/release.rank \
  --compare-view both --stats --report pair.json -o pair.svg
./rankline examples/release-next.rank --compare examples/release.rank \
  --compare-view both --fit 640x1100 -o portrait.svg
```

![Baseline and current workflows share a legend and show removed, added and edited objects](pair.svg)

The panels share a scale and retain their separate node IDs, SCCs, ranks and crossing counts. A dropped link stays on the earlier panel. A new one appears only on the current panel. With `--fit`, Rankline chooses whichever of side-by-side and stacked layouts fits both panels at the larger uniform scale. In this example 1280×720 places them side by side. A portrait viewport of 640×1100 stacks them. Without `--fit`, the arrangement closest to a 4∶3 page wins. Ties use side by side.

The [paired report](pair.json) has one `comparison`, an `arrangement` and two entries in `panels`, ordered `before` then `after`. Each `offset` is the origin of that panel within the combined logical canvas. Add it to the coordinates in `layout` before applying the outer viewport transform. The example offsets are `[0,100]` and `[904,100]`. Panel layouts match independent runs on the respective graphs at their resolved directions without an outer viewport. The combined scale applies to both.

- Each panel gets the requested pass count and exact budget. `--check` evaluates both, and `checks.passed` requires both to pass. The individual reports identify which view failed. `--stats` prints the two counts on one line.
- Explicit `--before` or `--order-file` rules must work in both views. `--reuse-order` reads one snapshot and projects it independently onto each view.
- Use `--output-format changes` for the one chronological change list. Choose a single view to export an individual graph or order.
- The SVG uses separate marker and accessibility IDs for each panel. It needs no companion images, scripts or external resources.

## Fit two graphs on a page

```sh
./rankline examples/release-next.rank --compare examples/release.rank \
  --compare-view both --direction auto --fit 1600x400 \
  --report wide-pair.json -o wide-pair.svg
```

![Wide-format comparison with both workflows reading from left to right](wide-pair.svg)

On a wide page, selecting the direction of each diagram in isolation can leave unused space. The [fitted report](wide-pair.json) shows the selected direction and scale. Both choices below draw the same graphs at 1600×400.

| Direction | Logical canvas | Uniform scale |
| --- | --- | ---: |
| `--direction tb` | 1560×1083 | 400/1083 |
| `--direction auto` | 2704×609 | 100/169 |

Here automatic fitting enlarges the labels by 60.2%. It chooses left-to-right flow in both panels. In other graphs the best directions can differ. Use an explicit `--direction` to lock both panels.

For each automatic direction, Rankline measures top-to-bottom and left-to-right placement. It tests the scale of every legal pair both side by side and stacked. This gives up to eight candidates without repeating the crossing search. Within a direction pair, ties favor side by side. Between direction pairs, ties favor the independent choices, then keeping just the baseline choice, then keeping just the current choice. With no `--fit`, the diagrams choose their directions independently by proximity to 4∶3.

## Keep the earlier node order

When reviewing a change, it can be useful to keep each row in familiar order. Compare the same route edits twice.

```sh
./rankline examples/lanes-next.rank --compare examples/lanes.rank \
  --compare-view both --stats --report lanes.json -o lanes.svg
./rankline examples/lanes-next.rank --compare examples/lanes.rank \
  --compare-view both --align-order --stats --report aligned.json -o aligned.svg
```

![Independent layouts reverse the bays to keep all routes clear](lanes.svg)

![Aligned layouts leave the bays fixed so the changed routes cross](aligned.svg)

The new barcode step moves all seven shared nodes down a layer. The three chutes and three bays form two groups of three comparable pairs. In the [independent layouts](lanes.json), reversing the bays eliminates three crossings. In the [aligned layouts](aligned.json), every pair keeps its original order and the three crossings remain.

Each paired report includes `order_comparison`. It counts real nodes present in both drawings under `shared_nodes`. The `moved_layers` array lists their changed zero-based layer numbers in ID order. Two nodes contribute to `comparable_pairs` when they share a layer in the old drawing and share a layer in the new one. The layer number may change. `inversions` counts comparable pairs that swap relative order. Added nodes, removed nodes and routing points never count.

With `--align-order`, Rankline computes the baseline order and [reuses it](ordering.md#reuse-order-after-a-graph-change) in memory. The current layout can still place additions, move routing points and change layer numbers. A cycle that makes the inherited order impossible produces an error. Both drawings honor explicit `--before` or `--order-file` rules. Choose `--reuse-order` instead if you have a separate snapshot.

Use `--align-order` with `--compare-view both` or with the default current view. In the current view the older graph only supplies the order, so layout checks apply to the current graph. In both views the current report records `order_reuse`. A constrained optimum can have more crossings than an unconstrained one.

To keep movement within a project policy, [test the number of reversed pairs and layer moves](checks.md#limit-movement-between-revisions). A failed reversal check identifies one pair in its original order.

## Show the neighborhood of an edit

```sh
./rankline examples/restoration-next.rank --compare examples/restoration.rank \
  --change-context 1 --compare-view both --stats \
  --report context-review.json -o context-review.svg
```

![The film team now reviews a proof before making the master](context-review.svg)

The [original film workflow](../examples/restoration.rank) contains 17 nodes, and the [revised workflow](../examples/restoration-next.rank) contains 18. Selecting one hop leaves four and five respectively. The two node edits and three link edits all survive. Repair frames and Quality check show where the change fits.

1. Compare both inputs by ID. Select each added, removed or relabeled node, and both ends of every added, removed or relabeled link.
2. Expand from these IDs for up to `N` hops on the union of both graphs, following links in either direction. Use `0` for just the starting set. The maximum is `10000`.
3. Keep the selected IDs wherever present and all links between them. This includes unchanged links and self-loops. A shared node always appears on both sides.
4. Apply any requested transitive reduction or cycle collapse to the selected graphs. Compare, lay out and check the results. As with `--focus`, validation concerns the selected region. Omit filters to check the complete graph.

When the graphs are equal or only a title or direction changed, both graphs stay complete. An isolated insertion or deletion can leave one side empty. In that case the smallest shared ID in byte order appears on both sides as an anchor. The anchor never expands the search. The legend marks both special cases.

The [paired report](context-review.json) records the original counts, radius, sorted starting IDs present in each revision (`seeds`), and optional `anchor` in each panel's `selection`. Counts in `comparison` describe the displayed graphs. Use `--output-format changes` to get the edit list alone. Without additional simplification it preserves the complete edit arrays, even at radius zero.

Combine `--change-context` with the default current view, the earlier view or both. Use one selection at a time. `--focus`, `--route` and `--longest` each define a different starting set.

## Review a build

```sh
./rankline examples/release-next.rank --compare examples/release.rank \
  --check --unchanged --report check.json
```

This example exits **3** because the revisions differ. The report still includes `checks.passed` and `comparison`. Use this for a generated graph that should match a committed reference. To accept differences and inspect what changed, request `--output-format changes`. A comparison against the same file succeeds.

## Match objects across formats

```sh
./rankline examples/release.rank --output-format json -o old.json
./rankline examples/release-next.rank --compare old.json --base-format json \
  --output-format changes -o edits.json
```

Both files default to Rank text. `--input-format` selects the format for both unless `--base-format` overrides the baseline. With [`--input-format auto`](../README.md#detect-the-input-format), Rankline detects each graph independently. Use `--stats` to confirm each detected format. Only one input may use standard input. The two graph inputs can refer to the same file. Use distinct paths for any order file, primary output and report.

- Nodes match by decoded ID. Edges match by the ordered source and destination IDs. Reversing a link gives a removal and an addition. Inserting an ID that sorts first leaves all old identities intact.
- Canonical parsing removes duplicate edges. Changing the order of declarations, whitespace or equivalent escapes makes no difference.
- The comparison uses the input title and direction. Rendering choices such as `--direction`, theme, wrapping and order constraints do not change the comparison.
- Both inputs go through the same requested selection, transitive reduction and cycle collapse. Comparing collapsed views can hide internal edits. To find every graph change, omit those options. A route or focus ID must be available in both inputs.
- To preserve row or column order, export the older drawing with `--output-format order` and [reuse the snapshot](ordering.md#reuse-order-after-a-graph-change) on the current drawing.

## JSON changes

The [change list](changes.json) is the same object found under `comparison` in a layout report. It has its own `schema` number, `equal` flag, two summaries (`before` and `after`), and `nodes` and `edges` arrays sorted by ID or endpoint IDs.

```json
{"id":"review","change":"relabeled","before":"Review","after":"Approval"}
```

```json
{"from":"review","to":"revise","change":"relabeled","before":"","after":"Send back"}
```

A null side means the object was absent on that side. An empty string represents a present edge without a label. Node labels include the default ID when no explicit text was provided. A changed title or direction makes `equal` false even when both change arrays are empty.

A changes-only export omits layout. It can compare a graph that exceeds the routing limit. A requested layout report or `--stats` still computes the selected layout. Each revision must satisfy the ordinary input limits.
