# Order the members of a cycle

The [Crosstown tram](../examples/tram.rank) runs both ways between adjacent stops. Its stops all belong to one strongly connected component (SCC). Alphabetic IDs put distant stops side by side, leaving many arrows to run across the row.

```sh
./rankline examples/tram.rank -o alphabetical.svg
./rankline examples/tram.rank --compact-cycles --stats --report tram.json -o tram.svg
```

![Alphabetical order needs several stacked lanes](tram-wide.svg)

![Consecutive stops share short arcs with travel times in minutes](tram.svg)

The [original drawing](tram-wide.json) and [compact drawing](tram.json) contain the same 12 stops and 22 directed links. The orange panel shrinks from 1,036 to 280 units high. The new report records a span of 132 before compaction and 22 afterward. Each of the 22 arrows now connects neighbors. The numbers on the arrows are minutes and play no part in the ordering.

## Read the score

For each internal link, count how many neighbor intervals it spans. A self-loop contributes zero, two opposing links contribute separately, and links between components have their own interlayer crossing score. The total span is the sum of these distances. Shorter total span often reduces congestion. It gives no guarantee about pixel dimensions, internal arc intersections or the number of crossings on other layers.

- `cycle_span.before` uses the first legal order by ID, subject to explicit and saved rules. `after` uses the chosen order.
- `cycle_span.components` has one record per SCC with at least two members. Each record gives the zero-based component index, both spans and a proof flag.
- `components[i]` lists node indices in visible order. Component indices still follow the smallest original ID. Cycle witnesses still begin at that ID.
- The report's top-level `optimal` and `--require-optimal` concern crossings **between** layers, under the chosen member orders. The per-component flags concern span. A graph consisting of one SCC has no interlayer crossings, even before compaction.

## Constrain or replay the order

```sh
./rankline examples/tram.rank --compact-cycles --before park ash -o reverse.svg
./rankline examples/tram.rank --compact-cycles --output-format order -o tram.order
./rankline examples/tram.rank --compact-cycles --reuse-order tram.order -o replay.svg
```

The first command puts Parkside before Ash Grove and reverses the line. The [saved order](../examples/tram.order) reproduces the original compact SVG. Use the same flag with `--order-file` and `--reuse-order` so constraints inside a cycle can override ID order. Contradictory rules fail before drawing.

Component ordering runs after ranks and saved rules are resolved and before interlayer crossing search. It works with `--passes 0`, `--exact-budget 0`, [packed sheets](packing.md), [comparisons](comparison.md) and [rank compaction](ranks.md). `--collapse-cycles` hides the members, so the two cycle options are mutually exclusive.

## Why it works

Every internal arrow pays once at each cut through the order separating its endpoints. For up to 12 members, Rankline tabulates the cost of every subset boundary. The best completion of a prefix is the price of its boundary plus the least remaining cost after adding a legal next member. The price depends only on the subset, so at most 4,096 states are needed per SCC. Equal costs choose the smallest next ID.

Larger groups start with the first legal order and try breadth-first orders from two seeds, visiting low-degree neighbors first, and their reversals. Stable topological sorting enforces member constraints. Up to six alternating adjacent-swap scans reduce span. The original legal order is available throughout, so the resulting span cannot increase. These groups report an unproven minimum even if the result happens to be optimal.

`make test-cycle-span` checks [330,351 legal permutations](../tests/cycle_span_test.cpp) and [65,536 link patterns between reordered groups](../tests/cycle_bound_test.cpp). Run `python3 tests/cycle_span.py ./rankline` for [CLI checks](../tests/cycle_span.py) or [`make cycle-span-bench`](benchmark.md#cycle-span-in-1670) for the 10,000-stop stress case.
