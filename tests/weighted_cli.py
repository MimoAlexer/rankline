"""Exercise weighted routing across file formats, checks and input errors."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
WEIGHT = "--weighted"
ROUTE = ("--route", "s", "t")
QUERY = (*ROUTE, WEIGHT)
OUT = "--output-format"
REPORT = (OUT, "report")
GRAPH = '''title "Tickets & rides"
node a "Gate <Δ>"
s -> t "90"
s -> a "0002" -> t
s -> b -> c -> t "1"
outside -> outside "0001"
'''.encode()
KEPT = {("s", "a"), ("a", "t"), ("s", "b"), ("b", "c"), ("c", "t")}


class WeightedCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.graph, self.svg, self.report = (self.folder / name for name in
                                             ("route.rank", "result.svg", "route data.json"))
        self.graph.write_bytes(GRAPH)
        self.svg.write_bytes(b"prior image")
        self.report.write_bytes(b"prior report")
        self.files = ("-o", self.svg, "--report", self.report)

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.folder.iterdir()}

    def cli(self, *args, data=GRAPH, status=0):
        if status in (1, 2):
            before = self.snapshot()
        p = subprocess.run([BINARY, *args], cwd=self.folder, input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args or "-o" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args), p.stderr[:500])
        if status in (1, 2):
            self.assertEqual(self.snapshot(), before)
        self.assertFalse(list(self.folder.glob(".rankline-*")))
        return p

    def document(self, *args, **kwargs):
        return json.loads(self.cli(*args, *REPORT, **kwargs).stdout)

    def test_tied_costs_and_default_hops(self):
        plain = self.document(*ROUTE)
        self.assertEqual(plain["selection"]["distance"], 1)
        self.assertNotIn("cost_model", plain["selection"])
        self.assertEqual([n["id"] for n in plain["nodes"]], ["s", "t"])
        self.assertEqual(plain["edge_labels"][0]["text"], "90")
        doc = self.document(*QUERY)
        self.assertEqual(doc["selection"], dict(mode="route", start="s", target="t",
                         original_nodes=6, original_edges=7, cost_model="edge_labels",
                         distance=3, min_hops=2, max_hops=3, shortest_paths="2"))
        names = [n["id"] for n in doc["nodes"]]
        labels = {(names[p[0]], names[p[-1]]): label and label["text"]
                  for p, label in zip(doc["paths"], doc["edge_labels"])}
        self.assertEqual(set(labels), KEPT)
        self.assertEqual(labels["s", "a"], "0002")
        self.assertIsNone(labels["a", "t"])

    def test_conversions(self):
        self.cli(self.graph, WEIGHT, *ROUTE, *self.files)
        svg = self.svg.read_bytes()
        report = self.report.read_bytes()
        graph = self.cli(*QUERY, OUT, "json").stdout
        for fmt in ("rank", "json", "csv", "dot"):
            with self.subTest(fmt=fmt):
                raw = self.cli(OUT, fmt).stdout
                args = ("--input-format", fmt, *QUERY)
                self.assertEqual(self.cli(*args, data=raw).stdout, svg)
                self.assertEqual(self.cli(*args, *REPORT, data=raw).stdout, report)
                self.assertEqual(self.cli(*args, OUT, "json", data=raw).stdout, graph)

    def test_highlight_and_check(self):
        p = self.cli(*QUERY, "--highlight", "--stats", "--report", self.report)
        doc = json.loads(self.report.read_bytes())
        self.assertIn(b"total cost 3", p.stderr)
        self.assertIn(b"hops 2..3", p.stderr)
        svg = ET.fromstring(p.stdout)
        self.assertIn("cost 3 and use 2 to 3 links", svg.findtext("{*}desc"))
        self.assertEqual(doc["selection"], self.document(*QUERY)["selection"])
        self.assertEqual(doc["nodes"], self.document()["nodes"])
        edges = {(e.get("data-from"), e.get("data-to")): e.get("data-highlight")
                 for e in svg.findall(".//{*}path[@class='edge']")}
        self.assertEqual(edges, {edge: "true" if edge in KEPT else "false"
                                 for edge in KEPT | {("s", "t"), ("outside", "outside")}})
        args = (*QUERY, "--check", "--acyclic", "--report", self.report)
        self.cli(*args)
        self.assertTrue(json.loads(self.report.read_bytes())["checks"]["passed"])
        self.cli(*args, "--highlight", status=3)
        checked = json.loads(self.report.read_bytes())
        self.assertFalse(checked["checks"]["passed"])
        self.assertEqual(checked["selection"], doc["selection"])

    def test_limits(self):
        # A full-length decimal label can represent the maximum valid cost.
        big = "0"*2038 + "1000000000"
        data = (f's -> p "{big}"' + ' -> q "1000000000" -> r "1000000000"'
                ' -> u "1000000000" -> t "1000000000"').encode()
        choice = self.document(*QUERY, data=data)["selection"]
        self.assertEqual(choice["distance"], 5_000_000_000)
        self.assertEqual((choice["min_hops"], choice["max_hops"], choice["shortest_paths"]), (5, 5, "1"))
        self.cli(*QUERY, data=b"s->p\nt->q", status=1)
        self.cli(*QUERY, data=b"s->p", status=1)

    def test_bad_costs_even_outside_route(self):
        for bad in ("0", "000", "-1", "+2", " 4", "4 ", "2.0", "2e3", "0x10", "1_0",
                    "1\t2", "3\n", "６", "٣", "1000000001", str(2**64+1), "9"*2048):
            with self.subTest(value=bad[:25]):
                line = '"Far #7" -> "Return Ω" ' + json.dumps(bad, ensure_ascii=False)
                data = GRAPH + line.encode()
                err = self.cli(*QUERY, *self.files, data=data, status=1).stderr
                for name in ("Far #7", "Return Ω"):
                    self.assertIn(name.encode(), err)
        data = GRAPH + b'foo -> bar "free"'
        self.cli(*ROUTE, data=data)
        self.cli(WEIGHT, "--route", "s", "s", "--check", data=data, status=1)
        self.cli(*QUERY, "--highlight", *self.files, data=data, status=1)
        self.graph.write_bytes(data)
        self.cli(*QUERY, "--compare", self.graph, "--compare-view", "both", *self.files, status=1)

    def test_usage_and_aliases(self):
        for args in [(), ("--focus", "s"), ("--longest",), ("--route", "s"),
                     QUERY, (*ROUTE, "--walk", "out"), (*ROUTE, "--hops", "2")]:
            self.cli(WEIGHT, *args, status=2)
        alias = self.folder / "graph link"
        os.link(self.graph, alias)
        for flag in ("-o", "--report"):
            self.cli(self.graph, *QUERY, flag, alias, status=1)
        self.cli(*QUERY, "-o", self.svg, "--report", self.svg, status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
