"""Check paired movement limits, reports and witnesses through the public CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "rankline"
REVERSED, MOVES = "--max-reversed-pairs", "--max-layer-moves"
BOTH = ("--compare-view", "both")
MAX = 2**64 - 1


def positions(layout):
    ids = [n["id"] for n in layout["nodes"]]
    return {ids[i]: (layer, slot) for layer, row in enumerate(layout["layers"])
            for slot, i in enumerate(row) if i < len(ids)}


class MovementChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.old, self.new, self.report = (self.folder / p for p in ("old", "new", "checks.json"))
        self.old.write_bytes((ROOT / "examples/lanes.rank").read_bytes())
        self.new.write_bytes((ROOT / "examples/lanes-next.rank").read_bytes())
        self.inputs = (self.new, "--compare", self.old)
        self.args = (*self.inputs, *BOTH, "--check")

    def cli(self, *args, status=0, stderr=subprocess.PIPE):
        p = subprocess.run([BINARY, *args], cwd=self.folder, input=b"", timeout=10,
                           stdout=subprocess.PIPE, stderr=stderr)
        self.assertEqual(p.returncode, status, (args, (p.stderr or b"")[:500]))
        self.assertFalse(p.stdout)
        if p.stderr is not None:
            self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        return p.stderr

    def witness(self, doc):
        item = doc["checks"]["reversal_witness"]
        self.assertEqual(set(item), {"first", "second", "before_layer", "after_layer"})
        a, b = item["first"], item["second"]
        before, after = [positions(p["layout"]) for p in doc["panels"]]
        self.assertEqual(before[a][0], item["before_layer"])
        self.assertEqual(before[b][0], item["before_layer"])
        self.assertEqual(after[a][0], item["after_layer"])
        self.assertEqual(after[b][0], item["after_layer"])
        self.assertLess(before[a][1], before[b][1])
        self.assertGreater(after[a][1], after[b][1])

    def check(self, *opts, reversed_limit=None, move_limit=None, panels=(True, True),
              failed=()):
        flags = []
        expected = {"passed": all(panels) and not failed}
        for flag, value in [(REVERSED, reversed_limit), (MOVES, move_limit)]:
            if value is not None:
                flags.extend([flag, str(value)])
                expected[flag[2:].replace("-", "_")] = value
        self.report.write_bytes(b"old report")
        err = self.cli(*self.args, *opts, *flags, "--report", self.report,
                       status=0 if expected["passed"] else 3)
        doc = json.loads(self.report.read_bytes())
        self.assertEqual(tuple(p["layout"]["checks"]["passed"] for p in doc["panels"]), panels)
        if REVERSED in failed:
            self.witness(doc)
            expected["reversal_witness"] = doc["checks"]["reversal_witness"]
        self.assertEqual(doc["checks"], expected)
        for flag in (REVERSED, MOVES, "--max-crossings", "--unchanged"):
            self.assertEqual(err.count(flag.encode()), int(flag in failed), err)
        if "--stats" in opts:
            self.assertIn(b"before", err)
            self.assertIn(b"after", err)
            self.assertIn(b"pairs reversed", err)
        return doc

    def test_inclusive_bounds(self):
        ref = self.check()
        movement = ref["order_comparison"]
        self.assertEqual((movement["inversions"], len(movement["moved_layers"])), (3, 7))
        for rev, moves, failed in [(3, None, ()), (None, 7, ()), (3, 7, ()), (MAX, MAX, ()),
                                   (2, 7, (REVERSED,)), (3, 6, (MOVES,)), (0, 0, (REVERSED, MOVES))]:
            with self.subTest(reversed=rev, moves=moves):
                doc = self.check("--stats", reversed_limit=rev, move_limit=moves, failed=failed)
                self.assertEqual(doc["order_comparison"], movement)
                self.assertEqual(doc["panels"], ref["panels"])
        self.cli(*self.args, MOVES, "6", status=3)
        self.cli(*self.args, REVERSED, "3")
        self.new.write_bytes(self.old.read_bytes())
        self.check(reversed_limit=0, move_limit=0)

    def test_local_and_global_failures(self):
        aligned = self.check("--align-order", reversed_limit=0, move_limit=7)
        self.assertEqual(aligned["order_comparison"]["inversions"], 0)
        self.check("--align-order", "--max-crossings", "0", reversed_limit=0, move_limit=7,
                   panels=(True, False), failed=("--max-crossings",))
        self.check("--align-order", "--max-crossings", "0", move_limit=6,
                   panels=(True, False), failed=("--max-crossings", MOVES))
        self.check("--unchanged", reversed_limit=2, panels=(False, False),
                   failed=("--unchanged", REVERSED))

    def test_witness_uses_original_ids(self):
        ids = ['01 "quote" \\', 'bay #2 Δ', 'Ω']
        for target, names in [(self.old, ids), (self.new, ids[::-1])]:
            lines = [f"s -> {v} -> {json.dumps(name, ensure_ascii=False)}"
                     for v, name in zip("abc", names)]
            target.write_bytes("\n".join(lines).encode())
        doc = self.check(reversed_limit=0, move_limit=0, failed=(REVERSED,))
        self.assertIn(doc["checks"]["reversal_witness"]["first"], ids)
        original = self.report.read_bytes()
        self.new.write_bytes(b"\n".join(reversed(self.new.read_bytes().splitlines())))
        self.check(reversed_limit=0, move_limit=0, failed=(REVERSED,))
        self.assertEqual(self.report.read_bytes(), original)

    def test_usage(self):
        for flag in (REVERSED, MOVES):
            for args in [(*self.inputs, *BOTH), (*self.inputs, "--check"), (self.new, "--check", *BOTH),
                         (*self.inputs, "--check", "--compare-view", "before"),
                         (*self.inputs, "--check", "--compare-view", "after"),
                         (*self.args, flag, "1")]:
                self.cli(*args, flag, "1", status=2)
            self.cli(*self.args, flag, status=2)
            for bad in ("", "-1", "1.5", "1x", str(MAX+1)):
                self.cli(*self.args, flag, bad, status=2)

    def test_output_guards(self):
        self.report.write_bytes(b"keep this")
        alias = self.folder / "link"
        os.link(self.old, alias)
        args = (*self.args, REVERSED, "0")
        saved = {p: p.read_bytes() for p in self.folder.iterdir()}
        for path in (alias, self.new):
            self.cli(*args, "--report", path, status=1)
        with alias.open("ab") as err:
            self.cli(*args, "--report", self.report, status=1, stderr=err)
        self.assertEqual({p: p.read_bytes() for p in self.folder.iterdir()}, saved)
        self.new.write_bytes(b"a ->")
        self.cli(*args, "--report", self.report, status=1)
        self.assertEqual(self.report.read_bytes(), b"keep this")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
