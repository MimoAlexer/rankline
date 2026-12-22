# Shorten long arrows

A long arrow needs a routing point on every layer it passes through. A late input such as a book cover can start near the printing step. Use `--compact-ranks` to minimize the number of those points while keeping every link and the original number of layers.

```sh
./rankline examples/book.rank --stats -o book-before.svg
./rankline examples/book.rank --compact-ranks --stats --report book.json -o book.svg
```

**Default placement**

![Cover artwork and the barcode start at the left, far from the printer](book-before.svg)

**Minimum routing points**

![Cover and barcode preparation now run alongside editing and layout](book.svg)

The manuscript still takes six layers. The photo and artwork now feed cover design one layer before print. The barcode branch ends there too. Both branches used to cross three extra layers each. The [report](book.json) records a reduction from six routing points to zero. All 11 nodes and ten dependencies remain.

## Align nodes on one layer

Three teams need to sign off at the same stage. In the original [opening-night plan](gala-before.svg) the rehearsal and crew appear earlier than the proofs. Repeat `--same-layer` to line them up. The additional `--before` rules place Proofs above Rehearsal and Rehearsal above Stage crew.

```sh
./rankline examples/gala.rank --same-layer proofs rehearsal --same-layer rehearsal crew \
  --before proofs rehearsal --before rehearsal crew --stats --report gala.json -o gala.svg
```

![Proofs, Rehearsal and Stage crew share layer four ahead of Doors open](gala.svg)

- Each pair names two distinct visible nodes. Shared IDs join pairs into a larger group. Reversing or repeating declarations has no effect.
- Every SCC moves as a unit. Two nodes already in the same SCC can share a rule. The SCC list and all original links stay intact.
- A group shares a layer. Unrelated nodes can appear between group members, and crossing reduction can reorder them unless constrained. In the [report](gala.json), `layer_groups` lists the sorted node indices of each requested group, including SCC peers. The actual order is in `layers`.
- Rankline merges groups for layer assignment only. It takes longest paths through that merged graph, which can need more layers than the original graph. Optional `--compact-ranks` then minimizes routing points at the new depth. Its counts and `initial_ranks` still refer to the original SCCs.
- Rules apply to both visible panels when comparing revisions. Saved order files [preserve explicit groups](ordering.md#save-an-aligned-group). Plain graph exports store the graph itself, so requesting groups with graph output also needs a report or `--stats`.

A dependency that leads back to its own group is impossible. For example, Drafts leads to Captions, which leads to Proofs. This command exits 1 and prints the conflicting directed links. With several conflicting groups, the message shows up to four original edges along a cycle in the merged constraints.

```sh
./rankline examples/gala.rank --same-layer drafts proofs --check
```

## Using the option

- All formats and flow directions work. Rankline chooses layers after filtering and any requested reduction or cycle collapse. The two panels in a comparison get their own assignments.
- Each strongly connected component (SCC) stays in one layer. Every visible edge between different SCCs counts separately, even if the same two SCCs have several connections.
- If several placements minimize routing points, Rankline chooses the earliest possible layer for every SCC among those placements. The depth limit covers the entire graph. An unrelated longer chain can therefore give a shorter branch room to move.
- Rankline checks `--before` rules and projects saved orders after choosing layers. A rule can become feasible or infeasible when its endpoints change layers. Use `--passes 0` to inspect the initial order on the new layers.
- Fewer intermediate points need not reduce crossings, canvas area or run time. Use [sifting](ordering.md#move-a-block-several-places) for crossing reduction and [placement data](../README.md#command-reference) to inspect the result.
- The 150,000-point limit applies after compaction. If even the minimum exceeds the limit, consider an [overview](overview.md) or a selected subgraph.

## Read the report

The optional `compaction` object contains these fields.

| Field | Meaning |
| --- | --- |
| `routing_before` | Number of intermediate vertices needed at earliest ranks |
| `routing_after` | Minimum number for this depth, equal to the sum of path lengths in vertices minus two per path |
| `initial_ranks` | Zero-based earliest layer for each entry of `components` |
| `moved_components` | Number of SCCs on a later layer in the result |
| `warm_components` | Number moved by the initial linear pass |
| `shifts` | Number of subsequent group moves, each possibly spanning several layers |

Read final layer indices from `layers`. The top-level `optimal` flag still refers to **crossings** for the chosen layers. Rank compaction itself is exact, including when crossing search is disabled.

## Why the minimum is exact

After applying any same-layer rules, treat each joined group as one vertex for the proof. Let `h[u]` be a vertex's integer layer and `D` the longest path length in the condensation DAG. Every inter-component edge requires `h[v] − h[u] ≥ 1`. All heights lie between 0 and `D`. A link uses `h[v] − h[u] − 1` routing points. With `b[u]` equal to outgoing minus incoming links, raising a group one layer saves exactly the sum of its balances.

**First pass.** Start at the earliest feasible ranks. Traverse components backward. At negative balance, retain the earliest rank as a bound. Otherwise take the minimum of `D` and each successor's bound minus one. In forward order, raise positive-balance vertices to at least their bound and propagate the edge constraints. To see why this is safe, suppose an optimum placed such a vertex below its bound. Following tight edges forward would reach only vertices below their own bounds, with nonnegative balances and room to move. Raising this set would save routing points, contradicting optimality.

**Collective moves.** A tight inequality holds with equality. Use a fixed anchor at rank zero, with inequalities of gap 0 from the anchor to every vertex and gap `−D` back to the anchor. Route surplus balances to deficits through tight inequalities. Residual edges let the solver revise earlier choices. If the flow falls short, take the vertices reachable from the source in the residual network. They can move together because no tight constraint leaves the group. Its balance equals the remaining unmet supply, which is positive. Shift the group until the next constraint becomes tight. Previously used arcs stay tight. Each unsatisfied supplier belongs to the moving group, which bounds the number of shifts by `D`.

**Tie handling.** The reachable set is the smallest maximum-balance group closed under tight arcs. Suppose the current ranks are no later than an optimum's. If some members already match that optimum, removing them from the group leaves a closed set. Those removed must have positive total balance, by minimality. At the optimum every arc leaving them has room to spare, so raising them one layer would improve it. If the anchor were among them, translate all ranks back by one to keep it at zero. Either conclusion contradicts optimality. Thus a unit shift cannot overshoot any optimum. The same reasoning repeats until another arc becomes tight.

**Stopping rule.** Once all supply reaches deficits, multiply each tight inequality's gap by its flow and sum. Flow balance makes this sum equal to the current total edge span. Any feasible ranks give at least that same sum. Subtract the fixed number of inter-component edges to obtain the minimum number of routing points.

The [native oracle](../tests/compact_test.cpp) checks the least minimizing assignments directly. Use `make compact-bench` to reproduce the [large cases](benchmark.md#rank-compaction-in-1450).
