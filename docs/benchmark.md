# CLI measurements

## Cycle span in 1.67.0

Run `make cycle-span-bench` to compare complete SVG exports with and without [cycle compaction](cycles.md). Times include CLI startup and are the medians of three alternating trials after a warmup on a shared Linux machine. The [benchmark](../scripts/cycle_span_bench.py) checks the visible stop order, the SVG enclosure height and byte stability when the input is reversed.

| Stops | Layout | Total span | Panel height | Canvas | Median |
| ---: | --- | ---: | ---: | ---: | ---: |
| 12 | ID order | 132 | 1,036 | 1860 × 1159 | 8.36 ms |
| 12 | Compact | 22 | 280 | 1854 × 403 | 10.79 ms |
| 10,000 | ID order | 96,385,698 | 259,376 | 1380084 × 259440 | 191.48 ms |
| 10,000 | Compact | 19,998 | 176 | 1380084 × 240 | 300.18 ms |

Both samples are two-way paths. The 10,000-stop shuttle assigns scrambled IDs and omits the minute labels. Each non-loop arc needs at least one interval, so a total span equal to the arc count reaches a known lower bound here. Large groups use the heuristic and therefore report `optimal: false`. The stress drawing still needs substantial horizontal zoom.

## Variable rows in 1.65.0

Run `make flow-bench` for the [broadcast checklist](../examples/broadcast.rank) and 1,200 generated work orders. Both render at 1920 × 1080. The checklist uses `--wrap auto`. Each time is the median of three alternating SVG exports after warmup on a shared Linux machine.

| Components | Variable rows | Uniform scale | Flow scale | Label gain | Uniform time | Flow time |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 1 + 3 | 960/907 | 192/137 | 32.4% | 6.61 ms | 13.60 ms |
| 1,200 | 31 rows | 160/3737 | 160/2333 | 60.2% | 196.02 ms | 229.95 ms |

The [independent check](../scripts/flow_bench.py) enumerates feasible final rows at the reported scale and proves that the next smaller integer cost is infeasible. On the checklist, `--min-label-px 16` fails with a uniform grid and passes with variable rows. The work orders measure scaling on dense sheets and still require zoom. Run `python3 -B scripts/flow_bench.py --emit batch` for the full input.

## Sheet wrapping in 1.64.0

Run `make pack-wrap-bench` to compare [the exhibition checklist](../scripts/pack_wrap_bench.py) with default widths, automatic wrapping and the winning manual width. Use `python3 -B scripts/pack_wrap_bench.py --emit` for the input. Each trial writes a complete SVG to the subprocess pipe. Times are medians of three rotating trials after warmup on a shared machine. At this scale process scheduling can dominate differences of a few milliseconds.

| Page | Grid choice | Winning width | Default scale | Chosen scale | Label gain | Auto time |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1920 × 1080 | Automatic | 11 | 360/361 | 180/149 | 21.1% | 7.45 ms |
| 1536 × 2048 | Two columns | 14 | 256/291 | 768/539 | 62.0% | 11.89 ms |
| 1600 × 1600 | Automatic | 19 | 800/873 | 320/251 | 39.1% | 5.90 ms |
| 2560 × 960 | Automatic | 15 | 320/361 | 2560/2089 | 38.2% | 15.60 ms |

Each page needed 28 measurements and matched an independent comparison of 114 settings with both directions. Each failed `--min-label-px 14` at default widths and passed after wrapping. The 256-tile short-label control kept defaults with only two measurements.

## Component packing in 1.63.0

Run `make pack-bench` to compare full SVG exports at 1280 × 720. The [benchmark](../scripts/pack_bench.py) uses three alternating trials after one warmup with `--exact-budget 0` on a shared Linux worker. Times are medians. Each ratio uses the exact scale in the layout report.

| Components | Nodes | Grid | Ordinary scale | Packed scale | Label gain | Ordinary | Packed |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 19 | 76 | 7 × 3 | 320/1611 | 720/2093 | 1.73× | 5.77 ms | 6.43 ms |
| 768 | 3,200 | 43 × 18 | 640/132769 | 640/11051 | 12.01× | 71.97 ms | 80.90 ms |

The second graph stresses layout throughput. Even the larger labels need zoom at this density. Use [a minimum font size](packing.md#check-a-fitted-sheet) to test the intended viewing size.

## Native witness exports in 1.62.0

Run `make witness-bench` to compare [native corridor and walk exports](../scripts/witness_bench.py) with the offline reader. Each row gives the median of three alternating CLI runs after a warmup on a shared Linux worker. Timing includes reading stdin and exporting JSON. Verification runs outside the timed region.

| Graph | Export | Input nodes | Links | JSON bytes | Median |
| --- | --- | ---: | ---: | ---: | ---: |
| Bypasses | Corridor | 10,000 | 19,997 | 2,731,199 | 176.66 ms |
| Bypasses | Walk | 10,000 | 19,997 | 90,058 | 78.77 ms |
| Weighted | Corridor | 10,000 | 50,000 | 5,751,610 | 241.62 ms |
| Weighted | Walk | 10,000 | 50,000 | 21,736 | 154.85 ms |

The first fixture has a chain and direct links from its first node to every later stop. A complete drawing needs 49,985,001 routing vertices, beyond the 150,000 limit. Both queries succeed, including a 9,999-link witness through the second node. For the weighted graph, the queried return link requires 2³² extra cost units. Reducing the allowance by one changes only the selection flag on the walk.

## Weighted corridors in 1.60.0

The [weighted fixture](../scripts/weighted_corridor_bench.py) contains 10,000 nodes, 50,000 links and 2,400 stages. Each stage has two cheapest choices. A given trip can use 2,400 through 4,800 links at the same minimum cost of 2,400,000,000,000. Run `make weighted-corridor-bench` to check every exported arrow and cost, including labeled and implicit unit weights.

| Allowance | Nodes | Arrows | JSON bytes | Median |
| --- | ---: | ---: | ---: | ---: |
| Weighted `--route` | 4,801 | 7,200 | 568,897 | 174.68 ms |
| 0 | 4,801 | 7,200 | 568,897 | 206.23 ms |
| 1 | 7,201 | 14,400 | 1,034,497 | 221.30 ms |
| 4,294,967,295 | 7,201 | 26,394 | 1,700,549 | 214.92 ms |
| 4,294,967,296 | 9,598 | 31,188 | 2,028,938 | 263.05 ms |
| Unrestricted | 9,598 | 47,940 | 3,020,499 | 293.23 ms |

The numbers are complete CLI medians over three alternating runs after a warmup on a shared Linux worker. They include the JSON pipe. The extra unit at 2³² admits 2,397 previously excluded intermediate stops. The final restart link needs 2,401,000,000,000 extra cost units. The script checks both sides of this boundary and the maximum unsigned 64-bit allowance.

## Corridor selection in 1.59.0

Run `make corridor-bench` for exact membership checks on 10,000 nodes and 50,000 links. The [generator](../scripts/corridor_bench.py) connects numbered stops with forward steps, shortcuts, waiting loops, return links and a restart. The shortest trip takes 3,000 hops. The direct restart first appears at 3,001 extra hops. Three rings stay outside every selection. One is a dead end, one only feeds the route and one is disconnected.

These complete CLI times include reading the graph and writing graph JSON through a pipe. Each row is the median of three alternating trials after a warmup on a shared Linux worker. Timing varies with system load.

| Query | Nodes | Arrows | JSON bytes | Median |
| --- | ---: | ---: | ---: | ---: |
| `--route` | 3,001 | 3,000 | 291,131 | 171.31 ms |
| `--detour 0` | 3,001 | 3,000 | 291,131 | 169.07 ms |
| `--detour 1` | 9,001 | 26,998 | 1,863,015 | 135.86 ms |
| `--detour 2` | 9,001 | 38,998 | 2,523,015 | 176.85 ms |
| `--detour 3` | 9,001 | 44,996 | 2,852,905 | 265.63 ms |
| Unrestricted corridor | 9,001 | 44,997 | 2,852,963 | 282.44 ms |

The graph-only exports bypass layout. The script checks a zero-detour export against shortest-route bytes and confirms the edge sets on either side of the restart threshold.

## SVG bridges in 1.55.0

Run `make bridges-bench` to compare ordinary SVG output with `--bridges 64` and `--bridges 50000`. The [script](../scripts/bridges_bench.py) reads the selected pairs, verifies the clipped arrows and checks repeat output. These shared worker medians include writing the complete SVG into a pipe. Each variant gets a warmup and five alternating trials.

| Fixture | Requested | Returned | Arrows clipped | Rectangles | SVG bytes | Median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 240 nodes | 0 | 0 | 0 | 0 | 173,544 | 14.83 ms |
| 240 nodes | 64 | 64 | 19 | 151 | 183,880 | 12.27 ms |
| 240 nodes | 50,000 | 5,477 | 594 | 13,850 | 952,947 | 63.03 ms |
| 1,000 nodes | 0 | 0 | 0 | 0 | 763,490 | 36.67 ms |
| 1,000 nodes | 64 | 64 | 14 | 150 | 773,015 | 40.37 ms |
| 1,000 nodes | 50,000 | 50,000 | 1,878 | 130,560 | 7,588,037 | 371.56 ms |
| Reversed matching | 0 | 0 | 0 | 0 | 2,960,841 | 42.37 ms |
| Reversed matching | 64 | 64 | 64 | 64 | 2,975,289 | 45.39 ms |
| Reversed matching | 50,000 | 50,000 | 4,095 | 4,095 | 3,888,237 | 105.47 ms |

The 4,096 reversed arrows have 8,386,560 coincident crossings. The last 50,000 pairs require only 4,095 distinct cutouts. On ordinary graphs, overlapping windows are split into disjoint rectangles for accurate clipping. Large requests can substantially increase SVG size. The small difference between the first two timings is within normal process and scheduling variation.


## Crossing pages in 1.52.0

Run `make pairs-bench` to time complete JSON reports on 10,000 nodes and 50,000 arrows. The [fixture](../scripts/pairs_bench.py) connects 500 complete ten-by-ten blocks in reverse order with `--passes 0`. Each pair of blocks contributes 10,000 crossings and each block contributes 2,025 internally. The total is 1,248,512,500. The benchmark computes the expected path indices directly for each requested position.

| Page | Offset | Items | Median | Range |
| --- | ---: | ---: | ---: | ---: |
| Counts only | — | 0 | 206.49 ms | 195.12–328.37 ms |
| First | 0 | 64 | 248.04 ms | 196.87–361.68 ms |
| Middle | 624,256,250 | 64 | 235.76 ms | 116.73–253.90 ms |
| Last | 1,248,512,436 | 64 | 213.36 ms | 167.15–256.55 ms |

Each variant ran five timed trials in alternating order after a warmup on the shared worker. Scheduling variation is large. The [algorithm](ordering.md#list-crossing-pairs) skips pairs by rank, so a late offset needs no enumeration of earlier pairs. Native tests also check the last 41 items in a layout with 4,616,556,000 crossings.


## Multiple starts in 1.51.0

Run `make starts-bench`. The [script](../scripts/starts_bench.py) times full SVG commands, checks the final segment inversions separately and solves the three smaller cases independently. All sifting variants use radius 12. The six-node fixture disables exact search. The other examples use the default budget.

| Graph | Nodes | Edges | Default | 1 start | 2 starts | 8 starts | Best start | Proven minimum in separate reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Audio patch bay | 10 | 14 | 16 | 16 | 14 | 11 | 3 | 11 |
| Deliveries | 20 | 24 | 9 | 5 | 5 | 5 | 1 | 5 |
| Six-node fixture | 6 | 6 | 2 | 2 | 1 | 1 | 2 | 1 |
| Medium | 1,000 | 3,015 | 77,553 | 67,526 | 67,526 | 64,119 | 8 | — |
| Large | 4,000 | 12,506 | 675,627 | 587,057 | 587,057 | 551,163 | 8 | — |

The large drawing has 18.4% fewer crossings than the default at eight starts. The table below gives median durations on the shared worker after one warmup per variant. Five trials were timed per variant on medium and three on large. The short examples were all under 11 ms in this run. Process startup and scheduling make small differences noisy.

| Graph | Default | 1 start | 2 starts | 8 starts |
| --- | ---: | ---: | ---: | ---: |
| Medium | 47.86 ms | 58.76 ms | 61.23 ms | 106.55 ms |
| Large | 119.06 ms | 274.14 ms | 238.86 ms | 530.14 ms |

More starts do extra work even when the winner stays unchanged. Use [the single-start option](ordering.md#move-a-block-several-places) for a quicker first pass, then compare additional starts for a final export.


## Automatic wrapping in 1.49.0

Run `make wrap-bench` to compare the default widths with `--wrap auto`. The [benchmark](../scripts/wrap_bench.py) checks all 114 manual settings on the concert and paired examples before timing. Both winning drawings match the manual SVG byte for byte. Times include CLI startup and writing SVG. These shared Linux worker medians use five trials per setting, alternating the order after a warmup.

| Page | Node / arrow columns | Settings measured | Default scale | Winning scale | Text gain | Default | Auto |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Concert](concert-fit.svg) | 13 / 13 | 35 | 5/6 | 1024/795 | 54.6% | 6.39 ms | 6.37 ms |
| [Parcel routing pair](lanes-fit.svg) | 9 / 9 | 6 | 256/315 | 256/273 | 15.4% | 6.31 ms | 5.57 ms |
| 4,000 nodes, 12,506 edges | 34 / 26 | 2 | 96/1333 | 96/1333 | 0% | 157.46 ms | 186.84 ms |

Small differences in the first two timings are within normal startup variation. The large graph has short labels. Even the narrowest width fits them, so the default wins the tie. Long text can require all 114 measurements. The [native probe test](../tests/wrap_probe_test.cpp) checks the dimensions against full placement for all 113 common widths on 35 fixed layouts plus the defaults.


## Rank compaction in 1.45.0

Run `make compact-bench` to time SVG output with `--compact-ranks`. The [script](../scripts/compact_bench.py) starts a new process for each run. It discards one warmup and measures five trials, including parsing, layout and writing to the null device. Untimed report checks compare every original edge and layer with the expected optimum.

| Graph | Nodes | Links | Routing points before | After | Components moved | Median | Range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Comb | 10,000 | 9,999 | 12,497,500 | 0 | 4,999 | 91.68 ms | 68.84–123.02 ms |
| Forks | 10,000 | 9,999 | 3,123,750 | 0 | 7,497 | 645.04 ms | 546.68–907.52 ms |
| Shortcut | 11 | 11 | 11 | 6 | 3 | 3.97 ms | 1.87–21.23 ms |

The comb's one-link feeders all move in the first pass. In the forks case, each pair of sources needs to move with a common successor. The flow solver makes 2,499 group shifts. Neither 10,000-node input fits the default 150,000-point limit without compaction. The small case has one direct shortcut spanning the full chain, so six intermediate points remain necessary. Times are observations from the shared Linux worker.

The native tests also compare all feasible heights on 32,768 six-node forward graphs. Compaction improved 11,060 of them, with 1,314 requiring collective moves after the first pass.

## Block sifting in 1.44.0

`make sift-bench` compares the normal SVG command with `--sift 12`. Each timed run includes parsing, layout, drawing and writing to the null device. The [script](../scripts/sift_bench.py) excludes one warmup per setting, alternates launch order for seven trials and checks repeatability. It separately reads each JSON report twice and recounts strict inversions using a sorted list.

| Workload | Nodes | Links | Crossings before sifting | After sifting | Saved | Default median | Sift median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Small | 240 | 671 | 5,477 | 4,938 | 539 | 12.87 ms | 14.10 ms |
| Medium | 1,000 | 3,015 | 77,553 | 67,526 | 10,027 | 29.72 ms | 42.17 ms |
| Large | 4,000 | 12,506 | 675,627 | 587,057 | 88,570 | 87.38 ms | 184.75 ms |
| Desks | 3,600 | 3,000 | 0 | 0 | 0 | 48.22 ms | 32.97 ms |

On the large graph the two scans scored 267,763 positions and moved 8,140 blocks, removing 13.1% of the remaining crossings. The layout and crossing counts are deterministic. Time varies with load on this shared Linux machine. The large runs ranged from 65 to 274 ms by default and from 102 to 223 ms with sifting. Desks has a proven zero before sifting, so the scans did no work. Its different medians reflect timing variation.

## Weighted routing in 1.40.0

`make route-bench` constructs 10,000 nodes and 49,985 directed links. Each step advances one to five positions at a cost of 200,000,000 per position. All complete routes cost 1,999,800,000,000. They vary in length from 2,000 to 9,999 links.

The [benchmark script](../scripts/route_bench.py) uses an independent recurrence. Start with one way to reach position zero. Each remaining position has as many routes as the sum of the previous five counts, or all earlier counts near the start. A separate check verifies the entire 2,936-digit result and both hop limits.

On the shared Linux worker, one warmup followed by seven fresh CLI processes gave a median **243.42 ms** and a range of 128.11 to 282.14 ms. Each timed invocation includes input parsing, minimum-cost search, exact counting, Rank export and pipe transfer. Layout and the separate recurrence check are outside the timed section. Every export must match the full graph byte for byte because each link participates in a cheapest route.

## Ordered crossings in 1.31.0

`make bound-bench` creates 500 complete ten-by-ten groups. The source groups and target groups have opposite fixed orders. The program reads 10,000 nodes, 50,000 links and 9,998 order pairs, runs with zero optimization passes and writes a checked JSON report.

- Each group contributes `45 × 45` rectangle crossings. All groups together contribute 1,012,500.
- Each pair of groups contributes `100 × 100` more crossings. Across 124,750 group pairs this adds 1,247,500,000.
- The report certifies exactly 1,248,512,500 crossings. The script checks the overlap, bonus, gap and proof against those formulas.

On the shared Linux worker, one end-to-end 1.31.0 run took 1.234 s and peaked at 22,120 KiB of resident memory. File generation and report verification happen outside the timer. The script can run a smaller case with `python3 scripts/order_bound_bench.py ./rankline --groups 50`.

## Ordered feeds in 1.30.0

The [festival relay](../examples/relay.rank) gives its two broadcast feeds a fixed order. Both native binaries used the same 726,258-unit ceiling, the same default pass count and identical graph input. Each ran once to warm up, then 31 times in alternating order on the shared Linux worker. The timer covers process launch, graph input, layout, report serialization and process exit. The script validates each report against that build's warmup bytes outside the timer.

```sh
make order-bench
# Optional comparison with a separate build of 1.29.0
python3 scripts/order_bench.py /path/to/older/rankline ./rankline
```

| Version | Initial → proven minimum | Exact work | Median | Min–max |
| --- | --- | ---: | ---: | ---: |
| 1.29.0 | 7 → 4 | 726,258 | 37.77 ms | 19.48–96.49 ms |
| 1.30.0 | 7 → 4 | 498 | 9.08 ms | 3.65–98.63 ms |

The new solver [splits at the two ordered feeds](ordering.md#when-rules-fix-an-entire-layer). Its exact search skips a boundary already free of crossings. The work saving is deterministic. Machine load and fixed costs such as process startup affect timing. A 498-unit budget gives five crossings with no proof on 1.29.0 and four certified crossings on 1.30.0.

## Fixed layers in 1.20.0

The [dispatch problem](../examples/dispatch.rank) used the same exact budget and the same 15-node input in both binaries. The command below includes SVG serialization. Seven fresh processes per binary ran on the shared Linux worker, alternating version order after one warmup per binary.

```sh
./rankline --stats --exact-budget 685914 < examples/dispatch.rank > /dev/null
```

| Version | Initial → proven minimum | Exact work | Median | Min–max |
| --- | --- | ---: | ---: | ---: |
| 1.15.0 | 4 → 1 | 685,914 | 37.45 ms | 21.38–44.11 ms |
| 1.20.0 | 4 → 1 | 474 | 5.01 ms | 2.26–22.32 ms |

The [fixed-layer split](ordering.md#fixed-layers) removes the cost of enumerating eight destinations that already have zero crossings. The work counts are deterministic. Timing depends on worker load. For example, the large benchmark below gave a 72.99 ms median (66.54–248.99 ms) in this paired run and 142.57 ms (111.42–230.89 ms) in a separate `make bench` run of the same 1.20.0 binary. Both runs reported 952,419 → 675,627 crossings.

## Baseline workloads

Rankline 1.5.0 ran on a shared Linux x86-64 worker with an AMD EPYC 9V74 CPU, GCC 14.2.0 at `-O2` and Python 3.12.16. Each row covers seven fresh CLI processes after one unmeasured warmup. The clock starts before process creation and stops after exit. It includes reading the graph from a pipe, layout with the default eight passes, SVG serialization to the null device and collection of standard error. Fixture generation and reading the SVG in a viewer are excluded.

| Nodes | Edges | Initial crossings | Final crossings | Median | Min–max |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 240 | 671 | 8,468 | 5,477 | 4.56 ms | 3.92–5.60 ms |
| 1,000 | 3,015 | 113,245 | 77,553 | 12.61 ms | 12.37–14.08 ms |
| 4,000 | 12,506 | 952,419 | 675,627 | 50.00 ms | 48.58–55.12 ms |

Run `make bench` to repeat. These timings depend on machine load. The benchmark checks that all repeated runs of a fixture yield identical statistics and never increase crossings. It uses seed 727, an edge to the corresponding position in the next row, two more uniformly chosen outgoing destinations in that row and occasional edges that skip two ranks. Duplicate edges are removed. The three graphs have 12 × 20, 20 × 50 and 40 × 100 nodes.

To inspect the middle workload, run

```sh
python3 scripts/benchmark.py --emit medium > build/medium.rank
./rankline build/medium.rank --stats -o build/medium.svg --report build/medium.json
```

## Disconnected help desks

Starting with 1.11.0, `make bench` includes a fourth workload. The `desks` case repeats a six-node tree 600 times for a total of 3,600 nodes and 3,000 edges. To save it as a file, run `python3 scripts/benchmark.py --emit desks > build/desks.rank`. The two versions below used exactly the same input, alternating process order for seven timed runs each after one warmup. Each wrote its SVG to the null device.

| Version | Canonical crossings | Final crossings | Median | Min–max |
| --- | ---: | ---: | ---: | ---: |
| 1.10.0 | 2,400 | 600 | 16.92 ms | 12.30–19.77 ms |
| 1.11.0 | 2,400 | 0 | 18.28 ms | 16.62–39.70 ms |

The independent solver used 237,600 of its 250,000 work units on this case. The measured cost of removing those remaining crossings was 1.36 ms at the median on this shared worker. Timing variability is substantial. The [small example](ordering.md) shows the same structure with just two desks.

## Dense dependency reduction

`make reduction-bench` constructs all 49,770 edges from lower to higher IDs on 316 vertices. The full drawing would require 5,209,260 routing vertices, exceeding the 150,000 limit. With `--reduce-transitive`, only the 315 consecutive dependencies remain. Rankline 1.9.0 on the same Linux worker completed seven timed runs after warmup in a median **43.18 ms** (range 41.57–50.08 ms). Each run includes reading the graph, reduction, layout, writing the SVG to a pipe and collecting the output. Hash comparison and parsing the resulting edges are outside the timed section.

```sh
python3 scripts/reduction_bench.py --emit > build/dense.rank
./rankline build/dense.rank --reduce-transitive --stats -o build/dense.svg
```

## Named file memory use

On Linux, run `make memory`. The [memory benchmark](../scripts/memory.py) generates 2,500 connected nodes with long labels containing characters that expand when written as XML. It runs one new CLI process, writes both an SVG and a report to disk and reads peak resident memory from the operating system. Run the command three times for a median. The input is 3,703,042 bytes.

| Version | Peak memory in three runs (KiB) | Median peak | Median elapsed |
| --- | --- | ---: | ---: |
| 1.6.0 | 71,600 / 71,600 / 71,600 | 71,600 KiB | 0.369 s |
| 1.7.0 | 21,716 / 21,716 / 21,664 | 21,716 KiB | 0.215 s |

The 1.7.0 writer reduced median peak memory by 69.7% in this workload. All six runs produced the same 21,583,719-byte SVG and 3,896,199-byte JSON report, verified by SHA-256. Other graphs will give different values. The output buffer size is fixed, while the graph, labels and layout still use memory proportional to their size.

The default tests also exercise a failed file write. On compatible POSIX systems, a child process receives a file size limit sufficient to write the report and part of the SVG. The test verifies that both original destinations remain intact and no staging file remains.
