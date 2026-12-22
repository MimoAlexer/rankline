"""Exercise Rankline as a subprocess. Run with python3 tests/cli.py ./rankline."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
GRAPH = b"a -> b\n"


class CLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def invoke(self, *args, data=GRAPH, status=0, stats=False, diagnostic=None):
        proc = subprocess.run([str(BINARY), *args], cwd=self.folder, input=data,
                              capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, status, (args, proc.stderr[:800]))
        if status:
            self.assertTrue(proc.stderr.strip(), args)
            if diagnostic:
                self.assertIn(diagnostic, proc.stderr)
            self.assertEqual(proc.stdout, b"", args)
        elif stats:
            self.assertIn(b"cross", proc.stderr.lower())
        else:
            self.assertEqual(proc.stderr, b"", args)
        return proc.stdout

    def test_help_and_version(self):
        help_text = self.invoke("--help", data=b"")
        self.assertEqual(help_text, self.invoke("-h"))
        for flag in (b"--passes", b"--stats", b"--output", b"--report"):
            self.assertIn(flag, help_text)
        self.assertIn(b"rankline", self.invoke("--version").lower())

    def test_usage_errors(self):
        for args in [("--unknown",), ("a", "b"), ("-o",), ("--report",),
                     ("--report", "-"), ("--passes",), ("--passes", "-1"),
                     ("--passes", "25"), ("--passes", "2x"), ("--passes", "9" * 40),
                     ("--passes", "1", "--passes", "2"), ("-o", "a", "--output", "b"),
                     ("--report", "a", "--report", "b")]:
            with self.subTest(args=args):
                self.invoke(*args, status=2)

    def test_streams_and_filenames(self):
        expected = self.invoke()
        self.assertEqual(ET.fromstring(expected).tag, SVG + "svg")
        self.assertEqual(expected, self.invoke("-", "--stats", "-o", "-", stats=True))
        self.assertEqual(expected, self.invoke("--passes", "8", data=b"\xef\xbb\xbfa->b\r\n"))
        (self.folder / "-in file").write_bytes(GRAPH)
        self.assertEqual(b"", self.invoke("--output", "out file", "--", "-in file", data=b""))
        self.assertEqual(expected, (self.folder / "out file").read_bytes())

    def test_escaping_and_ids(self):
        # The # is literal inside a string and a comment after it.
        source = r'''title "R&D <one> 'two'"
_a-1.b->z->z # implicit first, explicit later
node _a-1.b "</text><script/>#&\"\\π" # ends here
node z "line\n2\t🌱"
_a-1.b -> z
'''
        output = self.invoke("--report", "out.json", "--passes", "24", data=source.encode())
        root = ET.fromstring(output)
        self.assertFalse(list(root.iter(SVG + "script")))
        self.assertIn("R&D <one> 'two'", "".join(root.itertext()))
        nodes = {n.get("data-id"): n for n in root.iter(SVG + "g") if "node" in n.get("class", "").split()}
        self.assertEqual(set(nodes), {"_a-1.b", "z"})
        label = '</text><script/>#&"\\π'
        self.assertIn(label, "".join(nodes["_a-1.b"].itertext()))
        edges = [(p.get("data-from"), p.get("data-to"))
                 for p in root.iter(SVG + "path") if "edge" in p.get("class", "").split()]
        self.assertCountEqual(edges, [("_a-1.b", "z"), ("z", "z")])
        report = json.loads((self.folder / "out.json").read_bytes())
        self.assertEqual([(n["id"], n["label"]) for n in report["nodes"]],
                         [("_a-1.b", label), ("z", "line\n2\t🌱")])

    def test_invalid_graph_preserves_files(self):
        svg, report = self.folder / "a.svg", self.folder / "a.json"
        svg.write_bytes(b"old diagram")
        report.write_bytes(b"old report")
        for data in [b"", b"# comments only\n", b"node 1a", b"node x\nnode x",
                     b'title "a"\ntitle "b"\nnode x', b'node a "x" junk',
                     b'node a "open', br'node a "\q"', b"a -> b ->", b"a b"]:
            with self.subTest(data=data):
                self.invoke("-o", svg.name, "--report", report.name, status=1, data=data)
                self.assertEqual(svg.read_bytes(), b"old diagram")
                self.assertEqual(report.read_bytes(), b"old report")
        self.invoke(status=1, data=GRAPH + b"bad ->\n", diagnostic=b"line 2")

    def test_invalid_text(self):
        # Forbidden XML scalars, overlong UTF-8, surrogate, out-of-range and truncated.
        for bad in [b"\0", b"\x01", b"\xef\xbf\xbe", b"\xc0\x80",
                    b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x90"]:
            with self.subTest(bad=bad):
                self.invoke(status=1, data=b'node a "bad' + bad + b'"')

    def test_input_boundaries(self):
        # Limits count bytes, including multi-byte UTF-8 characters.
        prefix = b"node " + b"a" * 96 + b' "'
        label = "π".encode() * 1024
        valid = prefix + label + b'"\n'
        self.assertEqual(ET.fromstring(self.invoke(data=valid)).tag, SVG + "svg")
        for data in [b"node " + b"a" * 97, prefix + label + b'x"', b'node a ""',
                     b"#" * 65537 + b"\n" + GRAPH, (b"#" * 65535 + b"\n") * 128 + GRAPH]:
            with self.subTest(size=len(data)):
                self.invoke(status=1, data=data)

    def test_explicit_line_breaks(self):
        for prefix in [b'node x "', b'node x\ntitle "']:
            with self.subTest(prefix=prefix):
                self.invoke(data=prefix + br'x\n' * 31 + b'x"')
                self.invoke(status=1, data=prefix + br'x\n' * 32 + b'x"')

    def test_excessive_graph(self):
        self.invoke(status=1, data=b"".join(b"node n%d\n" % i for i in range(10001)))
        self.invoke(status=1, data=b"".join(b"a%d -> b%d\n" % divmod(i, 250)
                                           for i in range(50001)))

    def test_io_errors(self):
        for args in [("missing",), (".",), ("-o", "."), ("--report", "."),
                     ("-o", "missing/out"), ("--report", "missing/report")]:
            with self.subTest(args=args):
                self.invoke(*args, status=1)

        # A failed stdout write must not publish a staged JSON report.
        target = self.folder / "report"
        target.write_bytes(b"old report")
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as sink:
            proc = subprocess.run([str(BINARY), "--report", target.name], cwd=self.folder,
                                  input=GRAPH, stdout=sink, stderr=subprocess.PIPE, timeout=10)
        self.assertEqual(proc.returncode, 1)
        self.assertTrue(proc.stderr)
        self.assertEqual(target.read_bytes(), b"old report")
        self.assertEqual(list(self.folder.iterdir()), [target])

    def test_file_aliases(self):
        source = self.folder / "in"
        source.write_bytes(GRAPH)
        self.invoke("in", "-o", "./in", status=1)
        self.invoke("--report", "./in", "in", status=1)
        self.invoke("--report", "./out", "-o", "out", status=1)
        self.assertEqual(source.read_bytes(), GRAPH)
        self.assertFalse((self.folder / "out").exists())

    def test_links(self):
        source, alias = self.folder / "in", self.folder / "alias"
        source.write_bytes(GRAPH)
        try:
            alias.symlink_to("in")
            (self.folder / "dir").symlink_to(".", target_is_directory=True)
            (self.folder / "dangling").symlink_to("missing")
            os.link(source, self.folder / "hard")
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"filesystem does not permit links: {exc}")
        self.assertEqual(self.invoke("alias"), self.invoke("in"))
        for kind in ("-o", "--report"):
            self.invoke(kind, "alias", status=1)
            self.invoke(kind, "dangling", status=1)
            self.invoke("in", kind, "hard", status=1)
        self.invoke("-o", "in", "--report", "hard", status=1)
        self.invoke("-o", "dir/out", "--report", "out", status=1)
        self.assertTrue(alias.is_symlink())
        self.assertTrue((self.folder / "dangling").is_symlink())
        self.assertTrue(source.samefile(self.folder / "hard"))
        self.assertEqual(source.read_bytes(), GRAPH)
        self.assertFalse((self.folder / "out").exists())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
