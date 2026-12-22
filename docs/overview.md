# Cycle overviews

Use `--collapse-cycles` to see a directed acyclic summary of a graph that contains loops. This is the condensation graph of its strongly connected components (SCCs). Each SCC is a maximal group where every member can reach every other member.

```sh
./rankline examples/services.rank --collapse-cycles --stats \
  --report build/overview.json -o build/overview.svg
```

The [example](../examples/services.rank) has two multi-node cycles, a self-loop and two acyclic singletons. The [drawing](overview.svg) represents all five groups. In its [report](overview.json) the link marked **2 links** combines the original edges from Index and Search to Object store.

## Understand the labels

- Each summary node uses the least original ID in UTF-8 byte order. This keeps IDs unique and the order of groups stable. A singleton with no loop keeps its original label.
- Cyclic boxes show up to three member names, using at most 28 Unicode code points per preview before an ellipsis. A fourth or later member contributes to the count of additional members. A one-node cycle is marked **Self-loop**. The SVG puts the member count on the group as `data-members`.
- One arrow represents each ordered pair of distinct groups with at least one original link. A single link keeps its label. Multiple links display their count and, if they all have the same nonempty label, a preview of it.
- Graph JSON, CSV and DOT exports describe the visible acyclic summary. Request a layout report alongside the export if you need the original graph as well.

## Follow an arrow back to its source

Top-level `nodes`, `components`, `layers`, `paths`, `edge_labels` and crossing counts describe the visible drawing. The `overview` object records the graph immediately before condensation. All indices are zero-based.

| Field | Meaning |
| --- | --- |
| `overview.nodes` | Original selected node IDs and full labels. |
| `overview.components[i]` | Indices of the original members of visible node `i`. |
| `overview.edges` | Original retained edges with `from` and `to` indexing `overview.nodes`, full `label` or `null`, and a `path` index into the visible `paths`. Internal edges have `path: null`. |

The following example looks up the third visible path in the bundled report.

```sh
python3 - <<'PY'
import json
from pathlib import Path
record = json.loads(Path("docs/overview.json").read_text(encoding="utf-8"))["overview"]
for edge in record["edges"]:
    if edge["path"] == 2:
        names = [record["nodes"][edge[key]]["label"] for key in ("from", "to")]
        print(" -> ".join(names), edge["label"])
PY
```

```text
Index -> Object store Lookup
Search -> Object store Fetch
```

## Combine operations

Neighborhood, shortest-route or longest-chain selection happens first. An outlined focus box represents the requested node's entire selected group, even when another ID represents the group. Selection can remove part of a cycle and split it into separate nodes.

Optional [transitive reduction](reduction.md) follows selection, before condensation. Its `removed` entries use `overview.nodes` for endpoints and `overview.components` for first hops. Combining those entries with `overview.edges` recovers all edges in the selected graph.

`--check --acyclic` checks the original selected graph. It still exits 3 on a cycle even though the summary is always acyclic. Cycle witnesses use `overview.nodes` and their component IDs index `overview.components`. The `--max-crossings` condition applies to the visible drawing.

```sh
./rankline examples/services.rank --check --collapse-cycles --max-crossings 0
./rankline examples/services.rank --check --collapse-cycles --acyclic --report build/cycles.json
```

The first command succeeds. The second writes a report and exits 3.
