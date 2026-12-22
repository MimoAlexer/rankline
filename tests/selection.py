"""Selection oracles for the executable. Run with python3 tests/selection.py ./rankline."""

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
NODES = set("abcdeghiqstxz")
EDGES = {tuple(pair) for pair in "qa as ss sb sd bb bd db be bg de dg eg ge et gt bh hi it tb tt xx".split()}


def edge_label(a, b):
    return f'{a} → {b} "ok" &' if (ord(a[-1]) + ord(b[-1])) % 3 else None


def graph(nodes, edges):
    lines = ['title "Selected <Δ> & routes"']
    lines += [f'node {v} "{v} <Ω> &"' for v in sorted(nodes, reverse=True)]
    for u, v in sorted(edges, reverse=True):
        label = edge_label(u, v)
        lines.append(f"{u} -> {v}" + (" " + json.dumps(label, ensure_ascii=False) if label else ""))
    if edges:
        lines.append(lines[-1])  # Repeated declarations must not multiply routes.
    return "\n".join(lines)


def distances(nodes, edges):
    """Floyd-Warshall for small fixture graphs, including unreachable pairs."""
    d = {(u, v): 0 if u == v else (1 if (u, v) in edges else float("inf"))
         for u, v in product(nodes, repeat=2)}
    for k, u, v in product(nodes, repeat=3):
        d[u, v] = min(d[u, v], d[u, k] + d[k, v])
    return d


def alternatives(edges, start, target):
    """Enumerate simple paths to avoid relying on the CLI's counting algorithm."""
    pending, found = [(start,)], []
    while pending:
        path = pending.pop()
        if path[-1] == target:
            found.append(path)
        else:
            pending.extend(path + (v,) for u, v in edges if u == path[-1] and v not in path)
    if not found:
        return []
    length = min(map(len, found))
    return [p for p in found if len(p) == length]


class Selection(unittest.TestCase):
    def invoke(self, source, *args, status=0):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "layout.json"
            p = subprocess.run([BINARY, "--report", report, *args], input=source.encode(),
                               capture_output=True, timeout=10)
            self.assertEqual(p.returncode, status, (args, p.stderr[:600]))
            if status:
                self.assertTrue(p.stderr.strip())
                self.assertFalse(p.stdout)
                self.assertFalse(report.exists())
                return
            return p.stdout, json.loads(report.read_bytes())

    def check(self, nodes, edges, selected, kept, args, **metadata):
        svg, data = self.invoke(graph(nodes, edges), *args)
        expected = dict(original_nodes=len(nodes), original_edges=len(edges), **metadata)
        self.assertEqual(data.pop("selection"), expected)
        # Compare every field, including all normalized vertex and dummy IDs,
        # with a fresh layout of exactly the selected nodes and arcs.
        plain_svg, plain = self.invoke(graph(selected, kept))
        self.assertNotIn("selection", plain)
        self.assertEqual(data, plain)
        root = self.check_svg(svg, plain_svg, metadata)

        ids = sorted(selected)
        index = {v: i for i, v in enumerate(ids)}
        self.assertEqual([(n["id"], n["label"]) for n in data["nodes"]],
                         [(v, f"{v} <Ω> &") for v in ids])
        self.assertEqual([(path[0], path[-1]) for path in data["paths"]],
                         [(index[u], index[v]) for u, v in sorted(kept)])
        self.assertEqual([label and label["text"] for label in data["edge_labels"]],
                         [edge_label(u, v) for u, v in sorted(kept)])
        if metadata["mode"] == "route":
            # Distances from start strictly increase, so every SCC is a singleton.
            components = [[i] for i in range(len(ids))]
        else:
            d = distances(ids, kept)
            components = sorted({tuple(index[v] for v in ids if d[u,v]+d[v,u] < float("inf"))
                                 for u in ids})
            components = list(map(list, components))
        self.assertEqual(data["components"], components)
        self.assertCountEqual([g.get("data-id") for g in root.iter(SVG + "g")
                               if g.get("class") == "node"], ids)
        self.assertCountEqual([(p.get("data-from"), p.get("data-to"))
                               for p in root.iter(SVG + "path") if p.get("class") == "edge"], kept)

    def check_svg(self, raw, unfiltered, metadata):
        root, plain = ET.fromstring(raw), ET.fromstring(unfiltered)
        start = metadata["start"]
        focus = metadata["mode"] == "focus"
        desc = root.find(SVG + "desc")
        self.assertIn(start, desc.text)
        self.assertNotEqual(desc.text, plain.findtext(SVG + "desc"))
        if not focus:
            self.assertIn(metadata["target"], desc.text)
        desc.text = plain.findtext(SVG + "desc")
        featured = [g for g in root.iter(SVG + "g") if "data-focus" in g.attrib]
        self.assertEqual([g.get("data-id") for g in featured], [start] if focus else [])
        if focus:
            self.assertEqual(featured[0].attrib.pop("data-focus"), "true")
            rect = featured[0].find(SVG + "rect")
            ordinary = next(g.find(SVG + "rect") for g in plain.iter(SVG + "g")
                            if g.get("data-id") == start)
            self.assertNotEqual(rect.get("stroke"), ordinary.get("stroke"))
            self.assertGreater(float(rect.get("stroke-width")), float(ordinary.get("stroke-width")))
            for attr in ("stroke", "stroke-width"):
                rect.set(attr, ordinary.get(attr))
        self.assertEqual(ET.tostring(root), ET.tostring(plain))
        return root

    def focus(self, nodes, edges, start, hops=1, walk="both", implicit=False):
        reverse = {(v, u) for u, v in edges}
        adjacency = {"out": edges, "in": reverse, "both": edges | reverse}[walk]
        d = distances(nodes, adjacency)
        selected = {v for v in nodes if d[start, v] <= hops}
        kept = {(u, v) for u, v in edges if u in selected and v in selected}
        flags = [] if implicit else ["--hops", str(hops), "--walk", walk]
        self.check(nodes, edges, selected, kept, [*flags, "--focus", start],
                   mode="focus", start=start, hops=hops, walk=walk)

    def route(self, nodes, edges, start, target):
        paths = alternatives(edges, start, target)
        if not paths:
            self.invoke(graph(nodes, edges), "--route", start, target, status=1)
            return
        selected = {v for path in paths for v in path}
        kept = {edge for path in paths for edge in zip(path, path[1:])}
        self.check(nodes, edges, selected, kept, ["--route", start, target],
                   mode="route", start=start, target=target, distance=len(paths[0])-1,
                   shortest_paths=str(len(paths)))

    def test_induced_neighborhoods(self):
        self.focus(NODES, EDGES, "b", implicit=True)
        for start, hops, walk in [("b", 1, "in"), ("b", 1, "out"), ("s", 2, "both"),
                                  ("x", 0, "both"), ("z", 1, "out"), ("s", 9999, "both")]:
            with self.subTest(start=start, hops=hops, walk=walk):
                self.focus(NODES, EDGES, start, hops, walk)

    def test_shortest_alternatives(self):
        # Four shortest routes share edges. The b/d and e/g cross-links,
        # feedback links, endpoint loops and longer b-h-i-t branch must vanish.
        self.assertEqual(len(alternatives(EDGES, "s", "t")), 4)
        for start, target in [("s", "t"), ("b", "b"), ("z", "z"), ("t", "s")]:
            self.route(NODES, EDGES, start, target)

    def test_count_beyond_uint64(self):
        layers = [["src"]] + [[f"a{i}", f"b{i}"] for i in range(128)] + [["dst"]]
        nodes = {v for layer in layers for v in layer}
        arcs = {edge for a, b in zip(layers, layers[1:]) for edge in product(a, b)}
        self.check(nodes | {"spare"}, arcs | {("dst", "src")}, nodes, arcs,
                   ["--route", "src", "dst"], mode="route", start="src", target="dst",
                   distance=129, shortest_paths=str(2**128))

    def test_seeded(self):
        for seed in range(16):
            rng = random.Random(1530 + seed)
            nodes = list("abcdefg")[:rng.randint(4, 7)]
            edges = {p for p in product(nodes, repeat=2) if rng.random() < .34}
            start, target = rng.sample(nodes, 2)
            with self.subTest(seed=seed):
                for walk in ("in", "out", "both"):
                    self.focus(nodes, edges, start, rng.randrange(4), walk)
                self.route(nodes, edges, start, target)

    def test_quoted_dot_ids(self):
        source = 'digraph { rankdir=LR; "A <α>" -> "next step" -> 42 [label="keep"]; spare }'
        _, data = self.invoke(source, "--input-format", "dot", "--route", "A <α>", "42")
        self.assertEqual(data["direction"], "lr")
        self.assertEqual(data["selection"], dict(mode="route", start="A <α>", target="42",
                         distance=2, shortest_paths="1", original_nodes=4, original_edges=2))
        self.assertEqual([label["text"] for label in data["edge_labels"]], ["keep", "keep"])

    def test_errors(self):
        source = graph(NODES, EDGES)
        for flags in ["--focus unknown", "--route unknown s", "--route s unknown", "--route x z"]:
            with self.subTest(flags=flags):
                self.invoke(source, *flags.split(), status=1)
        invalid = ["--focus", "--route", "--route s", "--hops 2", "--walk in",
                   "--focus b --walk sideways", "--focus b --route b d", "--route s t --walk out",
                   "--route s t --hops 3", "--focus b --focus d", "--route b d --route b e",
                   "--focus b --hops 2 --hops 1", "--focus b --walk in --walk out",
                   "--focus b --walk", "--focus b --hops"]
        invalid.extend("--focus b --hops " + v for v in ("-1", "10000", "1x", "9"*60))
        for flags in invalid:
            with self.subTest(flags=flags):
                self.invoke(source, *flags.split(), status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
