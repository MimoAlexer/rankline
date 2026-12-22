"""Test streaming, staged files and redirected regular descriptors via the CLI."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

try:
    import resource
except ImportError:
    resource = None

BINARY = Path(__file__).resolve().parents[1] / "rankline"
BLOCK = 64 * 1024
LABEL = "Δ & <entry> # λ ↔ " * 30
LARGE = "".join(f'node n{i:04d} "{i} {LABEL}"\n' for i in range(1024)).encode()


class Output(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "input.rank"
        self.primary = self.folder / "primary output"
        self.report = self.folder / "report.json"
        self.source.write_bytes(b"a->b\n")
        self.primary.write_bytes(b"existing primary")
        self.report.write_bytes(b"existing report")

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.folder.iterdir()}

    def cli(self, *args, fail=False, stdout=subprocess.PIPE, **kwargs):
        if fail:
            before = self.snapshot()
        proc = subprocess.run([BINARY, *args], cwd=self.folder, stdout=stdout,
                              stderr=subprocess.PIPE, timeout=20, **kwargs)
        self.assertEqual(proc.returncode, int(fail), (args, proc.stderr[:500]))
        self.assertFalse(list(self.folder.glob(".rankline-*")), args)
        if fail:
            self.assertTrue(proc.stderr.strip())
            self.assertFalse(proc.stdout)
            self.assertEqual(self.snapshot(), before)
        else:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout

    def test_multiple_buffers(self):
        report = self.cli("--output-format", "report", input=LARGE)
        for fmt in ("svg", "json", "dot", "report"):
            with self.subTest(fmt=fmt):
                args = ("--output-format", fmt)
                expected = self.cli(*args, input=LARGE) if fmt != "report" else report
                self.assertGreater(len(expected), 8 * BLOCK)
                if fmt != "report":
                    self.report.write_bytes(b"replace me")
                    args += ("--report", self.report)
                self.assertEqual(self.cli(*args, "-o", self.primary, input=LARGE), b"")
                self.assertEqual(self.primary.read_bytes(), expected)
                if fmt != "report":
                    self.assertEqual(self.report.read_bytes(), report)

    def test_redirected_input(self):
        for flag in ("-o", "--report"):
            with self.subTest(flag=flag), self.source.open("rb") as src:
                self.cli(flag, self.source, stdin=src, fail=True)

    def test_redirected_output(self):
        # r+b avoids truncating an existing destination before the child starts.
        with self.report.open("r+b") as out:
            self.cli(self.source, "--report", self.report, stdout=out, fail=True)

    def test_protect_redirected_diagnostics(self):
        self.source.write_bytes(b"a->a\n")
        for target in (self.source, self.primary, self.report):
            with self.subTest(target=target), target.open("ab") as errors:
                before = self.snapshot()
                p = subprocess.run([BINARY, self.source, "--stats", "-o", self.primary,
                                    "--report", self.report], stdout=subprocess.PIPE,
                                   stderr=errors, timeout=15)
                self.assertEqual(p.returncode, 1)
                self.assertEqual(p.stdout, b"")
                self.assertEqual(self.snapshot(), before)
        before = self.snapshot()
        with self.source.open("rb") as src, self.source.open("ab") as errors:
            p = subprocess.run([BINARY, "--check", "--acyclic"], stdin=src,
                               stdout=subprocess.PIPE, stderr=errors, timeout=15)
            self.assertEqual(p.returncode, 1)
        self.assertEqual(self.snapshot(), before)
        # A shared *regular* file would mix diagnostics into the SVG.
        with self.primary.open("ab") as destination:
            p = subprocess.run([BINARY, "--stats", self.source],
                               stdout=destination, stderr=subprocess.STDOUT, timeout=15)
            self.assertEqual(p.returncode, 1)
        self.assertEqual(self.snapshot(), before)

    def test_information_can_use_a_shared_log(self):
        log = self.folder / "version log"
        with log.open("ab") as destination:
            result = subprocess.run([BINARY, "--version"], stdout=destination,
                                    stderr=subprocess.STDOUT, timeout=15)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(log.read_bytes().startswith(b"rankline "))

    def test_usage_and_information_cannot_append_to_arguments(self):
        alias = self.folder / "usage hardlink"
        os.link(self.source, alias)
        for target, args in [
            (self.source, [self.source, "--acyclic"]),
            (alias, ["--bogus", self.source]),
            (self.primary, ["--check", "-o", self.primary]),
            (self.report, ["--passes", "bad", "--report", self.report]),
            (self.source, ["--check", "--acyclic", "--acyclic", "--compare", alias]),
            (self.source, ["--unknown", "--order-file", alias]),
            (self.source, ["--version", self.source]),
            (self.source, [self.source, "--help"]),
        ]:
            with self.subTest(args=args):
                before = self.snapshot()
                with target.open("ab") as f:
                    informational = "--version" in args or "--help" in args
                    p = subprocess.run([BINARY, *args], stdout=f if informational else subprocess.PIPE,
                                       stderr=subprocess.PIPE if informational else f, timeout=15)
                self.assertEqual(p.returncode, 1, (p.stdout, p.stderr))
                self.assertFalse(p.stdout or p.stderr)
                self.assertEqual(self.snapshot(), before)
        before = self.snapshot()
        with alias.open("rb") as src, self.source.open("ab") as errors:
            p = subprocess.run([BINARY, "--acyclic"], stdin=src, stdout=subprocess.PIPE,
                               stderr=errors, timeout=15)
        self.assertEqual(p.returncode, 1)
        self.assertFalse(p.stdout)
        self.assertEqual(self.snapshot(), before)

    @unittest.skipUnless(os.name == "posix", "closed descriptor check needs POSIX")
    def test_closed_statistics_stream(self):
        p = subprocess.run([BINARY, self.source, "--check", "--stats"],
                           preexec_fn=lambda: os.close(2), stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=15)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, b"")

    def test_hard_link_aliases(self):
        alias = self.folder / "alias"
        try:
            os.link(self.source, alias)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"hard links unavailable: {exc}")
        self.cli(self.source, "-o", alias, fail=True)
        with self.source.open("rb") as src:
            self.cli("-", "--report", alias, stdin=src, fail=True)
        with alias.open("r+b") as out:
            self.cli(self.source, stdout=out, fail=True)
        with alias.open("r+b") as out:
            self.cli("--report", self.source, stdout=out, input=b"c->d", fail=True)

    @unittest.skipUnless(hasattr(resource, "RLIMIT_FSIZE") and hasattr(signal, "SIGXFSZ"),
                         "requires POSIX file-size limits")
    def test_short_write_after_report_staged(self):
        report = self.cli("--output-format", "report", input=LARGE)
        # Fit the report, then fail partway through a later SVG buffer.
        ceiling = (len(report) // BLOCK + 1) * BLOCK + 137
        self.assertGreater(len(self.cli(input=LARGE)), ceiling)
        prior = resource.getrlimit(resource.RLIMIT_FSIZE)
        if prior[0] != resource.RLIM_INFINITY and prior[0] < ceiling:
            self.skipTest("inherited file-size limit too low for this fixture")

        def limit_child():
            resource.setrlimit(resource.RLIMIT_FSIZE, (ceiling, prior[1]))

        self.cli("--report", self.report, "-o", self.primary, input=LARGE,
                 preexec_fn=limit_child, fail=True)
        self.assertEqual(resource.getrlimit(resource.RLIMIT_FSIZE), prior)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
