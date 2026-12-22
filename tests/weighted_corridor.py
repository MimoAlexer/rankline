"""Check weighted corridor reports against exact-length walk enumeration."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
REPORT = ("--output-format", "report", "--geometry")
MARK, GROUP = "--highlight", "--collapse-cycles"
MAX = 2**64 - 1
ARCS = {tuple(e): cost for e, cost in [
    ("st", "0006"), ("sa", "02"), ("at", "4"), ("sb", None), ("bc", "1"), ("cd", "2"),
    ("dt", "2"), ("sp", "7"), ("pt", None), ("ab", "2"), ("as", "3"), ("ts", "4"),
    ("ss", "2"), ("tt", None), ("su", "1"), ("ft", "2"), ("xx", "5")
]}
NODES = {v for edge in ARCS for v in edge} | {"alone"}


def source(nodes, arcs):
    lines = [f'node {v} "Stop {v} Δ"' for v in sorted(nodes, reverse=True)]
    for (a, b), label in sorted(arcs.items(), reverse=True):
        lines.append(f"{a}->{b}" + (" " + json.dumps(label, ensure_ascii=False) if label else ""))
    if arcs:
        lines.append(lines[-1])  # A duplicate input statement must not create another walk.
    return "\n".join(lines).encode()


def oracle(nodes, arcs, start, target, detour):
    """At each hop count track the cheapest walk containing each particular edge.

    For any one edge we can simplify the prefix and suffix independently, so
    at most 2*n-1 hops suffice even for an unlimited allowance. Equal-cost
    multiplicities are tracked separately, with arbitrary precision integers.
    """
    states = {start: (0, 1, {})}
    arrivals, prices = [], {}
    for hops in range(2*len(nodes)):
        if target in states:
            cost, count, seen = states[target]
            arrivals.append((cost, count, hops))
            for e, price in seen.items():
                prices[e] = min(prices.get(e, price), price)
        following = {}
        for (a, b), label in arcs.items():
            if a not in states:
                continue
            cost, count, seen = states[a]
            toll = int(label or 1)
            best, ways, used = following.get(b, (float("inf"), 0, {}))
            if cost+toll < best:
                best, ways = cost+toll, 0
            if cost+toll == best:
                ways += count
            for e, price in seen.items():
                used[e] = min(used.get(e, price+toll), price+toll)
            used[a, b] = min(used.get((a, b), cost+toll), cost+toll)
            following[b] = best, ways, used
        states = following
    if not arrivals:
        return None
    distance = min(c for c, _, _ in arrivals)
    hops = [h for c, _, h in arrivals if c == distance]
    count = sum(n for c, n, _ in arrivals if c == distance)
    kept = {e: arcs[e] for e, price in prices.items() if detour is None or price <= distance+detour}
    chosen = {start, target} | {v for edge in kept for v in edge}
    meta = dict(mode="corridor", start=start, target=target, cost_model="edge_labels",
                original_nodes=len(nodes), original_edges=len(arcs), detour=detour,
                distance=distance, min_hops=min(hops), max_hops=max(hops), shortest_paths=str(count))
    return chosen, kept, meta


def positions(items, chosen):
    return [i for i, item in enumerate(sorted(items)) if item in chosen]


def highlights(nodes, arcs, chosen, kept, overview):
    ids, edges = positions(nodes, chosen), positions(arcs, kept)
    if not overview:
        return dict(nodes=ids, paths=edges)
    groups = [i for i, group in enumerate(overview["components"]) if set(ids).intersection(group)]
    paths = {overview["edges"][i]["path"] for i in edges}
    return dict(nodes=groups, paths=sorted(paths-{None}), original_nodes=ids, original_edges=edges)


class WeightedCorridor(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status:
            self.assertFalse(p.stdout)
            return
        return json.loads(p.stdout)

    def verify(self, nodes, arcs, start, target, detour, *opts):
        data = source(nodes, arcs)
        args = ["--weighted", "--corridor", start, target, *opts]
        if detour is not None:
            args += ["--detour", str(detour)]
        expected = oracle(nodes, arcs, start, target, detour)
        if expected is None:
            return self.call(data, *args, *REPORT, status=1)
        chosen, kept, meta = expected
        doc = self.call(data, *args, *REPORT)
        self.assertEqual(doc["selection"], meta)
        layout = doc.copy()
        del layout["selection"]
        if MARK in opts:
            self.assertEqual(layout.pop("highlight"),
                             highlights(nodes, arcs, chosen, kept, doc.get("overview")))
            baseline = data
        else:
            baseline = source(chosen, kept)
        flags = [arg for arg in opts if arg != MARK]
        self.assertEqual(layout, self.call(baseline, *flags, *REPORT))
        if detour == 0 and MARK not in opts:
            route = self.call(data, "--route", start, target, "--weighted", *opts, *REPORT)
            del route["selection"]
            self.assertEqual(layout, route)
        return doc

    def test_ties_and_returns(self):
        for n in (0, 1, 2, 3, 5, 9, 10, MAX, None):
            doc = self.verify(NODES, ARCS, "s", "t", n)
            meta = doc["selection"]
            self.assertEqual((meta["distance"], meta["shortest_paths"],
                              meta["min_hops"], meta["max_hops"]), (6, "3", 1, 4))
            ids = [v["id"] for v in doc["nodes"]]
            links = {(ids[p[0]], ids[p[-1]]) for p in doc["paths"]}
            self.assertEqual(("t", "s") in links, n is None or n >= 10)
            self.assertEqual(("a", "b") in links, n is None or n >= 3)
        self.verify(NODES, ARCS, "s", "f", MAX)
        self.verify(NODES, ARCS, "x", "t", None, MARK)

    def test_zero_hop(self):
        for n in (0, 1, 2, 4, 5, MAX, None):
            doc = self.verify(NODES, ARCS, "s", "s", n)
            self.assertEqual(len(doc["paths"]) == 0, n in (0, 1))
        self.verify(NODES, ARCS, "alone", "alone", None, MARK, GROUP)

    def test_large_costs(self):
        arcs = {tuple(p): "0001000000000" for p in ("sa", "ab", "bc", "cd", "dt", "ts")}
        for n in (0, 5999999999, 6000000000, MAX-1, MAX, None):
            doc = self.verify(set("sabcdt"), arcs, "s", "t", n)
            self.assertEqual(doc["selection"]["distance"], 5000000000)
            self.assertEqual(len(doc["paths"]), 5 if n in (0, 5999999999) else 6)

    def test_large_count(self):
        # Each stage costs one billion via either one hop or two.
        arcs = {}
        for i in range(66):
            a, b, c = f"p{i}", f"q{i}", f"p{i+1}"
            arcs[a, c], arcs[a, b], arcs[b, c] = "1000000000", None, "999999999"
        arcs["p1", "p1"] = "2"
        data = source({v for e in arcs for v in e}, arcs)
        for n in (1, 2):
            doc = self.call(data, "--corridor", "p0", "p66", "--weighted", "--detour", str(n), *REPORT)
            meta = doc["selection"]
            self.assertEqual((meta["distance"], meta["shortest_paths"],
                              meta["min_hops"], meta["max_hops"]), (66000000000, str(2**66), 66, 132))
            self.assertEqual(len(doc["paths"]), 198 + (n == 2))

    def test_paired_and_collapsed_highlights(self):
        new = ARCS.copy()
        new["s", "t"] = "3"
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)/"before.rank"
            base.write_bytes(source(NODES, ARCS))
            for opts in [(), (MARK,), (MARK, GROUP)]:
                singles = [self.verify(NODES, graph, "s", "t", 2, *opts) for graph in (ARCS, new)]
                pair = self.call(source(NODES, new), "--compare", base, "--compare-view", "both",
                                 "--corridor", "s", "t", "--detour", "2", "--weighted", *opts, *REPORT)
                self.assertEqual([p["layout"] for p in pair["panels"]], singles)

    def test_reduction_order(self):
        data = b's->a "5"\na->t "5"\ns->t "2"\n'
        args = ("--corridor", "s", "t", "--weighted", "--detour", "0", "--reduce-transitive")
        for opts, distance, original, visible, marked in [
                ((), 2, 3, 1, None), ((MARK,), 10, 2, 2, [0, 1]),
                ((MARK, "--keep-labeled"), 2, 3, 3, [2])]:
            doc = self.call(data, *args, *opts, *REPORT)
            self.assertEqual(doc["selection"]["distance"], distance)
            self.assertEqual(doc["selection"]["original_edges"], original)
            self.assertEqual(len(doc["paths"]), visible)
            self.assertEqual(doc.get("highlight", {}).get("paths"), marked)

    def test_seeded_walks(self):
        for seed in range(8):
            rng = random.Random(1600+seed)
            ids = rng.sample(list("abcdefghi"), rng.randint(5, 9))
            a, b, c = ids[:3]
            labels = [None, "00001", "3", "05", "19", "1000000000"]
            arcs = {e: rng.choice(labels) for e in product(ids, repeat=2) if rng.random() < .28}
            arcs.update({(a, b): rng.choice(labels), (b, c): rng.choice(labels), (c, a): "4"})
            for n in (0, seed+2, None):
                opts = [(), (MARK,), (GROUP,), (MARK, GROUP)][seed % 4]
                with self.subTest(seed=seed, detour=n):
                    self.verify(set(ids), arcs, a, c, n, *opts)

    def test_invalid_labels_and_options(self):
        query = ("--corridor", "s", "t", "--weighted")
        for bad in ("0", "000", "+2", "-1", "1.5", "2e3", " 1", "٣", "1000000001", "9"*80):
            graph = source(set("stx"), {("s", "t"): "1", ("x", "x"): bad})
            self.call(graph, *query, *REPORT, status=1)
        self.call(b's->s "0"', "--weighted", "--corridor", "s", "s", "--detour", "0", status=1)
        for more in [("--weighted",), ("--explain-route",), ("--detour", str(MAX+1))]:
            self.call(source(NODES, ARCS), *query, *more, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
