# Graph JSON and report JSON

The CLI supports two JSON documents with different purposes.

| Option | Contents | Use |
| --- | --- | --- |
| `--output-format json` | Graph data with node IDs, labels, directed edges and direction | Reuse with `--input-format json`, convert, or keep a selected subgraph |
| `--output-format report` | Layout data including SCCs, layer membership, exact coordinates, crossing counts and optional selection statistics | Analyze a rendered layout or feed another drawing tool |
| `--report FILE` | The same layout report in a side file | Save an SVG or convert a graph while recording the layout |

## Supply a graph

```json
{
  "title": "Verification",
  "direction": "lr",
  "nodes": [
    "scan",
    {"id": "check", "label": "Verify archive"},
    "offline"
  ],
  "edges": [
    ["scan", "check"],
    ["check", "scan", "Retry"],
    {"from": "check", "to": "done", "label": "Passed"}
  ]
}
```

All four top-level fields are optional. At least one node must exist after expanding implicit endpoints. Keys may appear in any order.

- `title` supplies a nonempty heading. `direction` accepts `tb`, `bt`, `lr`, `rl` or `auto`. A CLI direction overrides it.
- `nodes` is an array. Each entry is either an ID string or an object with required `id` and optional `label`. Each ID may be explicitly declared once. A missing label defaults to its ID.
- `edges` is an array. Use two or three strings in an array or use an object with `from`, `to` and optional `label`. The first two strings identify the source and target. Referencing a node declares it implicitly. Repeated edges merge. Two different labels on the same directed edge are an error.
- IDs are strings, even when they look numeric. They may contain spaces and punctuation. They are case-sensitive and occupy 1–96 UTF-8 bytes. Use no tabs, newlines or control characters in IDs.
- Text fields are nonempty strings, at most 2,048 decoded UTF-8 bytes and 32 explicit lines. The renderer accepts escaped quotes, slashes, backslashes, tabs, line feeds and Unicode escapes, including UTF-16 surrogate pairs. Carriage returns and other controls are rejected. Literal text must be UTF-8 and XML-compatible.
- The entire graph must fit in 8 MiB. JSON can use a single long line. Unknown or duplicate keys, trailing commas and comments are errors. Limits on node, edge and routing vertex counts are shared by all formats.

## Extract or convert

```sh
./rankline examples/transit.rank --route west gate --output-format json -o selected.json
./rankline --input-format json selected.json --output-format dot -o selected.dot
./rankline --input-format dot selected.dot --direction bt -o selected.svg
```

Graph exports contain the selected graph with stable IDs, including isolated nodes. The JSON writer always emits arrays of objects, an explicit resolved direction, and a label for every node. It omits unset titles and edge labels. DOT exports use the [supported directed subset](dot.md). Choose [Rankline text](rank.md) for an editable file with the same IDs and labels. Layout coordinates, selection highlighting, ignored presentation attributes, comments and statement order are not part of graph data. The input size cap still applies when reading an export back, which can matter when a short chain expands into many fully labeled edges.

A plain graph conversion skips layout, so a graph with too many long edges for a complete drawing can still be converted or filtered. `--stats`, `--report`, SVG output, report output and automatic orientation all request a layout.

## Inspect the layout

```sh
./rankline examples/transit.rank --route west gate --output-format report |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["selection"])'
```

The route report records 3 shortest paths of 3 directed edges each. Counts use decimal strings to preserve all digits. The [layout reference](../README.md#reading-a-layout) explains graph indices and screen coordinates. Use graph JSON to re-import a diagram. If the input looks like a layout report, the parser rejects it with a diagnostic.
