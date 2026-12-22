# Transitive reduction

Use this when the question is whether one node can reach another. For example, a generated dependency manifest can contain both `schema → model → client` and `schema → client`. Only the first chain is necessary to communicate reachability.

```sh
./rankline examples/dependencies.rank --reduce-transitive --stats --report build/reduced.json -o build/reduced.svg
./rankline examples/dependencies.rank --reduce-transitive --keep-labeled -o build/trace.svg
./rankline examples/dependencies.rank --reduce-transitive --output-format json > build/essential.json
```

Reduction preserves all nodes and every reachable pair. It can change shortest distances, route counts and the meaning of a direct relationship. Leave it off for a wiring diagram or when each edge denotes a separate action. The input file is never modified.

## How the result is chosen

1. The requested neighborhood, shortest-route or longest-chain filter runs on the original graph. A selected neighborhood can therefore retain a direct link whose longer alternative lies outside it.
2. Condense the selected graph's strongly connected components (SCCs) into a directed acyclic graph. All edges inside an SCC, including self-loops, survive.
3. A link between distinct components is redundant if another path connects them through at least one other component. Remove all edges implementing a redundant link. Keep every original edge implementing an essential link, even if several connect different members of the same two SCCs. The result on an acyclic graph is its unique transitive reduction.
4. With `--keep-labeled`, keep each otherwise removable edge whose label is nonempty. This can retain some or all of the edges on a redundant component link.
5. Layout, crossing statistics, validation and graph exports use the resulting edges. A cycle still fails `--check --acyclic`. The `--max-crossings` limit applies to the displayed graph.

Running the same reduction again removes nothing. Filtering and reduction generally do not commute. To measure shortest paths *after* simplification, pipe a reduced graph export back in.

```sh
./rankline examples/dependencies.rank --reduce-transitive --output-format json |
  ./rankline --input-format json --route spec ship --stats -o build/essential-route.svg
```

## Audit the removed edges

An optional `reduction` object appears in the [layout report](reduced.json). Its `input_edges` is the selected edge count before simplification. `keep_labeled` records the policy and `retained_labeled` counts the labeled shortcuts protected by it. `removed` lists the omitted edges in source and target order. Each entry uses zero-based indices.

| Field | Meaning |
| --- | --- |
| `from`, `to` | Endpoints in `nodes`. No nodes are removed during reduction. |
| `label` | Original label or `null`. |
| `via_component` | Index in `components` of a surviving first hop on another path between the endpoint components. |

With [`--collapse-cycles`](overview.md), use `overview.nodes` for endpoints and `overview.components` for the intermediate component. The latter index also identifies its visible summary node.

For each witness, a retained edge leaves the source component for the specified intermediate component. That component still reaches the target. If several essential first hops work, the smallest component index wins. A protected shortcut cannot serve as a witness. This compact explanation avoids storing entire replacement paths. Combining each retained path's first and last indices with the removed edge pairs recovers the complete selected edge set.

## Implementation and limits

Kahn traversal of the component graph builds a packed bitset of strict ancestors for each component. For a fixed source, visit outgoing targets in topological order. A target's strict ancestors intersect the set of essential successors already found exactly when an alternate route exists. Add the target to the essential set only if that intersection is empty. Excluding the target itself ensures parallel component links cannot count each other as alternate routes.

For `N` nodes, `M` edges and `C` components, the algorithm uses `O(N + (C + M) ceil(C/64))` word operations. The largest ancestor matrix takes 12,560,000 bytes at 10,000 components. Reduction happens before creating any routing vertices, allowing some dense graphs to fit the layout limit. See [measurements](benchmark.md) and `make reduction-bench`.
