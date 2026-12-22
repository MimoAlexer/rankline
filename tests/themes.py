"""Check SVG themes through the CLI. Run with python3 tests/themes.py ./rankline."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
SVG = "{http://www.w3.org/2000/svg}"
# Literal colors in labels guard against accidental search-and-replace of text.
SOURCE = r'''title "Build & release #193242"
node src "Source <Δ>"
node review "Review\n& verify"
node revise "Edit #506d7b"
node ship "Ship"
src -> review "submit"
review -> revise "changes" -> review "retry"
revise -> revise "retry\nlocally"
review -> ship "approved"
src -> ship "fast #b75328"
'''.encode()
CYCLES = {("review", "revise"), ("revise", "review"), ("revise", "revise")}
THEMES = ("light", "dark", "mono")


def luminance(color):
    def linear(channel):
        x = int(channel, 16) / 255
        return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4
    r, g, b = (linear(color[i:i+2]) for i in (1, 3, 5))
    return .2126*r + .7152*g + .0722*b


def signature(root):
    """Keep labels, coordinates, path commands, marker refs, and element structure."""
    for el in root.iter():
        for key in ("stroke", "stroke-width", "fill", "stroke-dasharray"):
            el.attrib.pop(key, None)
    # The accessible description can describe a different cue for cycles.
    root.find(SVG + "desc").text = None
    return ET.tostring(root)


def canvases(root):
    return [r for r in root.findall(SVG + "rect")
            if r.get("x", "0") == r.get("y", "0") == "0" and
            all(r.get(k) == root.get(k) for k in ("width", "height"))]


class Themes(unittest.TestCase):
    def draw(self, *args):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "layout.json"
            svg = subprocess.check_output([BINARY, *args, "--report", report],
                                          input=SOURCE, timeout=10)
            return svg, report.read_bytes()

    def check_paint(self, root, theme):
        palette = set()
        for el in root.iter():
            self.assertNotEqual(el.tag, SVG + "style")
            self.assertFalse({"transform", "style"} & set(el.attrib))
            for attr in ("fill", "stroke"):
                color = el.get(attr, "none").lower()
                if color == "none":
                    continue
                self.assertRegex(color, r"^#[a-f0-9]{6}$")
                palette.add(color)
        gray = all(c[1:3] == c[3:5] == c[5:7] for c in palette)
        self.assertEqual(gray, theme == "mono")
        background = canvases(root)[0].attrib["fill"]
        if theme == "dark":
            self.assertLess(luminance(background), .2)
        elif theme == "light":
            self.assertGreater(luminance(background), .7)

        dashed = set()
        for edge in root.iter(SVG + "path"):
            if edge.get("class") == "edge" and edge.get("stroke-dasharray", "none") != "none":
                values = re.split(r"[\s,]+", edge.get("stroke-dasharray").strip())
                self.assertTrue(all(float(value) > 0 for value in values))
                dashed.add((edge.get("data-from"), edge.get("data-to")))
        if theme == "mono":
            self.assertEqual(dashed, CYCLES)
            self.assertIn("dash", root.findtext(SVG + "desc").lower())

        # Background for each label is its own rectangle. Headings and
        # decorative guides sit directly on the opaque canvas.
        groups = [g for g in root.iter(SVG + "g") if g.find(SVG + "text") is not None]
        self.assertEqual(sum(len(g.findall(SVG + "text")) for g in groups),
                         len(list(root.iter(SVG + "text"))))
        self.assertEqual(sum(g.get("class") == "node" for g in groups), 4)
        self.assertEqual(sum(g.get("class") == "edge-label" for g in groups), 6)
        for group in groups:
            rect = group.find(SVG + "rect")
            bg = background if rect is None else rect.attrib["fill"]
            for line in group.findall(SVG + "text"):
                fg = line.get("fill", group.get("fill"))
                low, high = sorted((luminance(fg), luminance(bg)))
                ratio = (high + .05) / (low + .05)
                self.assertGreaterEqual(ratio, 4.5, (theme, line.text, fg, bg, ratio))
        return frozenset(palette)

    def test_paint_and_geometry(self):
        for options in ((), ("--focus", "review", "--hops", "3", "--direction", "rl")):
            default, report = self.draw(*options)
            self.assertEqual(len(json.loads(report)["nodes"]), 4)
            shapes = None
            palettes = set()
            for theme in THEMES:
                with self.subTest(theme=theme, options=options):
                    flags = (*options, "--output-format", "svg", "--theme", theme)
                    svg, layout = self.draw(*flags)
                    clear, clear_layout = self.draw("--transparent", *flags)
                    self.assertEqual(layout, report)
                    self.assertEqual(clear_layout, report)
                    if theme == "light":
                        self.assertEqual(svg, default)
                        self.assertEqual(self.draw(*options, "--transparent"), (clear, report))

                    root, stripped = ET.fromstring(svg), ET.fromstring(clear)
                    self.assertEqual(len(canvases(root)), 1)
                    self.assertEqual(canvases(stripped), [])
                    self.assertTrue(any(r.get("class") == "cycle" for r in root.iter(SVG + "rect")))
                    palettes.add(self.check_paint(root, theme))
                    root.remove(canvases(root)[0])
                    # Removing the backdrop is the only change for transparency.
                    self.assertEqual(ET.tostring(root), ET.tostring(stripped))
                    geometry = signature(root)
                    if shapes is None:
                        shapes = geometry
                    self.assertEqual(geometry, shapes)
            self.assertEqual(len(palettes), 3)

    def test_invalid_combinations(self):
        bad = [("--theme",), ("--theme", ""), ("--theme", "sepia"),
               ("--theme", "dark", "--theme", "light"), ("--transparent", "--transparent")]
        for option in [("--theme", "light"), ("--transparent",)]:
            bad.append(("--check", *option))
            for fmt in ("dot", "json", "report"):
                bad.append((*option, "--output-format", fmt))
        for args in bad:
            with self.subTest(args=args):
                p = subprocess.run([BINARY, *args], input=SOURCE, capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertTrue(p.stderr.strip())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
