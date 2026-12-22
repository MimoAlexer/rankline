"""Check corridor selection by enumerating exact-length walks, including revisits."""

from collections import defaultdict
from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
CORRIDOR, DETOUR = "--corridor", "--detour"
MARK, GROUP = "--highlight", "--collapse-cycles"
REPORT = ("--output-format", "report", "--geometry")
MAX = 2**64 - 1
ARCS = {tuple(e) for e in "sx sy xu xv yu yv ut vt xy yx ux xx uu uv vu ss tt ta as tb bt sd de dd ft gf gg ww".split()}
NODES = {v for edge in ARCS for v in edge} | {"alone"}


def source(nodes, arcs):
    lines = ['title "Connections & returns"']
    lines.extend(f'node {v} "Stop {v} <Δ>"' for v in sorted(nodes, reverse=True))
    for a, b in sorted(arcs):
        # Label assignment must be stable across both full and filtered exports.
        tag = f' "{a} → {b} & go"' if (ord(a[-1])+ord(b[-1])) % 3 else ""
        lines.append(f"{a}->{b}{tag}")
    if arcs:
        lines.append(lines[-1])
    return "\n".join(lines).encode()


def walks(nodes, arcs, start, target, detour):
    """Propagate multiplicity and union of all prefixes of a given length.

    An edge on any successful walk has a simple prefix to its tail and
    a simple suffix from its head. Thus 2*n-1 hops suffice for every edge.
    """
    states = {start: (1, {start}, set())}
    chosen, links = set(), set()
    distance = None
    for length in range(2*len(nodes)):
        if target in states:
            ways, vertices, traversed = states[target]
            if distance is None:
                distance, shortest = length, ways
            chosen.update(vertices)
            links.update(traversed)
        if distance is not None and detour is not None and length >= distance+detour:
            break
        following = defaultdict(lambda: [0, set(), set()])
        for a, b in arcs:
            if a in states:
                count, prefix, used = states[a]
                item = following[b]
                item[0] += count
                item[1].update(prefix | {b})
                item[2].update(used | {(a, b)})
        states = following
    if distance is None:
        return None
    meta = dict(mode="corridor", original_nodes=len(nodes), original_edges=len(arcs),
                start=start, target=target, distance=distance, shortest_paths=str(shortest),
                detour=detour)
    return chosen, links, meta


def positions(items, kept):
    return [i for i, item in enumerate(sorted(items)) if item in kept]


def highlight(nodes, arcs, chosen, links, collapse):
    result = {}
    if collapse:
        result.update(original_nodes=positions(nodes, chosen), original_edges=positions(arcs, links))
        reach = {v: {v} for v in nodes}
        for a, b in arcs:
            reach[a].add(b)
        for k in sorted(nodes):
            for row in reach.values():
                if k in row:
                    row.update(reach[k])
        owner = {v: min(u for u in reach[v] if v in reach[u]) for v in nodes}

        def bundles(edges):
            return {(owner[a], owner[b]) for a, b in edges if owner[a] != owner[b]}

        nodes, chosen = set(owner.values()), {owner[v] for v in chosen}
        arcs, links = bundles(arcs), bundles(links)
    result.update(nodes=positions(nodes, chosen), paths=positions(arcs, links))
    return result


class Corridor(unittest.TestCase):
    def cli(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def verify(self, nodes, arcs, start, target, detour, *opts):
        data = source(nodes, arcs)
        result = walks(nodes, arcs, start, target, detour)
        args = [CORRIDOR, start, target]
        if detour is not None:
            args.extend([DETOUR, str(detour)])
        if result is None:
            self.cli(data, *args, *opts, *REPORT, status=1)
            return
        chosen, links, expected = result
        raw = self.cli(data, *args, *opts, *REPORT)
        doc = json.loads(raw)
        self.assertEqual(doc.pop("selection"), expected)
        if MARK in opts:
            self.assertEqual(doc.pop("highlight"), highlight(nodes, arcs, chosen, links, GROUP in opts))
            baseline = self.cli(data, *(arg for arg in opts if arg != MARK), *REPORT)
        else:
            baseline = self.cli(source(chosen, links), *opts, *REPORT)
        self.assertEqual(doc, json.loads(baseline))
        if detour == 0 and MARK not in opts:
            output = ("--output-format", "json")
            self.assertEqual(self.cli(data, *args, *opts, *output),
                             self.cli(data, "--route", start, target, *opts, *output))
        return json.loads(raw)

    def test_cycles_and_exact_boundaries(self):
        prior = set()
        for n in (0, 1, 2, 4, 5, MAX, None):
            doc = self.verify(NODES, ARCS, "s", "t", n)
            info = doc["selection"]
            self.assertEqual((info["distance"], info["shortest_paths"]), (3, "4"))
            ids = [node["id"] for node in doc["nodes"]]
            links = {(ids[p[0]], ids[p[-1]]) for p in doc["paths"]}
            self.assertTrue(prior <= links)
            prior = links
            self.assertEqual(("x", "y") in links, n != 0)
            self.assertEqual(("t", "a") in links, n is None or n >= 5)
            self.assertFalse(set("defgw") & set(ids))
        self.verify(NODES, ARCS, "s", "w", MAX)
        self.verify(NODES, ARCS, "s", "w", None, MARK)

    def test_zero_hop_and_positive_returns(self):
        for n in (0, 1, 2, 4, 5, None, MAX):
            doc = self.verify(NODES, ARCS, "s", "s", n)
            self.assertEqual(doc["selection"]["shortest_paths"], "1")
            self.assertEqual(len(doc["paths"]) == 0, n == 0)
        self.verify(NODES, ARCS, "alone", "alone", None)
        self.verify(NODES, ARCS, "alone", "alone", 0, MARK, GROUP)

    def test_projection_and_paired_views(self):
        old = ARCS - {("t", "a"), ("u", "x")}
        new = old | {("x", "t")}
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)/"before.rank"
            base.write_bytes(source(NODES, old))
            self.cli(source(NODES, new), "--compare", base, "--change-context", "1",
                     CORRIDOR, "s", "t", status=2)
            for opts in [(), (MARK,), (GROUP,), (MARK, GROUP)]:
                singles = [self.verify(NODES, edges, "s", "t", 1, *opts) for edges in (old, new)]
                raw = self.cli(source(NODES, new), "--compare", base, "--compare-view", "both",
                               DETOUR, "1", CORRIDOR, "s", "t", *opts, *REPORT)
                self.assertEqual([p["layout"] for p in json.loads(raw)["panels"]], singles)

    def test_seeded_walks(self):
        for seed in range(8):
            rng = random.Random(1590+seed)
            ids = rng.sample(list("abcdefghi"), rng.randint(5, 9))
            start, mid, end = ids[:3]
            arcs = {(a, b) for a, b in product(ids, repeat=2) if rng.random() < .28}
            arcs.update({(start, mid), (mid, end), (end, start)})
            for n in (0, seed+1, None):
                opts = (MARK,) if seed % 2 else ()
                with self.subTest(seed=seed, detour=n):
                    self.verify(set(ids), arcs, start, end, n, *opts)

    def test_large_exact_count(self):
        stages = 70
        edges = {(f"p{i}", f"{v}{i}") for i in range(stages) for v in "ab"}
        edges |= {(f"{v}{i}", f"p{i+1}") for i in range(stages) for v in "ab"}
        edges.add(("p1", "p1"))
        nodes = {v for edge in edges for v in edge}
        doc = self.verify(nodes, edges, "p0", "p70", 1)
        self.assertEqual(doc["selection"]["shortest_paths"], str(2**stages))
        self.assertEqual(len(doc["paths"]), len(edges))

    def test_checks_and_invalid_queries(self):
        data = source(NODES, ARCS)
        query = (CORRIDOR, "s", "t")
        checks = (*query, "--check", "--acyclic")
        self.cli(data, *checks, DETOUR, "0")
        self.cli(data, *checks, DETOUR, "1", GROUP, status=3)
        self.cli(data, *checks, DETOUR, "0", MARK, status=3)
        for a, b in (("absent", "t"), ("s", "absent")):
            self.cli(data, CORRIDOR, a, b, status=1)
        for args in [(CORRIDOR,), (CORRIDOR, "s"), (DETOUR, "1"), ("--route", "s", "t", DETOUR, "1"),
                     (*query, *query), (*query, "--route", "s", "t"), (*query, "--focus", "s"),
                     (*query, "--longest"), (*query, "--hops", "1"), (*query, "--walk", "out"),
                     (*query, "--explain-route"), (*query, DETOUR),
                     (*query, DETOUR, "0", DETOUR, "1")]:
            self.cli(data, *args, status=2)
        for value in ("", "-1", "1.2", "2x", str(MAX+1), "9"*50):
            self.cli(data, *query, DETOUR, value, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
