"""Black-box checks for directed edge labels in Rankline's SVG and JSON."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
ESCAPED = '</text><script/>#&"\\π\nΔ\t✓'
LONG = "abcdefghij" * 7
SOURCE = f'''a -> b "accept" -> c "finish" -> d
c -> b "retry"
b -> b "backoff"
a -> e "{LONG}"
d -> e {json.dumps(ESCAPED, ensure_ascii=False)} # comment
x -> y
'''
EXPECTED = {("a", "b"): "accept", ("b", "c"): "finish", ("c", "d"): None,
            ("c", "b"): "retry", ("b", "b"): "backoff", ("a", "e"): LONG,
            ("d", "e"): ESCAPED, ("x", "y"): None}


def bounds(group):
    rect = group.find(SVG + "rect")
    return [int(rect.attrib[k]) for k in ("x", "y", "width", "height")]


class EdgeLabels(unittest.TestCase):
    def draw(self, source, *args):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "layout.json"
            data = subprocess.check_output([BINARY, "--report", report, *args],
                                           input=source.encode(), timeout=10)
            return data, json.loads(report.read_bytes())

    def check_labels(self, data, report):
        root = ET.fromstring(data)
        width, height = int(root.get("width")), int(root.get("height"))
        self.assertFalse(list(root.iter(SVG + "script")))
        self.assertFalse(any("transform" in el.attrib for el in root.iter()))
        ids = [n["id"] for n in report["nodes"]]
        edges = [(ids[p[0]], ids[p[-1]]) for p in report["paths"]]
        self.assertEqual(edges, sorted(EXPECTED))
        self.assertEqual(len(report["edge_labels"]), len(edges))
        labels = dict(zip(edges, report["edge_labels"]))
        self.assertEqual({edge: obj and obj["text"] for edge, obj in labels.items()}, EXPECTED)
        groups = list(root.iter(SVG + "g"))
        seen = {g.get("data-id"): bounds(g) for g in groups if g.get("class") == "node"}
        self.assertEqual(set(seen), set(ids))
        labeled = [g for g in groups if g.get("class") == "edge-label"]
        keys = [(g.get("data-from"), g.get("data-to")) for g in labeled]
        self.assertCountEqual(keys, [e for e, label in EXPECTED.items() if label])
        for edge, group in zip(keys, labeled):
            text = EXPECTED[edge]
            self.assertEqual(group.findtext(SVG + "title"), text)
            x, y, w, h = bounds(group)
            self.assertEqual(labels[edge]["bounds"], [x, y, w, h])
            self.assertTrue(0 <= x < x+w <= width and 0 <= y < y+h <= height, edge)
            for other, (u, v, a, b) in seen.items():
                self.assertTrue(x+w <= u or u+a <= x or y+h <= v or v+b <= y, (edge, other))
            seen[edge] = [x, y, w, h]

            lines = group.findall(SVG + "text")
            visible = "".join(line.text or "" for line in lines)
            self.assertEqual(visible, text.replace("\n", "").replace("\t", "    "))
            if text == LONG:
                self.assertGreaterEqual(len(lines), 3)
            if text == ESCAPED:
                self.assertEqual(len(lines), 2)
            baseline = y
            for line in lines:
                self.assertNotIn("rotate", line.attrib)
                self.assertTrue(x < float(line.get("x")) < x+w)
                self.assertTrue(baseline < float(line.get("y")) < y+h)
                baseline = float(line.get("y"))

    def test_geometry_and_order(self):
        plain = "\n".join(f"{a} -> {b}" for a, b in EXPECTED)
        _, reference = self.draw(plain)
        self.assertEqual(reference["edge_labels"], [None] * len(EXPECTED))
        self.assertGreater(reference["crossings_before"], reference["crossings_after"])
        default = self.draw(SOURCE)
        for direction in ("tb", "bt", "lr", "rl", "auto"):
            with self.subTest(direction=direction):
                result = self.draw(SOURCE, "--direction", direction)
                if direction == "tb":
                    self.assertEqual(result, default)
                report = result[1]
                allowed = ("tb", "lr") if direction == "auto" else (direction,)
                self.assertIn(report["direction"], allowed)
                for field in ("components", "layers", "paths", "crossings_before",
                              "crossings_after", "optimal"):
                    self.assertEqual(report[field], reference[field])
                self.check_labels(*result)

    def test_duplicate_upgrade(self):
        expected = self.draw('a -> b "yes" -> a "no"')
        lines = ['a -> b', 'b -> a "no"', 'a -> b "yes"', 'a->b "yes" -> a']
        for order in (lines, reversed(lines)):
            self.assertEqual(self.draw("\n".join(order)), expected)

    def test_label_limits_and_errors(self):
        for label in ("π" * 1024, "x\n" * 31 + "x"):
            _, report = self.draw("a -> b " + json.dumps(label, ensure_ascii=False))
            self.assertEqual(report["edge_labels"][0]["text"], label)
        for suffix in ['"one"\na -> b "two"', '"one" "two"', '""', r'"\q"', '"open',
                       '"' + "π" * 1024 + 'x"', '"' + r"x\n" * 32 + 'x"']:
            with self.subTest(suffix=suffix[:32]):
                p = subprocess.run([BINARY], input=("a -> b " + suffix).encode(),
                                   capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 1)
                self.assertEqual(p.stdout, b"")
                self.assertTrue(p.stderr.strip())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
