# Explore longer routes and retries

Choose `--route A B` for the shortest paths. Use `--corridor A B` to include every node and every directed arrow that can occur on a walk from A to B. A walk may visit a stop more than once. This matters for retry loops, two-way services and return trips.

## A trip across town

Open the [transit graph](../examples/transit.rank). All three shortest paths from West Station to East Gate take three hops. One extra hop admits the trip through North End and Library. The reverse arrow from Market to Bridge needs a fifth hop to reach East Gate.

```sh
./rankline examples/transit.rank --corridor west gate --detour 1 \
  --stats --report corridor.json -o corridor.svg
./rankline examples/transit.rank --corridor west gate --highlight \
  --stats --report corridor-full.json -o corridor-full.svg
./rankline examples/transit.rank --corridor west gate --detour 2 --collapse-cycles \
  --stats --report corridor-groups.json -o corridor-groups.svg
```

| Allowance | Selected stops | Selected links | What changes |
| --- | ---: | ---: | --- |
| 0 | 6 | 7 | The [shortest paths](route.svg) only |
| 1 | 8 | 10 | [North End and Library](corridor.svg) join the diagram |
| 2 | 8 | 11 | [Market and Bridge](corridor-groups.svg) can form a cycle |
| Unrestricted | 8 | 11 | [All eligible links](corridor-full.svg) appear in blue with the rest of the network visible |

![A four-hop alternative through North End and Library alongside the three shorter choices.](corridor.svg)

The counts refer to the query before collapse. The [one-hop report](corridor.json) records the requested `detour`, the best `distance` and the exact decimal count of `shortest_paths`. The count always describes the shortest paths. Allowing cycles may create infinitely many longer walks. The [highlight report](corridor-full.json) keeps the original network and lists selected indices. The [collapsed report](corridor-groups.json) includes the original membership of each visible group.

The endpoint outlines use `data-endpoint="start"` and `data-endpoint="target"` in the SVG. A node or group containing both gets `data-endpoint="both"`. A query from A to A starts with a zero-hop walk. With no limit it keeps the entire strongly connected component containing A. A missing endpoint or unreachable destination exits 1.

## Allow extra minutes

Add `--weighted` to measure detours in the [costs written on the arrows](costs.md#specify-costs). The [airport network](../examples/connections.rank) uses minutes. Two trips take 18 minutes. An allowance of eight minutes adds a third option via Depot and Station.

```sh
./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 \
  --highlight --stats --report eight.json -o eight.svg
./rankline examples/connections.rank --corridor center terminal --weighted --detour 14 \
  --stats --report fourteen.json -o fourteen.svg
```

![All seven arrows on airport trips lasting at most 26 minutes are highlighted in blue.](eight.svg)

| Extra minutes | New walk | Total |
| ---: | --- | ---: |
| 0 | City center → Riverside → Airport | 18 |
| 0 | City center → Park → Station → Airport | 18 |
| 8 | City center → Depot → Station → Airport | 26 |
| 10 | City center → Airport | 28 |
| 12 | City center → Riverside → Park → Station → Airport | 30 |
| 14 | City center → Park → Station → Park → Station → Airport | 32 |

[At eight minutes](eight.json), the 28-minute direct trip remains gray. [At fourteen minutes](fourteen.svg) even the return from Station to Park fits. The [report](fourteen.json) still gives two cheapest paths of 18 minutes using two to three links. The fields `min_hops` and `max_hops` refer to those cheapest paths.

## Query the native CLI

Use `--via-node ID` to find a cheapest walk visiting a stop. Use `--via-edge FROM TO` to require a particular directed link. Both options work on the original corridor query, including items outside the current detour limit.

```sh
./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 \
  --via-edge station park --output-format walk
```

The [result](return-walk.json) includes the cheapest walk that follows this link. It visits Park and Station twice. The walk is possible but over budget.

```json
{"walk": ["center", "park", "station", "park", "station", "terminal"], "cost": 32, "extra": 14, "selected": false}
```

For a node or arrow outside every possible walk, the [result](no-walk.json) uses null for the walk, cost and extra. Both outcomes are successful queries. Requesting a missing node or a nonexistent directed link exits 1.

```sh
./rankline examples/transit.rank --corridor west gate --via-node depot --output-format walk
./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 \
  --output-format corridor -o airport-table.json
python3 scripts/corridor_walk.py airport-table.json --edge station park
```

The [corridor table](airport-table.json) contains the same `selection` and `corridor_analysis` data as a layout report. It can answer many offline queries. Both `--output-format corridor` and `--output-format walk` skip drawing when used without `--stats` and `--report`, including with `--direction auto`. This works even when a full layout would exceed the [routing limit](benchmark.md#native-witness-exports-in-1620).

Choose at most one via option. A `walk` export requires one. Add one to a `corridor` export or layout report to include `corridor_witness`. In a paired report, each panel evaluates the same request against its own graph. Use `--compare-view before` or `after` to export a single walk or table. A via option describes the walk in JSON and leaves the filter and drawing unchanged.

## Trace a specific walk

Add `--explain-corridor` to see how much extra distance each node and link requires. The [airport report](allowance.json) includes all ten links, even though only seven fit within eight extra minutes. Statistics include `next detour 10`. This is the new total allowance, two more minutes than the current limit. If no finite increase could add another item, the report uses `null` and statistics print `none`.

```sh
./rankline examples/connections.rank --corridor center terminal --weighted --detour 8 \
  --highlight --explain-corridor --stats --report allowance.json -o airport.svg
python3 scripts/corridor_walk.py allowance.json --node depot
python3 scripts/corridor_walk.py allowance.json --edge station park
```

| Requested item | Cheapest walk through it | Cost | Extra | Included |
| --- | --- | ---: | ---: | --- |
| Depot | City center → Depot → Station → Airport | 26 | 8 | Yes |
| Station → Park | City center → Park → Station → Park → Station → Airport | 32 | 14 | No |

An item can be entirely unreachable. On the [city network](change-link.json), there is no way to reach Depot from West Station. Increasing the detour allowance cannot fix that.

```sh
./rankline examples/transit.rank --corridor west gate --detour 1 \
  --explain-corridor --output-format report |
  python3 scripts/corridor_walk.py - --node depot
```

```json
{"walk": null, "cost": null, "extra": null, "selected": false}
```

The [reader](../scripts/corridor_walk.py) accepts an existing report or a pipe. Use `--panel before` or `--panel after` for a paired comparison. A walk can visit a node repeatedly, even when it passes through the target before returning. Missing IDs, absent directed links and inconsistent report data are errors.

### Reading the two distance trees

`corridor_analysis` describes the graph **at query time**. Its indices refer to its own `nodes` array. The final layout may use different indices because of filtering, shortcut removal or cycle collapse. In highlighted drawings, the query follows any requested shortcut removal. The full analysis can expose IDs outside a filtered drawing. Omit the option when sharing a report that should describe only the visible subgraph.

- `nodes` is sorted by ID. Each row includes the ID, the shortest `from_start` and `to_target` distances, and two neighboring indices. Follow `previous` back toward the start and `next` forward toward the target. Each points to the lowest-index neighbor achieving that shortest distance. A root or unreachable side uses a null pointer.
- `edges` records directed `from` and `to` indices and the link's `cost`. Every edge costs one unless `--weighted` is present.
- Each node and edge has `extra` and `selected`. Null extra means the item is unreachable on any start-to-target walk. Otherwise add `extra` to `selection.distance` for the least total cost through that item.
- `next_detour` gives the lowest finite extra value among excluded nodes and links, or null if there are none.

The two trees, edge records and distance arrays take linear space. They represent a cheapest witness for each item without repeating long common sections in the report. The reader validates distances and links in linear time before following one prefix and one suffix.

## What a detour limit guarantees

Each **individual** item has a witness walk within the allowance. Walks assembled from several individually eligible detours may be longer. For example, both loops below are eligible with one extra hop. Taking both would add two.

```sh
printf 'a -> b -> c\na -> a\nb -> b\n' |
  ./rankline --corridor a c --detour 1 --output-format rank
```

A missing `--detour` means no limit. An explicit value accepts any integer from 0 through 18446744073709551615. With zero, graph exports agree with `--route`. The SVG and report still describe a corridor and show its endpoints.

## How selection works

With unit costs, two breadth-first searches give forward hop distances `f` from A and reverse distances `r` to B. Let `d = f(B)`. Exclude an item if a required distance is missing. Otherwise compare its least extra distance with the allowance.

| Item | Fewest extra hops |
| --- | --- |
| Node v | `f(v) + r(v) − d` |
| Arrow u → v | `f(u) + 1 + r(v) − d` |

Shortest prefixes and suffixes can overlap since repeated visits are allowed. Checking both endpoints alone would keep some arrows that exceed the budget. The two unweighted traversals and filtering take linear time and space in graph size, plus the cost of adding exact shortest-path counts.

With positive weights, Dijkstra's algorithm supplies both distance arrays. Substitute the actual link cost for 1 in the arrow formula. A positive allowance or unrestricted corridor may include a return from the target, so the forward search continues beyond its first arrival. Rankline checks all costs before searching. It subtracts the minimum before comparing with `--detour` to avoid overflow for very large allowances.

Filtering runs before shortcut removal and cycle collapse. With `--highlight`, selection follows optional shortcut removal, so every highlighted arrow is visible. A paired comparison evaluates each revision with its own shortest distance. The source and destination must exist and be connected in both.

Run `make test-corridor` for the [native walk oracle](../tests/corridor_test.cpp), `python3 tests/corridor.py ./rankline` for [CLI checks](../tests/corridor.py), and `make corridor-bench` for [large-graph measurements](benchmark.md#corridor-selection-in-1590). For costs use `make test-weighted-corridor`, `python3 tests/weighted_corridor.py ./rankline` and [`make weighted-corridor-bench`](benchmark.md#weighted-corridors-in-1600).
