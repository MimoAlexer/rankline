"""Test built-in help with only the installed Rankline executable available."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
FORMATS = ("rank", "dot", "json", "csv")
TOPICS = FORMATS + ("auto", "report", "layout", "pack", "selection", "compare", "checks", "examples")
SVG = "{http://www.w3.org/2000/svg}"


class HelpTopics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="installed rankline ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.binary = self.folder / "rankline"
        shutil.copy(BINARY, self.binary)
        self.env = dict(os.environ, HOME=tmp.name, PATH=tmp.name, PWD=tmp.name)
        # Keep an empty pipe open so any attempt to read stdin blocks. Passing
        # empty bytes or /dev/null instead would let an accidental read succeed.
        self.reader, writer = os.pipe()
        self.addCleanup(os.close, self.reader)
        self.addCleanup(os.close, writer)

    def call(self, *args, graph=None, status=0):
        source = {"stdin": self.reader} if graph is None else {"input": graph}
        p = subprocess.run([self.binary, *args], cwd=self.folder, env=self.env,
                           timeout=5, capture_output=True, **source)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(list(self.folder.iterdir()), [self.binary])
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
            self.assertTrue(p.stdout.strip())
        return p.stdout

    def test_index_and_topic_forms(self):
        index = self.call("--help")
        self.assertEqual(index, self.call("-h"))
        pages = {index}
        for topic in TOPICS:
            with self.subTest(topic=topic):
                self.assertRegex(index.decode().lower(), rf"\b{topic}\b")
                page = self.call("--help", topic)
                self.assertEqual(page, self.call("--help=" + topic))
                self.assertNotIn(page, pages)
                pages.add(page)

    def test_examples_as_printed(self):
        drawings = set()
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                lines = self.call("--help", fmt).splitlines(keepends=True)
                markers = [line.rstrip(b"\r\n") for line in lines]
                self.assertEqual(markers.count(b"Begin example"), 1)
                self.assertEqual(markers.count(b"End example"), 1)
                start, end = markers.index(b"Begin example"), markers.index(b"End example")
                graph = b"".join(lines[start + 1:end])
                self.assertTrue(graph.strip())
                args = ("--input-format", fmt)
                svg = self.call(*args, graph=graph)
                drawings.add(svg)
                root = ET.fromstring(svg)
                self.assertEqual(root.tag, SVG + "svg")
                exported = self.call(*args, "--output-format", "json", graph=graph)
                nodes = json.loads(exported)["nodes"]
                self.assertTrue(nodes)
                self.assertCountEqual([g.get("data-id") for g in root.iter(SVG + "g")
                                       if g.get("class") == "node"], [n["id"] for n in nodes])
                self.assertEqual(self.call("--input-format", "json", graph=exported), svg)
        self.assertEqual(len(drawings), 1, "Format examples should yield byte-identical SVGs")

    def test_report_walkthrough(self):
        guide = self.call("--help", "report")
        for term in (b"--output-format json", b"--report", b"--geometry", b"crossings_after",
                     b"panels[i].offset", b"checks.passed", b"[0,3,2]"):
            self.assertIn(term, guide)
        graph = b"a -> b -> c\na -> c\n"
        payload = json.loads(self.call("--output-format", "report", graph=graph))
        self.assertEqual([node["id"] for node in payload["nodes"]], list("abc"))
        self.assertEqual(payload["paths"][1], [0, 3, 2])
        self.assertIn(3, payload["layers"][1])
        self.assertIn(b"--input-format auto", self.call("--help", "auto"))

    def test_flow_walkthrough(self):
        guide = self.call("--help", "pack")
        graph = guide.split(b"printf '", 1)[1].split(b"' |", 1)[0].replace(b"\\n", b"\n")
        flags = guide.split(b"rankline ", 1)[1].splitlines()[0].decode().split()
        payload = json.loads(self.call(*flags, graph=graph))
        self.assertEqual(payload["packing"]["row_lengths"], [1, 3])
        self.assertEqual([len(t["layout"]["paths"]) for t in payload["tiles"]], [8, 1, 1, 1])
        self.assertIn(b"packing.row_lengths = [1, 3]", guide)

    def test_invalid_topics(self):
        for args in [("--help", "unknown"), ("--help=unknown",), ("--help=",)]:
            with self.subTest(args=args):
                self.call(*args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
