"""Measure complete SVG runs and verify that bridges only clip the chosen arrows."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import time
import xml.etree.ElementTree as ET

from benchmark import SIZES, fixture


LIMITS = (0, 64, 50000)
SVG = "{http://www.w3.org/2000/svg}"
RECT = re.compile(r"M\s*([\d.]+)[ ,]+([\d.]+)\s*H\s*([\d.]+)\s*V\s*([\d.]+)\s*H\s*([\d.]+)\s*Z")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def cases():
    for name in ("small", "medium"):
        yield name, fixture(*SIZES[name]), [], 0
    # Mirror every source slot onto the opposite target slot. All n choose 2
    # crossings coincide. Jump to the last page without visiting that prefix.
    n = 4096
    data = "".join(f"a{i:04d}->b{n-1-i:04d}\n" for i in range(n)).encode()
    yield "overlap", data, ["--passes", "0"], n * (n - 1) // 2 - max(LIMITS)


def snapshot(raw, expected, overlap):
    """Strip only clip references, their definitions and the accessible description."""
    root = ET.fromstring(raw)
    defs = root.find(SVG + "defs")
    root.find(SVG + "desc").text = None
    clips = {}
    for clip in defs.findall(SVG + "clipPath"):
        key = "url(#" + clip.attrib["id"] + ")"
        check(key not in clips and clip.get("clipPathUnits") == "userSpaceOnUse", "bad clip ID or units")
        path, = clip
        check(path.tag == SVG + "path" and path.get("clip-rule") == "evenodd", "bad clip path")
        d = path.attrib["d"]
        boxes = RECT.findall(d)
        check(len(boxes) > 1 and not RECT.sub("", d).strip(), "expected outer frame and cutouts")
        x, y, right, bottom, left = map(float, boxes[0])
        check(x == y == left == 0 and right == float(root.get("width")) and
              bottom == float(root.get("height")), "wrong clip extent")
        for box in boxes[1:]:
            x, y, r, b, l = map(float, box)
            check(x == l and 0 <= x < r <= right and 0 <= y < b <= bottom, "invalid cutout")
        clips[key] = len(boxes) - 1
    # Remove all clip definitions at once, avoiding quadratic XML child removals.
    defs[:] = [child for child in defs if child.tag != SVG + "clipPath"]
    used = {}
    for element in root.iter():
        element.tail = None
        ref = element.attrib.pop("clip-path", None)
        if ref is None:
            continue
        check(element.get("class") == "edge" and ref in clips, "unexpected clip reference")
        edge = element.attrib["data-from"], element.attrib["data-to"]
        count = clips.pop(ref)
        check(edge not in used and 1 <= count <= 8 * expected[edge], f"unexpected clip on {edge}")
        if overlap:
            check(count == 1, "coincident cutouts should collapse into one rectangle per arrow")
        used[edge] = count
    check(not clips and used.keys() == expected.keys(), "wrong set of clipped arrows")
    return ET.tostring(root), len(used), sum(used.values())


def measure(binary, name, data, options, offset, trials):
    base = [binary, *options]
    skip = ["--crossing-offset", str(offset)] if offset else []
    # This lookup is outside the timed region and is bounded by page size.
    report = json.loads(subprocess.check_output(
        [*base, "--output-format", "report", "--crossing-pairs", str(max(LIMITS)), *skip],
        input=data, timeout=60))
    total = report["crossings_after"]
    page = report["crossing_details"]["pairs"]
    items = page["items"]
    check(page["offset"] == offset and len(items) == min(total - offset, max(LIMITS)), "wrong page")
    if name == "overlap":
        check(total == offset + max(LIMITS), "wrong inversion count")
    ids = [node["id"] for node in report["nodes"]]
    paths = [(ids[path[0]], ids[path[-1]]) for path in report["paths"]]
    # No special styles are enabled. The lower path index passes underneath.
    under = [paths[min(item["edges"])] for item in items]
    commands = {n: base + (["--bridges", str(n), *skip] if n else []) for n in LIMITS}
    warm, counts = {}, {}
    for n, cmd in commands.items():
        warm[n] = subprocess.check_output(cmd, input=data, timeout=60)
        drawing, affected, holes = snapshot(warm[n], Counter(under[:n]), name == "overlap")
        if n == 0:
            ordinary = drawing
        check(drawing == ordinary, f"{name}: drawing changed outside bridge clips")
        counts[n] = (affected, holes)
    empty = subprocess.check_output([*base, "--bridges", "64", "--crossing-offset", str(total)],
                                    input=data, timeout=60)
    check(empty == warm[0], f"{name}: empty page changed the SVG")

    samples = {n: [] for n in LIMITS}
    for i in range(trials):
        for n in (reversed(LIMITS) if i % 2 else LIMITS):
            start = time.perf_counter_ns()
            raw = subprocess.check_output(commands[n], input=data, timeout=60)
            samples[n].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[n], f"{name}: SVG was not repeatable")
    print(f"{name}: {len(ids):,} nodes, {len(paths):,} edges, {total:,} crossings, offset {offset:,}")
    for n in LIMITS:
        affected, holes = counts[n]
        label = f"{n:,}" if n else "ordinary"
        print(f"  {label:>8} {min(n, len(items)):>9,} {affected:>9,} {holes:>12,}"
              f" {len(warm[n]):>13,} {median(samples[n]):>11.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=5, help="timed runs per variant (default 5)")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    print(f"Complete SVG to a pipe, {args.trials} alternating trials, one warmup per variant")
    print("     limit     pairs     edges   rectangles     SVG bytes   median ms")
    for case in cases():
        measure(args.binary.resolve(), *case, args.trials)


if __name__ == "__main__":
    main()
