"""Compare paired revision SVGs with both independently laid-out graphs."""

from fractions import Fraction
from collections import Counter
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
OUT, VIEW = "--output-format", "--compare-view"
BASE = '''title "Original <build> & Ω"
direction lr
node a "Inspect"
node b "Staging"
node gone "Old step <script>"
s -> a "Queue" -> b -> c -> b "Return"
b -> b "Retry"
s -> gone "Manual" -> t
s -> c
b -> t
a -> t "Skip"
s -> t "Emergency"
'''.encode()
CURRENT = '''title "Revised build"
direction bt
node a "Check & verify"
node b "Staging"
node fresh "New step"
s -> a "Dispatch" -> b -> c -> b "Return"
b -> b "Retry"
s -> fresh "Automatic" -> t
s -> c
b -> t
a -> t "Skip"
s -> t "Emergency"
'''.encode()


def elements(root, kind):
    return [e for e in root.iter() if e.get("class") == kind]


def objects(root, kind):
    return {(e.get("data-id") if kind == "node" else (e.get("data-from"), e.get("data-to"))): e
            for e in elements(root, kind)}


def rect(group):
    box = group.find(SVG + "rect")
    return [int(box.get(key)) for key in ("x", "y", "width", "height")]


def paint(element):
    shape = element if element.tag == SVG + "path" else element.find(SVG + "rect")
    return (element.get("data-change"), element.get("data-crossings"),
            *(shape.get(k) for k in ("stroke", "stroke-width", "stroke-dasharray", "fill")))


class PairSVG(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.old, self.new, self.side, self.svg = (Path(folder.name) / name for name in
                                                  ("old", "new", "pair.json", "pair.svg"))
        self.old.write_bytes(BASE)
        self.new.write_bytes(CURRENT)

    def call(self, *opts):
        p = subprocess.run([BINARY, *opts], input=b"", capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 0, (opts, p.stderr[:400]))
        self.assertFalse(p.stderr)
        return p.stdout

    def references(self, root):
        ids = [e.get("id") for e in root.iter() if "id" in e.attrib]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertTrue(all(e.tag.startswith(SVG) for e in root.iter()))
        self.assertFalse(list(root.iter(SVG + "script")))
        for e in root.iter():
            for attr in ("aria-labelledby", "aria-describedby"):
                for token in e.get(attr, "").split():
                    self.assertIn(token, ids)
        targets = root.attrib["aria-labelledby"].split()
        self.assertEqual(targets, [root.find(SVG + tag).get("id") for tag in ("title", "desc")])

    def viewport(self, root, doc, fit):
        w, h = doc["canvas"]["width"], doc["canvas"]["height"]
        width, height = fit or (w, h)
        self.assertEqual((int(root.get("width")), int(root.get("height"))), (width, height))
        self.assertEqual(root.get("viewBox"), f"0 0 {width} {height}")
        if fit:
            scale = min(Fraction(width, w), Fraction(height, h))
            self.assertEqual(doc["viewport"], dict(width=width, height=height,
                             scale=[scale.numerator, scale.denominator]))
            inner, = root.findall(SVG + "svg")
            self.assertEqual(inner.get("viewBox"), f"0 0 {w} {h}")
            self.assertEqual(inner.get("preserveAspectRatio"), "xMidYMid meet")
        else:
            self.assertNotIn("viewport", doc)
        return w, h

    def contents(self, panel, layout, view, standalone, changes):
        prefix = view + "-"
        ids = {el.get("id"): el for el in panel.iter() if "id" in el.attrib}
        self.assertTrue(all(key.startswith(prefix) for key in ids))
        self.assertEqual(panel.get("aria-labelledby", "").split(), [prefix+"title", prefix+"desc"])
        for kind in ("title", "desc"):
            self.assertEqual(ids[prefix+kind].tag, SVG + kind)
            self.assertTrue(ids[prefix+kind].text)
        self.assertFalse(elements(panel, "revision-key"))
        names = [n["id"] for n in layout["nodes"]]
        endpoints = [(names[p[0]], names[p[-1]]) for p in layout["paths"]]
        nodes, edges = objects(panel, "node"), objects(panel, "edge")
        self.assertCountEqual(nodes, names)
        self.assertCountEqual(edges, endpoints)
        nstatus = {n["id"]: n["change"] for n in changes["nodes"]}
        estatus = {(e["from"], e["to"]): e["change"] for e in changes["edges"]}
        for node in layout["nodes"]:
            name = node["id"]
            self.assertEqual(rect(nodes[name]), node["bounds"])
            self.assertEqual(nodes[name].findtext(SVG + "title"), node["label"])
            self.assertEqual(nodes[name].get("data-change"), nstatus.get(name, "unchanged"))
        labels = objects(panel, "edge-label")
        for i, key in enumerate(endpoints):
            edge = edges[key]
            self.assertEqual(edge.get("data-change"), estatus.get(key, "unchanged"))
            marker = edge.attrib["marker-end"]
            self.assertTrue(marker.startswith("url(#"+prefix) and marker.endswith(")"))
            head = ids[marker[5:-1]]
            self.assertEqual(head.tag, SVG+"marker")
            self.assertEqual(head.find(SVG+"path").get("fill"), edge.attrib["stroke"])
            label = layout["edge_labels"][i]
            self.assertEqual(key in labels, label is not None)
            if label:
                self.assertEqual(rect(labels[key]), label["bounds"])
            if "geometry" in layout:
                self.assertEqual(edge.get("d"), layout["geometry"]["edges"][i]["d"])
        for kind in ("node", "edge", "edge-label"):
            expected = {k: paint(v) for k, v in objects(standalone, kind).items()}
            self.assertEqual({k: paint(v) for k, v in objects(panel, kind).items()}, expected)

    def exercise(self, *layout, fit=None, draw=(), filters=(), formats=("rank", "rank")):
        old_fmt, new_fmt = formats
        common = (self.new, "--input-format", new_fmt, "--compare", self.old,
                  "--base-format", old_fmt, *filters)
        chrono = json.loads(self.call(*common, OUT, "changes"))
        opts = (*common, VIEW, "both", *layout)
        if fit:
            opts += ("--fit", f"{fit[0]}x{fit[1]}")
        out = self.call(*opts, *draw, "--report", self.side, "-o", self.svg)
        self.assertFalse(out)
        data = self.svg.read_bytes()
        doc = json.loads(self.side.read_bytes())
        self.assertEqual(self.call(*opts, OUT, "report"), self.side.read_bytes())
        self.assertEqual(doc["schema"], 1)
        self.assertEqual(doc["comparison_view"], "both")
        self.assertEqual(doc["comparison"], chrono)
        self.assertEqual([p["view"] for p in doc["panels"]], ["before", "after"])
        root = ET.fromstring(data)
        self.references(root)
        width, height = self.viewport(root, doc, fit)
        key, = elements(root, "revision-key")
        counts = Counter(item["change"] for item in chrono["nodes"] + chrono["edges"])
        labels = {e.get("data-change"): e.text for e in key if e.get("data-change")}
        for kind in ("added", "removed", "relabeled"):
            self.assertEqual(re.findall(r"\d+", labels[kind]), [str(counts[kind])])
        parents = {child: element for element in root.iter() for child in element}
        self.assertEqual([e.get("data-view") for e in elements(root, "revision-panel")],
                         ["before", "after"])
        headings = elements(root, "revision-heading")
        self.assertEqual([e.get("data-view") for e in headings], ["before", "after"])
        self.assertEqual([e.findtext(SVG+"text") for e in headings], ["Baseline", "Current"])
        bounds = []
        for i, wrapper in enumerate(elements(root, "revision-panel")):
            panel = doc["panels"][i]
            view = panel["view"]
            source = (self.old, self.new)[i]
            # A fitted pair can choose different directions for the two
            # automatic panels. Compare every coordinate to its resolved
            # standalone drawing. joint_fit.py checks the choice itself.
            resolved = tuple(panel["layout"]["direction"] if fit and v == "auto" else v for v in layout)
            native = self.call(source, "--input-format", formats[i], *filters, *resolved, OUT, "report")
            self.assertEqual(panel["layout"], json.loads(native))
            single = self.call(*common, VIEW, view, *resolved, *draw, "--report", self.side)
            self.assertEqual(chrono, json.loads(self.side.read_bytes())["comparison"])
            x, y = panel["offset"]
            self.assertEqual(wrapper.get("transform"), f"translate({x} {y})")
            heading = headings[i]
            self.assertIs(parents[heading], parents[wrapper])
            shift = re.fullmatch(r"translate\((\d+) (\d+)\)", heading.attrib["transform"])
            self.assertIsNotNone(shift)
            baseline = max(int(text.get("y")) for text in heading.findall(SVG+"text"))
            self.assertLess(int(shift.group(2))+baseline, y)
            nested, = wrapper.findall(SVG+"svg")
            self.assertEqual(len(list(nested.iter(SVG+"svg"))), 1)
            w, h = self.viewport(nested, panel["layout"], None)
            self.assertTrue(0 <= x < x+w <= width and 0 <= y < y+h <= height)
            bounds.append((x, y, x+w, y+h))
            self.contents(nested, panel["layout"], view, ET.fromstring(single), chrono)
        left, right = bounds
        self.assertIn(doc["arrangement"], ("side-by-side", "stacked"))
        if doc["arrangement"] == "side-by-side":
            self.assertLessEqual(left[2], right[0])
        else:
            self.assertLessEqual(left[3], right[1])
        return root, doc

    def test_revisions_and_markers(self):
        root, doc = self.exercise("--geometry", "--passes", "0", "--explain-crossings")
        before, after = elements(root, "revision-panel")
        self.assertGreater(doc["panels"][0]["layout"]["crossings_after"], 0)
        self.assertEqual(objects(before, "node")["gone"].get("data-change"), "removed")
        self.assertNotIn("gone", objects(after, "node"))
        self.assertEqual(objects(after, "node")["fresh"].get("data-change"), "added")
        self.assertNotIn("fresh", objects(before, "node"))
        self.assertEqual([p["layout"]["direction"] for p in doc["panels"]], ["lr", "bt"])

    def test_fit_orientation_and_themes(self):
        arrangements = set()
        cases = [("tb", "light", (1600, 600)), ("bt", "dark", (1280, 720)),
                 ("lr", "mono", (480, 1100)), ("rl", "light", (640, 960)),
                 ("auto", "dark", (997, 373))]
        for direction, theme, size in cases:
            with self.subTest(direction=direction, theme=theme):
                _, doc = self.exercise("--geometry", "--direction", direction, fit=size,
                                       draw=("--theme", theme, "--transparent"))
                arrangements.add(doc["arrangement"])
        self.assertEqual(arrangements, {"side-by-side", "stacked"})

    def test_mixed_formats_and_transforms(self):
        self.old.write_bytes(self.call(self.old, OUT, "json"))
        self.new.write_bytes(self.call(self.new, OUT, "dot"))
        for filters in [("--focus", "s", "--hops", "2", "--reduce-transitive", "--collapse-cycles"),
                        ("--longest",), ("--route", "s", "t")]:
            with self.subTest(filters=filters):
                self.exercise("--geometry", filters=filters, formats=("json", "dot"))

    def test_no_changes_or_title(self):
        self.old.write_bytes(b"node alone")
        self.new.write_bytes(b"node alone")
        _, doc = self.exercise()
        self.assertTrue(doc["comparison"]["equal"])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
