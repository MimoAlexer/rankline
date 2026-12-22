# Arrow geometry

Add `--geometry` to a report when you need the complete route of an arrow. For example, a document annotator can place a note at the exact contact between an arrow and a box.

```sh
./rankline examples/decisions.rank --geometry --report invoice.json -o invoice.svg
./rankline examples/decisions.rank --geometry --output-format report > same.json
cmp invoice.json same.json
```

[Invoice drawing](decisions.svg) · [Matching JSON](geometry.json)

## Find a particular arrow

```python
import json
from pathlib import Path

layout = json.loads(Path("invoice.json").read_bytes())
ids = [node["id"] for node in layout["nodes"]]
for path, arrow in zip(layout["paths"], layout["geometry"]["edges"]):
    if (ids[path[0]], ids[path[-1]]) == ("audit", "hold"):
        print(arrow["kind"], arrow["from_port"], arrow["to_port"])
        print(arrow["d"])
```

Expected output for the link labeled “Missing PO”

```text
forward [524, 293] [210, 485]
M524 293 V305 C524 325 367 325 367 346 V372 C367 392 210 392 210 413 V483
```

## Interpret the fields

The logical SVG canvas has its origin at the upper left. Arrow commands, contacts and bounds are integers. Crossing coordinates use three decimal places. The order of points follows the direction of the arrow, even for right-to-left and bottom-to-top layouts. For a fitted SVG, apply the [viewport mapping](../README.md#reading-a-layout) to obtain pixel coordinates.

| Field under `geometry` | Meaning |
| --- | --- |
| `crossing_points[i]` | `[x,y]` for the corresponding `crossing_details.pairs.items[i]` when `--crossing-pairs` is set. |
| `title_lines` | Displayed title lines or an empty list. |
| `node_lines[i]` | Displayed lines for `nodes[i]`, including explicit breaks and wrapping. |
| `panels` | Each object contains the index of a visible cyclic `component` and its enclosing `bounds` in `[x, y, width, height]` form. |
| `edges[e]` | Route aligned with `paths[e]`, `edge_labels[e]` and any crossing details for that arrow. |
| `edges[e].kind` | `forward` crosses layers, `feedback` stays within an SCC and `loop` returns to the same node. |
| `edges[e].from_port` and `to_port` | The two `[x, y]` contacts on the corresponding node boundaries. |
| `edges[e].d` | The exact SVG path attribute with absolute commands `M`, `H`, `V`, `Q` and `C`. It begins at the source contact and ends two logical units short of the target box. |
| `edges[e].label_lines` | Displayed caption lines, empty for an unlabeled arrow. The original text and label rectangle are in `edge_labels[e]`. |

Selecting, reducing and collapsing the graph happens before geometry is computed. An overview contains the paths drawn between the visible boxes. See [original edge provenance](overview.md) to recover their underlying links. With `--check --report FILE`, the geometry remains available even if a validation condition fails.

The option leaves the primary drawing and graph exports unchanged. It requires a layout report and increases its size in proportion to the number of routed segments and text lines.

## Separate crossing arrows

When following one wire through a busy drawing, use `--bridges N` to make an actual gap in the lower stroke of each selected crossing. The audio patch bay below has the same 14 routes and 11 crossings in both views.

```sh
./rankline examples/patchbay.rank --direction lr --exact-budget 0 --sift 12 \
  --sift-starts 8 --bridges 11 -o bridges-mix.svg
```

| Continuous strokes | Gaps on the lower stroke |
| --- | --- |
| ![Audio patch bay with continuous strokes](patchbay-starts.svg) | ![Audio patch bay with separated crossings](bridges-mix.svg) |

`--bridges` accepts 1 through 50,000 crossings. Narrow the selection with a zero-based `--crossing-offset`. As with [pair reports](ordering.md#list-crossing-pairs), the limit and offset apply to each panel independently. The [broadcast example](bridges.svg) and [paired version](bridges-both.svg) show the result on captioned paths. The normal arrow styles stay in effect. Add `--explain-crossings` to emphasize all participating paths as well.

```sh
./rankline examples/studio-live.rank --direction auto --fit 960x620 \
  --bridges 3 --geometry --report bridges.json -o bridges.svg
```

The [matching report](studio-live.json) contains the same paths and intersection coordinates as `--crossing-pairs 3`. Choose only one of `--bridges`, `--mark-crossings` or `--crossing-pairs`. The first two require SVG output and can be used without a report.

At each crossing a solid arrow takes priority over a dashed arrow. Next come required route links, then highlighted links. Otherwise the higher path index remains on top, matching the usual SVG paint order. Only a true interlayer crossing can cause a gap. A shared endpoint does not count.

Rankline clips the lower path inside a 12 × 12 logical-unit square centered on the crossing. The cut stays within the curved portion of the route, away from label bands and straight port segments. Multiple cutouts for one arrow are combined before clipping so that triple crossings stay open. Each arrow keeps its original path commands. No background color is painted into the hole.

At a shallow crossing angle, several strokes can remain close outside the square. Heavy clustering can hide much of a lower curve. In such cases try `--spacing roomy`, reduce the page size in `--bridges N` or [mark one intersection](#mark-crossings-in-the-svg) to inspect it. A gap scales with the whole drawing, so it may become difficult to see at a tiny output size.

The [SVG test](../tests/bridges.py) independently reconstructs the clip regions. With Inkscape and Pillow available, `make bridge-audit` also checks alpha values in [rendered images](../tests/bridge_pixels.py). [Benchmarks](benchmark.md#svg-bridges-in-1550) compare cost and file size for different page lengths.

## Mark crossings in the SVG

Use `--mark-crossings N` to draw a ring around up to `N` intersections, starting at zero. Focus on one at a time by setting a limit of 1 and choosing `--crossing-offset O`.

```sh
./rankline examples/studio-live.rank --direction auto --fit 960x620 --mark-crossings 3 -o marked.svg
./rankline examples/studio-live.rank --direction auto --fit 960x620 --theme dark \
  --mark-crossings 1 --crossing-offset 1 -o marked-single.svg
```

| All three crossings | The second crossing |
| --- | --- |
| ![Three marked pairs of broadcast arrows](marked.svg) | ![One selected crossing above the captions](marked-single.svg) |

Each ring's SVG title includes the crossing offset and both arrow endpoints. IDs always appear. Labels up to 96 UTF-8 bytes appear alongside different IDs. The unfilled rings have a contrasting border. They are drawn above paths and below captions and nodes. Nearby intersections may share a location, so use the offset to isolate one pair in a crowded drawing.

Choose `--mark-crossings` for SVG output or `--crossing-pairs` for a report without rings. Both accept a limit of 1 through 50,000 and use the same [pair order](ordering.md#list-crossing-pairs). A marked drawing includes the explanation styling. If requested, its report has the same pair data and geometry as the corresponding `--crossing-pairs` command.

```sh
./rankline examples/studio-live.rank --compare examples/biclique.rank \
  --compare-view both --direction auto --fit 1280x720 --geometry \
  --mark-crossings 3 --report marked.json -o marked-pair.svg
```

The [marked comparison](marked-pair.svg) shows one page per panel. Look for `g.crossing-mark` groups in the SVG. The `data-offset`, `data-boundary` and space-separated `data-edges` values identify the corresponding [report item](studio-both.json). An offset at or past the end produces no rings on that panel.

## Locate crossings on the page

Combine `--geometry` and [`--crossing-pairs N`](ordering.md#list-crossing-pairs) to locate each crossing in the requested report page. The [live broadcast example](../examples/studio-live.rank) has six labeled arrows. One pair crosses above the label band and two cross below it.

```sh
./rankline examples/studio-live.rank --direction auto --fit 960x620 \
  --geometry --crossing-pairs 3 --report studio-live.json -o studio-live.svg
python3 scripts/crossing_pixels.py studio-live.json
```

![Broadcast feeds crossing before and after their captions](studio-live.svg)

For offset 1, the [report](studio-live.json) lists `[300.906,189.491]` in logical units. The [pixel conversion script](../scripts/crossing_pixels.py) applies the uniform scale and centered margins. It prints the crossing of `a → z` with `b → x` at **(518.70, 306.75) px** on the 960 × 620 page. Supply `-` to read the report on standard input.

```sh
./rankline examples/studio-live.rank --compare examples/biclique.rank \
  --compare-view both --direction auto --fit 1280x720 --geometry \
  --crossing-pairs 3 --report studio-both.json -o studio-both.svg
python3 scripts/crossing_pixels.py studio-both.json
```

![Baseline and live feeds with changed captions](studio-both.svg)

Each [panel report](studio-both.json) gives positions in its own canvas. Add its `offset` before mapping through the shared viewport. The tool does this automatically. Offset 1 appears at (278.80, 488.54) px in the baseline and (875.86, 493.99) px in the current drawing.

The report gives one coordinate for every item in the requested page, in matching order. An empty page gives an empty array. With no pair request, the additional field is omitted. Each position is the centerline intersection of the actual routed curves, rounded to a thousandth of a logical unit. At viewport scale `s`, this rounding can change each mapped coordinate by up to about `s/2000` pixels. The script rounds its final display to hundredths of a pixel.

### How the intersection is calculated

Cubics in a corridor share their depths. If their cross-axis gaps at the start and end have magnitudes `a` and `b`, the displacement fraction at the crossing is `a / (a + b)`. Rankline calculates the cross-axis position from that ratio. It solves `t²(3 − 2t) = a / (a + b)` by bisection to evaluate the depth along the cubic. A caption band creates two consecutive curves. Only the half with inverted endpoints contains the intersection.

The [native test](../tests/intersections_test.cpp) uses a trigonometric inverse and independent curve evaluation, including endpoints near the canvas limits. The [SVG test](../tests/crossing_points.py) reads back exported paths and checks the reported positions in all four directions.

## Space boxes and layers

The same release process fits a 920 × 620 page in each example. The compact drawing uses 14.5% larger text than the normal setting at this size. The roomy drawing leaves more space between branches. All three keep the original 10 nodes, 12 arrows and zero final crossings.

```sh
./rankline examples/release.rank --spacing compact --fit 920x620 -o compact.svg
./rankline examples/release.rank --spacing roomy --fit 920x620 -o roomy.svg
```

| [Compact report](compact.json) | [Roomy report](roomy.json) |
| --- | --- |
| ![Shorter release arrows and closer nodes](compact.svg) | ![More space between release steps](roomy.svg) |

The following values are minimum clearances in logical SVG units. The layout can leave more space to align arrows or fit labels. Cycle panels and labels reserve extra space along the flow direction.

| Separation | Compact | Normal | Roomy |
| --- | ---: | ---: | ---: |
| Neighbors in different components | 30 | 44 | 68 |
| Members inside one cycle | 20 | 26 | 40 |
| Two routing points | 12 | 15 | 22 |
| Routing point and node | 19 | 25 | 36 |
| Layers, excluding padding and any caption band | 36 | 62 | 96 |

`--spacing normal` is the default. Reports include `spacing` for the two other settings. Use `--port-gap` separately to control arrow contacts. Changing spacing can influence automatic direction and panel arrangement.

Very wide turns can bring the edge of a thick highlighted stroke close to neighboring labels or cycle panels. On those boundaries Rankline adds four units of straight clearance before and after the curves. It uses the same control depths for all curves on a boundary so their crossings continue to match the reported order.

Run `make audit spacing-audit` to read back 3,072 drawings and check the crossing counts across all three settings. The [stroke tests](../tests/stroke_clearance.py) also check the painted widths of highlighted edges against rounded rectangles in 48 wide-turn cases.

## Choose a width for the page

The concert plan has long names and relatively few arrows. The default wrapping leaves space above and below the drawing on a portrait page. `--wrap auto` uses that space for additional lines and increases the displayed font size by 54.6%.

```sh
./rankline examples/concert.rank --direction auto --fit 600x1024 -o concert-page.svg
./rankline examples/concert.rank --direction auto --fit 600x1024 --wrap auto \
  --stats --report concert-fit.json -o concert-fit.svg
```

| Default widths, scale 5/6 | [13 columns, scale 1024/795](concert-fit.json) |
| --- | --- |
| ![Wide concert plan with space above and below](concert-page.svg) | ![Taller concert plan with larger type](concert-fit.svg) |

Rankline compares the default widths of 34 columns for nodes and 26 for arrows with every shared width from 8 through 120. Each setting keeps the same graph order. Rankline maximizes the exact uniform scale of the whole drawing, including the title and any comparison key. A tie favors the default widths, then the widest common width. The title retains its 52-column target throughout.

The search measures canvas dimensions without routing every arrow again. When a character will not fit, the wrapper records how many columns would be needed to accept it. Widths up to the next such change give identical lines, so the program can skip them safely. In [the concert report](concert-fit.json), `wrap_search` lists `node_columns`, `edge_columns` and `measured`. Here 35 measurements cover 114 possible settings. The final SVG matches `--wrap 13` byte for byte.

With `--compare-view both`, both panels share one wrap setting. Use `--direction auto` as well to search the direction of each panel and both arrangements. The [parcel routing comparison](lanes-fit.svg) uses 9 columns for a 15.4% larger font. The [report](lanes-fit.json) records the winning width on both panels.

```sh
./rankline examples/lanes-next.rank --compare examples/lanes.rank \
  --compare-view both --direction auto --fit 1024x768 --wrap auto \
  --stats --report lanes-fit.json -o lanes-fit.svg
```

Use [`--check --min-label-px N`](checks.md#check-label-size-on-a-fixed-page) to enforce a required label size at the chosen viewport. The best scale can split long words across lines. Use a fixed width for editorial control. See [measurements and verification](benchmark.md#automatic-wrapping-in-1490) for the cost of the search.

## Text wrapping

The [concert logistics example](../examples/concert.rank) sets a 19-column target for both node and arrow labels.

![Concert preparation with four multi-line labels and a delivery caption on two lines](concert.svg)

Rankline prefers the last fitting space, tab, hyphen or slash. When no such break is available it splits a long word by estimated display columns. Each tab expands to four spaces. Explicit line breaks, including blank lines, stay in place. The displayed lines retain the spaces at soft breaks. In the [sample report](concert.json), joining the three transport lines with an empty separator gives the full original sentence.

Common combining marks and emoji modifiers stay with the preceding character. The renderer also keeps pairs of regional indicators and sequences joined with a zero-width joiner together. A sequence wider than the requested target can occupy one wider line. Widths are approximate and independent of installed fonts. Use explicit breaks for special typography or scripts whose shaping depends on the viewer.

The option changes drawing geometry. Original IDs, labels, layer orders and crossing counts stay the same. A different canvas size can affect the choice made by `--direction auto`.

## Keep cycle labels clear

```sh
./rankline examples/repair.rank --geometry --report repair.json -o repair.svg
```

![The escalation caption sits to the left of two other arrows in the repair approval loop.](repair.svg)

In [repair approvals](../examples/repair.rank), the direct arrow from Inspect to Sign off passes across the incoming arrow to Review. Centering the caption on the full span would hide part of that incoming line. Rankline reserves space between neighboring arrow contacts near the middle of the span. It can widen the group when a caption needs more space. A self-loop has a separate span between its own contacts.

The test suite checks rounded caption rectangles against other arrows' actual lines and curves. The original 28 cases contain 188 feedback labels and 96 loop labels. Version 1.21.0 had 100 obscured caption and arrow pairs in those cases. Version 1.22.0 had zero. Run `python3 tests/caption_clearance.py ./rankline --stress` for an additional 128 seeded graphs in all four directions.

Arrow paths can still intersect within a layer. The [reported crossing metric](ordering.md) covers interlayer order only.
