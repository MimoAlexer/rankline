"""Verify optimal link-disjoint routes and a matching cut by explicit path packing."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
MARK, GROUP = "--highlight", "--collapse-cycles"


def graph(pairs):
    return {tuple(pair): None for pair in pairs.split()}


def optima(arcs, start, target, weighted):
    """Positive costs make enumeration of simple paths sufficient, even in cycles."""
    stack, routes = [((start,), 0)], {}
    while stack:
        path, cost = stack.pop()
        if path[-1] == target:
            routes[path] = cost
            continue
        for (a, b), label in arcs.items():
            if path[-1] == a and b not in path:
                step = int(label or "1") if weighted else 1
                stack.append((path + (b,), cost + step))
    best = min(routes.values())
    return best, {p: frozenset(zip(p, p[1:])) for p in routes if routes[p] == best}


def packing(routes):
    """Choose zero or one path per first link, rejecting any later link collision."""
    groups = {}
    for path, links in routes.items():
        if links:
            groups.setdefault(path[1], [frozenset()]).append(links)
    best = 0
    for choice in product(*groups.values()):
        if sum(map(len, choice)) == len(set().union(*choice)):
            best = max(best, sum(bool(links) for links in choice))
    return best


def source(arcs, start, target, seed):
    names = {v for edge in arcs for v in edge} | {start, target, "0 spare"}
    lines = ["node " + json.dumps(v, ensure_ascii=False) for v in sorted(names)]
    for (a, b), label in sorted(arcs.items()):
        pair = " -> ".join(json.dumps(v, ensure_ascii=False) for v in (a, b))
        lines.append(pair + (f' "{label}"' if label else ""))
    if arcs:
        lines.append(lines[-1])  # A duplicate declaration adds no link capacity.
    if seed:
        random.Random(seed).shuffle(lines)
    return "\n".join(lines).encode()


class Disjoint(unittest.TestCase):
    def verify(self, arcs, start="s", target="t", *, weighted=False, known=None, views=False):
        best, routes = optima(arcs, start, target, weighted)
        count = packing(routes)
        if known is not None:
            self.assertEqual(count, known)
        args = [BINARY, "--route", start, target, "--explain-route", "--output-format", "report"]
        if weighted:
            args.append("--weighted")
        original = None
        displays = [(), (), (MARK,), (GROUP,), (MARK, GROUP)] if views else [()]
        for index, flags in enumerate(displays):
            data = source(arcs, start, target, index)
            p = subprocess.run([*args, *flags], input=data, capture_output=True, timeout=10)
            self.assertEqual(p.returncode, 0, (flags, p.stderr[:500]))
            self.assertFalse(p.stderr)
            doc = json.loads(p.stdout)
            self.assertEqual(doc["selection"]["distance"], best)
            self.assertEqual(doc["selection"]["shortest_paths"], str(len(routes)))
            cert = doc["route_analysis"]["link_disjoint"]
            if original is None:
                original = cert
            else:
                self.assertEqual(cert, original, flags)

        self.assertEqual(set(original), {"count", "paths", "cut"})
        self.assertIs(type(original["count"]), int)
        self.assertEqual(original["count"], count)
        paths = original["paths"]
        self.assertEqual(len(paths), count)
        self.assertEqual(paths, sorted(paths))
        cut = [(e["from"], e["to"]) for e in original["cut"]]
        self.assertEqual(len(cut), count)
        self.assertEqual(cut, sorted(set(cut)))
        self.assertEqual(original["cut"], [{"from": a, "to": b} for a, b in cut])
        removed = set(cut)
        used = set()
        for path in paths:
            self.assertIsInstance(path, list)
            self.assertIn(tuple(path), routes)
            links = routes[tuple(path)]
            self.assertTrue(used.isdisjoint(links), path)
            used.update(links)
            self.assertEqual(len(removed & links), 1)
        # Check the cut against every optimum, including paths omitted from the packing.
        for route, links in routes.items():
            if links:
                self.assertFalse(removed.isdisjoint(links), (route, cut))
        return original

    def test_rerouting_and_id_order(self):
        # Taking s-a-x-t greedily prevents either remaining path from fitting.
        trap = graph("sa sb ax ay bx xt yt ts aa xa")
        cert = self.verify(trap, known=2, views=True)
        self.assertEqual(cert["paths"], [list("sayt"), list("sbxt")])
        rename = dict(zip("sabxyt", ['Ω "start"', "n2", "n10", "δ", "01", "A & B"]))
        renamed = {(rename[a], rename[b]): w for (a, b), w in trap.items()}
        self.verify(renamed, rename["s"], rename["t"], known=2, views=True)
        # Collapsing the two four-node cycles bundles all four routes into one chain.
        chain = graph("sa sb sc sd ak al bl bm cm cn dk kt lt mt nt ab bc cd da kl lm mn nk")
        self.verify(chain, known=4, views=True)

    def test_shared_vertex_and_interior_cut(self):
        # Three independent arrivals and departures share the same mandatory hub.
        hub = graph("sa sb sc ah bh ch hx hy hz xt yt zt ts hh")
        self.verify(hub, known=3, views=True)
        # Three links at each terminal, but the unique minimum cut mixes both sides.
        narrow = graph("sa sb sc ax bx cy cz xt yt zt ts")
        cert = self.verify(narrow, known=2, views=True)
        self.assertEqual(cert["cut"], [{"from": "s", "to": "c"}, {"from": "x", "to": "t"}])
        self.verify(graph("sa sb am bm mn nx ny xt yt ts"), known=1, views=True)

    def test_direct_ties_and_empty_path(self):
        arcs = graph("st sa at sb bc ct sd dt ts cc ca")
        arcs.update({("s", "t"): "0003", ("a", "t"): "2", ("d", "t"): "1000000000"})
        self.verify(arcs, known=1, views=True)
        self.verify(arcs, weighted=True, known=3, views=True)
        self.verify(arcs, "c", "c", weighted=True, known=0, views=True)
        self.verify({}, "alone", "alone", known=0, views=True)

    def test_seeded_cycles(self):
        for seed in range(16):
            rng = random.Random(1420 + seed)
            names = rng.sample(list("abcdefghi"), 8)
            start, end = names[:2]
            left, right = names[2:5], names[5:]
            arcs = {(u, v): rng.choice(["4", "7", "10"]) for u, v in product(names, repeat=2)
                    if rng.random() < .16}
            arcs[end, start] = "2"
            arcs.pop((start, end), None)
            for a, b in zip(left, right):
                arcs[start, a] = arcs[b, end] = None
                arcs[a, b] = rng.choice(["1", "02", "4"])
            for a, b in product(left, right):
                if rng.random() < .45:
                    arcs[a, b] = rng.choice([None, "01", "2"])
            for weighted in (False, True):
                with self.subTest(seed=seed, weighted=weighted):
                    self.verify(arcs, start, end, weighted=weighted, views=seed < 2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
