"""Check the painted width of a required arrow against neighboring SVG borders."""

from pathlib import Path
import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"


def fixture(n, horizontal, panel, opposite):
    # Wide boxes for vertical flow, tall wrapped boxes for horizontal flow.
    label = "W" * (440 if horizontal else 120)
    if panel:
        left = ["a"] + [f"b{i:02d}" for i in range(1, n)]
        right = [f"m{i:02d}" for i in range(n)]
        edges = [f"{a}->{b}" for a, b in zip(left, right)]
        # The long required edge passes the last self-loop's enclosure via
        # a routing vertex immediately beside that box.
        if opposite:
            # Move the enclosure to the departing end of the second curve.
            left = ["z"] + [f"zz{i:02d}" for i in range(1, n)]
            edges = [f"a->{b}->{v}" for v, b in zip(left, right)]
            edges.extend(("a->z", f"{right[-1]}->{right[-1]}"))
        else:
            edges.extend(("a->z", f"{right[-1]}->{right[-1]}->z"))
    else:
        left, right = "abcdefghijkl"[:n], "zyxwvutsrqpo"[:n]
        edges = [f"{a}->{b}" + (' "test"' if a == "b" else "") for a, b in zip(left, right)]
    nodes = [f'node {v} "{label}"' for v in left + right]
    if opposite and not panel:
        # Shift the tied midpoint order to put the caption before a->z.
        nodes[1] = f'node b "{label[:-8] if horizontal else label[:-1]}"'
    return "\n".join(nodes + edges).encode()


def pieces(data):
    point = None
    for cmd, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", data):
        values = list(map(float, args.replace(",", " ").split()))
        if cmd == "M":
            point = tuple(values)
            continue
        if cmd == "H":
            end = [(values[0], point[1])]
        elif cmd == "V":
            end = [(point[0], values[0])]
        elif cmd == "C":
            end = list(zip(values[::2], values[1::2]))
        else:
            raise AssertionError(f"unexpected forward path command {cmd}")
        yield [point] + end
        point = end[-1]


def clearance(points, core, radius, depth=0):
    # A rounded rectangle is its inset core expanded by its corner radius.
    # Add both stroke radii. An entire Bezier lies in its control-point
    # bounds, so disjoint bounds certify separation without sampling.
    l, t, r, b = core
    xs, ys = zip(*points)
    dx = max(l - max(xs), min(xs) - r, 0)
    dy = max(t - max(ys), min(ys) - b, 0)
    if dx * dx + dy * dy >= radius * radius:
        return
    # Only actual points on the curve may establish an overlap. Subdivide
    # at t=1/2, keeping both control polygons for the next bounds check.
    for x, y in (points[0], points[-1]):
        dx, dy = max(l - x, x - r, 0), max(t - y, y - b, 0)
        if dx * dx + dy * dy < radius * radius:
            raise AssertionError(f"stroke overlap at ({x:.3f}, {y:.3f})")
    if depth == 32:
        raise AssertionError("could not certify stroke clearance")
    left, right = [points[0]], [points[-1]]
    while len(points) > 1:
        points = [((x + u) / 2, (y + v) / 2) for (x, y), (u, v) in zip(points, points[1:])]
        left.append(points[0])
        right.append(points[-1])
    clearance(left, core, radius, depth + 1)
    clearance(right[::-1], core, radius, depth + 1)


class StrokeClearance(unittest.TestCase):
    def inspect(self, spacing, n, direction, panel, opposite):
        horizontal = direction in ("lr", "rl")
        cmd = [BINARY, "--passes", "0", "--spacing", spacing, "--direction", direction,
               "--wrap", "8" if horizontal else "120", "--route", "a", "z",
               "--highlight", "--explain-route"]
        svg = ET.fromstring(subprocess.check_output(
            cmd, input=fixture(n, horizontal, panel, opposite), timeout=10))
        parents = {child: parent for parent in svg.iter() for child in parent}

        def stroke(element):
            self.assertNotIn(element.get("stroke"), (None, "none"))
            while element is not None:
                if "stroke-width" in element.attrib:
                    return float(element.get("stroke-width"))
                element = parents.get(element)
            return 1.0

        def find(kind, source=None, target=None):
            matches = [e for e in svg.iter() if e.get("class") == kind and
                       (source is None or (e.get("data-from"), e.get("data-to")) == (source, target))]
            self.assertEqual(len(matches), 1, kind)
            return matches[0]

        arrow = find("edge", "a", "z")
        self.assertEqual(arrow.get("data-required"), "true")
        self.assertEqual(stroke(arrow), 4.5)
        box = find("cycle") if panel else find("edge-label", "b", "y").find("{*}rect")
        self.assertIsNotNone(box)
        x, y, w, h, rx = [float(box.get(k)) for k in ("x", "y", "width", "height", "rx")]
        self.assertEqual(float(box.get("ry", rx)), rx)
        self.assertGreater(stroke(box), 0)
        core = (x + rx, y + rx, x + w - rx, y + h - rx)
        radius = rx + (stroke(arrow) + stroke(box)) / 2
        curves = list(pieces(arrow.get("d")))
        self.assertEqual(sum(len(p) == 4 for p in curves), 2)
        for points in curves:
            clearance(points, core, radius)

    def test_wide_turns(self):
        for spacing, labels, panels in (("compact", 4, 5), ("normal", 8, 11), ("roomy", 12, 36)):
            for direction in ("tb", "bt", "lr", "rl"):
                for kind, n in (("caption", labels), ("panel", panels)):
                    for opposite in (False, True):
                        with self.subTest(spacing=spacing, direction=direction, obstacle=kind,
                                          opposite=opposite):
                            self.inspect(spacing, n, direction, kind == "panel", opposite)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
