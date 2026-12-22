"""Black-box checks for Rankline. Uses only Python's standard library.

Run: python3 tests/oracle.py ./rankline
Reproduce a random case directly: python3 tests/oracle.py ./rankline --seed 123 --cases 1
"""

import argparse
from itertools import chain, combinations, permutations, product
import json
from pathlib import Path
import random
import subprocess
import tempfile
import xml.etree.ElementTree as ET


SVG = "{http://www.w3.org/2000/svg}"


def expect(field, actual, wanted):
    if actual != wanted:
        raise AssertionError(f"{field}: got {actual!r}, expected {wanted!r}")


def fixtures():
    # Columns: case name, IDs, arcs, known (before, after), optional labels.
    yield "reverse matching", "abcdeuvwxy", zip("abcde", "yxwvu"), (10, 0), {}
    yield "biclique", "abcwxyz", product("abc", "wxyz"), (18, 18), {}
    yield "shared endpoints", "abcdefg", "ad bd cd de df dg".split(), (0, 0), {}
    yield "fixed SCC order", "abcd", "ac ca bd db ad cb".split(), (1, 1), {}
    yield "interleaved SCCs", "abcdefgh", "ad da aa bc ce ef fc af dg gh".split(), None, {}
    yield "bypasses", "abcdef", "ab bc cd de ef ae af bf ad cf".split(), None, {}
    yield "islands", "abcdefg", "aa cb bc ee".split(), (0, 0), {}
    labels = {"_p": 'Δ <script> & " \' \\ #', "t.0": "指標", "v-1": "指標"}
    yield "literal XML", list(labels), [("_p", "t.0"), ("_p", "v-1")], (0, 0), labels


def exhaustive4():
    """All 2^12 directed graphs on four labeled vertices without self-loops."""
    arcs = list(permutations("abcd", 2))
    for mask in range(1 << len(arcs)):
        edges = [pair for i, pair in enumerate(arcs) if mask & (1 << i)]
        yield f"4-node mask {mask:03x}", "abcd", edges, None, {}


def generated(seed):
    """Vary density and the probability of back edges, including DAG-only cases."""
    rng = random.Random(seed)
    ids = [f"n{i}" for i in range(rng.randint(1, 15))]
    rng.shuffle(ids)
    forward = rng.choice((0.1, 0.25, 0.55, 0.85))
    backward = (0.0, 0.03, 0.18)[seed % 3]
    edges = [(u, v) for i, u in enumerate(ids) for j, v in enumerate(ids)
             if rng.random() < (forward if i < j else backward)]
    return f"seed {seed}", ids, edges, None, {}


def reference(n, edges):
    """Small-graph oracle: transitive closure, relaxation, explicit edge expansion."""
    reach = [{i} for i in range(n)]
    for u, v in edges:
        reach[u].add(v)
    for via in range(n):
        for row in reach:
            if via in row:
                row.update(reach[via])

    # Mutually reachable vertices have the same least reachable SCC member.
    root = [min(v for v in reach[u] if u in reach[v]) for u in range(n)]
    components = [[u for u in range(n) if root[u] == r] for r in sorted(set(root))]
    rank = [0] * n
    for _ in components:
        for u, v in edges:
            a, b = root[u], root[v]
            if a != b:
                rank[b] = max(rank[b], rank[a] + 1)

    initial = [[] for _ in range(max(rank) + 1)]
    for group in components:
        initial[rank[group[0]]].extend(group)
    paths = []
    dummy = n
    for u, v in edges:
        path = [u]
        for layer in range(rank[root[u]] + 1, rank[root[v]]):
            initial[layer].append(dummy)
            path.append(dummy)
            dummy += 1
        paths.append(path + [v])
    return components, initial, paths


def crossings(layers, paths):
    """Directly compare every pair of segments between the same two ranks."""
    pos = {v: (i, j) for i, layer in enumerate(layers) for j, v in enumerate(layer)}
    bands = [[] for _ in layers]
    for path in paths:
        for u, v in zip(path, path[1:]):
            i, x = pos[u]
            j, y = pos[v]
            if i != j:
                expect("downward segment", j, i + 1)
                bands[i].append((x, y))
    return sum((x - X) * (y - Y) < 0
               for band in bands for (x, y), (X, Y) in combinations(band, 2))


def minimum4(components, layers, paths):
    """Enumerate every legal order for a four-node graph, including dummies."""
    blocks = {group[0]: group for group in components}

    def orders(row):
        choices = [blocks[v] if v < 4 else [v] for v in row if v in blocks or v >= 4]
        for order in permutations(choices):
            yield list(chain.from_iterable(order))

    return min(crossings(rows, paths) for rows in product(*map(orders, layers)))


def check_svg(data, labels, edges, layers):
    svg = ET.fromstring(data)
    expect("root element", svg.tag, SVG + "svg")
    nodes = [g for g in svg.iter(SVG + "g") if "node" in g.get("class", "").split()]
    paths = [p for p in svg.iter(SVG + "path") if "edge" in p.get("class", "").split()]
    expect("SVG nodes", sorted(g.attrib["data-id"] for g in nodes), sorted(labels))
    expect("SVG edges", sorted((p.attrib["data-from"], p.attrib["data-to"]) for p in paths),
           edges)
    centers = {}
    for g in nodes:
        node_id = g.attrib["data-id"]
        text = "".join(t for el in g.iter(SVG + "text") for t in el.itertext())
        expect(f"SVG label {node_id}", text, labels[node_id])
        rect = g.find(SVG + "rect").attrib
        centers[node_id] = (float(rect["x"]) + float(rect["width"]) / 2,
                            float(rect["y"]) + float(rect["height"]) / 2)
    expect("injected SVG scripts", list(svg.iter(SVG + "script")), [])

    # The visible boxes must independently realize
    # the reported order. Routing vertices have no corresponding node box.
    ids = sorted(labels)
    prev = -float("inf")
    for row in layers:
        xs, ys = zip(*(centers[ids[v]] for v in row if v < len(ids)))
        if min(ys) <= prev or any(a >= b for a, b in zip(xs, xs[1:])):
            raise AssertionError(f"SVG layout differs from row {row}: x={xs}, y={ys}")
        prev = max(ys)


def run_case(binary, directory, case, compare_minimum=False):
    name, ids, edges, known, overrides = case
    ids = sorted(ids)
    labels = {u: overrides.get(u, u) for u in ids}
    edges = sorted({(u, v) for u, v in edges})
    lines = [f"node {u} {json.dumps(label, ensure_ascii=False)}" for u, label in labels.items()]
    lines += [f"{u} -> {v}" for u, v in edges]

    def run(source, *flags):
        report = directory / "layout.json"
        if report.exists():
            report.unlink()
        result = subprocess.run(
            [binary, "--report", str(report), *flags], input=("\n".join(source) + "\n").encode(),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        if result.returncode:
            raise AssertionError(f"exit {result.returncode}: {result.stderr.decode(errors='replace')}")
        return result.stdout, report.read_bytes()

    index = {u: i for i, u in enumerate(ids)}
    components, initial, paths = reference(len(ids), [(index[u], index[v]) for u, v in edges])
    before = crossings(initial, paths)
    svg, report = run(lines)
    data = json.loads(report)
    expect("node ID and label", [(v["id"], v["label"]) for v in data["nodes"]],
           list(labels.items()))
    expect("components", data["components"], components)
    expect("paths", data["paths"], paths)
    layers = data["layers"]
    expect("layer members", list(map(sorted, layers)), list(map(sorted, initial)))
    for group in components:
        row = next(row for row in layers if group[0] in row)
        start = row.index(group[0])
        expect("SCC block", row[start:start + len(group)], group)

    after = crossings(layers, paths)
    expect("crossings", (data["crossings_before"], data["crossings_after"]), (before, after))
    if after > before:
        raise AssertionError(f"crossing count increased from {before} to {after}")
    if known is not None:
        expect("known crossings", (before, after), known)
    if not after or known is not None or compare_minimum:
        expect("optimality certificate", data["optimal"] is True, True)
    check_svg(svg, labels, edges, layers)

    # A fresh process, different line order, and one redundant edge must produce
    # byte-identical artifacts. Explicit passes=8 also exercises the default.
    shuffled = lines + (lines[-1:] if edges else [])
    random.Random(name).shuffle(shuffled)
    svg2, report2 = run(shuffled, "--passes", "8")
    if svg != svg2 or report != report2:
        raise AssertionError(f"shuffling changed SVG={svg != svg2}, report={report != report2}")

    original, baseline = run(lines, "--passes", "0")
    check_svg(original, labels, edges, initial)
    baseline = json.loads(baseline)
    expect("baseline order", baseline["layers"], initial)
    expect("baseline optimality", baseline["optimal"] is (before == 0), True)
    expect("baseline crossings", (baseline["crossings_before"], baseline["crossings_after"]),
           (before, before))

    if compare_minimum:
        expect("exact four-node minimum", after, minimum4(components, initial, paths))
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path, default=Path("./rankline"))
    parser.add_argument("--seed", type=int, default=1700, help="first seed to test")
    parser.add_argument("--cases", type=int, default=120, help="number of random cases")
    parser.add_argument("--exhaustive", action="store_true",
                        help="also test all 4096 loop-free four-node directed graphs")
    args = parser.parse_args()
    if args.cases < 0:
        parser.error("--cases must be nonnegative")
    fixed = list(fixtures())
    seeded = (generated(args.seed + i) for i in range(args.cases))
    extra = exhaustive4() if args.exhaustive else ()
    count = matched = 0
    binary = str(args.binary.resolve())
    with tempfile.TemporaryDirectory(prefix="rankline-") as temp:
        for case in chain(fixed, seeded, extra):
            try:
                exact = count >= len(fixed) + args.cases
                matched += run_case(binary, Path(temp), case, exact)
                count += 1
            except Exception as error:
                raise AssertionError(f"Rankline failed on {case[0]}: {error}") from error
    kinds = f"{len(fixed)} fixed + {args.cases} seeded"
    if args.exhaustive:
        kinds += f" + {count - len(fixed) - args.cases} exhaustive ({matched} optimal)"
    print(f"Oracle passed: {kinds} graphs, {3 * count} CLI runs")


if __name__ == "__main__":
    main()
