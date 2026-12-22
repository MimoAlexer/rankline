"""Independently recount and compare every prefix of Rankline's sifting runs."""

from itertools import combinations, product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
STARTS = "--sift-starts"
REPORT = ("--output-format", "report", "--explain-crossings")
TRAP = "ax ay bx by bz cx"
ZERO = "ax ay az bz cx"
MIXED = "az za bb cy yc ad ae zd zf bd bf ce yf ew we dg di eh fg fh wi ag zh ci bi"


def source(edges):
    return "\n".join(f"{a}->{b}" for a, b in edges.split()).encode()


def scores(rows, paths):
    pos = {v: (r, i) for r, row in enumerate(rows) for i, v in enumerate(row)}
    bands = [[] for _ in rows[1:]]
    for path in paths:
        for a, b in zip(path, path[1:]):
            r, x = pos[a]
            s, y = pos[b]
            if r != s:
                assert s == r+1
                bands[r].append((x, y))
    return [sum((x-u)*(y-v) < 0 for (x, y), (u, v) in combinations(band, 2))
            for band in bands]


def insertions(seed, doc, radius):
    """For the first two seeds, fully reconstruct and score each possible insertion."""
    group = {v: tuple(block) for block in doc["components"] for v in block}
    rows = [row[:] for row in seed]
    total = before = sum(scores(rows, doc["paths"]))
    trials = moves = 0
    for r in [*range(len(rows)), *reversed(range(len(rows)))]:
        blocks = list(dict.fromkeys(group.get(v, (v,)) for v in rows[r]))
        rules = [(a, b) for a, b in doc.get("precedence", []) if a in rows[r]]
        for block in blocks[:]:
            start = blocks.index(block)
            best = (total, 0, start)
            for dest in range(len(blocks)):
                if not 1 <= abs(dest-start) <= radius:
                    continue
                order = blocks[:]
                order.insert(dest, order.pop(start))
                flat = [v for part in order for v in part]
                if any(flat.index(a) > flat.index(b) for a, b in rules):
                    continue
                trials += 1
                trial = rows[:r] + [flat] + rows[r+1:]
                cost = sum(scores(trial, doc["paths"]))
                best = min(best, (cost, abs(dest-start), dest))
            if best[0] < total:
                total = best[0]
                moves += 1
                blocks.insert(best[2], blocks.pop(start))
                rows[r] = [v for part in blocks for v in part]
    return rows, dict(crossings_before=before, crossings_after=total, trials=trials, moves=moves)


class SiftStarts(unittest.TestCase):
    def cli(self, data, *opts, status=0):
        p = subprocess.run([BINARY, *opts], input=data, capture_output=True, timeout=12)
        self.assertEqual(p.returncode, status, (opts, p.stderr[:500]))
        if status or "--check" in opts:
            self.assertFalse(p.stdout)
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        return p.stdout

    def prefixes(self, edges, *opts, radius=12, budget=0, passes=8):
        data = source(edges)
        common = (*REPORT, "--exact-budget", str(budget), "--passes", str(passes), *opts)
        base = json.loads(self.cli(data, *common))
        args = (*common, "--sift", str(radius))
        default = self.cli(data, *args)
        root = {v: block[0] for block in base["components"] for v in block}
        canonical = [sorted(row, key=lambda v: (root.get(v, v), v)) for row in base["layers"]]
        initial = base.get("initial_layers", canonical)
        old = scores(initial, base["paths"])
        self.assertEqual(sum(old), base["crossings_before"])
        self.assertEqual(sum(scores(base["layers"], base["paths"])), base["crossings_after"])
        skip = not passes or base["optimal"]
        refs = [] if skip else [insertions(seed, base, radius) for seed in (base["layers"], initial)]
        previous, history = base, []
        results = []
        for k in range(1, 9):
            raw = self.cli(data, STARTS, str(k), *args)
            if k == 1:
                self.assertEqual(raw, default)
            if k == 8:
                lines = data.splitlines()
                random.Random(151).shuffle(lines)
                self.assertEqual(raw, self.cli(b"\n".join(lines), *args, STARTS, "8"))
            doc = json.loads(raw)
            final = doc["layers"]
            self.assertEqual(doc["paths"], base["paths"])
            self.assertEqual(doc["components"], base["components"])
            self.assertEqual(doc.get("precedence"), base.get("precedence"))
            self.assertEqual(doc.get("initial_layers"), base.get("initial_layers"))
            self.assertEqual(list(map(sorted, final)), list(map(sorted, initial)))
            pos = {v: (r, i) for r, row in enumerate(final) for i, v in enumerate(row)}
            for group in doc["components"]:
                row, i = pos[min(group)]
                self.assertEqual(final[row][i:i+len(group)], sorted(group))
            for a, b in doc.get("precedence", []):
                self.assertEqual(pos[a][0], pos[b][0])
                self.assertLess(pos[a][1], pos[b][1])
            after = scores(final, doc["paths"])
            score = sum(after)
            self.assertEqual(doc["crossings_after"], score)
            counts = doc["crossing_details"]["boundaries"]
            self.assertEqual([(b["before"], b["after"]) for b in counts], list(zip(old, after)))
            self.assertLessEqual(score, previous["crossings_after"])
            if score == previous["crossings_after"]:
                self.assertEqual(final, previous["layers"])
            for field in ("budget", "work", "reserved", "exact_runs", "parts"):
                self.assertEqual(doc["search"][field], base["search"][field])
            if not score:
                self.assertTrue(doc["optimal"])
                self.assertEqual(doc["search"]["proof"], "zero")

            info = doc["sifting"]
            if k == 1:
                runs = [] if skip else [refs[0][1]]
            else:
                runs = info["runs"]
                self.assertEqual(runs[:len(history)], history)
                self.assertEqual(runs[:2], [stats for _, stats in refs[:len(runs)]])
                self.assertLessEqual(len(runs), k)
                if skip:
                    self.assertFalse(runs)
                else:
                    self.assertTrue(runs)
                    self.assertFalse(any(not run["crossings_after"] for run in runs[:-1]))
                    if len(runs) < k:
                        self.assertEqual(runs[-1]["crossings_after"], 0)
            for run in runs:
                self.assertEqual(set(run), {"crossings_before", "crossings_after", "trials", "moves"})
                self.assertTrue(all(type(v) is int and v >= 0 for v in run.values()))
                saved = run["crossings_before"] - run["crossings_after"]
                self.assertLessEqual(run["moves"], min(run["trials"], saved))
                self.assertEqual(bool(run["moves"]), bool(saved))
            winner = None
            if runs:
                costs = [run["crossings_after"] for run in runs]
                self.assertEqual(score, min(costs))
                winner = costs.index(score)+1
                if winner <= 2:
                    self.assertEqual(final, refs[winner-1][0])
            expected = dict(radius=radius, crossings_before=base["crossings_after"],
                            crossings_removed=base["crossings_after"]-score,
                            trials=sum(run["trials"] for run in runs),
                            moves=sum(run["moves"] for run in runs))
            if k > 1:
                expected.update(starts=k, runs=runs, winner=winner)
            self.assertEqual(info, expected)
            previous, history = doc, runs
            results.append(doc)
        return results

    def test_canonical_improvement_and_early_zero(self):
        docs = self.prefixes(TRAP)
        self.assertEqual([d["crossings_after"] for d in docs], [2]+[1]*7)
        self.assertEqual(docs[-1]["sifting"]["winner"], 2)
        zero = self.prefixes(ZERO)
        self.assertEqual([d["crossings_after"] for d in zero], [1]+[0]*7)
        self.assertEqual(len(zero[-1]["sifting"]["runs"]), 2)
        opts = ("--sift", "12", "--exact-budget", "0")
        self.assertEqual(self.cli(source(TRAP), *opts), self.cli(source(TRAP), *opts, STARTS, "1"))
        gate = (*opts, "--check", "--max-crossings", "1")
        self.cli(source(TRAP), *gate, status=3)
        self.cli(source(TRAP), *gate, STARTS, "2")

    def test_skips_and_partial_exact_budget(self):
        for doc in (self.prefixes(TRAP, passes=0), self.prefixes(TRAP, budget=432),
                    self.prefixes("ay bx")):
            self.assertIsNone(doc[-1]["sifting"]["winner"])
        partial = self.prefixes(TRAP + " du dv eu ev", budget=32)
        self.assertEqual(partial[-1]["search"]["work"], 32)
        self.assertEqual(len(partial[-1]["sifting"]["runs"]), 8)

    def test_cycles_virtuals_and_constrained_orders(self):
        opts = ("--before", "c", "z", "--before", "f", "w", "--before", "h", "g")
        docs = self.prefixes(MIXED, *opts, "--direction", "rl", radius=3)
        self.assertTrue(any(len(p) > 2 for p in docs[0]["paths"]))
        self.assertTrue(any(len(c) > 1 for c in docs[0]["components"]))
        for seed in range(4):
            rng = random.Random(1510+seed)
            edges = set("ae bf cg dh ei fj gk hl ai dl".split())
            for left, right in (("abcd", "efgh"), ("efgh", "ijkl"), ("abcd", "ijkl")):
                edges.update(a+b for a, b in product(left, right) if rng.random() < .23)
            with self.subTest(seed=seed):
                self.prefixes(" ".join(sorted(edges)), "--before", "h", "e", radius=seed+1)

    def test_paired_layout(self):
        old, new = source(TRAP), source(ZERO)
        args = (STARTS, "8", "--sift", "12", "--exact-budget", "0", "--geometry", *REPORT)
        singles = [json.loads(self.cli(graph, *args)) for graph in (old, new)]
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)/"baseline.rank"
            base.write_bytes(old)
            pair = json.loads(self.cli(new, "--compare", base, "--compare-view", "both",
                                       "--fit", "933x461", *args))
        self.assertEqual([p["layout"] for p in pair["panels"]], singles)

    def test_invalid_usage(self):
        for opts in [(STARTS, "1"), ("--sift", "0", STARTS, "2"),
                     ("--sift", "3", STARTS), ("--sift", "2", STARTS, "2", STARTS, "2")]:
            self.cli(source(TRAP), *opts, status=2)
        for bad in ("-1", "0", "9", "1.1", "all", "9"*40):
            self.cli(source(TRAP), "--sift", "3", STARTS, bad, status=2)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
