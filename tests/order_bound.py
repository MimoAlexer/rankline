"""Independent tests for the order-specific part of Rankline's crossing bound."""

from itertools import combinations, permutations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
BOUND = "--lower-bound"
REPORT = ("--output-format", "report")
ZERO = ("--exact-budget", "0", "--passes", "0")
FIELDS = ("order_pairs", "order_overlap", "order_bonus")
FORK = b"a->w\nb->x\nc->y\nd->z\na->z\nd->w\na->w"
RULES = ["ab", "ac", "bd", "cd", "zy", "yx", "xw", "ab"]
CHANNELS = b"a->b->a\nx0->x1->x0\ny0->y1->y0\na->x0\na->y0\nb->x1\nb->y1"


def flags(pairs):
    return [arg for a, b in pairs for arg in ("--before", a, b)]


def closure(n, links):
    reach = [set() for _ in range(n)]
    for u, v in links:
        reach[u].add(v)
    for via in range(n):
        for row in reach:
            if via in row:
                row.update(reach[via])
    return reach


def projected(base, rules, after):
    """Extend a plain structural report using only real edges and order facts."""
    ids = [v["id"] for v in base["nodes"]]
    n = len(ids)
    rank = {v: i for i, row in enumerate(base["layers"]) for v in row}
    reach = closure(n, ((p[0], p[-1]) for p in base["paths"]))
    member = [{u for u in range(n) if u == v or (u in reach[v] and v in reach[u])}
              for v in range(n)]
    # Lift each rule to every pair of members, then close the relation.
    facts = {(v, u) for v in range(n) for u in member[v] if v < u}
    for left, right in rules:
        a, b = ids.index(left), ids.index(right)
        if b not in member[a]:
            facts.update(product(member[a], member[b]))
    before = closure(n, facts)

    def compare(u, v):
        return (v in before[u]) - (u in before[v])

    bound = base["lower_bound"]
    bands = [set() for _ in bound["boundaries"]]
    for path in base["paths"]:
        a, b = path[0], path[-1]
        if len(path) == 2 and rank[b] == rank[a]+1:
            bands[rank[a]].add((a, b))
    for row, edges in zip(bound["boundaries"], bands):
        forced = overlap = 0
        for (a, b), (c, d) in combinations(edges, 2):
            if c in member[a] and d in member[b]:
                continue  # Already counted as a fixed pair before adding rules.
            if compare(a, c)*compare(b, d) < 0:
                forced += 1
                overlap += (a, d) in edges and (c, b) in edges
        if forced:
            bonus = max(0, forced-overlap-row.get("group_bonus", 0))
            row.update(order_pairs=forced, order_overlap=overlap, order_bonus=bonus)
            row["total"] += bonus
            for key in FIELDS:
                bound[key] = bound.get(key, 0) + row[key]
            bound["total"] += bonus
    bound["gap"] = after - bound["total"]
    return bound


def minimum(edges, rules):
    """All legal orders on the two four-node layers in the seeded corpus."""
    def legal(ids):
        return [order for order in permutations(ids)
                if all(order.index(a) < order.index(b) for a, b in rules if a in ids)]

    return min(sum((left.index(a)-left.index(c))*(right.index(b)-right.index(d)) < 0
                   for (a, b), (c, d) in combinations(edges, 2))
               for left, right in product(legal("abcd"), legal("wxyz")))


class OrderBound(unittest.TestCase):
    def call(self, graph, *args, status=0):
        p = subprocess.run([BINARY, *args], input=graph, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:400]))
        if status or "--check" in args:
            self.assertEqual(p.stdout, b"")
        if status:
            self.assertTrue(p.stderr.strip())
        return p.stdout

    def verify(self, graph, rules, *opts, supplied=None):
        base = json.loads(self.call(graph, *ZERO, BOUND, *REPORT))
        for row in [base["lower_bound"], *base["lower_bound"]["boundaries"]]:
            self.assertTrue(set(FIELDS).isdisjoint(row))
        args = flags(rules) if supplied is None else supplied
        doc = json.loads(self.call(graph, *args, *opts, BOUND, *REPORT))
        expected = projected(base, rules, doc["crossings_after"])
        self.assertEqual(doc["lower_bound"], expected)
        self.assertGreaterEqual(expected["gap"], 0)
        proof = doc["search"]["proof"]
        if not expected["gap"]:
            self.assertTrue(doc["optimal"])
            self.assertEqual(proof, "lower_bound" if expected["total"] else "zero")
        else:
            self.assertNotEqual(proof, "lower_bound")
        return doc

    def test_partial_order_and_proofs(self):
        # a precedes d only transitively. The fork leaves b and c exchangeable.
        start = self.verify(FORK, RULES, *ZERO)
        bound = start["lower_bound"]
        self.assertEqual([bound[k] for k in FIELDS], [5, 1, 4])
        self.assertEqual((bound["total"], bound["gap"]), (5, 1))
        self.assertFalse(start["optimal"])
        free = self.verify(FORK, RULES, "--exact-budget", "0")
        self.assertEqual((free["crossings_after"], free["search"]["work"]), (5, 0))
        self.call(FORK, *flags(RULES), BOUND, "--exact-budget", "0", "--check", "--require-optimal")
        forced = b"a->y\nb->x"
        args = (*flags(["ab", "xy"]), *ZERO, "--check", "--require-optimal")
        self.call(forced, *args, status=3)
        self.call(forced, *args, BOUND)
        self.call(forced, *args, BOUND, "--max-crossings", "0", status=3)

    def test_internal_pairs_and_component_aliases(self):
        fixed = b"a->h->a\nc->g->c\na->g\nh->c"
        old = self.verify(fixed, ["ah", "cg"], *ZERO)["lower_bound"]
        self.assertNotIn("order_pairs", old)
        # b<h also forces b<a, and g<d forces c<d. The existing inversion
        # between a->g and h->c remains exclusively in fixed_pairs.
        doc = self.verify(fixed+b"\nb->d", ["bh", "gd", "ah", "cg", "ba"], *ZERO)
        b = doc["lower_bound"]
        self.assertEqual((b["fixed_pairs"], b["order_pairs"], b["total"]), (1, 2, 3))
        square = self.verify(b"a->x\na->y\nb->x\nb->y", ["ab", "xy"], *ZERO)
        self.assertEqual([square["lower_bound"][k] for k in FIELDS], [1, 1, 0])

    def test_boundary_local_subtraction(self):
        doc = self.verify(CHANNELS+b"\nx0->q\nx1->p", ["pq"], *ZERO)
        first, second = doc["lower_bound"]["boundaries"]
        self.assertEqual(first["group_bonus"], 1)
        self.assertNotIn("order_pairs", first)
        self.assertEqual(second["order_bonus"], 1)
        self.assertEqual(doc["lower_bound"]["total"], 2)
        for extra, count in [(b"", 1), (b"\na->y1", 2)]:
            b = self.verify(CHANNELS+extra, [("x1", "y0")], *ZERO)["lower_bound"]
            self.assertEqual((b["order_pairs"], b["order_bonus"]), (count, count-1))

    def test_bypass_does_not_force_virtual_segments(self):
        doc = self.verify(b"a->m->t\nb->n->s\na->s\nb->t", ["ab", "nm", "ts"], *ZERO)
        self.assertEqual(doc["crossings_after"], 5)
        self.assertEqual([r["order_pairs"] for r in doc["lower_bound"]["boundaries"]], [1, 1])
        self.assertEqual(doc["lower_bound"]["gap"], 3)

    def test_file_and_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "order.txt"
            path.write_text("a<b<d\na<c<d\nz<y<x<w\na<b\n")
            strict = self.verify(FORK, RULES, *ZERO, supplied=("--order-file", path))
            path.write_text("c<d\na<gone<c\nz<y\nx<w\ny<x\nx<w\n")
            replay = self.verify(FORK, RULES, *ZERO,
                                 supplied=("--reuse-order", path, *flags(["ab", "bd"])))
            self.assertEqual(replay.pop("order_reuse")["missing"], ["gone"])
            self.assertEqual(replay, strict)

    def test_seeded_partial_orders(self):
        for seed in range(20):
            rng = random.Random(13100+seed)
            edges = set(zip("abcd", "wxyz"))
            edges.update(e for e in product("abcd", "wxyz") if rng.random() < .32)
            graph = "\n".join(f"{a}->{b}" for a, b in sorted(edges)).encode()
            rules = []
            for layer in ("abcd", "wxyz"):
                order = rng.sample(layer, 4)
                rules.extend(rng.sample(list(combinations(order, 2)), rng.randint(1, 5)))
            with self.subTest(seed=seed):
                doc = self.verify(graph, rules, *ZERO)
                optimum = minimum(edges, rules)
                self.assertLessEqual(doc["lower_bound"]["total"], optimum)
                exact = self.verify(graph, rules)
                self.assertTrue(exact["optimal"])
                self.assertEqual(exact["crossings_after"], optimum)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
