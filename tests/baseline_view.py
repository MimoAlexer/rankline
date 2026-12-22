"""Compare the displayed revision independently from the chronological edits."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
VIEW, OUT = "--compare-view", "--output-format"
OLD, NEW = (VIEW, "before"), (VIEW, "after")
REPORT, CHANGES = (OUT, "report"), (OUT, "changes")
BASE = '''title "Archive <Δ> & review"
direction lr
node a "Early review"
node spare
s -> a "Old step" -> t
a -> z -> a
s -> gone -> t
s -> b -> t
s -> t "Fast"
'''.encode()
CURRENT = b'''title "Updated"
node a "Approval"
s -> a "New step" -> t
s -> fresh -> t
s -> b -> t
'''


class BaselineView(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base, self.now, self.report = (Path(tmp.name) / p for p in ("old", "new", "report"))
        self.base.write_bytes(BASE)
        self.now.write_bytes(CURRENT)
        self.args = (self.now, "--compare", self.base)

    def cli(self, *args, status=0):
        p = subprocess.run([BINARY, *args], input=b"", capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:400]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        return p

    def out(self, *args):
        return self.cli(*args).stdout

    def test_after_and_usage(self):
        for opts in [(), REPORT, CHANGES, (OUT, "order", "--report", self.report),
                     ("--theme", "dark", "--fit", "700x300", "--stats")]:
            a, b = self.cli(*self.args, *opts), self.cli(*self.args, *NEW, *opts)
            self.assertEqual((a.stdout, a.stderr), (b.stdout, b.stderr))
        self.assertNotIn("comparison_view", json.loads(self.out(*self.args, *NEW, *REPORT)))
        for args in [(self.now, *OLD), (*self.args, VIEW), (*self.args, VIEW, "overlay"),
                     (*self.args, *NEW, *OLD), (*self.args, *OLD, *OLD)]:
            self.cli(*args, status=2)

    def test_explicit_view_without_sidecar(self):
        for view, source, status in ((OLD, self.base, 3), (NEW, self.now, 0)):
            self.cli(*self.args, *view, "--check", "--acyclic", status=status)
            for fmt in ("rank", "order", "csv", "json", "dot"):
                self.assertEqual(self.out(*self.args, *view, OUT, fmt), self.out(source, OUT, fmt))

    def test_report_and_chronology(self):
        # Swapping files displays the same graph and reserves the same legend
        # space. Only the comparison itself and the side marker should differ.
        reverse = (self.base, "--compare", self.now)
        for opts in [(), ("--route", "s", "t"), ("--longest",),
                     ("--focus", "s", "--hops", "2", "--reduce-transitive", "--collapse-cycles"),
                     ("--before", "gone", "a", "--direction", "rl", "--fit", "451x319")]:
            with self.subTest(opts=opts):
                common = (*opts, "--geometry", *REPORT)
                old = json.loads(self.out(*self.args, *OLD, *common))
                ref = json.loads(self.out(*reverse, *common))
                self.assertEqual(old.pop("comparison_view"), "before")
                changes = old.pop("comparison")
                del ref["comparison"]
                self.assertEqual(old, ref)
                self.assertEqual(old["title"], "Archive <Δ> & review")
                order = (*opts, OUT, "order", "--report", self.report)
                self.assertEqual(self.out(*self.args, *OLD, *order), self.out(self.base, *order))
                filters = () if "--before" in opts else opts
                plain = self.out(*self.args, *filters, *CHANGES)
                self.assertEqual(json.loads(plain), changes)
                self.assertEqual(self.out(*self.args, *OLD, *opts, *CHANGES, "--report", self.report), plain)
                side = json.loads(self.report.read_bytes())
                self.assertEqual(side["comparison"], changes)
                self.assertEqual(side["comparison_view"], "before")

    def test_mixed_formats_and_stats(self):
        raw = self.out(*self.args, *OLD, *REPORT)
        self.base.write_bytes(self.out(self.base, OUT, "json"))
        self.now.write_bytes(self.out(self.now, OUT, "dot"))
        args = (*self.args, "--input-format", "dot", "--base-format", "json", *OLD)
        result = self.cli(*args, *REPORT, "--stats")
        self.assertEqual(result.stdout, raw)
        svg = ET.fromstring(self.out(*args))
        self.assertEqual(svg.findtext(SVG + "title"), "Archive <Δ> & review")
        expected = self.cli(self.base, "--input-format", "json", "--stats").stderr.strip()
        self.assertIn(expected, result.stderr)
        self.assertEqual(self.out(*args, OUT, "rank", "--report", self.report),
                         self.out(self.base, "--input-format", "json", OUT, "rank"))
        self.assertEqual(self.report.read_bytes(), raw)

    def test_constraints_and_checks(self):
        for shown, hidden, view in [("gone", "fresh", OLD), ("fresh", "gone", NEW)]:
            args = (*self.args, *view, "--focus", "s", "--hops", "2", "--collapse-cycles")
            self.cli(*args, "--before", hidden, "a", status=1)
            self.cli(*args, "--before", shown, "a")
            self.cli(*args, "--before", "z", "a", status=1)
            for gate, fail in [("--acyclic", view == OLD), ("--unchanged", True)]:
                self.cli(*args, "--check", gate, "--report", self.report, status=3 if fail else 0)
                doc = json.loads(self.report.read_bytes())
                self.assertEqual(doc["checks"]["passed"], not fail)
                self.assertEqual(bool(doc["checks"]["cycles"]), view == OLD)
                self.assertFalse(doc["comparison"]["equal"])
        self.cli(self.base, "--compare", self.base, *OLD, "--check", "--unchanged")

    def test_baseline_header(self):
        for title in (b"", b'title "One & only"\n'):
            graph = title + b"a->b"
            self.base.write_bytes(graph)
            self.now.write_bytes(graph)
            raw = json.loads(self.out(self.base, *REPORT))
            for view, extra in [(OLD, 74), (NEW, 52)]:
                result = json.loads(self.out(*self.args, *view, *REPORT))
                self.assertEqual(result["canvas"]["height"], raw["canvas"]["height"] + extra)
                root = ET.fromstring(self.out(*self.args, *view))
                text = " ".join(t.text or "" for t in root.iter(SVG + "text"))
                self.assertEqual("Baseline" in text, view == OLD)

    def test_removed_and_relabeled_styles(self):
        self.base.write_bytes(b'''node gone "Discard"
node a "Draft"
a->x "Old"
a->y "Out"
b->x
b->y
a->a "Stay"
b->b "Drop"
''')
        self.now.write_bytes(b'''node added
node a "Final"
a->x "New"
b->x
b->y
a->a "Stay"
''')
        for view, status in [(OLD, 3), (NEW, 0)]:
            self.cli(*self.args, *view, "--passes", "0", "--check", "--max-crossings", "0",
                     "--report", self.report, status=status)
        for theme in ("light", "dark", "mono"):
            with self.subTest(theme=theme):
                root = ET.fromstring(self.out(*self.args, *OLD, "--theme", theme,
                                              "--passes", "0", "--explain-crossings"))
                nodes, edges, labels = {}, {}, {}
                for el in root.iter():
                    kind = el.get("class")
                    if kind == "node":
                        nodes[el.get("data-id")] = el
                    if kind in ("edge", "edge-label"):
                        table = labels if kind == "edge-label" else edges
                        table[el.get("data-from"), el.get("data-to")] = el
                self.assertEqual(set(nodes), {"gone", "a", "b", "x", "y"})
                self.assertEqual(set(edges), {("a", "x"), ("a", "y"), ("b", "x"),
                                              ("b", "y"), ("a", "a"), ("b", "b")})
                legend = {e.get("data-change"): e.get("fill") for e in root.iter(SVG + "text")}
                for el, status, text in [(nodes["gone"], "removed", "Discard"),
                                         (nodes["a"], "relabeled", "Draft"),
                                         (labels["b", "b"], "removed", "Drop"),
                                         (labels["a", "x"], "relabeled", "Old")]:
                    self.assertEqual(el.get("data-change"), status)
                    self.assertEqual(el.findtext(SVG + "title"), text)
                    self.assertEqual(el.find(SVG + "rect").get("stroke"), legend[status])
                self.assertEqual(nodes["gone"].find(SVG + "rect").get("stroke-dasharray"), "2 5")
                self.assertEqual(edges["b", "b"].get("stroke-dasharray"), "2 5")
                self.assertEqual(edges["a", "x"].get("stroke-dasharray"), "8 4")
                self.assertEqual(edges["b", "b"].get("stroke"), legend["removed"])
                self.assertEqual(edges["a", "y"].get("data-change"), "removed")
                self.assertEqual(labels["a", "y"].get("data-change"), "removed")
                self.assertEqual(edges["a", "y"].get("data-crossings"), "1")
                self.assertEqual(edges["a", "y"].get("marker-end"), "url(#crossing)")
                if theme == "mono":
                    self.assertEqual(edges["a", "a"].get("stroke-dasharray"), "6 5")
                    self.assertEqual(edges["a", "y"].get("stroke-dasharray"), "10 3 2 3")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
