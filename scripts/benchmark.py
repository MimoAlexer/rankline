"""Time complete Rankline processes on repeatable input, with no dependencies."""

import argparse
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import time

SIZES = {"small": (12, 20), "medium": (20, 50), "large": (40, 100), "desks": (2, 1800)}


def fixture(depth, width):
    if depth == 2:
        # A repeated nonplanar-looking initial order with a zero-crossing
        # layout. Each six-vertex tree needs 396 units of exact-search work.
        pattern = ((0, 3), (0, 4), (0, 5), (1, 4), (2, 3))
        return "".join(f"n{k+a:04d} -> n{k+b:04d}\n"
                       for k in range(0, depth * width, 6) for a, b in pattern).encode()
    rng = random.Random(727)
    edges = set()
    for r in range(depth - 1):
        for j in range(width):
            source = r * width + j
            edges.add((source, source + width))  # Force all ranks to be occupied.
            for _ in range(2):
                edges.add((source, (r + 1) * width + rng.randrange(width)))
            if r + 3 < depth and j % 4 == 0:
                edges.add((source, (r + 3) * width + rng.randrange(width)))
    return "".join(f"n{u:04d} -> n{v:04d}\n" for u, v in sorted(edges)).encode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    p.add_argument("--trials", type=int, default=7)
    p.add_argument("--emit", choices=SIZES, help="only write the specified graph to stdout")
    args = p.parse_args()
    if args.emit:
        sys.stdout.buffer.write(fixture(*SIZES[args.emit]))
        return
    if args.trials < 1:
        p.error("--trials must be positive")
    command = [args.binary.resolve(), "--stats"]
    print(f"{args.trials} trials per case, one warmup excluded, elapsed milliseconds")
    print("case        nodes    edges      crossings before -> after       median      min      max")
    for name, (depth, width) in SIZES.items():
        source = fixture(depth, width)
        samples, stats = [], None
        for _ in range(args.trials + 1):
            start = time.perf_counter_ns()
            proc = subprocess.run(command, input=source, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, check=True, timeout=60)
            samples.append((time.perf_counter_ns() - start) / 1e6)
            if stats is not None and proc.stderr != stats:
                raise RuntimeError("non-repeatable stats")
            stats = proc.stderr
        before, after = map(int, re.search(rb"crossings (\d+) -> (\d+)", stats).groups())
        if after > before:
            raise RuntimeError("crossing count increased")
        elapsed = samples[1:]
        print(f"{name:<10} {depth * width:>6} {len(source.splitlines()):>8}      "
              f"{before:>12,} -> {after:<12,} {statistics.median(elapsed):>8.2f} "
              f"{min(elapsed):>8.2f} {max(elapsed):>8.2f}")


if __name__ == "__main__":
    main()
