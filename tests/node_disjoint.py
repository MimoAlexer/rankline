"""Verify internally node-disjoint optimal routes by exhaustive vertex deletion."""

from itertools import combinations, product
import json
from math import inf
from pathlib import Path
import random
import subprocess
import sys
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
MARK, GROUP = "--highlight", "--collapse-cycles"


def graph(pairs):
    return {tuple(pair): None for pair in pairs.split()}


def distance(costs, start, end, blocked=(), removed=()):
    """Relax the surviving original graph, allowing longer detours after a cut."""
    dist = {start: 0}
    arcs = [(u, v, w) for (u, v), w in costs.items()
            if u not in blocked and v not in blocked and (u, v) not in removed]
    while True:
        old = dist.copy()
        for u, v, cost in arcs:
            candidate = old.get(u, inf) + cost
            if candidate < dist.get(v, inf):
                dist[v] = candidate
        if dist == old:
            return dist.get(end, inf)


def cuts(costs, start, end):
    """Find every smallest vertex cut after excluding the optimal direct link."""
    best = distance(costs, start, end)
    assert best < inf
    if start == end:
        return best, False, {()}
    direct = costs.get((start, end)) == best
    removed = {(start, end)} if direct else set()
    others = sorted({v for edge in costs for v in edge} - {start, end})
    for size in range(len(others) + 1):
        hits = {blocked for blocked in combinations(others, size)
                if distance(costs, start, end, blocked, removed) > best}
        if hits:
            return best, direct, hits
    raise AssertionError("no vertex cut")


def source(arcs, start, end, seed):
    nodes = sorted({v for e in arcs for v in e} | {start, end, "0 spare"})
    edges = [[a, b] + ([label] if label else []) for (a, b), label in sorted(arcs.items())]
    if seed:
        rng = random.Random(seed)
        rng.shuffle(nodes)
        rng.shuffle(edges)
    return json.dumps(dict(nodes=nodes, edges=edges), ensure_ascii=False).encode()


class NodeDisjoint(unittest.TestCase):
    def verify(self, arcs, start="s", end="t", *, weighted=False, known=None, views=False):
        costs = {e: int(label or "1") if weighted else 1 for e, label in arcs.items()}
        best, direct, possibilities = cuts(costs, start, end)
        expected = len(next(iter(possibilities))) + int(direct)
        args = [BINARY, "--input-format", "json", "--output-format", "report",
                "--route", start, end, "--explain-route"]
        if weighted:
            args.append("--weighted")
        modes = [(), (), (MARK,), (GROUP,), (MARK, GROUP)] if views else [()]
        records = []
        for index, flags in enumerate(modes):
            p = subprocess.run([*args, *flags], input=source(arcs, start, end, index),
                               capture_output=True, timeout=10)
            self.assertEqual(p.returncode, 0, (flags, p.stderr[:500]))
            self.assertFalse(p.stderr)
            doc = json.loads(p.stdout)
            self.assertEqual(doc["selection"]["distance"], best)
            facts = doc["route_analysis"]
            records.append((facts["node_disjoint"], facts["link_disjoint"]))
            self.assertEqual(records[-1], records[0], flags)

        nodes, links = records[0]
        self.assertEqual(set(nodes), {"count", "paths", "cut_nodes", "direct_link"})
        self.assertIs(type(nodes["count"]), int)
        self.assertIs(nodes["direct_link"], direct)
        self.assertEqual(nodes["count"], expected)
        self.assertIsInstance(nodes["cut_nodes"], list)
        self.assertIn(tuple(nodes["cut_nodes"]), possibilities)  # Sorted original IDs.
        self.assertEqual(len(nodes["cut_nodes"]) + direct, expected)
        self.assertGreaterEqual(links["count"], expected)
        if known is not None:
            self.assertEqual((expected, links["count"]), known)
        # An equally sized feasible packing and separating cut prove maximality.
        for cert in (nodes, links):
            paths = cert["paths"]
            self.assertEqual(len(paths), cert["count"])
            self.assertEqual(paths, sorted(paths))
            self.assertEqual(paths.count([start, end]), int(direct))
            seen = set()
            for path in paths:
                self.assertIsInstance(path, list)
                self.assertGreaterEqual(len(path), 2)
                self.assertEqual((path[0], path[-1]), (start, end))
                self.assertEqual(len(set(path)), len(path))
                steps = list(zip(path, path[1:]))
                self.assertEqual(sum(costs[edge] for edge in steps), best)
                used = path[1:-1] if cert is nodes else steps
                self.assertTrue(seen.isdisjoint(used), (path, seen))
                seen.update(used)
        cut = [(e["from"], e["to"]) for e in links["cut"]]
        self.assertEqual(cut, sorted(set(cut)))
        self.assertEqual(len(cut), links["count"])
        if start != end:
            self.assertGreater(distance(costs, start, end, removed=set(cut)), best)
        return nodes

    def test_shared_hub_and_direct_alternative(self):
        # All nine indirect optima share one hub but three can avoid sharing links.
        arcs = graph("sa sb sc ah bh ch hx hy hz xt yt zt ts hh")
        self.verify(arcs, known=(1, 3), views=True)
        arcs["s", "t"] = "0004"
        tied = self.verify(arcs, weighted=True, known=(2, 4), views=True)
        self.assertEqual(tied["cut_nodes"], ["h"])
        self.verify(arcs, known=(1, 1), views=True)
        arcs["s", "t"] = "5"  # Removing h leaves a slower route intact.
        self.verify(arcs, weighted=True, known=(1, 3), views=True)

    def test_reassignment_and_bundled_links(self):
        # A greedy choice through a-x prevents the second path.
        trap = graph("sa sb ax ay bx xt yt ab ba xy yx")
        cert = self.verify(trap, known=(2, 2), views=True)
        self.assertEqual(cert["paths"], [list("sayt"), list("sbxt")])
        # Each hub is the only cut of its half. Renaming breaks traversal-ID order.
        arcs = graph("sa sb sc sd ap bp cq dq px py qu qv xt yt ut vt ts")
        rename = {"p": 'Ω "gate"', "q": "n10", "s": "z & east", "t": "001"}
        renamed = {(rename.get(a, a), rename.get(b, b)): w for (a, b), w in arcs.items()}
        cert = self.verify(renamed, rename["s"], rename["t"], known=(2, 4), views=True)
        self.assertEqual(cert["cut_nodes"], [rename["q"], rename["p"]])

    def test_unequal_hop_counts_and_singletons(self):
        arcs = graph("st sa at sb bc ct sd de ef ft ts ss")
        arcs.update({("s", "t"): "4", ("a", "t"): "3", ("b", "c"): "02"})
        self.verify(arcs, weighted=True, known=(4, 4), views=True)
        self.verify(arcs, "s", "s", weighted=True, known=(0, 0), views=True)
        self.verify({}, "solo", "solo", known=(0, 0), views=True)

    def test_seeded_cycles(self):
        for seed in range(16):
            rng = random.Random(1430 + seed)
            ids = rng.sample(list("abcdefghi"), rng.randint(5, 9))
            start, a, b, end = ids[:4]
            arcs = {(u, v): rng.choice([None, "01", "2", "6", "1000000000"])
                    for u, v in product(ids, repeat=2) if rng.random() < .23}
            arcs[start, a], arcs[a, end] = "1", "3"
            arcs[start, b], arcs[b, end] = "02", "2"
            arcs[end, start] = "5"
            if seed % 3 == 0:
                arcs[start, end] = "4"
            for weighted in (False, True):
                with self.subTest(seed=seed, weighted=weighted):
                    self.verify(arcs, start, end, weighted=weighted, views=seed < 2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
