"""Black-box checks for paired revision I/O, validation and ordering."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
BOTH = ("--compare-view", "both")
OUT = "--output-format"
REPORT, CHANGES = (OUT, "report"), (OUT, "changes")
# Only the old graph has a cycle. Only the new graph forces a crossing.
BASE = b'''title "Old"
direction lr
a->x "old"
b->y
old->x
x->x "retry"
'''
CURRENT = b'''title "New"
direction tb
a->x "latest"
a->y
b->x
b->y
new->z
'''


class PairCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.base, self.now, self.svg, self.report, self.rules = (
            self.folder / name for name in ("base", "now", "pair.svg", "pair data.json", "order"))
        self.base.write_bytes(BASE)
        self.now.write_bytes(CURRENT)
        self.svg.write_bytes(b"prior image")
        self.report.write_bytes(b"prior report")
        self.rules.write_bytes(b"b<a\n")
        self.args = (self.now, "--compare", self.base, *BOTH)
        self.files = ("-o", self.svg, "--report", self.report)

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.folder.iterdir()}

    def cli(self, *args, status=0, data=b"", **streams):
        if status in (1, 2):
            snapshot = self.snapshot()
        p = subprocess.run([BINARY, *args], input=data, timeout=10, cwd=self.folder,
                           stdout=streams.pop("stdout", subprocess.PIPE),
                           stderr=streams.pop("stderr", subprocess.PIPE), **streams)
        self.assertEqual(p.returncode, status, (args, (p.stderr or b"")[:400]))
        if status or "--check" in args or "-o" in args:
            self.assertFalse(p.stdout)
        if p.stderr is not None:
            self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        if status in (1, 2):
            self.assertEqual(self.snapshot(), snapshot)
        self.assertFalse(list(self.folder.glob(".rankline-*")))
        return p

    def panels(self, data):
        doc = json.loads(data)
        self.assertEqual((doc["schema"], doc["comparison_view"]), (1, "both"))
        self.assertEqual([p["view"] for p in doc["panels"]], ["before", "after"])
        layouts = [p["layout"] for p in doc["panels"]]
        for layout in layouts:
            self.assertNotIn("comparison", layout)
            self.assertNotIn("comparison_view", layout)
        return layouts

    def test_outputs_and_determinism(self):
        self.cli(*self.args, *self.files)
        svg, pair = self.svg.read_bytes(), self.report.read_bytes()
        self.assertEqual(ET.fromstring(svg).tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(pair, self.cli(*self.args, *REPORT).stdout)
        self.assertEqual([d["title"] for d in self.panels(pair)], ["Old", "New"])
        changes = self.cli(self.now, "--compare", self.base, *CHANGES).stdout
        self.assertEqual(json.loads(pair)["comparison"], json.loads(changes))
        self.assertEqual(changes, self.cli(*self.args, *CHANGES).stdout)
        self.report.write_bytes(b"replace this")
        self.assertEqual(changes, self.cli(*self.args, *CHANGES, "--report", self.report).stdout)
        self.assertEqual(pair, self.report.read_bytes())
        for path in (self.now, self.base):
            path.write_bytes(b"\n".join(reversed(path.read_bytes().splitlines())))
        p = self.cli(*self.args, "--stats")
        self.assertEqual(p.stdout, svg)
        self.assertEqual(self.cli(*self.args, *REPORT).stdout, pair)
        self.assertIn(b"5 nodes", p.stderr)
        self.assertIn(b"6 nodes", p.stderr)

    def test_mixed_input(self):
        pair = self.cli(*self.args, *REPORT).stdout
        self.base.write_bytes(self.cli(self.base, OUT, "json").stdout)
        self.now.write_bytes(self.cli(self.now, OUT, "csv").stdout)
        flags = (*BOTH, "--input-format", "csv", "--base-format", "json", *REPORT)
        a = self.cli("-", "--compare", self.base, *flags, data=self.now.read_bytes())
        b = self.cli(*flags, "--compare", "-", self.now, data=self.base.read_bytes())
        self.assertEqual(a.stdout, pair)
        self.assertEqual(b.stdout, pair)

    def test_ci(self):
        for gates, results in [
            ((), [True, True]),
            (("--acyclic", "--collapse-cycles"), [False, True]),
            (("--max-crossings", "0"), [True, False]),
            (("--acyclic", "--max-crossings", "0"), [False, False]),
            (("--require-optimal", "--max-crossings", "1"), [True, True]),
            (("--unchanged",), [False, False]),
        ]:
            with self.subTest(gates=gates):
                self.cli(*self.args, "--check", *gates, "--report", self.report,
                         status=0 if all(results) else 3)
                raw = self.report.read_bytes()
                self.assertEqual(json.loads(raw)["checks"]["passed"], all(results))
                self.assertEqual([d["checks"]["passed"] for d in self.panels(raw)], results)
        self.cli(*self.args, "--check", "--acyclic", status=3)
        self.cli(self.now, "--compare", self.now, *BOTH, "--check", "--unchanged")

    def test_order_on_each_side(self):
        explicit = self.cli(*self.args, "--before", "b", "a", *REPORT).stdout
        self.assertEqual(explicit, self.cli(*self.args, "--order-file", self.rules, *REPORT).stdout)
        for name in ("new", "old"):
            self.cli(*self.args, "--before", name, "a", *self.files, status=1)
            self.rules.write_text(name + " < a", encoding="utf-8")
            self.cli(*self.args, "--order-file", self.rules, *self.files, status=1)
        self.rules.write_bytes(b"b < new < old < a")
        reuse = ("--reuse-order", self.rules, *REPORT)
        panels = self.panels(self.cli(*self.args, *reuse).stdout)
        for path, panel, missing in zip((self.base, self.now), panels, ("new", "old")):
            plain = json.loads(self.cli(path, *reuse).stdout)
            self.assertEqual(panel["order_reuse"]["missing"], [missing])
            for key in ("order_reuse", "precedence", "initial_layers", "layers"):
                self.assertEqual(panel[key], plain[key])

    def test_invalid_arguments_and_graphs(self):
        for fmt in ("rank", "dot", "json", "csv", "order"):
            self.cli(*self.args, OUT, fmt, *self.files, status=2)
        for args in [(self.now, *BOTH), ("-", "--compare", "-", *BOTH),
                     (*self.args, *BOTH), (*self.args, "--check", *REPORT)]:
            self.cli(*args, status=2)
        for path in (self.base, self.now):
            saved = path.read_bytes()
            path.write_bytes(b"broken ->\n")
            p = self.cli(*self.args, *self.files, status=1)
            self.assertIn(path.name.encode(), p.stderr)
            path.write_bytes(saved)
        self.cli(*self.args, "--focus", "old", *self.files, status=1)
        self.cli(*self.args, "--focus", "new", *self.files, status=1)

    def test_file_guards(self):
        alias = self.folder / "baseline link"
        os.link(self.base, alias)
        args = (*self.args, "--order-file", self.rules)
        for path in (self.now, self.base, alias, self.rules):
            self.cli(*args, "-o", path, "--report", self.report, status=1)
            self.cli(*args, "-o", self.svg, "--report", path, status=1)
        self.cli(*args, "-o", self.svg, "--report", self.svg, status=1)
        for stream in ("stdout", "stderr"):
            with alias.open("ab") as fd:
                self.cli(*args, "--stats", status=1, **{stream: fd})
        with alias.open("rb") as src:
            self.cli(self.now, "--compare", "-", *BOTH, "--report", self.base,
                     data=None, stdin=src, status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
