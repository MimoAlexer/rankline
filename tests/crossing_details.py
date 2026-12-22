"""Independent segment-pair checks for Rankline's --explain-crossings."""

from itertools import combinations
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
FLAG = "--explain-crossings"
OUT = "--output-format"
SVG = "{http://www.w3.org/2000/svg}"
# At zero passes b->y and z->c cross on BOTH outer boundaries. SCC [a,z]
# puts z before b, while the global routing IDs for b->y come first.
TWICE = b'''title "Double crossing"
a -> z "review" -> a "retry"
z -> z
a -> m -> n -> c
b -> m
n -> y
b -> y "bypass"
z -> c "shortcut"
'''
MIXED = b'''a->h->a
b->b
c->f->c
a->c
h->f
a->d
b->c
b->d
c->e
f->g
d->e
d->g
e->i
e->j
g->i
g->j
a->e
b->i
h->g
a->j
'''


def canonical(doc):
    # Restore the initial order from membership, independently of optimization.
    # The key of an SCC is its least ID. Routing IDs follow all real IDs.
    root = {v: group[0] for group in doc["components"] for v in group}
    return [sorted(row, key=lambda v: (root.get(v, v), v)) for row in doc["layers"]]


def enumerate_pairs(layers, paths):
    pos = {v: (r, i) for r, row in enumerate(layers) for i, v in enumerate(row)}
    segments = [[] for _ in layers[1:]]
    for edge, path in enumerate(paths):
        for u, v in zip(path, path[1:]):
            rank, x = pos[u]
            next_rank, y = pos[v]
            if rank != next_rank:
                segments[rank].append((edge, x, y))
    counts = [0] * len(paths)
    boundaries = []
    for band in segments:
        pairs = set()
        for (a, x, y), (b, u, v) in combinations(band, 2):
            if (x-u) * (y-v) < 0:
                pairs.add((a, b))
                counts[a] += 1
                counts[b] += 1
        boundaries.append(pairs)
    return boundaries, counts


def geometry(root):
    """Exclude marker definitions and paint, retain every visible coordinate."""
    keys = ("x", "y", "width", "height", "viewBox", "rx", "d", "transform",
            "data-id", "data-from", "data-to")
    return [(el.tag, tuple(el.get(k) for k in keys), el.text if el.tag == SVG+"text" else None)
            for el in root.iter() if el.tag in (SVG+"svg", SVG+"text", SVG+"rect", SVG+"g")
            or el.get("class") == "edge"]


def strokes(root, inherited=1):
    width = float(root.get("stroke-width", inherited))
    if root.get("class") == "edge":
        yield (root.get("data-from"), root.get("data-to")), (root, width)
    for child in root:
        yield from strokes(child, width)


class CrossingDetails(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status:
            self.assertTrue(p.stderr.strip())
            self.assertEqual(p.stdout, b"")
        return p.stdout

    def sidecar(self, data, *flags, status=0):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report.json"
            raw = self.call(data, *flags, "--report", report, status=status)
            return raw, json.loads(report.read_bytes())

    def verify(self, doc):
        info = doc["crossing_details"]
        initial, before = enumerate_pairs(canonical(doc), doc["paths"])
        final, after = enumerate_pairs(doc["layers"], doc["paths"])
        self.assertEqual(info["edges"], [{"before": b, "after": a} for b, a in zip(before, after)])
        self.assertEqual(len(info["boundaries"]), len(final))
        for row, old, new in zip(info["boundaries"], initial, final):
            self.assertEqual((row["before"], row["after"]), (len(old), len(new)))
            pair = row["example"]
            if new:
                self.assertIsInstance(pair, list)
                self.assertTrue(all(type(i) is int for i in pair))
                self.assertIn(tuple(sorted(pair)), new)
            else:
                self.assertIsNone(pair)
        self.assertEqual(sum(before), 2 * doc["crossings_before"])
        self.assertEqual(sum(after), 2 * doc["crossings_after"])
        return after

    def test_repeated_pair_and_zero_passes(self):
        args = (FLAG, "--passes", "0", OUT, "report")
        raw = self.call(TWICE, *args)
        doc = json.loads(raw)
        self.verify(doc)
        self.assertEqual(canonical(doc), doc["layers"])
        boundaries, _ = enumerate_pairs(doc["layers"], doc["paths"])
        self.assertEqual(list(map(len, boundaries)), [2, 0, 2])
        self.assertEqual(len(boundaries[0] & boundaries[2]), 1)
        shuffled = TWICE.splitlines()
        random.Random(320).shuffle(shuffled)
        self.assertEqual(self.call(b"\n".join(shuffled), *args), raw)

    def test_svg_and_layout(self):
        for flags in [("--passes", "0"), ("--passes", "0", "--theme", "mono", "--direction", "rl"),
                      ("--theme", "dark", "--transparent"), ("--collapse-cycles", "--reduce-transitive")]:
            with self.subTest(flags=flags):
                data = TWICE if "--passes" in flags else MIXED
                plain, original = self.sidecar(data, *flags)
                marked, report = self.sidecar(data, FLAG, *flags)
                self.assertNotIn("crossing_details", original)
                counts = self.verify(report)
                self.assertGreater(sum(counts), 0)
                del report["crossing_details"]
                self.assertEqual(report, original)
                old, new = ET.fromstring(plain), ET.fromstring(marked)
                self.assertEqual(geometry(old), geometry(new))
                self.assertIn("crossing", {m.get("id") for m in new.iter(SVG+"marker")})
                baseline, edges = dict(strokes(old)), dict(strokes(new))
                self.assertEqual(set(baseline), set(edges))
                self.assertEqual(len(edges), len(counts))
                ids = [n["id"] for n in report["nodes"]]
                patterns = {True: set(), False: set()}
                for path, count in zip(report["paths"], counts):
                    key = ids[path[0]], ids[path[-1]]
                    previous, normal_width = baseline[key]
                    edge, width = edges[key]
                    self.assertNotIn("data-crossings", previous.attrib)
                    self.assertEqual(edge.get("data-crossings"), str(count))
                    self.assertEqual(edge.get("marker-end") == "url(#crossing)", count > 0)
                    if count:
                        self.assertGreater(width, normal_width)
                    patterns[bool(count)].add(edge.get("stroke-dasharray", "none"))
                if "mono" in flags:
                    self.assertNotIn("none", patterns[True])
                    self.assertTrue(patterns[True].isdisjoint(patterns[False]))

    def test_seeded_and_empty_boundaries(self):
        cases = [b"node lone", b"u -> v -> u", b"a -> b -> c", b"a -> y\nb -> x"]
        for seed in range(24):
            rng = random.Random(729 + seed)
            order = list(range(rng.randrange(7, 15)))
            rng.shuffle(order)
            lines = [f"node n{x}" for x in order]
            for a, b in combinations(order, 2):
                if rng.random() < .42:
                    lines.append(f"n{a} -> n{b}")
                if seed % 2 and rng.random() < .06:
                    lines.append(f"n{b} -> n{a}")
            cases.append("\n".join(lines).encode())
        for i, data in enumerate(cases):
            with self.subTest(case=i):
                raw = self.call(data, FLAG, OUT, "report")
                self.verify(json.loads(raw))
                self.assertEqual(raw, self.call(b"\n".join(reversed(data.splitlines())), FLAG, OUT, "report"))

    def test_output_modes(self):
        plain = json.loads(self.call(MIXED, FLAG, OUT, "report"))
        self.verify(plain)
        for fmt in ("dot", "json"):
            graph, report = self.sidecar(MIXED, OUT, fmt, FLAG)
            self.assertEqual(report, plain)
            self.assertEqual(graph, self.call(MIXED, OUT, fmt))
        for flags, status in [((), 0), (("--max-crossings", "0"), 3)]:
            raw, report = self.sidecar(MIXED, "--check", *flags, FLAG, status=status)
            self.assertEqual(raw, b"")
            self.assertEqual(report["crossing_details"], plain["crossing_details"])
        for bad in [(FLAG, FLAG), ("--check", FLAG), (FLAG, OUT, "dot"), (OUT, "json", FLAG)]:
            self.call(MIXED, *bad, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
