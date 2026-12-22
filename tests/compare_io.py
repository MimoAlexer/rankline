"""Exercise comparison input, output, validation and file isolation via the CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "rankline"
COMPARE, FORMAT = "--compare", "--base-format"
CHANGES, REPORT = ("--output-format", "changes"), ("--output-format", "report")
CHECK = ("--check", "--unchanged")
BASE = {
    "rank": '"start #1" -> "β" "ready, set"\n',
    "dot": 'digraph { "start #1" -> "β" [label="ready, set"] }\n',
    "json": '{"edges":[["start #1","β","ready, set"]]}\n',
    "csv": 'from,to,label\r\nstart #1,β,"ready, set"\r\n',
}
CURRENT = (BASE["rank"] + '"β" -> finish "go"\n').encode()


class CompareIO(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.current, self.base, self.primary, self.report = (
            self.folder / name for name in ("current.rank", "old graph", "out.json", "layout.json"))
        self.current.write_bytes(CURRENT)
        self.base.write_bytes(BASE["rank"].encode())
        self.primary.write_bytes(b"keep primary")
        self.report.write_bytes(b"keep report")
        self.args = (self.current, COMPARE, self.base)
        self.dest = ("-o", self.primary, "--report", self.report)

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.folder.iterdir()}

    def cli(self, *args, status=0, data=b"", **streams):
        if status in (1, 2):
            before = self.snapshot()
        p = subprocess.run([BINARY, *args], cwd=self.folder, input=data, timeout=15,
                           stdout=streams.pop("stdout", subprocess.PIPE),
                           stderr=streams.pop("stderr", subprocess.PIPE), **streams)
        self.assertEqual(p.returncode, status, (args, (p.stderr or b"")[:400]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        if p.stderr is not None:
            self.assertEqual(bool(p.stderr.strip()), bool(status), p.stderr[:400])
        if status in (1, 2):
            self.assertEqual(self.snapshot(), before)
        self.assertFalse(list(self.folder.glob(".rankline-*")))
        return p.stderr if status else p.stdout

    def test_pipes_and_named_destinations(self):
        expected = self.cli(*self.args, *CHANGES)
        self.assertIsInstance(json.loads(expected), dict)
        self.assertEqual(expected, self.cli(COMPARE, self.base, *CHANGES, data=CURRENT))
        self.assertEqual(expected, self.cli("-", *CHANGES, COMPARE, self.base, data=CURRENT))
        self.assertEqual(expected, self.cli(COMPARE, "-", self.current, *CHANGES,
                                            data=self.base.read_bytes()))
        self.assertEqual(self.cli(*self.args, *CHANGES, *self.dest), b"")
        self.assertEqual(self.primary.read_bytes(), expected)
        self.assertEqual(self.report.read_bytes(), self.cli(*self.args, *REPORT))

    def test_formats(self):
        expected = self.cli(*self.args, *CHANGES)
        for fmt, text in BASE.items():
            with self.subTest(fmt=fmt):
                self.base.write_bytes(text.encode())
                self.assertEqual(expected, self.cli(FORMAT, fmt, *self.args, *CHANGES))
                self.assertEqual(expected, self.cli(self.current, COMPARE, "-", FORMAT, fmt,
                                                    *CHANGES, data=text.encode()))
                # A missing --base-format inherits the current parser, even
                # when --input-format appears after --compare.
                self.cli(COMPARE, self.base, "--input-format", fmt, *CHECK, data=text.encode())
                self.cli(COMPARE, self.base, FORMAT, fmt, *CHECK, data=BASE["rank"].encode())

    def test_shared_input_and_validation(self):
        alias = self.folder / "same source"
        os.link(self.current, alias)
        for path in (self.current, alias):
            self.cli(self.current, COMPARE, path, *CHECK, "--report", self.report)
            self.assertTrue(json.loads(self.report.read_bytes())["checks"]["passed"])
        self.cli(*self.args, *CHECK, "--report", self.report, status=3)
        self.assertFalse(json.loads(self.report.read_bytes())["checks"]["passed"])
        self.assertEqual(self.current.read_bytes(), CURRENT)

    def test_usage(self):
        for args in [(COMPARE,), (COMPARE, ""), (COMPARE, "-"), ("-", COMPARE, "-"),
                     (*self.args, COMPARE, self.base), (*self.args, FORMAT),
                     (*self.args, FORMAT, "xml"), (*self.args, FORMAT, "rank", FORMAT, "dot"),
                     (FORMAT, "rank", *REPORT), CHANGES, CHECK, (*self.args, "--unchanged"),
                     (*self.args, *CHECK, "--unchanged"), (*self.args, *CHECK, *CHANGES)]:
            with self.subTest(args=args):
                self.cli(*args, data=CURRENT, status=2)

    def test_bad_inputs(self):
        self.cli(self.current, COMPARE, self.folder / "missing", *CHANGES, *self.dest, status=1)
        for fmt, broken in [("rank", b"a ->"), ("rank", b"\xff"), ("json", b'{"nodes":'),
                            ("csv", b'from,to\nx,"y'), ("dot", b"digraph { a -> }")]:
            with self.subTest(fmt=fmt, broken=broken):
                self.base.write_bytes(broken)
                msg = self.cli(*self.args, FORMAT, fmt, *CHANGES, *self.dest, status=1)
                self.assertIn(self.base.name.encode(), msg)
        self.cli(self.current, COMPARE, "-", *CHECK, "--report", self.report,
                 data=b"a ->", status=1)
        self.base.write_bytes(BASE["rank"].encode())
        self.current.write_bytes(b"invalid")
        self.cli(*self.args, *CHANGES, *self.dest, status=1)

    def test_aliases(self):
        alias = self.folder / "linked baseline"
        os.link(self.base, alias)
        for path in (self.base, alias):
            for flag in ("-o", "--report"):
                self.cli(*self.args, *CHANGES, flag, path, status=1)
                with self.base.open("rb") as src:
                    self.cli(self.current, COMPARE, "-", *CHANGES, flag, path,
                             data=None, stdin=src, status=1)
            error = self.cli(*self.args, *REPORT, "--order-file", path, status=1)
            self.assertRegex(error, rb"distinct|same file|collision|alias")
        for stream in ("stdout", "stderr"):
            # Append mode lets us check that the child never touched the file.
            with alias.open("ab") as dst:
                self.cli(*self.args, *CHANGES, status=1, **{stream: dst})

    def test_change_export_skips_routing(self):
        # 301 shortcuts each skip 500 layers, exceeding the 150,000 limit.
        links = [f"v{i}->v{i+1}" for i in range(801)]
        links.extend(f"v{i}->v{i+501}" for i in range(301))
        self.current.write_bytes("\n".join(links).encode())
        changes = self.cli(*self.args, *CHANGES)
        self.assertIsInstance(json.loads(changes), dict)
        self.assertEqual(self.cli(*self.args, *CHANGES, "--direction", "auto"), changes)
        msg = self.cli(*self.args, *CHANGES, *self.dest, status=1)
        self.assertIn(b"150000", msg)
        self.assertIsInstance(json.loads(self.cli(self.base, COMPARE, self.current, *CHANGES)), dict)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
