"""Check order-file input and snapshots independently of the crossing solver."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "rankline"
FILE, OUT = "--order-file", "--output-format"
ORDER, REPORT = (OUT, "order"), (OUT, "report")
GRAPH = b"a->x\nb->y\nc->x\n"
ID = r'(?:[A-Za-z_][A-Za-z0-9_.-]*|"(?:[^"\\]|\\["\\])+")'
PAIR = re.compile(rf'\s*({ID})\s*<\s*({ID})\s*(?:#.*)?')


def visible(doc, keep=None):
    names = [n["id"] for n in doc["nodes"]]
    return [[names[i] for i in row if i < len(names) and (keep is None or names[i] in keep)]
            for row in doc["layers"]]


class OrderFile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rules = Path(tmp.name) / "layer rules.txt"
        self.report = Path(tmp.name) / "layout.json"
        self.primary = Path(tmp.name) / "snapshot"
        self.rules.write_bytes(b"b<a")
        self.args = (FILE, self.rules)

    def cli(self, *args, data=GRAPH, status=0, **streams):
        p = subprocess.run([BINARY, *args], input=data, timeout=15,
                           stdout=streams.pop("stdout", subprocess.PIPE),
                           stderr=streams.pop("stderr", subprocess.PIPE), **streams)
        self.assertEqual(p.returncode, status, (args, (p.stderr or b"")[:400]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        if p.stderr is not None:
            self.assertEqual(bool(p.stderr.strip()), bool(status), p.stderr[:400])
        return p.stderr if status else p.stdout

    def pairs(self, data):
        result = []
        for line in data.decode().split("\n"):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = PAIR.fullmatch(line)
            self.assertIsNotNone(match, line)
            result.append(tuple(json.loads(s) if s.startswith('"') else s for s in match.groups()))
        return result

    def test_chains_and_combined_rules(self):
        graph = GRAPH + b'"c d" -> y\n'
        self.rules.write_bytes(b'\xef\xbb\xbf# order\r\n\t\r\nb<a\t< "c d" # group\r\nb < a')
        combined = (*self.args, "--before", "c", "b")
        expected = ("--before", "a", "c d", "--before", "b", "a", "--before", "c", "b")
        for fmt in (REPORT, ORDER, ()):
            self.assertEqual(self.cli(*combined, *fmt, data=graph), self.cli(*fmt, *expected, data=graph))
        self.cli(*combined, "--check", "--report", self.report, data=graph)
        self.assertEqual(visible(json.loads(self.report.read_bytes()))[0], ["c", "b", "a", "c d"])
        self.cli(*self.args, "--before", "a", "b", data=graph, status=1)
        self.rules.write_bytes(b"b<a\nx<y")
        self.cli(*self.args, "--check", "--max-crossings", "0", "--report", self.report, status=3)
        self.assertGreater(json.loads(self.report.read_bytes())["crossings_after"], 0)
        for empty in (b"", b" \n # notes\n"):
            self.rules.write_bytes(empty)
            self.assertEqual(self.cli(*self.args), self.cli())

    def test_snapshot_and_replay(self):
        sources = ["node", "003", "has < sign", "# hash", 'a"b\\c', "a->b", "🌱"*24, "end-"]
        lines = [f'{json.dumps(s, ensure_ascii=False)} -> m{i%2}' for i, s in enumerate(sources)]
        lines += ["m0 -> sink", "m1 -> sink", "node -> sink", "m0 -> z -> m0"]
        graph = "\n".join(lines).encode()
        flags = ("--before", "node", "003", *ORDER)
        snap = self.cli(*flags, "--report", self.report, data=graph)
        doc = json.loads(self.report.read_bytes())
        rows = visible(doc)
        self.assertGreater(sum(map(len, doc["layers"])), len(doc["nodes"]))
        self.assertCountEqual(self.pairs(snap), [pair for row in rows for pair in zip(row, row[1:])])
        self.assertEqual(snap, self.cli(*flags, data="\n".join(reversed(lines)).encode()))
        self.rules.write_bytes(snap)
        self.assertEqual(snap, self.cli(*self.args, *ORDER, data=graph))
        grown = graph + b"\nextra -> m1\nextra -> m2 -> sink\n"
        old = {n["id"] for n in doc["nodes"]}
        for direction in ("tb", "bt", "lr", "rl"):
            args = (*self.args, "--direction", direction, *REPORT)
            self.assertEqual(visible(json.loads(self.cli(*args, data=grown)), old), rows)
        self.assertEqual(self.pairs(self.cli(*ORDER, data=b"a->b->c")), [])

    def test_visible_ids(self):
        graph = b"s->a->t\ns->b->t\na->z->a\nz->t\nnode hidden\n"
        args = (*self.args, "--focus", "s", "--walk", "out", "--hops", "2", *ORDER)
        self.assertEqual(self.pairs(self.cli(*args, data=graph)), [("b", "a"), ("a", "z")])
        self.assertEqual(self.pairs(self.cli(*args, "--collapse-cycles", data=graph)), [("b", "a")])
        for rule in (b"hidden<s", b"z<a"):
            self.rules.write_bytes(rule)
            self.cli(*args, data=graph, status=1)
        self.rules.write_bytes(b"b<z")
        self.cli(*args, "--collapse-cycles", data=graph, status=1)

    def test_limits(self):
        for full, excess in [(b"b<a#" + b"x"*65532, b"x"),
                             ((b"#" + b"x"*65534 + b"\n")*128, b"#"),
                             (b"b<a\n"*50000, b"b<a")]:
            self.rules.write_bytes(full)
            self.cli(*self.args, "--check")
            self.rules.write_bytes(full + excess)
            self.cli(*self.args, "--check", status=1)

        for identifier in ("a"*97, '"' + "🌱"*24 + 'x"'):
            self.rules.write_bytes((identifier + "<b").encode())
            self.assertIn(b"96", self.cli(*self.args, status=1))

    def test_rejections(self):
        for args in [(FILE,), (FILE, "-"), self.args*2, (*self.args, OUT, "json")]:
            self.cli(*args, status=2)
        self.cli(FILE, self.report, status=1)
        self.primary.write_bytes(b"saved")
        self.report.write_bytes(b"saved report")
        for rule in (b"a", b"< b", b"a <", b"a << b", b"a->b", b"a<b c", b'a < ""',
                     b'a<"b', b'a<"b\\q"', b'a<"b\\t"', b'a<"b\\n"', b"a < 3",
                     b"a<b\n#\xff", b"#\x00",
                     b"a<a", b"a<x", b"missing<b", b"a<b<c<a"):
            with self.subTest(rule=rule):
                self.rules.write_bytes(rule)
                self.cli(*self.args, *ORDER, "-o", self.primary, "--report", self.report, status=1)
                self.assertEqual(self.primary.read_bytes(), b"saved")
                self.assertEqual(self.report.read_bytes(), b"saved report")

    def test_aliases(self):
        original = self.rules.read_bytes()
        alias = self.primary
        os.link(self.rules, alias)
        for path in (self.rules, alias):
            for flag in ("-o", "--report"):
                self.cli(*self.args, *ORDER, flag, path, status=1)
                self.assertEqual(path.read_bytes(), original)
        for stream in ("stdout", "stderr"):
            with alias.open("ab") as fd:
                self.cli(*self.args, "--stats", status=1, **{stream: fd})
            self.assertEqual(self.rules.read_bytes(), original)
        # The rule text also fails as a graph. Confirm the alias wins first.
        collision = rb"distinct|same file|collision|alias"
        self.assertRegex(self.cli(*self.args, alias, data=None, status=1), collision)
        with alias.open("rb") as fd:
            self.assertRegex(self.cli(*self.args, stdin=fd, data=None, status=1), collision)
        self.assertFalse(list(self.rules.parent.glob(".rankline-*")))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
