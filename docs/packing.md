# Fit independent workflows on a page

The [festival graph](../examples/festival.rank) includes separate tasks for sound, entry, crew, food, lights and parking. With ordinary layering, all six workflows sit side by side. A grid uses more of the same page.

```sh
./rankline examples/festival.rank --fit 1280x720 -o wide.svg
./rankline examples/festival.rank --pack auto --fit 1280x720 \
  --stats --report festival.json -o festival.svg
./rankline examples/festival.rank --pack auto --fit 720x1280 \
  --theme dark --report portrait.json -o portrait.svg
```

| Ordinary drawing | Automatic packing |
| --- | --- |
| ![Six groups side by side](festival-wide.svg) | ![Six groups arranged in two rows](festival.svg) |
| [Scale 320/463](festival-wide.json) | [Scale 64/69](festival.json) |

The [portrait drawing](festival-tall.svg) switches to [two columns and three rows](festival-tall.json). To keep exactly two tiles per row on a landscape page, set `--pack 2`. Valid counts are 1 through 10,000. Extra columns are dropped when there are fewer components.

## How the grid works

Rankline groups nodes that can reach one another when arrow directions are ignored. Each weak component gets a tile, including each isolated node. Tiles follow the smallest node ID in each group. Inside a tile, arrows retain their directions, cycles stay together and layer numbering restarts. The shared title appears once.

With `--pack auto` the CLI tries every column count against the specified page or a 4:3 target. The score prefers the largest uniform scale, then the smallest canvas area, then fewer columns. The renderer centers each row and vertically centers tiles within its tallest member. Neighbors and outer edges have 24 drawing units of clearance. Prefix sums and range maxima keep the work for all grid shapes to O(k log k) for k components. This search keeps component order fixed. It does not permute tiles or vary the number of columns by row.

`--direction auto` selects a local 4:3 orientation independently in each tile. For a shared direction use `tb`, `lr`, `bt` or `rl`. Choose a fixed `--wrap` value, keep the defaults or let the fitted page determine the width. Pass one unfiltered graph. Comparisons, selection, order files, `--before` and `--same-layer` require ordinary layout.

## Vary the number of tiles per row

The [broadcast checklist](../examples/broadcast.rank) has eight sound sources and three smaller workflows. A uniform grid places the wide mixer beside a backup recorder. Giving the mixer its own row leaves enough width for the recorder, switcher and captions to share the second row.

```sh
./rankline examples/broadcast.rank --pack flow --fit 1920x1080 --wrap auto \
  --stats --report broadcast.json -o broadcast.svg
./rankline examples/broadcast.rank --pack flow --fit 1920x1080 --wrap auto \
  --check --min-label-px 16 --report broadcast-check.json
```

| Uniform grid | Variable rows |
| --- | --- |
| ![Two components in each row](broadcast-grid.svg) | ![A full-width mixer above three smaller panels](broadcast.svg) |
| [12.70 px captions](broadcast-grid.json) | [16.82 px captions](broadcast.json) |

The [16 px check](broadcast-check.json) now passes. The report adds `packing.row_lengths` of `[1, 3]`. For variable rows, `packing.columns` means the largest number of tiles in a row. Each tile keeps its own dimensions and position in reading order.

### How Rankline chooses the breaks

`--pack flow` maximizes page scale among all ways of breaking the ordered tiles into rows. Ties favor less total height. If heights tie, Rankline prefers a longer last row, then a longer preceding row, working backward. Tile rotations still follow the ordinary direction rules.

For a page W × H and a canvas w × h, minimizing `max(w × H, h × W)` maximizes the uniform scale. A candidate integer score S permits width `floor(S / H)` and height `floor(S / W)`. If a score fits, all larger scores fit. Binary search finds the smallest feasible score.

At a fixed width, the minimum height of a prefix comes from its best final row. A sliding window discards rows that are too wide. Among starts with equal tallest tile, the earliest start has the shortest or tied prefix. Grouping these starts keeps each width test to O(k log k) time and O(k) memory for k components. Saved predecessors recover the row breaks. With `--wrap auto` the CLI applies the same optimizer to each distinct width setting.

Run `make test-flow` for [96,527 enumerated partitions](../tests/flow_test.cpp) and a 10,000-tile check. The [CLI acceptance tests](../tests/flow.py) compare wrapping and row choices together. See [`make flow-bench`](benchmark.md#variable-rows-in-1650) for a larger example.

## Fit longer labels

The [river survey](../examples/survey.rank) has three workflows with instructions on both boxes and arrows. Keep the direction left to right and place the workflows one above the next.

```sh
./rankline examples/survey.rank --pack auto --direction lr --fit 1600x1200 \
  --wrap auto --stats --report survey.json -o survey.svg
./rankline examples/survey.rank --pack auto --direction lr --fit 1600x1200 \
  --wrap auto --check --min-label-px 17 --report survey-check.json
```

| Default widths | Shared width of 14 columns |
| --- | --- |
| ![Three wide rows](survey-default.svg) | ![Three rows with larger lettering](survey.svg) |
| [11.57 px captions](survey-default.json) | [17.54 px captions](survey.json) |

The [17 px check](survey-check.json) succeeds after changing the line breaks. The winning page uses one column of tiles. The number 14 counts text columns within a label.

Use `--wrap auto` with `--fit` for fixed columns, automatic columns or variable rows. Rankline compares default widths of 34 for nodes and 26 for arrows with every common limit from 8 through 120. It favors the largest scale for the whole page, then the defaults, then the widest tied limit. The report places `wrap_search` at the top level. Here, 40 measurements cover all 114 settings. A tile is measured again only when its next line break can change. The layer order and crossing search run once per tile.

Run `make test-pack-wrap` for [exhaustive native placement](../tests/pack_wrap_test.cpp), `python3 tests/pack_wrap.py ./rankline` for [manual width comparisons](../tests/pack_wrap.py), and [`make pack-wrap-bench`](benchmark.md#sheet-wrapping-in-1640) for four page sizes.

## Check a fitted sheet

```sh
./rankline examples/festival.rank --pack auto --fit 1280x720 \
  --check --min-label-px 12 --max-crossings 0 --require-optimal \
  --stats --report festival-check.json
```

The [passing report](festival-check.json) gives the smallest font as 896/69 pixels, just under 13. The same check without `--pack auto` exits 3 because the ordinary drawing has only 4480/463 pixels per label. A minimum viewport in a tile refers to the entire sheet at the current grid and direction choices.

The page shares the routing-vertex limit and the exact-search budget. Each tile receives the remaining work allowance in component order. `--max-crossings` uses the page sum. Acyclicity, optimality, per-edge and per-boundary crossing checks must hold in every tile. `--stats` prints the largest requested local peaks. Crossing pair offsets and page sizes apply separately in each tile.

## Read a tile

The top level gives `packing`, `canvas`, optional `viewport`, crossing totals and `optimal`. Inspect `checks.passed` for the whole page when checking a graph. Each `tiles[i]` holds an `offset` of [x, y] and a normal `layout` report. Node indices, path indices, layer indices and geometry are local to that tile. Add the offset to local coordinates, then apply the shared scale and centered margins once to get page pixels. SVG groups identify their zero-based tile with `data-component`.

Run `make test-pack` for [native grid and connectivity checks](../tests/pack_test.cpp), `python3 tests/pack.py ./rankline` for [CLI and standalone SVG comparisons](../tests/pack.py), or [`make pack-bench`](benchmark.md#component-packing-in-1630) for scale and timing.
