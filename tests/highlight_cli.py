"""Exercise highlighting where filters interact with other CLI features."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


CLI = Path(sys.argv.pop(1)).resolve()
EXAMPLES = CLI.parent / "examples"
PAIRED = (EXAMPLES / "restoration-next.rank", "--compare", EXAMPLES / "restoration.rank",
          "--compare-view", "both")
REPORT = ("--output-format", "report")
QUERY = ("--change-context", "1")


class Highlights(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.report = self.root / "data file.json"

    def cli(self, *args, status=0, data=b""):
        p = subprocess.run([CLI, *args], cwd=self.root, input=data, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr), bool(status or "--stats" in args))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        return p

    def document(self, *flags):
        return json.loads(self.cli(*flags, *REPORT).stdout)

    def test_usage(self):
        for args in [(), ("--stats",), ("--focus", "a", "--highlight"),
                     ("--longest", "--output-format", "order"),
                     ("--route", "a", "b", "--output-format", "json"),
                     (*PAIRED, *QUERY, "--output-format", "changes")]:
            self.cli("--highlight", *args, status=2)

    def test_whole_graph_checks(self):
        query = (EXAMPLES / "transit.rank", "--route", "market", "bridge")
        checks = ("--check", "--acyclic", "--report", self.report)
        for extra in ((), ("--collapse-cycles",)):
            self.cli(*query, *checks, *extra)
            self.assertTrue(json.loads(self.report.read_bytes())["checks"]["passed"])
            self.cli(*query, "--highlight", *checks, *extra, status=3)
            doc = json.loads(self.report.read_bytes())
            self.assertFalse(doc["checks"]["passed"])
            self.assertEqual(len(doc["checks"]["cycles"]), 2)
            self.assertEqual(doc["selection"]["distance"], 1)

    def test_removing_shortcuts_precedes_highlight(self):
        source = EXAMPLES / "dependencies.rank"
        query = ("--route", "spec", "ship", "--highlight")
        self.assertEqual(self.document(source, *query)["selection"]["distance"], 1)
        flags = (source, "--reduce-transitive", "--collapse-cycles", "--geometry")
        full = self.document(*flags)
        marked = self.document(*flags, *query)
        chosen = marked.pop("highlight")
        self.assertEqual(marked.pop("selection")["distance"], 4)
        self.assertEqual([len(chosen[k]) for k in ("nodes", "paths", "original_nodes", "original_edges")],
                         [5, 4, 5, 4])
        self.assertEqual(full, marked)
        protected = self.document(*flags, *query, "--keep-labeled")
        self.assertEqual(protected["selection"]["distance"], 1)
        self.assertEqual(len(protected["highlight"]["paths"]), 1)

    def test_weighted_ties_and_reduction_order(self):
        graph = b'a -> c "2"\na -> b "1" -> c "1"\n'
        flags = ("--route", "a", "c", "--weighted", "--reduce-transitive", *REPORT)
        plain = json.loads(self.cli(*flags, data=graph).stdout)
        kept = json.loads(self.cli(*flags, "--keep-labeled", data=graph).stdout)
        marked = json.loads(self.cli(*flags, "--highlight", data=graph).stdout)
        self.assertEqual([p["selection"]["distance"] for p in (plain, kept, marked)], [2, 2, 2])
        self.assertEqual([p["selection"]["shortest_paths"] for p in (plain, kept, marked)], ["2", "2", "1"])
        self.assertEqual([len(p["paths"]) for p in (plain, kept, marked)], [2, 3, 2])
        self.assertEqual(marked["highlight"]["paths"], [0, 1])

    def test_context_overlay_and_revision_status(self):
        opts = (*PAIRED, "--fit", "960x600", "--direction", "auto", "--geometry", "--align-order")
        full = self.document(*opts)
        for theme in ("light", "dark", "mono"):
            p = self.cli(*opts, *QUERY, "--highlight", "--theme", theme, "--stats",
                         "--explain-crossings", "--report", self.report)
            self.assertEqual(p.stderr.count(b"highlighted "), 2)
            svg = ET.fromstring(p.stdout)
            panels = svg.findall(".//{*}g[@class='revision-panel']")
            self.assertEqual(len(panels), 2)
            self.assertFalse(svg.findall(".//{*}text[@class='change-context']"))
            doc = json.loads(self.report.read_bytes())
            self.assertEqual(doc["comparison"], full["comparison"])
            self.assertEqual(doc["order_comparison"], full["order_comparison"])
            for i, panel in enumerate(panels):
                d = doc["panels"][i]["layout"]
                self.assertEqual(d["geometry"], full["panels"][i]["layout"]["geometry"])
                self.assertEqual(d["selection"]["mode"], "changes")
                self.assertEqual(len(d["highlight"]["nodes"]), 4+i)
                self.assertEqual(len(d["highlight"]["paths"]), 3+i)
                for kind, expected in [("node", 4+i), ("edge", 3+i)]:
                    objects = panel.findall(f".//{{*}}*[@class='{kind}']")
                    self.assertEqual(len(objects), doc["comparison"][("before","after")[i]][kind+"s"])
                    self.assertEqual(sum(e.get("data-highlight") == "true" for e in objects), expected)
                    for obj in objects:
                        self.assertIn(obj.get("data-highlight"), ("true", "false"))
                        if obj.get("data-change") != "unchanged":
                            self.assertEqual(obj.get("data-highlight"), "true")

    def test_direction_theme_and_exports(self):
        source = EXAMPLES / "transit.rank"
        query = ("--route", "west", "gate", "--highlight")
        for direction in ("lr", "rl", "tb", "bt", "auto"):
            for theme in ("light", "dark", "mono"):
                flags = ("--direction", direction, "--theme", theme, "--transparent")
                root = ET.fromstring(self.cli(source, *query, *flags).stdout)
                self.assertIn("Highlighted 6 nodes and 7 directed links", root.findtext("{*}desc"))
                self.assertEqual(len(root.findall(".//{*}path[@class='edge'][@data-highlight='true']")), 7)
                markers = {e.get("id") for e in root.findall(".//{*}marker")}
                for path in root.findall(".//{*}path[@class='edge']"):
                    self.assertIn(path.get("marker-end")[5:-1], markers)
        for fmt in ("order", "dot", "rank", "csv", "json"):
            args = (source, "--output-format", fmt)
            p = self.cli(*args, *query, "--report", self.report)
            self.assertEqual(p.stdout, self.cli(*args).stdout)
            self.assertEqual(len(json.loads(self.report.read_bytes())["highlight"]["paths"]), 7)


if __name__ == "__main__":
    unittest.main()
