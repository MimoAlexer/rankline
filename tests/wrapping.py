"""Black-box checks for Rankline's visual line wrapping and label placement."""

from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
REPORT = ("--geometry", "--output-format", "report")
MIXED = r'''title "Review & deploy <Δ>\nKeeping this heading readable"
node a "a   few words\n\nand\tmore  "
node b "abcdefghijklmno 🤝🏽"
node c "東京/大阪/京都 and back"
a -> b "First stage & test" -> c "Second-stage"
c -> b "feedback <again>"
c -> c "retry\nuntil done"
c -> d -> e "finish and submit"
a -> e "a/long/path/with/many/steps"
e -> e "review 👩🏽‍🔧 tasks"
'''


class Wrapping(unittest.TestCase):
    def call(self, graph, *args, status=0):
        p = subprocess.run([BINARY, *args], input=graph.encode(), capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout

    def sample(self, text, width=8):
        quoted = json.dumps(text, ensure_ascii=False)
        graph = f'title {quoted}\nnode a {quoted}\na -> b {quoted}\n'
        args = () if width is None else ("--wrap", str(width))
        doc = json.loads(self.call(graph, *REPORT, *args))
        self.assertEqual(doc["title"], text)
        self.assertEqual(doc["nodes"][0]["label"], text)
        self.assertEqual(doc["edge_labels"][0]["text"], text)
        geo = doc["geometry"]
        return geo["node_lines"][0], geo["edges"][0]["label_lines"], geo["title_lines"]

    def test_defaults_and_hard_wrap(self):
        word = "X" * 121

        def chunks(n):
            return [word[i:i+n] for i in range(0, len(word), n)]

        for width in (None, 8, 19, 120):
            with self.subTest(width=width):
                node, edge, title = self.sample(word, width)
                self.assertEqual(node, chunks(width or 34))
                self.assertEqual(edge, chunks(width or 26))
                self.assertEqual(title, chunks(52))

    def test_breaks_and_whitespace(self):
        for text, expected in [
            ("a b cdefgh", ["a b ", "cdefgh"]),
            ("abc/defgh", ["abc/", "defgh"]),
            ("abc-defgh", ["abc-", "defgh"]),
            ("ab\tcde", ["ab    ", "cde"]),
            (" one  \n\nfoo\t \n", [" one  ", "", "foo     ", ""]),
            ("12345678\nabcdefghi", ["12345678", "abcdefgh", "i"]),
            ("東京大阪京都", ["東京大阪", "京都"]),
        ]:
            with self.subTest(text=text):
                node, edge, _ = self.sample(text)
                self.assertEqual(node, expected)
                self.assertEqual(edge, expected)

    def test_joined_characters(self):
        # Shift each group over the eight-column boundary. A whole group can
        # occupy one line by itself even if it is wider than the target.
        for groups in [("e\u0301",), ("👍🏽",), ("👩🏽‍🔧",), ("🇨🇦", "🇺🇳"),
                       ("👨‍👩‍👧‍👦‍👦",)]:
            for n in (5, 6, 7, 8):
                text = "x" * n + "".join(groups) + "z" * 9
                with self.subTest(text=text):
                    node, edge, _ = self.sample(text)
                    for lines in (node, edge):
                        self.assertEqual("".join(lines), text)
                        self.assertGreater(len(lines), 1)
                        for group in groups:
                            self.assertTrue(any(group in line for line in lines), lines)

    def compare_labels(self, doc, svg):
        geo = doc["geometry"]
        ids = [node["id"] for node in doc["nodes"]]
        expected = dict(zip(ids, geo["node_lines"]))
        for path, edge, tag in zip(doc["paths"], geo["edges"], doc["edge_labels"]):
            if tag:
                expected[ids[path[0]], ids[path[-1]]] = edge["label_lines"]
        actual = {}
        boxes = []
        for g in ET.fromstring(svg).iter(SVG + "g"):
            if g.get("class") == "node":
                key = g.attrib["data-id"]
            elif g.get("class") == "edge-label":
                key = g.attrib["data-from"], g.attrib["data-to"]
            else:
                continue
            actual[key] = [t.text or "" for t in g.findall(SVG + "text")]
            r = g.find(SVG + "rect")
            boxes.append([int(r.attrib[k]) for k in ("x", "y", "width", "height")])
        self.assertEqual(actual, expected)
        self.assertEqual(actual["a"], ["a   few ", "words", "", "and    ", "more  "])
        self.assertEqual(actual["a", "e"], ["a/long/", "path/", "with/", "many/", "steps"])
        self.assertCountEqual(boxes, [n["bounds"] for n in doc["nodes"]] +
                              [t["bounds"] for t in doc["edge_labels"] if t])
        for x, y, w, h in boxes:
            self.assertTrue(0 <= x < x+w <= doc["canvas"]["width"])
            self.assertTrue(0 <= y < y+h <= doc["canvas"]["height"])
        for (x, y, w, h), (u, v, a, b) in combinations(boxes, 2):
            self.assertTrue(x+w <= u or u+a <= x or y+h <= v or v+b <= y,
                            ((x, y, w, h), (u, v, a, b)))

    def test_fitted_labels_and_order(self):
        shuffled = "\n".join(reversed(MIXED.splitlines())) + "\n"
        for direction in ("tb", "bt", "lr", "rl", "auto"):
            with self.subTest(direction=direction):
                args = ("--wrap", "8", "--direction", direction, "--fit", "919x341")
                report = self.call(MIXED, *args, *REPORT)
                svg = self.call(MIXED, *args)
                self.assertEqual(report, self.call(shuffled, *args, *REPORT))
                self.assertEqual(svg, self.call(shuffled, *args))
                self.compare_labels(json.loads(report), svg)

    def test_graph_exports(self):
        for fmt in ("rank", "json", "csv", "dot"):
            with self.subTest(fmt=fmt):
                args = ("--direction", "rl", "--output-format", fmt)
                self.assertEqual(self.call(MIXED, *args), self.call(MIXED, *args, "--wrap", "8"))

    def test_usage(self):
        for args in [(), ("",), ("7",), ("121",), ("-1",), ("8.1",), ("9px",),
                     ("9" * 30,), ("8", "--wrap", "8")]:
            with self.subTest(args=args):
                self.call(MIXED, "--wrap", *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
