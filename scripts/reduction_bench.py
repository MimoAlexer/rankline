"""Measure CLI transitive reduction on a dense, reproducible dependency graph."""

import argparse
import hashlib
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


def fixture(n):
    return "".join(f"p{a:03} -> p{b:03}\n"
                   for a in range(n) for b in range(a + 1, n)).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--nodes", type=int, default=316)
    parser.add_argument("--trials", type=int, default=7)
    parser.add_argument("--emit", action="store_true", help="write test input to stdout and exit")
    args = parser.parse_args()
    n = args.nodes
    if not 2 <= n <= 316 or args.trials < 1:
        parser.error("use 2..316 nodes and at least one trial")
    graph = fixture(n)
    if args.emit:
        sys.stdout.buffer.write(graph)
        return
    command = [args.binary.resolve(), "--reduce-transitive", "--stats"]
    times = []
    digest = None
    for _ in range(args.trials + 1):
        start = time.perf_counter_ns()
        proc = subprocess.run(command, input=graph, capture_output=True, check=True, timeout=60)
        times.append((time.perf_counter_ns() - start) / 1e6)
        value = hashlib.sha256(proc.stdout).hexdigest()
        if digest is not None and digest != value:
            raise RuntimeError("SVG changed between runs")
        digest = value
    svg = ET.fromstring(proc.stdout)
    actual = [(e.get("data-from"), e.get("data-to"))
              for e in svg.findall('.//{*}path[@class="edge"]')]
    expected = [(f"p{i:03}", f"p{i+1:03}") for i in range(n - 1)]
    if actual != expected:
        raise RuntimeError("expected only consecutive dependencies")
    print(f"{n} nodes, {math.comb(n, 2)} directed edges, {math.comb(n, 3):,} routing vertices avoided")
    print(proc.stderr.decode().strip())
    print(f"{args.trials} timed trials after a warmup, median {statistics.median(times[1:]):.2f} ms"
          f" (min {min(times[1:]):.2f}, max {max(times[1:]):.2f})")
    print(f"{len(proc.stdout)} SVG bytes, sha256 {digest}")


if __name__ == "__main__":
    main()
