# Importing a directed DOT graph

Run `./rankline --input-format dot graph.dot -o graph.svg --report graph.json`. Input and output streams work the same way as for `.rank` files. No names, styles or attributes are interpreted as commands, file paths or resources.

```dot
strict digraph Delivery {
    graph [label="Message delivery", rankdir=LR]
    submit -> "external worker" -> done [label="success"]
    "external worker" -> retry [label="temporary error"]
    retry -> "external worker"
}
```

A plain `digraph` also works. A graph name identifies the graph in the source. Use the graph-level `label` to display a title. A label on a chain applies to every link of the chain.

## Accepted syntax

- One directed graph, optional `strict` and optional name. Keywords are case-insensitive. Use curly braces around the statements.
- Separate statements with whitespace, newlines or semicolons. Use `#`, `//` or `/* … */` for comments outside quoted text.
- Use identifiers beginning with a letter, underscore or non-ASCII UTF-8 character, followed by those characters or digits. Decimal number IDs may start with a minus sign. Numeric IDs retain their spelling.
- Quote names with punctuation, spaces or reserved words. IDs must contain 1–96 UTF-8 bytes and cannot contain tabs or line breaks.
- Declare nodes as `a [label="Review"]` and edges as `a -> b [label="ready"]`. The escapes `\"`, `\\`, `\n` and `\t` are supported, as is splitting a quoted string with a backslash followed by a newline. Rankline expands `\n` and `\t` into text characters.
- Attribute lists can be repeated. A comma, semicolon or whitespace can separate attributes. Both `graph [rankdir=LR]` and `rankdir=LR` set the direction, with `TB`, `BT`, `LR` and `RL` accepted. An explicit CLI direction takes precedence.
- Rankline applies its own styling. It accepts and ignores `shape`, `style`, `color`, `fontname`, `fontsize`, `fontcolor`, `fillcolor`, `bgcolor`, `penwidth`, `margin`, `width`, `height`, `nodesep`, `ranksep`, `splines`, `arrowsize`, `labelloc`, `labeljust` and `tooltip`. Node and edge defaults can contain these styling keys.

## Connect whole groups

Use braces on either side of an arrow. Each member of the first endpoint connects to each member of the next. The chain below creates four links into the mixes and two more into review.

```dot
digraph {
    { host sound } -> { mono stereo } -> review [label="Listen"]
}
```

The [episode example](../examples/episode.dot) uses nesting to send both original tracks and both finished mixes to the archive. The four interior links keep their “Mix” labels. The four links to the archive get the outer “Archive” label. The two review steps form a feedback loop.

```sh
./rankline --input-format dot examples/episode.dot --bridges 12 \
  --report episode.json -o episode.svg
./rankline --input-format auto examples/episode.dot --output-format rank \
  -o episode.rank
```

![Two audio sources feed both mixes and an archive. Both mixes go through a review loop before publication.](episode.svg)

The [report](episode.json) has 8 nodes, 13 edges, 7 strongly connected components and 4 crossings. Rendering the [flat file](../examples/episode.rank) with `--bridges 12` gives the same SVG and report byte for byte.

- `{a b}` and `subgraph {a; b}` are interchangeable. Whitespace, commas and semicolons separate members. Each ID counts once per group.
- A group can contain node declarations, directed links, narrower groups and chains. Every node mentioned inside belongs to the group. Its internal arrows are retained.
- A standalone group declares its contents. An empty group creates no links. For example, `a -> {} -> b` declares two isolated nodes.
- Put attributes on individual node or edge statements. Standalone group attributes, global settings and defaults inside a group are rejected. Group names, cluster boundaries and local layout rules have no representation here.

## Deliberate limits

Rankline works with a simple directed graph. Repeating an edge merges it into the same edge even without `strict`. Conflicting labels on one node or directed edge are errors. Two different values for `rankdir` are also rejected.

Undirected graphs, named subgraphs, ports, HTML labels, label defaults, string concatenation, unknown attributes and Graphviz substitutions such as `\N` are unsupported. Quote literal IDs and use plain labels before importing. The [native input limits](../README.md#graph-format) apply, including an 8 MiB ceiling. Chains are limited to 50,000 hops, and their expanded labels share a separate 8 MiB budget with node labels.

Group nesting allows 32 levels inside the outer graph. For each link with a group at either end, Rankline charges the product of the two distinct member counts before merging repeated links. The total allowance is 1,000,000 candidate pairs per file, in addition to the 50,000 distinct edge limit. Plain links leave the candidate allowance unchanged.

## Validate the importer

`make test` includes DOT fixtures and compares equivalent inputs byte for byte. `make dot-reference` is an additional local check for systems with Graphviz's `dot -Tdot_json` installed. It compares node IDs, edge endpoints, labels and orientation on [the example](../examples/retry.dot) and 128 seeded inputs. The SVG is always produced by Rankline.

`make test-dot-groups` checks [4,096 endpoint triples and exact expansion limits](../tests/dot_groups_test.cpp). Run `python3 tests/dot_groups.py ./rankline` for [CLI checks](../tests/dot_groups.py). The optional `make group-reference` compares [73 group graphs](../tests/group_reference.py) with the local DOT reader, including empty and nested groups. Graphviz 2.42.4 can rewrite IDs starting with `%`. A separate Rankline check verifies those literal names. A 450-node graph expanded to 50,000 labeled links in 396.1 ms on a shared Linux worker, including CLI startup and JSON readback. This last check uses the two Cartesian products as an independent reference.
