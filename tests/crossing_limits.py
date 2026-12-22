"""Check per-route and per-boundary crossing limits by direct inversion counting."""

from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
EDGE, BAND, TOTAL = "--max-edge-crossings", "--max-boundary-crossings", "--max-crossings"
MAX = 2**64 - 1
ZERO = ("--passes", "0")
REVERSE = b"a->z\nb->y\nc->x"
TWICE = b'''a->z "review"->a "retry"
z->z
a->m->n->c
b->m
n->y
b->y "bypass"
z->c "shortcut"
'''


def peak(counts):
    count = max(counts, default=0)
    return {"index": counts.index(count) if count else None, "count": count}


def recount(doc):
    pos = {v: (rank, i) for rank, row in enumerate(doc["layers"]) for i, v in enumerate(row)}
    bands = [[] for _ in doc["layers"][1:]]
    for index, path in enumerate(doc["paths"]):
        for a, b in zip(path, path[1:]):
            r, x = pos[a]
            s, y = pos[b]
            if s != r:
                assert s == r+1
                bands[r].append((index, x, y))
    edges = [0] * len(doc["paths"])
    boundaries = [0] * len(bands)
    for r, segments in enumerate(bands):
        for (i, x, y), (j, u, v) in combinations(segments, 2):
            if (x-u)*(y-v) < 0:
                edges[i] += 1
                edges[j] += 1
                boundaries[r] += 1
    return edges, boundaries


def panels(doc):
    if "panels" in doc:
        return {panel["view"]: panel["layout"] for panel in doc["panels"]}
    return {"single": doc}


class CrossingLimits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.side, self.base = Path(tmp.name)/"checks.json", Path(tmp.name)/"before.rank"

    def cli(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=12)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stderr.decode() if status else p.stdout

    def exercise(self, data, cases, *opts, bare=False):
        plain = json.loads(self.cli(data, *opts, "--output-format", "report", "--explain-crossings"))
        peaks = {}
        for name, doc in panels(plain).items():
            edges, boundaries = recount(doc)
            details = doc["crossing_details"]
            self.assertEqual(sum(edges), 2*sum(boundaries))
            self.assertEqual(sum(boundaries), doc["crossings_after"])
            self.assertEqual([v["after"] for v in details["edges"]], edges)
            self.assertEqual([v["after"] for v in details["boundaries"]], boundaries)
            peaks[name] = {EDGE: peak(edges), BAND: peak(boundaries),
                           TOTAL: {"count": sum(boundaries)}}

        for limits in cases:
            failing = {name: [flag for flag, n in limits.items() if measures[flag]["count"] > n]
                       for name, measures in peaks.items()}
            status = 3 if any(failing.values()) else 0
            flags = [word for flag, value in limits.items() for word in (flag, str(value))]
            args = (*opts, "--check", *flags)
            self.side.write_bytes(b"replace this")
            err = self.cli(data, *args, "--report", self.side, status=status)
            if bare:
                self.assertEqual(err, self.cli(data, *args, status=status))
            checked = json.loads(self.side.read_bytes())
            if "panels" in checked:
                self.assertIs(checked.pop("checks")["passed"], status == 0)
            for name, doc in panels(checked).items():
                checks = doc.pop("checks")
                self.assertIs(checks["passed"], not failing[name])
                for flag, key in [(EDGE, "edge_peak"), (BAND, "boundary_peak")]:
                    limit_key = flag[2:].replace("-", "_")
                    if flag in limits:
                        self.assertEqual(checks[limit_key], limits[flag])
                        self.assertEqual(checks[key], peaks[name][flag])
                    else:
                        self.assertNotIn(limit_key, checks)
                        self.assertNotIn(key, checks)
                for flag in (EDGE, BAND, TOTAL):
                    prefix = "rankline" + (" "+name if name != "single" else "")
                    lines = [line for line in err.splitlines() if f"{prefix}: {flag} failed" in line]
                    self.assertEqual(len(lines), int(flag in failing[name]), (name, err))
                    if lines:
                        count = peaks[name][flag]["count"]
                        self.assertIn(f"Found {count}, limit {limits[flag]}", lines[0])
                        if flag == EDGE:
                            i = peaks[name][EDGE]["index"]
                            path = doc["paths"][i]
                            a, b = [doc["nodes"][v]["id"] for v in (path[0], path[-1])]
                            self.assertIn(f'Edge {i} (zero-based) "{a}" -> "{b}"', lines[0])
                        if flag == BAND:
                            r = peaks[name][BAND]["index"]
                            self.assertIn(f"Boundary {r} (zero-based) between layers {r} and {r+1}",
                                          lines[0])
            # The flags must supply full crossing details even without an explicit request.
            self.assertEqual(checked, plain)
        return peaks

    def test_long_path_and_boundary_tie(self):
        # z->c crosses twice on each outer boundary. The two crossings
        # against b->y count separately even though both path IDs recur.
        cases = [{EDGE: 4}, {EDGE: 3}, {BAND: 2}, {BAND: 1}, {EDGE: 4, BAND: 2},
                 {EDGE: 3, BAND: 1}, {EDGE: MAX, BAND: MAX}, {EDGE: 4, BAND: 2, TOTAL: 3}]
        result = self.exercise(TWICE, cases, *ZERO, bare=True)["single"]
        self.assertEqual(result[EDGE], dict(index=8, count=4))
        self.assertEqual(result[BAND], dict(index=0, count=2))
        # A page containing no items must still enforce both full-layout limits.
        self.exercise(TWICE, [{EDGE: 3, BAND: 1}], *ZERO,
                      "--crossing-pairs", "1", "--crossing-offset", "999", "--geometry")

    def test_path_tie_and_zero_peaks(self):
        cases = [{EDGE: 2, BAND: 3}, {EDGE: 1}, {BAND: 2}, {EDGE: 0, BAND: 0}]
        result = self.exercise(REVERSE, cases, *ZERO)["single"]
        self.assertEqual(result[EDGE], dict(index=0, count=2))
        self.assertEqual(result[BAND], dict(index=0, count=3))
        for data in (b"node alone", b"loop->loop", b"a->b->c->a", b"a->b->c", REVERSE):
            result = self.exercise(data, [{EDGE: 0, BAND: 0}], bare=True)["single"]
            for key in (EDGE, BAND):
                self.assertEqual(result[key], dict(index=None, count=0))

    def test_final_order_and_filtered_edges(self):
        self.exercise(TWICE, [{EDGE: 0}, {BAND: 0}], "--collapse-cycles")
        self.exercise(TWICE, [{EDGE: 0, BAND: 0}], "--route", "a", "c")
        for seed in range(8):
            rng = random.Random(1580 + seed)
            edges = set("ad be cf dg eh fi az za bb ag ci ze".split())
            for left, right in (("abcz", "def"), ("def", "ghi"), ("abcz", "ghi")):
                edges.update(a+b for a, b in product(left, right) if rng.random() < .37)
            data = "\n".join(f"{a}->{b}" for a, b in sorted(edges)).encode()
            with self.subTest(seed=seed):
                self.exercise(data, [{EDGE: 2}, {BAND: 3}, {EDGE: 8, BAND: 9}],
                              "--direction", "rl", "--before", "c", "a", "--before", "h", "g",
                              "--sift", "5", "--sift-starts", "4", "--exact-budget", "0")

    def test_independent_panel_failures(self):
        cases = [{EDGE: 4, BAND: 3}, {EDGE: 2}, {BAND: 2}, {EDGE: 2, BAND: 2},
                 {EDGE: 1, BAND: 0}, {EDGE: 4, BAND: 3, TOTAL: 3}]
        for old, new in [(TWICE, REVERSE), (REVERSE, TWICE)]:
            self.base.write_bytes(old)
            self.exercise(new, cases, *ZERO, "--compare", self.base, "--compare-view", "both",
                          bare=True)

    def test_usage_and_previous_report(self):
        self.side.write_bytes(b"keep")
        for flag in (EDGE, BAND):
            for args in [(flag, "1"), ("--check", flag), ("--check", flag, "0", flag, "1")]:
                self.cli(REVERSE, "--report", self.side, *args, status=2)
            for bad in ("", "-1", "2.5", "3x", str(MAX+1), "9"*50):
                self.cli(REVERSE, "--check", "--report", self.side, flag, bad, status=2)
        self.assertEqual(self.side.read_bytes(), b"keep")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
