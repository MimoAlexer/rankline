"""Independent crossing lower bounds for the Rankline executable."""

from itertools import combinations, permutations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
FLAG, OUT = "--lower-bound", "--output-format"
REPORT = (OUT, "report")
ZERO = ("--passes", "0", "--exact-budget", "0")
SQUARE = b"a->x\na->y\nb->x\nb->y"
CYCLES = b"a->b->a\nx->y->x\n"
FIXED = CYCLES + b"a->y\nb->x"
OVERLAP = CYCLES + SQUARE
RING = b"a->d\na->e\nb->e\nb->f\nc->d\nc->f"
MIXED = b"""a->h->a
c->g->c
e->f->e
a->c
a->g
h->c
h->g
b->g
b->d
h->d
c->f
g->e
d->e
d->i
g->i
e->j
e->k
i->j
i->k
a->f "bypass"
h->e
a->j
b->k
g->g
"""

# Each small graph has exactly one projected rectangle, with no complete
# rectangle on the original vertices. Exchange sides to exercise the dual.
SOURCE = "a:b b:a x0:x1 x1:x0 y0:y1 y1:y0 a:x0 a:y0 b:x1 b:y1"
BLOCKS = ("a0:a1 a1:a0 b0:b1 b1:b0 x0:x1 x1:x0 y0:y1 y1:y0 "
          "a0:x0 a1:y0 b0:x1 b1:y1")


def arrows(spec, prefix="", reverse=False):
    links = [edge.split(":") for edge in spec.split()]
    if reverse:
        links = [(v, u) for u, v in links]
    return "\n".join(f"{prefix}{u}->{prefix}{v}" for u, v in links).encode()


def projections(band, owner):
    """Group one endpoint at a time, then both. Deduplicate neighbors."""
    def rectangles(edges):
        neighbors = {}
        for a, b in edges:
            neighbors.setdefault(a, set()).add(b)
        return sum(1 for x, y in combinations(neighbors.values(), 2)
                   for _ in combinations(x & y, 2))

    sources, targets = {}, {}
    for a, b in band:
        sources.setdefault(owner[a], []).append((a, owner[b]))
        targets.setdefault(owner[b], []).append((b, owner[a]))
    return {
        (True, False): sum(map(rectangles, sources.values())),
        (False, True): sum(map(rectangles, targets.values())),
        (False, False): rectangles((owner[a], owner[b]) for a, b in band),
    }


def expected(doc):
    # Recover mutual reachability from original endpoints, without using the
    # CLI's component labels. Each routing vertex belongs to its own block.
    rows = doc["layers"]
    pos = {v: (r, i) for r, row in enumerate(rows) for i, v in enumerate(row)}
    reach = {v: {v} for v in pos}
    bands = [set() for _ in rows[1:]]
    for path in doc["paths"]:
        reach[path[0]].add(path[-1])
        for a, b in zip(path, path[1:]):
            r, s = pos[a][0], pos[b][0]
            if r != s:
                assert s == r+1
                bands[r].add((a, b))
    for via in reach:
        for group in reach.values():
            if via in group:
                group.update(reach[via])
    owner = {a: min(b for b in reach[a] if a in reach[b]) for a in pos}

    def counts(r, f, d):
        return dict(rectangles=r, fixed_pairs=f, overlap=d, total=r+f-d)

    boundaries = []
    crossings = 0
    for band in bands:
        projected = projections(band, owner)
        original = dict.fromkeys(projected, 0)
        rectangles = fixed = overlap = 0
        for (a, b), (c, d) in combinations(band, 2):
            if (pos[a][1]-pos[c][1]) * (pos[b][1]-pos[d][1]) >= 0:
                continue
            # Each rectangle contributes exactly one inverted pair, in any order.
            full = (a, d) in band and (c, b) in band
            kind = (owner[a] == owner[c], owner[b] == owner[d])
            locked = all(kind)
            if full and not locked:
                original[kind] += 1
            rectangles += full
            fixed += locked
            overlap += full and locked
            crossings += 1
        row = counts(rectangles, fixed, overlap)
        bonus = sum(max(0, projected[k] - original[k]) for k in projected)
        if bonus:
            row["group_bonus"] = bonus
            row["total"] += bonus
        boundaries.append(row)
    totals = {key: sum(row[key] for row in boundaries) for key in counts(0, 0, 0)}
    bonus = sum(row.get("group_bonus", 0) for row in boundaries)
    if bonus:
        totals["group_bonus"] = bonus
    assert crossings == doc["crossings_after"]
    return dict(totals, boundaries=boundaries, gap=crossings-totals["total"])


def brute_force(doc):
    """Try every pair of block orders on tiny two-rank instances."""
    owner = {v: tuple(block) for block in doc["components"] for v in block}
    choices = [permutations({owner[v] for v in row}) for row in doc["layers"]]
    edges = [(a, b) for a, b in doc["paths"] if owner[a] != owner[b]]
    best = float("inf")
    for left, right in product(*choices):
        pos = {v: i for row in (left, right) for i, v in enumerate(sum(row, ()))}
        best = min(best, sum((pos[a]-pos[c])*(pos[b]-pos[d]) < 0
                             for (a, b), (c, d) in combinations(edges, 2)))
    return best


class LowerBound(unittest.TestCase):
    def call(self, graph, *args, status=0):
        p = subprocess.run([BINARY, *args], input=graph, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:400]))
        if status or "--check" in args:
            self.assertEqual(p.stdout, b"")
        if status:
            self.assertTrue(p.stderr.strip())
        elif "--stats" in args and FLAG in args:
            self.assertRegex(p.stderr.lower(), rb"lower[ _-]?bound")
        return p.stdout

    def report(self, graph, *args):
        raw = self.call(graph, FLAG, *args, *REPORT)
        doc = json.loads(raw)
        bound = expected(doc)
        self.assertEqual(doc["lower_bound"], bound)
        self.assertGreaterEqual(bound["gap"], 0)
        proof = doc["search"]["proof"]
        self.assertIs(doc["optimal"], proof is not None)
        if not bound["gap"]:
            self.assertEqual(proof, "lower_bound" if bound["total"] else "zero")
        else:
            self.assertIn(proof, (None, "global", "components"))
        return doc

    def test_fixed_overlap_and_zero_work(self):
        dense = b"a->b->c->a\nx->y->z->x\n" + b"\n".join(
            f"{u}->{v}".encode() for u, v in product("abc", "xyz"))
        for graph, counts in [(SQUARE, (1, 0, 0)), (b"a->b->a\n"+SQUARE, (1, 0, 0)),
                              (FIXED, (0, 1, 0)), (OVERLAP, (1, 1, 1)), (dense, (9, 9, 9))]:
            with self.subTest(graph=graph):
                doc = self.report(graph, *ZERO)
                bound = doc["lower_bound"]
                self.assertEqual((bound["rectangles"], bound["fixed_pairs"], bound["overlap"]), counts)
                self.assertEqual(bound["total"], brute_force(doc))
                self.assertEqual(doc["search"]["proof"], "lower_bound")
                self.assertEqual(doc["search"]["work"], 0)
        for graph in (b"node solo", b"a->a", b"a->b->c", b"a->b->a"):
            self.assertEqual(self.report(graph, *ZERO)["search"]["proof"], "zero")
        self.assertEqual(self.report(SQUARE)["search"]["proof"], "lower_bound")

    def test_sparse_projections(self):
        channels = (Path(__file__).resolve().parents[1] / "examples" / "channels.rank").read_bytes()
        for data in (channels, arrows(SOURCE), arrows(SOURCE, reverse=True), arrows(BLOCKS)):
            with self.subTest(graph=data):
                doc = self.report(data, *ZERO)
                bound = doc["lower_bound"]
                self.assertEqual([bound[k] for k in ("rectangles", "fixed_pairs", "overlap")],
                                 [0, 0, 0])
                self.assertEqual((bound["group_bonus"], bound["total"], brute_force(doc)), (1, 1, 1))
                self.assertEqual(doc["search"]["proof"], "lower_bound")
                self.call(data, FLAG, "--check", "--require-optimal", *ZERO)
                self.call(data, "--check", "--require-optimal", *ZERO, status=3)

    def test_classwise_bonus_and_optional_fields(self):
        # Four original source-only rectangles outnumber the two projected
        # ones. That surplus must not erase the third class's independent bonus.
        dense = SOURCE + " a:x1 a:y1 b:x0 b:y0"
        data = b"\n".join([arrows(dense, "a"), arrows(SOURCE, "b"), arrows(BLOCKS, "c")])
        doc = self.report(data, *ZERO)
        bound = doc["lower_bound"]
        self.assertEqual([bound[k] for k in ("rectangles", "fixed_pairs", "overlap",
                                             "group_bonus", "total", "gap")], [6, 2, 2, 1, 7, 1])
        self.assertIsNone(doc["search"]["proof"])
        self.assertNotIn("group_bonus", self.report(arrows(dense), *ZERO)["lower_bound"])
        # Two projected boundaries separated by zero-evidence boundaries.
        chain = b"\n".join([arrows(SOURCE), b"x0->p\ny0->p\np->za", arrows(SOURCE, "z")])
        info = self.report(chain, *ZERO)["lower_bound"]
        self.assertEqual(info["group_bonus"], 2)
        self.assertEqual([row.get("group_bonus") for row in info["boundaries"]], [1, None, None, 1])
        shuffled = chain.splitlines()
        random.Random(125).shuffle(shuffled)
        args = (FLAG, *ZERO, *REPORT)
        self.assertEqual(self.call(chain, *args), self.call(b"\n".join(shuffled), *args))

    def test_projected_minima(self):
        # Vary which member carries each link. Duplicate component links count
        # only once in a projection, even when their original endpoints differ.
        for seed in range(16):
            rng = random.Random(12500+seed)
            links = [f"{v}0->{v}1->{v}0" for v in "abxy"]
            for a, b in product("ab", "xy"):
                candidates = [f"{a}{i}->{b}{j}" for i, j in product(range(2), repeat=2)]
                links.extend(rng.sample(candidates, rng.randint(1, 3)))
            with self.subTest(seed=seed):
                doc = self.report("\n".join(links).encode())
                minimum = brute_force(doc)
                self.assertLessEqual(doc["lower_bound"]["total"], minimum)
                self.assertEqual(doc["crossings_after"], minimum)

    def test_assembly_cells(self):
        data = (Path(__file__).resolve().parents[1] / "examples" / "cells.rank").read_bytes()
        for args in ((), ("--exact-budget", "0"), ZERO):
            doc = self.report(data, *args)
            bound = doc["lower_bound"]
            self.assertEqual([row["total"] for row in bound["boundaries"]], [6, 1])
            self.assertEqual([bound[k] for k in ("rectangles", "fixed_pairs", "overlap", "total", "gap")],
                             [2, 6, 1, 7, 0])
            self.assertEqual(doc["search"]["proof"], "lower_bound")

    def test_loose_bounds(self):
        raw = self.report(RING, *ZERO)
        self.assertIsNone(raw["search"]["proof"])
        self.assertEqual((raw["lower_bound"]["total"], brute_force(raw)), (0, 2))
        pair = RING + b"\n" + RING.translate(bytes.maketrans(b"abcdef", b"ghijkl"))
        for graph, proof, gap in [(RING, "global", 2), (pair, "components", 4)]:
            doc = self.report(graph, "--exact-budget", "864")
            self.assertEqual(doc["search"]["proof"], proof)
            self.assertEqual(doc["lower_bound"]["gap"], gap)

    def test_bypasses_and_layout_invariance(self):
        baseline = self.report(MIXED, *ZERO)
        self.assertTrue(any(len(path) > 2 for path in baseline["paths"]))
        self.assertEqual([row["total"] for row in baseline["lower_bound"]["boundaries"]], [2, 2, 1])
        lines = MIXED.splitlines()
        random.Random(124).shuffle(lines)
        for args in [(), ZERO, ("--longest",), ("--reduce-transitive", "--collapse-cycles"),
                     ("--explain-crossings", "--geometry", "--direction", "lr")]:
            with self.subTest(args=args):
                doc = self.report(MIXED, *args)
                self.assertEqual(self.call(MIXED, FLAG, *args, *REPORT),
                                 self.call(b"\n".join(lines), FLAG, *args, *REPORT))
                plain = json.loads(self.call(MIXED, *args, *REPORT))
                self.assertNotIn("lower_bound", plain)
                for key in ("lower_bound", "search", "optimal"):
                    doc.pop(key)
                    plain.pop(key, None)
                self.assertEqual(doc, plain)

    def test_seeded_minima(self):
        for seed in range(12):
            rng = random.Random(12400+seed)
            links = set(zip("abcd", "wxyz"))
            links.update(e for e in product("abcd", "wxyz") if rng.random() < .55)
            if seed % 2:
                links.update({("a", "b"), ("b", "a")})
            if seed % 3:
                links.update({("x", "z"), ("z", "x")})
            graph = "\n".join(f"{a}->{b}" for a, b in sorted(links)).encode()
            with self.subTest(seed=seed):
                doc = self.report(graph)
                minimum = brute_force(doc)
                self.assertLessEqual(doc["lower_bound"]["total"], minimum)
                self.assertEqual(doc["crossings_after"], minimum)

    def test_svg_stats_and_sidecar(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bound.json"
            for graph in (MIXED, OVERLAP):
                svg = self.call(graph, *ZERO)
                self.assertEqual(self.call(graph, FLAG, *ZERO, "--stats"), svg)
                self.assertEqual(self.call(graph, FLAG, *ZERO, "--report", path), svg)
                self.assertEqual(path.read_bytes(), self.call(graph, FLAG, *ZERO, *REPORT))
            flags = ("--check", "--require-optimal", *ZERO)
            self.call(OVERLAP, *flags, status=3)
            self.call(OVERLAP, FLAG, *flags)
            self.call(OVERLAP, FLAG, *flags, "--max-crossings", "0", status=3)
            self.call(RING, FLAG, *flags, "--report", path, status=3)
            doc = json.loads(path.read_bytes())
            self.assertFalse(doc["checks"]["passed"])
            self.assertEqual(doc["lower_bound"], expected(doc))

    def test_usage(self):
        for args in [(), (OUT, "svg"), (OUT, "dot"), (OUT, "json"),
                     (OUT, "rank"), (OUT, "csv"), (FLAG, *REPORT)]:
            self.call(SQUARE, FLAG, *args, status=2)
        self.call(SQUARE, FLAG, OUT, "json", "--stats")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
