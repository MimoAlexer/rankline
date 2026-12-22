"""Black-box crossing minima for disconnected graphs. Run with ./rankline as argument."""

from itertools import chain, combinations, permutations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"

# Each row lists space-separated SCC blocks. Letters within a block represent
# members whose ascending global ID order is fixed. Each edge is a letter pair.
TRAP = (("a b c", "d e f"), "ad ae af be cd")
SQUARE = (("a b", "c d"), "ac ad bc bd")
FIXED = (("ac", "bd"), "ac ca bd db ad cb")
BYPASS = (("a b", "c d", "e f", "g"), "ac ad bd ce cf df eg fg ag be")
MIXED = (("ac b", "de f", "gh"), "ac ca de ed gh hg ad cf bf dg eh fg ah bg")
LOOP = (("a",), "aa")
ISOLATE = (("a",), "")
# A connected 6-by-6 component too large for the bounded exact search.
WIDE = (("a b c d e f", "g h i j k l"), "ag ah bh bi ci cj dj dk ek el fl fg")


def fixture(parts, order):
    vertices = [(i, v) for i, (rows, _) in enumerate(parts)
                for v in sorted("".join(rows).replace(" ", ""))]
    n = len(vertices)
    if order == "interleave":
        vertices.sort(key=lambda item: item[1])
    elif isinstance(order, int):
        random.Random(order).shuffle(vertices)
    mapping = dict(zip(vertices, order if isinstance(order, list) else range(n)))
    owner = {v: i for (i, _), v in mapping.items()}
    rows = [[] for _ in range(max(len(ranks) for ranks, _ in parts))]
    arcs = []
    for i, (ranks, edges) in enumerate(parts):
        for r, rank in enumerate(ranks):
            for group in rank.split():
                rows[r].append(sorted(mapping[i, name] for name in group))
        arcs.extend((mapping[i, a], mapping[i, b]) for a, b in edges.split())

    # Compute the zero-pass order and global routing IDs before splitting into
    # components. Long edges from different components interleave in arc order.
    components = sorted(chain.from_iterable(rows))
    rank = {v: r for r, row in enumerate(rows) for group in row for v in group}
    paths = []
    lines = [f"node n{i:02d}" for i in range(n)]
    for u, v in sorted(arcs):
        lines.append(f"n{u:02d} -> n{v:02d}")
        path = [u]
        for r in range(rank[u] + 1, rank[v]):
            dummy = len(owner)
            owner[dummy] = owner[u]
            rows[r].append([dummy])
            path.append(dummy)
        paths.append(path + [v])
    for row in rows:
        row.sort()
    return lines, components, rows, paths, owner


def flatten(blocks):
    return list(chain.from_iterable(blocks))


def score(layers, paths):
    position = {v: (r, i) for r, row in enumerate(layers) for i, v in enumerate(row)}
    bands = [[] for _ in layers]
    for path in paths:
        for u, v in zip(path, path[1:]):
            r, x = position[u]
            s, y = position[v]
            if r != s:
                bands[r].append((x, y))
    return sum((x - a) * (y - b) < 0
               for band in bands for (x, y), (a, b) in combinations(band, 2))


def brute_force(rows, paths, owner):
    # Deleting the other parts preserves all crossings internal to a part.
    # Concatenating the optimal parts in a common order realizes the sum.
    total = 0
    for i in sorted(set(owner.values())):
        local = [path for path in paths if owner[path[0]] == i]
        choices = [list(map(flatten, permutations(g for g in row if owner[g[0]] == i)))
                   for row in rows]
        total += min(score(layers, local) for layers in product(*choices))
    return total


class Disconnected(unittest.TestCase):
    def call(self, lines, *args, status=0):
        result = subprocess.run([BINARY, *args], input=("\n".join(lines) + "\n").encode(),
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, status, (args, result.stderr[:500]))
        if status:
            self.assertIn(b"--max-crossings", result.stderr)
            self.assertEqual(result.stdout, b"")
        return result.stdout

    def exercise(self, parts, order=None, exact=True):
        lines, components, rows, paths, owner = fixture(parts, order)
        canonical = list(map(flatten, rows))
        before = score(canonical, paths)
        optimum = brute_force(rows, paths, owner) if exact else None
        previous = before
        report = ("--output-format", "report")
        for passes in (0, 1, 2, 8, 24):
            raw = self.call(lines, *report, "--passes", str(passes))
            doc = json.loads(raw)
            self.assertEqual(doc["components"], components)
            self.assertEqual(doc["paths"], paths)
            actual = doc["layers"]
            self.assertEqual(list(map(sorted, actual)), list(map(sorted, canonical)))
            for layer, blocks in zip(actual, rows):
                for group in blocks:
                    start = layer.index(group[0])
                    self.assertEqual(layer[start:start+len(group)], group)
            after = score(actual, paths)
            self.assertEqual((doc["crossings_before"], doc["crossings_after"]), (before, after))
            self.assertLessEqual(after, previous, f"regressed at --passes {passes}")
            previous = after
            if passes == 0:
                self.assertEqual(actual, canonical)
                self.assertIs(doc["optimal"], before == 0)
            elif exact:
                self.assertEqual(after, optimum)
                self.assertIs(doc["optimal"], True)
            if passes == 8:
                shuffled = lines + [lines[-1]]
                random.Random(42).shuffle(shuffled)
                self.assertEqual(self.call(shuffled, *report), raw)
                self.assertEqual(self.call(shuffled), self.call(lines))
        return before, previous

    def test_two_copies(self):
        parts = (TRAP, TRAP)
        self.assertEqual(self.exercise(parts), (8, 0))
        lines = fixture(parts, None)[0]
        check = ("--check", "--max-crossings", "0")
        self.assertEqual(self.call(lines, *check), b"")
        self.call(lines, *check, "--passes", "0", status=3)

    def test_sum_of_nonzero_minima(self):
        parts = (SQUARE,) * 3
        ids = [0, 1, 10, 11, 2, 3, 8, 9, 4, 5, 6, 7]
        self.assertEqual(self.exercise(parts, ids), (51, 3))
        lines = fixture(parts, ids)[0]
        self.assertEqual(self.call(lines, "--check", "--max-crossings", "3"), b"")
        self.call(lines, "--check", "--max-crossings", "2", status=3)

    def test_interleaved_ids(self):
        parts = (TRAP, FIXED, BYPASS, MIXED, LOOP, ISOLATE)
        for order in ("interleave", 0, 1, 2, 3, 8, 19, 37, 81):
            with self.subTest(order=order):
                self.exercise(parts, order)

    def test_monotonicity_beyond_exact_budget(self):
        self.exercise((WIDE, MIXED, TRAP, SQUARE), "interleave", exact=False)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
