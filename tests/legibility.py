"""Validate fitted label-size gates against the SVG a user would actually see."""

from fractions import Fraction
import json
from math import ceil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
MIN = "--min-label-px"
PLAIN = b'title "Initial plan"\na->b->c\n'
LABELED = b'title "Updated plan"\na->b "Review the proposed changes"->c\n'
CYCLE = b'a->b "Retry"->a\nb->t\n'
BUNDLE = b'a->b->a\na->t\nb->t\n'
AUTO = ("--direction", "auto", "--wrap", "auto", "--spacing", "roomy")


def viewbox(svg):
    x, y, w, h = map(int, svg.attrib["viewBox"].split())
    assert x == y == 0
    return w, h


def base_size(svg):
    """Follow inherited font sizes only within node and edge-label groups."""
    sizes = {"node": set(), "edge-label": set()}

    def visit(elem, role=None, font=None):
        if elem.get("class") in sizes:
            role = elem.get("class")
        font = elem.get("font-size", font)
        if elem.tag == SVG+"text" and role:
            sizes[role].add(int(font))
        for child in elem:
            visit(child, role, font)

    visit(svg)
    assert sizes["node"] == {14} and sizes["edge-label"] <= {12}
    return min(sizes["node"] | sizes["edge-label"])


def minimum(canvas, threshold, base):
    return tuple(ceil(Fraction(side*threshold, base)) for side in canvas)


class Legibility(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base, self.report = Path(folder.name)/"before.rank", Path(folder.name)/"layout.json"
        self.both = ("--compare", self.base, "--compare-view", "both")

    def cli(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:600]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status), p.stderr[:500])
        return p.stderr.decode() if "--check" in args else p.stdout

    def verify(self, data, fit, threshold, *opts, no_report=False, cycle_gate=False):
        args = (*opts, "--fit", "%dx%d" % fit)
        side = ("--geometry", "--report", self.report)
        svg = ET.fromstring(self.cli(data, *args, *side))
        drawn = json.loads(self.report.read_bytes())
        self.assertEqual(viewbox(svg), fit)
        page, = svg.findall(SVG+"svg")
        self.assertEqual(page.get("preserveAspectRatio"), "xMidYMid meet")
        self.assertEqual(tuple(int(page.get(k)) for k in ("width", "height")), fit)
        canvas = viewbox(page)
        scale = min(Fraction(w, n) for w, n in zip(fit, canvas))
        self.assertEqual(drawn["canvas"], dict(zip(("width", "height"), canvas)))
        self.assertEqual(drawn["viewport"]["scale"], [scale.numerator, scale.denominator])

        groups = page.findall(".//"+SVG+"g[@class='revision-panel']")
        views = {g.get("data-view"): g.find(SVG+"svg") for g in groups} or {"single": page}
        if groups:
            self.assertEqual(set(views), {"before", "after"})
            for panel in views.values():
                self.assertEqual(viewbox(panel), tuple(int(panel.get(k)) for k in ("width", "height")))
        bases = {name: base_size(panel) for name, panel in views.items()}
        failed = {name for name, base in bases.items() if base*scale < threshold}
        status = 3 if failed or cycle_gate else 0
        gates = ("--check", MIN, str(threshold), *(("--acyclic",) if cycle_gate else ()))
        error = self.cli(data, *args, *gates, *side, status=status)
        doc = json.loads(self.report.read_bytes())
        self.assertEqual(error.count(MIN+" failed"), len(failed), error)
        if cycle_gate:
            self.assertIn("--acyclic failed", error)
        if groups:
            self.assertIs(doc.pop("checks")["passed"], status == 0)
            layouts = {p["view"]: p["layout"] for p in doc["panels"]}
            for name in views:
                self.assertEqual(f"{name}: {MIN} failed" in error, name in failed)
        else:
            layouts = {"single": doc}
        for name, base in bases.items():
            checks = layouts[name].pop("checks")
            actual = base*scale
            w, h = minimum(canvas, threshold, base)
            self.assertEqual(checks["min_label_px"], threshold)
            self.assertEqual(checks["label_size"], dict(base_px=base,
                             actual_px=[actual.numerator, actual.denominator],
                             minimum_viewport={"width": w, "height": h}))
            self.assertIs(checks["passed"], name not in failed and not cycle_gate)
            self.assertEqual(name not in failed, fit[0] >= w and fit[1] >= h)
        self.assertEqual(doc, drawn)
        if no_report:
            self.assertEqual(self.cli(data, *gates, *args, status=status), error)
        return bases, failed

    def test_exact_boundary_and_ceilings(self):
        for data, size in [(PLAIN, 14), (LABELED, 12)]:
            root = ET.fromstring(self.cli(data))
            self.assertEqual(base_size(root), size)
            for limit in (size, 11):
                w, h = minimum(viewbox(root), limit, size)
                for dx, dy in [(0, 0), (-1, 0), (0, -1)]:
                    with self.subTest(size=size, limit=limit, dx=dx, dy=dy):
                        _, failed = self.verify(data, (w+dx, h+dy), limit, no_report=True)
                        self.assertEqual(bool(failed), (dx, dy) != (0, 0))

    def test_displayed_labels_and_independent_cycle_gate(self):
        for data, opts, size in [(CYCLE, (), 12), (CYCLE, ("--collapse-cycles",), 14),
                                 (BUNDLE, (), 14), (BUNDLE, ("--collapse-cycles",), 12),
                                 (CYCLE, ("--route", "b", "t"), 14),
                                 (CYCLE, ("--route", "b", "t", "--highlight"), 12)]:
            bases, _ = self.verify(data, (613, 349), 10, *opts, *AUTO)
            self.assertEqual(bases, {"single": size})
        self.verify(CYCLE, (901, 577), 1, *AUTO, cycle_gate=True)
        self.verify(CYCLE, (91, 57), 20, *AUTO, cycle_gate=True)

    def test_mixed_panels_share_the_whole_page(self):
        for old, new, smaller in [(PLAIN, LABELED, "after"), (LABELED, PLAIN, "before")]:
            self.base.write_bytes(old)
            args = (*self.both, "--direction", "tb", "--spacing", "compact")
            fit = viewbox(ET.fromstring(self.cli(new, *args)))
            for n, expected in [(12, set()), (13, {smaller}), (15, {"before", "after"})]:
                bases, failed = self.verify(new, fit, n, *args, no_report=True)
                self.assertEqual(sorted(bases.values()), [12, 14])
                self.assertEqual(failed, expected)
            self.verify(new, (1163, 407), 9, *self.both, *AUTO, no_report=True)

    def test_limits_and_large_products(self):
        wide = "\n".join(f"node n{i}" for i in range(210)).encode()
        self.verify(wide, (1, 1), 1000000, no_report=True)
        self.verify(PLAIN, (1000000, 1000000), 1)

    def test_usage(self):
        fit = ("--fit", "960x540")
        gate = ("--check", MIN, "12")
        for args in [gate, (*fit, MIN, "12"), (*fit, *gate, MIN, "12"), (*fit, "--check", MIN)]:
            self.cli(PLAIN, *args, status=2)
        for bad in ("", "-1", "0", "1.5", "12px", "1000001", "9"*60):
            self.cli(PLAIN, "--check", *fit, MIN, bad, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
