"""Compare --change-context to distances on the union of two input graphs."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT, VIEW, CONTEXT = "--output-format", "--compare-view", "--change-context"


def graph(ids, edges, *, labels=None, title="", direction="tb"):
    nodes = {v: (labels or {}).get(v, v) for v in ids}
    return dict(nodes=nodes, edges=edges, title=title, direction=direction)


def export(g, keep=None):
    names = set(g["nodes"]) if keep is None else g["nodes"].keys() & keep
    nodes = [dict(id=v, label=g["nodes"][v]) for v in sorted(names)]
    edges = []
    for (a, b), label in sorted(g["edges"].items()):
        if a in names and b in names:
            link = {"from": a, "to": b}
            if label:
                link["label"] = label
            edges.append(link)
    doc = dict(direction=g["direction"], nodes=nodes, edges=edges)
    if g["title"]:
        doc["title"] = g["title"]
    return doc


def changes(a, b):
    rows = []
    for key in sorted(a.keys() | b.keys()):
        if a.get(key) != b.get(key):
            kind = "added" if key not in a else "removed" if key not in b else "relabeled"
            identity = {"from": key[0], "to": key[1]} if isinstance(key, tuple) else {"id": key}
            rows.append(dict(identity, before=a.get(key), after=b.get(key), change=kind))
    return rows


def project(old, new, hops):
    nodes = old["nodes"].keys() | new["nodes"].keys()
    links = old["edges"].keys() | new["edges"].keys()
    edits = changes(old["nodes"], new["nodes"])
    arrows = changes(old["edges"], new["edges"])
    seeds = {row["id"] for row in edits}
    for row in arrows:
        seeds.update((row["from"], row["to"]))

    # All-pairs shortest distances on a small, undirected union. Even a very
    # large finite radius must exclude components unreachable from every edit.
    distance = {(u, v): 0 if u == v else float("inf") for u, v in product(nodes, repeat=2)}
    for a, b in links:
        if a != b:
            distance[a, b] = distance[b, a] = 1
    for k, a, b in product(sorted(nodes), repeat=3):
        distance[a, b] = min(distance[a, b], distance[a, k]+distance[k, b])
    keep = {v for v in nodes if not seeds or any(distance[s, v] <= hops for s in seeds)}
    if any(keep.isdisjoint(g["nodes"]) for g in (old, new)):
        keep.add(min(old["nodes"].keys() & new["nodes"].keys()))
    before, after = export(old, keep), export(new, keep)

    def summary(doc):
        return dict(title=doc.get("title", ""), direction=doc["direction"],
                    nodes=len(doc["nodes"]), edges=len(doc["edges"]))

    diff = dict(schema=1, equal=(old == new), before=summary(before), after=summary(after),
                nodes=edits, edges=arrows)
    return before, after, diff


class Context(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "earlier graph.json"

    def invoke(self, old, new, hops, *args):
        self.base.write_text(json.dumps(export(old), ensure_ascii=False), encoding="utf-8")
        data = export(new)
        data["nodes"].reverse()
        data["edges"].reverse()
        cmd = [BINARY, "--input-format", "json", "--compare", self.base, CONTEXT, str(hops), *args]
        p = subprocess.run(cmd, input=json.dumps(data).encode(), capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 0, (args, p.stderr[:400]))
        self.assertEqual(p.stderr, b"")
        return json.loads(p.stdout)

    def verify(self, old, new, hops):
        before, after, expected = project(old, new, hops)
        for side, want in (("before", before), ("after", after)):
            self.assertEqual(self.invoke(old, new, hops, VIEW, side, OUT, "json"), want)
        actual = self.invoke(old, new, hops, OUT, "changes")
        self.assertEqual({key: actual[key] for key in expected}, expected)
        return {n["id"] for doc in (before, after) for n in doc["nodes"]}

    def test_hops_both_directions_and_induction(self):
        arcs = {tuple(pair): "" for pair in "ab cb dc bd de fe fg hi cc".split()}
        old = graph("abcdefghij", arcs)
        new = graph("abcdefghij", arcs, labels={"c": "Changed Δ"})
        for hops, names in [(0, "c"), (1, "bcd"), (2, "abcde"), (10000, "abcdefg")]:
            with self.subTest(hops=hops):
                self.assertEqual(self.verify(old, new, hops), set(names))

    def test_all_edge_edit_kinds(self):
        # The unchanged reverse arrow and each self-loop stay in the induced
        # graphs. An existing unlabeled edge and an absent edge are different.
        fixed = {tuple(pair): "" for pair in "ba ax bt cy dq pq".split()}
        old = graph("abcdetxyqp", {**fixed, ("a", "b"): "", ("c", "d"): "go", ("e", "e"): ""})
        new = graph("abcdetxyqp", {**fixed, ("a", "b"): "go", ("d", "c"): "", ("e", "e"): "again"})
        self.assertEqual(self.verify(old, new, 0), set("abcde"))
        self.assertEqual(self.verify(old, new, 1), set("abcdetxyq"))

    def test_anchor_and_disjoint_inputs(self):
        common = ["Ω", "a #1", "007"]
        arcs = {("007", "a #1"): "", ("007", "007"): "retry", ("a #1", "Ω"): ""}
        small = graph(common, arcs)
        big = graph(common + ["! extra"], arcs)
        # The anchor is the first common ID. It is added after expansion and
        # cannot pull in its own neighborhood, even at the largest radius.
        for old, new in ((small, big), (big, small)):
            for hops in (0, 10000):
                self.assertEqual(self.verify(old, new, hops), {"007", "! extra"})
        self.verify(graph("ab", {("a", "b"): ""}), graph("xy", {("y", "x"): ""}), 0)

    def test_no_structural_edits(self):
        arcs = {("a", "b"): "link", ("c", "c"): ""}
        old = graph("abcde", arcs, title="First")
        for new in (old, graph("abcde", arcs, title="Second"),
                    graph("abcde", arcs, title="First", direction="rl")):
            self.assertEqual(self.verify(old, new, 0), set("abcde"))

    def test_select_before_simplifying(self):
        # At radius zero the middle node disappears, making the changed
        # shortcut indispensable. At radius one it is redundant again.
        path = {("s", "a"): "", ("a", "t"): ""}
        old = graph("satx", {**path, ("s", "t"): "old"})
        new = graph("satx", {**path, ("s", "t"): "new"})
        for side, g in (("before", old), ("after", new)):
            opts = (VIEW, side, "--reduce-transitive", OUT, "json")
            self.assertEqual(self.invoke(old, new, 0, *opts), export(g, set("st")))
            self.assertEqual(self.invoke(old, new, 1, *opts), export(graph("sat", path)))
        ring = {("a", "b"): "", ("b", "c"): "", ("c", "a"): ""}
        old, new = graph("abc", ring), graph("abc", ring, labels={"b": "Renamed"})
        for side, g in (("before", old), ("after", new)):
            self.assertEqual(self.invoke(old, new, 0, VIEW, side, "--collapse-cycles", OUT, "json"),
                             export(g, {"b"}))

    def test_seeded_mutations(self):
        for seed in range(10):
            rng = random.Random(1360+seed)
            names = [f"n{i:02d}" for i in range(15)]
            links = {}
            for i in range(1, len(names)):
                pair = names[i], rng.choice(names[:i])
                links[pair if rng.randrange(2) else pair[::-1]] = rng.choice(["", "wire"])
            for _ in range(5):
                links[rng.choice(names), rng.choice(names)] = ""
            old = graph(names + ["remote"], links)
            updated, labels = links.copy(), {}
            pivot = rng.choice(names)
            if seed % 5 == 0:
                labels[pivot] = "Updated"
            elif seed % 5 == 1:
                updated[rng.choice(sorted(links))] = "New label"
            elif seed % 5 == 2:
                names.remove(pivot)
                updated = {e: text for e, text in links.items() if pivot not in e}
            elif seed % 5 == 3:
                names.append("new")
                updated["new", pivot] = ""
            else:
                del updated[rng.choice(sorted(links))]
                updated[pivot, pivot] = "local"
            new = graph(names + ["remote"], updated, labels=labels)
            for hops in (0, rng.randint(1, 3)):
                with self.subTest(seed=seed, hops=hops):
                    self.assertNotIn("remote", self.verify(old, new, hops))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
