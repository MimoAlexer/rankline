"""Exercise the DOT importer through the same binary and output paths as native input."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
DOT = ("--input-format", "dot")

WORKFLOW = r'''StRiCt DiGrApH "Internal name" {
    # Comments may contain tokens like } and ->
    graph [label="R&D #π", rankdir=LR]
    node [shape=box, fontname="Demo"] edge [color=red]
    spare; a [style=filled][label="Fetch /*data*/ // #"] // real comment
    a -> /* a comment
             across lines */ b -> c [color=blue][label="pass"];
    c -> b [label="retry\n\"x\"\\y\t✓"]
    c -> c; a -> c
    a [label="Fetch /*data*/ // #"]; a -> b [label="pass"]
}'''
NATIVE = r'''title "R&D #π"
node a "Fetch /*data*/ // #"
node spare
a -> b "pass" -> c "pass"
c -> b "retry\n\"x\"\\y\t✓"
a -> c
c -> c
'''


class DotImport(unittest.TestCase):
    def render(self, source, *args, status=0):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "layout.json"
            data = source.encode() if isinstance(source, str) else source
            p = subprocess.run([BINARY, *args, "--report", path], input=data,
                               capture_output=True, timeout=10)
            self.assertEqual(p.returncode, status, (source, args, p.stderr[:500]))
            if status:
                self.assertTrue(p.stderr.strip())
                self.assertEqual(p.stdout, b"")
                self.assertFalse(path.exists())
                return
            self.assertEqual(p.stderr, b"")
            return p.stdout, path.read_bytes()

    def test_native_equivalence(self):
        expected = self.render(NATIVE, "--direction", "lr")
        self.assertEqual(self.render(NATIVE, "--input-format", "rank", "--direction", "lr"),
                         expected)
        self.assertEqual(self.render(WORKFLOW, *DOT), expected)
        self.assertEqual(self.render("digraph ignored { a->b; b; c }", *DOT),
                         self.render("node c\na->b"))
        self.render(WORKFLOW, status=1)
        self.render(NATIVE, *DOT, status=1)
        self.render("a->b", "--input-format", "xml", status=2)

    def test_rankdir_and_override(self):
        native = 'title "Flow"\na->b->c'
        for direction in ("TB", "BT", "LR", "RL"):
            with self.subTest(direction=direction):
                dot = f'digraph {{ label="Flow"; rankdir={direction}; a->b->c }}'
                self.assertEqual(self.render(dot, *DOT),
                                 self.render(native, "--direction", direction.lower()))
        for override in ("tb", "rl", "auto"):
            self.assertEqual(self.render(WORKFLOW, "--direction", override, *DOT),
                             self.render(NATIVE, "--direction", override))

    def test_literal_ids(self):
        ids = ['A <script/> & "B" π', "42", "3.5", "two words"]
        dot = f'digraph {{ {json.dumps(ids[0], ensure_ascii=False)} -> 42 -> 3.5 -> "two words" }}'
        data, raw = self.render(dot, *DOT)
        root, report = ET.fromstring(data), json.loads(raw)
        self.assertFalse(list(root.iter(SVG + "script")))
        self.assertEqual(report["title"], "")
        self.assertEqual([n["id"] for n in report["nodes"]], sorted(ids))
        nodes = {g.get("data-id"): g.findtext(SVG + "title")
                 for g in root.iter(SVG + "g") if g.get("class") == "node"}
        self.assertEqual(nodes, {name: name for name in ids})
        edges = [(e.get("data-from"), e.get("data-to"))
                 for e in root.iter(SVG + "path") if e.get("class") == "edge"]
        self.assertCountEqual(edges, zip(ids, ids[1:]))

    def test_reject_unsupported(self):
        for body in ["a -- b", "subgraph cluster { a -> b }", "a:port -> b",
                     "a [label=<b>]", 'node [label="default"] a',
                     'edge [label="default"] a -> b', "a [unknown=7]",
                     "a->b [unknown=8]", "rankdir=sideways; a",
                     "graph [rankdir=auto]; a", 'a [label="x"]; a [label="y"]',
                     'a->b [label="x"]; a->b [label="y"]']:
            with self.subTest(body=body):
                self.render(f"digraph {{ {body} }}", *DOT, status=1)

    def test_input_expansion_and_id_limits(self):
        # A single chain label is applied to every edge. Bound its expanded
        # size even when the physical DOT input itself is relatively small.
        nodes = " -> ".join(f"n{i}" for i in range(4098))
        data = 'digraph { ' + nodes + ' [label="' + 'x'*2048 + '"] }'
        self.render(data, *DOT, status=1)
        for bad in ['""', '"i\\nd"', '"i\\td"', '"' + 'a'*97 + '"']:
            self.render(f"digraph {{ {bad} -> end }}", *DOT, status=1)

    def test_reject_malformed(self):
        for source in ["graph { a -- b }", "digraph {}", "digraph { a -> }",
                       "digraph { a", "digraph { a } trailing", "digraph { a /* }",
                       'digraph { a [label="open] }', "digraph { a [label=] }",
                       r'digraph { a [label="\q"] }', b'digraph { a [label="\xff"] }']:
            with self.subTest(source=source):
                self.render(source, *DOT, status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
