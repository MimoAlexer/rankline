"""Read SVG crossing markers and compare them with a separate crossing-page export."""

from decimal import Decimal
from itertools import combinations, product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
MARK, PAGE, OFFSET = "--mark-crossings", "--crossing-pairs", "--crossing-offset"
ZERO = ("--passes", "0")
DENSE = "\n".join(f'{a}->{b} "Review {a} & {b}"' for a, b in product("abcd", "wxyz")).encode()
TWICE = b'''a->z "review"->a "retry"
z->z "again"
a->m->n->c
b->m "enter"
n->y "exit"
b->y "bypass"
z->c "shortcut"
'''


def sequence(doc):
    """Enumerate inversions in display order, including repeat crossings."""
    pos = {v: (r, i) for r, row in enumerate(doc["layers"]) for i, v in enumerate(row)}
    bands = [[] for _ in doc["layers"]]
    for index, path in enumerate(doc["paths"]):
        for a, b in zip(path, path[1:]):
            if pos[a][0] != pos[b][0]:
                bands[pos[a][0]].append((pos[a][1], pos[b][1], index))
    keys = []
    for r, band in enumerate(bands):
        for p, q in combinations(band, 2):
            (u, x, i), (v, y, j) = sorted((p, q))
            if u < v and x > y:
                keys.append((r, v, j, x, u, i))
    return [dict(boundary=r, edges=[i, j]) for r, _, j, _, _, i in sorted(keys)]


def drawing(elem):
    """Ignore the new overlay while comparing geometry, arrow paint and label text."""
    if elem.get("class") == "crossing-marks":
        return
    if elem.tag in {SVG+k for k in ("svg", "rect", "path", "text", "line", "circle", "polygon")}:
        yield elem.tag, elem.attrib, elem.text if elem.tag == SVG+"text" else ""
    if elem.get("transform"):
        yield elem.tag, elem.get("transform")
    for child in elem:
        yield from drawing(child)


class CrossingMarks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.side, self.base = Path(folder.name)/"marks.json", Path(folder.name)/"baseline.rank"

    def cli(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=12)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status:
            self.assertFalse(p.stdout)
        return p.stdout

    def panel(self, root, doc, limit, offset):
        page = doc["crossing_details"]["pairs"]
        points = doc["geometry"]["crossing_points"]
        ordered = sequence(doc)
        self.assertEqual(len(ordered), doc["crossings_after"])
        self.assertEqual(page["items"], ordered[offset:offset+limit])
        self.assertEqual(len(points), len(page["items"]))
        group, = root.findall(".//"+SVG+"g[@class='crossing-marks']")
        for attr, expected in [("limit", limit), ("offset", offset),
                               ("remaining", max(len(ordered)-offset-len(points), 0))]:
            self.assertEqual(group.get("data-"+attr), str(expected))
            self.assertEqual(page[attr], expected)
        self.assertFalse(group.get("transform"))
        marks = group.findall(SVG+"g[@class='crossing-mark']")
        self.assertEqual(marks, root.findall(".//"+SVG+"g[@class='crossing-mark']"))
        self.assertEqual(len(marks), len(points))
        ids = [n["id"] for n in doc["nodes"]]
        for i, (mark, item, point) in enumerate(zip(marks, page["items"], points)):
            self.assertEqual(mark.get("data-offset"), str(offset+i))
            self.assertEqual(mark.get("data-boundary"), str(item["boundary"]))
            self.assertEqual(mark.get("data-edges"), "%d %d" % tuple(item["edges"]))
            self.assertFalse(mark.get("transform"))
            title, = mark.findall(SVG+"title")
            self.assertFalse(list(title))
            for index in item["edges"]:
                path = doc["paths"][index]
                self.assertIn(ids[path[0]], title.text)
                self.assertIn(ids[path[-1]], title.text)
            circles = mark.findall(SVG+"circle")
            self.assertEqual(len(circles), 2)
            for circle in circles:
                self.assertFalse(circle.get("transform"))
                self.assertGreater(Decimal(circle.get("r")), 0)
                self.assertEqual([Decimal(circle.get(k)) for k in ("cx", "cy")], point)
        return marks

    def verify(self, data, limit, offset, *args):
        opts = (*args, OFFSET, str(offset))
        report = ("--geometry", "--report", self.side)
        plain = self.cli(data, *opts, PAGE, str(limit), *report)
        raw = self.side.read_bytes()
        doc = json.loads(raw, parse_float=Decimal)
        marked = self.cli(data, *opts, MARK, str(limit), *report)
        self.assertEqual(raw, self.side.read_bytes())
        self.assertEqual(marked, self.cli(data, MARK, str(limit), *opts))
        self.assertEqual(marked, self.cli(data, *opts, MARK, str(limit), "--report", self.side))
        light = json.loads(self.side.read_bytes())
        self.assertEqual(marked, self.cli(b"\n".join(reversed(data.splitlines())), *opts,
                                         "--explain-crossings", MARK, str(limit)))
        if not offset:
            self.assertEqual(marked, self.cli(data, *args, MARK, str(limit)))
        root, baseline = ET.fromstring(marked), ET.fromstring(plain)
        self.assertFalse(any(el.tag.split("}")[-1] == "script" for el in root.iter()))
        self.assertFalse(baseline.findall(".//"+SVG+"g[@class='crossing-marks']"))
        self.assertEqual(list(drawing(root)), list(drawing(baseline)))
        if "panels" not in doc:
            self.assertNotIn("geometry", light)
            return [self.panel(root, doc, limit, offset)]
        groups = root.findall(".//"+SVG+"g[@class='revision-panel']")
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(root.findall(".//"+SVG+"g[@class='crossing-marks']")), 2)
        panels = []
        for i, (group, panel) in enumerate(zip(groups, doc["panels"])):
            self.assertNotIn("geometry", light["panels"][i]["layout"])
            self.assertEqual(group.get("data-view"), panel["view"])
            self.assertEqual(group.get("transform"), "translate({} {})".format(*panel["offset"]))
            nested = group.find(SVG+"svg")
            panels.append(self.panel(nested, panel["layout"], limit, offset))
        return panels

    def test_order_and_direction(self):
        for direction, theme in [("tb", "light"), ("bt", "mono"), ("lr", "dark"), ("rl", "mono")]:
            args = ("--direction", direction, "--theme", theme, "--transparent", "--fit", "911x463")
            marks, = self.verify(DENSE, 9, 7, *ZERO, *args, "--before", "d", "a", "--before", "z", "x")
            self.assertEqual(len(marks), 9)

    def test_repeat_crossing_and_end_pages(self):
        for start, count in [(0, 4), (3, 1), (4, 0), (2**64-1, 0)]:
            marks, = self.verify(TWICE, 50000, start, *ZERO, "--direction", "rl")
            self.assertEqual(len(marks), count)
        self.assertEqual(self.verify(b"a->b->c", 1, 0), [[]])

    def test_escaped_tooltip(self):
        ids = ["alpha <script>probe()</script>", "beta & λ", "x < y", "z #1"]
        a, b, x, z = [json.dumps(v, ensure_ascii=False) for v in ids]
        graph = f'node {a} "Review <tag>"\n{a}->{z}\n{b}->{x}'.encode()
        [mark], = self.verify(graph, 1, 0, *ZERO)
        tooltip = mark.findtext(SVG+"title")
        for text in ids + ["Review <tag>"]:
            self.assertIn(text, tooltip)

    def test_paired_pages(self):
        self.base.write_bytes(TWICE)
        opts = (*ZERO, "--compare", self.base, "--compare-view", "both", "--fit", "893x541",
                "--direction", "auto", "--wrap", "auto", "--spacing", "compact")
        for offset in (2, 4):
            pages = self.verify(DENSE, 5, offset, *opts)
            self.assertEqual(list(map(len, pages)), [4-offset, 5])

    def test_usage(self):
        for args in [(MARK,), (MARK, "2", MARK, "3"), (MARK, "2", "--check"),
                     (MARK, "2", "--check", "--report", self.side),
                     (MARK, "2", PAGE, "3", "--report", self.side),
                     (PAGE, "3", MARK, "2", "--report", self.side),
                     (MARK, "1", OFFSET, str(2**64)), (MARK, "1", OFFSET, "-1")]:
            self.cli(TWICE, *args, status=2)
        for value in ("", "0", "-1", "50001", "1.5", "all"):
            self.cli(TWICE, MARK, value, status=2)
        for fmt in ("report", "json", "dot", "csv", "order"):
            extra = () if fmt == "report" else ("--report", self.side)
            self.cli(TWICE, MARK, "1", "--output-format", fmt, *extra, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
