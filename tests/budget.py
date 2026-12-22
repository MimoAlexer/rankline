"""Black-box acceptance checks for exact ordering budgets and optimality proofs."""

from itertools import combinations, permutations, product
import json
from math import factorial
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
BUDGET = "--exact-budget"
REQUIRE = "--require-optimal"
DEFAULT = 250_000
CAP = 5_000_000

EDGES = [(0, 2), (0, 3), (0, 4), (1, 0), (1, 1), (1, 2), (2, 1),
         (2, 2), (2, 3), (2, 4), (3, 0), (3, 2), (4, 1), (4, 4)]
GRAPH = "\n".join(f"s{u} -> t{v}" for u, v in EDGES).encode()
COST = factorial(5)**2 * (10 + len(EDGES))


def score(left, right):
    """Count strict segment inversions given the position of each endpoint."""
    return sum((left[a] - left[c]) * (right[b] - right[d]) < 0
               for (a, b), (c, d) in combinations(EDGES, 2))


class Budget(unittest.TestCase):
    def call(self, source, *args, status=0):
        p = subprocess.run([BINARY, *args], input=source, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:400]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        return p.stdout

    def report(self, source, *args):
        return json.loads(self.call(source, *args, "--output-format", "report"))

    def check(self, source, *args, status=0):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "checks.json"
            raw = self.call(source, "--check", "--report", report, *args, status=status)
            self.assertEqual(raw, b"")
            doc = json.loads(report.read_bytes())
        self.assertIs(doc["checks"]["passed"], status == 0)
        self.assertIs(doc["checks"].get("optimal_required", False), REQUIRE in args)
        return doc

    def search(self, doc, budget, proof=None, reserved=0, work=0, runs=0, parts=0):
        self.assertLessEqual(work, reserved)
        self.assertLessEqual(reserved, budget)
        self.assertIs(doc["optimal"], proof is not None)
        self.assertEqual(doc["search"], dict(budget=budget, reserved=reserved, work=work,
                                             exact_runs=runs, parts=parts, proof=proof))

    def test_exhaustive_cutoff(self):
        # All 120 × 120 independent row orders, including shared endpoints.
        orders = list(permutations(range(5)))
        minimum = min(score(a, b) for a, b in product(orders, repeat=2))
        self.assertEqual((score(range(5), range(5)), minimum, COST), (36, 11, 345600))
        ordinary = self.report(GRAPH)
        self.assertNotIn("search", ordinary)
        self.assertEqual(ordinary["crossings_after"], 16)
        self.assertFalse(ordinary["optimal"])
        for limit in (0, DEFAULT, COST-1, COST, CAP):
            with self.subTest(limit=limit):
                doc = self.report(GRAPH, BUDGET, str(limit))
                a, b = doc["layers"]
                positions = [a.index(i) for i in range(5)], [b.index(5+i) for i in range(5)]
                self.assertEqual(doc["crossings_before"], 36)
                self.assertEqual(doc["crossings_after"], score(*positions))
                if limit < COST:
                    self.search(doc, limit)
                    del doc["search"]
                    self.assertEqual(doc, ordinary)
                else:
                    self.search(doc, limit, "global", COST, COST, 1)
                    self.assertEqual(doc["crossings_after"], minimum)

    def test_zero_proofs_and_no_passes(self):
        initial = self.check(GRAPH, REQUIRE, BUDGET, str(CAP), "--passes", "0", status=3)
        self.search(initial, CAP)
        self.assertEqual(initial["layers"], [list(range(5)), list(range(5, 10))])
        self.assertEqual(initial["crossings_after"], 36)
        # A sweep untangles these two links. The reservation is structural,
        # but neither run needs a single exact transition.
        for limit in (0, DEFAULT):
            doc = self.check(b"a -> d\nb -> c", BUDGET, str(limit), REQUIRE)
            self.assertEqual((doc["crossings_before"], doc["crossings_after"]), (1, 0))
            self.search(doc, limit, "zero", reserved=24 if limit else 0)
        route = self.check(GRAPH, "--route", "s0", "t2", "--passes", "0", REQUIRE)
        self.search(route, DEFAULT, "zero")
        self.assertEqual(len(route["paths"]), 1)

    def test_combined_conditions(self):
        # A crossing cap can pass even when no proof exists, and vice versa.
        within = self.check(GRAPH, "--max-crossings", "16")
        self.assertNotIn("search", within)
        self.assertFalse(within["optimal"])
        missing = self.check(GRAPH, REQUIRE, "--max-crossings", "16", status=3)
        self.search(missing, DEFAULT)
        for cap, status in ((10, 3), (11, 0)):
            doc = self.check(GRAPH, "--max-crossings", str(cap), REQUIRE, BUDGET,
                             str(COST), "--acyclic", status=status)
            self.search(doc, COST, "global", COST, COST, 1)
        cyclic = self.check(b"a->a", REQUIRE, "--acyclic", status=3)
        self.search(cyclic, DEFAULT, "zero")
        self.assertTrue(cyclic["checks"]["cycles"])
        self.call(GRAPH, "--check", REQUIRE, status=3)  # Report files are optional.

    def test_shared_budget(self):
        # Two K2,2 components. One isolated subproblem costs 2!² × (4+4) = 32.
        # Both runs yield two crossings, but only the second certifies the sum.
        graph = b"a->w\na->x\nb->w\nb->x\nc->y\nc->z\nd->y\nd->z"
        partial = self.check(graph, REQUIRE, BUDGET, "63", status=3)
        self.search(partial, 63, None, 32, 32, 1, 2)
        complete = self.check(graph, REQUIRE, BUDGET, "64")
        self.search(complete, 64, "components", 64, 64, 2, 2)
        for doc in (partial, complete):
            self.assertEqual(doc["crossings_after"], 2)
        # A global search avoids the split when the full 4!² × 16 fits.
        self.search(self.report(graph, BUDGET, "9216"), 9216, "global", 9216, 9216, 1)

    def test_shared_reservation_survives_early_zero(self):
        # The first weak component starts with one crossing. Its 28 units
        # remain reserved after a sweep finds zero, leaving the second 32
        # units only when the total budget reaches 60.
        graph = b"a->w\na->x\nb->w\nc->y\nc->z\nd->y\nd->z"
        low = self.check(graph, REQUIRE, BUDGET, "59", status=3)
        self.search(low, 59, None, 28, 0, 0, 2)
        high = self.check(graph, REQUIRE, BUDGET, "60")
        self.search(high, 60, "components", 60, 32, 1, 2)
        self.assertEqual((high["crossings_before"], high["crossings_after"]), (2, 1))

    def test_more_budget_does_not_displace_small_exact_runs(self):
        # The large component sorts first by ID. Reserving it first as soon
        # as it fits would drop seven cheaper searches and increase crossings.
        patch = (Path(__file__).resolve().parents[1] / "examples" / "patchbay.rank").read_bytes()
        wires = [(0, 3), (0, 4), (0, 5), (1, 4), (2, 3)]
        desks = [f"z{k}{u} -> z{k}{v}" for k in range(7) for u, v in wires]
        graph = patch + b"\n" + "\n".join(desks).encode()
        small = 7 * factorial(3)**2 * (6 + len(wires))
        self.assertEqual((small, small + COST), (2772, 348372))
        previous = 64
        for limit in (345599, 345600, 346000, 348371, 348372):
            with self.subTest(limit=limit):
                doc = self.report(graph, BUDGET, str(limit))
                self.assertEqual(doc["crossings_before"], 64)
                self.assertLessEqual(doc["crossings_after"], previous)
                previous = doc["crossings_after"]
                if limit < small + COST:
                    self.assertEqual(previous, 16)
                    self.search(doc, limit, None, small, small, 7, 8)
                else:
                    self.assertEqual(previous, 11)
                    self.search(doc, limit, "components", small + COST, small + COST, 8, 8)

    def test_invalid_flags(self):
        bad = [(BUDGET,), (REQUIRE,), (BUDGET, "0", BUDGET, "1"),
               ("--check", REQUIRE, REQUIRE)]
        bad.extend((BUDGET, v) for v in ("", "-1", "1.5", "5x", str(CAP+1), "9"*50))
        for args in bad:
            with self.subTest(args=args):
                self.call(GRAPH, *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
