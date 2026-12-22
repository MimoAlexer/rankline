"""Executable regression tests for splitting exact search at fixed layers."""

from itertools import combinations, permutations, product
import json
from math import factorial
from pathlib import Path
import random
import subprocess
import sys
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
BASE = "a0:b0,b1 a1:b0,b1,b2 a2:b0"
HUB = "b0:h b1:h b2:h"
FAN = "z0,z1,z2,z3,z4,z5,z6,z7"
TRAP = f"{BASE} {HUB} h:{FAN}"
CYCLE = f"{BASE} b0:i b1:h b2:h h:i,h,x,y i:h,x,y x:j y:j j:{FAN}"
BYPASS = f"{BASE} {HUB} b0:y h:x,y x:j y:j j:{FAN}"
DOUBLE = (f"r:a0,a1,a2 {BASE} {HUB} h:c0,c1,c2 "
          f"c0:d0,d1 c1:d0,d1,d2 c2:d0 d0:j d1:j d2:j j:{FAN}")
TIE = "x0:a0,a1 x1:a0,a1 a0:m a1:m m:r b0:y0,y1 b1:y0,y1 y0:n y1:n n:s"


def arrows(spec, prefix=""):
    result = []
    for group in spec.split():
        u, targets = group.split(":")
        result.extend((prefix+u, prefix+v) for v in targets.split(","))
    return result


def bands(layers, paths):
    rank = {v: r for r, row in enumerate(layers) for v in row}
    segments = [[] for _ in layers[1:]]
    for path in paths:
        for a, b in zip(path, path[1:]):
            if rank[a] != rank[b]:
                assert rank[b] == rank[a]+1
                segments[rank[a]].append((a, b))
    return segments


def score(layers, segments):
    pos = {v: i for row in layers for i, v in enumerate(row)}
    return [sum((pos[a]-pos[c])*(pos[b]-pos[d]) < 0
                for (a, b), (c, d) in combinations(band, 2)) for band in segments]


def brute(doc):
    """Enumerate all orders jointly, with no cuts or dynamic programming."""
    layers = doc["layers"]
    segments = bands(layers, doc["paths"])
    # The terminal fan has one source, so no permutation of its sinks can matter.
    assert len({a for a, _ in segments[-1]}) == 1
    owner = {v: tuple(group) for group in doc["components"] for v in group}
    choices = []
    for row in layers[:-1]:
        blocks = {owner.get(v, (v,)) for v in row}
        choices.append([sum(order, ()) for order in permutations(blocks)])
    return min(sum(score(order, segments[:-1])) for order in product(*choices))


class Sections(unittest.TestCase):
    def call(self, edges, budget, *args, status=0):
        data = "\n".join(f"{a} -> {b}" for a, b in edges).encode()
        p = subprocess.run([BINARY, "--exact-budget", str(budget), *args],
                           input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (budget, args, p.stderr[:500]))
        if "--check" in args:
            self.assertEqual(p.stdout, b"")
            self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def report(self, edges, budget, work, runs, sections=None, proof=None, parts=0,
               passes=8, reserved=None):
        args = ("--passes", str(passes), "--output-format", "report")
        raw = self.call(edges, budget, *args)
        shuffled = edges + edges[::4]
        random.Random(119).shuffle(shuffled)
        self.assertEqual(self.call(shuffled, budget, *args), raw)
        doc = json.loads(raw)
        search = dict(budget=budget, reserved=work if reserved is None else reserved,
                      work=work, exact_runs=runs, parts=parts, proof=proof)
        if sections is not None:
            search["sections"] = sections
        self.assertEqual(doc["search"], search, budget)
        self.assertIs(doc["optimal"], proof is not None)
        ids = [v["id"] for v in doc["nodes"]]
        rows, paths = doc["layers"], doc["paths"]
        self.assertEqual([(ids[p[0]], ids[p[-1]]) for p in paths], sorted(edges))
        self.assertEqual(sorted(v for row in rows for v in row),
                         list(range(len(ids) + sum(len(p)-2 for p in paths))))
        segments = bands(rows, paths)
        self.assertEqual(doc["crossings_before"], sum(score(list(map(sorted, rows)), segments)))
        self.assertEqual(doc["crossings_after"], sum(score(rows, segments)))
        return doc

    def test_cutoff_and_large_budget(self):
        edges = arrows(TRAP)
        cost = factorial(3)**2 * (3+3+6) + factorial(3) * (3+1+3)
        self.assertEqual(cost, 474)
        initial = self.report(edges, cost, 0, 0, passes=0)
        self.assertEqual(initial["crossings_after"], 4)
        self.assertEqual(initial["layers"], list(map(sorted, initial["layers"])))
        low = self.report(edges, cost-1, 0, 0, 2)
        high = self.report(edges, cost, cost, 1, 2, "global")
        self.assertEqual((low["crossings_before"], low["crossings_after"]), (4, 2))
        self.assertEqual((brute(low), high["crossings_after"]), (1, 1))
        full = cost + factorial(8) * (1+8+8)
        large = self.report(edges, full, cost, 1, 2, "global")
        self.assertEqual(large["crossings_after"], 1)
        flags = ("--check", "--require-optimal", "--max-crossings", "2")
        self.call(edges, cost-1, *flags, status=3)
        self.call(edges, cost, *flags)

    def test_multi_vertex_scc(self):
        # h and i form one block. Its two distinct ports contribute to the
        # boundary costs on each side. The cheaper right section goes first.
        edges = arrows(CYCLE)
        left = 432 + 6*(3+2+3)
        right = 2*(2+2+4) + 2*(2+1+2)
        low = self.report(edges, left+right-1, right, 1, 3)
        high = self.report(edges, left+right, left+right, 2, 3, "global")
        self.assertEqual((low["crossings_after"], high["crossings_after"]), (3, 2))
        self.assertEqual(brute(high), 2)
        ids = [n["id"] for n in high["nodes"]]
        self.assertEqual(high["layers"][2], [ids.index("h"), ids.index("i")])
        self.assertIn(high["layers"][2], high["components"])

    def test_routing_vertex_prevents_cut(self):
        # One real node plus a virtual vertex at h gives two possible orders.
        self.report(arrows(TRAP + " b0:z7"), 474, 0, 0)
        edges = arrows(BYPASS)
        cost = 432 + 12*(3+2+4) + 4*(2+2+3) + 2*(2+1+2)
        low = self.report(edges, cost-1, 0, 0, 2)
        high = self.report(edges, cost, cost, 1, 2, "global")
        self.assertEqual((low["crossings_after"], high["crossings_after"]), (2, 1))
        self.assertEqual(brute(high), 1)
        ids = [n["id"] for n in high["nodes"]]
        self.assertIn([ids.index("b0"), len(ids), ids.index("y")], high["paths"])
        self.assertCountEqual(high["layers"][2], [ids.index("h"), len(ids)])

    def test_start_rank_breaks_cost_tie(self):
        edges = arrows(DOUBLE)
        partial = self.report(edges, 516, 516, 1, 3)
        rows = partial["layers"]
        self.assertEqual(score(rows, bands(rows, partial["paths"])), [0, 1, 0, 0, 2, 0, 0])
        complete = self.report(edges, 1032, 1032, 2, 3, "global")
        self.assertEqual((brute(partial), complete["crossings_after"]), (2, 2))

    def test_weak_components_share_budget(self):
        edges = arrows(TRAP, "a") + arrows(TRAP, "b") + arrows("a:b,c d:b,c", "z")
        for limit, work, runs, after in [(505, 32, 1, 5), (506, 506, 2, 4),
                                         (979, 506, 2, 4), (980, 980, 3, 3)]:
            proof = "components" if after == 3 else None
            doc = self.report(edges, limit, work, runs, 5, proof, parts=3)
            self.assertEqual(doc["crossings_after"], after)
            if runs == 2:
                # The a component wins the tie between identical section costs.
                rows = doc["layers"]
                paths = [p for p in doc["paths"] if doc["nodes"][p[0]]["id"].startswith("a")]
                self.assertEqual(sum(score(rows, bands(rows, paths))), 1)

    def test_reservation_survives_free_heuristic_solution(self):
        # Both sections start with one crossing. A sweep untangles the first,
        # but its 38 reserved units remain unavailable to the second.
        edges = arrows("a:x,y b:x x:h y:h h:k,l k:u,v l:u,v")
        low = self.report(edges, 79, 0, 0, 2, reserved=38)
        high = self.report(edges, 80, 42, 1, 2, "global", reserved=80)
        for doc in (low, high):
            self.assertEqual((doc["crossings_before"], doc["crossings_after"]), (2, 1))

    def test_global_order_wins_tie(self):
        # The weak component with the least ID contains x0. Its independent
        # solution would move x0 before b0 without improving the global score.
        doc = self.report(arrows(TIE), 84, 84, 2, 4, "components", parts=2)
        self.assertEqual(doc["crossings_after"], 2)
        self.assertEqual([doc["nodes"][i]["id"] for i in doc["layers"][0]], ["b0", "b1", "x0", "x1"])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
