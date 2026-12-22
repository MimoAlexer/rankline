"""Check automatic wrapping against manual SVGs and time the full CLI."""

import argparse
from fractions import Fraction
from io import BytesIO
import json
from pathlib import Path
from statistics import median
import subprocess
import time
import xml.etree.ElementTree as ET

from benchmark import SIZES, fixture

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
AUTO = ("--wrap", "auto")
REPORT = ("--output-format", "report")


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def run(command, source, *args, output=subprocess.PIPE):
    result = subprocess.run([*command, *args], input=source, stdout=output,
                            stderr=subprocess.PIPE, check=True, timeout=60)
    require(not result.stderr, f"unexpected diagnostic: {result.stderr[:300]!r}")
    return result.stdout


def scale(svg, width, height):
    # Read the real logical canvas independently of the JSON report. Stop
    # at the nested viewport so even the large SVG needs no full DOM.
    elements = ET.iterparse(BytesIO(svg), events=("start",))
    _, root = next(elements)
    require(root.get("viewBox") == f"0 0 {width} {height}", "wrong output viewport")
    inner = next(node for _, node in elements if node.tag == root.tag)
    x, y, w, h = map(int, inner.get("viewBox").split())
    require(x == y == 0 and inner.get("preserveAspectRatio") == "xMidYMid meet",
            "expected uniformly fitted SVG")
    return min(Fraction(width, w), Fraction(height, h))


def verify(name, command, source, width, height):
    # Try defaults first and uniform widths in descending order. Replacing
    # a candidate only on a strict gain implements both tie rules.
    best_svg = run(command, source)
    default = best = scale(best_svg, width, height)
    winner = ()
    short = name == "large"
    # Every large-graph label is a five-character ID with no edge caption.
    # The narrowest possible wrap already fits them all.
    for columns in ((8,) if short else range(120, 7, -1)):
        flags = ("--wrap", str(columns))
        candidate = run(command, source, *flags)
        ratio = scale(candidate, width, height)
        if short:
            require(candidate == best_svg, "short IDs changed at width 8")
        if ratio > best:
            best, winner, best_svg = ratio, flags, candidate

    require(run(command, source, *AUTO) == best_svg, f"{name}: SVG differs from best manual result")
    manual = json.loads(run(command, source, *winner, *REPORT))
    actual = json.loads(run(command, source, *AUTO, *REPORT))
    require(actual["viewport"] == {"width": width, "height": height,
                                   "scale": [best.numerator, best.denominator]},
            f"{name}: reported scale disagrees with SVG")
    layouts = [actual]
    if name == "pair":
        require([p["view"] for p in actual["panels"]] == ["before", "after"], "missing panel")
        layouts = [p["layout"] for p in actual["panels"]]
    if short:
        depth, breadth = SIZES["large"]
        require(len(actual["nodes"]) == depth * breadth and
                len(actual["paths"]) == len(source.splitlines()), "wrong short-ID graph size")
    searches = [layout.pop("wrap_search") for layout in layouts]
    measured = searches[0]["measured"]
    require(type(measured) is int and 2 <= measured <= 114, f"{name}: invalid width count")
    if short:
        require(measured == 2, f"short labels needed {measured} probes instead of two")
    nodes, edges = (int(winner[1]),) * 2 if winner else (34, 26)
    expected = {"node_columns": nodes, "edge_columns": edges, "measured": measured}
    require(all(info == expected for info in searches), f"{name}: expected {expected}, got {searches}")
    require(actual == manual, f"{name}: automatic and manual layouts differ")
    return default, best, f"{nodes}/{edges}", measured


def measure(command, source, trials):
    samples = [[], []]
    arms = ((), AUTO)
    for flags in arms:
        run(command, source, *flags, output=subprocess.DEVNULL)
    for i in range(trials):
        for index in ((1, 0) if i % 2 else (0, 1)):
            start = time.perf_counter_ns()
            run(command, source, *arms[index], output=subprocess.DEVNULL)
            samples[index].append((time.perf_counter_ns() - start) / 1e6)
    return tuple(map(median, samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=5, help="timed runs per arm (default 5)")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    cases = (
        ("concert", [EXAMPLES / "concert.rank"], b"", 600, 1024),
        ("pair", [EXAMPLES / "lanes-next.rank", "--compare", EXAMPLES / "lanes.rank",
                  "--compare-view", "both"], b"", 1024, 768),
        ("large", [], fixture(*SIZES["large"]), 1024, 768),
    )
    print("Concert and pair use 114 manual SVGs each. Large checks the 8-column minimum.")
    print(f"SVG CLI medians in ms, {args.trials} alternating trials per arm after one warmup.")
    print("case       node/edge  probes    default fit       auto fit     gain   default ms   auto ms")
    for name, paths, source, w, h in cases:
        command = [args.binary.resolve(), *paths, "--direction", "auto", "--fit", f"{w}x{h}"]
        default, best, columns, probes = verify(name, command, source, w, h)
        first, second = measure(command, source, args.trials)
        print(f"{name:<10} {columns:>9} {probes:>7} {str(default):>14} {str(best):>14}"
              f" {float(best/default - 1):>7.1%} {first:>12.2f} {second:>9.2f}", flush=True)


if __name__ == "__main__":
    main()
