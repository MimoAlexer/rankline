"""Read actual SVG arrow contacts and check the spacing on each node side."""

from collections import defaultdict
from itertools import product
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
GAP = "--port-gap"


def fan():
    # Exercise the path without any edge labels. The hub's loop shares one
    # side with a large fan, while isolated has only its two loop contacts.
    arcs = {(f"p{i}", "hub"): None for i in range(65)}
    arcs.update({("hub", f"q{i}"): None for i in range(68)})
    arcs.update({(f"p{i}", f"q{64-i}"): None for i in range(0, 65, 4)})
    arcs["hub", "hub"] = None
    arcs["isolated", "isolated"] = None
    return arcs


def cycles():
    members = [f"c{i}" for i in range(7)]
    arcs = {(a, b): "retry <Δ>\n& repeat" if i % 3 == 0 else None
            for i, (a, b) in enumerate(product(members, repeat=2))}
    for i, node in enumerate(members):
        for j in range(5):
            arcs[f"in{j}", node] = "send" if j == i else None
        for j in range(4):
            arcs[node, f"out{j}"] = "OK" if j == i else None
    arcs["in0", "out3"] = "route around the cycle"
    arcs["c3", "c3"] = "multi-line feedback " * 5
    return arcs


def coordinates(data, project):
    """Read absolute endpoints including the terminal H or V command."""
    points = []
    for cmd, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", data):
        values = list(map(float, args.replace(",", " ").split()))
        if cmd == "H":
            x = values[-1]
        elif cmd == "V":
            y = values[-1]
        elif cmd in ("M", "L", "Q", "C"):
            x, y = values[-2:]
        else:
            raise AssertionError(f"Unexpected path command {cmd}")
        points.append(project(x, y))
    return points


class Ports(unittest.TestCase):
    def draw(self, lines, direction, gap=None):
        opts = [] if gap is None else [GAP, str(gap)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "diagram.json"
            command = [BINARY, "--direction", direction, "--report", path, "--explain-crossings"]
            svg = subprocess.check_output(command + opts, input="\n".join(lines).encode(), timeout=10)
            return svg, path.read_bytes()

    def inspect(self, raw, doc, expected, direction, gap):
        svg = ET.fromstring(raw)
        self.assertEqual(doc["direction"], direction)
        self.assertFalse(any("transform" in el.attrib for el in svg.iter()))
        # Project each side onto its transverse coordinate. Depth increases
        # downstream in this frame even on reflected canvases.
        sign = -1 if direction in ("bt", "rl") else 1

        def project(x, y):
            return (x, sign*y) if direction in ("tb", "bt") else (y, sign*x)

        records = {n["id"]: n["bounds"] for n in doc["nodes"]}
        boxes = {}
        for group in svg.iter(SVG + "g"):
            if group.get("class") != "node":
                continue
            key = group.attrib["data-id"]
            rect = group.find(SVG + "rect")
            x, y, w, h = [int(rect.get(k)) for k in ("x", "y", "width", "height")]
            self.assertEqual(records[key], [x, y, w, h])
            (a, u), (b, v) = project(x, y), project(x+w, y+h)
            boxes[key] = a, b, min(u, v), max(u, v)
        self.assertEqual(set(boxes), set(records))
        ids = [n["id"] for n in doc["nodes"]]
        rank = {ids[v]: i for i, row in enumerate(doc["layers"]) for v in row if v < len(ids)}
        paths = [p for p in svg.iter(SVG + "path") if p.get("class") == "edge"]
        keys = [(p.attrib["data-from"], p.attrib["data-to"]) for p in paths]
        self.assertCountEqual(keys, expected)
        self.assertEqual([(ids[p[0]], ids[p[-1]]) for p in doc["paths"]], sorted(expected))
        self.assertEqual([t and t["text"] for t in doc["edge_labels"]],
                         [expected[k] for k in sorted(expected)])
        contacts = defaultdict(list)
        external = defaultdict(list)
        loops = {}
        for edge, (a, b) in zip(paths, keys):
            points = coordinates(edge.attrib["d"], project)
            sides = []
            for node, point, stem, offset in ((a, points[0], points[1], 0),
                                               (b, points[-1], points[-2], 2)):
                lo, hi, front, back = boxes[node]
                x, depth = point
                self.assertIn(depth, (front-offset, back+offset), (a, b, node, point))
                side = -1 if depth == front-offset else 1
                self.assertEqual(stem[0], x, (a, b, node, "angled contact"))
                self.assertGreater(side * (stem[1]-depth), 0, (a, b, node, "inward stem"))
                self.assertGreaterEqual(min(x-lo, hi-x), 8, (a, b, node, "corner"))
                contacts[node, side].append(x)
                sides.append(side)
            if rank[a] != rank[b]:
                self.assertLess(rank[a], rank[b])
                self.assertEqual(sides, [1, -1], (a, b))
                external[a, sides[0]].append(points[0][0])
                external[b, sides[1]].append(points[-1][0])
            else:
                self.assertEqual(sides[0], sides[1], (a, b))
                if a == b:
                    loops[a, sides[0]] = sorted((points[0][0], points[-1][0]))

        # A loop may share a side with interlayer edges, but its entire span
        # must lie to one side of their stems, including for reflected layouts.
        shared = loops.keys() & external.keys()
        self.assertTrue(shared, "fixture needs a loop and external edges on the same side")
        for key in shared:
            lo, hi = loops[key]
            ports = external[key]
            self.assertTrue(hi < min(ports) or lo > max(ports), (key, lo, hi, ports))

        # Project the tips back onto their shared side. On a straight side,
        # checking adjacent sorted coordinates suffices for every pair.
        self.assertEqual(sum(map(len, contacts.values())), 2 * len(expected))
        for key, values in contacts.items():
            values.sort()
            for a, b in zip(values, values[1:]):
                self.assertGreaterEqual(b-a, gap, (key, a, b, gap))
        return contacts

    def test_contact_spacing(self):
        for edges in (fan(), cycles()):
            lines = [f"{a} -> {b}" + (" " + json.dumps(t, ensure_ascii=False) if t else "")
                     for (a, b), t in sorted(edges.items())]
            reference = None
            for direction in ("tb", "bt", "lr", "rl"):
                default = None
                for gap in (None, 10, 11, 12, 17, 47, 48):
                    with self.subTest(edges=len(edges), direction=direction, gap=gap):
                        raw, report = self.draw(lines, direction, gap)
                        doc = json.loads(report)
                        measured = self.inspect(raw, doc, edges, direction, gap or 12)
                        invariant = [doc[k] for k in ("layers", "components", "paths",
                                    "crossings_before", "crossings_after", "crossing_details", "optimal")]
                        if reference is None:
                            reference = invariant
                        self.assertEqual(invariant, reference)
                        if gap is None:
                            default = (raw, measured)
                        elif gap == 12:
                            self.assertEqual((raw, measured), default)
                        elif gap == 17:
                            shuffled = lines.copy()
                            random.Random(92).shuffle(shuffled)
                            self.assertEqual(self.draw(shuffled, direction, gap), (raw, report))

    def test_invalid_gap(self):
        bad = [(GAP,), (GAP, "12", GAP, "17")]
        bad.extend((GAP, value) for value in ("", "-1", "0", "9", "49", "1.5", "12x", "9"*50))
        for args in bad:
            with self.subTest(args=args):
                p = subprocess.run([BINARY, *args], input=b"a -> b", capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 2)
                self.assertTrue(p.stderr.strip())
                self.assertEqual(p.stdout, b"")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
