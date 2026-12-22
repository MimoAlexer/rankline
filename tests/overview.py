"""Black-box checks for cycle overview, including the two graph index spaces."""

from collections import defaultdict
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
REDUCE = "--reduce-transitive"
OUT = "--output-format"
NODES = set("abdghmsxz")
EDGES = {tuple(p): None for p in "ag gm ma bh hb hh dd sg sb ab gh mb bd dz gd md hz gz".split()}
EDGES.update({("a", "g"): "handoff", ("m", "a"): "return", ("d", "d"): "retry",
              ("s", "g"): 'start "Δ"', ("a", "b"): "accept", ("m", "b"): "release",
              ("b", "d"): "approve", ("d", "z"): "publish", ("g", "d"): "fast & Δ",
              ("h", "z"): "priority"})
# Expected intermediate component for each shortcut in the fixed graph.
SHORTCUTS = {("g", "d"): 1, ("g", "z"): 1, ("h", "z"): 2, ("m", "d"): 1, ("s", "b"): 0}


def label(v):
    return f"Stage <{v}> & Ω"


def graph(nodes, edges):
    lines = [f'node {v} "{label(v)}"' for v in sorted(nodes)]
    for (u, v), text in sorted(edges.items()):
        lines.append(f"{u} -> {v}" + (" " + json.dumps(text, ensure_ascii=False) if text else ""))
    return "\n".join(lines).encode()


def partition(ids, edges):
    """Compute mutual reachability by transitive closure on the original graph."""
    reach = {v: {v} for v in ids}
    for u, v in edges:
        reach[u].add(v)
    for via in ids:
        for row in reach.values():
            if via in row:
                row.update(reach[via])
    groups = {tuple(v for v in ids if v in reach[u] and u in reach[v]) for u in ids}
    return sorted(groups)


class Overview(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        return p.stdout

    def render(self, data, *flags, status=0):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            raw = self.call(data, *flags, "--report", path, status=status)
            return raw, json.loads(path.read_bytes())

    def verify(self, doc, nodes, edges, raw=None, focus=None):
        ids = sorted(nodes)
        idx = {v: i for i, v in enumerate(ids)}
        groups = partition(ids, edges)
        owner = {v: i for i, group in enumerate(groups) for v in group}
        reps = [group[0] for group in groups]
        self.assertEqual([n["id"] for n in doc["nodes"]], reps)
        self.assertEqual(doc["components"], [[i] for i in range(len(groups))])
        members = {}
        for group, proxy in zip(groups, doc["nodes"]):
            rep = group[0]
            if len(group) > 1 or (rep, rep) in edges:
                self.assertIn("Cycle" if len(group) > 1 else "Self-loop", proxy["label"])
                members[rep] = str(len(group))
            else:
                self.assertEqual(proxy["label"], label(rep))

        bundles = defaultdict(list)
        for (a, b), text in edges.items():
            if owner[a] != owner[b]:
                bundles[owner[a], owner[b]].append(text)
        path_id = {pair: i for i, pair in enumerate(sorted(bundles))}
        self.assertEqual([(p[0], p[-1]) for p in doc["paths"]], sorted(bundles))
        self.assertEqual(len(doc["edge_labels"]), len(bundles))
        for pair, labels in bundles.items():
            tag = doc["edge_labels"][path_id[pair]]
            if len(labels) == 1:
                self.assertEqual(tag and tag["text"], labels[0])
            else:
                self.assertTrue(tag["text"].startswith(f"{len(labels)} links"), tag)

        original = [{"from": idx[u], "to": idx[v], "label": edges[u, v],
                     "path": path_id.get((owner[u], owner[v]))} for u, v in sorted(edges)]
        self.assertEqual(doc["overview"], {
            "nodes": [{"id": v, "label": label(v)} for v in ids],
            "components": [[idx[v] for v in group] for group in groups],
            "edges": original,
        })

        if raw is not None:
            root = ET.fromstring(raw)
            boxes = [g for g in root.iter(SVG + "g") if g.get("class") == "node"]
            self.assertCountEqual([g.get("data-id") for g in boxes], reps)
            self.assertEqual({g.get("data-id"): g.get("data-members") for g in boxes
                              if "data-members" in g.attrib}, members)
            self.assertEqual([g.get("data-id") for g in boxes if g.get("data-focus") == "true"],
                             [reps[owner[focus]]] if focus else [])
            self.assertCountEqual([(p.get("data-from"), p.get("data-to"))
                                   for p in root.iter(SVG + "path") if p.get("class") == "edge"],
                                  [(reps[u], reps[v]) for u, v in bundles])

    def test_provenance_and_exports(self):
        data = graph(NODES, EDGES)
        self.assertNotIn("overview", json.loads(self.call(data, OUT, "report")))
        svg, doc = self.render(data, COLLAPSE)
        self.verify(doc, NODES, EDGES, svg)
        lines = data.splitlines()
        lines += lines[-3:]  # Duplicate declarations cannot inflate the link count.
        random.Random(42).shuffle(lines)
        self.assertEqual(self.render(b"\n".join(lines), COLLAPSE), (svg, doc))
        exported = self.call(data, COLLAPSE, OUT, "json")
        dot = self.call(data, COLLAPSE, OUT, "dot")
        self.assertEqual(self.call(dot, "--input-format", "dot", OUT, "json"), exported)
        self.call(exported, "--input-format", "json", "--check", "--acyclic")
        # Reimporting the exported DAG must yield the same visible layout.
        del doc["overview"]
        self.assertEqual(json.loads(self.call(exported, "--input-format", "json", OUT, "report")), doc)

    def test_focus_and_route_before_collapse(self):
        data = graph(NODES, EDGES)
        # m belongs to a's cycle, while b loses its cycle partner h after focus.
        subset = set("abdgm")
        kept = {e: t for e, t in EDGES.items() if set(e) <= subset}
        raw, doc = self.render(data, COLLAPSE, "--focus", "m")
        self.verify(doc, subset, kept, raw, focus="m")
        self.assertEqual(doc["selection"]["start"], "m")
        raw, doc = self.render(data, COLLAPSE, "--route", "g", "z")
        self.verify(doc, set("gz"), {("g", "z"): None}, raw)

    def test_reduction_and_cycle_checks(self):
        ids = sorted(NODES)
        for keep in (False, True):
            flags = ["--keep-labeled"] if keep else []
            raw, doc = self.render(graph(NODES, EDGES), COLLAPSE, REDUCE, *flags,
                                   "--check", "--acyclic", status=3)
            self.assertEqual(raw, b"")
            removed = [e for e in sorted(SHORTCUTS) if not (keep and EDGES[e])]
            kept = {e: t for e, t in EDGES.items() if e not in removed}
            self.verify(doc, NODES, kept)
            self.assertEqual(doc["reduction"]["removed"], [
                {"from": ids.index(u), "to": ids.index(v), "label": EDGES[u, v],
                 "via_component": SHORTCUTS[u, v]} for u, v in removed])
            self.assertFalse(doc["checks"]["passed"])
            self.assertEqual(doc["checks"]["cycles"], [
                {"component": i, "witness": [ids.index(v) for v in path]}
                for i, path in enumerate(("agma", "bhb", "dd"))])

    def test_crossing_limit_uses_visible_graph(self):
        # The two reversed links cross between fixed SCC blocks but collapse
        # into one link. Conversely a complete 2 by 2 still has one crossing.
        pair = b"a -> c -> a\nb -> d -> b\na -> d\nc -> b"
        complete = b"a -> a\na -> c\na -> d\nb -> c\nb -> d"
        options = ("--check", "--max-crossings", "0")
        self.call(pair, *options, status=3)
        _, report = self.render(pair, COLLAPSE, *options)
        self.assertEqual(report["crossings_after"], 0)
        self.assertTrue(report["checks"]["passed"])
        self.assertEqual(len(report["checks"]["cycles"]), 2)
        _, report = self.render(complete, COLLAPSE, *options, status=3)
        self.assertEqual(report["crossings_after"], 1)
        self.assertFalse(report["checks"]["passed"])

    def test_seeded(self):
        for seed in range(24):
            rng = random.Random(8000 + seed)
            ids = list("abcdefghijk")[:rng.randint(4, 11)]
            rng.shuffle(ids)
            edges = {(u, v): ("tag" if rng.random() < .5 else None)
                     for u, v in product(ids, repeat=2) if rng.random() < .23}
            with self.subTest(seed=seed):
                raw, report = self.render(graph(ids, edges), COLLAPSE)
                self.verify(report, ids, edges, raw)

    def test_duplicate_flag(self):
        self.call(b"a -> b", COLLAPSE, COLLAPSE, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
