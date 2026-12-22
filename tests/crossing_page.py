"""Validate pages of crossing witnesses against strict segment inversions."""

from collections import Counter
from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
LIMIT, OFFSET, EXPLAIN = "--crossing-pairs", "--crossing-offset", "--explain-crossings"
REPORT, ZERO = ("--output-format", "report"), ("--passes", "0")
MAX_OFFSET = 2**64 - 1
TWICE = b'''a -> z "review" -> a "retry"
z -> z
a -> m -> n -> c
b -> m
n -> y
b -> y "bypass"
z -> c "shortcut"
'''


def complete(left, right):
    return "\n".join(f"{u}->{v}" for u, v in product(left, right)).encode()


def chain(ids):
    return [arg for a, b in zip(ids, ids[1:]) for arg in ("--before", a, b)]


def enumerate_pairs(doc):
    pos = {v: (r, i) for r, row in enumerate(doc["layers"]) for i, v in enumerate(row)}
    bands = [[] for _ in doc["layers"][1:]]
    for path_id, path in enumerate(doc["paths"]):
        for a, b in zip(path, path[1:]):
            r, x = pos[a]
            s, y = pos[b]
            if r != s:
                assert r+1 == s
                bands[r].append((x, y, path_id))
    keys = []
    for rank, band in enumerate(bands):
        for one, two in combinations(band, 2):
            (u, x, i), (v, y, j) = sorted((one, two))
            if u < v and x > y:
                keys.append((rank, v, j, x, u, i))
    return [{"boundary": r, "edges": [i, j]} for r, _, j, _, _, i in sorted(keys)]


class CrossingPage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.side, self.base = Path(tmp.name)/"crossings.json", Path(tmp.name)/"base.rank"

    def cli(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        if status:
            self.assertTrue(p.stderr.strip())
        return p.stdout

    def reference(self, doc):
        details = doc["crossing_details"]
        self.assertNotIn("pairs", details)
        items = enumerate_pairs(doc)
        self.assertEqual(len(items), doc["crossings_after"])
        bands = Counter(item["boundary"] for item in items)
        edges = Counter(e for item in items for e in item["edges"])
        self.assertEqual([row["after"] for row in details["boundaries"]],
                         [bands[i] for i in range(len(doc["layers"])-1)])
        self.assertEqual([row["after"] for row in details["edges"]],
                         [edges[i] for i in range(len(doc["paths"]))])
        return items

    def check_page(self, doc, expected, limit, offset):
        page = doc["crossing_details"].pop("pairs")
        records = page.pop("items")
        wanted = expected[offset:offset+limit]
        self.assertEqual(page, dict(limit=limit, offset=offset,
                                    remaining=max(len(expected)-offset-len(wanted), 0)))
        self.assertEqual(len(records), len(wanted))
        for i, (item, actual) in enumerate(zip(wanted, records)):
            self.assertEqual(item, actual, offset+i)
        return records

    def test_reordered_slots_and_concatenation(self):
        data = complete("abcd", "wxyz")
        opts = (*ZERO, *chain("bdac"), *chain("yxzw"), *REPORT)
        full = json.loads(self.cli(data, EXPLAIN, *opts))
        expected = self.reference(full)
        self.assertEqual(len(expected), 36)
        self.assertTrue(any(p["edges"][0] > p["edges"][1] for p in expected))
        joined = []
        for start in range(0, len(expected), 5):
            args = (OFFSET, str(start), LIMIT, "5")
            raw = self.cli(data, *args, *opts)
            if not start:
                self.assertEqual(raw, self.cli(data, *opts, LIMIT, "5"))
                self.assertEqual(raw, self.cli(data, *opts, EXPLAIN, *args))
            doc = json.loads(raw)
            joined.extend(self.check_page(doc, expected, 5, start))
            self.assertEqual(doc, full)
        self.assertEqual(joined, expected)

    def test_repeat_crossing_empty_and_large_offsets(self):
        for data in (TWICE, b"node a", b"a->a", b"a->b->a", b"a->b->c"):
            full = json.loads(self.cli(data, *ZERO, EXPLAIN, *REPORT))
            expected = self.reference(full)
            if data == TWICE:
                self.assertEqual([r["boundary"] for r in expected], [0, 0, 2, 2])
                repeats = [(a, b) for a, b in combinations(expected, 2)
                           if a["boundary"] != b["boundary"] and a["edges"] == b["edges"][::-1]]
                self.assertEqual(len(repeats), 1)
            else:
                self.assertFalse(expected)
            for offset in (0, 1, len(expected), MAX_OFFSET):
                limit = 50000 if offset == MAX_OFFSET else 1
                doc = json.loads(self.cli(data, *ZERO, *REPORT, LIMIT, str(limit), OFFSET, str(offset)))
                self.check_page(doc, expected, limit, offset)
                self.assertEqual(doc, full)

    def test_maximum_page(self):
        # C(22,2)^2 crosses the 50,000-record page boundary.
        data = complete([f"u{i:02}" for i in range(22)], [f"v{i:02}" for i in range(22)])
        full = json.loads(self.cli(data, *ZERO, *REPORT, EXPLAIN))
        expected = self.reference(full)
        self.assertEqual(len(expected), 231**2)
        for offset in (0, 50000):
            doc = json.loads(self.cli(data, *ZERO, *REPORT, LIMIT, "50000", OFFSET, str(offset)))
            self.check_page(doc, expected, 50000, offset)
            self.assertEqual(doc, full)

    def test_final_order_with_constraints_and_long_routes(self):
        for seed in range(10):
            rng = random.Random(1520 + seed)
            arcs = set("ad be cf dg eh fi az za ag ai bg ch ed de".split())
            for start, end in (("abcz", "def"), ("def", "ghi"), ("abcz", "ghi")):
                arcs.update(a+b for a, b in product(start, end) if rng.random() < .4)
            lines = [f"{a}->{b}" for a, b in sorted(arcs)]
            data = "\n".join(lines).encode()
            opts = ("--before", "b", "z", "--before", "i", "g", "--exact-budget", "0",
                    "--sift", "5", "--sift-starts", "4", "--direction", "rl", *REPORT)
            full = json.loads(self.cli(data, *opts, EXPLAIN))
            expected = self.reference(full)
            offset = seed % 4
            raw = self.cli(data, LIMIT, "17", OFFSET, str(offset), *opts)
            rng.shuffle(lines)
            self.assertEqual(raw, self.cli("\n".join(lines).encode(), *opts, OFFSET, str(offset),
                                           LIMIT, "17"))
            doc = json.loads(raw)
            self.check_page(doc, expected, 17, offset)
            self.assertEqual(doc, full)

    def test_sidecar_svg_checks_and_exports(self):
        args = (*ZERO, "--report", self.side, "--geometry")
        svg = self.cli(TWICE, *args, EXPLAIN)
        full = json.loads(self.side.read_bytes())
        expected = self.reference(full)
        page = (LIMIT, "1", OFFSET, "1")
        self.assertEqual(svg, self.cli(TWICE, *args, *page))
        raw = self.side.read_bytes()
        self.assertEqual(raw, self.cli(TWICE, *ZERO, "--geometry", *REPORT, *page))
        for fmt in ("json", "dot"):
            out = self.cli(TWICE, *args, *page, "--output-format", fmt)
            self.assertEqual(out, self.cli(TWICE, "--output-format", fmt))
            self.assertEqual(self.side.read_bytes(), raw)
        for cap, status in [(3, 3), (4, 0)]:
            self.cli(TWICE, *args, *page, "--check", "--max-crossings", str(cap), status=status)
            checked = json.loads(self.side.read_bytes())
            self.assertIs(checked.pop("checks")["passed"], status == 0)
            self.check_page(checked, expected, 1, 1)
            self.assertEqual(len(checked["geometry"].pop("crossing_points")), 1)
            self.assertEqual(checked, full)

    def test_paired_independent_offsets(self):
        self.base.write_bytes(TWICE)
        current = complete("abcd", "wxyz")
        args = (*ZERO, "--compare", self.base, "--compare-view", "both", "--fit", "923x557")
        full = json.loads(self.cli(current, *args, *REPORT, EXPLAIN))
        refs = [self.reference(p["layout"]) for p in full["panels"]]
        self.assertEqual(list(map(len, refs)), [4, 36])
        for offset in (1, 4, 34, MAX_OFFSET):
            doc = json.loads(self.cli(current, *args, *REPORT, LIMIT, "3", OFFSET, str(offset)))
            for panel, expected in zip(doc["panels"], refs):
                self.check_page(panel["layout"], expected, 3, offset)
            self.assertEqual(doc, full)

    def test_usage(self):
        for flags in [(), ("--check",), ("--stats",), ("--output-format", "json")]:
            self.cli(TWICE, *flags, LIMIT, "2", status=2)
        for flags in [(LIMIT,), (OFFSET, "0"), (LIMIT, "3", OFFSET), (LIMIT, "1", LIMIT, "1"),
                      (LIMIT, "1", OFFSET, "0", OFFSET, "0")]:
            self.cli(TWICE, *REPORT, *flags, status=2)
        for bad in ("0", "-1", "50001", "1.5", "", "9"*55):
            self.cli(TWICE, *REPORT, LIMIT, bad, status=2)
        for bad in ("-1", "0.5", "", "NaN", str(2**64), "9"*55):
            self.cli(TWICE, *REPORT, LIMIT, "3", OFFSET, bad, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
