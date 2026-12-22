"""Check screen-space layout in every direction. Run with python3 tests/directions.py ./rankline."""

from fractions import Fraction
from itertools import combinations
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
TITLE = "Build & release <v2>"
LABELS = {"a": "Review\nΔ tests", "b": "Stage", "c": "Pack <bin>",
          "d": "Ship", "s": "Scan & collect", "t": "Aux"}
RANK = {"s": 0, "t": 0, "a": 1, "b": 1, "c": 2, "d": 3}
EDGES = "sb ta ab ba bb ac cd sd sc".split()
MIXED = "\n".join([f'title "{TITLE}"'] +
                  [f"node {key} {json.dumps(label, ensure_ascii=False)}"
                   for key, label in LABELS.items()] +
                  [f"{u} -> {v}" for u, v in EDGES])


def endpoints(data):
    """Read absolute path endpoints, including horizontal and vertical runs."""
    points = []
    for op, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", data):
        values = list(map(float, args.replace(",", " ").split()))
        if op == "H":
            points.append((values[-1], points[-1][1]))
        elif op == "V":
            points.append((points[-1][0], values[-1]))
        elif op in "MLQC":
            points.append(tuple(values[-2:]))
        else:
            raise AssertionError(f"Unexpected path command {op}")
    return points[0], points[-1]


def shape(result):
    svg = ET.fromstring(result[0])
    x, y = 3 * int(svg.get("width")), 4 * int(svg.get("height"))
    return Fraction(max(x, y), min(x, y))


class Directions(unittest.TestCase):
    def draw(self, source, direction=None):
        flags = ["--direction", direction] if direction else []
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "layout.json"
            svg = subprocess.check_output([BINARY, *flags, "--report", report],
                                          input=source.encode(), timeout=10)
            return svg, json.loads(report.read_bytes())

    def check_screen(self, svg, report, direction):
        root = ET.fromstring(svg)
        width, height = int(root.get("width")), int(root.get("height"))
        self.assertEqual(report["direction"], direction)
        self.assertEqual(report["canvas"], {"width": width, "height": height})
        self.assertEqual(root.get("viewBox"), f"0 0 {width} {height}")
        self.assertFalse(any("transform" in el.attrib for el in root.iter()))
        self.assertEqual(root.findtext(SVG + "title"), TITLE)
        self.assertIn(TITLE, [el.text for el in root.iter(SVG + "text")])
        self.assertEqual({n["id"]: n["label"] for n in report["nodes"]}, LABELS)

        # Project onto the direction of flow and its perpendicular. The rank
        # intervals should increase even when screen coordinates decrease.
        axis = 1 if direction in ("tb", "bt") else 0
        sign = 1 if direction in ("tb", "lr") else -1
        bounds = {n["id"]: n["bounds"] for n in report["nodes"]}
        boxes = {}
        for g in root.iter(SVG + "g"):
            if g.get("class") != "node":
                continue
            key = g.attrib["data-id"]
            rect = g.find(SVG + "rect")
            x, y, w, h = [int(rect.get(k)) for k in ("x", "y", "width", "height")]
            self.assertEqual(bounds[key], [x, y, w, h])
            self.assertTrue(0 < x < x+w < width and 0 < y < y+h < height)
            lines = g.findall(SVG + "text")
            self.assertEqual([t.text for t in lines], LABELS[key].splitlines())
            baseline = y
            for text in lines:
                self.assertTrue(x < float(text.get("x")) < x + w)
                self.assertTrue(baseline < float(text.get("y")) < y + h)
                baseline = float(text.get("y"))
            intervals = ((x, x + w), (y, y + h))
            lo, hi = sorted(sign * v for v in intervals[axis])
            boxes[key] = (lo, hi, *intervals[1-axis])
        self.assertEqual(set(boxes), set(RANK))
        for u, v in combinations(sorted(boxes, key=RANK.get), 2):
            a, b = boxes[u], boxes[v]
            if RANK[u] != RANK[v]:
                self.assertLess(a[1], b[0], (u, v))
            else:
                self.assertTrue(a[2] > b[3] or b[2] > a[3], (u, v))

        edges = [p for p in root.iter(SVG + "path") if p.get("class") == "edge"]
        self.assertCountEqual([p.get("data-from") + p.get("data-to") for p in edges], EDGES)
        for edge in edges:
            u, v = edge.get("data-from"), edge.get("data-to")
            start, end = endpoints(edge.attrib["d"])
            for key, point in ((u, start), (v, end)):
                lo, hi, left, right = boxes[key]
                self.assertTrue(left < point[1-axis] < right, (u, v, point))
                self.assertLessEqual(min(abs(sign * point[axis] - t) for t in (lo, hi)), 2)
            if RANK[u] != RANK[v]:
                self.assertEqual(sign * start[axis], boxes[u][1])
                self.assertTrue(0 <= boxes[v][0] - sign * end[axis] <= 2)

    def test_screen_coordinates(self):
        default = self.draw(MIXED)
        for direction in ("tb", "bt", "lr", "rl"):
            with self.subTest(direction=direction):
                svg, report = self.draw(MIXED, direction)
                if direction == "tb":
                    self.assertEqual((svg, report), default)
                for field in ("layers", "paths", "components", "crossings_before",
                              "crossings_after", "optimal"):
                    self.assertEqual(report[field], default[1][field])
                self.check_screen(svg, report, direction)

    def test_auto(self):
        chosen = set()
        chain = " -> ".join(f"n{i}" for i in range(12))
        fan = "\n".join(f"src -> n{i}" for i in range(16))
        tie = 'node a "One\\nTwo"\nnode b "Red\\nBlue"\na -> c\nb -> c'
        for source in (MIXED, chain, fan, tie):
            with self.subTest(source=source):
                tb, lr = self.draw(source, "tb"), self.draw(source, "lr")
                if source == tie:
                    self.assertEqual(shape(tb), shape(lr))
                best = tb if shape(tb) <= shape(lr) else lr
                self.assertEqual(self.draw(source, "auto"), best)
                chosen.add(best[1]["direction"])
        self.assertEqual(chosen, {"tb", "lr"})

    def test_bad_flags(self):
        for values in ([], [""], ["diagonal"], ["tb", "--direction", "lr"]):
            with self.subTest(values=values):
                p = subprocess.run([BINARY, "--direction", *values], input=b"a -> b\n",
                                   capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertIn(b"direction", p.stderr.lower())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
