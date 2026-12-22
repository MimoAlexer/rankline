"""Compare --reuse-order against independent projection and explicit --before."""

import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT, REUSE, STRICT = "--output-format", "--reuse-order", "--order-file"
ORDER, REPORT = (OUT, "order"), (OUT, "report")
MIXED = b"""a -> m -> t
b -> m
c -> n -> t
d -> n
fresh -> m
other -> n
m -> u
n -> u
b -> u "long route"
"""
CHAINS = [["c", "n", "gone", "a", "m", "b", "t", "u"],
          ["other", "ghost", "d"], ["zz", "Δ"]]
FLOW = b"s->a->t\ns->b->t\na->z->a\nz->t\nnode h"


def projection(chains, report):
    names = [node["id"] for node in report["nodes"]]
    index = {name: i for i, name in enumerate(names)}
    saved = {name for chain in chains for name in chain}
    pairs = []
    for row in report["layers"]:
        visible = {names[v] for v in row if v < len(names)}
        for chain in chains:
            kept = [index[name] for name in chain if name in visible]
            pairs.extend([a, b] for a, b in zip(kept, kept[1:]))
    missing = sorted(saved - index.keys())
    return dict(chains=len(chains), matched=len(saved)-len(missing),
                missing=missing, pairs=sorted(pairs))


def encode(chains, scrambled=False):
    lines = chains
    if scrambled:
        lines = [pair for chain in chains for pair in zip(chain, chain[1:])]
        lines += lines[::3]
        random.Random(129).shuffle(lines)
    rules = [" < ".join(json.dumps(v, ensure_ascii=False) for v in row) for row in lines]
    return ("\ufeff# Previous layout\r\n" + "\r\n".join(rules)).encode()


def flags(pairs):
    return [arg for a, b in pairs for arg in ("--before", a, b)]


class ReuseOrder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.snapshot = Path(folder.name) / "saved order.txt"
        self.sidecar = Path(folder.name) / "layout.json"
        self.reuse = (REUSE, self.snapshot)

    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def compare(self, graph, chains, *opts, extra=(), snapshot=None):
        current = json.loads(self.call(graph, *opts, *REPORT))
        info = projection(chains, current)
        ids = [n["id"] for n in current["nodes"]]
        rules = [(ids[a], ids[b]) for a, b in info["pairs"]]
        explicit = json.loads(self.call(graph, *opts, *flags(rules), *flags(extra), *REPORT))
        self.assertNotIn("order_reuse", explicit)
        self.snapshot.write_bytes(snapshot if snapshot is not None else encode(chains))
        raw = self.call(graph, *self.reuse, *opts, *flags(extra), *REPORT)
        doc = json.loads(raw)
        self.assertEqual(doc.pop("order_reuse"), info)
        self.assertEqual(doc, explicit)
        # A shuffled bag of adjacent pairs with duplicates describes the same chains.
        self.snapshot.write_bytes(encode(chains, scrambled=True))
        again = self.call(graph, *opts, *flags(extra), *self.reuse, *REPORT)
        self.assertEqual(again, raw)
        return rules

    def test_interleaving_and_free_nodes(self):
        extra = [("a", "fresh"), ("fresh", "b"), ("d", "b"), ("c", "a"), ("d", "b")]
        for direction in ("tb", "bt", "lr", "rl"):
            args = ("--direction", direction, "--geometry", "--explain-crossings")
            rules = self.compare(MIXED, CHAINS, *args, extra=extra)
            self.assertCountEqual(rules, [("c", "a"), ("a", "b"), ("other", "d"),
                                          ("n", "m"), ("t", "u")])
        self.call(MIXED, STRICT, self.snapshot, status=1)
        for fmt in ((), ORDER):
            self.assertEqual(self.call(MIXED, *self.reuse, *flags(extra), *fmt),
                             self.call(MIXED, *flags(rules + extra), *fmt))
        self.call(MIXED, *self.reuse, "--check", "--report", self.sidecar)
        self.assertEqual(json.loads(self.sidecar.read_bytes())["order_reuse"]["matched"], 9)

    def test_real_snapshot_after_edits(self):
        old = b"a->m->t\nb->m\nc->n->u\nd->n\na->u"
        snapshot = self.call(old, *ORDER, "--report", self.sidecar)
        doc = json.loads(self.sidecar.read_bytes())
        ids = [n["id"] for n in doc["nodes"]]
        rows = [[ids[v] for v in row if v < len(ids)] for row in doc["layers"]]
        self.assertTrue(any(len(a) > len(b) for a, b in zip(doc["layers"], rows)))
        chains = [row for row in rows if len(row) > 1]
        self.compare(old, chains, snapshot=snapshot)
        edited = b"a->b->m->t\nc->n->u\nfresh->n\nc->t"
        rules = self.compare(edited, chains, "--passes", "0", snapshot=snapshot)
        self.assertEqual(len(rules), 1)  # Only a and c remain peers from the old first rank.

    def test_selection_and_collapse(self):
        chains = [["b", "lost", "a", "z"], ["s", "h", "t"]]
        for opts in [(), ("--focus", "s"), ("--route", "s", "t"), ("--longest",),
                     ("--collapse-cycles",), ("--reduce-transitive", "--collapse-cycles")]:
            with self.subTest(opts=opts):
                self.compare(FLOW, chains, *opts)

    def test_quoted_missing_and_empty(self):
        quoted = ['id #7', 'sign < "<"', 'α\\β', '新 🌱']
        graph = "\n".join(f"node {json.dumps(v, ensure_ascii=False)}" for v in quoted).encode()
        chains = [[quoted[1], "Ω", "0", quoted[0], "á", quoted[3]], ["gone", quoted[2]]]
        self.compare(graph, chains)
        for saved in ([], [["gone", "absent"]], [["a", "m", "u"]], [["b", "gone"]]):
            self.assertFalse(self.compare(MIXED, saved))

    def test_seeded_edits(self):
        for seed in range(12):
            rng = random.Random(1290+seed)
            ids = [f"v{i}" for i in range(12)]
            rng.shuffle(ids)
            saved = [ids[:6], ids[6:10], ids[10:]]
            visible = rng.sample(ids, 9) + ["new"]
            lines = [f"node {v}" for v in visible]
            lines += [f"{u}->{v}" for i, u in enumerate(visible)
                      for v in visible[i+1:] if rng.random() < .28]
            rng.shuffle(lines)
            with self.subTest(seed=seed):
                self.compare("\n".join(lines).encode(), saved, "--passes", str(seed % 3),
                             "--lower-bound", "--exact-budget", "3000")

    def test_conflicts_and_invalid_sources(self):
        # Neither x, y nor w occurs in FLOW. Validate chains before projection.
        for rules in [b"x<x", b"x<y<w<x", b"x<y\nx<w", b"y<x\nw<x", b"x << y",
                      b"a<lost<b<z", b"z<lost<a"]:
            with self.subTest(rules=rules):
                self.snapshot.write_bytes(rules)
                self.call(FLOW, *self.reuse, status=1)
        self.snapshot.write_bytes(b"a<lost<b")
        self.call(FLOW, *self.reuse, "--before", "b", "a", status=1)
        self.call(FLOW, *self.reuse, "--before", "lost", "b", status=1)
        for args in [(REUSE,), (REUSE, "-"), (*self.reuse, *self.reuse),
                     (*self.reuse, STRICT, self.snapshot), (STRICT, self.snapshot, *self.reuse)]:
            self.call(FLOW, *args, status=2)

    def test_id_limit_before_projection(self):
        chain = [f"old{i:05d}" for i in range(10000)]
        self.snapshot.write_bytes(encode([chain], scrambled=True))
        result = json.loads(self.call(MIXED, *self.reuse, *REPORT))
        self.assertEqual(result["order_reuse"], dict(chains=1, matched=0, missing=chain, pairs=[]))
        with self.snapshot.open("ab") as stream:
            stream.write(b"\nold09999 < old10000\n")
        self.call(MIXED, *self.reuse, status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
