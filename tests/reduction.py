"""Independent reachability checks for Rankline's transitive reduction."""

from itertools import combinations, product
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
REDUCE = "--reduce-transitive"
KEEP = "--keep-labeled"
OUT = "--output-format"
# Noncontiguous SCCs {a,d}, {b,g}, {c,e}, with both essential and redundant
# parallel connections, alternate first hops, and an isolated vertex.
NODES = set("abcdeghkz")
EDGES = {tuple(p): None for p in "ad da aa bg gb gg ce ec ab ag db dg ak bc ge ke ch eh ac de ah dh bh gh kh".split()}
EDGES.update({("a", "a"): "loop", ("d", "b"): "essential", ("a", "c"): 'Δ "<&>"',
              ("d", "h"): "skip\nlevels", ("g", "h"): "priority", ("k", "h"): "priority"})


def source(nodes, edges):
    lines = ['title "Reduction & reachability"'] + [f"node {n}" for n in sorted(nodes)]
    for (a, b), text in sorted(edges.items()):
        lines.append(f"{a} -> {b}" + (" " + json.dumps(text, ensure_ascii=False) if text else ""))
    return "\n".join(lines).encode()


def visit(start, edges):
    seen, stack = {start}, [start]
    while stack:
        u = stack.pop()
        for a, b in edges:
            if a == u and b not in seen:
                seen.add(b)
                stack.append(b)
    return seen


def reference(nodes, edges, keep):
    """Brute force: remove an entire SCC-to-SCC connection before each search."""
    reachable = {u: visit(u, edges) for u in nodes}
    groups = sorted({tuple(sorted(v for v in reachable[u] if u in reachable[v])) for u in nodes})
    group = {v: i for i, members in enumerate(groups) for v in members}
    links = {(group[u], group[v]) for u, v in edges if group[u] != group[v]}
    redundant = {(u, v) for u, v in links if v in visit(u, links - {(u, v)})}
    shortcuts = {e for e in edges if (group[e[0]], group[e[1]]) in redundant}
    protected = {e for e in shortcuts if keep and edges[e] is not None}
    removed = shortcuts - protected
    result = {edge: text for edge, text in edges.items() if edge not in removed}
    return result, groups, group, sorted(removed), len(protected)


def generated(seed):
    rng = random.Random(4210 + seed)
    ids = list("abcdefghijk")[:rng.randint(5, 11)]
    rng.shuffle(ids)
    if seed % 3 == 0:
        arcs = set(zip(ids, ids[1:]))
        arcs.update(e for e in combinations(ids, 2) if rng.random() < .4)
    elif seed % 3 == 1:
        # Random forward links between small cycles.
        arcs = {(a, b) for a, b in combinations(ids, 2) if rng.random() < .45}
        for a, b in zip(ids[::2], ids[1::2]):
            arcs.update(((a, b), (b, a)))
    else:
        arcs = {pair for pair in product(ids, repeat=2) if rng.random() < .2}
    return set(ids), {e: "keep Δ" if rng.random() < .4 else None for e in sorted(arcs)}


class Reduction(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        return p.stdout

    def verify(self, doc, nodes, edges, keep):
        names = sorted(nodes)
        index = {name: i for i, name in enumerate(names)}
        result, groups, group, removed, protected = reference(nodes, edges, keep)
        self.assertEqual([n["id"] for n in doc["nodes"]], names)
        self.assertEqual(doc["components"], [[index[v] for v in g] for g in groups])
        self.assertEqual([(p[0], p[-1]) for p in doc["paths"]],
                         [(index[u], index[v]) for u, v in sorted(result)])
        self.assertEqual([t and t["text"] for t in doc["edge_labels"]],
                         [result[e] for e in sorted(result)])
        for v in nodes:
            self.assertEqual(visit(v, edges), visit(v, result))

        info = doc["reduction"]
        self.assertEqual(info["input_edges"], len(edges))
        self.assertIs(info["keep_labeled"], keep)
        self.assertEqual(info["retained_labeled"], protected)
        self.assertEqual([(e["from"], e["to"], e["label"]) for e in info["removed"]],
                         [(index[a], index[b], edges[a, b]) for a, b in removed])
        links = {(group[a], group[b]) for a, b in result if group[a] != group[b]}
        essential = {(a, b) for a, b in links if b not in visit(a, links - {(a, b)})}
        for (a, b), record in zip(removed, info["removed"]):
            step = record["via_component"]
            self.assertIs(type(step), int)
            choices = {v for u, v in essential if u == group[a] and v != group[b]
                       and group[b] in visit(v, essential)}
            self.assertEqual(step, min(choices))
        return result

    def test_small_graphs(self):
        for seed in range(40):
            nodes, edges = generated(seed)
            for keep in (False, True):
                with self.subTest(seed=seed, keep=keep):
                    flags = (KEEP, REDUCE) if keep else (REDUCE,)
                    raw = self.call(source(nodes, edges), *flags, OUT, "report")
                    self.verify(json.loads(raw), nodes, edges, keep)

    def test_formats_and_idempotence(self):
        data = source(NODES, EDGES)
        shuffled = data.splitlines()
        shuffled += shuffled[-3:]
        random.Random(24).shuffle(shuffled)
        for keep in (False, True):
            flags = (REDUCE, KEEP) if keep else (REDUCE,)
            report = self.call(data, *flags, OUT, "report")
            self.assertEqual(report, self.call(b"\n".join(shuffled), *flags, OUT, "report"))
            doc = json.loads(report)
            reduced = self.verify(doc, NODES, EDGES, keep)
            self.assertEqual(len(doc["reduction"]["removed"]), 3 if keep else 7)
            standalone = source(NODES, reduced)
            doc.pop("reduction")
            self.assertEqual(doc, json.loads(self.call(standalone, OUT, "report")))

            svg = ET.fromstring(self.call(data, *flags))
            self.assertCountEqual([(p.get("data-from"), p.get("data-to"))
                                   for p in svg.iter(SVG + "path") if p.get("class") == "edge"],
                                  reduced)
            for fmt in ("json", "dot"):
                imported = self.call(data, OUT, fmt)
                read = ("--input-format", fmt)
                self.assertEqual(report, self.call(imported, *read, *flags, OUT, "report"))
                exported = self.call(imported, *read, *flags, OUT, fmt)
                self.assertEqual(exported, self.call(standalone, OUT, fmt))
                self.assertEqual(exported, self.call(exported, *read, *flags, OUT, fmt))
                again = json.loads(self.call(exported, *read, *flags, OUT, "report"))
                self.verify(again, NODES, reduced, keep)
                self.assertEqual(again["reduction"]["removed"], [])

    def test_witness_ignores_protected_shortcut(self):
        # a has a smaller index than m, but z->a is itself redundant.
        edges = {tuple(p): None for p in "zm ma at zt".split()}
        edges["z", "a"] = "keep"
        nodes = set("zmat")
        report = json.loads(self.call(source(nodes, edges), REDUCE, KEEP, OUT, "report"))
        self.verify(report, nodes, edges, True)
        self.assertEqual(report["reduction"]["removed"][0]["via_component"], 1)

    def test_selection_first(self):
        # A one-hop focus omits c, so the shortcut a->d has no alternate.
        # At two hops it does. The shortest route a->d uses only the shortcut.
        edges = {tuple(p): None for p in "ab bc cd ad de ef xx".split()}
        edges["a", "d"] = "shortcut"
        data = source(set("_abcdefx"), edges)
        for args, names in [(("--focus", "a", "--walk", "out"), "abd"),
                            (("--focus", "a", "--walk", "out", "--hops", "2"), "abcde"),
                            (("--route", "a", "d"), "ad")]:
            with self.subTest(args=args):
                report = json.loads(self.call(data, REDUCE, *args, OUT, "report"))
                subset = {e: t for e, t in edges.items() if all(n in names for n in e)}
                self.verify(report, set(names), subset, False)
                self.assertEqual(report["selection"]["original_edges"], len(edges))
                if args[0] == "--route":
                    self.assertEqual(report["selection"]["distance"], 1)

    def test_reduction_precedes_checks(self):
        # At zero ordering passes, the a->c bypass crosses d->e once.
        graph = b'a -> b -> c\na -> c "bypass"\nd -> e'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checked.json"
            for flags, status in [((), 3), ((REDUCE,), 0), ((REDUCE, KEEP), 3)]:
                self.call(graph, *flags, "--check", "--passes", "0", "--max-crossings", "0",
                          "--report", path, status=status)
                report = json.loads(path.read_bytes())
                self.assertEqual("reduction" in report, bool(flags))
                self.assertEqual(report["crossings_after"], int(status == 3))
                self.assertIs(report["checks"]["passed"], status == 0)

    def test_flags(self):
        for args in ((KEEP,), (REDUCE, REDUCE), (KEEP, REDUCE, KEEP)):
            self.call(b"a->b", *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
