"""Reconstruct bridge holes from SVG cubics and verify their exact clipped union."""

from collections import defaultdict
from decimal import Decimal
from itertools import combinations, product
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
BRIDGE, PAIRS, OFFSET = "--bridges", "--crossing-pairs", "--crossing-offset"
TRIPLE = b"a->z\nb->y\nc->x"
SHARED = b"s->a->t\ns->b->t\ns->c->t"
DENSE = "\n".join(f"{a}->{b}" + (' "Verify\\nnow"' if (ord(a)+ord(b)) % 4 == 0 else "")
                  for a, b in product("abcde", "vwxyz")).encode()
BYPASS = b'''a->z "check"->a
z->z
a->m->n->c
b->m "enter"
n->y "exit"
b->y "long"
z->c "shortcut"
'''
NUMBER = r"(-?\d+(?:\.\d+)?)"
RECT = re.compile(rf"\s*M\s*{NUMBER}[\s,]+{NUMBER}\s*H\s*{NUMBER}\s*V\s*{NUMBER}\s*H\s*{NUMBER}\s*Z")


def rectangles(d):
    while d.strip():
        m = RECT.match(d)
        assert m, d[:120]
        x, y, right, bottom, left = map(Decimal, m.groups())
        assert left == x < right and y < bottom
        yield x, y, right, bottom
        d = d[m.end():]


def cutout(d, point, axis):
    """Clip the 12×12 gap to the depth range of its own cubic."""
    current = [None, None]
    for op, coords in re.findall(r"([A-Za-z])([^A-Za-z]*)", d):
        values = list(map(Decimal, coords.replace(",", " ").split()))
        if op in ("H", "V"):
            current[int(op == "V")] = values[0]
            continue
        end = values[-2:]
        if op == "C":
            lo, hi = sorted((current[axis], end[axis]))
            if lo <= point[axis] <= hi:
                low, high = [v-6 for v in point], [v+6 for v in point]
                low[axis], high[axis] = max(low[axis], lo), min(high[axis], hi)
                return (*low, *high)
        current = end
    raise AssertionError((point, d))


def intervals(rects, left, right):
    """Union of vertical spans within an open strip with no corners inside."""
    active = sorted((y, b) for x, y, r, b in rects if x < right and r > left)
    merged = []
    for y, b in active:
        if merged and y <= merged[-1][1]:
            y, old = merged.pop()
            b = max(b, old)
        merged.append((y, b))
    return merged


def artwork(element):
    # A clip changes visibility only. Verify the underlying objects, including
    # inherited strokes, and reject any new painted background or overlay.
    if element.tag == SVG+"clipPath":
        return
    if element.tag not in (SVG+"defs", SVG+"title", SVG+"desc"):
        attrs = {k: v for k, v in element.items() if k not in ("clip-path", "data-crossings")}
        yield element.tag, attrs, element.text if element.tag == SVG+"text" else ""
    for child in element:
        yield from artwork(child)


class Bridges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.side, self.base = Path(tmp.name)/"bridge.json", Path(tmp.name)/"old.rank"

    def cli(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status:
            self.assertFalse(p.stdout)
        return p.stdout

    def panel(self, svg, doc, prefix=""):
        ids = [node["id"] for node in doc["nodes"]]
        edges = {(p.get("data-from"), p.get("data-to")): p
                 for p in svg.findall(".//"+SVG+"path[@class='edge']")}
        paths = [edges[ids[p[0]], ids[p[-1]]] for p in doc["paths"]]
        axis = int(doc["direction"] in ("tb", "bt"))

        def priority(i):
            p = paths[i]
            return (not p.get("stroke-dasharray"), p.get("data-required") == "true",
                    p.get("data-highlight") == "true", i)

        page = doc["crossing_details"]["pairs"]
        points = doc["geometry"]["crossing_points"]
        self.assertEqual(len(page["items"]), len(points))
        wanted = defaultdict(list)
        for item, point in zip(page["items"], points):
            under = min(item["edges"], key=priority)
            wanted[under].append(cutout(paths[under].get("d"), point, axis))

        clips = {node.attrib["id"]: node for node in svg.iter(SVG+"clipPath")}
        affected = {i for i, node in enumerate(paths) if node.get("clip-path")}
        self.assertEqual(affected, set(wanted))
        for i in sorted(affected):
            ref = paths[i].attrib["clip-path"]
            self.assertRegex(ref, r"^url\(#[^() ]+\)$")
            key = ref[5:-1]
            self.assertTrue(key.startswith(prefix))
            clip = clips.pop(key)
            self.assertEqual(clip.get("clipPathUnits"), "userSpaceOnUse")
            self.assertNotIn("transform", clip.attrib)
            shape, = list(clip)
            self.assertEqual(shape.tag, SVG+"path")
            self.assertEqual(shape.get("clip-rule"), "evenodd")
            self.assertNotIn("transform", shape.attrib)
            outer, *holes = rectangles(shape.get("d"))
            self.assertEqual(outer, (0, 0, doc["canvas"]["width"], doc["canvas"]["height"]))
            for a, b in combinations(holes, 2):
                self.assertTrue(any(a[k+2] <= b[k] or b[k+2] <= a[k] for k in (0, 1)), (a, b))
            xs = sorted({v for box in holes + wanted[i] for v in (box[0], box[2])})
            for lo, hi in zip(xs, xs[1:]):
                self.assertEqual(intervals(holes, lo, hi), intervals(wanted[i], lo, hi), (i, lo, hi))
            for port in ("from_port", "to_port"):
                x, y = doc["geometry"]["edges"][i][port]
                self.assertFalse(any(a <= x <= c and b <= y <= d for a, b, c, d in holes))
        self.assertFalse(clips)
        return affected, points

    def verify(self, graph, limit, offset, *opts):
        common = ("--passes", "0", *opts)
        baseline = self.cli(graph, *common)
        args = (*common, OFFSET, str(offset))
        side = ("--geometry", "--report", self.side)
        self.cli(graph, *args, PAIRS, str(limit), *side)
        expected = self.side.read_bytes()
        raw = self.cli(graph, BRIDGE, str(limit), *args, *side)
        self.assertEqual(expected, self.side.read_bytes())
        self.assertEqual(raw, self.cli(graph, *args, BRIDGE, str(limit)))
        if not offset:
            self.assertEqual(raw, self.cli(graph, *common, BRIDGE, str(limit)))
        doc = json.loads(expected, parse_float=Decimal)
        root = ET.fromstring(raw)
        self.assertEqual(list(artwork(root)), list(artwork(ET.fromstring(baseline))))
        ids = [tag.get("id") for tag in root.iter() if tag.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(any(tag.tag.split("}")[-1] == "script" for tag in root.iter()))
        for key in re.findall(rb"url\(#([^\)]+)\)", raw):
            self.assertIn(key.decode(), ids)
        if "panels" not in doc:
            result = [self.panel(root, doc)]
        else:
            groups = root.findall(".//"+SVG+"g[@class='revision-panel']")
            self.assertEqual(len(groups), 2)
            result = [self.panel(group.find(SVG+"svg"), panel["layout"], panel["view"]+"-")
                      for group, panel in zip(groups, doc["panels"])]
        if not any(points for _, points in result):
            self.assertEqual(raw, baseline)
        return result

    def test_coincident_points_and_priority(self):
        for opts, clipped in [((), {0, 1}), (("--focus", "a", "--highlight"), {1, 2}),
                              (("--route", "a", "z", "--highlight", "--explain-route"), {1, 2})]:
            (affected, points), = self.verify(TRIPLE, 50000, 0, "--transparent", *opts)
            self.assertEqual(affected, clipped)
            self.assertEqual(len(points), 3)
            self.assertEqual(len(set(map(tuple, points))), 1)

    def test_directions_and_split_curves(self):
        for direction in ("tb", "bt", "lr", "rl"):
            opts = ("--direction", direction, "--spacing", "compact", "--port-gap", "21")
            self.verify(DENSE, 100, 0, *opts, "--fit", "981x455", "--transparent")
            self.verify(DENSE, 17, 29, *opts, "--theme", "mono", "--explain-crossings")
            self.verify(BYPASS, 2, 1, *opts, "--theme", "dark")

    def test_shared_endpoints_and_exhausted_pages(self):
        self.verify(SHARED, 3, 0)
        self.verify(TRIPLE, 3, 2**64-1)
        self.verify(b'"a <script>bad()</script>"->z\n"b & c"->y', 1, 0)

    def test_paired_dashed_priority(self):
        self.base.write_bytes(b'a->y\nb->x "Old"')
        opts = ("--compare", self.base, "--compare-view", "both", "--direction", "auto",
                "--fit", "819x477", "--transparent")
        panels = self.verify(b'a->y\nb->x "New"', 1, 0, *opts)
        self.assertEqual([under for under, _ in panels], [{1}, {1}])
        self.verify(DENSE, 9, 2, *opts)

    def test_invalid_flags(self):
        for opts in [(BRIDGE,), (BRIDGE, "2", BRIDGE, "3"), (BRIDGE, "1", "--check"),
                     (BRIDGE, "2", "--mark-crossings", "1"), ("--mark-crossings", "1", BRIDGE, "2"),
                     (BRIDGE, "1", PAIRS, "2", "--report", self.side),
                     (PAIRS, "1", BRIDGE, "2", "--report", self.side),
                     (BRIDGE, "1", OFFSET, str(2**64)), (BRIDGE, "1", OFFSET, "-1")]:
            self.cli(TRIPLE, *opts, status=2)
        for bad in ("", "-1", "0", "50001", "1.5", "all"):
            self.cli(TRIPLE, BRIDGE, bad, status=2)
        for fmt in ("report", "json", "dot", "csv", "order"):
            self.cli(TRIPLE, BRIDGE, "1", "--output-format", fmt, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
