"""End-to-end checks for graph import, graph export and layout reports."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "rankline"
JSON = ("--input-format", "json")
OUT = "--output-format"
RANK = r'''title "Delivery 🚲"
node a "One\nTwo"
node isolated
a->b "okay" -> c
c->b "retry"
c->c
'''
GRAPH = {
    "edges": [["c", "c"], ["a", "b"], {"from": "b", "to": "c"},
              {"label": "retry", "to": "b", "from": "c"}, ["a", "b", "okay"]],
    "nodes": ["isolated", {"label": "One\nTwo", "id": "a"}, {"id": "b"}],
    "direction": "rl", "title": "Delivery 🚲",
}


class Interchange(unittest.TestCase):
    def test_raw_and_escaped_controls(self):
        for scalar in (0x7f, 0x80, 0x85, 0x9b, 0x9f):
            name = "id" + chr(scalar)
            for ascii_only in (False, True):
                source = json.dumps({"edges": [[name, name]]}, ensure_ascii=ascii_only)
                self.call(source, *JSON, "--check", "--acyclic", status=1)
                self.call(json.dumps({"nodes": ["n"], "title": name},
                                     ensure_ascii=ascii_only), *JSON, status=1)
            self.call(f'node id "{name}"\n', status=1)
            self.call(f'digraph {{ "{name}" }}', "--input-format", "dot", status=1)
        for scalar in (0x7e, 0xa0, 0x100, 0x1f4a1):
            self.call({"nodes": ["id" + chr(scalar)]}, *JSON, "--check")

    def call(self, source, *args, status=0):
        if isinstance(source, (dict, list)):
            source = json.dumps(source)
        if isinstance(source, str):
            source = source.encode()
        p = subprocess.run([BINARY, *args], input=source, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, source[:100], p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout

    def test_rank_equivalence(self):
        svg = self.call(RANK, "--direction", "rl")
        self.assertEqual(self.call(GRAPH, *JSON), svg)
        self.assertEqual(self.call(GRAPH, *JSON, OUT, "svg"), svg)
        self.assertEqual(self.call(GRAPH, *JSON, "--direction", "tb"), self.call(RANK))
        data = self.call(GRAPH, *JSON, OUT, "json")
        self.assertEqual(data, self.call(RANK, "--direction", "rl", OUT, "json"))
        self.assertEqual(json.loads(data), {
            "title": "Delivery 🚲", "direction": "rl",
            "nodes": [{"id": "a", "label": "One\nTwo"}, {"id": "b", "label": "b"},
                      {"id": "c", "label": "c"}, {"id": "isolated", "label": "isolated"}],
            "edges": [{"from": "a", "to": "b", "label": "okay"}, {"from": "b", "to": "c"},
                      {"from": "c", "to": "b", "label": "retry"}, {"from": "c", "to": "c"}],
        })

    def test_round_trips(self):
        special = 'x "quoted" & <π> \\ # 🚲'
        text = 'title: "one" / # \\ \n\t🧩'
        graph = {"title": text, "direction": "auto", "nodes": [
            {"id": special, "label": text}, "graph", "two words", "edge"],
            "edges": [["graph", special, text], [special, "two words"], ["edge", "edge"]]}
        # Exercise UTF-16 surrogate pairs, escaped solidus and literal UTF-8.
        escaped = json.dumps(graph).replace("/", r"\/")
        raw = json.dumps(graph, ensure_ascii=False)
        svg = self.call(escaped, *JSON)
        self.assertEqual(svg, self.call(raw, *JSON))
        canonical = self.call(raw, *JSON, OUT, "json")
        obj = json.loads(canonical)
        self.assertEqual(obj["title"], text)
        self.assertIn(obj["direction"], ("tb", "lr"))
        self.assertEqual({n["id"]: n["label"] for n in obj["nodes"]}[special], text)
        for fmt in ("json", "dot"):
            with self.subTest(fmt=fmt):
                exported = self.call(escaped, *JSON, OUT, fmt)
                args = ("--input-format", fmt)
                self.assertEqual(self.call(exported, *args), svg)
                self.assertEqual(self.call(exported, *args, OUT, "json"), canonical)

    def test_report_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest, report = (Path(tmp) / f for f in ("source data", "out.dot", "layout"))
            src.write_text(json.dumps(GRAPH), encoding="utf-8")
            self.assertEqual(self.call(b"", src, *JSON, OUT, "dot", "-o", dest,
                                       "--report", report), b"")
            self.assertEqual(self.call(dest.read_bytes(), "--input-format", "dot"),
                             self.call(GRAPH, *JSON))
            self.assertEqual(report.read_bytes(), self.call(GRAPH, *JSON, OUT, "report"))
            self.assertIn("layers", json.loads(report.read_bytes()))
            self.call(b"", src, *JSON, OUT, "json", "-o", src, status=1)
            self.assertEqual(json.loads(src.read_bytes()), GRAPH)

    def test_selection_export(self):
        graph = {"edges": [["a", "b b", "go"], ["b b", "c"], ["c", "b b"], ["x", "y"]]}
        for flags, expected in [(("--route", "a", "c"), graph["edges"][:2]),
                                (("--focus", "b b", "--hops", "0"), [])]:
            with self.subTest(flags=flags):
                subset = {"nodes": ["b b"], "edges": expected}
                want = self.call(subset, *JSON, OUT, "json")
                self.assertNotIn("title", json.loads(want))
                self.assertEqual(self.call(graph, *JSON, *flags, OUT, "json"), want)
                dot = self.call(graph, *JSON, *flags, OUT, "dot")
                self.assertEqual(self.call(dot, "--input-format", "dot", OUT, "json"), want)

    def test_conversion_skips_routing(self):
        edges = [[f"n{i}", f"n{i+1}"] for i in range(1151)]
        edges.extend([f"n{i}", f"n{i+1001}"] for i in range(151))
        data = {"edges": edges}
        self.call(data, *JSON, status=1)  # Would require 151,000 routing vertices.
        canonical = self.call(data, *JSON, OUT, "json")
        parsed = json.loads(canonical)
        self.assertEqual(len(parsed["nodes"]), 1152)
        self.assertEqual(len(parsed["edges"]), len(edges))
        dot = self.call(data, *JSON, OUT, "dot")
        self.assertEqual(self.call(dot, "--input-format", "dot", OUT, "json"), canonical)
        self.assertEqual(len(json.loads(self.call(data, *JSON, "--focus", "n0",
                                                 OUT, "report"))["nodes"]), 3)

    def test_limits(self):
        node = {"id": "π" * 48, "label": "π" * 1024}
        data = json.dumps({"nodes": [node]}).encode().ljust(8 * 1024 * 1024)
        self.assertEqual(json.loads(self.call(data, *JSON, OUT, "json"))["nodes"], [node])
        self.call(data + b" ", *JSON, status=1)

    def test_invalid_schema(self):
        for graph in [[], {}, {"edges": [], "nodes": []}, {"nodes": "a"}, {"edges": False},
                      {"nodes": ["a"], "title": 2}, {"nodes": ["a"], "direction": "up"},
                      {"nodes": ["a"], "extra": 1}, {"nodes": ["a", {"id": "a"}]},
                      {"edges": [["a", "b", "x"], ["a", "b", "y"]]}]:
            self.call(graph, *JSON, status=1)
        for node in ["", "π" * 49, "a\nb", "a\tb", "\0", 1, None, {}, {"id": False},
                     {"id": "a", "x": "b"}, {"id": "a", "label": ""},
                     {"id": "a", "label": "a" * 2049}, {"id": "a", "label": "a\n" * 32}]:
            self.call({"nodes": [node]}, *JSON, status=1)
        for edge in [[], ["a"], ["a", 2], ["a", "b", None], ["a", "b", "c", "d"],
                     {"from": "a"}, {"from": "a", "to": "b", "cost": 2}]:
            self.call({"edges": [edge]}, *JSON, status=1)

    def test_invalid_json(self):
        for source in ['{"nodes":["a",]}', '{"nodes":["a"]} null', '{"nodes":["a"]',
                       '{"nodes":["a"],"nodes":["b"]}', r'{"nodes":[{"id":"a","\u0069d":"b"}]}',
                       '{"edges":[{"from":"a","to":"b","to":"b"}]}', '{"nodes":["a\nb"]}',
                       r'{"nodes":["\ud800"]}', r'{"nodes":["\ud800\u00af"]}',
                       r'{"nodes":["\udfff"]}', r'{"nodes":["\uFFFE"]}', r'{"nodes":["\q"]}',
                       b'{"nodes":["\xff"]}', b'{"nodes":["\xed\xa0\x80"]}']:
            self.call(source, *JSON, status=1)

    def test_usage_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unused.json"
            for args in [(OUT,), (OUT, "yaml"), (OUT, "svg", OUT, "dot"),
                         (OUT, "report", "--report", path), ("--report", path, OUT, "report")]:
                self.call(RANK, *args, status=2)
                self.assertFalse(path.exists())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
