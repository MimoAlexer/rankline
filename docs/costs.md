# Routes by cost

Which transfer reaches the airport fastest? A direct link wins a hop-count search. It can still take longer than a trip with connections.

```sh
./rankline examples/connections.rank --route center terminal --weighted \
  --highlight --stats --report travel.json -o travel.svg
```

![Two 18-minute airport trips highlighted through Riverside or Park and Station](weighted.svg)

| Trip | Links | Minutes |
| --- | ---: | ---: |
| City center → Airport | 1 | 28 |
| City center → Riverside → Airport | 2 | 7 + 11 = 18 |
| City center → Park → Station → Airport | 3 | 5 + 6 + 7 = 18 |

The [network](../examples/connections.rank) includes longer detours and a cycle. The two cheapest routes together use five nodes and five links. The [report](weighted.json) records `distance` of 18, `shortest_paths` of `"2"`, `min_hops` of 2 and `max_hops` of 3. The `cost_model` is `edge_labels`. Omit `--highlight` to draw only the cheapest routes. Omit `--weighted` to minimize hops.

To include slower alternatives, [set an allowance](corridors.md#allow-extra-minutes) with `--corridor center terminal --weighted --detour 8`. This includes any link on a trip of at most 26 minutes.

## Find the links shared by every best route

```sh
./rankline examples/harbor.rank --route start gallery --weighted \
  --explain-route --highlight --stats --report harbor.json -o harbor.svg
```

![Four equally fast routes share a single ferry between West pier and East pier](harbor.svg)

The shuttle or the river walk takes ten minutes to reach West pier. The ferry takes twelve minutes. A bike or tram completes the last ten minutes. These choices give four 32-minute routes. The only link they all use is West pier → East pier. The tunnel route is still available, but takes forty minutes.

`--explain-route` works with either hop count or integer costs. A double outline marks each required stop, including both endpoints. A heavy arrow marks a link shared by every minimizing route. With `--highlight`, the surrounding graph remains visible. For the same [harbor input](../examples/harbor.rank), omit `--weighted` and the shortest route by hop count uses the tunnel instead.

The [report](harbor.json) adds `route_analysis`.

| Field | Meaning |
| --- | --- |
| `query_nodes` and `query_edges` | Size of the union of all minimizing routes |
| `required_nodes` and `required_edges` | Original IDs and endpoint pairs found on every route, in travel order |
| `branch_nodes` | IDs with more than one possible next link on minimizing routes, in ID order |
| `visible_nodes` and `visible_paths` | Sorted indices of required objects in the drawing |

The visible indices account for shortcut removal, bundled links and collapsed cycles. A cycle box is marked if any member is required. A required link inside a collapsed box stays in the original ID list. The report still describes the query at the stage it ran. A later reduction can hide optional routes. To reason about an already reduced graph, combine `--highlight` with `--reduce-transitive` as described below.

### How the common stops are found

Every link in the selected union strictly increases the optimal distance. Order those nodes topologically. A route avoiding an internal node must jump over its position somewhere. Conversely, every edge lies on a minimizing route, so an edge spanning that position witnesses a bypass. A single scan records the furthest endpoint of links starting earlier. The current node is required whenever none reaches past it. The only outgoing link of a required node is also required. This scan and the topological ordering take linear time and memory in the selected graph.

## How many routes can avoid sharing links?

```sh
./rankline examples/interchange.rank --route start end --explain-route \
  --stats --report interchange.json -o interchange.svg
./rankline examples/interchange.rank --route start end --check \
  --max-route-cost 4 --min-disjoint 2
```

![Two lines converge on a shared interchange before splitting again](interchange.svg)

There are four optimal routes from Central to Airport. Two can run without sharing a directed link. They can still use the same Interchange node. The [certificate](interchange.json) proves this maximum with two lists under `route_analysis.link_disjoint`.

1. `paths` contains two routes in travel order. Trace them to check that no directed link appears twice.
2. `cut` contains the links leaving Central. Dropping both blocks every optimal route. Any set of routes that share no links can use those two links at most twice in total.

The lists have equal size, proving `count` exactly. For a route from a node to itself, there are no links to protect. Its link-disjoint count is zero, even though the zero-hop path itself exists. Each certificate uses the original node IDs before collapse. It covers only routes with the minimum hop count or cost.

The harbor has four minimum-cost routes too, but each uses West pier → East pier. Its cost limit passes and the following link requirement fails with exit 3.

```sh
./rankline examples/harbor.rank --route start gallery --weighted \
  --check --max-route-cost 32 --min-disjoint 2 --report harbor-test.json
```

Rankline assigns unit capacity to the links in the optimal route union. An iterative blocking-flow search can undo earlier choices through residual edges. It decomposes the final integral flow into paths and returns the cut from the last residual search. The values are deterministic for equivalent input orderings.

## Can routes avoid sharing stops?

The interchange example has just one internally node-disjoint route. Removing `hub` cuts all four choices, even though they can use different links. Try a network with bus and tram connections plus a direct express.

```sh
./rankline examples/express.rank --route start end --weighted --explain-route \
  --stats --report express.json -o express.svg
./rankline examples/express.rank --route start end --weighted --check \
  --max-route-cost 18 --min-node-disjoint 3
```

![Direct express, bus and tram routes between Central and Airport](express.svg)

Each trip takes 18 minutes. The [report](express.json) gives a maximum set of three paths under `route_analysis.node_disjoint.paths`. They share only the endpoints. The `cut_nodes` array lists `bus` and `tram`, a smallest set of intermediate stops whose removal blocks every connecting trip. The direct express has no intermediate stop. A true `direct_link` means the direct link itself must also close to block every best route.

To verify the upper bound, remove those stops and the direct link if marked. Every optimal path disappears. Each listed stop can serve at most one of the independent paths, and the direct link adds at most one. The number of returned paths matches this bound. For a trip from a node to itself, both disjoint counts are zero.

Rankline splits each intermediate node into an entrance and an exit joined by a link with capacity one. This lets the same flow algorithm enforce the stop limit. The [check](checks.md) uses only optimal trips. A more expensive fallback never increases this count.

## Specify costs

Use one consistent unit throughout the graph. Each edge label is an integer in the range 1 to 1,000,000,000. Acceptable labels contain only ASCII decimal digits. Leading zeros survive export. An unlabeled edge costs one. To represent fractions, choose a smaller unit such as seconds or cents.

The same rule works in Rank text, DOT, JSON and CSV. The label is always text, including in JSON. Signs, separators, zero, decimals, units and out-of-range numbers cause an input error with the offending endpoint IDs. Every link in the queried graph is validated, including unreachable links. The source-to-itself route has zero cost and no links.

## Follow the calculation

1. Dijkstra's algorithm finds the minimum total cost from the source. Distances use 64-bit integers. With positive costs, a minimum route never repeats a vertex.
2. Starting at the target, walk settled vertices backward. Keep an edge only if its cost exactly advances the minimum distance and its destination can still reach the target along such edges.
3. Sum suffix counts and track the smallest and largest possible hop counts. Costs strictly increase along retained edges, so counting is exact even if the original graph contains a cycle. Rankline stores the count as a decimal string of arbitrary length.

`--route` selects the graph before optional simplification. Its count describes the matching routes before reduction. A shortcut can be as cheap as a longer route, so transitive reduction may remove a tied choice. Use `--keep-labeled` to protect labeled shortcuts. With [highlighting](highlights.md), the query instead runs on the complete graph after shortcut removal and before cycle collapse. Graph checks still apply to the full drawing.

Run `make route-bench` to verify a [10,000-node network](benchmark.md#weighted-routing-in-1400) against an independent recurrence.
