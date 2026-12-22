"""End-to-end audit for Rankline. No nonstandard dependencies.

Run python3 tests/geometry_audit.py from the project directory.
Use --case <name> to replay a single case and --show to print its input.
The only temporary output is a JSON report discarded after the run.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import combinations, product
import json
from pathlib import Path
import random
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
DIRECTIONS = ("tb", "bt", "lr", "rl")
HERE = Path(__file__).resolve().parent
LABELS = ["pass", "retry", 'Δ <tag> & " \\ #', "loop\nuntil\t✓", "検査" * 18,
          "W" * 72, "go →", "same", "step\n1\n2\n3\n4", "café + π"]


def cases():
    """Eight specific routing cases and 120 independently seeded graphs."""
    yield "reverse", 20, {(i, 19-i): "swap" if i % 2 else None for i in range(10)}
    yield "biclique", 12, {(i, j): LABELS[(i+j) % 10] for i in range(6) for j in range(6, 12)}
    yield "scc", 7, {(i, j): LABELS[(3*i+j) % 10] for i, j in product(range(7), repeat=2)}
    yield "fan", 98, {(u, v): "slot" if (u+v) % 3 == 0 else None
                      for i in range(1, 97) for u, v in ((0, i), (i, 97))}
    chain = {(i, i+1): None for i in range(23)}
    yield "plain", 24, {**chain, **{(i, i+11): None for i in range(13)}}
    yield "bypasses", 24, {**chain, **{(i, j): LABELS[i % 10] if j % 2 else None
                                       for i in range(6) for j in range(18, 24)}}
    yield "mixed", 24, {**chain, (0, 23): "early", (2, 1): "loop", (1, 1): "again",
                        (5, 19): None, (5, 9): "skip", (22, 7): "back", (6, 23): "late"}
    yield "limits", 6, {(0, 0): "π"*1024, (0, 1): "π"*1024, (2, 1): "\n".join(["w"]*32),
                        (1, 2): "retry", (1, 3): "ok", (3, 4): None, (0, 4): "Ω"*300}
    for seed in range(120):
        rng = random.Random(90210 + seed)
        n = rng.randrange(7, 24)
        shuffled = list(range(n))
        rng.shuffle(shuffled)
        family = seed % 6
        if family == 0:
            arcs = {(i, j) for i, j in combinations(range(n), 2) if rng.random() < .27}
        elif family == 1:
            # A chain of SCCs with shortcuts and self-edges.
            arcs = {(i, i+1) for i in range(n-1)} | {(i, i-2) for i in range(2, n, 3)}
            arcs |= {(i, j) for i, j in product(range(n), repeat=2)
                     if i <= j and rng.random() < .13}
        elif family == 2:
            arcs = {(i, (i+1) % n) for i in range(n)}
            arcs |= {(i, j) for i, j in product(range(n), repeat=2) if rng.random() < .18}
        elif family == 3:
            arcs = {(i, j) for i, j in combinations(range(n), 2)
                    if i//4 < j//4 and rng.random() < .37}
        elif family == 4:
            arcs = {(i, i+1) for i in range(n-1)}
            arcs |= {(i, j) for i, j in combinations(range(n), 2) if rng.random() < .09}
        else:
            arcs = {(i, j) for i, j in product(range(n-1), repeat=2) if rng.random() < .15}
        p = (.2, .45, .8, 1.0)[(seed//6) % 4]
        edges = {(shuffled[i], shuffled[j]): rng.choice(LABELS) if rng.random() < p else None
                 for i, j in sorted(arcs)}
        yield f"seed-{seed}", n, edges


def source(n, edges):
    def quote(text):
        return json.dumps(text, ensure_ascii=False)
    nodes = [f"n{i:03d}" for i in range(n)]
    lines = ['title "Test & inspect <routes>"']
    for i, node in enumerate(nodes):
        text = node + ("\nβ / 回" if i % 7 == 0 else "") + ("x"*39 if i % 11 == 0 else "")
        lines.append(f"node {node} {quote(text)}")
    expected = {(nodes[u], nodes[v]): text for (u, v), text in edges.items()}
    for (a, b), text in sorted(expected.items()):
        lines.append(f"{a} -> {b}" + (f" {quote(text)}" if text else ""))
    return "\n".join(lines) + "\n", expected


def key(tag):
    return tag.attrib["data-from"], tag.attrib["data-to"]


def bounds(group):
    rect = group.find(NS + "rect")
    return [int(rect.attrib[k]) for k in ("x", "y", "width", "height")]


def boxes(svg, report, ids, paths, expected, totals):
    """Check the SVG itself, then require identical JSON bounds and full text."""
    w, h = int(svg.attrib["width"]), int(svg.attrib["height"])
    assert report["canvas"] == {"width": w, "height": h}
    assert not any("transform" in el.attrib for el in svg.iter())
    rects = {}
    captions = {}
    for group in svg.iter(NS + "g"):
        kind = group.get("class")
        if kind not in ("node", "edge-label"):
            continue
        name = group.attrib["data-id"] if kind == "node" else key(group)
        assert name not in rects, ("duplicate", name)
        x, y, a, b = bounds(group)
        assert 0 <= x < x+a <= w and 0 <= y < y+b <= h, (name, (x,y,a,b), w, h)
        rects[name] = [x,y,a,b]
        if kind == "edge-label":
            text = group.findtext(NS + "title")
            assert text == expected[name]
            lines = group.findall(NS + "text")
            visible = "".join(t.text or "" for t in lines)
            assert visible == text.replace("\n", "").replace("\t", "    "), (name, visible, text)
            captions[name] = {"text": text, "bounds": rects[name]}
    assert set(captions) == {edge for edge, text in expected.items() if text}
    assert set(rects) == set(captions) | set(ids)
    assert report["edge_labels"] == [captions.get(edge) for edge in paths]
    assert all(rects[n["id"]] == n["bounds"] for n in report["nodes"])
    # Sweep in screen x. Compare only boxes with overlapping horizontal spans.
    active = []
    for name, (x, y, a, b) in sorted(rects.items(), key=lambda entry: entry[1][0]):
        active = [item for item in active if item[0] > x]
        for _, lo, hi, other in active:
            assert y+b <= lo or y >= hi, ("overlap", name, rects[name], other, rects[other])
        active.append((x+a, y, y+b, name))
    totals["labels"] += len(captions)
    totals["nodes"] += len(ids)
    totals["unlabeled_edges"] += len(expected) - len(captions)
    return rects


def cubic_runs(d, project):
    """Yield each cubic in (transverse position, increasing depth) coordinates."""
    current = None
    for op, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", d):
        values = list(map(int, args.replace(",", " ").split()))
        if op == "M":
            current = tuple(values)
        elif op in ("V", "H"):
            dest = (current[0], values[0]) if op == "V" else (values[0], current[1])
            (x, a), (y, b) = project(*current), project(*dest)
            assert x == y and a < b, ("connector", op, current, dest)
            current = dest
        else:
            assert op == "C" and len(values) == 6, (op, d)
            x, a = project(*current)
            u, b = project(*values[:2])
            v, c = project(*values[2:4])
            current = tuple(values[4:])
            y, z = project(*current)
            assert x == u and y == v and a < b == c < z and abs(a+z-2*b) <= 1, d
            yield (a, b, z), x, y


def verify(raw, report, expected, direction, passes, totals):
    assert report["direction"] == direction
    if passes == 0:
        assert report["crossings_before"] == report["crossings_after"]
    svg = ET.fromstring(raw)
    ids = [n["id"] for n in report["nodes"]]
    paths = {(ids[p[0]], ids[p[-1]]): p for p in report["paths"]}
    assert list(paths) == sorted(expected) and len(paths) == len(report["paths"])
    rects = boxes(svg, report, ids, paths, expected, totals)
    sign = 1 if direction in ("tb", "lr") else -1

    def project(x, y):
        return (x, sign*y) if direction in ("tb", "bt") else (y, sign*x)

    def spans(name):
        x, y, w, h = rects[name]
        (a, u), (b, v) = project(x, y), project(x+w, y+h)
        return a, b, min(u,v), max(u,v)

    # Locate rank gaps from real SVG node boxes. No label slot indices from the
    # implementation are used to infer whether a corridor has one or two curves.
    positions = {}
    low, high = [], []
    for r, row in enumerate(report["layers"]):
        ranks = [spans(ids[i]) for i in row if i < len(ids)]
        low.append(min(box[2] for box in ranks))
        high.append(max(box[3] for box in ranks))
        if r:
            assert high[r-1] < low[r]
        for i, vertex in enumerate(row):
            positions[vertex] = r, i

    def corridor(u, v):
        r = bisect_right(low, u) - 1
        assert 0 <= r < len(low)-1 and high[r] <= u < v <= low[r+1], (r, u, v)
        return r

    tags = defaultdict(dict)
    bands = defaultdict(dict)
    seen = set()
    for tag in svg.iter(NS + "path"):
        if tag.get("class") != "edge":
            continue
        edge, d = key(tag), tag.attrib["d"]
        assert edge not in seen
        seen.add(edge)
        path = paths[edge]
        start, finish = positions[path[0]][0], positions[path[-1]][0]
        if start == finish:
            assert "C" not in d and "Q" in d
            totals["internal_edges"] += 1
            totals["self_loops"] += path[0] == path[-1]
            continue
        assert finish-start == len(path)-1
        totals["long_edges"] += len(path) > 2
        if expected[edge]:
            left, right, lo, hi = spans(edge)
            r = corridor(lo, hi)
            assert start <= r < finish
            tags[r][edge] = left, right, lo, hi
        fragments = defaultdict(list)
        for depth, x, y in cubic_runs(d, project):
            fragments[corridor(depth[0], depth[2])].append((depth, x, y))
        assert list(fragments) == list(range(start, finish)), (edge, path, fragments)
        for i, (a, b) in enumerate(zip(path, path[1:])):
            r = start + i
            assert positions[a][0] == r and positions[b][0] == r+1
            bands[r][edge] = fragments[r], positions[a][1], positions[b][1]
    assert seen == set(expected)

    crossings = 0
    for r, band in bands.items():
        pieces = 2 if tags[r] else 1
        totals["split_corridors" if pieces == 2 else "plain_corridors"] += 1
        controls = None
        coordinates = {}
        slots = set()
        for edge, (curves, original_a, original_b) in band.items():
            assert len(curves) == pieces, (edge, r, pieces, curves)
            depths = [c[0] for c in curves]
            if controls is None:
                controls = depths
            assert controls == depths, ("unequal depth controls", edge)
            if pieces == 2:
                via = curves[0][2]
                assert via == curves[1][1] and via not in slots
                slots.add(via)
                low_slot, high_slot = depths[0][2], depths[1][0]
                assert low_slot < high_slot
                for owner, (left, right, a, b) in tags[r].items():
                    if edge == owner:
                        assert 2*via == left+right and low_slot <= a < b <= high_slot
                    else:
                        assert via < left or via > right, ("slot crosses caption", edge, owner)
                totals["split_segments"] += 1
            totals["cubics"] += pieces
            coordinates[edge] = [curves[0][1]] + [c[2] for c in curves], original_a, original_b

        # Common depth controls and axial tangents make a strict endpoint
        # inversion equivalent to exactly one crossing of the two cubics.
        # Compare each pair against its unsplit screen-space endpoints AND its
        # discrete layer positions. This rules out compensating extra crossings.
        for (edge, (a, p, q)), (other, (b, u, v)) in combinations(coordinates.items(), 2):
            gaps = [x-y for x, y in zip(a,b)]
            actual = sum(x*y < 0 for x,y in zip(gaps, gaps[1:]))
            straight = int(gaps[0]*gaps[-1] < 0)
            expected_count = int((p-u)*(q-v) < 0)
            assert actual == straight == expected_count, ("inversion", r, edge, other, a, b, p,q,u,v)
            crossings += actual
        totals["pairs"] += len(band)*(len(band)-1)//2
    assert crossings == report["crossings_after"], (crossings, report["crossings_after"])
    totals["crossings"] += crossings
    totals["files"] += 1


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled. Run without -O.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path, default=HERE.parent / "rankline")
    parser.add_argument("--case")
    parser.add_argument("--spacing", choices=("compact", "normal", "roomy"), default="normal")
    parser.add_argument("--show", action="store_true", help="print the selected graph and exit")
    args = parser.parse_args()
    totals = Counter()
    with tempfile.TemporaryDirectory(prefix="rankline-audit-") as folder:
        report = Path(folder) / "layout.json"
        for name, n, edges in cases():
            if args.case and args.case != name:
                continue
            text, expected = source(n, edges)
            if args.show:
                print(text, end="")
                return
            for passes in (0, 8):
                baseline = None
                for direction in DIRECTIONS:
                    command = [args.binary.resolve(), "--direction", direction,
                               "--passes", str(passes), "--spacing", args.spacing, "--report", report]
                    try:
                        svg = subprocess.check_output(command, input=text.encode(), timeout=10)
                        data = json.loads(report.read_bytes())
                        verify(svg, data, expected, direction, passes, totals)
                        layout = [data[k] for k in ("components", "paths", "layers",
                                                    "crossings_before", "crossings_after", "optimal")]
                        if baseline is None:
                            baseline = layout
                        assert layout == baseline, "direction changed layout"
                    except Exception as exc:
                        raise AssertionError(f"{name} --direction {direction} --passes {passes}: {exc}") from exc
            totals["graphs"] += 1
    if not totals["graphs"]:
        parser.error("unknown case")
    print(json.dumps(dict(totals), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
