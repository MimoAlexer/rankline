"""Check revision-order stability against pair enumeration and saved snapshots."""

from itertools import combinations
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
ALIGN, VIEW, OUT = "--align-order", "--compare-view", "--output-format"
BOTH = (VIEW, "both")
REPORT = (OUT, "report")
BASE = b"s->a->x\ns->b->y\ns->c->z"
SHIFT = b"root->s\ns->a->z\ns->b->y\ns->c->x"
OLD = r'''s -> "a\"name" -> end
s -> "channel #2" -> end
s -> "moved" -> end
s -> "removed" -> end
s -> "β <3>" -> end
s -> end "bypass"
'''.encode()
NEW = r'''s -> "a\"name" -> moved -> end
s -> "channel #2" -> end
s -> "β <3>" -> end
s -> new -> end
s -> end "bypass"
'''.encode()


def rows(doc):
    names = [v["id"] for v in doc["nodes"]]
    return [[names[i] for i in row if i < len(names)] for row in doc["layers"]]


def comparison(before, after):
    def positions(doc):
        return {name: (r, i) for r, row in enumerate(rows(doc)) for i, name in enumerate(row)}

    a, b = positions(before), positions(after)
    shared = sorted(a.keys() & b.keys())
    moved = [{"id": v, "before": a[v][0], "after": b[v][0]} for v in shared if a[v][0] != b[v][0]]
    pairs = flips = 0
    for x, y in combinations(shared, 2):
        if a[x][0] == a[y][0] and b[x][0] == b[y][0]:
            pairs += 1
            flips += (a[x][1]-a[y][1]) * (b[x][1]-b[y][1]) < 0
    return dict(shared_nodes=len(shared), moved_layers=moved, comparable_pairs=pairs, inversions=flips)


def projected(before, after):
    chains = [row for row in rows(before) if len(row) > 1]
    saved = {v for row in chains for v in row}
    idx = {n["id"]: i for i, n in enumerate(after["nodes"])}
    pairs = []
    for chain in chains:
        for row in rows(after):
            kept = [idx[v] for v in chain if v in row]
            pairs.extend([a, b] for a, b in zip(kept, kept[1:]))
    return dict(chains=len(chains), matched=len(saved & idx.keys()),
                missing=sorted(saved - idx.keys()), pairs=sorted(pairs))


class Alignment(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.old, self.now, self.rules, self.saved, self.side = (
            Path(folder.name)/name for name in ("base", "current", "extra", "saved", "report"))
        self.args = (self.now, "--compare", self.old)

    def call(self, *args, status=0):
        p = subprocess.run([BINARY, *args], input=b"", capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        return p.stdout

    def pair(self, *args):
        doc = json.loads(self.call(*self.args, *BOTH, *args, *REPORT))
        before, after = [panel["layout"] for panel in doc["panels"]]
        self.assertEqual(doc["order_comparison"], comparison(before, after))
        return doc

    def exercise(self, old, new, *opts, extra=(), replay=None):
        self.old.write_bytes(old)
        self.now.write_bytes(new)
        raw = self.pair(*opts, *extra)
        aligned = self.pair(ALIGN, *opts, *extra)
        self.assertEqual(raw["comparison"], aligned["comparison"])
        self.assertEqual(aligned["order_comparison"]["inversions"], 0)

        # Construct a real snapshot via the public exporter. Baseline rows with
        # exactly one real node count as shared but do not create saved chains.
        snap = self.call(self.old, *opts, *extra, OUT, "order", "--report", self.side)
        self.saved.write_bytes(snap)
        before = json.loads(self.side.read_bytes())
        self.assertEqual(raw["panels"][0]["layout"], before)
        self.assertEqual(aligned["panels"][0]["layout"], before)
        hard = extra if replay is None else replay
        manual = ("--reuse-order", self.saved, *hard, *opts)
        after = json.loads(self.call(self.now, *manual, *REPORT))
        self.assertEqual(after["order_reuse"], projected(before, after))
        self.assertEqual(aligned["panels"][1]["layout"], after)

        # An ordinary single-panel comparison has its own legend and padding.
        expected = self.call(*self.args, *manual, *REPORT)
        self.assertNotIn("order_comparison", json.loads(expected))
        for mode in ((), (VIEW, "after")):
            actual = self.call(*self.args, *mode, *opts, *extra, ALIGN, *REPORT)
            self.assertEqual(actual, expected)
        return raw, aligned

    def test_moved_intact_layers(self):
        raw, aligned = self.exercise(BASE, SHIFT, "--geometry", "--explain-crossings")
        info = raw["order_comparison"]
        self.assertEqual(info["shared_nodes"], 7)
        self.assertEqual(len(info["moved_layers"]), 7)
        self.assertEqual((info["comparable_pairs"], info["inversions"]), (6, 3))
        self.assertEqual(aligned["order_comparison"]["comparable_pairs"], 6)
        self.assertEqual(aligned["panels"][1]["layout"]["crossings_after"], 3)
        self.assertEqual(self.call(*self.args, ALIGN),
                         self.call(*self.args, "--reuse-order", self.saved))

    def test_removed_and_reassigned_members(self):
        _, aligned = self.exercise(OLD, NEW, "--direction", "rl", "--passes", "0")
        after = aligned["panels"][1]["layout"]
        self.assertTrue(any(len(p) > 2 for p in after["paths"]))
        self.assertEqual(aligned["order_comparison"]["comparable_pairs"], 3)
        info = after["order_reuse"]
        self.assertEqual((info["matched"], info["missing"]), (4, ["removed"]))
        ids = [v["id"] for v in after["nodes"]]
        self.assertIn([ids.index("channel #2"), ids.index("β <3>")], info["pairs"])

    def test_extra_rules_in_both_layouts(self):
        self.rules.write_text("z < x\n")
        before = ("--before", "c", "a")
        self.exercise(BASE, SHIFT, "--direction", "auto",
                      extra=(*before, "--order-file", self.rules),
                      replay=(*before, "--before", "z", "x"))
        self.exercise(OLD, NEW, extra=("--before", "β <3>", "channel #2"))

    def test_selected_and_collapsed_views(self):
        old = b"s->a->t\ns->b->t\na->z->a\nz->t\nnode spare"
        new = b"s->a->t\ns->b->t\na->n->a\nn->t\ns->c->t"
        for opts in [("--focus", "s"), ("--route", "s", "t"), ("--longest",),
                     ("--reduce-transitive", "--collapse-cycles")]:
            with self.subTest(opts=opts):
                self.exercise(old, new, *opts)

    def test_singletons_and_disjoint_inputs(self):
        for old, new in [(b"a->b->c", b"a->b->c"), (BASE, b"x1->x2\nx1->x3")]:
            raw, _ = self.exercise(old, new)
            self.assertEqual(raw["order_comparison"]["comparable_pairs"], 0)

    def test_seeded_edits(self):
        for seed in range(8):
            rng = random.Random(13500+seed)
            graphs = []
            for extra in ("old", "new"):
                names = rng.sample(list("abcdefghijk"), 9) + [extra]
                lines = [f"node {v}" for v in names]
                lines += [f"{a}->{b}" for a, b in combinations(names, 2) if rng.random() < .24]
                rng.shuffle(lines)
                graphs.append("\n".join(lines).encode())
            with self.subTest(seed=seed):
                self.exercise(*graphs, "--exact-budget", "0", "--direction", "lr")

    def test_incompatible_cycle(self):
        # The baseline sweep orders b before a. The edited SCC fixes a before b.
        self.old.write_bytes(b"u->b\nv->a")
        self.now.write_bytes(b"u->b\nv->a\na->b->a")
        self.assertEqual(rows(self.pair()["panels"][0]["layout"])[1], ["b", "a"])
        for mode in ((), BOTH):
            self.call(*self.args, *mode, ALIGN, status=1)

    def test_usage_and_changes(self):
        self.old.write_bytes(BASE)
        self.now.write_bytes(SHIFT)
        self.saved.write_text("a<b")
        self.call(self.now, ALIGN, status=2)
        for args in [(VIEW, "before"), ("--reuse-order", self.saved), (OUT, "changes")]:
            self.call(*self.args, ALIGN, *args, status=2)
        expected = self.call(*self.args, OUT, "changes")
        for args in [("--stats",), ("--report", self.side)]:
            self.assertEqual(self.call(*self.args, ALIGN, *args, OUT, "changes"), expected)
        self.assertIn("order_reuse", json.loads(self.side.read_bytes()))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
