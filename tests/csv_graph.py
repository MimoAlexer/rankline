"""Exercise Rankline CSV interchange against Python's independent CSV codec."""

import csv
import io
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
FMT, OUT = "--input-format", "--output-format"
CSV = (FMT, "csv")
HEADER = ["kind", "from", "to", "label", "direction"]
TITLE = 'Pipeline, "Δ"\n\nRelease\t& ship'
A, B, C, D, E = ' α, "left" ', "β <two>", "plain", "implicit", "isolated"
LABELS = {A: 'He said "go",\n\nor wait 🚲', B: B, C: "  keep spaces  ", D: D, E: E}
EDGES = {(A, B): 'ship, "now"', (B, A): "literal \\n and #", (B, B): "",
         (B, C): "two\n\nlines", (A, C): "", (C, D): "✓\tOK"}


def encode(rows, eol="\n", bom=False, quoted=False):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_ALL if quoted else csv.QUOTE_MINIMAL)
    writer.writerows(rows)
    text = buf.getvalue().replace("\n", eol)
    return text.encode("utf-8-sig" if bom else "utf-8")


def decode(data):
    # Universal newline handling normalizes embedded line endings as well.
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline=None), strict=True))


def full_rows(direction="rl"):
    rows = [["graph", "", "", TITLE, direction]]
    rows += [["node", v, "", "" if v == label else label, ""] for v, label in LABELS.items()
             if v != D]
    rows += [["edge", a, b, label, ""] for (a, b), label in EDGES.items()]
    rows += [["edge", A, B, "", ""], ["edge", C, D, EDGES[C, D], ""]]
    return rows


def expected():
    nodes = [{"id": v, "label": LABELS[v]} for v in sorted(LABELS)]
    edges = []
    for (a, b), label in sorted(EDGES.items()):
        edge = {"from": a, "to": b}
        if label:
            edge["label"] = label
        edges.append(edge)
    return dict(title=TITLE, direction="rl", nodes=nodes, edges=edges)


class CsvGraph(unittest.TestCase):
    def call(self, data, *args, status=0):
        if isinstance(data, str):
            data = data.encode()
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, data[:100], p.stderr[:400]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout

    def parse(self, data, *args):
        return json.loads(self.call(data, *CSV, *args, OUT, "json"))

    def test_complete_graph_and_canonical_order(self):
        data = encode([HEADER, *full_rows()])
        self.assertEqual(self.parse(data), expected())
        exported = self.call(data, *CSV, OUT, "csv")
        rows = decode(exported)
        self.assertEqual(rows[:2], [HEADER, ["graph", "", "", TITLE, "rl"]])
        nodes = rows[2:2+len(LABELS)]
        self.assertEqual([r[1] for r in nodes], sorted(LABELS))
        for kind, name, target, label, direction in nodes:
            self.assertEqual((kind, target, direction), ("node", "", ""))
            self.assertEqual(label or name, LABELS[name])
        self.assertEqual(rows[2+len(nodes):], [["edge", a, b, t, ""] for (a, b), t in sorted(EDGES.items())])
        self.assertEqual(self.parse(exported), expected())
        self.assertEqual(self.call(exported, *CSV, OUT, "csv"), exported)
        for fmt in ("dot", "json"):
            via = self.call(data, *CSV, OUT, fmt)
            self.assertEqual(self.call(via, FMT, fmt, OUT, "csv"), exported)
            self.assertEqual(self.call(via, FMT, fmt), self.call(data, *CSV))

        for seed, eol in enumerate(("\r\n", "\r", "\n")):
            rows = full_rows()
            random.Random(seed).shuffle(rows)
            header = ["target", "direction", "label", "kind", "source"]
            permuted = [[r[2], r[4], r[3], r[0], r[1]] for r in rows]
            variant = encode([[], header, [], *permuted, []], eol, bom=True, quoted=True)
            self.assertEqual(self.call(variant, *CSV, OUT, "csv"), exported)

    def test_edge_lists_and_whitespace(self):
        short = b'from,to\r a,a \ra , a\r a,a '
        doc = self.parse(short)
        self.assertEqual(doc["direction"], "tb")
        self.assertEqual(doc["edges"], [{"from": " a", "to": "a "}, {"from": "a ", "to": " a"}])
        self.assertEqual(self.call(short, *CSV, OUT, "csv"),
                         self.call(b"source,target\n a,a \na , a\n", *CSV, OUT, "csv"))
        # Leading/trailing spaces are data, including unquoted fields.
        rows = [["label", "target", "source"], ["", B, A], ["  X, Y  ", B, A], [], [" ", B, B]]
        self.assertEqual(self.parse(encode(rows))["edges"],
                         [{"from": A, "to": B, "label": "  X, Y  "},
                          {"from": B, "to": B, "label": " "}])
        quoted = 'from,to,label\na,b,"a ""quote""\n\nend"'
        self.assertEqual(self.parse(quoted)["edges"][0]["label"], 'a "quote"\n\nend')
        self.assertEqual(self.parse("to,from,kind\n,alone,node")["edges"], [])

    def test_directions_and_filters(self):
        for value in ("tb", "bt", "lr", "rl", "", "auto"):
            data = encode([HEADER, *full_rows(value)])
            direction = self.parse(data)["direction"]
            if value == "auto":
                self.assertIn(direction, ("tb", "lr"))
                self.assertEqual(decode(self.call(data, *CSV, OUT, "csv"))[1][-1], direction)
            else:
                self.assertEqual(direction, value or "tb")
            self.assertEqual(self.parse(data, "--direction", "bt")["direction"], "bt")

        data = encode([HEADER, *full_rows()])
        for flags in [("--focus", B, "--hops", "0"), ("--route", A, D),
                      ("--reduce-transitive",), ("--collapse-cycles",)]:
            with self.subTest(flags=flags):
                subset = self.call(data, *CSV, *flags, OUT, "csv")
                want = self.call(json.dumps(expected()), FMT, "json", *flags, OUT, "json")
                self.assertEqual(self.parse(subset), json.loads(want))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "layout.json"
            exported = self.call(data, *CSV, OUT, "csv", "--report", path)
            self.assertEqual(path.read_bytes(), self.call(data, *CSV, OUT, "report"))
            self.assertEqual(self.parse(exported), expected())

    def test_unicode_and_limits(self):
        for text in ("~\u00a0π🌱\t", "π"*1024, '"'*2048, "🙂"*512, "x\n"*31 + "y"):
            raw = encode([["from", "to", "label"], ["π"*48, "b", text]], eol="\r\n")
            self.assertEqual(self.parse(raw)["edges"][0]["label"], text)
        for text in ("π"*1024+"a", "x\n"*32, "🌱"*513):
            for record in (["graph", "", "", text, ""], ["node", "n", "", text, ""],
                           ["edge", "a", "b", text, ""]):
                bad = encode([HEADER, record, ["node", "z", "", "", ""]])
                self.call(bad, *CSV, status=1)
        for byte in (b"\0", b"\x01", b"\x1f", b"\x7f", b"\xc2\x80", b"\xc2\x85", b"\xc2\x9f",
                     b"\xcc", b"\xc0\xaf", b"\xed\xa0\x80", b"\xef\xbf\xbf", b"\xf4\x90\x80\x80"):
            self.call(b'from,to,label\na,b,"' + byte + b'"', *CSV, status=1)
        for name in ("", "π"*49, "bad\tid", "bad\nid"):
            self.call(encode([["from", "to"], [name, "x"]]), *CSV, status=1)

    def test_invalid_input(self):
        for header in ["From,to", "from, to", "from", "from,dest", "to,target", "from,to,x",
                       "from,to,source", "from,to,target", "from,to,label,label", "from,to,"]:
            fields = ",".join(["x"] * (header.count(",")+1))
            self.call(header + "\n" + fields, *CSV, status=1)
        for bad in ["", "from,to", "from,to\na", "from,to\na,b,", "from,to\na,", "from,to\n,b",
                    'from,to\n"a,b', 'from,to\na"b,c', 'from,to\n"a" ,b', 'from,to\na,"b"c',
                    "from,to,label\na,b,one\na,b,two"]:
            self.call(bad, *CSV, status=1)
        for bad in ["unknown,a,b,,", ",a,b,,", "node,a,b,,", "node,a,,,rl", "node,,,,",
                    "graph,a,,,", "graph,,b,,", "graph,,,,south", "edge,a,b,,tb", "edge,a,,,",
                    "node,a,,foo,\nnode,a,,foo,", "graph,,,,\ngraph,,,,"]:
            with self.subTest(record=bad):
                self.call("kind,from,to,label,direction\nnode,z,,,\n" + bad, *CSV, status=1)

    def test_invalid_modes(self):
        for args in [("--check",), ("--theme", "dark"), ("--transparent",)]:
            self.call("a->b", OUT, "csv", *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
