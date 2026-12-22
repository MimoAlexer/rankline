"""Audit exact weighted corridors and time the native CLI at 10,000 nodes and 50,000 edges."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time


STAGES = 2400
UNIT = 1_000_000_000
LIMIT = 1 << 32
RESTART = (STAGES + 1) * UNIT
STOPS = [f"s{i:04d}" for i in range(STAGES + 1)]


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def fixture():
    # Annotate each arrow with its exact minimum *extra* cost by construction.
    # None for the label denotes a fare of one. None for extra means unreachable.
    graph = {}

    def link(u, v, fare, extra):
        graph[u, v] = (None if fare is None else str(fare), extra)

    for i, (a, b) in enumerate(zip(STOPS, STOPS[1:])):
        via, spur = f"v{i:04d}", f"p{i:04d}"
        # Each stage costs UNIT either directly or using two links. The
        # 2**2400 cheapest routes therefore have many different hop counts.
        link(a, b, UNIT, 0)
        link(a, via, None, 0)
        link(via, b, UNIT - 1, 0)
        # The spur becomes visible one unit before its return arrow.
        link(a, spur, "00001", 1)
        link(spur, b, UNIT, 1)
        link(a, a, None, 1)
        link(spur, a, None, 2)

    # Rewinding k stages requires paying for k extra forward traversals.
    # The direct four-stage rewind costs exactly 2**32 - 1 extra. Going
    # through r costs one more. Its alternate exit rewinds five stages.
    fare = LIMIT - 1 - 4 * UNIT
    for i in range(4, STAGES + 1):
        back = f"r{i:04d}"
        link(STOPS[i], STOPS[i-4], fare, LIMIT - 1)
        link(STOPS[i], back, None, LIMIT)
        link(back, STOPS[i-4], fare, LIMIT)
        if i >= 5:
            link(back, STOPS[i-5], "0001", 5 * UNIT + 2)
    for k in (1, 2, 3, 6, 7, 8, 9, 10, 11):
        for i in range(k, STAGES + 1):
            cost = (i * 123457 + 43 * k) * 7919 % UNIT + 1
            link(STOPS[i], STOPS[i-k], cost, k * UNIT + cost)
    link(STOPS[-1], STOPS[0], UNIT, RESTART)

    # One dead-end region, one upstream-only region and one isolated region.
    for prefix in ("dead", "feed", "lone"):
        for i in range(134):
            for step in range(1, 6):
                link(f"{prefix}{i}", f"{prefix}{(i + step) % 134}", step, None)
    for i in range(25):
        link(STOPS[i], f"dead{i}", 1, None)
        link(f"feed{i}", STOPS[-i-1], None, None)

    check(len(graph) == 50000 and len({v for edge in graph for v in edge}) == 10000,
          "fixture size changed")
    lines = ["direction lr\n"]
    for (u, v), (label, _) in graph.items():
        suffix = "" if label is None else f' "{label}"'
        lines.append(f"{u} -> {v}{suffix}\n")
    members = sorted((u, v, label, extra) for (u, v), (label, extra) in graph.items()
                     if extra is not None)
    return "".join(lines).encode(), members


def verify(raw, members, budget, counts):
    expected = [(u, v, label) for u, v, label, extra in members if extra <= budget]
    nodes = sorted({x for u, v, _ in expected for x in (u, v)})
    check((len(nodes), len(expected)) == counts, f"fixture count mismatch at {budget}")
    doc = json.loads(raw)
    check(doc["direction"] == "lr" and doc["nodes"] == [{"id": x, "label": x} for x in nodes],
          f"wrong nodes or direction at {budget}")
    actual = [(e["from"], e["to"], e.get("label")) for e in doc["edges"]]
    check(actual == expected, f"wrong directed edges or cost labels at {budget}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed runs per variant (default 3)")
    parser.add_argument("--emit", action="store_true", help="only write the Rank fixture to stdout")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    data, members = fixture()
    if args.emit:
        sys.stdout.buffer.write(data)
        return
    binary = args.binary.resolve()

    def run(budget=None, route=False):
        cmd = [binary, "--weighted", "--route" if route else "--corridor",
               STOPS[0], STOPS[-1], "--output-format", "json"]
        if not route and budget is not None:
            cmd.extend(["--detour", str(budget)])
        proc = subprocess.run(cmd, input=data, capture_output=True, timeout=30)
        check(proc.returncode == 0 and not proc.stderr,
              f"{cmd[1:]} exited {proc.returncode}: {proc.stderr[:300]!r}")
        return proc.stdout

    cases = [
        ("route", 0, (4801, 7200)),
        ("0", 0, (4801, 7200)),
        ("1", 1, (7201, 14400)),
        ("2^32 - 1", LIMIT - 1, (7201, 26394)),
        ("2^32", LIMIT, (9598, 31188)),
        ("unbounded", None, (9598, 47940)),
    ]
    warm = {}
    for name, budget, counts in cases:
        warm[name] = run(budget, name == "route")
        verify(warm[name], members, RESTART if budget is None else budget, counts)
    check(warm["0"] == warm["route"], "zero detour differs from the weighted route")
    for budget, counts in [(2, (7201, 16800)), (LIMIT - 2, (7201, 23997)),
                           (6_500_000_000, (9598, 34776)), (RESTART - 1, (9598, 47939))]:
        verify(run(budget), members, budget, counts)
    for budget in (RESTART, (1 << 64) - 1):
        check(run(budget) == warm["unbounded"], f"expected the complete corridor at {budget}")

    samples = {name: [] for name in warm}
    for i in range(args.trials):
        for name, budget, _ in (reversed(cases) if i % 2 else cases):
            start = time.perf_counter_ns()
            raw = run(budget, name == "route")
            samples[name].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[name], f"non-repeatable output for {name}")
    print(f"10,000 nodes, 50,000 edges, minimum cost {STAGES * UNIT:,}")
    print(f"Weighted stdin to graph JSON, {args.trials} alternating trials after one warmup each")
    print("detour           nodes    edges    JSON bytes   median ms")
    for name, _, (nodes, edges) in cases:
        print(f"{name:<12} {nodes:>9,} {edges:>8,} {len(warm[name]):>13,} {median(samples[name]):>11.2f}")


if __name__ == "__main__":
    main()
