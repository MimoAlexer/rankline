"""Read absolute SVG cubics and locate the intersections on a crossing page."""

from bisect import bisect_right
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
GEO, LIMIT, OFFSET = "--geometry", "--crossing-pairs", "--crossing-offset"
DIRECTIONS = ("tb", "bt", "lr", "rl")
ZERO = ("--passes", "0")
TWICE = b'''title "Bypasses and feedback"
a -> z "review" -> a "retry"
z -> z "loop"
a -> m -> n -> c
b -> m "enter"
n -> y "exit"
b -> y "bypass"
z -> c "shortcut"
'''


def dense(labels):
    lines = ['node a1 "Dispatch and release"', 'node b2 "Final\\nreview"']
    for i, j in product(range(6), repeat=2):
        text = f' "Queue {i} to {j}\\n& verify"' if labels and (i + 3*j) % 4 == 0 else ""
        lines.append(f"a{i}->b{j}{text}")
    return "\n".join(lines).encode()


def cubics(data):
    point = None
    for op, coords in re.findall(r"([A-Za-z])([^A-Za-z]*)", data):
        values = list(map(float, coords.replace(",", " ").split()))
        if op == "H":
            point = (values[0], point[1])
        elif op == "V":
            point = (point[0], values[0])
        elif op in ("M", "L", "Q", "C"):
            pairs = list(zip(values[::2], values[1::2]))
            if op == "C":
                assert len(pairs) == 3
                yield (point, *pairs)
            point = pairs[-1]
        else:
            raise AssertionError((op, data))


def point_on(values, t):
    """Evaluate a cubic by three successive rounds of linear interpolation."""
    a, b, c, d = values
    u = 1-t
    p, q, r = u*a+t*b, u*b+t*c, u*c+t*d
    return u*(u*p+t*q) + t*(u*q+t*r)


def intersection(a, b, depth):
    # A shared monotone depth curve means the same t has the same depth on
    # both arrows. Solve their transverse difference, without sampling chords.
    assert all(p[depth] == q[depth] for p, q in zip(a, b))
    difference = [p[1-depth]-q[1-depth] for p, q in zip(a, b)]
    if difference[0]*difference[-1] >= 0:
        return None
    lo, hi = 0., 1.
    for _ in range(52):
        mid = (lo+hi)/2
        if point_on(difference, mid)*difference[0] > 0:
            lo = mid
        else:
            hi = mid
    return tuple(point_on(axis, (lo+hi)/2) for axis in zip(*a))


def read_paths(svg, doc):
    """Assign curves to boundaries using the visible node rectangles."""
    depth = 1 if doc["direction"] in ("tb", "bt") else 0
    sign = -1 if doc["direction"] in ("bt", "rl") else 1
    names = [node["id"] for node in doc["nodes"]]
    boxes = {}
    for node in svg.findall(".//"+SVG+"g[@class='node']"):
        rect = node.find(SVG+"rect")
        pos = int(rect.get(("x", "y")[depth]))
        size = int(rect.get(("width", "height")[depth]))
        boxes[node.get("data-id")] = sorted((sign*pos, sign*(pos+size)))
    rows = [[boxes[names[v]] for v in row if v < len(names)] for row in doc["layers"]]
    low = [min(a for a, b in row) for row in rows]
    high = [max(b for a, b in row) for row in rows]
    assert all(a < b for a, b in zip(high, low[1:]))
    index = {(names[p[0]], names[p[-1]]): i for i, p in enumerate(doc["paths"])}
    segments = defaultdict(list)
    for path in svg.findall(".//"+SVG+"path[@class='edge']"):
        edge = index[path.get("data-from"), path.get("data-to")]
        for curve in cubics(path.get("d")):
            start, end = (sign*curve[k][depth] for k in (0, -1))
            r = bisect_right(low, start)-1
            assert 0 <= r < len(low)-1 and high[r] <= start < end <= low[r+1]
            segments[r, edge].append(curve)
    return depth, segments


class CrossingPoints(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base, self.side = Path(tmp.name)/"old.rank", Path(tmp.name)/"page.json"

    def cli(self, data, *args):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 0, (args, p.stderr[:500]))
        self.assertFalse(p.stderr)
        return p.stdout

    def verify(self, svg, doc):
        depth, segments = read_paths(svg, doc)
        page = doc["crossing_details"]["pairs"]
        points = doc["geometry"]["crossing_points"]
        self.assertIsInstance(points, list)
        self.assertEqual(len(points), len(page["items"]))
        self.assertEqual(len(points), max(0, min(page["limit"], doc["crossings_after"]-page["offset"])))
        hits = Counter()
        for item, reported in zip(page["items"], points):
            r = item["boundary"]
            a, b = (segments[r, index] for index in item["edges"])
            self.assertEqual(len(a), len(b))
            self.assertIn(len(a), (1, 2))
            found = []
            for k, (u, v) in enumerate(zip(a, b)):
                point = intersection(u, v, depth)
                if point is not None:
                    hits[len(a), k] += 1
                    found.append(point)
            self.assertEqual(len(found), 1, item)
            self.assertIsInstance(reported, list)
            self.assertEqual(len(reported), 2)
            for actual, expected in zip(reported, found[0]):
                self.assertIn(type(actual), (int, Decimal))
                self.assertEqual(actual*1000, int(actual*1000))
                self.assertAlmostEqual(float(actual), expected, delta=.00051, msg=(item, reported))
        return hits

    def draw(self, data, *args, limit=50000, offset=0):
        options = (*args, LIMIT, str(limit), OFFSET, str(offset))
        raw = self.cli(data, *options, GEO, "--report", self.side)
        report = self.side.read_bytes()
        self.assertEqual(report, self.cli(data, *options, GEO, "--output-format", "report"))
        doc = json.loads(report, parse_float=Decimal)
        root = ET.fromstring(raw)
        if "panels" not in doc:
            return self.verify(root, doc), doc
        panels = root.findall(".//"+SVG+"g[@class='revision-panel']")
        self.assertEqual(len(panels), 2)
        hits = Counter()
        for group, panel in zip(panels, doc["panels"]):
            self.assertEqual(group.get("data-view"), panel["view"])
            self.assertEqual(group.get("transform"), "translate({} {})".format(*panel["offset"]))
            self.assertNotEqual(panel["offset"], [0, 0])
            # Nested path coordinates are local, before the panel translation and fit.
            hits.update(self.verify(group.find(SVG+"svg"), panel["layout"]))
        return hits, doc

    def test_exact_points_and_caption_halves(self):
        for direction in DIRECTIONS:
            for captions in (False, True):
                with self.subTest(direction=direction, captions=captions):
                    hits, _ = self.draw(dense(captions), *ZERO, "--direction", direction,
                                        "--port-gap", "17", "--spacing", "compact")
                    self.assertEqual(sum(hits.values()), 225)
                    self.assertEqual(set(hits), {(2, 0), (2, 1)} if captions else {(1, 0)})

    def test_repeated_pair_and_slices(self):
        for direction in DIRECTIONS:
            opts = (*ZERO, "--direction", direction, "--fit", "851x443")
            _, full = self.draw(TWICE, *opts)
            points = full["geometry"]["crossing_points"]
            self.assertEqual(len(points), 4)
            self.assertEqual(len(set(map(tuple, points))), 4)
            for offset in (0, 1, 3, 4, 100):
                _, page = self.draw(TWICE, *opts, limit=2, offset=offset)
                self.assertEqual(page["geometry"]["crossing_points"], points[offset:offset+2])

    def test_paired_fit_and_empty_panel(self):
        self.base.write_bytes(TWICE)
        opts = ("--compare", self.base, "--compare-view", "both", "--fit", "1173x417",
                "--direction", "auto", "--wrap", "auto", "--spacing", "roomy", *ZERO)
        for offset in (2, 4):
            hits, pair = self.draw(dense(True), *opts, offset=offset, limit=47)
            self.assertEqual(sum(hits.values()), 47 + 4-offset)
            self.assertNotIn("geometry", pair)

    def test_missing_flags_and_empty_graph_page(self):
        data = dense(False)
        report = ("--output-format", "report")
        no_page = json.loads(self.cli(data, GEO, "--explain-crossings", *report))
        self.assertNotIn("crossing_points", no_page["geometry"])
        no_geometry = json.loads(self.cli(data, LIMIT, "1", *report))
        self.assertNotIn("geometry", no_geometry)
        self.assertNotIn("crossing_points", no_geometry["crossing_details"])
        hits, doc = self.draw(b"a->b->c", limit=3)
        self.assertFalse(hits)
        self.assertEqual(doc["geometry"]["crossing_points"], [])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
