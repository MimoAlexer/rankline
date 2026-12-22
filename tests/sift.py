"""Check block sifting against independently counted segment inversions."""

from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
REPORT = ("--output-format", "report", "--explain-crossings")
PLATEAU = "au ax ay bv by cw cx dy ey fy gy hy"
VALLEY = "av aw ax bt bx by cu cv cz"


def graph(edges):
    return "\n".join(f"{a}->{b}" for a, b in sorted(edges)).encode()


def chain(ids):
    return list(zip(ids, ids[1:]))


def flags(pairs):
    return [arg for a, b in pairs for arg in ("--before", a, b)]


def scores(rows, paths):
    """Count strict inversions on each boundary, ignoring internal SCC edges."""
    pos = {v: (r, i) for r, row in enumerate(rows) for i, v in enumerate(row)}
    bands = [[] for _ in rows[1:]]
    for path in paths:
        for a, b in zip(path, path[1:]):
            r, x = pos[a]
            s, y = pos[b]
            if s != r:
                assert s == r + 1
                bands[r].append((x, y))
    return [sum((x-u)*(y-v) < 0 for (x, y), (u, v) in combinations(band, 2))
            for band in bands]


def canonical(rows, components, rules):
    """Choose the least available block, treating each routing vertex as a singleton."""
    block = {v: tuple(group) for group in components for v in group}
    initial = []
    for row in rows:
        pending = {block.get(v, (v,)) for v in row}
        ordered = []
        while pending:
            locked = {block[b] for a, b in rules if block[a] in pending and block[a] != block[b]}
            choice = min(pending - locked)
            ordered.extend(choice)
            pending.remove(choice)
        initial.append(ordered)
    return initial


class Sift(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        if status == 2:
            self.assertTrue(p.stderr.strip())
        return p.stdout

    def verify(self, data, pairs=(), *, radii=(1, 2, 24), passes=8, budget=0, shuffle=False):
        args = (*REPORT, "--passes", str(passes), "--exact-budget", str(budget))
        raw = self.call(data, *args, *flags(pairs))
        base = json.loads(raw)
        self.assertNotIn("sifting", base)
        ids = [node["id"] for node in base["nodes"]]
        rules = sorted({(ids.index(a), ids.index(b)) for a, b in pairs})
        rows, paths = base["layers"], base["paths"]
        initial = canonical(rows, base["components"], rules)
        before = scores(initial, paths)
        previous = sum(scores(rows, paths))
        self.assertEqual(previous, base["crossings_after"])
        self.assertLessEqual(previous, sum(before))
        if not passes:
            self.assertEqual(rows, initial)
        results = {}
        for radius in radii:
            opts = (*args, "--sift", str(radius))
            out = self.call(data, *opts, *flags(pairs))
            if not radius:
                self.assertEqual(out, raw)
                continue
            if shuffle:
                lines = data.splitlines()
                random.Random(1440 + radius).shuffle(lines)
                other = self.call(b"\n".join(lines), *flags(reversed(pairs)), *opts)
                self.assertEqual(other, out)
            doc = json.loads(out)
            final = doc["layers"]
            self.assertEqual([v["id"] for v in doc["nodes"]], ids)
            self.assertEqual(doc["paths"], paths)
            self.assertEqual(doc["components"], base["components"])
            self.assertEqual(list(map(sorted, final)), list(map(sorted, initial)))
            pos = {v: (r, i) for r, row in enumerate(final) for i, v in enumerate(row)}
            for group in doc["components"]:
                rank, index = pos[min(group)]
                self.assertEqual(final[rank][index:index+len(group)], sorted(group))
            if rules:
                self.assertEqual(doc["initial_layers"], initial)
                self.assertEqual(doc["precedence"], list(map(list, rules)))
                for a, b in rules:
                    self.assertEqual(pos[a][0], pos[b][0])
                    self.assertLess(pos[a][1], pos[b][1])
            after = scores(final, paths)
            self.assertEqual(doc["crossings_before"], sum(before))
            self.assertEqual(doc["crossings_after"], sum(after))
            details = doc["crossing_details"]["boundaries"]
            self.assertEqual([(b["before"], b["after"]) for b in details], list(zip(before, after)))
            removed = previous - sum(after)
            info = doc.pop("sifting")
            self.assertEqual(set(info), {"radius", "trials", "moves", "crossings_before",
                                         "crossings_removed"})
            self.assertTrue(all(type(v) is int and v >= 0 for v in info.values()))
            self.assertEqual((info["radius"], info["crossings_before"], info["crossings_removed"]),
                             (radius, previous, removed))
            self.assertLessEqual(info["moves"], info["trials"])
            self.assertLessEqual(info["moves"], removed)  # Each move saves at least one.
            self.assertEqual(bool(info["moves"]), bool(removed))
            if not passes or base["optimal"] or not previous:
                self.assertEqual(info["trials"], 0)
            if not removed:
                self.assertEqual(doc, base)
            results[radius] = (sum(after), info, final)
        return results

    def test_neutral_prefix_and_scc_blocks(self):
        rules = chain("uvwxy")
        for extra in ("", " ak ka cl lc"):
            data = graph((PLATEAU + extra).split())
            result = self.verify(data, rules, radii=(0, 1, 2, 24), shuffle=True)
            self.assertEqual([result[i][0] for i in (1, 2, 24)], [7, 6, 6])
            self.assertEqual(result[2][1]["moves"], 1)
            self.assertEqual(result[2][2][0][0], 2)  # c passes b and the whole a block.
            blocked = self.verify(data, rules + [("a", "c")], radii=(24,))
            self.assertEqual(blocked[24][0], 7)
        args = ("--check", "--max-crossings", "6", *flags(rules))
        self.call(graph(PLATEAU.split()), *args, status=3)
        self.call(graph(PLATEAU.split()), *args, "--sift", "2")

    def test_negative_prefix(self):
        # All three barycenters tie. Moving c one slot left costs a crossing
        # (12 to 13), but its second step saves two (13 to 11).
        for flip in (False, True):
            edges = [e[::-1] if flip else e for e in VALLEY.split()]
            result = self.verify(graph(edges), chain("tuvwxyz"), radii=(1, 2))
            self.assertEqual((result[1][0], result[2][0]), (12, 11))

    def test_skips(self):
        self.verify(graph(VALLEY.split()), chain("tuvwxyz"), passes=0)
        self.verify(graph(["ay", "bx"]), radii=(0, 24))
        exact = self.verify(graph(VALLEY.split()), chain("tuvwxyz"), budget=250000)
        self.assertEqual(exact[24][0], 11)
        self.assertEqual(exact[24][1]["trials"], 0)

    def test_seeded_sccs_and_routing_vertices(self):
        for seed in range(12):
            rng = random.Random(1440 + seed)
            a, b, c = [[prefix + str(i) for i in range(5)] for prefix in "abc"]
            edges = set(zip(a, b)) | set(zip(b, c))
            edges.update({("a1", "x"), ("x", "a1"), ("b2", "y"), ("y", "b2"),
                          ("x", "c1"), ("y", "c4"), ("a0", "c3"), ("b0", "b0")})
            for left, right in [(a+["x"], b+["y"]), (b+["y"], c), (a, c)]:
                edges.update(e for e in product(left, right) if rng.random() < .24)
            rules = [("x", "a0"), ("b4", "y"), ("c3", "c1")] if seed % 2 else []
            with self.subTest(seed=seed):
                self.verify(graph(edges), rules, radii=(2, 7), shuffle=seed < 3)

    def test_usage(self):
        for args in [(), ("-1",), ("25",), ("1.5",), ("nan",), ("1", "--sift", "1")]:
            self.call(b"a->b", "--sift", *args, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
