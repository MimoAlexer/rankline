"""Black-box checks for Rankline's silent validation mode and CI exit statuses."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "rankline"
LIMIT = "--max-crossings"
U64_MAX = (1 << 64) - 1

# At b, taking c is longer. Taking f has a smaller predecessor of b, but
# e comes first in forward order. From e, g beats i on the next tie.
CYCLES = """node a
b -> f -> d -> b
b -> c -> h -> i -> b
b -> e -> i -> b
b -> e -> g -> b
c -> c
node j
k -> k
m -> n -> m
m -> m
"""
WITNESSES = [{"component": 1, "witness": [1, 4, 6, 1]},
             {"component": 3, "witness": [10, 10]},
             {"component": 4, "witness": [11, 11]}]


class Checks(unittest.TestCase):
    def invoke(self, source, *args, status=0):
        p = subprocess.run([BINARY, *args], input=source.encode(),
                           capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(p.stdout, b"")
        if status:
            self.assertTrue(p.stderr.strip())
        elif "--stats" in args:
            self.assertIn(b"cross", p.stderr.lower())
        else:
            self.assertEqual(p.stderr, b"")

    def report(self, source, *args, status=0):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "checks.json"
            path.write_bytes(b"prior result")
            self.invoke(source, "--check", "--report", path, *args, status=status)
            if status == 1:
                self.assertEqual(path.read_bytes(), b"prior result")
                return
            doc = json.loads(path.read_bytes())
            checks = doc["checks"]
            self.assertIs(checks["passed"], status == 0)
            self.assertIs(checks["acyclic_required"], "--acyclic" in args)
            limit = int(args[args.index(LIMIT) + 1]) if LIMIT in args else None
            self.assertEqual(checks["max_crossings"], limit)
            return doc

    def test_cycle_witnesses(self):
        report = self.report(CYCLES)
        self.assertEqual(report["checks"]["cycles"], WITNESSES)
        shuffled = "\n".join(reversed(CYCLES.splitlines()))
        self.assertEqual(report, self.report(shuffled))
        failed = self.report(CYCLES, "--acyclic", status=3)
        self.assertEqual(failed["checks"]["cycles"], WITNESSES)
        ordinary = subprocess.check_output([BINARY, "--output-format", "report"],
                                            input=CYCLES.encode(), timeout=10)
        del report["checks"]
        self.assertEqual(report, json.loads(ordinary))

    def test_crossing_threshold(self):
        graph = "a->y\nb->x"
        good = self.report(graph, "--acyclic", LIMIT, "0")
        self.assertEqual((good["crossings_before"], good["crossings_after"]), (1, 0))
        self.assertEqual(good["checks"]["cycles"], [])
        bad = self.report(graph, "--passes", "0", LIMIT, "0", status=3)
        self.assertEqual(bad["crossings_after"], 1)
        self.report(graph, "--passes", "0", LIMIT, "1")
        self.report(graph, LIMIT, str(U64_MAX))
        both = self.report(graph + "\na->x\nb->y\nz->z", LIMIT, "0", "--acyclic", status=3)
        self.assertEqual(both["crossings_after"], 1)
        self.assertEqual(both["checks"]["cycles"], [{"component": 4, "witness": [4, 4]}])

    def test_selected_graph(self):
        graph = "s->a->b->t\nb->a\nz->z"
        route = self.report(graph, "--route", "s", "t", "--acyclic")
        self.assertEqual(route["checks"]["cycles"], [])
        focus = self.report(graph, "--focus", "b", "--acyclic", status=3)
        self.assertEqual(focus["checks"]["cycles"], [{"component": 0, "witness": [0, 1, 0]}])

    def test_no_report_and_bad_input(self):
        self.invoke(CYCLES, "--check")
        self.invoke(CYCLES, "--check", "--stats")
        self.invoke(CYCLES, "--acyclic", "--check", status=3)
        self.invoke("a->y\nb->x", "--check", LIMIT, "0", "--passes", "0", status=3)
        self.report("a->a\nbroken ->", "--acyclic", status=1)

    def test_invalid_usage(self):
        for args in [("--acyclic",), (LIMIT, "1"), ("--check", "--check"),
                     ("--check", "--acyclic", "--acyclic"), ("--check", LIMIT, "0", LIMIT, "0"),
                     ("--check", "-o", "-"), ("--output-format", "svg", "--check"),
                     ("--check", "--output-format", "report"), ("--check", LIMIT)]:
            self.invoke("a->b", *args, status=2)
        for value in ("", "-1", "1x", "3.5", str(U64_MAX + 1)):
            self.invoke("a->b", "--check", LIMIT, value, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
