"""Run with python3 tests/fit.py ./rankline. No image renderer required."""

from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
REPORT = ("--output-format", "report")
GRAPH = r'''title "R&D <Δ> \"fit\""
node a "Source & <script/>"
a -> b "yes \"✓\"" -> c -> b "retry"
c -> d
a -> d "skip"
'''.encode()


def scale(canvas, w, h):
    return min(Fraction(w, canvas["width"]), Fraction(h, canvas["height"]))


class Fit(unittest.TestCase):
    def call(self, *args, graph=GRAPH, status=0):
        p = subprocess.run([BINARY, *args], input=graph, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout

    def check_report(self, raw, logical, w, h):
        fitted = json.loads(raw)
        ratio = scale(logical["canvas"], w, h)
        self.assertEqual(fitted.pop("viewport"), {
            "width": w, "height": h, "scale": [ratio.numerator, ratio.denominator]})
        self.assertEqual(fitted, logical)

    def check_svg(self, data, logical, w, h):
        root = ET.fromstring(data)
        self.assertEqual(root.tag, SVG + "svg")
        self.assertEqual((root.get("width"), root.get("height")), (str(w), str(h)))
        self.assertEqual(root.get("viewBox"), f"0 0 {w} {h}")
        inner, = root.findall(SVG + "svg")
        self.assertEqual(inner.get("viewBox"), "0 0 {width} {height}".format(**logical["canvas"]))
        self.assertEqual(inner.get("preserveAspectRatio"), "xMidYMid meet")
        self.assertFalse(list(root.iter(SVG + "script")))
        self.assertIn('R&D <Δ> "fit"', [el.text for el in root.iter(SVG + "title")])
        nodes = {}
        for el in inner.iter(SVG + "g"):
            if el.get("class") == "node":
                rect = el.find(SVG + "rect")
                box = [int(rect.get(k)) for k in ("x", "y", "width", "height")]
                nodes[el.get("data-id")] = (el.findtext(SVG + "title"), box)
        self.assertEqual(nodes, {n["id"]: (n["label"], n["bounds"]) for n in logical["nodes"]})
        return root

    def test_fixed_directions_and_limits(self):
        for direction in ("tb", "bt", "lr", "rl"):
            flags = ("--direction", direction)
            logical = json.loads(self.call(*flags, *REPORT))
            self.assertNotIn("viewport", logical)
            self.assertEqual(logical["direction"], direction)
            for w, h in [(1, 1), (997, 373), (1000000, 1000000)]:
                with self.subTest(direction=direction, w=w, h=h):
                    args = (*flags, "--fit", f"{w}x{h}")
                    self.check_report(self.call(*args, *REPORT), logical, w, h)
                    self.check_svg(self.call(*args), logical, w, h)

    def test_themes_and_determinism(self):
        flags = ("--fit", "721x405")
        logical = json.loads(self.call(*REPORT))
        expected = self.call(*flags)
        self.assertEqual(self.call(*flags, graph=b"\n".join(reversed(GRAPH.splitlines()))), expected)
        for theme in ("light", "dark", "mono"):
            with self.subTest(theme=theme):
                native = ET.fromstring(self.call("--theme", theme))
                args = (*flags, "--theme", theme)
                data = self.call(*args)
                if theme == "light":
                    self.assertEqual(data, expected)
                root = self.check_svg(data, logical, 721, 405)
                background, = root.findall(SVG + "rect")
                self.assertEqual(background.get("fill"), native.find(SVG + "rect").get("fill"))
                self.assertLess(list(root).index(background), list(root).index(root.find(SVG + "svg")))
                for k, dim in [("width", "721"), ("height", "405")]:
                    self.assertIn(background.get(k), (dim, "100%"))
                clear = self.check_svg(self.call(*args, "--transparent"), logical, 721, 405)
                self.assertEqual(clear.findall(SVG + "rect"), [])
                self.assertFalse(any(r.get("x") is None for r in clear.iter(SVG + "rect")))

    def test_auto_maximizes_exact_scale(self):
        graph = b"source -> a -> b -> c -> d -> e -> f -> sink"
        views = {d: json.loads(self.call(*REPORT, "--direction", d, graph=graph))
                 for d in ("tb", "lr")}
        # One view is taller, one wider. Both fit at unity. Shrinking one
        # dimension by just one unit breaks the tie in opposite directions.
        width = max(v["canvas"]["width"] for v in views.values())
        height = max(v["canvas"]["height"] for v in views.values())
        choices = set()
        for w, h in [(width, height), (width-1, height), (width, height-1),
                     (1, 1000000), (1000000, 1)]:
            with self.subTest(w=w, h=h):
                ratios = {d: scale(v["canvas"], w, h) for d, v in views.items()}
                if (w, h) == (width, height):
                    self.assertEqual(ratios, {"tb": 1, "lr": 1})
                best = "tb" if ratios["tb"] >= ratios["lr"] else "lr"
                choices.add(best)
                args = ("--fit", f"{w}x{h}", "--direction")
                raw = self.call(*args, "auto", *REPORT, graph=graph)
                self.check_report(raw, views[best], w, h)
                self.assertEqual(self.call(*args, "auto", graph=graph),
                                 self.call(*args, best, graph=graph))
        self.assertEqual(choices, {"tb", "lr"})

    def test_side_report_and_validation(self):
        flags = ("--fit", "600x810")
        expected = self.call(*flags, *REPORT)
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "layout.json"
            args = (*flags, "--report", report)
            for fmt in ("svg", "json", "csv", "dot"):
                report.write_bytes(b"old report")
                output = self.call(*args, "--output-format", fmt)
                self.assertEqual(report.read_bytes(), expected)
                self.assertEqual(output, self.call(*(flags if fmt == "svg" else ()), "--output-format", fmt))
            for gates, status in [((), 0), (("--acyclic",), 3)]:
                self.assertEqual(self.call(*args, "--check", *gates, status=status), b"")
                checked = json.loads(report.read_bytes())
                self.assertIs(checked.pop("checks")["passed"], status == 0)
                self.assertEqual(checked, json.loads(expected))

    def test_invalid_options(self):
        bad = ["", "x1", "1x", "0x1", "1x0", "1000001x1", "1x1000001", "1X2",
               "-1x1", "1x-1", "1 x2", "1x2 ", "1.5x2", "2x3x4", "9"*50 + "x1"]
        for value in bad:
            self.call("--fit", value, status=2)
        self.call("--fit", status=2)
        for extra in [("--fit", "1x1"), ("--check",), ("--output-format", "csv"),
                      ("--output-format", "json"), ("--output-format", "dot")]:
            self.call("--fit", "1x1", *extra, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
