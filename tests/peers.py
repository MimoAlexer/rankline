"""Check equal-rank constraints independently of SCC grouping and row ordering."""

from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
FLAG, COMPACT = "--same-layer", "--compact-ranks"
REPORT, ORDER = ("--output-format", "report"), ("--output-format", "order")
ZERO = ("--passes", "0")
LOOSE = "ad de gh hi bk kl x y z"
CYCLES = "ab ba aa bc cd de ef fe ff gy yg gj jk m n"
LATE = "au av cu cv ei ej gi gj zb bd df fh x"
JOIN = "ab bc de ef bf xf y"


def source(spec):
    return "\n".join("->".join(t) if len(t) == 2 else "node "+t for t in spec.split()).encode()


def flags(pairs):
    return [arg for a, b in pairs for arg in (FLAG, a, b)]


def crossings(rows, paths):
    pos = {v: (r, i) for r, row in enumerate(rows) for i, v in enumerate(row)}
    bands = [[] for _ in rows]
    for path in paths:
        for a, b in zip(path, path[1:]):
            r, x = pos[a]
            s, y = pos[b]
            if r != s:
                assert s == r+1
                bands[r].append((x, y))
    return sum((a-c)*(b-d) < 0 for band in bands for (a, b), (c, d) in combinations(band, 2))


class Expected:
    def __init__(self, spec, pairs, compact):
        self.ids = sorted(set(spec.replace(" ", "")))
        index = self.ids.index
        edges = sorted({(index(t[0]), index(t[1])) for t in spec.split() if len(t) == 2})
        vertices = range(len(self.ids))
        reach = [{v} for v in vertices]
        for u, v in edges:
            reach[u].add(v)
        for k in vertices:
            for row in reach:
                if k in row:
                    row.update(reach[k])
        scc = [tuple(u for u in vertices if u in reach[v] and v in reach[u]) for v in vertices]
        self.components = list(map(list, sorted(set(scc))))
        # Close equalities over whole SCCs, retaining the original SCC order for layout.
        peers = [set(group) for group in scc]
        for a, b in pairs:
            group = peers[index(a)] | peers[index(b)]
            for v in group:
                peers[v] = group
        self.groups = list(map(list, sorted({tuple(sorted(peers[index(a)])) for a, b in pairs})))
        root = [min(group) for group in peers]
        keys = sorted(set(root))
        arcs = [(root[a], root[b]) for a, b in edges if scc[a] != scc[b]]
        first = dict.fromkeys(keys, 0)
        for _ in keys:
            for a, b in arcs:
                first[b] = max(first[b], first[a]+1)
        assert all(first[a] < first[b] for a, b in arcs)
        depth = max(first.values())

        def cost(ranks):
            return sum(ranks[b]-ranks[a]-1 for a, b in arcs)

        level = first.copy()
        if compact:
            best = cost(first)
            for values in product(*(range(first[k], depth+1) for k in keys)):
                candidate = dict(zip(keys, values))
                if any(candidate[a] >= candidate[b] for a, b in arcs):
                    continue
                score = cost(candidate)
                if score < best:
                    best, level = score, candidate
                elif score == best:
                    level = {k: min(level[k], candidate[k]) for k in keys}
            assert cost(level) == best
        self.initial = [first[root[c[0]]] for c in self.components]
        self.moved = sum(first[root[c[0]]] != level[root[c[0]]] for c in self.components)
        self.routing = cost(first), cost(level)
        rank = [level[r] for r in root]
        self.rows = [[] for _ in range(depth+1)]
        for group in self.components:
            self.rows[rank[group[0]]].extend(group)
        self.paths, self.kinds = [], []
        dummy = len(self.ids)
        for a, b in edges:
            path = [a]
            for r in range(rank[a]+1, rank[b]):
                self.rows[r].append(dummy)
                path.append(dummy)
                dummy += 1
            self.paths.append(path+[b])
            self.kinds.append("loop" if a == b else "feedback" if scc[a] == scc[b] else "forward")


class Peers(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr.strip())
            return p.stderr.decode()
        return p.stdout

    def verify(self, spec, rules, *opts):
        pairs = rules.split()
        expected = Expected(spec, pairs, COMPACT in opts)
        data = source(spec)
        args = (*opts, "--geometry", *REPORT)
        raw = self.call(data, *flags(pairs), *args)
        lines = data.splitlines()
        random.Random(146).shuffle(lines)
        extra = [p[::-1] for p in reversed(pairs)] + pairs[:1]
        self.assertEqual(self.call(b"\n".join(lines), *args, *flags(extra)), raw)
        doc = json.loads(raw)
        self.assertEqual([n["id"] for n in doc["nodes"]], expected.ids)
        self.assertEqual(doc["layer_groups"], expected.groups)
        self.assertEqual(doc["components"], expected.components)
        self.assertEqual(doc["paths"], expected.paths)
        self.assertEqual([e["kind"] for e in doc["geometry"]["edges"]], expected.kinds)
        self.assertEqual(list(map(sorted, doc["layers"])), list(map(sorted, expected.rows)))
        self.assertEqual(doc["crossings_before"], crossings(expected.rows, expected.paths))
        self.assertEqual(doc["crossings_after"], crossings(doc["layers"], expected.paths))
        if "--passes" in opts and opts[opts.index("--passes")+1] == "0":
            self.assertEqual(doc["layers"], expected.rows)
        axis = 0 if doc["direction"] in ("lr", "rl") else 1
        boxes = [v["bounds"] for v in doc["nodes"]]
        for group in expected.groups:
            self.assertEqual(len({2*boxes[i][axis]+boxes[i][axis+2] for i in group}), 1)
        if COMPACT in opts:
            meta = doc["compaction"]
            self.assertEqual(meta["initial_ranks"], expected.initial)
            self.assertEqual(meta["moved_components"], expected.moved)
            self.assertEqual((meta["routing_before"], meta["routing_after"]), expected.routing)
        return doc

    def test_scc_closure_and_transitive_pairs(self):
        doc = self.verify(CYCLES, "fy gm ba", *ZERO)
        other = self.verify(CYCLES, "me fg my ab ef", *ZERO)
        self.assertEqual(doc, other)
        self.assertEqual(len(doc["layers"]), 6)
        self.verify(CYCLES, "ab", "--direction", "rl")
        self.verify("a b c d", "ac cb", *ZERO)
        self.assertNotIn("layer_groups", json.loads(self.call(source(CYCLES), *REPORT)))

    def test_late_disconnected_parts(self):
        # The two K2,2 components now start at ranks 1 and 3. Each costs 32
        # exact units locally and must retain one crossing, regardless of order.
        rules = "ab bc ef fg fx"
        zero = self.verify(LATE, rules, *ZERO)
        self.assertEqual(zero["crossings_after"], 6)
        doc = self.verify(LATE, rules, "--exact-budget", "64", "--sift", "3")
        self.assertEqual(doc["crossings_after"], 2)
        self.assertTrue(doc["optimal"])

    def test_compaction_at_new_depth(self):
        for spec in (JOIN, JOIN+" ax", JOIN+" ax yf xz zx zf"):
            plain = self.verify(spec, "cd xy", *ZERO)
            compact = self.verify(spec, "cd xy", COMPACT, *ZERO)
            self.assertEqual(len(plain["layers"]), 5)
            self.assertEqual(plain["layer_groups"], compact["layer_groups"])
        args = (*flags(["cd", "xy"]), "--before", "x", "e", *REPORT)
        self.call(source(JOIN), *args, status=1)
        self.call(source(JOIN), *args, COMPACT)

    def test_seeded_merged_dags(self):
        for seed in range(8):
            rng = random.Random(1460 + seed)
            ids = rng.sample(list("abcdefgh"), 8)
            edges = [ids[i]+ids[j] for i, j in combinations(range(8), 2)
                     if i//2 < j//2 and rng.random() < .35]
            spec = " ".join(ids + edges + [ids[0]+"z", "z"+ids[0]])
            rules = " ".join(ids[i]+ids[i+1] for i in (0, 4, 6))
            with self.subTest(seed=seed):
                self.verify(spec, rules, COMPACT, "--sift", "2", "--exact-budget", "0")

    def test_separate_ordering_and_saved_rules(self):
        data = source(LOOSE)
        args = (*flags(["dh", "hx"]), *ZERO)
        plain = self.verify(LOOSE, "dh hx", *ZERO)
        ids = [node["id"] for node in plain["nodes"]]
        before = [arg for a, b in ["xk", "kh", "hd"] for arg in ("--before", a, b)]
        doc = json.loads(self.call(data, *args, *before, *REPORT))
        self.assertEqual([ids[v] for v in doc["layers"][1]], list("xkhd"))
        self.assertEqual(doc["initial_layers"], doc["layers"])
        self.call(data, *args, "--before", "a", "x", *REPORT, status=1)
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "saved.order"
            saved.write_bytes(self.call(data, *ZERO, *ORDER))
            self.call(data, *args, "--order-file", saved, *REPORT, status=1)
            reuse = json.loads(self.call(data, *args, "--reuse-order", saved, *REPORT))
            expected = sorted([ids.index(a), ids.index(b)] for a, b in "ab bg gy yz dh hk ei il".split())
            self.assertEqual(reuse["order_reuse"]["pairs"], expected)
            saved.write_bytes(self.call(data, *args, *before, *ORDER))
            strict = json.loads(self.call(data, *args, "--order-file", saved, *REPORT))
            self.assertEqual(strict["layers"], doc["layers"])

    def test_pair_and_graph_export(self):
        old, new = source(LOOSE), source(LOOSE+" mx")
        args = (*flags(["dh", "hx"]), "--direction", "lr", "--geometry")
        with tempfile.TemporaryDirectory() as tmp:
            base, out = Path(tmp)/"base.rank", Path(tmp)/"layout.json"
            base.write_bytes(old)
            pair = json.loads(self.call(new, "--compare", base, "--compare-view", "both",
                                        *args, *REPORT))
            singles = [json.loads(self.call(data, *args, *REPORT)) for data in (old, new)]
            self.assertEqual([p["layout"] for p in pair["panels"]], singles)
            for fmt in ("json", "dot", "csv"):
                output = ("--output-format", fmt)
                self.call(new, *flags(["dh"]), *output, status=2)
                result = self.call(new, *args, *output, "--report", out)
                self.assertEqual(result, self.call(new, "--direction", "lr", *output))
                self.assertEqual(json.loads(out.read_bytes()), singles[1])

    def test_invalid_groups_and_witnesses(self):
        for graph, pairs, names in [
            (b"Alpha->Beta", ["Alpha", "Beta"], ["Alpha", "Beta"]),
            (b"Origin->Bridge->Terminal", ["Origin", "Terminal"], ["Origin", "Bridge", "Terminal"]),
            (b"Left->Right\nUp->Down", ["Left", "Down", FLAG, "Right", "Up"],
             ["Left", "Right", "Up", "Down"]),
        ]:
            error = self.call(graph, FLAG, *pairs, *REPORT, status=1)
            for token in [FLAG, *names]:
                self.assertIn(token, error)
        for options in [(FLAG, "a", "a"), (FLAG, "a", "unknown"),
                        ("--collapse-cycles", FLAG, "b", "m"), ("--focus", "a", FLAG, "a", "m")]:
            self.call(source(CYCLES), *options, *REPORT, status=1)
        for opts in [(FLAG,), (FLAG, "a")]:
            self.call(source(LOOSE), *opts, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
