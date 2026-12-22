"""Independently minimize virtual vertices by enumerating feasible SCC ranks."""

from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
FLAG = "--compact-ranks"
REPORT, ORDER = ("--output-format", "report"), ("--output-format", "order")
ZERO = ("--passes", "0")
GROUP = "ab bc cd de ef fg gt xy yt zy"
HEIGHT = "ab bc dc de ef pq qr rs"
CYCLE = "ab bc cd de ax xy yx xe ye xx ee ae"


def source(spec):
    return "\n".join(f"{a}->{b}" for a, b in spec.split()).encode()


def ranks(doc):
    ids = [n["id"] for n in doc["nodes"]]
    return {ids[v]: r for r, row in enumerate(doc["layers"]) for v in row if v < len(ids)}


class Problem:
    def __init__(self, spec):
        edges = sorted(set(spec.split()))
        self.names = sorted(set("".join(edges)))
        self.pairs = [(self.names.index(a), self.names.index(b)) for a, b in edges]
        vertices = range(len(self.names))
        reach = [{v} for v in vertices]
        for a, b in self.pairs:
            reach[a].add(b)
        for k in vertices:
            for row in reach:
                if k in row:
                    row.update(reach[k])
        groups = {tuple(u for u in vertices if u in reach[v] and v in reach[u]) for v in vertices}
        self.groups = list(map(list, sorted(groups)))
        owner = {v: i for i, group in enumerate(self.groups) for v in group}
        self.owner = owner
        # Preserve multiplicity between different members of the same two groups.
        arcs = [(owner[a], owner[b]) for a, b in self.pairs if owner[a] != owner[b]]
        first = [0] * len(groups)
        for _ in groups:
            for a, b in arcs:
                first[b] = max(first[b], first[a] + 1)
        last = [max(first)] * len(groups)
        for _ in groups:
            for a, b in arcs:
                last[a] = min(last[a], last[b] - 1)

        def cost(level):
            return sum(level[b] - level[a] - 1 for a, b in arcs)

        self.first, self.before = first, cost(first)
        best, least = self.before, first
        for layout in product(*(range(lo, hi+1) for lo, hi in zip(first, last))):
            if any(layout[a] >= layout[b] for a, b in arcs):
                continue
            value = cost(layout)
            if value < best:
                best, least = value, list(layout)
            elif value == best:
                least = list(map(min, least, layout))
        assert cost(least) == best and all(least[a] < least[b] for a, b in arcs)
        self.least, self.after = least, best

    def expand(self, level):
        rows = [[] for _ in range(max(self.first) + 1)]
        for rank, group in zip(level, self.groups):
            rows[rank].extend(group)
        paths, dummy = [], len(self.names)
        for a, b in self.pairs:
            path = [a]
            for rank in range(level[self.owner[a]] + 1, level[self.owner[b]]):
                path.append(dummy)
                rows[rank].append(dummy)
                dummy += 1
            paths.append(path + [b])
        return rows, paths


class Compact(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def check_layout(self, doc, problem, compact, canonical=True):
        level = problem.least if compact else problem.first
        rows, paths = problem.expand(level)
        self.assertEqual([v["id"] for v in doc["nodes"]], problem.names)
        self.assertEqual(doc["components"], problem.groups)
        self.assertEqual(doc["paths"], paths)
        self.assertEqual(list(map(sorted, doc["layers"])), list(map(sorted, rows)))
        if canonical:
            self.assertEqual(doc["layers"], rows)
            self.assertEqual(doc["crossings_before"], doc["crossings_after"])
        if not compact:
            self.assertNotIn("compaction", doc)
            return
        info = doc["compaction"].copy()
        warm, shifts = info.pop("warm_components"), info.pop("shifts")
        moved = sum(a != b for a, b in zip(problem.first, level))
        self.assertEqual(info, dict(routing_before=problem.before, routing_after=problem.after,
                                    moved_components=moved, initial_ranks=problem.first))
        self.assertTrue(type(warm) is int and 0 <= warm <= moved)
        self.assertTrue(type(shifts) is int and 0 <= shifts <= max(problem.first))
        self.assertEqual(moved > 0, warm > 0 or shifts > 0)

    def verify(self, spec, *opts, visible=None):
        problem = Problem(visible or spec)
        data = source(spec)
        args = (*ZERO, *opts, *REPORT)
        plain = json.loads(self.call(data, *args))
        self.check_layout(plain, problem, False)
        raw = self.call(data, FLAG, *args)
        lines = data.splitlines()
        random.Random(145).shuffle(lines)
        self.assertEqual(self.call(b"\n".join(lines + lines[:1]), *args, FLAG), raw)
        doc = json.loads(raw)
        self.check_layout(doc, problem, True)
        return ranks(doc)

    def test_coordinated_moves_and_global_height(self):
        moved = self.verify(GROUP)
        self.assertEqual([moved[v] for v in "xzy"], [5, 5, 6])
        # A taller disconnected chain permits d,e,f to advance one layer.
        moved = self.verify(HEIGHT)
        self.assertEqual([moved[v] for v in "def"], [1, 2, 3])
        self.verify("ab bc cd xd yd zd")
        self.verify("aa bb cc")
        self.verify("ab ba ac ca bb")

    def test_multiplicity_and_least_optimum(self):
        # Two outbound links pull x,y toward e. Bundling leaves a tie.
        normal = self.verify(CYCLE)
        self.assertEqual((normal["x"], normal["y"]), (3, 3))
        collapsed = self.verify(CYCLE, "--collapse-cycles", visible="ab bc cd de ax xe ae")
        self.assertEqual(collapsed["x"], 1)
        # Independent slack choices on two routes must both be as early as possible.
        ties = self.verify("ab bc cd de ef ax xf ay yz zf af")
        self.assertEqual([ties[v] for v in "xyz"], [1, 1, 2])

    def test_order_after_compaction(self):
        data = source(GROUP)
        old, new = ("--before", "a", "x"), ("--before", "x", "f")
        self.call(data, *old, *REPORT)
        self.call(data, FLAG, *old, *REPORT, status=1)
        self.call(data, *new, *REPORT, status=1)
        doc = json.loads(self.call(data, FLAG, *new, *ZERO, *REPORT))
        ids = [node["id"] for node in doc["nodes"]]
        self.assertEqual([ids[v] for v in doc["layers"][5]], ["x", "f", "z"])
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder) / "saved.order"
            saved.write_bytes(self.call(data, *ZERO, *ORDER))
            self.call(data, FLAG, "--order-file", saved, *REPORT, status=1)
            reused = json.loads(self.call(data, FLAG, "--reuse-order", saved, *ZERO, *REPORT))
            self.assertEqual(reused["order_reuse"]["pairs"], [[ids.index("x"), ids.index("z")]])
            self.assertEqual(reused["compaction"], doc["compaction"])
            saved.write_bytes(self.call(data, FLAG, *ZERO, *new, *ORDER))
            replay = json.loads(self.call(data, FLAG, "--order-file", saved, *ZERO, *REPORT))
            self.assertEqual(replay["layers"], doc["layers"])
        self.call(data, FLAG, FLAG, *REPORT, status=2)

    def test_pair_with_geometry_and_sifting(self):
        args = (FLAG, "--geometry", "--sift", "3", "--direction", "rl", "--exact-budget", "0")
        old, current = GROUP + " ag", GROUP + " ag ax"
        singles = []
        for spec in (old, current):
            doc = json.loads(self.call(source(spec), *args, *REPORT))
            self.check_layout(doc, Problem(spec), True, canonical=False)
            self.assertEqual(len(doc["geometry"]["edges"]), len(doc["paths"]))
            self.assertEqual(doc["sifting"]["radius"], 3)
            singles.append(doc)
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "before.rank"
            base.write_bytes(source(old))
            pair = json.loads(self.call(source(current), "--compare", base, "--compare-view",
                                        "both", *args, *REPORT))
        self.assertEqual([v["layout"] for v in pair["panels"]], singles)
        a, b = map(ranks, singles)
        changes = [dict(id=v, before=a[v], after=b[v]) for v in sorted(a) if a[v] != b[v]]
        self.assertTrue(changes)
        self.assertEqual(pair["order_comparison"]["moved_layers"], changes)

    def test_seeded_graphs(self):
        for seed in range(18):
            rng = random.Random(1450 + seed)
            ids = rng.sample(list("abcdefghi"), 8)
            edges = {a+b for a, b in combinations(ids, 2) if rng.random() < .25}
            edges.update(a+b for a, b in zip(ids, ids[1:4]))
            edges.add(ids[-1]+ids[3])
            if seed % 3 == 0:
                edges.update((ids[1]+"z", "z"+ids[1], "z"+ids[3], "zz"))
            with self.subTest(seed=seed):
                self.verify(" ".join(sorted(edges)))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
