# Rankline text format

The default input format uses UTF-8 and one statement per line. Blank lines and comments beginning with `#` outside double quotes are ignored. A final newline is optional. Try the [transfer map](../examples/transfer.rank) or paste the following into a file named `queue.rank`.

```text
direction lr
title "Evening checks"
node "01" "Receive"
node "Check #1" "Inspect\nReview"
node done "Archive"
node notes
"01" -> "Check #1" "Open" -> done "Pass"
"Check #1" -> "01" "Retry"
```

```sh
./rankline queue.rank -o queue.svg
./rankline queue.rank --output-format rank -o canonical.rank
./rankline canonical.rank --output-format json -o queue.json
./rankline --input-format json queue.json --output-format rank -o returned.rank
cmp canonical.rank returned.rank
```

## Statements

| Form | Effect |
| --- | --- |
| `direction lr` | Set the flow to `tb`, `bt`, `lr`, `rl` or `auto`. Optional, once per graph. |
| `title "Evening checks"` | Set a nonempty diagram title once. |
| `node notes` | Declare an isolated node or give a referenced node its default label. |
| `node "01" "Receive"` | Assign a label to this ID. Only one explicit node declaration is allowed per ID. |
| `a -> b` | Add a directed edge and implicitly create either missing endpoint. |
| `a -> b "Retry" -> c` | Label the first link of a chain. Each destination may have its own label. |

IDs are case-sensitive. Use `[A-Za-z_][A-Za-z0-9_.-]*` for bare IDs. Leave a space before the arrow after a trailing hyphen. Double-quote other IDs, including numbers, names with spaces, Unicode and literal arrows. `node "abc"` and `node abc` declare the same ID. Keywords can be IDs, so `direction -> node` is an edge. Only unquoted keywords introduce statements.

Inside quotes, use `\"` and `\\` for literal quotes and backslashes. Titles and labels can also use `\n` and `\t`. Empty text, unknown escapes and unclosed strings fail with a line diagnostic. IDs contain 1–96 decoded UTF-8 bytes without tabs or line breaks. The [input limits](../README.md#graph-format) apply across graph formats.

Repeated copies of a link merge. A labeled copy supplies the label regardless of input order. Two different labels for the same directed edge are an error. Edges in opposite directions remain distinct.

## Canonical export

```sh
./rankline --input-format dot examples/retry.dot --output-format rank -o retry.rank
./rankline examples/transit.rank --route west gate --output-format rank -o shortest.rank
./rankline shortest.rank --direction lr -o shortest.svg
```

Graph exports contain the selected and simplified graph. The writer emits the resolved direction, optional title, all nodes sorted by ID in UTF-8 byte order, then individual links sorted by source and target. It quotes IDs only where needed and omits labels equal to their node ID. Repeating the conversion with the same resolved direction and no additional filters produces identical bytes.

Conversion preserves graph data. Comments, original syntax, presentation styles, search diagnostics and selection highlights are omitted. Use `--report` when you also need geometry and analysis. Expanding chains into separate edges can increase file size. The 8 MiB input limit applies again when reading a saved export.

See [graph JSON](json.md), [CSV tables](csv.md) and [directed DOT](dot.md) for the other formats.
