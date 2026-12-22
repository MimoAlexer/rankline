"""Verify corridor explanations using all simple paths and returned walk witnesses."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
REPORT = ("--output-format", "report")
EXPLAIN, WEIGHT = "--explain-corridor", "--weighted"
MARK, GROUP, REDUCE = "--highlight", "--collapse-cycles", "--reduce-transitive"
MAX = 2**64-1
# At m, a and d are the least tight neighbors even though the cheaper prefixes
# through y and reverse prefixes through v reach their neighbors first.
ARCS = {tuple(e): label for e, label in [
    ("sz", "5"), ("za", "03"), ("am", None), ("sb", "1"), ("by", "1"), ("ym", "7"),
    ("md", None), ("dx", "3"), ("xt", "5"), ("mv", "07"), ("vj", "1"), ("jt", "1"),
    ("ay", "12"), ("ya", "12"), ("mm", "5"), ("ts", "3"), ("su", "6"), ("uw", None),
    ("ft", "01"), ("no", "8"), ("on", None)
]}
ARCS["Δ stop", "f"] = "2"
IDLE = 'idle "A"'


def source(edges, shuffle=False):
    lines = [f'node {json.dumps(IDLE)}']
    for (a, b), label in edges.items():
        link = f'"{a}" -> "{b}"'
        lines.append(link + (f' "{label}"' if label else ""))
    lines.append(lines[-1])
    if shuffle:
        random.Random(161).shuffle(lines)
    return "\n".join(lines).encode()


def distances(costs, root):
    """Enumerate every simple path from root, even nonoptimal prefixes."""
    pending = [((root,), 0)]
    best, neighbor = {root: 0}, {}
    while pending:
        path, price = pending.pop()
        u = path[-1]
        for (a, b), cost in costs.items():
            if u != a or b in path:
                continue
            total = price+cost
            if b not in best or (total, a) < (best[b], neighbor[b]):
                best[b], neighbor[b] = total, a
            pending.append((path+(b,), total))
    return best, neighbor


def reference(edges, start, target, detour, weighted):
    ids = sorted({v for e in edges for v in e} | {IDLE})
    index = {v: i for i, v in enumerate(ids)}
    costs = {e: int(value or 1) if weighted else 1 for e, value in edges.items()}
    front, previous = distances(costs, start)
    back, following = distances({(b, a): cost for (a, b), cost in costs.items()}, target)
    distance = front[target]

    def through(a, b, toll=0):
        extra = front[a]+toll+back[b]-distance if a in front and b in back else None
        return dict(extra=extra, selected=extra is not None and (detour is None or extra <= detour))

    nodes = [dict(id=v, from_start=front.get(v), to_target=back.get(v),
                  previous=index.get(previous.get(v)), next=index.get(following.get(v)),
                  **through(v, v)) for v in ids]
    links = [{"from": index[a], "to": index[b], "cost": price, **through(a, b, price)}
             for (a, b), price in sorted(costs.items())]
    excluded = [item["extra"] for item in nodes+links if item["extra"] is not None and not item["selected"]]
    return dict(nodes=nodes, edges=links, next_detour=min(excluded, default=None))


def query(start, target, n, *opts):
    args = ("--corridor", start, target, *opts)
    return args if n is None else (*args, "--detour", str(n))


class CorridorAnalysis(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        return p

    def witnesses(self, analysis, selection):
        nodes = analysis["nodes"]
        links = {(e["from"], e["to"]): e["cost"] for e in analysis["edges"]}

        def trace(i, step, end):
            seen, cost = set(), 0
            while nodes[i]["id"] != end:
                self.assertNotIn(i, seen)
                seen.add(i)
                j = nodes[i][step]
                self.assertIs(type(j), int)
                cost += links[j, i] if step == "previous" else links[i, j]
                i = j
            self.assertIsNone(nodes[i][step])
            return cost

        for i, node in enumerate(nodes):
            if node["from_start"] is not None:
                self.assertEqual(trace(i, "previous", selection["start"]), node["from_start"])
            if node["to_target"] is not None:
                self.assertEqual(trace(i, "next", selection["target"]), node["to_target"])
        for edge in analysis["edges"]:
            if edge["extra"] is not None:
                cost = (trace(edge["from"], "previous", selection["start"]) + edge["cost"]
                        + trace(edge["to"], "next", selection["target"]))
                self.assertEqual(cost, selection["distance"]+edge["extra"])

    def verify(self, edges, a, b, n, *opts, queried=None):
        data = source(edges)
        args = query(a, b, n, *opts, "--geometry")
        doc = json.loads(self.call(data, *args, EXPLAIN, *REPORT).stdout)
        expected = reference(edges if queried is None else queried, a, b, n, WEIGHT in opts)
        analysis = doc["corridor_analysis"]
        for key, value in expected.items():
            self.assertEqual(analysis[key], value)
        for row in analysis["nodes"]+analysis["edges"]:
            self.assertIs(type(row["selected"]), bool)
        self.witnesses(analysis, doc["selection"])
        plain = json.loads(self.call(data, *args, *REPORT).stdout)
        self.assertEqual({k: v for k, v in doc.items() if k != "corridor_analysis"}, plain)
        return doc

    def test_ties_revisits_and_one_sided_reachability(self):
        for opts in [(), (WEIGHT,)]:
            for n in (0, 1, 5, 21, MAX, None):
                facts = self.verify(ARCS, "s", "t", n, *opts)["corridor_analysis"]
                nodes = facts["nodes"]
                hub = next(v for v in nodes if v["id"] == "m")
                self.assertEqual(nodes[hub["previous"]]["id"], "a")
                self.assertEqual(nodes[hub["next"]]["id"], "d")
            for n in (0, 4, 5, None):
                self.verify(ARCS, "m", "m", n, *opts, MARK, GROUP)
        self.verify(ARCS, IDLE, IDLE, None, WEIGHT)
        self.verify({("s", "t"): "Walk"}, "s", "t", 0)

    def test_large_detour(self):
        edges = {tuple(e): "1000000000" for e in ("sa", "ab", "bc", "cd", "dt", "ts")}
        for n in (0, 5999999999, 6000000000, MAX):
            info = self.verify(edges, "s", "t", n, WEIGHT)["corridor_analysis"]
            self.assertEqual(info["next_detour"], 6000000000 if n < 6000000000 else None)

    def test_reduction_phase(self):
        edges = {("s", "t"): "1", ("s", "a"): "04", ("a", "t"): "5", ("f", "t"): "2"}
        reduced = edges.copy()
        del reduced["s", "t"]
        for n in (0, 8, None):
            self.verify(edges, "s", "t", n, WEIGHT, REDUCE)
            self.verify(edges, "s", "t", n, WEIGHT, REDUCE, MARK, queried=reduced)
            self.verify(edges, "s", "t", n, WEIGHT, REDUCE, MARK, "--keep-labeled")

    def test_paired_and_shuffled(self):
        edited = {**ARCS, ("s", "t"): "2", ("a", "t"): "4"}
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)/"before.rank"
            base.write_bytes(source(ARCS, shuffle=True))
            for opts in [(WEIGHT,), (GROUP,), (WEIGHT, GROUP, MARK)]:
                singles = [self.verify(edges, "s", "t", 2, *opts) for edges in (ARCS, edited)]
                args = query("s", "t", 2, *opts, "--geometry", EXPLAIN, *REPORT)
                raw = self.call(source(edited, shuffle=True), "--compare", base, "--compare-view", "both", *args)
                self.assertEqual([p["layout"] for p in json.loads(raw.stdout)["panels"]], singles)

    def test_seeded_graphs(self):
        for seed in range(8):
            rng = random.Random(1610+seed)
            ids = rng.sample(list("abcdefghij"), rng.randint(5, 8))
            a, b, c = ids[:3]
            edges = {e: rng.choice(["2", "4", "009", None]) for e in product(ids, repeat=2)
                     if rng.random() < .32}
            edges.update({(a, b): "1", (b, c): None, (c, a): "3"})
            opts = [(), (MARK,), (GROUP,), (MARK, GROUP)][seed % 4]
            with self.subTest(seed=seed):
                self.verify(edges, a, c, seed, *opts)
                self.verify(edges, a, c, seed, *opts, WEIGHT)

    def test_stats_side_report_and_failures(self):
        data = source(ARCS)
        with tempfile.TemporaryDirectory() as folder:
            side = Path(folder)/"explanation.json"
            for n in (0, 5, None):
                args = query("s", "t", n, WEIGHT, EXPLAIN)
                svg = self.call(data, *args, "--report", side)
                stats = self.call(data, *args, "--stats")
                self.assertEqual(svg.stdout, stats.stdout)
                doc = json.loads(side.read_bytes())
                self.assertEqual(doc, json.loads(self.call(data, *args, *REPORT).stdout))
                nxt = doc["corridor_analysis"]["next_detour"]
                self.assertIn(f"next detour {nxt if nxt is not None else 'none'}", stats.stderr.decode())
        for a, b in [("s", "f"), ("n", "t"), ("missing", "t")]:
            self.call(data, *query(a, b, None, WEIGHT, EXPLAIN, *REPORT), status=1)
        q = query("s", "t", 0, EXPLAIN)
        for args in [(EXPLAIN, *REPORT), (EXPLAIN, "--route", "s", "t", *REPORT),
                     q, (*q, "--check"), (*q, EXPLAIN, *REPORT), (*q, "--output-format", "json")]:
            self.call(data, *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
