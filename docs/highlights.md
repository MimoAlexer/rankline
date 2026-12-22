# Highlight paths in the complete graph

Filtering answers which nodes and edges belong to a query. Highlighting also shows where they sit in the larger network.

## Find the shortest routes

```sh
./rankline examples/transit.rank --route west gate --highlight --direction lr \
  --stats --report transit.json -o transit.svg
```

![All three shortest routes from West Station to East Gate highlighted in the original ten-stop network](highlight.svg)

The [complete network](../examples/transit.rank) has ten nodes and fourteen edges. The three shortest routes take three hops each. Together they use six nodes and seven edges. The dark arrow from Bridge to Market is on a shortest route. Its reverse is visible but muted. The [filtered diagram](route.svg) removes all other links.

Use `--highlight` with exactly one of `--focus ID`, `--route A B`, [`--corridor A B`](corridors.md), `--longest` or `--change-context N`. The selection changes the drawing's emphasis. Its page size, node coordinates, order, crossing counts and graph exports stay the same as a run without the selection. A graph-only export needs `--stats` or a side report to make the selection useful.

## Highlight dependencies through a cycle

```sh
./rankline examples/exhibition.rank --longest --highlight --collapse-cycles \
  --theme dark --direction lr --report exhibition.json -o exhibition.svg
```

![Four longest chains highlighted through a shared design and review loop](chain-highlight.svg)

The [exhibition report](chain-highlight.json) shows eight matched boxes and nine matched arrows. Before cycle collapse, nine nodes and twelve links belonged to the four longest chains. A summary box is highlighted if it contains a selected node. A bundled arrow is highlighted if any of its original links is selected. An internal link has no visible arrow after collapse.

## Keep a revision in context

```sh
./rankline examples/restoration-next.rank --compare examples/restoration.rank \
  --compare-view both --change-context 1 --highlight -o full-review.svg
```

Both revisions retain their full network. The [one-hop filter](comparison.md#show-the-neighborhood-of-an-edit) determines what to emphasize. The original revision colors and line patterns still identify changes. With `--explain-crossings`, a crossing arrow retains its diagnostic color. For exact membership, inspect the marked objects in the report.

## Read the membership

In the [transit report](highlight.json), `selection` gives the query and route count. `highlight.nodes` and `highlight.paths` list zero-based indices in `nodes` and `paths`. With cycle collapse, `original_nodes` and `original_edges` inside `highlight` reference `overview.nodes` and `overview.edges`. A paired drawing stores these fields in each panel's layout. SVG groups for nodes and edge labels, and every directed edge path, carry `data-highlight` set to `true` or `false`.

## Check the full drawing

```sh
./rankline examples/transit.rank --route market bridge --check --acyclic
./rankline examples/transit.rank --route market bridge --check --acyclic --highlight
```

The first command checks one direct link and succeeds. The second includes the whole graph and exits 3 because the network contains directed cycles. In either mode, cycle checks run before collapse.

When combined with `--reduce-transitive`, highlighting finds routes on the reduced graph. This keeps the marked route visible if a direct shortcut disappears. For example, `--route spec ship --highlight` on [the dependency graph](../examples/dependencies.rank) finds a one-link route. Adding `--reduce-transitive` changes the distance to four. Adding `--keep-labeled` protects the direct link and restores the one-hop route.
