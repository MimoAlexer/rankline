"""Exercise terminal guidance with real canonical input and separate stdout."""

import errno
import os
from pathlib import Path
import select
import subprocess
import sys
import time
import unittest
import xml.etree.ElementTree as ET

try:
    import pty
    import termios
except ImportError:
    pty = None

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "rankline"
EXAMPLE = ROOT / "examples/release.rank"
RANK = b"start -> finish\n"
CSV = b"from,to\nstart,finish\n"
TIMEOUT = 5


@unittest.skipIf(pty is None, "requires a POSIX pseudo-terminal")
class Terminal(unittest.TestCase):
    def run_cli(self, *args, data=None, tty_in=True, tty_err=True, prompt=(), status=0):
        try:
            master, slave = pty.openpty()
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"PTY unavailable: {exc}")
        self.addCleanup(os.close, master)
        terminal = os.fdopen(slave, "rb", buffering=0)
        self.addCleanup(terminal.close)
        try:
            attrs = termios.tcgetattr(slave)
            attrs[3] = (attrs[3] | termios.ICANON) & ~(termios.ECHO | termios.ECHONL)
            attrs[6][termios.VEOF] = b"\x04"
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
        except (OSError, termios.error) as exc:
            self.skipTest(f"canonical terminal unavailable: {exc}")

        with subprocess.Popen([BINARY, *args], stdin=slave if tty_in else subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=slave if tty_err else subprocess.PIPE) as p:
            terminal.close()  # EOF on the master when the child releases the slave
            out, err = bytearray(), bytearray()
            streams = {p.stdout.fileno(): out, master if tty_err else p.stderr.fileno(): err}
            waiting = bool(prompt)
            deadline = time.monotonic() + TIMEOUT

            def send_graph():
                if tty_in:
                    # A newline followed by VEOF on an empty line ends canonical input.
                    self.assertEqual(os.write(master, data + b"\x04"), len(data) + 1)
                else:
                    p.stdin.write(data)
                    p.stdin.close()

            try:
                if data is not None and not waiting:
                    send_graph()
                # No data means the terminal stays open and idle throughout. Drain both
                # output streams concurrently, even for help larger than a pipe buffer.
                while streams:
                    left = deadline - time.monotonic()
                    ready = select.select(list(streams), [], [], left)[0] if left > 0 else []
                    if not ready:
                        self.fail(f"{args} blocked, waiting for {prompt if waiting else 'exit'}, "
                                  f"stderr {err[:300]!r}")
                    for fd in ready:
                        try:
                            chunk = os.read(fd, 65536)
                        except OSError as exc:
                            if fd != master or exc.errno != errno.EIO:
                                raise
                            chunk = b""  # Linux reports EIO at PTY hangup.
                        if not chunk:
                            del streams[fd]
                            continue
                        streams[fd].extend(chunk)
                        if waiting and all(token in err for token in (*prompt, b"Ctrl-D")):
                            self.assertFalse(out)
                            send_graph()
                            waiting = False
                p.wait(timeout=max(0.1, deadline - time.monotonic()))
            finally:
                if p.poll() is None:
                    p.kill()
        self.assertFalse(waiting, (args, err))
        self.assertEqual(p.returncode, status, (args, err))
        if prompt:
            self.assertEqual(err.count(b"Ctrl-D"), 1, err)
            self.assertLess(len(err), 1024)
        elif status:
            self.assertTrue(err.strip())
            self.assertNotIn(b"Ctrl-D", err)
            self.assertFalse(out)
        else:
            self.assertEqual(err, b"")
        return bytes(out)

    def test_prompt_before_input(self):
        for args, data, markers in [
            ((), RANK, (b"rank", b"->")),
            (("-",), RANK, (b"rank", b"->")),
            (("--input-format", "auto"), RANK, (b"auto", b"->")),
            (("--input-format", "csv"), CSV, (b"csv", b"from,to")),
            (("--input-format", "dot"), b"digraph { start -> end }\n", (b"dot", b"digraph")),
            (("--input-format", "json"), b'{"edges":[["start","end"]]}\n', (b"json", b'"edges"')),
            ((EXAMPLE, "--compare", "-", "--base-format", "csv"), CSV,
             (b"baseline", b"csv", b"from,to")),
        ]:
            with self.subTest(args=args):
                expected = subprocess.check_output([BINARY, *args], input=data, timeout=TIMEOUT)
                self.assertEqual(ET.fromstring(expected).tag, "{http://www.w3.org/2000/svg}svg")
                self.assertEqual(self.run_cli(*args, data=data, prompt=markers), expected)

    def test_both_terminals_required(self):
        expected = subprocess.check_output([BINARY], input=RANK, timeout=TIMEOUT)
        self.assertEqual(self.run_cli(data=RANK, tty_err=False), expected)
        self.assertEqual(self.run_cli(data=RANK, tty_in=False), expected)

    def test_no_input_read(self):
        for args in [(EXAMPLE,), ("--help", "report"), ("--version",)]:
            with self.subTest(args=args):
                expected = subprocess.check_output([BINARY, *args], stdin=subprocess.DEVNULL,
                                                   timeout=TIMEOUT)
                self.assertTrue(expected.strip())
                self.assertEqual(self.run_cli(*args), expected)

    def test_usage_errors(self):
        for args in [("--unknown",), ("--input-format",), ("--input-format", "xml"),
                     ("--compare", "-"), ("--check", "--output-format", "json")]:
            with self.subTest(args=args):
                self.run_cli(*args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
