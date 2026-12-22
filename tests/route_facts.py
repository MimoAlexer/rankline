"""Check required shortest-path nodes and links by explicit path intersection."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
WEIGHT, MARK, GROUP = "--weighted", "--highlight", "--collapse-cycles"
EXPLAIN = "--explain-route"
WAYS = {tuple(pair): text for pair, text in [
    ("zu", "2"), ("ud", "1"), ("ue", None), ("dr", "3"), ("er", "003"),
    ("rc", "7"), ("cm", None), ("cf", "1"), ("mq", "2"), ("fq", "2"),
    ("qb", "5"), ("ba", "2"), ("uz", "8"), ("de", "1"), ("ed", "1"),
    ("rj", "9"), ("jr", "9"), ("cB", "1"), ("Bc", "1"), ("jB", "10"),
    ("bq", "1"), ("aa", "3"), ("zz", "1"), ("dd", "2"), ("oz", None),
]}
COSTS = {**WAYS, ("u", "r"): "4", ("c", "q"): "3", ("z", "a"): "99"}


def source(names, edges):
    lines = ['title "Decision points"']
    lines.extend(f'node {v} "Stop {v} & Ω"' for v in sorted(names, reverse=True))
    for (a, b), label in sorted(edges.items(), reverse=True):
        lines.append(f"{a} -> {b}" + (f' "{label}"' if label else ""))
    if edges:
        lines.append(lines[-1])
    return "\n".join(lines).encode()


def alternatives(edges, start, end, weighted):
    pending, routes = [((start,), 0)], []
    while pending:
        path, cost = pending.pop()
        if path[-1] == end:
            routes.append((path, cost))
            continue
        for (u, v), label in edges.items():
            if u == path[-1] and v not in path:
                step = int(label or "1") if weighted else 1
                pending.append((path+(v,), cost+step))
    best = min(cost for path, cost in routes)
    return [path for path, cost in routes if cost == best]


def reference(paths):
    links = [list(zip(path, path[1:])) for path in paths]
    union = {edge for route in links for edge in route}
    counts = Counter(u for u, _ in union)
    # Positive costs give a common traversal order for every shared element.
    nodes = [v for v in paths[0] if all(v in path for path in paths)]
    needed = [(u, v) for u, v in links[0] if all((u, v) in route for route in links)]
    return dict(query_nodes=len({v for path in paths for v in path}), query_edges=len(union),
                required_nodes=nodes, required_edges=[{"from": u, "to": v} for u, v in needed],
                branch_nodes=sorted(v for v, degree in counts.items() if degree > 1))


def representatives(names, edges):
    """Recover collapsed IDs via mutual reachability in the displayed input."""
    reach = {v: {v} for v in names}
    for a, b in edges:
        reach[a].add(b)
    for via in sorted(names):
        for row in reach.values():
            if via in row:
                row.update(reach[via])
    return {v: min(u for u in reach[v] if v in reach[u]) for v in names}


def box(element):
    rect = element.find(SVG+"rect")
    return [int(rect.get(attr)) for attr in ("x", "y", "width", "height")]


class RouteFacts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.report = Path(tmp.name)/"routes.json"

    def call(self, data, *args):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 0, (args, p.stderr[:500]))
        self.assertFalse(p.stderr)
        return p.stdout

    def check_svg(self, raw, base, required_nodes, required_edges):
        root = ET.fromstring(raw)
        nodes = {node["id"]: node["bounds"] for node in base["nodes"]}
        ids = list(nodes)
        pairs = [(ids[path[0]], ids[path[-1]]) for path in base["paths"]]
        curves = {key: edge["d"] for key, edge in zip(pairs, base["geometry"]["edges"])}
        labels = {key: label["bounds"] for key, label in zip(pairs, base["edge_labels"]) if label}
        for kind, expected in [("node", nodes), ("edge", curves), ("edge-label", labels)]:
            seen = []
            for e in root.iter():
                if e.get("class") != kind:
                    continue
                key = e.get("data-id") if kind == "node" else (e.get("data-from"), e.get("data-to"))
                marked = key in (required_nodes if kind == "node" else required_edges)
                self.assertEqual(e.get("data-required"), "true" if marked else "false", (kind, key))
                self.assertEqual(e.get("d") if kind == "edge" else box(e), expected[key])
                seen.append(key)
            self.assertCountEqual(seen, expected.keys())

    def verify(self, arcs, start, target, *opts):
        names = {v for e in arcs for v in e} | {start, target, "idle"}
        data = source(names, arcs)
        paths = alternatives(arcs, start, target, WEIGHT in opts)
        facts = reference(paths)
        # Without highlighting, only the optimal union reaches the renderer.
        if MARK not in opts:
            names = {v for p in paths for v in p}
            arcs = {e for p in paths for e in zip(p, p[1:])}
        owner = representatives(names, arcs) if GROUP in opts else {v: v for v in names}
        visible = sorted(set(owner.values()))
        links = sorted({(owner[a], owner[b]) for a, b in arcs
                        if GROUP not in opts or owner[a] != owner[b]})
        needed_nodes = {owner[v] for v in facts["required_nodes"]}
        needed_edges = {(owner[e["from"]], owner[e["to"]]) for e in facts["required_edges"]}
        needed_edges = {(u, v) for u, v in needed_edges if u != v}
        facts["visible_nodes"] = [i for i, v in enumerate(visible) if v in needed_nodes]
        facts["visible_paths"] = [i for i, e in enumerate(links) if e in needed_edges]

        args = ("--route", start, target, *opts, "--geometry")
        plain = json.loads(self.call(data, *args, "--output-format", "report"))
        self.assertNotIn("route_analysis", plain)
        self.assertEqual(plain["selection"]["shortest_paths"], str(len(paths)))
        self.assertEqual([v["id"] for v in plain["nodes"]], visible)
        self.assertEqual([(visible[p[0]], visible[p[-1]]) for p in plain["paths"]], links)
        raw = self.call(data, EXPLAIN, *args, "--report", self.report)
        report = self.call(data, *args, EXPLAIN, "--output-format", "report")
        self.assertEqual(report, self.report.read_bytes())
        doc = json.loads(report)
        analysis = doc.pop("route_analysis")
        certificate = analysis.pop("link_disjoint")
        self.assertEqual(certificate["count"], len(certificate["cut"]))
        self.assertEqual(certificate["count"], len(certificate["paths"]))
        node_cert = analysis.pop("node_disjoint")
        self.assertEqual(node_cert["count"], len(node_cert["cut_nodes"]) + node_cert["direct_link"])
        self.assertEqual(node_cert["count"], len(node_cert["paths"]))
        self.assertLessEqual(node_cert["count"], certificate["count"])
        self.assertEqual(analysis, facts)
        self.assertEqual(doc, plain)
        self.check_svg(raw, plain, needed_nodes, needed_edges)
        return facts

    def test_converging_alternatives(self):
        for graph, weights, total in [(WAYS, (), 4), (COSTS, (WEIGHT,), 9)]:
            self.assertEqual(len(alternatives(graph, "z", "a", bool(weights))), total)
            for opts in [(), (MARK,), (GROUP,), (MARK, GROUP)]:
                with self.subTest(options=opts, weights=weights):
                    info = self.verify(graph, "z", "a", *weights, *opts, "--direction", "rl",
                                       "--fit", "891x631", "--explain-crossings")
                    self.assertEqual(info["required_nodes"], list("zurcqba"))
                    self.assertEqual(info["branch_nodes"], ["c", "u"])
                    self.assertEqual(len(info["required_edges"]), 4)
                    if MARK in opts and GROUP in opts:
                        # z->u and q->b are internal. The r->c link shares
                        # a visible bundle with a nonoptimal j->B edge.
                        self.assertEqual(len(info["visible_paths"]), 2)

    def test_optional_branch_and_optional_link(self):
        fork = {tuple(pair): "1" for pair in "zx zy xp xq yp pa qa".split()}
        info = self.verify(fork, "z", "a", MARK)
        self.assertEqual(info["required_nodes"], ["z", "a"])
        self.assertEqual(info["branch_nodes"], ["x", "z"])
        tied = {("z", "a"): "4", ("z", "m"): None, ("m", "a"): "3"}
        info = self.verify(tied, "z", "a", WEIGHT)
        self.assertEqual(info["required_nodes"], ["z", "a"])
        self.assertEqual(info["required_edges"], [])

    def test_single_route_and_singleton(self):
        self.verify(COSTS, "z", "a")
        self.verify({("z", "q"): "02", ("q", "b"): None, ("b", "a"): "5"}, "z", "a", WEIGHT)
        for name in ("idle", "z", "r"):
            for opts in [(), (WEIGHT, MARK, GROUP)]:
                info = self.verify(WAYS, name, name, *opts)
                self.assertEqual(info["required_nodes"], [name])
                self.assertEqual(info["query_edges"], 0)

    def test_seeded_graphs(self):
        for seed in range(16):
            rng = random.Random(1410+seed)
            names = [f"v{i}" for i in range(rng.randint(5, 9))]
            arcs = {(u, v): rng.choice([None, "01", "1", "2", "3", "10"])
                    for u, v in product(names, repeat=2) if rng.random() < .22}
            start, a, b, end = rng.sample(names, 4)
            arcs[start, a], arcs[a, end] = "1", "3"
            arcs[start, b], arcs[b, end] = "2", "2"
            arcs[end, start] = "5"
            opts = [flag for mask, flag in [(1, MARK), (2, GROUP)] if seed & mask]
            for weights in [(), (WEIGHT,)]:
                with self.subTest(seed=seed, weighted=bool(weights)):
                    self.verify(arcs, start, end, *opts, *weights)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
