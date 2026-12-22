"""Cross-check automatic wrapping against exhaustive manual rendering."""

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
SHORT = b's->m "Go"->t'
QUOTED = '入口 "Alpha" \\ gate'
LONG = (f'node {json.dumps(QUOTED, ensure_ascii=False)} "' + "M"*121 + '"\n' +
        f'{json.dumps(QUOTED, ensure_ascii=False)} -> work "東京から大阪へ"\n' +
        'node work "Review e\u0301 and 👩🏽‍🔧"\nwork -> done "All clear"').encode()
LOOP = r'''title "Escalation and recovery"
node intake "Open request in the service queue"
node triage "Review with the on-call engineer"
node retry "Apply the corrective action and verify results"
intake -> triage "Assign to regional support" -> retry "Start a new attempt"
retry -> triage "Return for further review"
retry -> retry "Wait before retrying"
retry -> done "Close the ticket"
intake -> done "No additional processing is needed"
'''.encode()
BASE = b'''title "Before"
node a "Inspect the incoming delivery and verify the packing list"
node b "Confirm the recipient and the expected delivery time"
a -> b "Move the accepted packages into storage"
b -> c "Request final sign-off from the customer"
'''
CURRENT = b'''title "After"
node a "Inspect the incoming delivery and verify the packing list"
node b "Review all exceptions with the delivery coordinator"
node x "Collect the original documentation from the courier"
a -> b "Accepted items"
a -> x "Missing proof of delivery"
x -> b "Review"
b -> c "Notify the destination warehouse"
'''


def layouts(doc):
    return [p["layout"] for p in doc["panels"]] if "panels" in doc else [doc]


def manual(columns):
    return () if columns is None else ("--wrap", str(columns))


def breaks(doc):
    """Even if two candidates have identical scales, their line breaks may differ."""
    signatures = []
    for panel in layouts(doc):
        geom = panel["geometry"]
        nodes = tuple(map(tuple, geom["node_lines"]))
        labels = tuple(tuple(edge["label_lines"]) for edge in geom["edges"])
        signatures.append((nodes, labels))
    return tuple(signatures)


class WrapAuto(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base, self.side = Path(folder.name)/"before.rank", Path(folder.name)/"layout.json"

    def cli(self, data, *opts, status=0):
        p = subprocess.run([BINARY, *opts], input=data, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, status, (opts, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status or "--check" in opts:
            self.assertFalse(p.stdout)
        return p.stdout

    def oracle(self, data, fit, *args):
        """Prefer defaults on ties, then the widest uniform width, using exact ratios."""
        winners, patterns = [], set()
        best, best_score = None, 0
        for width in (None, *range(120, 7, -1)):
            raw = self.cli(data, *args, *manual(width), "--geometry", *REPORT)
            doc = json.loads(raw)
            self.assertNotIn("wrap_search", doc)
            for layout in layouts(doc):
                self.assertNotIn("wrap_search", layout)
            score = min(Fraction(fit[0], doc["canvas"]["width"]),
                        Fraction(fit[1], doc["canvas"]["height"]))
            self.assertEqual(Fraction(*doc["viewport"]["scale"]), score)
            if score > best_score:
                winners, best, best_score = [], doc, score
            if score == best_score:
                winners.append(width)
            if width is not None:
                patterns.add(breaks(doc))
        return winners, best, len(patterns)+1

    def verify(self, data, fit, *opts, short=False, check=None):
        args = (*opts, "--fit", f"{fit[0]}x{fit[1]}")
        if short:
            winners = [None]
            best = json.loads(self.cli(data, *args, "--geometry", *REPORT))
            minimum = 2
        else:
            winners, best, minimum = self.oracle(data, fit, *args)
        width = winners[0]
        columns = (34, 26) if width is None else (width, width)
        svg = self.cli(data, *AUTO, *args, "--geometry", "--report", self.side)
        raw = self.side.read_bytes()
        self.assertEqual(raw, self.cli(data, *args, *AUTO, "--geometry", *REPORT))
        self.assertEqual(svg, self.cli(data, *args, *manual(width)))
        self.assertEqual(svg, self.cli(data, *args, *AUTO))
        self.assertEqual(ET.fromstring(svg).get("viewBox"), "0 0 %d %d" % fit)
        doc = json.loads(raw)
        if "panels" in doc:
            self.assertNotIn("wrap_search", doc)
        infos = [layout.pop("wrap_search") for layout in layouts(doc)]
        info = infos[0]
        measured = info["measured"]
        self.assertIs(type(measured), int)
        self.assertTrue(minimum <= measured <= 114, (minimum, measured))
        if short:
            self.assertEqual(measured, 2)
        expected = dict(node_columns=columns[0], edge_columns=columns[1], measured=measured)
        self.assertEqual(infos, [expected] * len(infos))
        self.assertEqual(doc, best)
        light = json.loads(self.cli(data, *args, *AUTO, *REPORT))
        expected_light = json.loads(raw)
        for layout in layouts(expected_light):
            del layout["geometry"]
        self.assertEqual(light, expected_light)
        if check is not None:
            self.cli(data, *args, *AUTO, "--check", "--acyclic", "--report", self.side, status=check)
            checked = json.loads(self.side.read_bytes())
            self.assertIs(checked.pop("checks")["passed"], check == 0)
            self.assertEqual(checked, light)
        return winners, info

    def test_widest_tie_unicode_and_highlight(self):
        # The canvas width floor ties several widths. A 121-character word
        # changes its hard break at every uniform candidate, so no skips apply.
        winners, info = self.verify(LONG, (350, 5200), "--direction", "tb",
                                    "--focus", QUOTED, "--highlight", "--spacing", "compact")
        self.assertNotIn(None, winners)
        self.assertGreater(len(winners), 1)
        self.assertEqual(info["node_columns"], max(winners))
        self.assertEqual(info["measured"], 114)

    def test_auto_direction_feedback_and_check(self):
        self.verify(LOOP, (739, 539), "--direction", "auto", "--port-gap", "19",
                    "--spacing", "roomy", check=3)

    def test_shared_search_for_two_revisions(self):
        self.base.write_bytes(BASE)
        self.verify(CURRENT, (1633, 461), "--compare", self.base, "--compare-view", "both",
                    "--direction", "auto", "--explain-crossings")

    def test_short_labels_preserve_defaults(self):
        self.verify(SHORT, (501, 613), "--direction", "rl", short=True, check=0)
        self.base.write_bytes(SHORT)
        self.verify(b'a->b "Yes"', (807, 521), "--compare", self.base,
                    "--compare-view", "both", "--direction", "auto", short=True)

    def test_invalid_options(self):
        fit = ("--fit", "621x473")
        for args in [AUTO, (*AUTO, *REPORT), (*AUTO, "--fit", "3x0"), (*AUTO, *fit, "--check"),
                     (*AUTO, *fit, "--wrap", "8"), ("--wrap", "34", *AUTO, *fit),
                     (*fit, *AUTO, *AUTO), (*fit, "--wrap", "Auto"), (*fit, "--wrap", "auto8"),
                     (*fit, "--wrap", "7"), (*fit, "--wrap", "121"), (*fit, "--wrap")]:
            with self.subTest(args=args):
                self.cli(SHORT, *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
