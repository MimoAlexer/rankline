"""Black-box membership and geometry oracles for full-graph highlighting."""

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
COLLAPSE = "--collapse-cycles"
ARCS = {tuple(e.split(":")) for e in (
    "r:s s:s s:a s:a1 s:a10 a:b a:b1 a1:b a1:b1 a10:b1 b:t b1:t "
    "a:a a:a1 a1:a a:a0 a0:a a0:a0 a0:b1 b:b1 b1:b b:b0 b0:b b0:t "
    "a:q a10:q q:w w:b s:x x:y y:z z:t t:t t:tail zz:zz").split()}
NODES = {v for edge in ARCS for v in edge} | {"idle"}


def source(nodes, edges):
    lines = ['title "Whole graph <Δ>"']
    lines.extend(f'node {v} "{v} & Ω"' for v in sorted(nodes, reverse=True))
    for i, (a, b) in enumerate(sorted(edges, reverse=True)):
        text = f' "{a} → {b}"' if i % 3 else ""
        lines.append(f"{a}->{b}{text}")
    if edges:
        lines.append(lines[-1])  # Duplicate declarations cannot multiply routes.
    return "\n".join(lines).encode()


def distances(nodes, edges):
    d = {(u, v): 0 if u == v else 1 if (u, v) in edges else float("inf")
         for u, v in product(nodes, repeat=2)}
    for k, u, v in product(nodes, repeat=3):
        d[u, v] = min(d[u, v], d[u, k]+d[k, v])
    return d


def reference(nodes, edges, query):
    d = distances(nodes, edges)
    owner = {a: min(b for b in nodes if d[a, b]+d[b, a] < float("inf")) for a in nodes}
    meta = dict(mode=query[0][2:], original_nodes=len(nodes), original_edges=len(edges))
    if query[0] == "--focus":
        start = query[1]
        opts = dict(zip(query[2::2], query[3::2]))
        walk, hops = opts.get("--walk", "both"), int(opts.get("--hops", 1))
        if walk == "both":
            d = distances(nodes, edges | {(b, a) for a, b in edges})
        chosen = {v for v in nodes if (d[v, start] if walk == "in" else d[start, v]) <= hops}
        kept = {(a, b) for a, b in edges if a in chosen and b in chosen}
        meta.update(start=start, walk=walk, hops=hops)
    elif query[0] == "--route":
        _, start, target = query
        length = d[start, target]
        if length == float("inf"):
            return None
        chosen = {v for v in nodes if d[start, v]+d[v, target] == length}
        kept = {(a, b) for a, b in edges if d[start, a]+1+d[b, target] == length}
        # Each retained edge strictly increases source distance, so counting
        # by explicit path expansion terminates even inside an original SCC.
        todo, count = [start], 0
        while todo:
            current = todo.pop()
            count += current == target
            todo.extend(b for a, b in kept if a == current)
        meta.update(start=start, target=target, distance=length, shortest_paths=str(count))
    else:
        # Count each component sequence once, regardless of original fan-out.
        links = {(owner[a], owner[b]) for a, b in edges if owner[a] != owner[b]}
        todo, paths = [(v,) for v in set(owner.values())], []
        while todo:
            path = todo.pop()
            paths.append(path)
            todo.extend(path+(b,) for a, b in links if a == path[-1])
        longest = max(map(len, paths))
        best = [p for p in paths if len(p) == longest]
        groups = {g for p in best for g in p}
        used = {e for p in best for e in zip(p, p[1:])}
        chosen = {v for v in nodes if owner[v] in groups}
        kept = {(a, b) for a, b in edges if (owner[a], owner[b]) in used
                or (owner[a] == owner[b] and a in chosen)}
        meta.update(component_hops=longest-1, longest_paths=str(len(best)))
    return owner, chosen, kept, meta


def positions(all_items, selected):
    return [i for i, item in enumerate(sorted(all_items)) if item in selected]


def box(group):
    rect = group.find(SVG+"rect")
    return [int(rect.get(key)) for key in ("x", "y", "width", "height")]


class Highlight(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"layout.json"

    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr.strip())
        else:
            self.assertFalse(p.stderr)
        return p.stdout

    def svg(self, raw, base, chosen, kept):
        root = ET.fromstring(raw)
        nodes = {n["id"]: n["bounds"] for n in base["nodes"]}
        ids = list(nodes)
        pairs = [(ids[path[0]], ids[path[-1]]) for path in base["paths"]]
        curves = {k: v["d"] for k, v in zip(pairs, base["geometry"]["edges"])}
        labels = {k: v["bounds"] for k, v in zip(pairs, base["edge_labels"]) if v}
        for kind, expected in (("node", nodes), ("edge", curves), ("edge-label", labels)):
            seen = []
            for e in root.iter():
                if e.get("class") != kind:
                    continue
                key = e.get("data-id") if kind == "node" else (e.get("data-from"), e.get("data-to"))
                seen.append(key)
                match = key in (chosen if kind == "node" else kept)
                self.assertEqual(e.get("data-highlight"), "true" if match else "false", (kind, key))
                self.assertEqual(e.get("d") if kind == "edge" else box(e), expected[key])
            self.assertCountEqual(seen, expected.keys())

    def verify(self, nodes, edges, query, *options):
        data = source(nodes, edges)
        selected = reference(nodes, edges, query)
        args = (*options, "--geometry")
        display = (*args, "--highlight", *query, "--report", self.path)
        if selected is None:
            self.call(data, *display, status=1)
            return
        owner, chosen, kept, meta = selected
        base = json.loads(self.call(data, *args, "--output-format", "report"))
        self.assertNotIn("highlight", base)
        raw = self.call(data, *display)
        doc = json.loads(self.path.read_bytes())
        self.assertEqual(doc.pop("selection"), meta)
        actual = doc.pop("highlight")
        # Every other field, including paths, port positions and label bounds,
        # must remain identical to laying out the complete source graph.
        self.assertEqual(doc, base)
        expected = {}
        if COLLAPSE in options:
            original = base["overview"]
            self.assertEqual([v["id"] for v in original["nodes"]], sorted(nodes))
            ids = sorted(nodes)
            self.assertEqual([(ids[e["from"]], ids[e["to"]]) for e in original["edges"]], sorted(edges))
            expected.update(original_nodes=positions(nodes, chosen), original_edges=positions(edges, kept))
            nodes = set(owner.values())
            chosen = {owner[v] for v in chosen}
            edges = {(owner[a], owner[b]) for a, b in edges if owner[a] != owner[b]}
            kept = {(owner[a], owner[b]) for a, b in kept if owner[a] != owner[b]}
        names = [v["id"] for v in base["nodes"]]
        self.assertEqual(names, sorted(nodes))
        self.assertEqual([(names[p[0]], names[p[-1]]) for p in base["paths"]], sorted(edges))
        expected.update(nodes=positions(nodes, chosen), paths=positions(edges, kept))
        self.assertEqual(actual, expected)
        self.svg(raw, base, chosen, kept)
        return meta

    def test_shortest_alternatives_and_zero_length(self):
        for opts in [(), (COLLAPSE,)]:
            meta = self.verify(NODES, ARCS, ("--route", "s", "t"), *opts,
                               "--direction", "auto", "--fit", "963x517", "--explain-crossings")
            self.assertEqual((meta["distance"], meta["shortest_paths"]), (3, "5"))
            # The route from s to itself contains no arcs even though s has a loop.
            self.verify(NODES, ARCS, ("--route", "s", "s"), *opts)
            self.verify(NODES, ARCS, ("--route", "a0", "b0"), *opts)

    def test_partial_cycles_and_induced_edges(self):
        for query in [("--focus", "a0", "--hops", "0"), ("--focus", "b1"),
                      ("--focus", "t", "--walk", "in", "--hops", "2"),
                      ("--focus", "s", "--walk", "out", "--hops", "2"),
                      ("--focus", "idle")]:
            for opts in [(), (COLLAPSE,)]:
                with self.subTest(query=query, options=opts):
                    self.verify(NODES, ARCS, query, *opts, "--direction", "rl")

    def test_component_paths(self):
        for opts in [(), (COLLAPSE,)]:
            meta = self.verify(NODES, ARCS, ("--longest",), *opts, "--passes", "0")
            self.assertEqual((meta["component_hops"], meta["longest_paths"]), (7, "2"))
            self.verify(set("abcd"), {("a", "b"), ("b", "a"), ("c", "c")}, ("--longest",), *opts)

    def test_unreachable(self):
        self.verify(NODES, ARCS, ("--route", "t", "s"))
        self.verify(NODES, ARCS, ("--route", "idle", "s"), COLLAPSE)

    def test_seeded_graphs(self):
        for seed in range(12):
            rng = random.Random(1390+seed)
            names = [f"n{i}" for i in range(rng.randint(7, 11))]
            edges = {(a, b) for a, b in product(names, repeat=2)
                     if (seed % 2 or a <= b) and rng.random() < .20}
            start, mid, stop = rng.sample(names, 3)
            edges.update([(start, mid), (mid, stop)])
            walk = ("both", "in", "out")[seed % 3]
            for i, query in enumerate([("--focus", mid, "--walk", walk, "--hops", str(seed % 4)),
                                       ("--route", start, stop), ("--longest",)]):
                opts = [COLLAPSE] if (seed+i) % 4 < 2 else []
                with self.subTest(seed=seed, query=query):
                    self.verify(set(names), edges, query, *opts)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
