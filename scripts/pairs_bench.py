"""Verify and time crossing-pair pages in a 50,000-edge, two-layer diagram."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

GROUPS = 500
EDGES = GROUPS * 100
SIDE = GROUPS * 10
PAGE = 64
# Each reversed pair of K10,10 blocks contributes 100 * 100 inversions.
# Within a block, choose two different sources and two different targets.
TOTAL = GROUPS * (GROUPS - 1) // 2 * 10000 + GROUPS * 45**2


def fixture():
    return "".join(f"a{10*g+i:04d}->b{10*(GROUPS-1-g)+j:04d}\n"
                   for g in range(GROUPS) for i in range(10) for j in range(10)).encode()


def preceding(edge):
    """Number of crossings whose later edge is strictly before this one."""
    g, local = divmod(edge, 100)
    i, j = divmod(local, 10)
    complete = g * (g - 1) // 2 * 10000 + g * 45**2
    # Each previous local edge crosses all 100*g earlier-block links.
    # Inside this block an edge (i,j) has i*(9-j) earlier inversions.
    whole_rows = i * (i - 1) // 2 * 45
    part_row = i * (9 * j - j * (j - 1) // 2)
    return complete + local * 100 * g + whole_rows + part_row


def item(index):
    """Invert the closed-form prefix without visiting the skipped pairs."""
    lo, hi = 0, EDGES
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if preceding(mid) <= index:
            lo = mid
        else:
            hi = mid
    g, local = divmod(lo, 100)
    i, j = divmod(local, 10)
    k = index - preceding(lo)
    same = i * (9 - j)
    # Increasing target slot puts this block first, then earlier blocks
    # in reverse order. Within each target, sources increase.
    if k < same:
        target, source = divmod(k, i)
        earlier = 100 * g + 10 * source + j + 1 + target
    else:
        block, slot = divmod(k - same, 100)
        target, source = divmod(slot, 10)
        earlier = 100 * (g - 1 - block) + 10 * source + target
    return {"boundary": 0, "edges": [earlier, lo]}


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify(doc, limit, offset):
    details = doc["crossing_details"]
    boundary, = details["boundaries"]
    check(doc["crossings_before"] == doc["crossings_after"] ==
          boundary["before"] == boundary["after"] == TOTAL, "wrong crossing total")
    check(len(doc["nodes"]) == 2 * SIDE and len(doc["paths"]) == len(details["edges"]) == EDGES,
          "changed input graph")
    check(doc["layers"] == [list(range(SIDE)), list(range(SIDE, 2 * SIDE))],
          "expected canonical two-layer order")
    for edge, (path, counts) in enumerate(zip(doc["paths"], details["edges"])):
        g, local = divmod(edge, 100)
        i, j = divmod(local, 10)
        hits = 100 * (GROUPS - 1) + i * (9 - j) + (9 - i) * j
        check(path == [10 * g + i, SIDE + 10 * (GROUPS - 1 - g) + j] and
              counts["before"] == counts["after"] == hits, f"wrong path or count at {edge}")
    if not limit:
        check("pairs" not in details, "unexpected page in unpaged report")
        return 0
    page = details["pairs"]
    size = min(limit, max(TOTAL - offset, 0))
    check(page["offset"] == offset and page["limit"] == limit and len(page["items"]) == size
          and page["remaining"] == max(TOTAL - offset - size, 0), f"bad page at {offset}")
    for i, actual in enumerate(page["items"], offset):
        check(actual == item(i), f"wrong pair at offset {i}: {actual}")
    return size


def command(binary, limit, offset):
    args = [binary, "--passes", "0", "--output-format", "report"]
    if not limit:
        return [*args, "--explain-crossings"]
    args += ["--crossing-pairs", str(limit)]
    if offset:
        args += ["--crossing-offset", str(offset)]
    return args


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=5, help="timed runs per variant (default 5)")
    parser.add_argument("--emit", action="store_true", help="only write the benchmark graph to stdout")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    data = fixture()
    if args.emit:
        sys.stdout.buffer.write(data)
        return
    binary = args.binary.resolve()
    cases = [("no page", 0, 0), ("first", PAGE, 0), ("middle", PAGE, TOTAL // 2),
             ("tail", PAGE, TOTAL - PAGE)]
    # Check a page spanning a block transition, a truncated tail and empty
    # pages. The final offset also catches unsigned addition or subtraction wrap.
    extras = [(1, 0), (50000, preceding(EDGES // 2) - 1), (PAGE, TOTAL - 7),
              (PAGE, TOTAL), (PAGE, (1 << 64) - 1)]
    for limit, offset in extras:
        raw = subprocess.check_output(command(binary, limit, offset), input=data, timeout=60)
        verify(json.loads(raw), limit, offset)

    samples = {name: [] for name, _, _ in cases}
    sizes = {}
    for name, limit, offset in cases:
        # One complete warmup, with its JSON checked outside the timed trials.
        raw = subprocess.check_output(command(binary, limit, offset), input=data, timeout=60)
        sizes[name] = verify(json.loads(raw), limit, offset)
    for i in range(args.trials):
        for name, limit, offset in (reversed(cases) if i % 2 else cases):
            cmd = command(binary, limit, offset)
            start = time.perf_counter_ns()
            subprocess.run(cmd, input=data, stdout=subprocess.DEVNULL, check=True, timeout=60)
            samples[name].append((time.perf_counter_ns() - start) / 1e6)

    print(f"{2*SIDE:,} nodes, {EDGES:,} edges, {TOTAL:,} crossings, zero ordering passes")
    print(f"Complete CLI reports, {args.trials} alternating trials, one warmup per variant")
    print("variant            offset   items    median ms     min ms     max ms")
    for name, limit, offset in cases:
        elapsed = samples[name]
        shown = f"{offset:,}" if limit else "-"
        print(f"{name:<9} {shown:>15} {sizes[name]:>7} {median(elapsed):>12.2f}"
              f" {min(elapsed):>10.2f} {max(elapsed):>10.2f}")


if __name__ == "__main__":
    main()
