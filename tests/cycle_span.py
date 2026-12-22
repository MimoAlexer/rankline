"""Check SCC member order and span against independent legal permutations."""

from itertools import permutations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
FLAG, REPORT = "--compact-cycles", ("--output-format", "report")
SVG = "{http://www.w3.org/2000/svg}"
ZERO = ("--passes", "0", "--exact-budget", "0")


def chain(order):
    return {pair for a, b in zip(order, order[1:]) for pair in [(a, b), (b, a)]}


# Reordering the first SCC from abcd to badc changes the fixed inversion
# count across a->x, b->y. The minimum-ID witness still starts at a.
LEFT = chain("badc") | {("a", "a"), ("b", "b")}
LINKS = {("a", "x"), ("b", "y")}
FIXED = LEFT | chain("xy") | LINKS


def source(edges, seed=None):
    lines = [f'{a}->{b} "Back & forth"' if (a, b) == ("d", "a") else f"{a}->{b}"
             for a, b in sorted(edges)]
    lines += lines[:1]
    if seed is not None:
        random.Random(seed).shuffle(lines)
    return "\n".join(lines).encode()


def components(edges):
    ids = sorted({v for edge in edges for v in edge})
    reach = {v: {v} for v in ids}
    for a, b in edges:
        reach[a].add(b)
    for k in ids:
        for row in reach.values():
            if k in row:
                row.update(reach[k])
    groups = {tuple(b for b in ids if b in reach[a] and a in reach[b]) for a in ids}
    return sorted(groups)


def flags(rules):
    return [arg for a, b in rules for arg in ("--before", a, b)]


def first_legal(group, rules):
    left, order = set(group), []
    while left:
        order.append(min(left-{b for a, b in rules if a in left}))
        left.remove(order[-1])
    return tuple(order)


def span(order, edges):
    pos = {v: i for i, v in enumerate(order)}
    return sum(abs(pos[a]-pos[b]) for a, b in edges if a in pos and b in pos)


class CycleSpan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.report, self.aux = (Path(tmp.name)/v for v in ("report.json", "aux"))

    def call(self, edges, *args, status=0, seed=None):
        p = subprocess.run([BINARY, *args], input=source(edges, seed), capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        return p

    def verify(self, edges, doc, rules=()):
        ids = [v["id"] for v in doc["nodes"]]
        self.assertEqual(ids, sorted({v for e in edges for v in e}))
        self.assertEqual([(ids[p[0]], ids[p[-1]]) for p in doc["paths"]], sorted(edges))
        groups = components(edges)
        self.assertEqual(len(doc["components"]), len(groups))
        expected = []
        for i, group in enumerate(groups):
            vertices = doc["components"][i]
            visible = tuple(ids[v] for v in vertices)
            self.assertEqual(tuple(sorted(visible)), group)
            row, = [r for r in doc["layers"] if vertices[0] in r]
            start = row.index(vertices[0])
            self.assertEqual(row[start:start+len(vertices)], vertices)
            if len(group) < 2:
                continue
            axis = int(doc["direction"] in ("lr", "rl"))
            coords = [doc["nodes"][v]["bounds"][axis] for v in vertices]
            self.assertEqual(coords, sorted(set(coords)))
            local = [(a, b) for a, b in rules if a in group and b in group]
            initial = first_legal(group, local)
            self.assertTrue(all(visible.index(a) < visible.index(b) for a, b in local))
            before, after = span(initial, edges), span(visible, edges)
            self.assertLessEqual(after, before)
            if len(group) <= 7:
                legal = [order for order in permutations(group)
                         if all(order.index(a) < order.index(b) for a, b in local)]
                self.assertEqual(initial, legal[0])
                self.assertEqual((after, visible), min((span(order, edges), order) for order in legal))
            expected.append(dict(component=i, before=before, after=after, optimal=len(group) <= 12))
        self.assertEqual(doc["cycle_span"], dict(components=expected,
                         before=sum(c["before"] for c in expected), after=sum(c["after"] for c in expected)))

    def layout(self, edges, *opts, rules=()):
        args = (FLAG, *flags(rules), *opts, *REPORT)
        raw = self.call(edges, *args).stdout
        self.assertEqual(raw, self.call(edges, *args, seed=167).stdout)
        doc = json.loads(raw)
        self.verify(edges, doc, rules)
        return doc

    def test_seeded_legal_orders(self):
        for seed in range(15):
            rng = random.Random(1670+seed)
            names = list("abcdefg"[:3+seed%5])
            rng.shuffle(names)
            edges = set(zip(names, names[1:]+names[:1]))
            edges.update(e for e in product(names, repeat=2) if rng.random() < .24)
            rng.shuffle(names)
            rules = list(zip(names, names[1:]))[:seed % 3]
            with self.subTest(seed=seed):
                self.layout(edges, "--direction", ("tb", "bt", "lr", "rl")[seed%4], rules=rules)
        self.layout({("i", "i"), ("p", "q")})

    def test_fixed_and_precedence_inversions(self):
        for edges, rules, fixed in [(FIXED, (), True), (LEFT | LINKS, [("x", "y")], False)]:
            opts = (*ZERO, "--lower-bound", "--explain-crossings")
            plain = json.loads(self.call(edges, *flags(rules), *opts, *REPORT).stdout)
            self.assertNotIn("cycle_span", plain)
            self.assertEqual(plain["crossings_after"], 0)
            doc = self.layout(edges, *opts, rules=rules)
            self.assertEqual(doc["components"][0], [1, 0, 3, 2])
            self.assertEqual((doc["crossings_after"], doc["search"]["proof"]), (1, "lower_bound"))
            bound = doc["lower_bound"]
            self.assertEqual((bound["total"], bound["fixed_pairs"], bound.get("order_pairs", 0)),
                             (1, int(fixed), int(not fixed)))
            flipped = {(u, "x" if v == "y" else "y") for u, v in LINKS}
            other = self.layout((edges-LINKS) | flipped, *opts, rules=rules)
            self.assertEqual((other["crossings_after"], other["lower_bound"]["total"]), (0, 0))

    def test_saved_order_and_conflicts(self):
        rules = [("d", "a"), ("a", "b")]
        self.aux.write_text("d < missing < a < b\n", encoding="utf-8")
        expected = self.layout(FIXED, "--geometry", rules=rules)
        raw = self.call(FIXED, FLAG, "--reuse-order", self.aux, "--geometry", *REPORT).stdout
        reused = json.loads(raw)
        self.assertEqual(reused.pop("order_reuse")["pairs"], [[0, 1], [3, 0]])
        self.assertEqual(reused, expected)
        self.call(FIXED, FLAG, "--reuse-order", self.aux, "--before", "b", "d", status=1)
        self.call(FIXED, "--before", "d", "a", status=1)
        for more in [(FLAG,), ("--collapse-cycles",)]:
            self.call(FIXED, FLAG, *more, status=2)

    def test_exact_cutoff(self):
        for size in (12, 13):
            names = [f"n{i:02d}" for i in range(size)]
            path = names[1::2]+names[::2]
            edges = chain(path)
            doc = self.layout(edges, *ZERO)
            # Each direction costs at least one unit per link. Only the
            # forward and reversed paths achieve that lower bound.
            if size == 12:
                self.assertEqual(doc["cycle_span"]["after"], 2*(size-1))
                self.assertEqual(doc["components"][0], [names.index(v) for v in min(path, path[::-1])])
            else:
                self.layout(edges, rules=[(names[-1], names[0])])

    def test_svg_geometry_and_checks(self):
        for direction in ("tb", "bt", "lr", "rl"):
            p = self.call(FIXED, FLAG, "--stats", "--direction", direction,
                          "--geometry", "--report", self.report)
            doc = json.loads(self.report.read_bytes())
            self.verify(FIXED, doc)
            self.assertIn("cycle span 12 -> 8", p.stderr.decode())
            root = ET.fromstring(p.stdout)
            boxes = {e.get("data-id"): e.find(SVG+"rect") for e in root.findall(".//{*}g[@class='node']")}
            for node in doc["nodes"]:
                rect = boxes[node["id"]]
                self.assertEqual([int(rect.get(k)) for k in ("x", "y", "width", "height")], node["bounds"])
            curves = {(e.get("data-from"), e.get("data-to")): e.get("d")
                      for e in root.findall(".//{*}path[@class='edge']")}
            self.assertEqual([curves[e] for e in sorted(FIXED)], [e["d"] for e in doc["geometry"]["edges"]])
        args = ("--check", "--report", self.report)
        self.call(FIXED, *args, "--acyclic", status=3)
        original = json.loads(self.report.read_bytes())["checks"]["cycles"]
        self.call(FIXED, FLAG, *args, "--acyclic", status=3)
        cycles = json.loads(self.report.read_bytes())["checks"]["cycles"]
        self.assertEqual(cycles, original)
        self.assertEqual(cycles[0]["witness"][0], 0)
        for limit in (0, 1):
            self.call(FIXED, FLAG, *args, *ZERO, "--lower-bound", "--require-optimal",
                      "--max-crossings", str(limit), status=3 if not limit else 0)
            self.assertIs(json.loads(self.report.read_bytes())["checks"]["passed"], limit == 1)

    def test_packed_and_comparison_layouts(self):
        second = chain("ngmo") | {("m", "m")}
        opts = ("--geometry", "--direction", "auto")
        singles = [self.layout(edges, *opts) for edges in (FIXED, second)]
        sheet = self.call(FIXED | second, FLAG, "--pack", "flow", *opts, *REPORT)
        self.assertEqual([t["layout"] for t in json.loads(sheet.stdout)["tiles"]], singles)
        edited = chain("adbc") | LINKS | chain("xy")
        after = self.layout(edited, *opts)
        self.aux.write_bytes(source(FIXED))
        pair = self.call(edited, FLAG, "--compare", self.aux, "--compare-view", "both", *opts, *REPORT)
        self.assertEqual([p["layout"] for p in json.loads(pair.stdout)["panels"]], [singles[0], after])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
