"""Audit variable-length component rows and time complete fitted SVG exports."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

from wrap_bench import scale


BROADCAST = (Path(__file__).resolve().parents[1] / "examples/broadcast.rank").read_bytes()
GAP = 24
REPORT = ("--output-format", "report")


def batch():
    """1,200 work orders sorted by department, with wide fan-ins then narrow chains."""
    lines = ['title "Production work orders"\n']
    for i in range(1200):
        if i < 300:
            lines.extend(f"g{i:04d}_{j}->g{i:04d}_z\n" for j in range(8 + i % 3))
        else:
            lines.append("->".join(f"g{i:04d}_{j}" for j in range(2 + i % 4)) + "\n")
    return "".join(lines).encode()


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def minimum_height(sizes, info, width):
    """Shortest stack under a width cap. Enumerate all feasible final rows per prefix."""
    if width < info["minimum_width"]:
        return None
    table = [(info["header"] + GAP, 0)]
    for end in range(1, len(sizes) + 1):
        occupied, tallest, best = GAP, 0, None
        for start in range(end - 1, -1, -1):
            w, h = sizes[start]
            occupied += w + GAP
            if occupied > width:
                break
            tallest = max(tallest, h)
            # At equal heights the earliest start gives the longest last row.
            # The prefix already has its own tie broken in the same way.
            option = table[start][0] + tallest + GAP, start
            if best is None or option < best:
                best = option
        if best is None:
            return None
        table.append(best)
    rows, end = [], len(sizes)
    while end:
        start = table[end][1]
        rows.append(end - start)
        end = start
    return table[-1][0], rows[::-1]


def verify_flow(doc, target=(4, 3)):
    info, tiles = doc["packing"], doc["tiles"]
    cols = info["row_lengths"]
    check(info["automatic"] is True and info["gap"] == GAP and
          info["columns"] == max(cols) and info["rows"] == len(cols) and
          min(cols) > 0 and sum(cols) == len(tiles), "invalid flow metadata")
    sizes = [(t["layout"]["canvas"]["width"], t["layout"]["canvas"]["height"]) for t in tiles]
    width, height = doc["canvas"]["width"], doc["canvas"]["height"]
    tw, th = target
    score = max(width * th, height * tw)
    # An integer score beats this one iff it fits under BOTH caps at score - 1.
    smaller = minimum_height(sizes, info, (score - 1) // th)
    check(smaller is None or smaller[0] * tw >= score, "a better partition exists")
    check(minimum_height(sizes, info, score // th) == (height, cols),
          "wrong minimum height or final-row tie break")

    i, y, widest = 0, info["header"] + GAP, info["minimum_width"]
    for length in cols:
        row = sizes[i:i + length]
        span = sum(w for w, _ in row) + GAP * (length - 1)
        tallest = max(h for _, h in row)
        widest = max(widest, span + 2 * GAP)
        x = (width - span) // 2
        for w, h in row:
            check(tiles[i]["offset"] == [x, y + (tallest - h) // 2], f"wrong tile offset {i}")
            x += w + GAP
            i += 1
        y += tallest + GAP
    check((width, height) == (widest, y), "wrong outer canvas")


def fitted(doc, svg, target):
    ratio = scale(svg, *target)
    viewport = doc["viewport"]
    check((viewport["width"], viewport["height"]) == target and
          viewport["scale"] == [ratio.numerator, ratio.denominator] and
          ratio == min(Fraction(target[0], doc["canvas"]["width"]),
                       Fraction(target[1], doc["canvas"]["height"])), "inconsistent SVG scale")
    return ratio


def measure(run, trials, name, data, count, target, *options):
    flags = ("--fit", f"{target[0]}x{target[1]}", *options)
    arms = ("auto", "flow")
    ordinary, flow = (json.loads(run(data, "--pack", arm, *flags, *REPORT)) for arm in arms)
    check(len(ordinary["tiles"]) == len(flow["tiles"]) == count, "missing components")
    check(all(a["layout"] == b["layout"] for a, b in zip(ordinary["tiles"], flow["tiles"])),
          "tile content or order changed")
    verify_flow(flow, target)
    rows = flow["packing"]["row_lengths"]
    warm = {arm: run(data, "--pack", arm, *flags) for arm in arms}
    old, new = fitted(ordinary, warm["auto"], target), fitted(flow, warm["flow"], target)
    check(new > old, f"{name}: expected larger text on this fixture")
    if name == "broadcast":
        # Arrow captions use a 12-unit font. Check the actual CLI condition
        # against the rational fitted size rather than rounding before testing.
        check(12 * old < 16 <= 12 * new, "expected to cross the 16 px threshold")
        for arm, status in zip(arms, (3, 0)):
            out = run(data, "--pack", arm, *flags, "--check", "--min-label-px", "16", status=status)
            check(not out, "unexpected output during validation")
    del ordinary, flow

    samples = {arm: [] for arm in arms}
    for i in range(trials):
        for arm in (arms[::-1] if i % 2 else arms):
            start = time.perf_counter_ns()
            raw = run(data, "--pack", arm, *flags)
            samples[arm].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[arm], f"{name}: non-repeatable {arm} SVG")
    pattern = "+".join(map(str, rows)) if count < 10 else f"{len(rows)} rows"
    print(f"{name:<10} {count:>6,} {pattern:>9} {str(old):>12} {str(new):>12}"
          f" {float(new / old - 1):>7.1%} {median(samples['auto']):>10.2f} {median(samples['flow']):>10.2f}")
    if name == "broadcast":
        print(f"  Arrow labels {float(12 * old):.2f} to {float(12 * new):.2f} px. Only flow passes 16 px.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed SVG runs per variant (default 3)")
    parser.add_argument("--emit", nargs="?", choices=("broadcast", "batch"), const="broadcast",
                        help="only write the chosen graph to stdout (default broadcast)")
    args = parser.parse_args()
    if args.emit:
        sys.stdout.buffer.write(BROADCAST if args.emit == "broadcast" else batch())
        return
    if args.trials < 1:
        parser.error("--trials must be positive")
    binary = args.binary.resolve()

    def run(data, *flags, status=0):
        p = subprocess.run([binary, *flags], input=data, capture_output=True, timeout=30)
        check(p.returncode == status and bool(p.stderr) == bool(status),
              f"{flags}: expected {status}, got {p.returncode}: {p.stderr[:250]!r}")
        return p.stdout

    # With no viewport the target is 4:3. Equal tiles also exercise row ties.
    equal = "".join(f"node t{i}\n" for i in range(7)).encode()
    verify_flow(json.loads(run(equal, "--pack", "flow", *REPORT)))
    print(f"1920x1080 SVG, {args.trials} alternating trials after one warmup per variant")
    print("fixture     tiles      flow    auto fit     flow fit     gain    auto ms    flow ms")
    measure(run, args.trials, "broadcast", BROADCAST, 4, (1920, 1080), "--wrap", "auto")
    measure(run, args.trials, "batch", batch(), 1200, (1920, 1080))


if __name__ == "__main__":
    main()
