"""Choose paired directions from independent, unscaled single-graph reports."""

from fractions import Fraction
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
TWO, THREE, FOUR = "a->b", "a->b->c", "a->b->c->d"
WIDE = (851, 319)


def aspect(w, h):
    return Fraction(max(3*w, 4*h), min(3*w, 4*h))


@lru_cache(maxsize=None)
def single(data, direction):
    cmd = [BINARY, "--geometry", "--direction", direction, "--output-format", "report"]
    return json.loads(subprocess.check_output(cmd, input=data, timeout=10))


def orientations(graph, requested):
    if requested != "auto":
        return [single(graph, requested)]
    layouts = [single(graph, d) for d in ("tb", "lr")]
    # A stable sort keeps top-to-bottom on an exact aspect tie.
    return sorted(layouts, key=lambda doc: aspect(doc["canvas"]["width"], doc["canvas"]["height"]))


def candidates(left, right, header, fit):
    """Preserve defaults first, then change current, baseline, or both."""
    for a, b in product(left if fit else left[:1], right if fit else right[:1]):
        w, h = a["canvas"]["width"], a["canvas"]["height"]
        u, v = b["canvas"]["width"], b["canvas"]["height"]
        for name, width, height, offset in [
                ("side-by-side", w+24+u, header+48+max(h, v), [w+24, header+48]),
                ("stacked", max(w, u), header+48+h+24+48+v, [0, header+48+h+24+48])]:
            score = (min(Fraction(fit[0], width), Fraction(fit[1], height))
                     if fit else 1/aspect(width, height))
            yield score, name, {"width": width, "height": height}, [[0, header+48], offset], [a, b]


class JointFit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base, self.report = Path(tmp.name)/"base.rank", Path(tmp.name)/"pair.json"

    def exercise(self, old, new, fit, override="auto", directions=("tb", "tb"),
                 titles=("", ""), context=False):
        graphs, variants = [], []
        for body, direction, title in zip((old, new), directions, titles):
            prefix = f"direction {direction}\n" + (f'title "{title}"\n' if title else "")
            data = (prefix+body).encode()
            variants.append(orientations(data, override or direction))
            graphs.append(data + (b"\nu->v->w->x->y->z" if context else b""))
        metadata = titles[0] != titles[1] or directions[0] != directions[1]
        header = 52 + 22*metadata + 22*context
        options = list(candidates(*variants, header, fit))
        # max returns the earliest candidate among equal exact scores.
        scale, arrangement, canvas, offsets, layouts = max(options, key=lambda item: item[0])
        self.base.write_bytes(graphs[0])
        cmd = [BINARY, "--compare", self.base, "--compare-view", "both", "--geometry",
               "--report", self.report]
        if override:
            cmd.extend(["--direction", override])
        if fit:
            cmd.extend(["--fit", f"{fit[0]}x{fit[1]}"])
        if context:
            cmd.extend(["--change-context", "2"])
        root = ET.fromstring(subprocess.check_output(cmd, input=graphs[1], timeout=10))
        doc = json.loads(self.report.read_bytes())
        self.assertEqual(doc["canvas"], canvas)
        self.assertEqual(doc["arrangement"], arrangement)
        self.assertEqual([p["offset"] for p in doc["panels"]], offsets)
        if fit:
            self.assertEqual(doc["viewport"], dict(width=fit[0], height=fit[1],
                             scale=[scale.numerator, scale.denominator]))
            self.assertEqual(root.get("viewBox"), f"0 0 {fit[0]} {fit[1]}")
            inner, = root.findall(SVG+"svg")
            self.assertEqual(inner.get("viewBox"), "0 0 {width} {height}".format(**canvas))
        else:
            self.assertNotIn("viewport", doc)
        groups = root.findall(".//{*}g[@class='revision-panel']")
        self.assertEqual(len(groups), 2)
        for i, (group, expected) in enumerate(zip(groups, layouts)):
            actual = doc["panels"][i]["layout"]
            if context:
                self.assertEqual(actual.pop("selection")["hops"], 2)
            self.assertEqual(actual, expected)
            self.assertEqual(group.get("transform"), "translate({} {})".format(*offsets[i]))
            nested, = group.findall(SVG+"svg")
            self.assertEqual(nested.get("viewBox"), "0 0 {width} {height}".format(**expected["canvas"]))
            ids = [n["id"] for n in expected["nodes"]]
            paths = {(e.get("data-from"), e.get("data-to")): e.get("d")
                     for e in nested.iter(SVG+"path") if e.get("class") == "edge"}
            self.assertEqual(paths, {(ids[p[0]], ids[p[-1]]): edge["d"]
                                    for p, edge in zip(expected["paths"], expected["geometry"]["edges"])})
        return [i for i, item in enumerate(options) if item[0] == scale], [x[0] for x in options]

    def test_one_or_both_rotations(self):
        # Within each pair, the first entry is side by side and the next stacked.
        for before, after, winner in [(THREE, FOUR, 2), (FOUR, THREE, 4)]:
            indices, scores = self.exercise(before, after, WIDE)
            self.assertEqual(indices, [winner])
            self.assertEqual(max(scores[:2]), Fraction(319, 654))
            self.assertEqual(max(scores), Fraction(319, 516))
        self.assertEqual(self.exercise(THREE, THREE, (1600, 500))[0], [6])
        self.assertEqual(self.exercise(THREE, THREE, (480, 420))[0], [7])
        self.assertEqual(self.exercise(THREE, THREE, (1280, 720))[0], [0])

    def test_direction_priority_on_exact_ties(self):
        # Both defaults are lr. All pairs tie in the first viewport. In the
        # second, changing current only must beat the other two tied changes.
        self.assertEqual(self.exercise("node a", "node b", WIDE)[0], [0, 2, 4, 6])
        self.assertEqual(self.exercise("node a", "node b", (500, 700))[0], [3, 5, 7])

    def test_arrangement_tie_and_adjacent_sizes(self):
        # The two tb canvases are 864x378 and 420x728.
        for delta, winners in [(-1, [0]), (0, [0, 1]), (1, [1])]:
            fit = (864000, 728000+delta)
            self.assertEqual(self.exercise(TWO, TWO, fit, override="tb")[0], winners)

    def test_fixed_and_metadata_directions(self):
        for directions in [("auto", "rl"), ("bt", "auto"), ("auto", "auto"), ("bt", "rl")]:
            with self.subTest(directions=directions):
                self.exercise(THREE, FOUR, WIDE, override=None, directions=directions)
        for direction in ("tb", "bt", "lr", "rl"):
            self.exercise(FOUR, THREE, (421, 959), override=direction, directions=("auto", "auto"))
        self.exercise(THREE, FOUR, WIDE, titles=("Initial", "Updated"))
        self.exercise(THREE, FOUR, WIDE, directions=("bt", "rl"), titles=("Before", "After"))

    def test_without_fit_and_selected_graphs(self):
        self.exercise(THREE, FOUR, None)
        self.exercise(FOUR, THREE, None, override=None, directions=("auto", "rl"))
        # Added c->d makes c and d the seeds. Two hops include a and b,
        # but the unrelated six-node chain must not influence the fit.
        # The context line itself adds 22 pixels, changing the winning pair.
        self.assertEqual(self.exercise(THREE, FOUR, WIDE, context=True)[0], [6])
        self.exercise(THREE, FOUR, WIDE, context=True, titles=("Before", "After"))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
