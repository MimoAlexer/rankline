"""Verify component packing against standalone diagrams and time fitted SVG exports."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import subprocess
import time
import xml.etree.ElementTree as ET


WIDTH, HEIGHT, GAP = 1280, 720, 24
FIT = ("--fit", f"{WIDTH}x{HEIGHT}")
REPORT = ("--output-format", "report")
AUTO = ("--pack", "auto")
# One weak component per pattern. Equal-width prefixes make the same template
# comparable across tiles, including the bounds of implicit node labels.
PATTERNS = (
    "node @a\n",
    "@a->@c\n@a->@d\n@b->@c\n@b->@d\n",
    '@a->@b "verify" ->@c->@d\n@a->@d "skip"\n',
    '@a->@b->@a\n@b->@b "retry"\n@b->@c\n',
    "@a->@z->@m\n@b->@y->@m\n@c->@x->@m\n",
    '@a->@e\n@b->@e\n@c->@e\n@d->@e\n@e->@f "done"\n',
)


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def prefix(i):
    return f"g{i:04d}_".encode()


def component(i):
    return PATTERNS[i % len(PATTERNS)].encode().replace(b"@", prefix(i))


def shelves(sizes, columns, header, minimum):
    rows = [sizes[i:i + columns] for i in range(0, len(sizes), columns)]
    widths = [sum(w for w, _ in row) + GAP * (len(row) - 1) for row in rows]
    heights = [max(h for _, h in row) for row in rows]
    width = max(minimum, max(widths) + 2 * GAP)
    height = header + sum(heights) + (len(rows) + 1) * GAP
    return width, height, widths, heights


def verify_grid(doc):
    info, tiles = doc["packing"], doc["tiles"]
    sizes = [(t["layout"]["canvas"]["width"], t["layout"]["canvas"]["height"]) for t in tiles]

    def grid(columns):
        return shelves(sizes, columns, info["header"], info["minimum_width"])

    def score(columns):
        w, h, _, _ = grid(columns)
        return max(w * HEIGHT, h * WIDTH), w * h, columns

    columns = min(range(1, len(tiles) + 1), key=score)
    w, h, widths, heights = grid(columns)
    check(info["automatic"] is True and info["gap"] == GAP and
          (info["columns"], info["rows"]) == (columns, len(widths)), "suboptimal packing")
    check(doc["canvas"] == {"width": w, "height": h}, "incorrect packed canvas")
    y = info["header"] + GAP
    for row, (width, height) in enumerate(zip(widths, heights)):
        x = (w - width) // 2
        for i in range(row * columns, min(len(tiles), (row + 1) * columns)):
            tw, th = sizes[i]
            check(tiles[i]["offset"] == [x, y + (height - th) // 2], f"incorrect offset at tile {i}")
            x += tw + GAP
        y += height + GAP
    return columns


def scale(doc, svg):
    outer = ET.fromstring(svg)
    inner = outer.find("{*}svg")
    w, h = doc["canvas"]["width"], doc["canvas"]["height"]
    check((outer.get("width"), outer.get("height")) == (str(WIDTH), str(HEIGHT)) and
          outer.get("viewBox") == f"0 0 {WIDTH} {HEIGHT}" and
          inner.get("viewBox") == f"0 0 {w} {h}" and
          inner.get("preserveAspectRatio") == "xMidYMid meet", "incorrect fitted viewBox")
    if "tiles" in doc:
        ids = [e.get("id") for e in outer.iter() if e.get("id")]
        check(len(set(ids)) == len(ids), "duplicate SVG IDs across tiles")
        groups = inner.findall("{*}g[@class='component-tile']")
        check(len(groups) == len(doc["tiles"]), "missing SVG tile")
        for group, tile in zip(groups, doc["tiles"]):
            x, y = tile["offset"]
            check(group.get("transform") == f"translate({x} {y})", "incorrect SVG placement")
            names = sorted(g.get("data-id") for g in group.findall(".//{*}g[@class='node']"))
            check(names == [v["id"] for v in tile["layout"]["nodes"]], "incorrect nodes in SVG tile")
    s = min(Fraction(WIDTH, w), Fraction(HEIGHT, h))
    check(doc["viewport"] == {"width": WIDTH, "height": HEIGHT,
                              "scale": [s.numerator, s.denominator]}, "incorrect viewport scale")
    return s


def measure(run, count, references, trials):
    # Reverse source order so ordering by minimum ID is observable.
    title = f"Independent workflows & checks ({count})"
    data = f'title "{title}"\n'.encode() + b"".join(component(i) for i in reversed(range(count)))
    ordinary = json.loads(run(data, *FIT, *REPORT))
    packed = json.loads(run(data, *FIT, *AUTO, *REPORT))
    tiles = packed["tiles"]
    check(len(tiles) == count and packed["title"] == ordinary["title"] == title, "lost title or tiles")
    for i, tile in enumerate(tiles):
        expected = references[i % len(references)].replace(prefix(0), prefix(i))
        check(tile["layout"] == json.loads(expected), f"tile {i} differs from standalone layout")
    for key in ("crossings_before", "crossings_after"):
        check(packed[key] == sum(t["layout"][key] for t in tiles), f"incorrect {key}")
    check(packed["optimal"] is all(t["layout"]["optimal"] for t in tiles), "wrong optimality")
    for key in ("nodes", "paths"):
        check(len(ordinary[key]) == sum(len(t["layout"][key]) for t in tiles), f"lost {key}")

    columns = verify_grid(packed)
    fixed_args = ("--pack", str(columns))
    fixed = json.loads(run(data, *FIT, *fixed_args, *REPORT))
    check(fixed["packing"]["automatic"] is False, "fixed packing marked automatic")
    fixed["packing"]["automatic"] = True
    check(packed == fixed, "fixed and automatic reports differ")
    arms = ((), AUTO)
    warm = [run(data, *FIT, *flags) for flags in arms]
    check(warm[1] == run(data, *FIT, *fixed_args), "fixed and automatic SVGs differ")
    normal, tiled = scale(ordinary, warm[0]), scale(packed, warm[1])
    check(tiled > normal, "expected a larger fitted scale on this fixture")

    samples = [[], []]
    for i in range(trials):
        for arm in ((1, 0) if i % 2 else (0, 1)):
            start = time.perf_counter_ns()
            raw = run(data, *FIT, *arms[arm])
            samples[arm].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[arm], "SVG changed between trials")
    grid = f"{columns}x{packed['packing']['rows']}"
    print(f"{count:>6} {len(ordinary['nodes']):>7,} {grid:>8} {str(normal):>13} {str(tiled):>13}"
          f" {float(tiled / normal):>7.2f}x {median(samples[0]):>11.2f} {median(samples[1]):>10.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed runs per variant (default 3)")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    binary = args.binary.resolve()

    def run(data, *flags):
        return subprocess.check_output([binary, "--exact-budget", "0", *flags], input=data, timeout=30)

    # Give every tile the same exact-search budget as its standalone reference.
    references = [run(component(i).replace(prefix(i), prefix(0)), *REPORT) for i in range(len(PATTERNS))]
    print(f"Fitted {WIDTH}x{HEIGHT} SVG, {args.trials} alternating trials after one warmup, exact budget 0")
    print(" tiles   nodes     grid   plain scale  packed scale     gain    plain ms  packed ms")
    for count in (19, 768):
        measure(run, count, references, args.trials)


if __name__ == "__main__":
    main()
