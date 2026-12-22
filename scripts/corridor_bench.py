"""Check the exact directed-walk corridor at both input size limits and time JSON exports."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time


DISTANCE = 3000
END = 3 * DISTANCE
IDS = tuple(f"p{i:04d}" for i in range(10000))
NAMES = {0: "Origin", END: "Destination"}
LABELS = {1: "step", 2: "skip", 3: "express", 0: "wait", -3: "back", -END: "restart"}
ROUTE = ["--route", IDS[0], IDS[END]]
WALKS = ["--corridor", IDS[0], IDS[END]]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def fixture():
    # The central component has three speeds, self-loops, short cycles and a
    # return from the destination to the origin. No edge advances more than 3.
    core = [(x, x + d) for x in range(END + 1) for d in (1, 2, 3, 0, -3)
            if 0 <= x + d <= END]
    core.append((END, 0))
    core.sort()

    # Three 333-node rings with five forward links per node. One is reachable
    # only from the core, one can only enter it and the last is disconnected.
    dead, upstream, isolated = 9001, 9334, 9667
    outside = [(start + i, start + (i + d) % 333)
               for start in (dead, upstream, isolated) for i in range(333) for d in range(1, 6)]
    for k, x in enumerate((0, 1, END // 2, END)):
        outside.extend(((x, dead + k), (upstream + k, x)))
    edges = core + outside
    check(len(set(edges)) == len(edges) == 50000 and
          {i for edge in edges for i in edge} == set(range(10000)), "fixture size changed")

    lines = ['title "Three speeds"\n', 'direction lr\n']
    lines.extend(f'node {IDS[i]} "{name}"\n' for i, name in NAMES.items())
    lines.extend(f'{IDS[x]} -> {IDS[y]} "{LABELS[y-x]}"\n' for x, y in core)
    lines.extend(f"{IDS[x]} -> {IDS[y]}\n" for x, y in outside)
    return "".join(lines).encode(), core


def verify(raw, core, budget, counts):
    # Covering k forward positions takes exactly ceil(k/3) hops. That many
    # suffice by taking express links and, if needed, one shorter final step.
    # Concatenate two such journeys around a specific node or edge. These
    # are walks, so shared vertices between the two journeys are allowed.
    def hops(k):
        return (k + 2) // 3

    cap = DISTANCE + budget
    nodes = [(IDS[x], NAMES.get(x, IDS[x])) for x in range(END + 1)
             if hops(x) + hops(END - x) <= cap]
    edges = [(IDS[x], IDS[y], LABELS[y-x]) for x, y in core
             if hops(x) + 1 + hops(END - y) <= cap]
    check((len(nodes), len(edges)) == counts, "expected counts disagree with the fixture")
    doc = json.loads(raw)
    check(doc["direction"] == "lr" and doc["title"] == "Three speeds", "metadata lost")
    check([(v["id"], v["label"]) for v in doc["nodes"]] == nodes,
          f"wrong node IDs or labels at detour {budget}")
    check([(e["from"], e["to"], e.get("label")) for e in doc["edges"]] == edges,
          f"wrong directed edges or labels at detour {budget}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed runs per variant (default 3)")
    parser.add_argument("--emit", action="store_true", help="only write the Rank fixture to stdout")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    data, core = fixture()
    if args.emit:
        sys.stdout.buffer.write(data)
        return
    binary = args.binary.resolve()

    def run(options):
        proc = subprocess.run([binary, *options, "--output-format", "json"], input=data,
                              capture_output=True, timeout=30)
        check(proc.returncode == 0 and not proc.stderr,
              f"{options} exited {proc.returncode}: {proc.stderr[:300]!r}")
        return proc.stdout

    cases = [
        ("route", ROUTE, 0, (3001, 3000)),
        ("detour 0", [*WALKS, "--detour", "0"], 0, (3001, 3000)),
        ("detour 1", [*WALKS, "--detour", "1"], 1, (9001, 26998)),
        ("detour 2", [*WALKS, "--detour", "2"], 2, (9001, 38998)),
        ("detour 3", [*WALKS, "--detour", "3"], 3, (9001, 44996)),
        ("unbounded", WALKS, DISTANCE + 1, (9001, 44997)),
    ]
    warm, samples = {}, {}
    for name, options, budget, counts in cases:
        warm[name] = run(options)
        verify(warm[name], core, budget, counts)
        samples[name] = []
    check(warm["route"] == warm["detour 0"], "zero detour changed the shortest route")

    # The restart link needs two full traversals plus one hop. A maximum
    # unsigned budget must also include it, even if adding DISTANCE overflows.
    for limit, expected in [(DISTANCE, "detour 3"), (DISTANCE + 1, "unbounded"),
                            ((1 << 64) - 1, "unbounded")]:
        check(run([*WALKS, "--detour", str(limit)]) == warm[expected], f"wrong detour {limit}")
    # With identical endpoints the zero-hop walk uses one node. Allowing
    # arbitrary returns admits every edge of that node's component.
    back = ["--corridor", IDS[0], IDS[0]]
    origin = json.loads(run([*back, "--detour", "0"]))
    check(origin["nodes"] == [{"id": IDS[0], "label": NAMES[0]}] and not origin["edges"],
          "wrong zero-hop walk")
    check(run(back) == warm["unbounded"], "wrong union of return walks")

    for i in range(args.trials):
        for name, options, _, _ in (reversed(cases) if i % 2 else cases):
            start = time.perf_counter_ns()
            raw = run(options)
            samples[name].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[name], f"{name} output changed between runs")

    print(f"10,000 nodes, 50,000 edges, shortest distance {DISTANCE:,} hops")
    print(f"Complete CLI to graph JSON, {args.trials} alternating trials after one warmup each")
    print("selection       nodes     edges    JSON bytes   median ms")
    for name, _, _, (nodes, edges) in cases:
        print(f"{name:<12} {nodes:>8,} {edges:>9,} {len(warm[name]):>13,} {median(samples[name]):>11.2f}")


if __name__ == "__main__":
    main()
