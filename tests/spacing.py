"""Measure spacing in rendered SVG and cross-check the logical geometry reports."""

from collections import defaultdict
from fractions import Fraction
from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
FLAG = "--spacing"
PRESETS = {"compact": (30, 20, 36), "normal": (44, 26, 62), "roomy": (68, 40, 96)}
DIRECTIONS = ("tb", "bt", "lr", "rl")
ROW = b"a->b->a\nc->d->c\nnode e\nnode f"
CHAIN = b'a->b->c "Review\\nnow"'
MIXED = b'''node a "Coordinate"
s->a "Run"
s->b
s->u
s->x "Direct"
p->a
p->b
p->c
a->b "Retry"
b->c
c->a "Cycle"
a->a "Loop"
b->b
a->x
b->x
c->y
u->x
u->y
v->v
p->t "Bypass"
x->t "Ship"
y->t
'''


def size(doc):
    return doc["canvas"]["width"], doc["canvas"]["height"]


def intersects(a, b):
    return all(max(a[i], b[i]) < min(a[i] + a[i+2], b[i] + b[i+2]) for i in (0, 1))


def edges(box, axis, reverse=False):
    start, end = box[axis], box[axis] + box[axis+2]
    return (-end, -start) if reverse else (start, end)


def rect(element):
    return [int(element.get(attr)) for attr in ("x", "y", "width", "height")]


class Spacing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.side = Path(folder.name)/"layout.json"
        self.base = Path(folder.name)/"before.rank"

    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=12)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr.strip())
        return p.stdout

    def draw(self, graph, *opts):
        raw = self.call(graph, *opts, "--geometry", "--report", self.side)
        return raw, self.side.read_bytes()

    def inspect(self, svg, doc, mode, port_gap=12, exact=False):
        self.assertEqual(doc.get("spacing", "normal"), mode)
        self.assertEqual("spacing" in doc, mode != "normal")
        outer, inner, band = PRESETS[mode]
        depth = 1 if doc["direction"] in ("tb", "bt") else 0
        across = 1-depth
        ids = [n["id"] for n in doc["nodes"]]
        boxes = [n["bounds"] for n in doc["nodes"]]
        owner = {v: i for i, group in enumerate(doc["components"]) for v in group}
        paths = doc["paths"]
        pairs = [(ids[p[0]], ids[p[-1]]) for p in paths]
        labels = {k: t["bounds"] for k, t in zip(pairs, doc["edge_labels"]) if t}
        geom = doc["geometry"]
        nodes, captions, curves = {}, {}, {}
        for elem in svg.iter():
            kind = elem.get("class")
            key = elem.get("data-from"), elem.get("data-to")
            if kind == "node":
                nodes[elem.get("data-id")] = rect(elem.find(SVG+"rect"))
            if kind == "edge-label":
                captions[key] = rect(elem.find(SVG+"rect"))
            if kind == "edge":
                curves[key] = elem.get("d")
        self.assertEqual(nodes, dict(zip(ids, boxes)))
        self.assertEqual(captions, labels)
        self.assertEqual(curves, {k: e["d"] for k, e in zip(pairs, geom["edges"])})
        for a, b in combinations(boxes + list(labels.values()), 2):
            self.assertFalse(intersects(a, b), (a, b))
        panels = {p["component"]: p["bounds"] for p in geom["panels"]}
        for a, b in combinations(panels.values(), 2):
            self.assertFalse(intersects(a, b))
        for index, panel in panels.items():
            for i, box in enumerate(boxes):
                self.assertEqual(intersects(panel, box), index == owner[i])
        reverse = doc["direction"] in ("bt", "rl")
        intervals = []
        for row in doc["layers"]:
            limits = []
            for v in row:
                if v not in owner:
                    continue
                lo, hi = edges(boxes[v], depth, reverse)
                panel = panels.get(owner[v])
                limits.append(edges(panel, depth, reverse) if panel else (lo-12, hi+12))
            intervals.append((min(lo for lo, hi in limits), max(hi for lo, hi in limits)))
            for a, b in zip(row, row[1:]):
                if a in owner and b in owner:
                    gap = edges(boxes[b], across)[0] - edges(boxes[a], across)[1]
                    minimum = inner if owner[a] == owner[b] else outer
                    (self.assertEqual if exact else self.assertGreaterEqual)(gap, minimum)
        for left, right in zip(intervals, intervals[1:]):
            self.assertGreaterEqual(right[0]-left[1], band)
        contacts = defaultdict(list)
        signature = []
        for path, edge in zip(paths, geom["edges"]):
            for v, point in [(path[0], edge["from_port"]), (path[-1], edge["to_port"])]:
                box = boxes[v]
                side = edges(box, depth).index(point[depth])
                offset = point[across] - box[across]
                self.assertGreaterEqual(min(offset, box[across+2]-offset), 8)
                contacts[v, side].append(offset)
                signature.append((v, side, offset))
        for values in contacts.values():
            values.sort()
            self.assertTrue(all(b-a >= port_gap for a, b in zip(values, values[1:])))
        return signature

    def test_exact_row_and_label_gaps(self):
        for mode, direction in product(PRESETS, DIRECTIONS):
            with self.subTest(mode=mode, direction=direction):
                options = (FLAG, mode, "--direction", direction)
                for data in (ROW, CHAIN):
                    svg, raw = self.draw(data, *options)
                    doc = json.loads(raw)
                    self.assertEqual(doc["direction"], direction)
                    self.inspect(ET.fromstring(svg), doc, mode, exact=True)
                depth = 1 if direction in ("tb", "bt") else 0
                reverse = direction in ("bt", "rl")
                a, b, c = [edges(v["bounds"], depth, reverse) for v in doc["nodes"]]
                tag = edges(doc["edge_labels"][1]["bounds"], depth, reverse)
                band = PRESETS[mode][2]
                self.assertEqual(b[0]-a[1], 12 + band + 12)
                self.assertEqual(c[0]-b[1], 12 + band + 20 + (tag[1]-tag[0]) + 12)
                self.assertEqual(tag[0]-b[1], c[0]-tag[1])

    def test_mixed_cycles_stable_ports_and_default(self):
        lines = MIXED.splitlines()
        random.Random(148).shuffle(lines)
        for direction in DIRECTIONS:
            args = ("--direction", direction, "--port-gap", "23", "--explain-crossings")
            default = self.draw(MIXED, *args)
            reference = None
            for mode in PRESETS:
                with self.subTest(direction=direction, mode=mode):
                    raw = self.draw(MIXED, FLAG, mode, *args)
                    self.assertEqual(raw, self.draw(b"\n".join(lines), *args, FLAG, mode))
                    if mode == "normal":
                        self.assertEqual(raw, default)
                    doc = json.loads(raw[1])
                    ports = self.inspect(ET.fromstring(raw[0]), doc, mode, port_gap=23)
                    stable = [doc[k] for k in ("components", "paths", "layers", "crossings_before",
                                               "crossings_after", "crossing_details", "optimal")]
                    stable.extend([[(n["id"], n["label"], n["bounds"][2:]) for n in doc["nodes"]],
                                   [t and t["text"] for t in doc["edge_labels"]], ports])
                    if reference is None:
                        reference = stable
                    self.assertEqual(stable, reference)

    def test_auto_and_paired_fit(self):
        w, h = 1091, 479
        self.base.write_bytes(CHAIN)

        def scale(width, height):
            return min(Fraction(w, width), Fraction(h, height))

        for mode in PRESETS:
            args = (FLAG, mode, "--geometry", "--output-format", "report")
            fit = ("--direction", "auto", "--fit", f"{w}x{h}")
            panels = []
            for data in (CHAIN, MIXED):
                options = [json.loads(self.call(data, *args, "--direction", d)) for d in ("tb", "lr")]
                panels.append(options)
                expected = max(options, key=lambda item: scale(*size(item)))
                fitted = json.loads(self.call(data, *args, *fit))
                factor = scale(*size(expected))
                self.assertEqual(fitted.pop("viewport"), dict(width=w, height=h,
                                 scale=[factor.numerator, factor.denominator]))
                self.assertEqual(fitted, expected)
            pair = json.loads(self.call(MIXED, *args, *fit, "--compare", self.base,
                                        "--compare-view", "both"))
            self.assertNotIn("spacing", pair)
            for panel, options in zip(pair["panels"], panels):
                self.assertIn(panel["layout"], options)
                self.assertEqual(panel["layout"].get("spacing", "normal"), mode)
            scores = []
            for old, new in product(*panels):
                a, b = size(old)
                c, d = size(new)
                scores.extend([scale(a+24+c, 52+48+max(b, d)), scale(max(a, c), 52+96+24+b+d)])
            self.assertEqual(Fraction(*pair["viewport"]["scale"]), max(scores))
            self.assertEqual(scale(*size(pair)), max(scores))

    def test_exports_and_check(self):
        for mode in PRESETS:
            for fmt in ("json", "dot"):
                args = ("--output-format", fmt)
                self.assertEqual(self.call(MIXED, *args, FLAG, mode), self.call(MIXED, *args))
            self.assertFalse(self.call(CHAIN, "--check", FLAG, mode))

    def test_errors(self):
        for values in [(), ("",), ("tight",), ("Normal",), ("normal", FLAG, "compact")]:
            self.call(CHAIN, FLAG, *values, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
