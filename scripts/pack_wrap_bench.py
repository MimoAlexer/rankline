"""Compare automatic packing and wrapping against all 114 manual text settings."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

from pack_bench import shelves
from wrap_bench import scale


EXHIBITION = """title "Exhibition opening"

# Artwork and loans
node art_a "Inspect the incoming loan crates"
node art_b "Compare signed condition reports"
node art_c "Place works in the galleries"
node art_d "Notify the lending museums"
art_a -> art_c "No visible damage"
art_b -> art_c "Paperwork complete"
art_c -> art_d "Installation confirmed"

# Visitor information
node guide_a "Proofread the exhibition guide"
node guide_b "Check the audio description tracks"
node guide_c "Publish the visitor resources"
guide_a -> guide_c "Translations approved"
guide_b -> guide_c "Sound check complete"

# Public opening
node guest_a "Confirm accessible entry routes"
node guest_b "Brief the front desk volunteers"
node guest_c "Open the main entrance"
guest_a -> guest_c
guest_b -> guest_c "All posts staffed"

# Lighting and display
node light_a "Install the display case lighting"
node light_b "Measure light levels at each work"
node light_c "Document final lighting settings"
light_a -> light_b "Fixtures mounted"
light_b -> light_a "Adjust glare"
light_b -> light_c "Readings within limits"
""".encode()

# The poster fixes two parallel columns. The other surfaces allow any grid.
PAGES = (("slide", "auto", 1920, 1080), ("poster", "2", 1536, 2048),
         ("square", "auto", 1600, 1600), ("banner", "auto", 2560, 960))
REPORT = ("--output-format", "report")
AUTO = ("--wrap", "auto")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


@dataclass(frozen=True)
class Choice:
    wrap: tuple
    directions: tuple
    columns: int
    canvas: tuple
    scale: Fraction


def aspect(tile):
    canvas = tile["layout"]["canvas"]
    ratio = Fraction(3 * canvas["width"], 4 * canvas["height"])
    return max(ratio, 1 / ratio)


def choices(run):
    """Recover independent tile sizes in both directions, before fitting a page."""
    results = {name: [] for name, *_ in PAGES}
    # Visit defaults first and then widest to narrowest, so max(scale)
    # below resolves equal scales without consulting the program's winner.
    for width in (0, *range(120, 7, -1)):
        flags = ("--wrap", str(width)) if width else ()
        tb, lr = (json.loads(run(EXHIBITION, "--pack", "1", "--direction", direction, *flags, *REPORT))
                  for direction in ("tb", "lr"))
        check(len(tb["tiles"]) == len(lr["tiles"]) == 4, "expected four independent teams")
        tiles = [min(pair, key=aspect)["layout"] for pair in zip(tb["tiles"], lr["tiles"])]
        sizes = [(tile["canvas"]["width"], tile["canvas"]["height"]) for tile in tiles]
        dirs = tuple(tile["direction"] for tile in tiles)
        p = tb["packing"]
        grids = {c: shelves(sizes, c, p["header"], p["minimum_width"])[:2]
                 for c in range(1, len(tiles) + 1)}
        for name, pack, w, h in PAGES:
            def score(c):
                x, y = grids[c]
                return max(x * h, y * w), x * y, c

            columns = min(grids, key=score) if pack == "auto" else int(pack)
            x, y = grids[columns]
            fit = min(Fraction(w, x), Fraction(h, y))
            results[name].append(Choice(flags, dirs, columns, (x, y), fit))
    return results


def verify(doc, svg, expected, w, h):
    fit = expected.scale
    check(scale(svg, w, h) == fit, "manual search and fitted SVG scale disagree")
    check(doc["viewport"] == {"width": w, "height": h, "scale": [fit.numerator, fit.denominator]},
          "wrong viewport scale in report")
    check((doc["canvas"]["width"], doc["canvas"]["height"]) == expected.canvas and
          doc["packing"]["columns"] == expected.columns, "incorrect page arrangement")
    check(tuple(tile["layout"]["direction"] for tile in doc["tiles"]) == expected.directions,
          "tile orientation should use 4:3 independently of the page")


def measure(run, trials, candidates, name, pack, w, h):
    plain = candidates[0]
    winner = max(candidates, key=lambda c: c.scale)
    check(winner.scale > plain.scale, f"{name}: expected a larger fitted scale")
    opts = ("--direction", "auto", "--pack", pack, "--fit", f"{w}x{h}")
    arms = ((), AUTO, winner.wrap)
    warm = [run(EXHIBITION, *opts, *flags) for flags in arms]
    check(warm[1] == warm[2], f"{name}: automatic SVG differs from best manual width")
    base, auto, manual = (json.loads(run(EXHIBITION, *opts, *flags, *REPORT)) for flags in arms)
    search = auto.pop("wrap_search")
    measured = search["measured"]
    columns = int(winner.wrap[1])
    check(type(measured) is int and 2 <= measured <= 114 and
          (search["node_columns"], search["edge_columns"]) == (columns, columns),
          f"{name}: expected width {columns}, got {search}")
    check(auto == manual, f"{name}: values outside wrap_search changed")
    verify(base, warm[0], plain, w, h)
    verify(auto, warm[1], winner, w, h)
    # The smallest text is a 12-unit edge caption. Compare the actual
    # build check with the unrounded scale, outside the timing loop.
    check(12 * plain.scale < 14 <= 12 * winner.scale, f"{name}: expected to cross 14 px")
    for flags, status in (((), 3), (AUTO, 0)):
        out = run(EXHIBITION, *opts, *flags, "--check", "--min-label-px", "14", status=status)
        check(not out, f"{name}: unexpected output from --check")

    samples = [[], [], []]
    for i in range(trials):
        for j in range(3):
            arm = (i + j) % 3
            start = time.perf_counter_ns()
            raw = run(EXHIBITION, *opts, *arms[arm])
            samples[arm].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[arm], f"{name}: non-repeatable SVG")
    timings = "".join(f" {median(times):>9.2f}" for times in samples)
    ties = sum(c.scale == winner.scale for c in candidates)
    print(f"{name:<7} {w:>4}x{h:<4} {pack:>4} {columns:>5} {measured:>6} {ties:>4}"
          f" {str(plain.scale):>10} {str(winner.scale):>10} {float(winner.scale / plain.scale - 1):>7.1%}"
          f"{timings}", flush=True)


def short_labels(run):
    # Every label fits even at width 8. This tests the default tie rule and
    # unchanged-break skipping without materializing 114 large SVGs.
    data = "".join(f"k{i:03d}a -> k{i:03d}b -> k{i:03d}c\n" for i in range(256)).encode()
    opts = ("--pack", "auto", "--direction", "auto", "--fit", "1280x720")
    doc = json.loads(run(data, *opts, *AUTO, *REPORT))
    check(len(doc["tiles"]) == 256 and doc["wrap_search"] ==
          {"node_columns": 34, "edge_columns": 26, "measured": 2}, "short-label tie changed")
    default = run(data, *opts)
    check(run(data, *opts, *AUTO) == default == run(data, *opts, "--wrap", "8"),
          "short-label SVG changed")
    print("256 short-label tiles kept default widths in two probes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed SVG runs per arm (default 3)")
    parser.add_argument("--emit", action="store_true", help="only print the exhibition graph in Rank format")
    args = parser.parse_args()
    if args.emit:
        sys.stdout.buffer.write(EXHIBITION)
        return
    if args.trials < 1:
        parser.error("--trials must be positive")
    binary = args.binary.resolve()

    def run(data, *flags, status=0):
        result = subprocess.run([binary, *flags], input=data, capture_output=True, timeout=30)
        check(result.returncode == status and bool(result.stderr) == bool(status),
              f"{flags} expected exit {status}, got {result.returncode}: {result.stderr[:240]!r}")
        return result.stdout

    candidates = choices(run)
    print(f"114 text settings in both directions. Full SVG medians in ms, {args.trials} rotating trials"
          " after one warmup per arm.")
    print("page     viewport pack  wrap probes ties    default       auto    gain   base ms   auto ms manual ms")
    for page in PAGES:
        measure(run, args.trials, candidates[page[0]], *page)
    print("All four pages passed --min-label-px 14 with automatic wrapping after failing at defaults.")
    short_labels(run)


if __name__ == "__main__":
    main()
