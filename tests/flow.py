"""Enumerate every contiguous row partition to verify flow sheets."""

from fractions import Fraction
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
FLOW = ("--pack", "flow")
REPORT = ("--output-format", "report")
SVG = "{http://www.w3.org/2000/svg}"
TITLE = "Groups & handoffs <Ω>"
PARTS = [
    "node alone",
    'b->x "Retry later"\nx->b "Return"\nb->b "Hold"\nb->c',
    'd->r\nd->s\ne->r\ne->s "Hand off"',
    'f->g->h->i->j->k->l->m\nf->m "Urgent"',
    'node n "'+"M"*121+'"\nn->o "Review the entire order before sending"',
    'node "受付 1" "受付と会計の案内"',
]
DATA = (f'title "{TITLE}"\n'+"\n".join(reversed(PARTS))).encode()


def partitions(n):
    for breaks in range(n):
        for cuts in combinations(range(1, n), breaks):
            yield tuple(b-a for a, b in zip((0,)+cuts, cuts+(n,)))


def arrange(sizes, lengths, header, minimum):
    rows, i = [], 0
    for count in lengths:
        row = sizes[i:i+count]
        width = sum(w for w, h in row)+24*(count-1)
        rows.append((row, width, max(h for w, h in row)))
        i += count
    w = max(minimum, max(width for row, width, height in rows)+48)
    y, offsets = header+24, []
    for row, width, height in rows:
        x = (w-width)//2
        for a, b in row:
            offsets.append([x, y+(height-b)//2])
            x += a+24
        y += height+24
    return w, y, offsets


def plan(doc, fit=None):
    pack = doc["packing"]
    canvases = [t["layout"]["canvas"] for t in doc["tiles"]]
    sizes = [(c["width"], c["height"]) for c in canvases]
    tw, th = fit or (4, 3)
    choices = []
    for lengths in partitions(len(sizes)):
        w, h, offsets = arrange(sizes, lengths, pack["header"], pack["minimum_width"])
        score = max(w*th, h*tw), h, tuple(-v for v in reversed(lengths))
        choices.append((score, list(lengths), w, h, offsets))
    return min(choices)


def manual(width):
    return () if width is None else ("--wrap", str(width))


def viewport(fit):
    return ("--fit", f"{fit[0]}x{fit[1]}") if fit else ()


class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.side = Path(folder.name)/"sheet.json"

    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        return p

    def report(self, data, *args):
        return json.loads(self.call(data, *args, *REPORT).stdout)

    def placement(self, doc, fit=None, reference=None):
        _, lengths, w, h, offsets = plan(reference or doc, fit)
        info = doc["packing"]
        self.assertIs(info["automatic"], True)
        self.assertEqual(info["gap"], 24)
        self.assertEqual(info["row_lengths"], lengths)
        self.assertEqual((info["rows"], info["columns"]), (len(lengths), max(lengths)))
        self.assertEqual(doc["canvas"], dict(width=w, height=h))
        self.assertEqual([tile["offset"] for tile in doc["tiles"]], offsets)
        if fit:
            scale = min(Fraction(fit[0], w), Fraction(fit[1], h))
            self.assertEqual(doc["viewport"], dict(width=fit[0], height=fit[1],
                             scale=[scale.numerator, scale.denominator]))
        else:
            self.assertNotIn("viewport", doc)
        if reference:
            self.assertEqual([tile["layout"] for tile in doc["tiles"]],
                             [tile["layout"] for tile in reference["tiles"]])

    def render(self, data, fit, *opts):
        args = (*FLOW, *opts, *viewport(fit), "--geometry")
        p = self.call(data, *args, "--stats", "--report", self.side)
        doc = json.loads(self.side.read_bytes())
        rows = doc["packing"]["rows"]
        label = "row" if rows == 1 else "rows"
        self.assertRegex(p.stderr.decode(), rf"\bflow {rows} {label}\b")
        root = ET.fromstring(p.stdout)
        ids = [e.get("id") for e in root.iter() if "id" in e.attrib]
        self.assertEqual(len(ids), len(set(ids)))
        groups = root.findall(".//{*}g[@class='component-tile']")
        self.assertEqual(len(groups), len(doc["tiles"]))
        for i, (group, tile) in enumerate(zip(groups, doc["tiles"])):
            self.assertEqual(group.get("data-component"), str(i))
            self.assertEqual(group.get("transform"), "translate({} {})".format(*tile["offset"]))
            panel, = group.findall(SVG+"svg")
            local = {e.get("id") for e in panel.iter() if "id" in e.attrib}
            layout = tile["layout"]
            self.assertEqual(panel.get("viewBox"), "0 0 {width} {height}".format(**layout["canvas"]))
            names = [node["id"] for node in layout["nodes"]]
            paths = {(names[r[0]], names[r[-1]]): g["d"]
                     for r, g in zip(layout["paths"], layout["geometry"]["edges"])}
            for edge in panel.findall(".//{*}path[@class='edge']"):
                key = edge.get("data-from"), edge.get("data-to")
                self.assertEqual(edge.get("d"), paths.pop(key))
                self.assertIn(edge.attrib["marker-end"][5:-1], local)
                if "clip-path" in edge.attrib:
                    self.assertIn(edge.get("clip-path")[5:-1], local)
            self.assertFalse(paths)
        return p.stdout, doc

    def test_mixed_components_and_offsets(self):
        for fit, opts in [(None, ("--direction", "auto")),
                          ((300, 800), ("--direction", "auto", "--spacing", "roomy")),
                          ((2100, 320), ("--direction", "rl", "--collapse-cycles", "--reduce-transitive"))]:
            raw, doc = self.render(DATA, fit, "--theme", "dark", "--bridges", "3", *opts)
            self.assertEqual(doc["title"], TITLE)
            self.assertEqual(len(doc["tiles"]), len(PARTS))
            self.placement(doc, fit)
            for part, tile in zip(PARTS, doc["tiles"]):
                self.call(part.encode(), *opts, "--theme", "dark", "--bridges", "3",
                          "--geometry", "--report", self.side)
                self.assertEqual(tile["layout"], json.loads(self.side.read_bytes()))
            ordered = (f'title "{TITLE}"\n'+"\n".join(PARTS)).encode()
            self.assertEqual(raw, self.call(ordered, *FLOW, *viewport(fit), "--theme", "dark",
                                            "--bridges", "3", *opts).stdout)

    def test_tied_rows_and_singleton(self):
        # Five tiles have a 1:1 scale as either 3+2 or 2+2+1. Choose lower
        # height, then the longest last row. Seven also exercises the next tie.
        for n, fit, expected in [(1, None, [1]), (5, (1356, 516), [2, 3]),
                                 (7, (500, 200), [1, 3, 3]), (7, None, [1, 2, 2, 2])]:
            data = "\n".join(f"node n{i}" for i in range(n)).encode()
            _, doc = self.render(data, fit)
            self.placement(doc, fit)
            self.assertEqual(doc["packing"]["row_lengths"], expected)

    def test_seeded_sheets(self):
        rng = random.Random(165)
        for count in range(2, 10):
            pieces = []
            for i in range(count):
                for j in range(rng.randint(1, 6)):
                    src = j if i % 2 else 0
                    pieces.append(f'n{i}_{src}->n{i}_{j+1} "'+"x"*rng.randint(1, 44)+'"')
            rng.shuffle(pieces)
            data = "\n".join(pieces).encode()
            fit = rng.randint(200, 1536), rng.randint(200, 1536)
            doc = self.report(data, *FLOW, *viewport(fit), "--direction", "auto")
            self.assertEqual(len(doc["tiles"]), count)
            self.placement(doc, fit)

    def test_all_wrap_widths_and_row_breaks(self):
        # Ordinary grids supply component measurements independently of flow.
        # For each width, enumerate all 32 arrangements of these six tiles.
        docs = {}
        for width in [None, *range(120, 7, -1)]:
            doc = self.report(DATA, "--pack", "2", "--direction", "auto", "--geometry", *manual(width))
            self.assertNotIn("row_lengths", doc["packing"])
            docs[width] = doc
        for fit in ((300, 800), (1800, 400)):
            scores = {width: plan(doc, fit)[0][0] for width, doc in docs.items()}
            best = min(scores.values())
            tied = [w for w in scores if scores[w] == best]
            self.assertGreater(len(tied), 1)
            width = tied[0]  # Defaults, then widest uniform choice.
            self.assertEqual(width is None, fit[0] > fit[1])
            svg, doc = self.render(DATA, fit, "--direction", "auto", "--wrap", "auto")
            self.placement(doc, fit, docs[width])
            self.assertEqual(doc, self.report(DATA, *FLOW, "--direction", "auto", *viewport(fit),
                                              "--wrap", "auto", "--geometry"))
            node, edge = (34, 26) if width is None else (width, width)
            self.assertEqual(doc.pop("wrap_search"), dict(node_columns=node, edge_columns=edge, measured=114))
            manual_svg, plain = self.render(DATA, fit, "--direction", "auto", *manual(width))
            self.assertEqual((svg, doc), (manual_svg, plain))
            if width is not None:
                self.assertEqual(doc["packing"]["row_lengths"], [1, 1, 2, 2])

    def test_check_and_bad_options(self):
        data = b"a->x\na->y\nb->x\nb->y\np->s\np->t\nq->s\nq->t\nnode idle\n"
        for limit in (1, 2):
            self.call(data, *FLOW, "--check", "--max-crossings", str(limit), "--require-optimal",
                      "--report", self.side, status=3 if limit == 1 else 0)
            doc = json.loads(self.side.read_bytes())
            self.placement(doc)
            self.assertEqual(doc["crossings_after"], 2)
            self.assertIs(doc["checks"]["passed"], limit == 2)
        self.call(DATA, *FLOW, "--check", "--acyclic", "--collapse-cycles", status=3)
        for value in ("Flow", "flow2", "flow ", "flow=2"):
            self.call(DATA, "--pack", value, status=2)
        for args in [FLOW, ("--pack", "1"), ("--wrap", "auto"), ("--focus", "b"),
                     ("--same-layer", "b", "c"), ("--before", "b", "x"), ("--output-format", "json")]:
            self.call(DATA, *FLOW, *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
