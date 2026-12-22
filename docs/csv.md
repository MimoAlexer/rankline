# Graph CSV

Use `--input-format csv` for data from a table. The input is UTF-8 with a comma delimiter. A header identifies the columns. Rankline preserves field contents, including leading and trailing spaces.

## Start with two columns

```csv
source,target,label
"Quai, Centre",Musée,Direct
Musée,Canal,Local
"Quai, Centre",Canal,Nonstop
Canal,Parc,
```

```sh
./rankline --input-format csv examples/transfers.csv -o transfers.svg
./rankline --input-format csv examples/transfers.csv --route Musée Parc --output-format json
```

Each data row gives a directed edge. Use `from` and `to`, or their synonyms `source` and `target`. Both endpoints are required. Leave off `label` for a two-column table. An empty label field means that the edge has no caption.

## Keep node names, isolated nodes and graph metadata

Include a `kind` column when rows also describe nodes or the graph. With this column present, every row must supply a kind. The following three record types can appear in any order after the header.

| kind | from | to | label | direction |
| --- | --- | --- | --- | --- |
| `graph` | empty | empty | Optional title | Optional `tb`, `bt`, `lr`, `rl` or `auto` |
| `node` | Node ID | empty | Display label, defaulting to ID | empty |
| `edge` | Source ID | Target ID | Optional arrow caption | empty |

```csv
kind,from,to,label,direction
graph,,,Incident handoff,lr
node,triage,,"Triage, verify",
node,assign,,Assign owner,
node,watch,,Monitor,
edge,triage,assign,"Confirmed
incident",
edge,triage,watch,"Mark ""watch""",
```

The [complete example](../examples/handoff.csv) produces the following drawing.

![Incident handoff with multiline decisions and quoted text](handoff.svg)

```sh
./rankline --input-format csv examples/handoff.csv --output-format dot -o build/handoff.dot
./rankline --input-format dot build/handoff.dot --output-format csv -o build/roundtrip.csv
./rankline --input-format csv build/roundtrip.csv -o build/roundtrip.svg
cmp build/roundtrip.svg docs/handoff.svg
```

## Rules and diagnostics

- Header names are case-sensitive. Columns may be reordered. Each name may occur once, including its synonyms. Unknown columns are rejected. Every record must have exactly as many fields as the header.
- Use double quotes around fields containing a comma, quote or line break. Write two double quotes inside a quoted field for one literal quote. Text after a closing quote is invalid. Backslashes have no special meaning.
- A leading UTF-8 byte-order mark is optional. LF, CRLF and CR line endings become LF, including inside a quoted field. Empty physical lines are skipped only between records. Whitespace on a nonempty line is significant.
- Supply at most one graph record and one explicit node row per ID. Edges create implicit nodes. Repeated identical directed edges are merged. Two different nonempty labels on the same directed edge are an error.
- IDs are 1–96 UTF-8 bytes and exclude tabs and line breaks. Decoded text fields allow 2,048 UTF-8 bytes and 32 explicit lines. The [general limits](../README.md#graph-format) also apply. Format errors identify the first physical line of the record. Encoding errors identify the physical input line.
- A CSV export writes `kind,from,to,label,direction`, one graph row with its resolved direction, all nodes in ID order and then all edges by their endpoints. Filtering, reduction and collapse affect the exported graph. Drawings, coordinates and analysis fields belong to the optional `--report` file.
- Output preserves text values verbatim after CSV decoding. When opening data from an untrusted source in a spreadsheet, import the fields as text. Near the input size limit an expanded export can exceed 8 MiB even if its original shorthand fit.

The projection to a canonical graph intentionally discards record order, original quoting, blank lines and duplicate edges.
