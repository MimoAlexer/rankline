"""Compare --longest to full enumeration of paths on small condensation DAGs."""

from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT, IN, MODE = "--output-format", "--input-format", "--longest"
TITLE = "Milestones & Δ"
NODES = set("abcdeipqstuvwxz")
ARCS = {tuple(p) for p in "sa sb sq ab ba bb ac ad bc bd ae qc qd cd dc ct dt ee et tt "
        "uv vw wx pc se st at zz".split()}


def node(v):
    return {"id": v, "label": f"Step <{v}> Ω"}


def label(a, b):
    return f'{a} → "{b}",\nrun' if (ord(a) + ord(b)) % 3 else None


def source(nodes, edges, seed=None):
    lines = [f'title "{TITLE}"'] + [f'node {v} "{node(v)["label"]}"' for v in sorted(nodes)]
    for a, b in sorted(edges):
        text = label(a, b)
        lines.append(f"{a} -> {b}" + (" " + json.dumps(text, ensure_ascii=False) if text else ""))
    if seed is not None:
        lines += [f"{a} -> {b}" for a, b in sorted(edges)[::2]]
        random.Random(seed).shuffle(lines)
    return "\n".join(lines).encode()


def reference(nodes, edges):
    # Closure identifies SCCs without relying on traversal order or CLI reports.
    reach = {v: {v} for v in nodes}
    for a, b in edges:
        reach[a].add(b)
    for via in sorted(nodes):
        for row in reach.values():
            if via in row:
                row.update(reach[via])
    owner = {v: min(u for u in reach[v] if v in reach[u]) for v in nodes}
    links = {(owner[a], owner[b]) for a, b in edges if owner[a] != owner[b]}
    pending = [(v,) for v in set(owner.values())]
    paths = []
    while pending:
        path = pending.pop()
        paths.append(path)
        pending.extend(path + (b,) for a, b in links if a == path[-1])
    length = max(map(len, paths))
    best = [path for path in paths if len(path) == length]
    groups = {v for path in best for v in path}
    used = {link for path in best for link in zip(path, path[1:])}
    chosen = {v for v in nodes if owner[v] in groups}
    kept = {(a, b) for a, b in edges if (owner[a], owner[b]) in used
            or (owner[a] == owner[b] and a in chosen)}
    info = dict(mode="longest", original_nodes=len(nodes), original_edges=len(edges),
                component_hops=length-1, longest_paths=str(len(best)))
    return chosen, kept, info


class Longest(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertEqual(p.stdout, b"")
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def verify(self, nodes, edges, seed=0):
        chosen, kept, info = reference(nodes, edges)
        args = (MODE, OUT, "report")
        raw = self.call(source(nodes, edges), *args)
        self.assertEqual(self.call(source(nodes, edges, seed), *args), raw)
        doc = json.loads(raw)
        self.assertEqual(doc.pop("selection"), info)
        # Compare the entire visible layout to a fresh run on the expected graph.
        self.assertEqual(doc, json.loads(self.call(source(chosen, kept), OUT, "report")))
        return info

    def test_parallel_links_ties_and_shortcuts(self):
        # Three equally long branches from s and one disconnected chain. Several
        # component links have multiple original arrows, including a complete 2x2.
        info = self.verify(NODES, ARCS)
        self.assertEqual((info["component_hops"], info["longest_paths"]), (3, "4"))

    def test_zero_hops(self):
        for vertices, arcs, count in [("a", "", 1), ("abc", "", 3),
                                      ("abcde", "ab ba bb cc de ed", 3)]:
            info = self.verify(set(vertices), {tuple(p) for p in arcs.split()})
            self.assertEqual((info["component_hops"], info["longest_paths"]), (0, str(count)))

    def test_seeded(self):
        for seed in range(24):
            rng = random.Random(1700 + seed)
            ids = rng.sample("abcdefghijk", rng.randint(5, 11))
            pairs = combinations(ids, 2) if seed % 2 else product(ids, repeat=2)
            edges = {e for e in pairs if rng.random() < (.4 if seed % 2 else .20)}
            with self.subTest(seed=seed):
                self.verify(set(ids), edges, seed)

    def test_exact_count(self):
        # Two disjoint full layered graphs with different widths tie for depth.
        n = 90
        edges = set()
        for width in (2, 3):
            layers = [[f"s{width}"]] + [[f"v{width}_{i}_{j}" for j in range(width)]
                                        for i in range(n)] + [[f"t{width}"]]
            for left, right in zip(layers, layers[1:]):
                edges.update(product(left, right))
        data = "\n".join(f"{a} -> {b}" for a, b in sorted(edges)).encode()
        report = json.loads(self.call(data, MODE, "--passes", "0", OUT, "report"))
        self.assertEqual(report["selection"], dict(mode="longest", original_nodes=5*n+4,
                         original_edges=len(edges), component_hops=n+1, longest_paths=str(2**n + 3**n)))
        self.assertEqual(len(report["paths"]), len(edges))

    def test_exports(self):
        data = source(NODES, ARCS)
        chosen, kept, _ = reference(NODES, ARCS)
        expected = dict(title=TITLE, direction="tb", nodes=[node(v) for v in sorted(chosen)], edges=[])
        for a, b in sorted(kept):
            edge = {"from": a, "to": b}
            if label(a, b):
                edge["label"] = label(a, b)
            expected["edges"].append(edge)
        for fmt in ("json", "dot", "csv"):
            with self.subTest(fmt=fmt):
                exported = self.call(data, MODE, OUT, fmt)
                self.assertEqual(json.loads(self.call(exported, IN, fmt, OUT, "json")), expected)
                full = self.call(data, OUT, fmt)
                self.assertEqual(self.call(full, IN, fmt, MODE, OUT, fmt), exported)
        svg = ET.fromstring(self.call(data, MODE))
        self.assertCountEqual([g.get("data-id") for g in svg.iter() if g.get("class") == "node"], chosen)
        self.assertCountEqual([(p.get("data-from"), p.get("data-to")) for p in svg.iter()
                               if p.get("class") == "edge"], kept)

    def test_filters_and_checks(self):
        data = source(NODES, ARCS)
        chosen, kept, info = reference(NODES, ARCS)
        flags = ("--collapse-cycles", "--reduce-transitive", OUT, "report")
        doc = json.loads(self.call(data, *flags, MODE))
        self.assertEqual(doc.pop("selection"), info)
        self.assertEqual(doc["reduction"]["input_edges"], len(kept))
        self.assertEqual(doc["reduction"]["removed"], [])
        self.assertEqual(doc, json.loads(self.call(source(chosen, kept), *flags)))
        self.call(data, MODE, "--collapse-cycles", "--check", "--acyclic", status=3)
        # Both the isolated loop and a crossing in a shorter branch disappear.
        shorter = b"a->b->c\nx->v\nx->w\ny->v\ny->w\nz->z"
        checks = ("--check", "--max-crossings", "0")
        self.call(shorter, *checks, status=3)
        self.call(shorter, *checks, "--acyclic", MODE)
        self.call(b"a->c\na->d\nb->c\nb->d", MODE, *checks, status=3)

    def test_usage(self):
        for args in [(MODE,), ("--focus", "a"), ("--route", "a", "b"),
                     ("--hops", "1"), ("--walk", "out")]:
            for flags in [(MODE, *args), (*args, MODE)]:
                self.call(b"a->b", *flags, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
