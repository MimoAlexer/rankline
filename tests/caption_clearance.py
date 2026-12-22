"""Check real SVG arrow centerlines against rounded feedback and loop captions."""

import json
from pathlib import Path
import random
import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
STRESS = False
SPACING = "normal"
SVG = "{http://www.w3.org/2000/svg}"
SIMPLE = dict.fromkeys(["ab", "bc", "ca", "sb", "bt"])
SIMPLE["ac"] = "Retry after timeout"
SINGLE = dict.fromkeys(["sa", "ua", "ta", "ax", "ay", "az", "sx"])
SINGLE["aa"] = "Try again after a long delay\nor allow manual intervention"
LONG = 'Revalidate "Δ" & recheck the entire queue\nRetain this batch until the next window'


def mixed(seed=None):
    ids = "abcde" if seed is None else "abcdefg"
    edges = {a+b: f"Step {a} to {b}" for a, b in zip(ids, ids[1:] + ids[:1])}
    for v in ids:
        edges[v+v] = "Local retry"
        edges["s"+v] = None
        edges[v+"t"] = None
    if seed is None:
        edges.update(ae=LONG, bd="Skip", db=LONG, eb="Fail", cb="Back", bb=LONG)
    else:
        rng = random.Random(seed)
        for a in ids:
            for b in ids:
                if rng.random() < .3:
                    edges[a+b] = rng.choice([None, "Revisit", LONG])
    edges.update(ub=None, uc=None, bx=None, cx=None, st="Bypass feedback")
    return edges


def cases():
    fixtures = [("retry", SIMPLE, 12), ("single", SINGLE, 17),
                ("loop-stem", dict(SIMPLE, bb="Loop", cb="Return"), 12),
                ("mixed", mixed(), 10), ("wide", mixed(), 48),
                ("seed41", mixed(41), 25), ("seed84", mixed(84), 12)]
    if STRESS:
        fixtures.extend((f"stress{n}", mixed(3000+n), 10+n%39) for n in range(128))
    for name, edges, gap in fixtures:
        lines = [f"{a} -> {b}" + (" " + json.dumps(text, ensure_ascii=False) if text else "")
                 for (a, b), text in edges.items()]
        for direction in ("tb", "bt", "lr", "rl"):
            yield name, direction, gap, edges, "\n".join(lines).encode()


def segments(d):
    """Yield a line or a Bézier control polygon for each SVG command."""
    point = None
    for command, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", d):
        values = list(map(float, args.replace(",", " ").split()))
        if command == "M":
            point = tuple(values)
            continue
        if command == "H":
            points = [(values[0], point[1])]
        elif command == "V":
            points = [(point[0], values[0])]
        else:
            assert command in ("L", "Q", "C"), command
            points = list(zip(values[::2], values[1::2]))
        yield [point] + points
        point = points[-1]


def intersects(points, rect, depth=0):
    """Only report a hit on the curve itself, never on a control-polygon chord."""
    x, y, w, h, r = rect

    def overlaps(left, top, right, bottom):
        # A rounded rect is its inset rectangle expanded by a disk of radius r.
        if r == 0:
            return left < x+w and top < y+h and right > x and bottom > y
        dx = max(0, x+r-right, left-(x+w-r))
        dy = max(0, y+r-bottom, top-(y+h-r))
        return dx*dx + dy*dy < r*r

    xs, ys = zip(*points)
    if not overlaps(min(xs), min(ys), max(xs), max(ys)):
        return False
    if len(points) == 2 and (xs[0] == xs[1] or ys[0] == ys[1]):
        return True  # An axis-aligned segment fills its entire bounding box.
    if any(overlaps(a, b, a, b) for a, b in (points[0], points[-1])):
        return True
    if depth == 24:
        return False
    # De Casteljau subdivision at t=1/2. Both halves share an actual curve point.
    left, right = [points[0]], [points[-1]]
    while len(points) > 1:
        points = [((a+c)/2, (b+d)/2) for (a, b), (c, d) in zip(points, points[1:])]
        left.append(points[0])
        right.append(points[-1])
    return intersects(left, rect, depth+1) or intersects(right[::-1], rect, depth+1)


def audit(data, edges):
    root = ET.fromstring(data)
    paths, labels = {}, {}
    for element in root.iter():
        kind = element.get("class")
        if kind not in ("edge", "edge-label"):
            continue
        key = element.attrib["data-from"] + element.attrib["data-to"]
        if kind == "edge":
            paths[key] = list(segments(element.attrib["d"]))
        else:
            box = element.find(SVG + "rect")
            labels[key] = tuple(float(box.get(k, 0)) for k in ("x", "y", "width", "height", "rx"))
            x, y, w, h, _ = labels[key]
            assert 0 <= x < x+w <= float(root.get("width"))
            assert 0 <= y < y+h <= float(root.get("height"))
    assert paths.keys() == edges.keys()
    assert labels.keys() == {edge for edge, text in edges.items() if text}
    # a..g are the cycle members. Include unrelated forward arrows and long
    # routes as potential obstructions, but ignore a caption's own arrow.
    return [(key, other) for key, box in labels.items() if all(v in "abcdefg" for v in key)
            for other, pieces in paths.items() if other != key
            and any(intersects(piece, box) for piece in pieces)]


class CaptionClearance(unittest.TestCase):
    def test_curve_intersections(self):
        for d, x, y in [("M0 0 Q5 10 10 0", 5, 5), ("M0 0 C0 8 8 8 8 0", 4, 6)]:
            arc, = segments(d)
            self.assertTrue(intersects(arc, (x-1, y-1, 2, 2, 1)))
            self.assertFalse(intersects(arc, (x-1, -1, 2, 2, 1)))
        self.assertFalse(intersects([(0, 0), (1, 0)], (0, 0, 20, 20, 6)))

    def test_feedback_and_loops(self):
        for name, direction, gap, edges, graph in cases():
            with self.subTest(graph=name, direction=direction, gap=gap):
                svg = subprocess.check_output([BINARY, "--direction", direction, "--port-gap",
                                               str(gap), "--spacing", SPACING], input=graph, timeout=10)
                hits = audit(svg, edges)
                self.assertFalse(hits, f"(caption, hidden arrow) pairs: {hits[:6]}")


if __name__ == "__main__":
    if "--spacing" in sys.argv:
        index = sys.argv.index("--spacing")
        sys.argv.pop(index)
        SPACING = sys.argv.pop(index)
    if "--stress" in sys.argv:
        STRESS = True
        sys.argv.remove("--stress")
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
