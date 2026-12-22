"""Check content detection against explicit parsers through Rankline's public CLI."""

from codecs import BOM_UTF8
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
IN, BASE, OUT = "--input-format", "--base-format", "--output-format"
AUTO = (IN, "auto")
REPORT = (OUT, "report")
SAMPLES = {
    "rank": [
        BOM_UTF8 + b'# digraph { a->b }\r\n# from,to\r\ndigraph -> strict -> digraph\r\n',
        b'strict->digraph\nnode from "source,target"\nfrom -> to "label,direction"',
        b'"from,to" -> "source,target" "digraph { ignored }"',
        b'"digraph {a->b}" -> "{\\"nodes\\":[]}" -> "/* not a comment */"',
        b'"source" -> "target" "a,b"\n"label" -> "kind" # source,target',
        b'\n  # DOT?\nDIGRAPH->graph\nstrict.graph->strict\ngraph->node',
        'node "root,α" "Title {Δ}"\n"root,α" -> end "go → now"'.encode(),
    ],
    "dot": [
        BOM_UTF8 + b' # node no\r\n// from,to\r\n/* { bogus } */ StRiCt /* x */ DiGrApH "a,b"'
                   b' { "from,to" -> end [label="left,right"]; end -> "from,to" }',
        b'digraph{a->b}',
        b'\tstrict/* a */digraph/* b */{ a -> b -> c }',
        b'// a -> b\n# source,target\nDiGraph 42 { -1 -> 3.14 }',
        b'# blank\n'*9000 + b'digraph { rankdir=LR; first->last }',
    ],
    "json": [
        BOM_UTF8 + b'\r\n\t {"edges":[["start","end","go"]],"nodes":["from,to"]}',
        b'{"nodes":["digraph { a -> b }","strict","//","source,target"]}',
        b' \r {"direction":"rl",\r"edges":[{"from":"a","to":"b","label":"a,b"}]}\r',
        b' '*70000 + b'{"edges":[["a","b"]]}',  # JSON has no 64 KiB physical-line cap.
    ],
    "csv": [
        b'from,to\none,two\n',
        b'\rtarget,source\r"a,b",first\rsecond,"a,b"\r',
        b'from,target,label\r\na,b,"line one\r\nline ""two"", end"',
        b'"label",to,"source"\n"# from,to",b,"digraph {a->b}"',
        BOM_UTF8 + b'\r\r"target","direction","label","kind","source"\r'
                   b'"","bt","Title, ""one""","graph",""\r'
                   b'"","","node\r\rlabel","node","a"\r'
                   b'"b","","one\rtwo","edge","a"\r',
        'source,target,label\n"α,β",終点,"{""nodes"":[]}"\n'.encode(),
    ],
}
MISLEADING = {"rank": ".csv", "dot": ".json", "json": ".dot", "csv": ".rank"}


class AutoInput(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.current, self.old, self.output, self.side = (
            self.root/name for name in ("new.unknown", "before.graph", "out.svg", "side.json"))

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.root.iterdir()}

    def cli(self, data, *args, status=0, detected=()):
        if status:
            original = self.snapshot()
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=12)
        self.assertEqual(p.returncode, status, (args, data[:90], p.stderr[:500]))
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr.strip())
            self.assertEqual(self.snapshot(), original)
            return p.stderr
        if "--stats" in args:
            self.assertTrue(p.stderr.strip())
            found = re.findall(r", ((?:input|baseline) (?:rank|dot|json|csv))\b", p.stderr.decode())
            self.assertCountEqual(found, detected)
        else:
            self.assertFalse(p.stderr)
        return p.stdout

    def drawing(self, data, *args):
        self.side.write_bytes(b"old")
        raw = self.cli(data, *args, "--geometry", "--report", self.side)
        side = self.side.read_bytes()
        self.assertIn(b"<svg", raw)
        self.assertIn("canvas", json.loads(side))
        return raw, side

    def test_bytes_pipes_and_wrong_extensions(self):
        for fmt, inputs in SAMPLES.items():
            path = self.current.with_suffix(MISLEADING[fmt])
            for n, data in enumerate(inputs):
                with self.subTest(fmt=fmt, n=n):
                    path.write_bytes(data)
                    expected = self.drawing(data, IN, fmt)
                    self.assertEqual(self.drawing(data, *AUTO, "-"), expected)
                    self.assertEqual(self.drawing(b"", path, *AUTO), expected)
                    explicit = self.cli(data, IN, fmt, OUT, "json", "--stats")
                    automatic = self.cli(data, *AUTO, OUT, "json", "--stats", detected=["input "+fmt])
                    self.assertEqual(automatic, explicit)
                    self.assertEqual(path.read_bytes(), data)
                    if fmt == "rank":
                        self.assertEqual(self.drawing(data), expected)
                    elif n == 0:
                        self.cli(b"", path, status=1)

    def test_comparison_inheritance_and_overrides(self):
        for current, prior in [("rank", "json"), ("json", "csv"), ("csv", "dot"), ("dot", "rank")]:
            new, old = SAMPLES[current][0], SAMPLES[prior][0]
            self.current.write_bytes(new)
            self.old.write_bytes(old)
            opts = ("--compare-view", "both", "--fit", "877x569", "--direction", "auto")
            files = (self.current, "--compare", self.old, *opts)
            expected = self.drawing(b"", *files, IN, current, BASE, prior)
            self.assertEqual(self.drawing(b"", *files, *AUTO), expected)
            self.assertEqual(self.drawing(new, "--compare", self.old, BASE, "auto", IN, current,
                                          *opts), expected)
            self.assertEqual(self.drawing(old, self.current, "--compare", "-", *AUTO, *opts), expected)
            self.assertEqual(self.drawing(b"", *AUTO, BASE, prior, *files), expected)
            for mode, sources in [
                ((IN, current, BASE, prior), []), (AUTO, ["input "+current, "baseline "+prior]),
                ((IN, current, BASE, "auto"), ["baseline "+prior]),
                ((*AUTO, BASE, prior), ["input "+current]),
            ]:
                raw = self.cli(b"", *files, *mode, "--stats", *REPORT, "--geometry", detected=sources)
                self.assertEqual(raw, expected[1])
            if current == "rank":
                self.assertEqual(self.drawing(b"", *files, BASE, "auto"), expected)

    def test_recognized_bad_data_preserves_destinations(self):
        self.output.write_bytes(b"retain SVG")
        self.side.write_bytes(b"retain report")
        destinations = ("-o", self.output, "--report", self.side)
        for fmt, data in [
            ("json", b'{"nodes":["a"],}'), ("json", BOM_UTF8+b'{"edges":'), ("json", b'["a","b"]'),
            ("csv", b'from,to\none,"unfinished'), ("csv", b'"target","source"\ra,b,c'),
            ("csv", b"kind,from,who\nedge,u,v"),
            ("dot", b'strict digraph Broken { a -> }'),
            ("dot", b'/* a */ DIGRAPH { a -> b [unknown=yes] }'),
            ("rank", b'digraph -> strict ->'),
        ]:
            with self.subTest(fmt=fmt, data=data):
                explicit = self.cli(data, IN, fmt, status=1)
                automatic = self.cli(data, *AUTO, *destinations, status=1)
                self.assertEqual(automatic, explicit)
                self.cli(data, *AUTO, status=1)
                self.old.write_bytes(data)
                self.cli(b"a->b", *AUTO, "--compare", self.old, *destinations, status=1)
        for invalid in [b"", BOM_UTF8, b"\x00", b"\xff", b"# empty\n"]:
            self.cli(invalid, *AUTO, *destinations, status=1)

    def test_aliases_and_invalid_options(self):
        self.current.write_bytes(SAMPLES["csv"][0])
        self.old.write_bytes(SAMPLES["dot"][0])
        opts = (self.current, *AUTO, "--compare", self.old)
        for path in (self.current, self.old):
            alias = path.with_suffix(".alias")
            os.link(path, alias)
            for flag in ("-o", "--report"):
                self.cli(b"", *opts, flag, alias, status=1)
            if path == self.current:
                self.cli(b"", self.current, *AUTO, "--compare", alias, "--check", "--unchanged")
        for flags in [(OUT, "auto"), (IN, "AUTO"), (BASE, "auto"), (*AUTO, IN, "rank"),
                      (*AUTO, *AUTO), (*opts, BASE, "auto", BASE, "csv")]:
            self.cli(b"a->b", *flags, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
