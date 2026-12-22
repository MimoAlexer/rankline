"""Choose a common wrap width from manual packed drawings at every legal width."""

from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
AUTO = ("--wrap", "auto")
REPORT = ("--output-format", "report")
SHORT = b'node alone\ns->t "go"'
PARTS = [
    'node "入口 & Ω" "' + "M"*121 + '"\n"入口 & Ω" -> seats "Review the group reservation and seat allocation"',
    'a->b "Send to coordinator"\nb->a "Return for further discussion"\nb->c "Pass"',
    'node solo "Order fresh coffee for the afternoon break"',
    'p->q->r->s->t',
]
DATA = ('title "Queues & requests <Δ>"\n' + "\n".join(PARTS)).encode()
BASE = ("--pack", "auto", "--direction", "auto", "--spacing", "compact")


def manual(width):
    return () if width is None else ("--wrap", str(width))


def tile_sizes(doc):
    return [(t["layout"]["canvas"]["width"], t["layout"]["canvas"]["height"])
            for t in doc["tiles"]]


def best_scale(doc, fit, columns=None):
    """Optimize row breaks from independent manual tile dimensions."""
    sizes = tile_sizes(doc)
    pack = doc["packing"]
    options = [columns] if columns else range(1, len(sizes)+1)
    scales = []
    for count in options:
        rows = [sizes[i:i+count] for i in range(0, len(sizes), count)]
        width = 48+max(sum(w+24 for w, h in row)-24 for row in rows)
        height = pack["header"]+24+sum(24+max(h for w, h in row) for row in rows)
        width = max(width, pack["minimum_width"])
        scales.append(min(Fraction(fit[0], width), Fraction(fit[1], height)))
    return max(scales)


def flags(fit, columns=None):
    return ("--pack", str(columns or "auto"), *BASE[2:], "--fit", f"{fit[0]}x{fit[1]}")


class PackWrap(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.side = Path(folder.name)/"sheet.json"

    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        return p

    def render(self, data, fit, width, measured, columns=None, expected=None):
        args = (*flags(fit, columns), "--geometry")
        p = self.call(data, *args, *AUTO, "--report", self.side, "--stats")
        raw = self.side.read_bytes()
        self.assertEqual(raw, self.call(data, *AUTO, *args, *REPORT).stdout)
        doc = json.loads(raw)
        info = doc.pop("wrap_search")
        node, edge = (34, 26) if width is None else (width, width)
        self.assertEqual(info, dict(node_columns=node, edge_columns=edge, measured=measured))
        label = "default widths" if width is None else f"{width} columns"
        self.assertIn(f"automatic wrap {label}, {measured} settings measured", p.stderr.decode())
        for tile in doc["tiles"]:
            self.assertNotIn("wrap_search", tile["layout"])
        if expected is None:
            expected = json.loads(self.call(data, *args, *manual(width), *REPORT).stdout)
        self.assertEqual(doc, expected)
        svg = self.call(data, *flags(fit, columns), *manual(width)).stdout
        self.assertEqual(p.stdout, svg)
        self.assertEqual(ET.fromstring(svg).get("viewBox"), f"0 0 {fit[0]} {fit[1]}")
        return doc, info

    def checks(self, fit, width, info, minimum):
        for n, status in ((minimum, 0), (minimum+1, 3)):
            args = (*flags(fit), "--check", "--min-label-px", str(n), "--report", self.side)
            self.call(DATA, *args, *AUTO, status=status)
            doc = json.loads(self.side.read_bytes())
            self.assertIs(doc["checks"]["passed"], status == 0)
            self.assertEqual(doc.pop("wrap_search"), info)
            self.call(DATA, *args, *manual(width), status=status)
            self.assertEqual(json.loads(self.side.read_bytes()), doc)
            scale = Fraction(*doc["viewport"]["scale"])
            for tile in doc["tiles"]:
                layout = tile["layout"]
                base = 12 if any(layout.get("edge_labels", [])) else 14
                self.assertIs(layout["checks"]["passed"], base*scale >= n)

    def test_exhaustive_shared_width(self):
        # Every manual candidate changes the 121-character token in the third
        # component. An early stop based only on the first tile is incorrect.
        fit = (500, 1000)
        docs = {}
        for width in [None, *range(120, 7, -1)]:
            args = (*flags(fit), *manual(width), "--geometry", *REPORT)
            doc = json.loads(self.call(DATA, *args).stdout)
            self.assertNotIn("wrap_search", doc)
            self.assertEqual(best_scale(doc, fit), Fraction(*doc["viewport"]["scale"]))
            docs[width] = doc

        def winners(size, columns=None):
            scales = {w: best_scale(doc, size, columns) for w, doc in docs.items()}
            best = max(scales.values())
            return [w for w in scales if scales[w] == best]

        tied = winners(fit)
        self.assertGreater(len(tied), 1)
        self.assertNotIn(None, tied)
        width = max(tied)
        doc, info = self.render(DATA, fit, width, 114, expected=docs[width])
        scale = Fraction(*doc["viewport"]["scale"])
        self.assertGreater(scale, best_scale(docs[None], fit))
        self.checks(fit, width, info, int(12*scale))

        # The same local dimensions suffice to score fixed-column sheets.
        other = (1100, 850)
        narrow = winners(other, 2)[0]
        self.assertNotEqual(narrow, width)
        fixed, _ = self.render(DATA, other, narrow, 114, columns=2)
        self.assertEqual([t["layout"] for t in fixed["tiles"]], [t["layout"] for t in docs[narrow]["tiles"]])
        self.assertEqual({t["layout"]["direction"] for t in fixed["tiles"]}, {"tb", "lr"})
        args = (*BASE[2:], *manual(narrow), "--geometry", *REPORT)
        local = [json.loads(self.call(part.encode(), *args).stdout) for part in PARTS]
        local.sort(key=lambda layout: layout["nodes"][0]["id"])
        self.assertEqual(local, [t["layout"] for t in fixed["tiles"]])

        # At a very wide aspect all uniform choices tie with the defaults.
        wide = (2100, 330)
        self.assertEqual(len(winners(wide)), 114)
        self.render(DATA, wide, None, 114)

    def test_no_label_breaks(self):
        self.render(SHORT, (721, 411), None, 2)

    def test_invalid_options(self):
        fit = ("--fit", "825x340")
        for args in [(), REPORT, ("--fit", "0x345"), (*fit, "--check"), (*fit, "--wrap", "10"),
                     (*fit, "--pack", "1"), (*fit, "--focus", "s"), (*fit, "--wrap", "auto"),
                     (*fit, "--check", "--min-label-px", "0"), (*fit, "--output-format", "json")]:
            self.call(SHORT, *BASE, *AUTO, *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
