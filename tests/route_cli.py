"""Exercise the public route explanations through reductions and revision views."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

CLI = Path(sys.argv.pop(1)).resolve()
WEIGHTED = ("--route", "a", "t", "--weighted")
DETAILS = "--explain-route"
REPORT = ("--output-format", "report")
TIE = b'a -> c "2" -> t "3"\na -> b "1" -> c "1"\n'
UNIQUE = TIE.replace(b'"2"', b'"7"')


class RouteCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old = self.root / "old graph"
        self.old.write_bytes(TIE)
        self.report = self.root / "route data.json"

    def run_cli(self, *args, data=TIE, status=0):
        p = subprocess.run([CLI, *args], cwd=self.root, input=data, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, status, (args, p.stderr[:300]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(status or "--stats" in args), bool(p.stderr))
        return p

    def test_usage_and_bad_input(self):
        for extra in [(), ("--longest",), ("--focus", "a"), (*WEIGHTED, DETAILS),
                      (*WEIGHTED, "--output-format", "rank"), (*WEIGHTED, "--check")]:
            self.run_cli(DETAILS, *extra, status=2)
        self.report.write_bytes(b"keep this file")
        self.run_cli(DETAILS, "--route", "t", "a", "--report", self.report, status=1)
        self.assertEqual(self.report.read_bytes(), b"keep this file")

    def test_required_before_and_after_reduction(self):
        opts = (*WEIGHTED, DETAILS, "--reduce-transitive", *REPORT)
        first = json.loads(self.run_cli(*opts).stdout)
        second = json.loads(self.run_cli(*opts, "--highlight").stdout)
        self.assertEqual(first["route_analysis"]["required_nodes"], ["a", "c", "t"])
        self.assertEqual(first["route_analysis"]["required_edges"], [{"from": "c", "to": "t"}])
        self.assertEqual(first["route_analysis"]["visible_paths"], [2])
        self.assertEqual(second["route_analysis"]["required_nodes"], ["a", "b", "c", "t"])
        self.assertEqual(second["route_analysis"]["visible_paths"], [0, 1, 2])
        self.assertEqual(first["selection"]["shortest_paths"], "2")
        self.assertEqual(second["selection"]["shortest_paths"], "1")

    def test_paired_check_and_both_panels(self):
        pair = (*WEIGHTED, "--compare", self.old, "--compare-view", "both", "--highlight",
                "--direction", "auto", "--fit", "900x500", "--geometry", "--report", self.report)
        for theme in ("light", "dark", "mono"):
            out = self.run_cli(DETAILS, *pair, "--theme", theme, "--stats", data=UNIQUE)
            root = ET.fromstring(out.stdout)
            doc = json.loads(self.report.read_bytes())
            self.assertEqual(out.stderr.count(b"required on every route"), 2)
            panels = root.findall(".//{*}g[@class='revision-panel']")
            self.assertEqual(len(panels), 2)
            for index, expected in enumerate([3, 4]):
                d = doc["panels"][index]["layout"]
                self.assertEqual(len(d["route_analysis"]["required_nodes"]), expected)
                self.assertEqual(len(panels[index].findall(".//{*}rect[@class='required-outline']")), expected)
                markers = {m.get("id") for m in panels[index].findall(".//{*}marker")}
                for e in panels[index].findall(".//{*}path[@class='edge']"):
                    self.assertIn(e.get("marker-end")[5:-1], markers)
        self.run_cli(*pair, DETAILS, "--check", "--unchanged", data=UNIQUE, status=3)
        doc = json.loads(self.report.read_bytes())
        self.assertFalse(doc["checks"]["passed"])
        self.assertEqual([p["layout"]["route_analysis"]["branch_nodes"] for p in doc["panels"]], [["a"], []])

    def test_original_ids_remain_escaped(self):
        a = 'town "A" & <West>'
        b = "café #B"
        graph = f'{json.dumps(a)} -> {json.dumps(b, ensure_ascii=False)}\n'.encode()
        p = self.run_cli(DETAILS, "--route", a, b, "--report", self.report, data=graph)
        root = ET.fromstring(p.stdout)
        self.assertFalse(root.findall(".//{*}West"))
        self.assertEqual(len(root.findall(".//{*}rect[@class='required-outline']")), 2)
        info = json.loads(self.report.read_bytes())["route_analysis"]
        self.assertEqual(info["required_nodes"], [a, b])
        self.assertEqual(info["required_edges"], [{"from": a, "to": b}])


if __name__ == "__main__":
    unittest.main()
