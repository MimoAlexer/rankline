"""Compare default and sifted SVG runs, then verify the layouts independently."""

import argparse
from bisect import bisect_right, insort
from collections import defaultdict
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import time

from benchmark import SIZES, fixture

RADIUS = 12
ARMS = ((), ("--sift", str(RADIUS)))


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def recount(rows, paths):
    """Count strict inversions using sorted target slots, one boundary at a time."""
    locations = {v: (r, i) for r, row in enumerate(rows) for i, v in enumerate(row)}
    expected = sum(map(len, rows))
    require(len(locations) == expected, "repeated vertex in layer order")
    targets = defaultdict(list)
    for path in paths:
        for u, v in zip(path, path[1:]):
            a, b = locations[u][0], locations[v][0]
            if a == b:
                continue  # Arcs within a component do not cross layer boundaries.
            require(b == a + 1, "nonconsecutive routing segment")
            targets[u].append(locations[v][1])
    count = 0
    for row in rows:
        seen = []
        for u in row:
            # Query the whole source group before adding it. bisect_right
            # also excludes pairs ending at exactly the same target.
            slots = targets.get(u, ())
            count += sum(len(seen) - bisect_right(seen, t) for t in slots)
            for t in slots:
                insort(seen, t)
    return count


def measure(binary, source, trials):
    commands = [[binary, *arm, "--stats"] for arm in ARMS]
    times = [[], []]
    stats = []
    # Round zero warms both arms. Reverse launch order on alternate timed rounds.
    for i in range(trials + 1):
        for arm in ((0, 1) if i == 0 or i % 2 else (1, 0)):
            start = time.perf_counter_ns()
            proc = subprocess.run(commands[arm], input=source, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, check=True, timeout=60)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            if not i:
                stats.append(proc.stderr)
            else:
                require(proc.stderr == stats[arm], f"{commands[arm]} produced inconsistent stats")
                times[arm].append(elapsed)
    return times, stats


def verify(binary, source, stats, name, nodes, edges):
    reports = []
    for arm, stderr in zip(ARMS, stats):
        command = [binary, *arm, "--output-format", "report"]
        raw = subprocess.check_output(command, input=source, timeout=60)
        require(raw == subprocess.check_output(command, input=source, timeout=60),
                f"{name} {arm} produced inconsistent reports")
        doc = json.loads(raw)
        reports.append(doc)
        rows, paths = doc["layers"], doc["paths"]
        require(len(doc["nodes"]) == nodes and len(paths) == edges, f"{name} changed graph size")
        # These fixtures are DAGs without order rules. Their initial order is
        # ascending real IDs followed by ascending routing vertex indices.
        counts = recount([sorted(row) for row in rows], paths), recount(rows, paths)
        require(counts == (doc["crossings_before"], doc["crossings_after"]),
                f"{name} {arm} report disagrees with recount {counts}")
        match = re.search(rb"\bcrossings (\d+) -> (\d+)\b", stderr)
        require(match and tuple(map(int, match.groups())) == counts,
                f"{name} {arm} SVG stats disagree with report")
        require(counts[1] <= counts[0], f"{name} increased initial crossings")

    base, sifted = reports
    require("sifting" not in base, f"{name} default unexpectedly enabled sifting")
    require(base["paths"] == sifted["paths"] and
            base["crossings_before"] == sifted["crossings_before"], f"{name} changed input layout")
    before, after = base["crossings_after"], sifted["crossings_after"]
    saved = before - after
    require(saved >= 0 and (name == "desks" or saved > 0), f"{name} crossings {before} -> {after}")
    info = sifted["sifting"]
    keys = {"radius", "trials", "moves", "crossings_before", "crossings_removed"}
    require(set(info) == keys and all(type(n) is int and n >= 0 for n in info.values()),
            f"{name} invalid sifting counters")
    require((info["radius"], info["crossings_before"], info["crossings_removed"]) ==
            (RADIUS, before, saved), f"{name} inconsistent sifting gain")
    attempts, moves = info["trials"], info["moves"]
    vertices = sum(map(len, sifted["layers"]))
    require(moves <= attempts <= 4 * RADIUS * vertices and moves <= min(saved, 2 * vertices)
            and bool(moves) == bool(saved), f"{name} inconsistent insertion counts")
    return before, after, attempts, moves


def summary(times):
    return f"{median(times):7.2f} [{min(times):.2f}, {max(times):.2f}]"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=7, help="timed runs per arm (default 7)")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    binary = args.binary.resolve()
    print(f"SVG CLI, one warmup per arm, {args.trials} alternating trials per arm")
    print("Crossings and elapsed milliseconds, median [min, max]. Report checks are untimed.")
    print("case     nodes   edges   default   sift 12    saved    trials   moves"
          "        default ms               sift 12 ms")
    for name, (depth, width) in SIZES.items():
        source = fixture(depth, width)
        nodes, edges = depth * width, len(source.splitlines())
        times, stats = measure(binary, source, args.trials)
        before, after, trials, moves = verify(binary, source, stats, name, nodes, edges)
        print(f"{name:<7} {nodes:>6,} {edges:>7,} {before:>9,} {after:>9,} {before-after:>8,}"
              f" {trials:>9,} {moves:>7,}  {summary(times[0]):<24} {summary(times[1])}")


if __name__ == "__main__":
    main()
