"""Read the rendered SVG back independently of the optional geometry report."""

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
REPORT = ("--output-format", "report")
DETAIL = "--geometry"
MIXED = r'''title "Build & deploy <Δ>\nWith \"feedback\""
node "source #1" "Check\tfiles\n\nOutput <π> & audit"
node c "A label that wraps over more than one line 🌱"
"source #1" -> b "Start" -> c "Next"
c -> b "try \"again\"\nif < 2"
c -> c "local"
c -> d -> e
"source #1" -> e "A labeled long edge with & < > and \\"
e -> e
node isolated
'''.encode()


def lines(group):
    return [t.text or "" for t in group.findall(SVG + "text")]


def bounds(rect):
    return [int(rect.get(attr)) for attr in ("x", "y", "width", "height")]


def key(element):
    return element.attrib["data-from"], element.attrib["data-to"]


def endpoints(data):
    points = []
    for cmd, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", data):
        values = list(map(int, args.replace(",", " ").split()))
        if cmd == "H":
            x = values[-1]
        elif cmd == "V":
            y = values[-1]
        elif cmd in ("M", "L", "Q", "C"):
            x, y = values[-2:]
        else:
            raise AssertionError(f"Unexpected SVG path command {cmd}")
        points.append([x, y])
    return points[0], points[-1]


class GeometryReport(unittest.TestCase):
    def call(self, graph, *args, status=0):
        p = subprocess.run([BINARY, *args], input=graph, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout

    def contact(self, box, point, depth, gap):
        # The path tip is outside the target. Project it onto the near face.
        cross = 1 - depth
        self.assertTrue(box[cross] < point[cross] < box[cross] + box[cross+2])
        lo, hi = box[depth], box[depth] + box[depth+2]
        self.assertIn(point[depth], (lo - gap, hi + gap))
        result = point.copy()
        result[depth] = lo if point[depth] == lo - gap else hi
        return result

    def compare(self, svg, doc):
        root = ET.fromstring(svg)
        geom = doc["geometry"]
        groups = list(root.iter(SVG + "g"))
        title = [t for g in groups if not g.get("class") and not g.get("aria-hidden")
                 for t in lines(g)]
        self.assertEqual(geom["title_lines"], title)
        nodes = {g.get("data-id"): g for g in groups if g.get("class") == "node"}
        ids = [n["id"] for n in doc["nodes"]]
        boxes = [bounds(nodes[v].find(SVG + "rect")) for v in ids]
        self.assertEqual(geom["node_lines"], [lines(nodes[v]) for v in ids])

        # Identify each actual cycle panel by the node boxes it encloses.
        panels = []
        for rect in root.iter(SVG + "rect"):
            if rect.get("class") != "cycle":
                continue
            x, y, w, h = bounds(rect)
            members = [i for i, (a, b, u, v) in enumerate(boxes)
                       if x <= a and a+u <= x+w and y <= b and b+v <= y+h]
            panels.append({"component": doc["components"].index(members), "bounds": bounds(rect)})
        self.assertCountEqual(geom["panels"], panels)

        paths = {key(p): p.attrib["d"] for p in root.iter(SVG + "path") if p.get("class") == "edge"}
        labels = {key(g): lines(g) for g in groups if g.get("class") == "edge-label"}
        owner = {v: i for i, group in enumerate(doc["components"]) for v in group}
        depth = 1 if doc["direction"] in ("tb", "bt") else 0
        self.assertEqual(len(geom["edges"]), len(doc["paths"]))
        self.assertEqual(len(paths), len(doc["paths"]))
        for path, actual in zip(doc["paths"], geom["edges"]):
            a, b = path[0], path[-1]
            edge = ids[a], ids[b]
            start, end = endpoints(paths[edge])
            kind = "loop" if a == b else "feedback" if owner[a] == owner[b] else "forward"
            self.assertEqual(actual["kind"], kind, edge)
            self.assertEqual(actual["d"], paths[edge], edge)
            self.assertEqual(actual["from_port"], self.contact(boxes[a], start, depth, 0), edge)
            self.assertEqual(actual["to_port"], self.contact(boxes[b], end, depth, 2), edge)
            self.assertEqual(actual["label_lines"], labels.get(edge, []), edge)

    def test_visible_geometry(self):
        cases = [(MIXED, ("--direction", d, "--fit", "857x351", "--port-gap", "25",
                          "--explain-crossings")) for d in ("tb", "bt", "lr", "rl")]
        cases += [(MIXED, ()), (MIXED, ("--collapse-cycles", "--direction", "auto")),
                  (b"a -> b -> c -> d\na -> d", ()), (b"node alone", ())]
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "layout.json"
            for graph, args in cases:
                with self.subTest(args=args, graph=graph[:16]):
                    plain = self.call(graph, *args, *REPORT)
                    self.assertNotIn("geometry", json.loads(plain))
                    svg = self.call(graph, *args, DETAIL, "--report", report)
                    self.assertEqual(svg, self.call(graph, *args))
                    data = self.call(graph, *args, *REPORT, DETAIL)
                    self.assertEqual(data, report.read_bytes())
                    doc = json.loads(data)
                    self.compare(svg, doc)
                    del doc["geometry"]
                    self.assertEqual(doc, json.loads(plain))

    def test_alternate_outputs(self):
        expected = self.call(MIXED, DETAIL, *REPORT)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "geometry.json"
            for fmt in ("rank", "json", "dot", "csv"):
                flags = ("--output-format", fmt)
                path.write_bytes(b"old")
                output = self.call(MIXED, *flags, "--report", path, DETAIL)
                self.assertEqual(output, self.call(MIXED, *flags))
                self.assertEqual(path.read_bytes(), expected)
            for gates, status in [((), 0), (("--acyclic",), 3)]:
                raw = self.call(MIXED, "--check", *gates, DETAIL, "--report", path, status=status)
                self.assertEqual(raw, b"")
                doc = json.loads(path.read_bytes())
                self.assertIs(doc.pop("checks")["passed"], status == 0)
                self.assertEqual(doc, json.loads(expected))

    def test_invalid_modes(self):
        for args in [(), ("--check",), (*REPORT, DETAIL), ("--stats",),
                     ("--output-format", "svg"), ("--output-format", "dot"),
                     ("--output-format", "json"), ("--output-format", "rank"),
                     ("--output-format", "csv")]:
            self.call(MIXED, DETAIL, *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
