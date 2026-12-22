"""Check minimum-cost route selection independently by enumerating simple paths."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT = "--output-format"
REPORT = (OUT, "report")
TITLE = "Costs & choices"
ARCS = {tuple(edge): weight for edge, weight in [
    ("st", "005"), ("sa", "0002"), ("at", "3"), ("sb", None), ("ba", None),
    ("bc", "1"), ("sc", "2"), ("cd", "2"), ("dt", None), ("sd", "5"),
    ("ab", "1"), ("ac", "1"), ("ds", "1"), ("ts", "0001"), ("aa", "1"),
    ("cc", "1"), ("zz", "7"), ("ua", "1"),
]}
NODES = set("abcdstuz") | {"alone"}


def source(nodes, arcs):
    lines = [f'title "{TITLE}"']
    lines += [f'node {v} "Stop {v} Δ"' for v in sorted(nodes, reverse=True)]
    for (a, b), weight in sorted(arcs.items(), reverse=True):
        lines.append(f"{a}->{b}" + (f' "{weight}"' if weight else ""))
    if arcs:
        lines += lines[-2:] if len(arcs) > 1 else lines[-1:]
    return "\n".join(lines).encode()


def oracle(arcs, start, target):
    """A positive-cost optimum never repeats a node, even in an SCC."""
    todo, routes = [((start,), 0)], []
    while todo:
        path, cost = todo.pop()
        if path[-1] == target:
            routes.append((path, cost))
            continue
        for (a, b), label in arcs.items():
            if a == path[-1] and b not in path:
                todo.append((path+(b,), cost+int(label or "1")))
    if not routes:
        return None
    distance = min(cost for _, cost in routes)
    best = [path for path, cost in routes if cost == distance]
    hops = [len(path)-1 for path in best]
    chosen = {v for path in best for v in path}
    links = {e for path in best for e in zip(path, path[1:])}
    return chosen, links, distance, min(hops), max(hops), len(best)


def exported(nodes, arcs, links):
    edges = []
    for a, b in sorted(links):
        edge = {"from": a, "to": b}
        if arcs[a, b] is not None:
            edge["label"] = arcs[a, b]
        edges.append(edge)
    return dict(title=TITLE, direction="tb", edges=edges,
                nodes=[dict(id=v, label=f"Stop {v} Δ") for v in sorted(nodes)])


class Weighted(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status:
            self.assertEqual(p.stdout, b"")
        return p.stdout

    def verify(self, nodes, arcs, start, target, *, known=None, svg=False):
        data = source(nodes, arcs)
        args = ("--route", start, target, "--weighted")
        result = known if known is not None else oracle(arcs, start, target)
        if result is None:
            self.call(data, *args, *REPORT, status=1)
            self.call(data, "--highlight", *args, *REPORT, status=1)
            return
        selected, kept, cost, fewest, most, count = result
        meta = dict(mode="route", start=start, target=target, cost_model="edge_labels",
                    original_nodes=len(nodes), original_edges=len(arcs), distance=cost,
                    min_hops=fewest, max_hops=most, shortest_paths=str(count))
        graph = json.loads(self.call(data, *args, OUT, "json"))
        self.assertEqual(graph, exported(selected, arcs, kept))
        report = json.loads(self.call(data, *args, *REPORT))
        self.assertEqual(report["selection"], meta)
        ids = [v["id"] for v in report["nodes"]]
        self.assertEqual(ids, sorted(selected))
        self.assertEqual([(ids[p[0]], ids[p[-1]]) for p in report["paths"]], sorted(kept))
        self.assertEqual([label and label["text"] for label in report["edge_labels"]],
                         [arcs[edge] for edge in sorted(kept)])

        full = json.loads(self.call(data, "--geometry", *REPORT))
        marked = json.loads(self.call(data, "--weighted", "--highlight", "--route", start, target,
                                      "--geometry", *REPORT))
        self.assertEqual(marked.pop("selection"), meta)
        self.assertEqual(marked.pop("highlight"), {
            "nodes": [i for i, v in enumerate(sorted(nodes)) if v in selected],
            "paths": [i for i, e in enumerate(sorted(arcs)) if e in kept],
        })
        self.assertEqual(marked, full)
        if svg:
            root = ET.fromstring(self.call(data, *args, "--highlight"))
            expected = {"node": nodes, "edge": set(arcs), "edge-label": {e for e in arcs if arcs[e]}}
            for kind, keys in expected.items():
                seen = []
                for elem in root.iter():
                    if elem.get("class") != kind:
                        continue
                    key = elem.get("data-id") if kind == "node" else (elem.get("data-from"), elem.get("data-to"))
                    seen.append(key)
                    included = key in (selected if kind == "node" else kept)
                    self.assertEqual(elem.get("data-highlight"), "true" if included else "false")
                self.assertCountEqual(seen, keys)
        return meta

    def test_ties_and_expensive_shortcut(self):
        result = self.verify(NODES, ARCS, "s", "t", svg=True)
        self.assertEqual((result["distance"], result["shortest_paths"]), (5, "5"))
        self.assertEqual((result["min_hops"], result["max_hops"]), (1, 4))
        changed = ARCS.copy()
        changed["s", "t"] = "006"
        result = self.verify(NODES, changed, "s", "t", svg=True)
        self.assertEqual((result["min_hops"], result["max_hops"], result["shortest_paths"]),
                         (2, 4, "4"))
        # The same graph still has a single one-hop route when costs are disabled.
        plain = json.loads(self.call(source(NODES, changed), "--route", "s", "t", *REPORT))
        self.assertEqual(plain["selection"]["distance"], 1)
        self.assertNotIn("cost_model", plain["selection"])

    def test_empty_path_and_unreachable(self):
        for name in ("a", "z", "alone"):
            result = self.verify(NODES, ARCS, name, name, svg=True)
            self.assertEqual((result["distance"], result["shortest_paths"]), (0, "1"))
        self.verify(NODES, ARCS, "s", "z")
        self.verify(NODES, ARCS, "alone", "s")

    def test_overflow_decoy(self):
        # The long route costs 4,300,000,000. A wrapping 32-bit accumulator
        # would incorrectly report it as cheaper than the one-hop optimum.
        arcs = {tuple(p): "1000000000" for p in ("sa", "ab", "bc", "cd", "st")}
        arcs["d", "t"] = "300000000"
        result = self.verify(set("sabcdt"), arcs, "s", "t")
        self.assertEqual(result["distance"], 10**9)
        del arcs["s", "t"]
        result = self.verify(set("sabcdt"), arcs, "s", "t")
        self.assertEqual(result["distance"], 4300000000)

    def test_exact_large_counts_and_hop_range(self):
        # Independently choose one, two or three hops in each stage. All
        # three options cost one billion, so the multiplicities multiply.
        stages = 96
        arcs = {}
        for i in range(stages):
            u, v = f"p{i}", f"p{i+1}"
            a, b, c = f"a{i}", f"b{i}", f"c{i}"
            arcs[u, v] = "1000000000"
            arcs[u, a], arcs[a, v] = None, "999999999"
            arcs[u, b], arcs[b, c], arcs[c, v] = "00001", None, "999999998"
        nodes = {v for edge in arcs for v in edge}
        expected = (nodes, set(arcs), stages*10**9, stages, 3*stages, 3**stages)
        arcs["spare", "spare"] = "1"
        self.verify(nodes | {"spare"}, arcs, "p0", f"p{stages}", known=expected)

    def test_seeded_cycles(self):
        for seed in range(16):
            rng = random.Random(1400+seed)
            ids = [f"n{i}" for i in range(rng.randint(5, 9))]
            labels = [None, "1", "002", "3", "05", "17", "0001000000000"]
            arcs = {(a, b): rng.choice(labels) for a, b in product(ids, repeat=2) if rng.random() < .24}
            start, middle, end = rng.sample(ids, 3)
            arcs[start, middle] = rng.choice(labels)
            arcs[middle, end] = rng.choice(labels)
            arcs[end, start] = "2"
            with self.subTest(seed=seed):
                self.verify(set(ids), arcs, start, end)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
