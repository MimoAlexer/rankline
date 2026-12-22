"""Check Rankline's --before option by enumerating small legal block orders."""

from itertools import combinations, permutations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT, FLAG = "--output-format", "--before"
REPORT = (OUT, "report")
RING = b"a->x\na->y\nb->y\nb->z\nc->x\nc->z"
SCC = b"""a->z->a
b->b
c->y->c
a->c
z->d
b->d
c->x
y->w
d->w
z->x "bypass"
b->w
a->w
"""
PAIRS = [("b", "z"), ("a", "z"), ("d", "c"), ("d", "y"), ("x", "w")]
FLOW = b"s->a->t\ns->b->t\na->z->a\nz->t"


def flags(pairs):
    return [arg for a, b in pairs for arg in (FLAG, a, b)]


def orders(doc, pairs):
    """The lexicographically first legal extension equals stable Kahn order."""
    blocks = {v: tuple(group) for group in doc["components"] for v in group}
    choices = []
    for row in doc["layers"]:
        groups = sorted({blocks.get(v, (v,)) for v in row})
        rules = [(a, b) for a, b in pairs if a in row]
        legal = []
        for order in permutations(groups):
            flat = list(sum(order, ()))
            if all(flat.index(a) < flat.index(b) for a, b in rules):
                legal.append(flat)
        choices.append(legal)
    return choices


def work(rows, paths, choices):
    """Each transition pays once per original or virtual vertex and segment."""
    rank = {v: r for r, row in enumerate(rows) for v in row}
    segments = [0] * (len(rows)-1)
    for path in paths:
        for a, b in zip(path, path[1:]):
            if rank[a] != rank[b]:
                segments[rank[a]] += 1
    return sum(len(choices[i])*len(choices[i+1])*(len(rows[i])+len(rows[i+1])+n)
               for i, n in enumerate(segments))


def wide():
    # A chain of independent singletons and unordered pairs. Its legal orders
    # are exactly the Cartesian product of the permutations inside each group.
    size = 32
    pairs, choices = [], []
    for prefix, swaps, offset in (("u", {0, 15}, 0), ("v", {2, 24, 30}, size)):
        groups = []
        for i in range(size):
            if i-1 not in swaps:
                groups.append((i, i+1) if i in swaps else (i,))
        for left, right in zip(groups, groups[1:]):
            pairs.extend((f"{prefix}{a:02d}", f"{prefix}{b:02d}") for a, b in product(left, right))
        choices.append([[offset+i for block in row for i in block]
                        for row in product(*(permutations(g) for g in groups))])
    graph = "\n".join(f"u{i:02d}->v{j:02d}" for i in range(size) for j in (i, (i+1)%size))
    return graph.encode(), pairs, choices


def crossings(rows, paths):
    pos = {v: (r, i) for r, row in enumerate(rows) for i, v in enumerate(row)}
    bands = [[] for _ in rows[1:]]
    for edge, path in enumerate(paths):
        for a, b in zip(path, path[1:]):
            r, x = pos[a]
            s, y = pos[b]
            if r != s:
                assert r+1 == s
                bands[r].append((edge, x, y))
    return [{(i, j) for (i, x, y), (j, u, v) in combinations(band, 2)
             if (x-u)*(y-v) < 0} for band in bands]


def totals(boundaries, n):
    counts = [0]*n
    for band in boundaries:
        for i, j in band:
            counts[i] += 1
            counts[j] += 1
    return counts


class Precedence(unittest.TestCase):
    def call(self, graph, *args, status=0):
        p = subprocess.run([BINARY, *args], input=graph, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertEqual(p.stdout, b"")
        if status:
            self.assertTrue(p.stderr.strip())
        return p.stdout

    def counts(self, doc):
        paths = doc["paths"]
        before = crossings(doc["initial_layers"], paths)
        after = crossings(doc["layers"], paths)
        self.assertEqual(doc["crossings_before"], sum(map(len, before)))
        self.assertEqual(doc["crossings_after"], sum(map(len, after)))
        self.assertLessEqual(doc["crossings_after"], doc["crossings_before"])
        details = doc["crossing_details"]
        self.assertEqual(details["edges"], [{"before": a, "after": b} for a, b in
                         zip(totals(before, len(paths)), totals(after, len(paths)))])
        self.assertEqual(len(details["boundaries"]), len(after))
        for item, old, new in zip(details["boundaries"], before, after):
            self.assertEqual((item["before"], item["after"]), (len(old), len(new)))
            if new:
                self.assertIn(tuple(sorted(item["example"])), new)
            else:
                self.assertIsNone(item["example"])

    def exercise(self, graph, pairs, *filters):
        plain = json.loads(self.call(graph, *filters, "--passes", "0", *REPORT))
        self.assertNotIn("precedence", plain)
        self.assertNotIn("initial_layers", plain)
        ids = [node["id"] for node in plain["nodes"]]
        indices = sorted({(ids.index(a), ids.index(b)) for a, b in pairs})
        choices = orders(plain, indices)
        initial = [row[0] for row in choices]
        minimum = min(sum(map(len, crossings(rows, plain["paths"]))) for rows in product(*choices))
        shuffled = graph.splitlines()
        random.Random(126).shuffle(shuffled)
        for passes, budget in [(0, 250000), (8, 0), (8, 250000)]:
            args = (*filters, "--explain-crossings", "--passes", str(passes),
                    "--exact-budget", str(budget), *REPORT)
            raw = self.call(graph, *flags(pairs), *args)
            other = [*reversed(pairs), *pairs[:1]]
            self.assertEqual(raw, self.call(b"\n".join(shuffled), *args, *flags(other)))
            doc = json.loads(raw)
            self.assertEqual(doc["precedence"], list(map(list, indices)))
            self.assertEqual(doc["initial_layers"], initial)
            self.assertEqual(doc["paths"], plain["paths"])
            self.assertEqual(doc["components"], plain["components"])
            self.assertEqual([n["id"] for n in doc["nodes"]], ids)
            self.assertEqual(len(doc["layers"]), len(choices))
            for actual, legal in zip(doc["layers"], choices):
                self.assertIn(actual, legal)
            self.counts(doc)
            if passes == 0:
                self.assertEqual(doc["layers"], initial)
            if passes and budget:
                self.assertTrue(doc["optimal"])
            if doc["optimal"]:
                self.assertEqual(doc["crossings_after"], minimum)
        return initial, minimum

    def test_stable_unlocks_and_quoted_ids(self):
        graph = b"a->t\nb->t\nc->t\nd->t\ne->t"
        initial, _ = self.exercise(graph, [("c", "a"), ("b", "a"), ("d", "c")])
        # Choosing d unlocks c, then c unlocks a. Both precede waiting e.
        self.assertEqual(initial[0], [1, 3, 2, 0, 4])
        quoted = '"42" -> sink\n"β upstream" -> sink\n"queue #2" -> sink'
        self.exercise(quoted.encode(), [("β upstream", "42"), ("42", "queue #2")])

    def test_cycles_and_virtual_vertices(self):
        initial, optimum = self.exercise(SCC, PAIRS)
        self.assertEqual(initial, [[1, 0, 7], [3, 2, 6, 8, 9, 10], [5, 4]])
        self.assertEqual(optimum, 8)

    def test_weak_component_constraints(self):
        # Each component alone has no crossings. The constraints require one.
        initial, minimum = self.exercise(b"a->x\nb->y", [("b", "a"), ("x", "y")])
        self.assertEqual((initial, minimum), ([[1, 0], [2, 3]], 1))
        # Interleave two complete components at both ranks.
        graph = b"a->w\na->x\nb->w\nb->x\nc->y\nc->z\nd->y\nd->z"
        self.exercise(graph, [("a", "d"), ("d", "b"), ("y", "w"), ("w", "z")])

    def test_seeded(self):
        for seed in range(8):
            rng = random.Random(1260+seed)
            edges = set(zip("abcd", "wxyz"))
            edges.update(e for e in product("abcd", "wxyz") if rng.random() < .45)
            graph = "\n".join(f"{u}->{v}" for u, v in sorted(edges)).encode()
            pairs = [tuple(rng.sample(group, 2)) for group in ("abcd", "wxyz")]
            with self.subTest(seed=seed):
                self.exercise(graph, pairs)

    def test_fixed_middle_and_free_bypass(self):
        # With both K2,2 subgraphs the two boundaries always have a crossing.
        # A direct outer link introduces a private, movable middle vertex.
        for seed in range(6):
            rng = random.Random(2130 + seed)
            links = {(i, i+3) for i in range(6)}
            for start in (0, 3):
                links.update((start+i, start+3+j) for i, j in product(range(3), repeat=2)
                             if (i < 2 and j < 2) or rng.random() < 0.35)
            main = "".join(f"n{a}->n{b}\n" for a,b in sorted(links)).encode()
            for middle, bypass in product(permutations((3, 4, 5)), (False, True)):
                with self.subTest(seed=seed, middle=middle, bypass=bypass):
                    graph = main + (b"n0->n8\n" if bypass else b"")
                    rules = list(zip(middle, middle[1:]))
                    args = flags([(f"n{a}", f"n{b}") for a,b in rules])
                    data = self.call(graph, *args, "--exact-budget", "250000", *REPORT)
                    doc = json.loads(data)
                    legal = orders(doc, rules)
                    self.assertEqual(list(map(len, legal)), [6, 4 if bypass else 1, 6])
                    best = min(sum(map(len, crossings(rows, doc["paths"]))) for rows in product(*legal))
                    self.assertTrue(doc["optimal"])
                    self.assertEqual(doc["crossings_after"], best)
                    search = doc["search"]
                    self.assertEqual(search.get("sections", 1), 1 if bypass else 2)
                    self.assertEqual(search["exact_runs"], 1 if bypass else 2)
                    self.assertEqual(search["work"], work(doc["layers"], doc["paths"], legal))

    def test_screen_order(self):
        for direction in ("tb", "bt", "lr", "rl"):
            doc = json.loads(self.call(SCC, *flags(PAIRS), "--direction", direction, *REPORT))
            axis = 0 if direction in ("tb", "bt") else 1
            boxes = {node["id"]: node["bounds"] for node in doc["nodes"]}
            for a, b in PAIRS:
                self.assertLessEqual(boxes[a][axis]+boxes[a][axis+2], boxes[b][axis], (a, b, direction))

    def test_visible_ids_after_filters(self):
        for opts in [("--focus", "s"), ("--route", "s", "t"), ("--collapse-cycles",)]:
            with self.subTest(flags=opts):
                self.exercise(FLOW, [("b", "a")], *opts)
                self.call(FLOW, FLAG, "b", "z", *opts, status=1)
        self.exercise(FLOW+b"\ns->t", [("b", "a")], "--reduce-transitive", "--collapse-cycles")

    def cutoff(self, graph, pairs, counts, expected_cost, minimum, choices=None):
        base = json.loads(self.call(graph, "--passes", "0", *REPORT))
        ids = [n["id"] for n in base["nodes"]]
        if choices is None:
            choices = orders(base, [(ids.index(a), ids.index(b)) for a, b in pairs])
        self.assertEqual(list(map(len, choices)), counts)
        cost = work(base["layers"], base["paths"], choices)
        self.assertEqual(cost, expected_cost)
        best = min(sum(map(len, crossings(rows, base["paths"]))) for rows in product(*choices))
        self.assertEqual(best, minimum)
        for limit in (cost-1, cost):
            enough = limit == cost
            args = (*flags(pairs), "--exact-budget", str(limit))
            doc = json.loads(self.call(graph, *args, *REPORT))
            search = doc["search"]
            self.assertEqual(search["reserved"], cost if enough else 0)
            self.assertEqual(search["work"], cost if enough else 0)
            self.assertEqual(search["exact_runs"], int(enough))
            self.assertEqual(search["proof"], "global" if enough else None)
            self.assertIs(doc["optimal"], enough)
            self.assertEqual(doc["initial_layers"], [row[0] for row in choices])
            for actual, legal in zip(doc["layers"], choices):
                self.assertIn(actual, legal)
            score = sum(map(len, crossings(doc["layers"], base["paths"])))
            self.assertEqual(doc["crossings_after"], score)
            self.assertGreaterEqual(score, best)
            if enough:
                self.assertEqual(score, best)
            self.call(graph, *args, "--check", "--require-optimal", status=0 if enough else 3)

    def test_exact_cutoff_and_checks(self):
        pairs = [("c", "a"), ("z", "y")]
        self.exercise(RING, pairs)
        self.cutoff(RING, pairs, [3, 3], 108, 2)
        self.call(RING, *flags(pairs), "--check", "--max-crossings", "1", status=3)

    def test_patchbay_budget(self):
        patch = (Path(__file__).resolve().parents[1] / "examples" / "patchbay.rank").read_bytes()
        self.cutoff(patch, [("a", "b")], [60, 120], 172800, 11)
        # Removing the one rule doubles the set of legal source orders.
        for budget, charge, score in [(172800, 0, 16), (345600, 345600, 11)]:
            doc = json.loads(self.call(patch, "--exact-budget", str(budget), *REPORT))
            self.assertEqual(doc["search"]["work"], charge)
            self.assertEqual(doc["crossings_after"], score)
            self.assertIs(doc["optimal"], bool(charge))

    def test_scc_aliases_and_routing_cost(self):
        # The names a and z denote the same block, as do c and y. Repeating
        # their external rules and adding an internal rule cannot change cost.
        minimal = [("b", "a"), ("d", "y"), ("x", "w")]
        aliased = PAIRS + [("b", "a"), ("c", "y"), ("d", "c")]
        for pairs in (minimal, aliased):
            self.cutoff(SCC, pairs, [1, 60, 1], 1740, 8)

    def test_wide_chains(self):
        graph, pairs, choices = wide()
        self.cutoff(graph, pairs, [4, 8], 4096, 61, choices)

    def test_alternative_proofs(self):
        # A zero-crossing sweep keeps the legal-order reservation but spends none.
        args = (FLAG, "a", "b", "--exact-budget", "12")
        doc = json.loads(self.call(b"a->y\nb->x", *args, *REPORT))
        self.assertEqual(doc["search"]["reserved"], 12)
        self.assertEqual(doc["search"]["work"], 0)
        self.assertEqual(doc["search"]["proof"], "zero")
        # A positive, tight bound remains a proof without an exact run.
        graph = b"a->x\na->y\nb->x\nb->y"
        doc = json.loads(self.call(graph, *args, "--lower-bound", *REPORT))
        self.assertEqual(doc["search"]["proof"], "lower_bound")
        self.assertEqual(doc["search"]["work"], 0)
        self.assertTrue(doc["optimal"])

    def test_exports_and_usage(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "layout.json"
            for fmt in ("json", "rank", "csv", "dot"):
                args = (OUT, fmt)
                self.call(SCC, *flags(PAIRS), *args, status=2)
                data = self.call(SCC, *flags(PAIRS), *args, "--report", path)
                self.assertEqual(data, self.call(SCC, *args))
                self.assertEqual(path.read_bytes(), self.call(SCC, *flags(PAIRS), *REPORT))
        self.call(SCC, FLAG, status=2)
        self.call(SCC, FLAG, "a", status=2)

    def test_invalid_constraints(self):
        invalid = [[("unknown", "a")], [("a", "missing")], [("a", "a")],
                   [("a", "d")], [("z", "a")], [("a", "b"), ("b", "z")]]
        for pairs in invalid:
            with self.subTest(pairs=pairs):
                self.call(SCC, *flags(pairs), status=1)
        self.call(RING, *flags([("a", "b"), ("b", "c"), ("c", "a")]), status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
