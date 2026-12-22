"""Cross-check graph comparisons by joining independent ID and endpoint maps."""

import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
IN, OUT = "--input-format", "--output-format"
FORMATS = ("rank", "json", "dot", "csv")
A, B, C = 'α "feed" \\ #1', "002", "new <line> 🌱"
BEFORE = dict(title="Before Δ", direction="bt",
              nodes=[{"id": A, "label": "Feed\nfirst"}, B, C, "isolated"],
              edges=[[A, B], [B, C, "route"], [C, A], [A, A, "retry"], [C, C], [B, "old"]])
AFTER = dict(title="After & ship", direction="rl",
             nodes=[{"id": A, "label": "Updated\tΔ"}, B, C, "added"],
             edges=[[A, B, "go"], [B, C], [A, C], [A, A, "again"], [B, B], [B, "now"]])
FLOW = b"""s->a->m->t
s->b->m
a->k
k->m
k->a "retry"
s->m "shortcut"
z->z
"""
EDIT = FLOW.replace(b"retry", b"repeat").replace(b"shortcut", b"fast") + b"node extra\n"


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode()


def index(doc):
    nodes = {}
    for item in doc.get("nodes", []):
        if isinstance(item, str):
            item = {"id": item}
        nodes[item["id"]] = item.get("label", item["id"])
    edges = {}
    for edge in doc.get("edges", []):
        if isinstance(edge, list):
            edge = dict(zip(("from", "to", "label"), edge))
        a, b = edge["from"], edge["to"]
        nodes.setdefault(a, a)
        nodes.setdefault(b, b)
        edges[a, b] = edge.get("label", edges.get((a, b), ""))
    meta = dict(title=doc.get("title", ""), direction=doc.get("direction", "tb"),
                nodes=len(nodes), edges=len(edges))
    return meta, nodes, edges


def reference(old, new):
    before, a, x = index(old)
    after, b, y = index(new)

    def changes(left, right):
        for key in sorted(left.keys() | right.keys()):
            if left.get(key) == right.get(key):
                continue
            status = "added" if key not in left else "removed" if key not in right else "relabeled"
            row = {"from": key[0], "to": key[1]} if isinstance(key, tuple) else {"id": key}
            yield dict(row, change=status, before=left.get(key), after=right.get(key))

    return dict(schema=1, equal=(before, a, x) == (after, b, y), before=before, after=after,
                nodes=list(changes(a, b)), edges=list(changes(x, y)))


class Comparison(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name) / "saved graph"
        self.current = Path(folder.name) / "edited graph"
        self.sidecar = Path(folder.name) / "checked.json"

    def call(self, *args, data=None, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:400]))
        if status or "--check" in args:
            self.assertEqual(p.stdout, b"")
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def compare(self, old, new, *opts, fmt="rank", base_fmt=None, expected=None):
        self.base.write_bytes(old)
        self.current.write_bytes(new)
        source = (self.current, IN, fmt, *opts)
        args = (*source, "--compare", self.base)
        if base_fmt is not None:
            args += ("--base-format", base_fmt)
        if expected is None:
            a = json.loads(self.call(self.base, IN, base_fmt or fmt, *opts, OUT, "json"))
            b = json.loads(self.call(*source, OUT, "json"))
            expected = reference(a, b)
            self.assertIs(expected["equal"], a == b)
        payload = json.loads(self.call(*args, OUT, "changes"))
        self.assertEqual(payload, expected)
        self.assertIs(payload["equal"], expected["equal"])
        layout = json.loads(self.call(*args, OUT, "report"))
        self.assertEqual(layout.pop("comparison"), payload)
        plain = json.loads(self.call(*source, OUT, "report"))
        # These cases have a fixed orientation. The comparison key adds a
        # header, translating every box without changing its size or layer.
        changed = any(payload["before"][k] != payload["after"][k] for k in ("direction", "title"))
        height = 74 if changed else 52
        plain["canvas"]["height"] += height
        for item in plain["nodes"] + plain["edge_labels"]:
            if item is not None:
                item["bounds"][1] += height
        self.assertEqual(layout, plain)
        return payload

    def test_all_format_pairs(self):
        def formats(graph):
            return {fmt: self.call(IN, "json", OUT, fmt, data=encode(graph)) for fmt in FORMATS}

        old, new = formats(BEFORE), formats(AFTER)
        expected = reference(BEFORE, AFTER)
        for left in FORMATS:
            for right in FORMATS:
                with self.subTest(base=left, current=right):
                    override = left if left != right else None
                    self.compare(old[left], new[right], fmt=right, base_fmt=override, expected=expected)
        # An unlabeled edge has an empty label. Only an absent edge is null.
        rows = {(e["from"], e["to"]): (e["before"], e["after"]) for e in expected["edges"]}
        self.assertEqual((rows[C, A], rows[A, C]), (("", None), (None, "")))
        self.assertEqual((rows[A, B], rows[B, C]), (("", "go"), ("route", "")))

    def test_reordering_and_normalization(self):
        old = b'node alone\na->b "go" ->c\nc->c\n'
        new = b'# revised\nc -> c\nb -> c\nnode b "b"\na -> b\nnode alone\na -> b "go"\n'
        payload = self.compare(old, new)
        self.assertTrue(payload["equal"])
        self.assertEqual((payload["nodes"], payload["edges"]), ([], []))
        self.compare(old, self.call(OUT, "dot", data=new), fmt="dot", base_fmt="rank")

    def test_metadata_ignores_layout_overrides(self):
        for base, edited in [({}, {"title": "New title"}), ({"title": "Old"}, {}),
                             ({"direction": "auto"}, {"direction": "tb"}),
                             ({"direction": "lr"}, {"direction": "rl"}),
                             ({"direction": "auto"}, {"direction": "auto"})]:
            a, b = dict(base, edges=[["a", "b"]]), dict(edited, edges=[["a", "b"]])
            payload = self.compare(encode(a), encode(b), "--direction", "bt", "--passes", "0",
                                   fmt="json", expected=reference(a, b))
            self.assertIs(payload["equal"], base == edited)
            self.assertFalse(payload["nodes"] or payload["edges"])

    def test_visible_graph_transforms(self):
        cases = [(), ("--focus", "s", "--hops", "0"), ("--route", "s", "t"), ("--longest",),
                 ("--reduce-transitive",), ("--reduce-transitive", "--keep-labeled"),
                 ("--collapse-cycles",), ("--longest", "--collapse-cycles")]
        for opts in cases:
            with self.subTest(options=opts):
                result = self.compare(FLOW, EDIT, *opts)
                self.assertIs(result["equal"], opts in (cases[1], cases[-1]))

    def test_every_index_moves(self):
        # A single new ID sorts ahead of all 256 existing nodes. None of the
        # 255 edge identities or their labels changes when the indices shift.
        ids = [f"v{i:03d}" for i in range(256)]
        links = [[a, b, "hop"] for a, b in zip(ids, ids[1:])]
        old = dict(nodes=ids, edges=links)
        new = dict(nodes=ids[::-1]+["000"], edges=links[::-1])
        diff = self.compare(encode(old), encode(new), fmt="json", expected=reference(old, new))
        self.assertEqual(diff["edges"], [])
        self.assertEqual(diff["nodes"], [dict(id="000", change="added", before=None, after="000")])

    def test_seeded_index_shifts(self):
        for seed in range(12):
            rng = random.Random(1320+seed)
            ids = [f"stage{i:02d}" for i in range(20)]
            arcs = {(a, b): rng.choice(["", "x", "Δ"]) for a in ids for b in ids if rng.random() < .08}
            keep = set(rng.sample(ids, 16))
            edited = {pair: text for pair, text in arcs.items() if set(pair) <= keep}
            extra = [f"00-{v}" for v in range(8)]
            current = sorted(keep) + extra
            for _ in range(12):
                edited[rng.choice(current), rng.choice(current)] = rng.choice(["", "label", "updated"])

            def graph(names, labels, edges):
                nodes = [{"id": v, "label": labels.get(v, v)} for v in names]
                links = [[a, b, text] if text else [a, b] for (a, b), text in edges.items()]
                rng.shuffle(nodes)
                rng.shuffle(links)
                return dict(nodes=nodes, edges=links)

            before = graph(ids, {}, arcs)
            after = graph(current, {v: f"New {v}" for v in sorted(keep)[::4]}, edited)
            with self.subTest(seed=seed):
                self.compare(encode(before), encode(after), fmt="json", expected=reference(before, after))

    def test_unchanged_gate(self):
        self.base.write_bytes(FLOW)
        args = ("--compare", self.base, "--check", "--unchanged")
        for data, filters, equal in [(FLOW, (), True), (EDIT, (), False),
                                     (EDIT, ("--longest", "--collapse-cycles"), True)]:
            self.call(*args, *filters, "--report", self.sidecar, data=data, status=0 if equal else 3)
            doc = json.loads(self.sidecar.read_bytes())
            self.assertIs(doc["checks"]["unchanged_required"], True)
            self.assertIs(doc["checks"]["passed"], equal)
            self.assertIs(doc["comparison"]["equal"], equal)
            plain = self.call("--compare", self.base, *filters, OUT, "changes", data=data)
            self.assertEqual(doc["comparison"], json.loads(plain))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
