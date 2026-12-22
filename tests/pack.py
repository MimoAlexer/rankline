"""Validate packed sheets against separate weak-component drawings."""

from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
OUT, PACK = "--output-format", "--pack"
TITLE = 'Batch "A" <build> & Ω'
GRAPH = {tuple(e): None for e in "ma az zm aa xa at tk xk".split()}
GRAPH["z", "m"] = "Return"
GRAPH["a", "a"] = "Try again"
GRAPH.update({e: "Read & write" for e in product(("b", "v"), ("y0", "y1"))})
GRAPH.update({e: None for e in product(("c", "f", "i"), ("u0", "u1", "u2"))})
GRAPH.update({(f"d{i}", f"d{i+1}"): None for i in range(7)})
GRAPH["d0", "d7"] = "Skip"
GRAPH.update({("e", f"w{i}"): None for i in range(7)})
GRAPH["ω", "ω"] = "loop"
NODES = {v for e in GRAPH for v in e} | {"00 alone", "空 1"}


def source(nodes, edges, title="", shuffle=False):
    def quote(v):
        return json.dumps(v, ensure_ascii=False)

    lines = [f"node {quote(v)}" for v in sorted(nodes)]
    for (a, b), label in sorted(edges.items()):
        if a in nodes and b in nodes:
            lines.append(f"{quote(a)}->{quote(b)}" + (" "+quote(label) if label else ""))
    if shuffle:
        random.Random(163).shuffle(lines)
    header = "direction rl\n" + (f"title {quote(title)}\n" if title else "")
    return (header+"\n".join(lines)).encode()


def parts(nodes, edges):
    """Flood fill the undirected graph, starting each time at the least ID."""
    pending = set(nodes)
    while pending:
        seen = {min(pending)}
        todo = list(seen)
        while todo:
            u = todo.pop()
            for pair in edges:
                if u in pair:
                    new = set(pair)-seen
                    seen.update(new)
                    todo.extend(new)
        pending -= seen
        yield seen


def grid(sizes, columns, header, minimum):
    rows = [sizes[i:i+columns] for i in range(0, len(sizes), columns)]
    widths = [sum(w for w, h in row)+24*(len(row)-1) for row in rows]
    width = max(minimum, max(widths)+48)
    y, offsets = header+24, []
    for row, span in zip(rows, widths):
        height = max(h for w, h in row)
        x = (width-span)//2
        for w, h in row:
            offsets.append([x, y+(height-h)//2])
            x += w+24
        y += height+24
    return width, y, offsets


def normalize(root, prefix):
    """Compare SVG shapes, text, colors and references after dropping tile ID prefixes."""
    attrs = {k: v.replace(prefix, "") if k in ("id", "aria-labelledby", "aria-describedby",
                                               "marker-end", "clip-path") else v
             for k, v in root.attrib.items()}
    return root.tag, attrs, (root.text or "").strip(), [normalize(e, prefix) for e in root]


class Pack(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.side = Path(folder.name)/"sheet.json"

    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        return p.stdout

    def render(self, data, *opts):
        svg = self.call(data, *opts, "--report", self.side)
        return ET.fromstring(svg), json.loads(self.side.read_bytes())

    def placement(self, doc, requested, fit):
        info = doc["packing"]
        self.assertEqual(info["gap"], 24)
        self.assertIs(info["automatic"], requested == "auto")
        canvases = [t["layout"]["canvas"] for t in doc["tiles"]]
        sizes = [(c["width"], c["height"]) for c in canvases]
        count = len(sizes)

        def layout(columns):
            return grid(sizes, columns, info["header"], info["minimum_width"])

        def score(columns):
            w, h, _ = layout(columns)
            x, y = fit or (4, 3)
            return max(w*y, h*x), w*h, columns

        columns = (min(range(1, count+1), key=score) if requested == "auto"
                   else min(count, int(requested)))
        self.assertEqual((info["columns"], info["rows"]), (columns, (count+columns-1)//columns))
        w, h, offsets = layout(columns)
        self.assertEqual(doc["canvas"], dict(width=w, height=h))
        self.assertEqual([t["offset"] for t in doc["tiles"]], offsets)
        if fit:
            scale = min(Fraction(fit[0], w), Fraction(fit[1], h))
            self.assertEqual(doc["viewport"], dict(width=fit[0], height=fit[1],
                             scale=[scale.numerator, scale.denominator]))
        else:
            self.assertNotIn("viewport", doc)
        return w, h

    def references(self, root):
        ids = [e.get("id") for e in root.iter() if "id" in e.attrib]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(list(root.iter(SVG+"script")))
        for e in root.iter():
            self.assertTrue(e.tag.startswith(SVG))
            for attr in ("aria-labelledby", "aria-describedby"):
                for ref in e.get(attr, "").split():
                    self.assertIn(ref, ids)
            for attr in ("marker-end", "clip-path"):
                if e.get(attr):
                    self.assertIn(e.get(attr)[5:-1], ids)

    def verify(self, requested, *opts, fit=None, transparent=False, title=TITLE):
        local = (*opts, "--exact-budget", "0", "--geometry")
        args = [PACK, requested, *local]
        if fit:
            args += ["--fit", f"{fit[0]}x{fit[1]}"]
        if transparent:
            args.append("--transparent")
        root, doc = self.render(source(NODES, GRAPH, title, shuffle=True), *args)
        self.assertEqual((doc["schema"], doc["title"]), (1, title))
        self.references(root)
        groups = root.findall(".//{*}g[@class='component-tile']")
        clusters = list(parts(NODES, GRAPH))
        self.assertEqual(len(groups), len(clusters))
        self.assertEqual(len(doc["tiles"]), len(clusters))
        expected = []
        for i, (group, nodes, tile) in enumerate(zip(groups, clusters, doc["tiles"])):
            standalone, plain = self.render(source(nodes, GRAPH), *local, "--transparent")
            self.assertEqual(tile["layout"], plain)
            expected.append(plain)
            self.assertEqual(group.get("data-component"), str(i))
            self.assertEqual(group.get("transform"), "translate({} {})".format(*tile["offset"]))
            inner, = group.findall(SVG+"svg")
            prefix = f"tile-{i}-"
            self.assertTrue(all(e.get("id").startswith(prefix) for e in inner.iter() if "id" in e.attrib))
            self.references(inner)
            self.assertEqual(normalize(inner, prefix), normalize(standalone, prefix))
        for field in ("crossings_before", "crossings_after"):
            self.assertEqual(doc[field], sum(p[field] for p in expected))
        self.assertIs(doc["optimal"], all(p["optimal"] for p in expected))
        w, h = self.placement(doc, requested, fit)
        width, height = fit or (w, h)
        self.assertEqual((int(root.get("width")), int(root.get("height"))), (width, height))
        self.assertEqual(root.get("viewBox"), f"0 0 {width} {height}")
        page = root
        if fit:
            page, = root.findall(SVG+"svg")
            self.assertEqual(page.get("viewBox"), f"0 0 {w} {h}")
            self.assertEqual(page.get("preserveAspectRatio"), "xMidYMid meet")
        self.assertEqual(bool(root.findall(SVG+"rect")), not transparent)
        return doc

    def test_auto_and_fixed_grid(self):
        plain = self.verify("3", "--theme", "mono", "--bridges", "3")
        self.assertEqual({t["layout"]["direction"] for t in plain["tiles"]}, {"rl"})
        self.verify("10000", "--spacing", "compact", "--direction", "bt", title="")
        self.verify("auto", "--direction", "auto", "--reduce-transitive", "--collapse-cycles")
        wide = self.verify("auto", "--theme", "dark", "--spacing", "roomy", "--direction", "auto",
                           "--mark-crossings", "2", fit=(1800, 360))
        tall = self.verify("auto", "--direction", "auto", "--spacing", "roomy",
                           "--mark-crossings", "2", transparent=True, fit=(360, 1800))
        self.assertGreater(wide["packing"]["columns"], tall["packing"]["columns"])
        self.assertEqual({t["layout"]["direction"] for t in wide["tiles"]}, {"tb", "lr"})
        self.assertEqual([t["layout"] for t in wide["tiles"]], [t["layout"] for t in tall["tiles"]])

    def test_auto_scale_tie(self):
        # For seven identical isolated tiles, 3x3 and 4x2 both fit at 1:1.
        # Four columns waste less space even though three are considered first.
        data = source({f"n{i}" for i in range(7)}, {})
        three, four = [json.loads(self.call(data, PACK, n, OUT, "report"))["canvas"]
                       for n in ("3", "4")]
        fit = four["width"], three["height"]
        self.assertLess(four["width"]*four["height"], three["width"]*three["height"])
        doc = json.loads(self.call(data, PACK, "auto", "--fit", f"{fit[0]}x{fit[1]}", OUT, "report"))
        self.placement(doc, "auto", fit)
        self.assertEqual(doc["packing"]["columns"], 4)

    def test_singleton_and_stability(self):
        doc = json.loads(self.call(b"node only", PACK, "1", OUT, "report"))
        self.placement(doc, "1", None)
        self.assertEqual(len(doc["tiles"]), 1)
        args = (PACK, "auto", "--direction", "auto", "--geometry", "--fit", "711x425")
        data = source(NODES, GRAPH, TITLE)
        raw = self.call(data, *args, OUT, "report")
        self.assertEqual(self.call(source(NODES, GRAPH, TITLE, shuffle=True), *args, OUT, "report"), raw)
        self.assertEqual(self.render(data, *args)[1], json.loads(raw))

    def check(self, data, *opts, status=0):
        self.call(data, PACK, "auto", "--check", *opts, "--report", self.side, status=status)
        doc = json.loads(self.side.read_bytes())
        self.assertIs(doc["checks"]["passed"], status == 0)
        return doc

    def test_aggregate_checks(self):
        # Two K2,2 components each require one crossing. A cap of one fails
        # only at sheet scope, even though both drawings pass individually.
        data = b"a->x\na->y\nb->x\nb->y\np->s\np->t\nq->s\nq->t\nnode idle\n"
        for n in (1, 2):
            doc = self.check(data, "--max-crossings", str(n), "--acyclic",
                             "--require-optimal", status=3 if n < 2 else 0)
            self.assertEqual(doc["crossings_after"], 2)
            self.assertEqual(doc["checks"]["max_crossings"], n)
            for tile in doc["tiles"]:
                self.assertIsNone(tile["layout"]["checks"]["max_crossings"])
                self.assertIs(tile["layout"]["checks"]["passed"], True)
        cycled = self.check(data+b"idle->idle", "--acyclic", "--collapse-cycles", status=3)
        self.assertEqual(sum(not t["layout"]["checks"]["passed"] for t in cycled["tiles"]), 1)
        self.check(data, "--require-optimal", "--exact-budget", "0", status=3)
        self.call(data, PACK, "1", "--check", "--max-crossings", "1", status=3)

    def test_shared_exact_budget(self):
        arcs = [(0, 2), (0, 3), (0, 4), (1, 0), (1, 1), (1, 2), (2, 1), (2, 2),
                (2, 3), (2, 4), (3, 0), (3, 2), (4, 1), (4, 4)]
        graphs = ["".join(f"{v}s{a}->{v}t{b}\n" for a, b in arcs).encode() for v in "az"]
        budget = 345600
        full = json.loads(self.call(graphs[1]+graphs[0], PACK, "auto", "--exact-budget", str(budget),
                                    OUT, "report"))
        for tile, graph in zip(full["tiles"], graphs):
            plain = json.loads(self.call(graph, "--exact-budget", str(budget), OUT, "report"))
            self.assertEqual(tile["layout"], plain)
            budget -= plain["search"]["reserved"]
        self.assertEqual(budget, 0)
        self.assertEqual([t["layout"]["crossings_after"] for t in full["tiles"]], [11, 16])
        self.assertFalse(full["optimal"])

    def test_bad_arguments(self):
        data = source(NODES, GRAPH)
        baseline = self.side.parent/"baseline.rank"
        baseline.write_bytes(data)
        for value in ("0", "-1", "10001", "0.5", "", "AUTO", "9"*70):
            self.call(data, PACK, value, status=2)
        self.call(data, PACK, status=2)
        for args in [(PACK, "2"), ("--focus", "a"), ("--longest",), ("--route", "a", "t"),
                     ("--corridor", "a", "t"), ("--compare", baseline), ("--before", "a", "m"),
                     ("--same-layer", "a", "m"), ("--wrap", "auto"),
                     (OUT, "json"), (OUT, "dot"), (OUT, "csv"), (OUT, "order")]:
            self.call(data, PACK, "auto", *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
