"""Check the visible SVG geometry, including how edges traverse intermediate ranks."""

from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "rankline"
NS = "{http://www.w3.org/2000/svg}"


def rectangle(rect):
    x, y, w, h = (int(rect.get(attr)) for attr in ("x", "y", "width", "height"))
    return x, y, x + w, y + h


def sample(data):
    """Evaluate the actual SVG commands at regularly spaced parameters."""
    operands = iter(re.findall(r"[A-Z]|-?\d+", data))
    x = y = 0
    for command in operands:
        points = [(x, y)]
        if command == "M":
            x, y = int(next(operands)), int(next(operands))
            yield x, y
            continue
        if command == "V":
            points.append((x, int(next(operands))))
        elif command == "H":
            points.append((int(next(operands)), y))
        elif command in ("Q", "C"):
            for _ in range(2 if command == "Q" else 3):
                points.append((int(next(operands)), int(next(operands))))
        else:
            raise AssertionError(f"unrecognized drawing command {command}")
        for i in range(1, 21):
            t = i / 20
            q = points
            while len(q) > 1:
                q = [((1-t)*x1+t*x2, (1-t)*y1+t*y2)
                     for (x1, y1), (x2, y2) in zip(q, q[1:])]
            yield q[0]
        x, y = points[-1]


class Drawing(unittest.TestCase):
    def draw(self, data, *args):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "graph.json"
            svg = subprocess.check_output([BINARY, "--report", report, *args],
                                          input=data, timeout=10)
            return ET.fromstring(svg), json.loads(report.read_bytes())

    def check_geometry(self, root):
        width, height = int(root.get("width")), int(root.get("height"))
        self.assertEqual(root.get("viewBox"), f"0 0 {width} {height}")
        for rect in root.iter(NS + "rect"):
            if rect.get("x") is not None:
                l, t, r, b = rectangle(rect)
                self.assertTrue(0 < l < r < width and 0 < t < b < height)
        boxes = {g.get("data-id"): rectangle(g.find(NS + "rect"))
                 for g in root.iter(NS + "g") if g.get("class") == "node"}
        for (l, t, r, b), (x, y, w, h) in combinations(boxes.values(), 2):
            self.assertTrue(r < x or w < l or b < y or h < t)
        for edge in root.iter(NS + "path"):
            if edge.get("class") != "edge":
                continue
            source, dest = edge.get("data-from"), edge.get("data-to")
            path = list(sample(edge.get("d")))
            sx, sy = path[0]
            tx, ty = path[-1]
            l, t, r, b = boxes[source]
            self.assertTrue(l < sx < r and sy in (t, b))
            l, t, r, b = boxes[dest]
            self.assertTrue(l < tx < r and ty in (t - 2, b + 2))
            self.assertIsNotNone(edge.get("marker-end"))
            for x, y in path:
                self.assertTrue(0 < x < width and 0 < y < height)
                for node, (l, t, r, b) in boxes.items():
                    if l < x < r and t < y < b:
                        self.fail(f"{source} to {dest} intersects {node} at {x}, {y}")

    def test_examples(self):
        for name, before, after in [("release", 6, 0), ("braid", 10, 0),
                                    ("feedback", 1, 0), ("biclique", 3, 3), ("order", 2, 0),
                                    ("decisions", 0, 0)]:
            with self.subTest(name=name):
                data = (ROOT / "examples" / f"{name}.rank").read_bytes()
                svg, report = self.draw(data)
                self.assertEqual(report["crossings_before"], before)
                self.assertEqual(report["crossings_after"], after)
                self.assertIs(report["optimal"], True)
                self.check_geometry(svg)
                self.check_geometry(self.draw(data, "--passes", "0")[0])

    def test_nested_cycles_and_bypasses(self):
        graph = b"""a->b->c->a
a->c->b->a
b->b
c->d->e->f->g->h
a->h
b->g
a->g
i->d
h->h
node j
"""
        svg, report = self.draw(graph)
        self.assertEqual(len([r for r in svg.iter(NS + "rect") if r.get("class") == "cycle"]), 2)
        self.assertEqual(max(map(len, report["paths"])), 6)
        self.check_geometry(svg)

    def test_wrapped_text_and_wide_heading(self):
        label = "x" * 34 + "ź" + "\n" + "y\tz"
        graph = f'title "{"W" * 52}"\nnode term {json.dumps(label, ensure_ascii=False)}\n'
        svg, report = self.draw(graph.encode())
        self.assertGreaterEqual(int(svg.get("width")), 52 * 27 + 64)
        node = next(g for g in svg.iter(NS + "g") if g.get("class") == "node")
        self.assertEqual(node.findtext(NS + "title"), label)
        self.assertEqual(report["nodes"][0]["label"], label)
        self.assertEqual([line.text for line in node.findall(NS + "text")],
                         ["x" * 34, "ź", "y    z"])
        self.check_geometry(svg)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()

