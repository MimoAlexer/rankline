"""Check corridor tables and canonical via walks against explicit path alternatives."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT, WEIGHT, EXPLAIN = "--output-format", "--weighted", "--explain-corridor"
NODE, EDGE = "--via-node", "--via-edge"
START, HUB, END, IDLE = 's <&Ω>', r'hub \ Δ', 't "finish"', 'idle → 1'
ARCS = {
    (START, "z"): "5", ("z", "a"): "03", ("a", HUB): None,
    (START, "b"): "1", ("b", "y"): "1", ("y", HUB): "7",
    (HUB, "d"): None, ("d", "x"): "3", ("x", END): "5",
    (HUB, "v"): "07", ("v", "j"): "1", ("j", END): "1",
    (HUB, HUB): "4", (END, START): "3", (START, END): "99",
    (START, "out"): "2", ("in", END): "6"
}


def encode(edges):
    def quote(text):
        return json.dumps(text, ensure_ascii=False)

    lines = [f'node {quote(IDLE)} "Isolated <stop> & Ω"']
    for (a, b), label in reversed(sorted(edges.items())):
        lines.append(f"{quote(a)} -> {quote(b)}" + (" "+quote(label) if label else ""))
    return "\n".join(lines).encode()


def best_path(costs, start, target, reverse=False):
    """Prefix ties use last neighbor first, suffix ties use first neighbor first."""
    pending, choices = [((start,), 0)], []
    while pending:
        path, cost = pending.pop()
        if path[-1] == target:
            choices.append((cost, path[::-1] if reverse else path, path))
            continue
        for (u, v), toll in costs.items():
            if u == path[-1] and v not in path:
                pending.append((path+(v,), cost+toll))
    return min(choices)[2] if choices else None


def oracle(edges, a, b, via, weighted, detour):
    costs = {e: int(value or 1) if weighted else 1 for e, value in edges.items()}
    left = best_path(costs, a, via[0], reverse=True)
    right = best_path(costs, via[-1], b)
    if not left or not right:
        return dict(walk=None, cost=None, extra=None, selected=False)

    def price(path):
        return sum(costs[e] for e in zip(path, path[1:]))

    # Prefix and suffix may revisit the same node. Keep both ends of a loop.
    walk = left + via[1:] + right[1:]
    cost = price(walk)
    extra = cost - price(best_path(costs, a, b))
    return dict(walk=list(walk), cost=cost, extra=extra, selected=detour is None or extra <= detour)


def query(a, b, via, n, *opts):
    args = ("--corridor", a, b, *opts)
    if via:
        args += (NODE if len(via) == 1 else EDGE, *via)
    return args if n is None else (*args, "--detour", str(n))


def table(doc):
    keys = ("selection", "corridor_analysis", "corridor_witness")
    return dict(schema=1, **{key: doc[key] for key in keys if key in doc})


class Witness(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:600]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
            return
        return json.loads(p.stdout)

    def verify(self, edges, a, b, via, n, *opts):
        data = encode(edges)
        args = query(a, b, via, n, *opts)
        expected = oracle(edges, a, b, via, WEIGHT in opts, n)
        walk = self.call(data, *args, OUT, "walk")
        self.assertEqual(walk, expected)
        self.assertIs(type(walk["selected"]), bool)
        report = self.call(data, *args, OUT, "report")
        self.assertEqual(report["corridor_witness"], expected)
        facts = report["corridor_analysis"]
        ids = [v["id"] for v in facts["nodes"]]
        if len(via) == 1:
            item = facts["nodes"][ids.index(via[0])]
        else:
            item = next(e for e in facts["edges"] if (ids[e["from"]], ids[e["to"]]) == via)
        for key in ("selected", "extra"):
            self.assertEqual(item[key], expected[key])
        self.assertEqual(self.call(data, *args, OUT, "corridor"), table(report))
        return report

    def test_table_without_via(self):
        data = encode(ARCS)
        for opts in [(), (WEIGHT,), ("--highlight", "--collapse-cycles")]:
            args = query(START, END, (), 0, *opts)
            report = self.call(data, *args, EXPLAIN, OUT, "report")
            self.assertNotIn("corridor_witness", report)
            for direction in ("auto", "bt"):
                doc = self.call(data, *args, "--direction", direction, OUT, "corridor")
                self.assertEqual(doc, table(report))

    def test_direct_exports_avoid_layout_limit(self):
        # This full corridor needs 1+...+550 = 151525 routing vertices.
        edges = {(f"v{i}", f"v{i+1}"): None for i in range(551)}
        edges.update({("v0", f"v{i}"): None for i in range(2, 552)})
        data = encode(edges)
        args = query("v0", "v551", ("v550",), None, "--direction", "auto")
        self.call(data, *args, OUT, "report", status=1)
        walk = self.call(data, *args, OUT, "walk")
        self.assertEqual(walk, dict(walk=["v0", "v550", "v551"], cost=2, extra=1, selected=True))
        doc = self.call(data, *args, OUT, "corridor")
        self.assertEqual(doc["corridor_witness"], walk)
        self.assertEqual(len(doc["corridor_analysis"]["edges"]), len(edges))

    def test_special_ids_ties_and_unreachable(self):
        for opts in [(), (WEIGHT,)]:
            for via in [(HUB,), (HUB, HUB), (END, START), (START, END),
                        (START,), (END,), (IDLE,), (START, "out"), ("in", END)]:
                with self.subTest(via=via, options=opts):
                    report = self.verify(ARCS, START, END, via, 0, *opts)
                    if via == (HUB,):
                        self.assertEqual(report["corridor_witness"]["walk"],
                                         [START, "z", "a", HUB, "d", "x", END])
        self.verify({("s", "t"): 'Gate "1" & Ω'}, "s", "t", ("s", "t"), None)
        for n in (3, 4, None):
            self.verify(ARCS, START, END, (HUB, HUB), n, WEIGHT, "--highlight", "--collapse-cycles")

    def test_equal_endpoints_and_repeated_vertices(self):
        self.verify(ARCS, IDLE, IDLE, (IDLE,), 0)
        self.verify(ARCS, HUB, HUB, (HUB,), None, WEIGHT)
        self.verify(ARCS, HUB, HUB, (HUB, HUB), 0, WEIGHT)
        self.verify(ARCS, HUB, HUB, (END, START), None)
        edges = {tuple(e): "1000000000" for e in ("sa", "ab", "bc", "cd", "dt", "ts")}
        doc = self.verify(edges, "s", "t", ("t", "s"), 2**64-1, WEIGHT)
        self.assertEqual(doc["corridor_witness"]["cost"], 11000000000)

    def test_seeded_paths(self):
        for seed in range(6):
            rng = random.Random(1620+seed)
            names = rng.sample(list("abcdefgh"), 7)
            a, b, c = names[:3]
            edges = {e: rng.choice(["1", "3", "05", None]) for e in product(names, repeat=2)
                     if rng.random() < .26}
            edges.update({(a, b): "2", (b, c): None, (c, a): "4"})
            via = rng.choice(sorted(edges)) if seed % 2 else (names[3],)
            self.verify(edges, a, c, via, seed, WEIGHT)

    def test_comparison_views(self):
        edited = {**ARCS, (HUB, HUB): "1", (START, "z"): "9"}
        with tempfile.TemporaryDirectory() as folder:
            base, side = Path(folder)/"base.rank", Path(folder)/"pair.json"
            base.write_bytes(encode(ARCS))
            data = encode(edited)
            before = self.verify(ARCS, START, END, (HUB, HUB), 2, WEIGHT)
            after = self.verify(edited, START, END, (HUB, HUB), 2, WEIGHT)
            args = query(START, END, (HUB, HUB), 2, WEIGHT, "--compare", base)
            pair = self.call(data, *args, "--compare-view", "both", OUT, "report")
            self.assertEqual([p["layout"] for p in pair["panels"]], [before, after])
            self.call(data, *args, "--compare-view", "both", "--check", "--report", side)
            for panel, plain in zip(json.loads(side.read_bytes())["panels"], (before, after)):
                self.assertEqual(table(panel["layout"]), table(plain))
            for fmt in ("walk", "corridor"):
                self.call(data, *args, "--compare-view", "both", OUT, fmt, status=2)
            missing = query(START, END, ("new",), None, "--compare", base, "--compare-view", "both")
            self.call(encode({**edited, (START, "new"): None}), *missing, OUT, "report", status=1)
            del edited[HUB, HUB]
            self.call(encode(edited), *args, "--compare-view", "both", OUT, "report", status=1)

    def test_reduction_and_side_reports(self):
        edges = {("s", "a"): "5", ("a", "t"): "5", ("s", "t"): "2"}
        args = query("s", "t", ("s", "t"), None, WEIGHT, "--reduce-transitive")
        data = encode(edges)
        doc = self.verify(edges, "s", "t", ("s", "t"), None, WEIGHT, "--reduce-transitive")
        self.call(data, *args, "--highlight", OUT, "walk", status=1)
        with tempfile.TemporaryDirectory() as folder:
            side = Path(folder)/"side.json"
            for fmt in ("walk", "corridor", "json"):
                self.call(data, *args, OUT, fmt, "--report", side)
                self.assertEqual(json.loads(side.read_bytes()), doc)

    def test_invalid_requests(self):
        data = encode(ARCS)
        q = query(START, END, (), 0)
        for args in [(OUT, "corridor"), (*q, OUT, "walk"), (NODE, HUB, OUT, "report"),
                     (*q, NODE, HUB), (*q, EDGE, HUB, HUB, OUT, "json"),
                     (*q, NODE, HUB, NODE, HUB, OUT, "walk"),
                     (*q, EDGE, HUB, HUB, EDGE, HUB, HUB, OUT, "corridor"),
                     (*q, EDGE, HUB, HUB, NODE, HUB, OUT, "report"),
                     (*q, OUT, "report", NODE), (*q, OUT, "walk", EDGE, HUB)]:
            self.call(data, *args, status=2)
        for via in [(NODE, "unknown"), (EDGE, HUB, "unknown"), (EDGE, "a", "z")]:
            self.call(data, *q, *via, OUT, "walk", status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
