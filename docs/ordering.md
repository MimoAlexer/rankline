# Crossing minimization

Run these commands to compare the same ten links in canonical and optimized order.

```sh
./rankline examples/desks.rank --direction lr --stats --passes 0 -o build/desks-before.svg
./rankline examples/desks.rank --direction lr --stats -o build/desks-after.svg
```

| Canonical, 8 crossings | Certified optimum, 0 crossings |
| --- | --- |
| ![Two independent switchboards in canonical order](desks-before.svg) | ![Each switchboard has its own crossing-free ordering](desks-after.svg) |

By default, longest paths in the condensation DAG set each node's rank. Use [`--compact-ranks`](ranks.md) to minimize the number of routing vertices before crossing reduction. Each strongly connected component (SCC) forms a single block. The member order is set by IDs or [`--compact-cycles`](cycles.md) before crossing optimization and stays fixed throughout it. A long edge gets its own routing vertex on every intermediate rank. After expansion, the optimization problem is to order the blocks on each rank.

A crossing is a strict reversal of two edge segments across a boundary between ranks. Shared source and target positions do not contribute. A Fenwick tree counts earlier target positions greater than each new position, adding all segments of a source only after querying them. The objective excludes the internal geometry of a cycle. `optimal: true` certifies the least possible value for this objective under these rank and block constraints.

## Move a block several places

On large graphs, an adjacent swap can leave the score unchanged even when a move past two or more neighbors would help. Try sifting to search those positions.

```sh
./rankline examples/deliveries.rank --explain-crossings --stats -o deliveries-before.svg
./rankline examples/deliveries.rank --sift 12 --explain-crossings --stats \
  --report deliveries.json -o deliveries.svg
```

| Default layout, 9 crossings | Sifted layout, 5 crossings |
| --- | --- |
| ![Deliveries from farms to market, after regular sweeps](deliveries-before.svg) | ![Sheds and farms reordered to reduce crossings](deliveries.svg) |

The delivery network begins with 35 crossings. Even 24 ordinary passes stop at nine. The [sifted report](deliveries.json) shows the four crossings saved after ordinary reduction. In this case, a separate exact run proves that five is the minimum.

```sh
./rankline examples/deliveries.rank --exact-budget 777600 --check \
  --require-optimal --max-crossings 5 --stats
```

`--sift N` considers up to `N` neighboring blocks in either direction. The default is zero, and the maximum is 24. Every SCC moves as a unit. A routing vertex takes one slot. Rankline scans layers forward and then backward. Within each layer it visits blocks in their order at the start of that scan, evaluating the net change on both adjacent boundaries.

A block can pass a neighbor even when that first step costs crossings. The final insertion must improve the total. Equal gains favor a shorter move, then the earlier slot. A required order stops the search in that direction. The solver recounts the final crossings from scratch and checks the sum of the individual improvements.

For a positive radius the `sifting` object records `radius`, legal destinations scored in `trials`, accepted insertions in `moves`, the previous layout score in `crossings_before` and the net saving in `crossings_removed`. The top-level `crossings_before` remains the initial score before any reduction. A zero-pass request or a minimum already proved by the ordering solver skips both scans.

Each block visits at most `4 × N` destinations across both scans. A larger radius can change subsequent choices, so compare final counts when tuning. Sifting never makes the default result worse for the same settings. A nonzero result may still be unproven. Run `make sift-bench` to [measure the tradeoff](benchmark.md#block-sifting-in-1440).

## Try several starting orders

Sometimes a good order leaves no single improving insertion. On the audio patch bay, starting again from the initial order helps even though that order has 36 crossings. Reversing it at the block level improves the score further.

```sh
./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 -o first.svg
./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 \
  --sift-starts 8 --stats --report starts.json -o starts.svg
```

| One start, 16 crossings | [Best of eight](patchbay-starts.json), 11 crossings |
| --- | --- |
| ![Audio patch bay after ordinary sifting](patchbay-first.svg) | ![Inputs regrouped with fewer crossings](patchbay-starts.svg) |

The first three final counts are 16, 14 and 11. Starts four and five also reach 11, so the third layout stays. The last start ends at 24 and is discarded. The [separate exact run](patchbay.json) proves 11 is the minimum. The heuristic run marks `optimal` false because it did not prove that itself.

`--sift-starts K` takes 1 through 8 and requires a positive `--sift` radius. Each start uses the same two scans. Rankline runs the first `K` of the following orders. The best order means the winner so far.

| Start | Order before the scans |
| ---: | --- |
| 1 | Winner of ordinary reduction |
| 2 | Initial legal order before reduction |
| 3 | Reverse the blocks of each initial layer |
| 4 | Reverse the blocks of each layer in the best order |
| 5 | Reverse neighboring pairs in layers 0, 2, 4, … of the best order |
| 6 | Reverse neighboring pairs in layers 1, 3, 5, … of the best order |
| 7 | Reverse groups of three consecutive blocks throughout the best order |
| 8 | Reverse groups of four consecutive blocks throughout the best order |

Groups start at the first block. A shorter last group reverses too. The order inside a cycle stays fixed. Stable topological sorting restores all ordering rules before scoring a changed starting order. Ranks, routes and the exact search budget remain fixed. A start wins only with a strictly lower score, so increasing `K` can never hurt the result when other settings stay the same.

For `K` above one, `sifting.starts` records the requested count and `sifting.runs` lists each attempted order with its before and after crossings, trials and moves. `winner` is one-based. A zero score ends the search. If `--passes 0` or a proof skips sifting, `runs` is empty and `winner` is null. Aggregate trials and moves include discarded starts. `crossings_removed` measures the net improvement over ordinary reduction, so do not sum the individual savings.

Run `make starts-bench` for [time and quality measurements](benchmark.md#multiple-starts-in-1510).

## Diagnose crossings

```sh
./rankline examples/biclique.rank --explain-crossings --report build/crossings.json -o build/crossings.svg
./rankline examples/biclique.rank --check --max-crossings 2 --explain-crossings --report build/failed.json
```

The first command creates this [drawing](crossings.svg) and [report](crossings.json). The second exits 3 and still provides the diagnostic report. The example is a complete link from two studios to three channels. For every pair of channels, one pair of edges between them and the two studios has to cross. There are three pairs of channels, so the minimum is three crossings.

Add `--explain-crossings` to an SVG or a layout report. For graph exports or `--check`, also supply `--report FILE`. The option leaves all coordinates and routing decisions unchanged. It makes participating SVG arrows thicker, using magenta on color backgrounds or a long-short dash in monochrome. Each arrow carries a `data-crossings` count and a tooltip.

In the JSON, `crossing_details` has two arrays.

- `boundaries[r]` counts pairs between `layers[r]` and `layers[r+1]`. It includes `before`, `after`, and `example`, one pair of indices in `paths` crossing on that boundary in the final layout. The example is `null` when none remain.
- `edges[e]` counts all crossing incidences along `paths[e]` before and after optimization. If the same two routes cross on two different boundaries, each route receives two counts. Same-rank edges always receive zero.

The sum over boundaries equals the global count. The sum over edges equals twice that count. For the broadcast example, the six final edge counts are `[0,1,2,2,1,0]`. Its first pair of crossing arrows can be read with

```sh
python3 - <<'PY'
import json
from pathlib import Path
d = json.loads(Path("docs/crossings.json").read_text(encoding="utf-8"))
for e in d["crossing_details"]["boundaries"][0]["example"]:
    p = d["paths"][e]
    print(d["nodes"][p[0]]["label"], "->", d["nodes"][p[-1]]["label"])
PY
```

```text
Studio A -> Remote
Studio B -> Local
```

A forward Fenwick sweep finds inversions with earlier sources. Tracking the farthest earlier target yields a concrete example without enumerating pairs. A reverse sweep credits the other endpoint of each inversion. Both sweeps query all edges sharing a source before inserting them. For `S` interlayer segments and maximum rank width `W`, counting takes `O(S log(W+1))` plus linear time to prepare the rows. Memory is linear in the expanded graph size.

## List crossing pairs

To identify both arrows involved in a crossing, add `--crossing-pairs N` to a report. Start at zero or use `--crossing-offset O` to skip the first `O` crossings of the final layout. This also enables `--explain-crossings`, so the [highlighted drawing](crossings.svg) and counts match a normal explanation.

```sh
./rankline examples/biclique.rank --crossing-pairs 2 --report studio-page.json -o studio.svg
./rankline examples/biclique.rank --output-format report --crossing-pairs 2 \
  --crossing-offset 2 -o studio-tail.json
```

The [first page](studio-page.json) has two entries and one remaining. The [second page](studio-tail.json) has the last entry.

| Offset | Path indices | First arrow | Second arrow |
| ---: | --- | --- | --- |
| 0 | 1, 3 | Studio A → National | Studio B → Local |
| 1 | 2, 3 | Studio A → Remote | Studio B → Local |
| 2 | 2, 4 | Studio A → Remote | Studio B → National |

Add `--geometry` to [locate the intersections on the drawing](geometry.md#locate-crossings-on-the-page). Coordinates are aligned with the requested items.

Read `crossing_details.pairs.items`. Each record gives the zero-based `boundary` between that layer and the next, plus `edges` with two indices into `paths`. The first arrow has the earlier source slot and later target slot on that boundary. The same two long arrows can cross on several boundaries. Each occurrence has its own entry. An endpoint shared on the boundary never counts, and arcs within cycles do not enter this list.

The page also reports `limit`, `offset` and `remaining`. Advance by the number of returned items until `remaining` is zero. The limit is 1 to 50,000. The offset is an unsigned 64-bit integer. Offsets at or beyond the end give an empty page. With two comparison panels, the same request applies independently to both layouts. When a check fails, the side report still includes the requested page.

For repeatable paging, keep the graph and layout options fixed. Rankline sorts by boundary, then by the second arrow's source slot and path index. For each second arrow, crossings follow the first arrow's target slot, source slot and path index. Slot order follows the stored layers even when the drawing is rotated.

The counting pass skips entire groups of inversions using totals. Within the requested range, a Fenwick tree locates a target slot by cumulative count and an arrival list chooses the earlier arrow at that slot. For `K` returned items the extra time is `O(S + K log(W+1))` over counting, independent of the number skipped. Temporary storage is linear in the current boundary and the returned page. [Benchmark the last page among 1,248,512,500 crossings](benchmark.md#crossing-pages-in-1520).

## Order nodes within a layer

```sh
./rankline examples/braid.rank --before a b --before x y \
  --explain-crossings --stats --report routing.json -o routing.svg
./rankline examples/braid.rank --before a b --before x y \
  --check --require-optimal --max-crossings 1
```

![Piano precedes Guitar and Channel 4 precedes Channel 5, leaving one unavoidable crossing.](pinned.svg)

The [fixture](../examples/braid.rank) connects Piano (`a`) to Channel 5 (`y`) and Guitar (`b`) to Channel 4 (`x`). The two requested orders force those links to cross. The remaining links stay free. The [report](pinned.json) verifies a reduction from ten to one and certifies the constrained minimum.

- `--before A B` puts A left of B for `tb` and `bt` flow. It puts A above B for `lr` and `rl`. The rule permits other nodes between A and B.
- Use IDs visible after selection, reduction and cycle collapse. A rule involving a member of an SCC moves the entire block. Inside one SCC, the default requires ascending ID order. Add `--compact-cycles` to enforce a different legal order.
- Repeating a pair has no effect. Missing IDs, different layers, a self-pair, reversed fixed SCC order and cyclic rules produce an input error. Rules affect layout and stay out of graph exports. Request a report or statistics if the primary output is graph data.
- Constrained reports include `precedence` as sorted unique pairs of real node indices and `initial_layers` as the first feasible order. `--passes 0` retains that order. Crossing counts and explanations start from it.

The solver applies a stable topological sort to the canonical order and each proposed sweep order. It chooses the earliest available block according to the proposal. Adjacent swaps preserve direct rules, which also preserves their transitive implications. Exact search counts and visits only orders that meet every rule. Independent parts linked by an order rule are optimized together.

## Save and reuse node order

A recurring diagram can keep its familiar row or column order as links change. Start with a few rules or export the order of all visible nodes.

```sh
./rankline examples/braid.rank --order-file examples/channels.order \
  --output-format order -o stage.order --stats
./rankline examples/braid.rank --order-file stage.order -o stage.svg --stats
```

The [initial file](../examples/channels.order) lists two chains.

```text
u < v < w < x < y    # Channel 1 through Channel 5
a < b                # Piano before Guitar
```

The first command finds the minimum of one crossing with 900 work units. It writes the chosen instrument order `e < d < c < a < b` and the full channel order as consecutive pairs. The second command starts with those positions and retains the one required crossing. A new node may appear anywhere between saved nodes. A routing point on a long edge can move, so replay can change the path coordinates.

- Use one chain per line with at least two IDs. The less-than sign means “comes before.” Spaces are optional. A chain `a < b < c` is equivalent to `--before a b --before b c`. Additional rules can share nodes.
- Use Rank syntax for IDs, including double quotes for IDs such as `"Mix < 1"`, `"A #2"` or `"007"`. A `#` outside a quoted ID starts a comment. Blank lines, empty files and comment-only files are valid.
- Supply at most one named order file. The graph can still come from stdin in any supported format. Order files use UTF-8 and accept an initial BOM and CRLF. The limits are 8 MiB per file, 65,536 bytes per line, 96 bytes per decoded ID and 50,000 listed pairs before deduplication.
- File rules and `--before` apply together. Missing IDs and rules that span layers, split an SCC or contradict each other fail with exit code 1. After changing a selection, collapsing cycles or moving a node between layers, edit the affected lines or regenerate the file.
- The exporter omits singleton layers, virtual vertices and absolute coordinates. It writes one adjacent pair per line even for very wide layers. A layer heading is a comment. Keep the input, output and report paths distinct.

## Save an aligned group

The [opening-night file](../examples/gala.order) asks for three sign-offs to share a layer. A separate line specifies the order of those tasks within it.

```text
proofs = rehearsal = crew
proofs < rehearsal < crew
```

Use one operator per line. Each adjacent pair counts toward a shared limit of 50,000. Quote IDs containing either operator. Equality groups can branch, overlap or repeat in either direction. Two identical adjacent IDs are invalid. Group assignment happens before checking the order, regardless of file order.

```sh
./rankline examples/gala.rank --order-file examples/gala.order -o opening.svg
./rankline examples/gala.rank --order-file examples/gala.order --output-format order -o opening.order
./rankline examples/gala.rank --order-file opening.order -o replay.svg
./rankline examples/matinee.rank --reuse-order examples/gala.order \
  --report matinee.json -o matinee.svg --stats
```

Export first writes each explicit group as consecutive `=` pairs in ID order, including all members of any SCC touched by the group. It then writes `<` pairs in the final visual order. Groups do not record absolute layer numbers. Use the same layout options, including `--compact-ranks` and `--compact-cycles` if applicable, for strict replay.

![Proofs and Stage crew on the same layer after the rehearsal is removed](matinee.svg)

The matinee omits Rehearsal, the middle ID in both original lines. Strict replay would fail. `--reuse-order` joins equality groups before dropping missing IDs, so Proofs and Stage crew still share a layer. It projects the remaining order onto those layers. In the [report](matinee.json), `order_reuse.layer_pairs` lists the surviving equality pairs in ascending index order. The field is omitted when no such pair survives. The separate `pairs` list preserves the requested direction of the ordering.

Both operators contribute to the distinct matched and missing ID counts. Only `<` lines contribute to the saved chain count. A projected group that would contradict a new dependency still fails with the conflicting links.

## Reuse order after a graph change

`--order-file` checks every rule strictly. For a new revision or a selection with fewer nodes, save the previous layout's visible order and replay it using `--reuse-order`.

```sh
./rankline examples/braid.rank --order-file examples/channels.order \
  --output-format order -o stage.order
./rankline examples/second-show.rank --reuse-order stage.order --explain-crossings \
  --report second-show.json -o second-show.svg --stats
```

![The updated mixer retains Piano above Guitar and routes Cello through Reverb](second-show.svg)

In the [second show](../examples/second-show.rank), Drums (`d`) and Channel 2 (`v`) drop out. The mixer gains a flute and a sixth channel. Reverb moves Channel 3 (`w`) to a later layer.

| Saved chain | Current constraints |
| --- | --- |
| `e < d < c < a < b` | `e < c < a < b` |
| `u < v < w < x < y` | `u < x < y`, with `w` on its own layer |

The [report](second-show.json) records `order_reuse.chains` (two original chains), `matched` (eight IDs still visible), `missing` (sorted absent IDs) and `pairs` (five sorted node-index pairs). `precedence` combines them with any additional `--before` pairs. The starting order has two crossings. The drawing has one, which the remaining rules force.

Rankline checks the saved pairs before matching IDs. Pair lines can be shuffled and duplicates are harmless. Order rules must form disjoint chains. The entire file may name up to 10,000 distinct IDs across either operator. Cycles and branches fail even if their IDs have disappeared. Use `--order-file` to specify an arbitrary partial order directly.

Within each chain, each current layer inherits the relative order of its remaining IDs. Two separate saved chains impose no order on each other, even if some of their IDs now share a layer. Node identity comes from the ID after filtering and cycle collapse. Only IDs named in the file contribute to the counts. If neither kind of pair survives, only explicit `--before` and `--same-layer` rules remain. A conflict with a new SCC's fixed order is an input error. Add `--compact-cycles` to let the SCC accept a compatible saved sequence.

## Whole-graph search

Without ordering rules, the initial order is SCCs by least ID, then routing vertices in canonical edge order. `--passes 0` preserves that order. Positive pass counts alternate downward and upward sweeps. Each sweep sorts blocks by the exact rational average of adjacent positions, breaking ties by their current position. An adjacent exchange is accepted only if the combined cost of its two neighboring boundaries decreases. Rankline retains the best complete order seen throughout the search.

If the best count is positive and the graph is small enough, a dynamic program lists every legal permutation of each layer's blocks. For each order on rank `r`, the minimum prefix cost equals the minimum over orders of rank `r-1` of their known prefix cost plus crossings at this boundary. Remembering a minimizing predecessor reconstructs a complete optimum. Ties keep the existing layout.

The default exact budget is 250,000 work units. Each boundary is charged the product of the two legal order counts times the number of vertices and segments at that boundary. Rankline caps the count before allocating order tables. Over-budget layouts can still have zero crossings. A positive count with `optimal: false` is an upper bound.

## Control exact search

```sh
./rankline examples/patchbay.rank --exact-budget 345600 --direction lr \
  --report build/patchbay.json -o build/patchbay.svg --stats
```

![Five inputs connected to five outputs with the proven minimum of eleven crossings](patchbay.svg)

The [patch bay](../examples/patchbay.rank) has two ranks of five blocks each and fourteen edges. Its exact search costs `5! × 5! × (5 + 5 + 14) = 345,600` units. Exhaustive enumeration of all 14,400 order pairs in the test suite independently confirms the minimum. On this example the default eight passes give the following results.

| Budget | Final crossings | Certified | Exact work |
| ---: | ---: | --- | ---: |
| 0 | 16 | No | 0 |
| 250,000 | 16 | No | 0 |
| 345,599 | 16 | No | 0 |
| 345,600 | 11 | Yes | 345,600 |
| 5,000,000 | 11 | Yes | 345,600 |

### How order rules affect the budget

```sh
./rankline examples/patchbay.rank --before a b --check --require-optimal \
  --max-crossings 11 --exact-budget 172800 --stats
```

If `a` must precede `b`, exactly half the left orders remain legal. The solver now needs `60 × 120 × 24 = 172,800` units and proves the same 11 crossings. A proof under a rule applies to layouts that obey that rule. Add rules only when the resulting order makes sense for the diagram.

A layer without rules uses a bounded factorial. With rules, a block becomes available once all its predecessors have been placed. For up to 18 blocks Rankline remembers how many orders complete each remaining subset. Larger layers use an explicit stack and a sorted set of available blocks. Every permutation of that available set can start a legal continuation, so a large frontier quickly rules out an unaffordable search. For example, a fully ordered layer of 5,000 blocks contributes just one order. Unconstrained routing vertices remain free to move in every case.

### Search diagnostics

Use `--exact-budget N` for any integer from 0 to 5,000,000. This limits estimated dynamic programming work. It is independent of elapsed time, parser cost and the number of heuristic passes. Zero disables exhaustive search while retaining the sweeps. `--passes 0` disables all optimization, including exact search. A zero-crossing result is certified even with both settings zero.

Specifying `--exact-budget`, `--lower-bound` or `--require-optimal` adds `search` to the [layout report](patchbay.json).

| Field | Meaning |
| --- | --- |
| `budget` | User cap, or the default with `--require-optimal`. |
| `reserved` | Structural cost allocated before heuristic passes. |
| `work` | Actual exact work charged. This can be lower than `reserved` when a heuristic found zero crossings. |
| `exact_runs` | Number of dynamic programs executed. |
| `parts` | Weak components considered independently after joining those linked by ordering rules, or zero for a connected or unsplit graph. |
| `sections` | Present after a fixed-layer split. Counts all resulting tasks, including unsplit weak components. |
| `proof` | `zero` for a zero count, `lower_bound` for a tight structural bound, `global` for the whole graph, including fixed-layer proofs, `components` for a sum over weak components, or `null` when unproven. |

## Unavoidable crossings

```sh
./rankline examples/cells.rank --passes 0 --lower-bound --explain-crossings \
  --stats --report bound.json -o cells.svg
```

![An assembly process with two fixed groups and two destinations. The affected arrows are highlighted.](bound.svg)

The [assembly graph](../examples/cells.rank) has seven unavoidable crossings. The [report](bound.json) lists the counts for each boundary. Two kinds of evidence contribute to the count in this example.

1. **Complete rectangles.** Two distinct sources and two distinct targets with all four links form a rectangle. One pair of opposite corners crosses in every legal ordering of those two layers. Every crossing pair identifies its four endpoints, so different rectangles cannot count the same crossing.
2. **Fixed pairs.** Suppose the two sources belong to one SCC and the two targets to another. The orders inside each component are fixed. If these two arrows cross, rearranging whole components cannot separate them.

Some rectangles use a single source SCC and a single target SCC. Their mandatory crossing already appears among the fixed pairs. The bound subtracts this overlap.

| Boundary | Rectangles | Fixed pairs | Overlap | Lower bound |
| --- | ---: | ---: | ---: | ---: |
| First to second | 1 | 6 | 1 | 6 |
| Second to third | 1 | 0 | 0 | 1 |
| Total | 2 | 6 | 1 | **7** |

`lower_bound.total = rectangles + fixed_pairs - overlap + group_bonus + order_bonus`. Treat absent bonus fields as zero. The `gap` is `crossings_after - total`. A zero gap proves optimality. A positive gap is only an upper limit on possible improvement. Exact search may already have proved that a layout with a positive gap is optimal.

Use `--lower-bound` with a report, `--stats` or `--check`. The calculation leaves the SVG, orders and exact work unchanged. A positive count matching the bound sets `search.proof` to `lower_bound`. Zero-crossing layouts retain `zero`. A loose bound preserves the original proof status.

### Crossings forced by order rules

```sh
./rankline examples/docks.rank --order-file examples/docks.order --exact-budget 0 \
  --lower-bound --explain-crossings --report docks.json -o docks.svg
```

![Two outer gates reach the first and fourth docks. The two inner queues go straight across.](docks.svg)

The [dock assignment](../examples/docks.rank) has two queues between a north gate and a south gate. The [rules](../examples/docks.order) let the queues exchange places and fix the docks in numerical order. Switching the queues eliminates one crossing. The four highlighted arrows still cross five times, all unavoidable.

In the [report](docks.json), `rectangles` contributes one. The rules force five crossing pairs (`order_pairs`). The gate links to Docks 1 and 4 form a rectangle, so one forced pair is already covered (`order_overlap`). The remaining four supply `order_bonus`. The total of five proves optimality even with an exact budget of zero.

A pair is forced if the two sources have a required order and the two targets have the opposite required order. This includes transitive rules, branches and the order within each SCC. The original `fixed_pairs` counter already covers the case where the two sources share one SCC and the two targets share another. The new counters exclude those pairs. Reports omit the three order fields when `order_pairs` is zero.

On each boundary the solver adds `max(0, order_pairs - order_overlap - group_bonus)` as `order_bonus`. A [grouped rectangle](#connections-between-whole-groups) may witness a crossing already forced by the rules, so the stronger of the two bonuses wins. The overall report sums the per-boundary values, including the bonuses.

The implementation works on 1,024 arrows at a time. It propagates arrow sets through the precedence graph in both directions. An intersection identifies links whose source is later and whose target is earlier. Shared endpoints are removed. Two more intersections check whether the opposite corners of a rectangle exist. Four 1,024-bit sets per real node use 5,120,000 bytes at the node limit, in addition to the graph and ordinary layout storage. Run `make bound-bench` to exercise this case.

### Connections between whole groups

```sh
./rankline examples/channels.rank --passes 0 --lower-bound --explain-crossings \
  --stats --report channels.json -o channels.svg
```

![Two sources, Primary and Backup, connect to both a left and a right destination cycle.](channels.svg)

In the [channel example](../examples/channels.rank), Primary and Backup each connect to members of both destination groups. No pair of **individual** destinations receives links from both sources. Whichever group appears first, one pair of arrows must cross. The [report](channels.json) shows `rectangles: 0`, `fixed_pairs: 0` and `group_bonus: 1`.

Classify a crossing by whether its two sources share an SCC and whether its two targets share an SCC. When both pairs do, it is already counted exactly in `fixed_pairs`. For each remaining class, the solver compares the original rectangle count with a second count after grouping endpoints.

| Class | Second count |
| --- | --- |
| Shared source SCC only | Within each source SCC, count complete rectangles between source members and distinct target groups. |
| Shared target SCC only | Within each target SCC, count complete rectangles between distinct source groups and target members. |
| Neither pair shares an SCC | Count complete rectangles between distinct source and target groups. |

Multiple arrows in a single corner of a grouped rectangle count once. Each complete rectangle still forces at least one crossing because members of each SCC are consecutive. The two counts for a class may cover the same pairs, so only their maximum is valid as a combined lower bound. The three classes are disjoint. The sum of the positive differences over classes and boundaries gives `group_bonus`. This field is omitted when zero.

### How the count scales

Each real node gets a separate incoming and outgoing copy so different boundaries stay independent. Each private routing vertex has degree one on a boundary, so its segments cannot participate in either witness. A degree-ordered traversal counts two-step paths sharing endpoints, charging every rectangle to its unique maximum vertex by degree and ID. Grouping middle vertices by SCC gives the overlap count. A Fenwick inversion count inside each pair of SCCs gives the fixed total. If a multi-member SCC is present, the same two-step traversal also counts rectangles in each of the three grouped graphs.

For `V` real nodes and `E` original edges the counting step takes `O(V + E sqrt(E))` time and linear additional memory. It never lists every crossing. The native test `make test-bound` checks 196,608 small layouts and a complete 200-by-250 graph with 50,000 links. The latter has `19,900 × 31,125 = 619,387,500` unavoidable crossings.

## Independent groups

If the full layout remains uncertified, rankline also tries independent parts. Ignore edge direction to find weakly connected components in the expanded graph. This is different from the SCCs used to handle cycles. No edge, including any segment of a long route, joins two different weak components.

1. Project any full layout onto each part. All within-part crossings stay unchanged. All remaining crossings have nonnegative cost. The sum of independent minima is a lower bound for every full layout.
2. Concatenate part orders in the same sequence on every rank. Edges in different parts cannot cross. The sum of the part costs is attainable, so joining exact solutions proves the full optimum.
3. Compare the joined order with the whole-graph solution. Keep the original order on a tie, upgrading its certificate if the joined order proves optimality. Preserve global node, component and routing indices throughout.

Exact searches share one limit. Schedule sections by increasing structural cost and break ties by least real node ID of the part, then section start rank. For each part with nonzero canonical crossings, reserve its cost if it fits before running the heuristic. An oversized part consumes nothing. Increasing the budget keeps affordable smaller searches. Changing the number of passes cannot reallocate the exact budget. The final drawing still concatenates parts by least real ID.

Each desk above costs `3! × 3! × (3 + 3 + 5) = 396` units. Together they cost 792 after splitting. A direct two-layer enumeration would need `6! × 6! × 22 = 11,404,800` units. See the [3,600-node benchmark](benchmark.md) for a larger example.

## Fixed layers

```sh
./rankline examples/dispatch.rank --direction lr --explain-crossings \
  --exact-budget 474 --report dispatch.json -o dispatch.svg
./rankline examples/dispatch.rank --check --require-optimal --max-crossings 1
```

![Three desks feed one daily edition, which goes to eight cities. Two highlighted arrows cross before the edition.](dispatch.svg)

The [regional desk](../examples/dispatch.rank) sends every story through Daily edition. Its layer admits only one order, so the three earlier layers can be optimized independently of the eight destinations. The two sections share Daily edition. Each boundary belongs to exactly one section. This works for an entire fixed-order SCC as well. With several blocks, a split is safe only when the legal order is unique.

The solver prefers such a cut before enumerating the entire layout. In this example the first two boundaries cost `3! × 3! × (3 + 3 + 6) = 432` and `3! × 1! × (3 + 1 + 3) = 42`. The destinations already have zero crossings because every link shares its source. Skipping those permutations saves `1! × 8! × (1 + 8 + 8) = 685,440` work units.

At a budget of 473, the heuristic leaves two crossings. At 474, the [report](dispatch.json) proves that one crossing is the minimum. It lists two sections, one exact computation and 474 units of work. Higher budgets keep that same proof. The test suite checks both sides of the cutoff and cases with multi-node SCCs, extra routing vertices and multiple weak components.

### When rules fix an entire layer

```sh
./rankline examples/relay.rank --before n m --exact-budget 498 \
  --explain-crossings --stats --report relay.json -o relay.svg
```

![Two ordered broadcast feeds send audio to eight venues. Crossings only occur before the feeds.](relay.svg)

The [festival relay](../examples/relay.rank) keeps West feed (`n`) above East feed (`m`). The venues are already in order. The first two boundaries cost `3! × 3! × (3 + 3 + 6) = 432` and `3! × 1 × (3 + 2 + 6) = 66`. Skipping the clear final boundary saves `1 × 8! × (2 + 8 + 8) = 725,760` work units.

With a budget of 497, five crossings remain unproven. At 498 the [report](relay.json) certifies four, with `sections: 2` and `exact_runs: 1`. Each section can be solved on its own because every feasible drawing has the same order at their shared layer.

To check this property, consider each consecutive pair of blocks in the initial legal order. A direct rule from each block to its successor fixes the whole chain. If any adjacent pair lacks this rule, they can swap. An indirect rule would require another block between them. A movable vertex along a long link also prevents this cut, even if all visible nodes are ordered. The solver repeats the test inside each independent group.
