"""Measure parsing, weighted routing and Rank serialization on a tied network."""

import argparse
from pathlib import Path
import statistics
import subprocess
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--nodes", type=int, default=10000)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if not (2 <= args.nodes <= 10000 and 1 <= args.repeats <= 50):
        parser.error("choose 2..10000 nodes and 1..50 repeats")

    # Every edge advances 1..5 positions at a fixed price per position.
    # Every link therefore belongs to a cheapest route. The route count
    # obeys a five-term recurrence, independent of the native search.
    unit = 200_000_000
    n = args.nodes
    lines = []
    ways = [1]
    for i in range(n):
        if i:
            ways.append(sum(ways[-5:]))
        for step in range(1, 6):
            if i + step < n:
                lines.append(f'n{i:04} -> n{i+step:04} "{unit*step}"\n')
    data = "".join(lines).encode()
    route = ("--weighted", "--route", "n0000", f"n{n-1:04}")
    output = ("--output-format", "rank")

    def run(*opts):
        return subprocess.run([args.binary.resolve(), *opts], input=data, capture_output=True,
                              timeout=90, check=True)

    original = run(*output).stdout
    status = run(*route, "--passes", "0", "--check", "--stats").stderr.decode()
    min_hops, max_hops = (n+3)//5, n-1
    hops = str(min_hops) if min_hops == max_hops else f"{min_hops}..{max_hops}"
    expected = f"cheapest paths {ways[-1]}, total cost {unit*(n-1)}, hops {hops}"
    if expected not in status:
        raise RuntimeError("route count, cost or hop range disagrees with the recurrence")

    times = []
    for i in range(args.repeats + 1):
        start = time.perf_counter_ns()
        result = run(*route, *output)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if result.stdout != original or result.stderr:
            raise RuntimeError("the complete cheapest route union must reproduce every input link")
        if i:
            times.append(elapsed)
    print(f"nodes={n} edges={len(lines)} total_cost={unit*(n-1)} hops={hops} "
          f"count_digits={len(str(ways[-1]))}")
    runs = "run" if len(times) == 1 else "runs"
    print(f"One warmup, {len(times)} timed CLI {runs} with Rank output. "
          f"Median {statistics.median(times):.2f} ms (min {min(times):.2f}, max {max(times):.2f})")


if __name__ == "__main__":
    main()
