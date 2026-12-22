"""Installed behavior, accessibility and boundaries for revision neighborhoods."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(sys.argv.pop(1)).resolve()
EXAMPLES = BINARY.parent / "examples"
VIEW = ("--compare-view", "both")
REPORT = ("--output-format", "report")


class Neighborhood(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.base = self.root / "older graph"
        self.base.write_text("a -> b -> c -> d\n", encoding="utf-8")

    def run_cli(self, *opts, data="a -> b -> c -> d\n", status=0):
        p = subprocess.run([BINARY, *opts], input=data.encode(), stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, cwd=self.root, timeout=20)
        self.assertEqual(p.returncode, status, (opts, p.stderr[:512]))
        if status or "--check" in opts:
            self.assertFalse(p.stdout)
        if status:
            self.assertTrue(p.stderr.strip())
        elif "--stats" not in opts:
            self.assertEqual(p.stderr, b"")
        return p

    def test_usage_precedes_input(self):
        for options in [
            ("--change-context", "0"), ("--compare", self.base, "--change-context"),
            *[("--compare", self.base, "--change-context", bad)
              for bad in ["", "+1", "-1", "2.0", "NaN", "10001", "2147483648", "0x1"]],
            *[("--compare", self.base, "--change-context", "0", *rest) for rest in [
                ("--change-context", "1"), ("--focus", "a"), ("--route", "a", "b"),
                ("--longest",), ("--walk", "out"), ("--hops", "2")]],
        ]:
            with self.subTest(opts=options):
                self.run_cli(*options, data="?", status=2)

    def test_default_and_explicit_after_match(self):
        old, new = EXAMPLES / "release.rank", EXAMPLES / "release-next.rank"
        for flags, status in [
            (("--check",), 0), (("--check", "--acyclic"), 3),
            (("--check", "--max-crossings", "0"), 0), (("--check", "--unchanged"), 3),
            *[(("--output-format", f), 0) for f in ("rank", "dot", "csv", "json", "order", "changes")]
        ]:
            a = self.run_cli(new, "--compare", old, *flags, status=status)
            b = self.run_cli(new, "--compare", old, "--compare-view", "after", *flags, status=status)
            self.assertEqual((a.stdout, a.stderr), (b.stdout, b.stderr))

    def test_no_partial_validation_on_bad_second_layout(self):
        for a, expected in [("scan", "current"), ("sign", "baseline")]:
            p = self.run_cli(EXAMPLES / "release-next.rank", "--compare", EXAMPLES / "release.rank",
                             *VIEW, "--check", "--acyclic", "--before", a, "unit", status=1)
            self.assertIn((expected + " layout").encode(), p.stderr)
            self.assertNotIn(b"--acyclic failed", p.stderr)

    def test_selection_and_legend(self):
        for depth, selected in [(0, [2, 3]), (1, [4, 5]), (2, [8, 9])]:
            with self.subTest(hops=depth):
                report = self.root / "neighborhood.json"
                p = self.run_cli(EXAMPLES / "restoration-next.rank", "--compare",
                                 EXAMPLES / "restoration.rank", *VIEW, "--change-context",
                                 str(depth), "--stats", "--report", report, "--geometry")
                doc = json.loads(report.read_bytes())
                self.assertEqual([doc["comparison"][k]["nodes"] for k in ("before", "after")], selected)
                legend = ET.fromstring(p.stdout).findall(".//{*}text[@class='change-context']")
                self.assertEqual([e.text for e in legend], [f"Edits + {depth} hop" + ("s" if depth != 1 else "")])
                for i, panel in enumerate(doc["panels"]):
                    sel = panel["layout"]["selection"]
                    self.assertEqual(sel["mode"], "changes")
                    self.assertEqual(sel["hops"], depth)
                    self.assertEqual(sel["original_nodes"], 17 + i)
                    self.assertFalse(sel["anchor"])
                    self.assertEqual(sel["seeds"], ["grade", "master"] + ["review"] * i)
                self.assertEqual(p.stderr.count(b"selected from"), 2)

    def test_no_edit_and_metadata_only(self):
        for prefix in ["", 'title "New"\n', "direction lr\n"]:
            flags = ("--compare", self.base, "--change-context", "0", "--compare-view", "before")
            src = prefix + self.base.read_text()
            root = ET.fromstring(self.run_cli(*flags, data=src).stdout)
            key = root.find(".//{*}text[@class='change-context']")
            self.assertIn("Full graph", key.text)
            report = json.loads(self.run_cli(*flags, *REPORT, data=src).stdout)
            self.assertEqual(report["selection"]["seeds"], [])
            self.assertIsNone(report["selection"]["anchor"])
            self.assertEqual(report["comparison"]["equal"], not prefix)
            self.assertEqual(report["comparison"]["before"]["nodes"], 4)

    def test_escaped_anchor_in_both_panels(self):
        self.base.write_text('"a & <tag>" -> tail\n', encoding="utf-8")
        data = self.base.read_text() + 'node "added λ"\n'
        flags = ("--compare", self.base, "--change-context", "10000", *VIEW)
        root = ET.fromstring(self.run_cli(*flags, data=data).stdout)
        self.assertFalse(root.findall(".//{*}tag"))
        self.assertIn("one shared anchor", root.find(".//{*}text[@class='change-context']").text)
        report = json.loads(self.run_cli(*flags, *REPORT, data=data).stdout)
        for i, p in enumerate(report["panels"]):
            sel = p["layout"]["selection"]
            self.assertEqual(sel["anchor"], "a & <tag>")
            self.assertEqual(sel["seeds"], ["added λ"] * i)
        self.assertEqual(report["comparison"]["before"]["nodes"], 1)
        self.assertEqual(report["comparison"]["after"]["nodes"], 2)

    def test_long_path_and_short_view(self):
        chain = "".join(f"n{i} -> n{i+1}\n" for i in range(9999))
        self.base.write_text(chain)
        for hops, n in [(0, 1), (4, 5), (10000, 10000)]:
            p = self.run_cli("--compare", self.base, "--change-context", str(hops),
                             "--output-format", "changes", data=chain + 'node n9999 "End"\n')
            change = json.loads(p.stdout)
            self.assertEqual([change[k]["nodes"] for k in ("before", "after")], [n, n])
            self.assertEqual(change["nodes"][0]["id"], "n9999")
            self.assertEqual(change["edges"], [])


if __name__ == "__main__":
    unittest.main()
