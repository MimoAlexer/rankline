"""Check first-run format guidance on real files without changing parser selection."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "rankline"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class FirstRun(unittest.TestCase):
    def call(self, *args, data=b"", status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=5)
        self.assertEqual(p.returncode, status, (args, p.stderr))
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr.strip())
            return p.stderr
        self.assertFalse(p.stderr)
        return p.stdout

    def test_packaged_inputs(self):
        self.assertIn(b"File extensions", self.call("--help"))
        for name in ("handoff.csv", "retry.dot", "backup.json"):
            with self.subTest(name=name):
                path = EXAMPLES / name
                fmt = path.suffix[1:]
                message = self.call(path, status=1)
                self.assertIn(name.encode(), message)
                self.assertIn(b"line 1", message)
                self.assertIn(b"--input-format " + fmt.encode(), message)
                self.assertIn(b"<svg", self.call(path, "--input-format", fmt))
                explicit = self.call("--input-format", "rank", path, status=1)
                self.assertNotIn(b"--input-format", explicit)
                self.assertEqual(explicit, message.splitlines(keepends=True)[0])

    def test_filenames_never_select_a_parser(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "graph sample.CsV"
            self.assertNotIn(b"--input-format", self.call(path, status=1))
            path.write_bytes(b"start -> finish\n")
            self.assertEqual(self.call(path), self.call(data=path.read_bytes()))
            self.assertNotIn(b"--input-format", self.call(path, "--focus", "unknown", status=1))
            path.write_bytes(b"from,to\nstart,finish\n")
            self.assertIn(b"--input-format csv", self.call(path, status=1))
            self.assertNotIn(b"--input-format", self.call(path, "--input-format", "json", status=1))
            self.assertIn(b"--input-format csv", self.call(data=path.read_bytes(), status=1))
            renamed = path.rename(path.with_suffix(".txt"))
            self.assertIn(b"--input-format csv", self.call(renamed, status=1))
            renamed.write_bytes(b"a -> \n")
            self.assertNotIn(b"--input-format", self.call(renamed, status=1))

    def test_first_statement_hints(self):
        for fmt, source in (
            ("dot", b" # leading comment\nDiGraph-.5 { read -> write }\n"),
            ("dot", b"/* comment */ digraph {a}\n"),
            ("csv", b'\xef\xbb\xbf\r\n"target",source\r\nb,a\r\n'),
            ("json", b'\n\t{"nodes":["a"]}\n'),
        ):
            with self.subTest(fmt=fmt), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / ("wrong.json" if fmt != "json" else "wrong.dot")
                path.write_bytes(source)
                hint = b"--input-format " + fmt.encode()
                err = self.call(data=source, status=1)
                self.assertIn(hint, err)
                self.assertIn(hint, self.call(path, status=1))
                self.assertEqual(self.call("--input-format", "rank", data=source, status=1),
                                 err.splitlines(keepends=True)[0])
                self.assertIn(b"--base-format " + fmt.encode(),
                              self.call(EXAMPLES / "release.rank", "--compare", "-", data=source, status=1))
                self.assertEqual(self.call("--input-format", fmt, data=source),
                                 self.call("--input-format", "auto", data=source))
        for source in (b"a -> b\nfrom,to\n", b"a ->\n", b"digraph->\n", b'"from,to" ->\n'):
            self.assertNotIn(b"--input-format", self.call(data=source, status=1))

    def test_report_stdout_guidance(self):
        self.assertIn(b"--output-format report", self.call("--report", "-", status=2))

    def test_bad_first_line_does_not_need_eof(self):
        # A producer may still be running. A suggestion must not consume the
        # next record or wait for the rest of the file.
        with subprocess.Popen([BINARY], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            try:
                process.stdin.write(b"from,to\n")
                process.stdin.flush()
                self.assertEqual(process.wait(timeout=5), 1)
                self.assertEqual(process.stdout.read(), b"")
                self.assertIn(b"--input-format csv", process.stderr.read())
            finally:
                if process.poll() is None:
                    process.kill()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
