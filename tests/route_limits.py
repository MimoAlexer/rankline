"""Check cost limits and both kinds of disjoint routes at the CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "rankline"
MIN, MAX, NODE = "--min-disjoint", "--max-route-cost", "--min-node-disjoint"
ROUTE = ("--route", "start", "gallery")
WEIGHTED = (*ROUTE, "--weighted")
HARBOR = (ROOT / "examples/harbor.rank").read_bytes()
UINT64 = 2**64 - 1
# All four minimum routes visit hub. Two routes can avoid sharing any link.
HUB = b'''start -> a "11" -> hub "11" -> c "11" -> gallery "11"
start -> b "11" -> hub "11" -> d "11" -> gallery "11"
'''


class RouteLimits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.base = self.folder / "old graph"
        self.report = self.folder / "result.json"
        self.base.write_bytes(HARBOR)

    def cli(self, *args, data=HARBOR, status=0, stderr=subprocess.PIPE):
        p = subprocess.run([BINARY, *args], input=data, cwd=self.folder, timeout=15,
                           stdout=subprocess.PIPE, stderr=stderr)
        self.assertEqual(p.returncode, status, (args, (p.stderr or b"")[:400]))
        self.assertFalse(p.stdout)
        if p.stderr is not None:
            self.assertEqual(bool(p.stderr.strip()), bool(status or "--stats" in args))
        return p.stderr

    def check(self, *args, data=HARBOR, failed=()):
        self.report.write_bytes(b"previous report")
        err = self.cli(*args, "--check", "--report", self.report,
                       data=data, status=3 if failed else 0)
        for flag in (MIN, MAX, NODE):
            self.assertEqual(err.count(flag.encode()), failed.count(flag), err)
        doc = json.loads(self.report.read_bytes())
        self.assertEqual(doc["checks"]["passed"], not failed)
        layouts = [p["layout"] for p in doc["panels"]] if "panels" in doc else [doc]
        for layout in layouts:
            for flag, key in [(MIN, "min_disjoint"), (MAX, "max_route_cost"), (NODE, "min_node_disjoint")]:
                if flag in args:
                    self.assertEqual(layout["checks"][key], int(args[args.index(flag)+1]))
                else:
                    self.assertNotIn(key, layout["checks"])
        return doc

    def test_harbor(self):
        plain = self.check(*ROUTE, MAX, "2")
        self.assertEqual(plain["selection"]["distance"], 2)
        self.assertNotIn("route_analysis", plain)
        self.check(*ROUTE, MAX, "1", failed=(MAX,))
        explained = self.check(*WEIGHTED, "--explain-route")
        self.assertEqual(explained["selection"]["shortest_paths"], "4")
        self.assertEqual(explained["selection"]["distance"], 32)
        doc = self.check(*WEIGHTED, MIN, "1", MAX, "32", "--stats")
        self.assertEqual(doc["route_analysis"], explained["route_analysis"])
        links = doc["route_analysis"]["link_disjoint"]
        self.assertEqual(links["count"], 1)
        self.assertEqual(links["cut"], [{"from": "west", "to": "east"}])
        # Highlighting keeps the slower tunnel on screen but it cannot
        # supply a second minimum-cost route.
        full = self.check(*WEIGHTED, "--highlight", MIN, "2", MAX, "31", failed=(MIN, MAX))
        self.assertEqual(len(full["nodes"]), 9)
        self.assertEqual(full["route_analysis"]["link_disjoint"], links)
        self.cli(*WEIGHTED, "--check", MIN, "1")
        err = self.cli(*WEIGHTED, "--check", MIN, "2", status=3)
        self.assertIn(b'"west" -> "east"', err)

    def test_shared_hub(self):
        doc = self.check(*ROUTE, MIN, "2", "--explain-route", data=HUB)
        self.assertEqual(doc["selection"]["shortest_paths"], "4")
        self.assertEqual(doc["selection"]["distance"], 4)
        links = doc["route_analysis"]["link_disjoint"]
        self.assertEqual((links["count"], len(links["paths"]), len(links["cut"])), (2, 2, 2))
        used = set()
        for path in links["paths"]:
            self.assertEqual(path[::2], ["start", "hub", "gallery"])
            edges = set(zip(path, path[1:]))
            self.assertTrue(used.isdisjoint(edges))
            used.update(edges)
        self.assertEqual(used, {("start", "a"), ("start", "b"), ("a", "hub"), ("b", "hub"),
                                ("hub", "c"), ("hub", "d"), ("c", "gallery"), ("d", "gallery")})
        self.check(*ROUTE, MIN, "3", data=HUB, failed=(MIN,))

    def test_internal_node_gates(self):
        doc = self.check(*ROUTE, MIN, "2", NODE, "2", data=HUB, failed=(NODE,))
        node = doc["route_analysis"]["node_disjoint"]
        self.assertEqual((node["count"], node["cut_nodes"], node["direct_link"]), (1, ["hub"], False))
        self.check(*ROUTE, NODE, "1", data=HUB)
        self.check(*ROUTE, MIN, "3", NODE, "2", MAX, "1", data=HUB, failed=(MIN, NODE, MAX))
        self.check("--route", "start", "start", NODE, "1", data=HUB, failed=(NODE,))
        self.check(*ROUTE, NODE, str(UINT64), data=HUB, failed=(NODE,))
        direct = HUB + b'start -> gallery "44"\n'
        d = self.check(*WEIGHTED, NODE, "2", MIN, "3", data=direct)
        cert = d["route_analysis"]["node_disjoint"]
        self.assertEqual((cert["count"], cert["cut_nodes"], cert["direct_link"]), (2, ["hub"], True))
        self.assertIn(["start", "gallery"], cert["paths"])
        self.base.write_bytes(HUB)
        pair = self.check(*WEIGHTED, "--compare", self.base, "--compare-view", "both",
                          NODE, "2", data=direct, failed=(NODE,))
        self.assertEqual([p["layout"]["checks"]["passed"] for p in pair["panels"]], [False, True])

    def test_zero_and_large_bounds(self):
        query = ("--route", "start", "start", "--weighted")
        same = self.check(*query, MIN, "0", MAX, "0")
        self.assertEqual(same["route_analysis"]["link_disjoint"], dict(count=0, paths=[], cut=[]))
        self.check(*query, MIN, "1", failed=(MIN,))
        big = HUB.replace(b'"11"', b'"1000000000"')
        doc = self.check(*WEIGHTED, MAX, "4000000000", data=big)
        self.assertEqual(doc["selection"]["distance"], 4_000_000_000)
        self.check(*WEIGHTED, MAX, "3999999999", data=big, failed=(MAX,))
        self.check(*WEIGHTED, MIN, str(UINT64), MAX, str(UINT64), data=big, failed=(MIN,))

    def test_pair(self):
        args = (*WEIGHTED, "--compare", self.base, "--compare-view", "both")
        for limit, cost, passed, failed in [(1, 44, [True, True], ()),
                                            (2, 44, [False, True], (MIN,)),
                                            (1, 32, [True, False], (MAX,)),
                                            (2, 32, [False, False], (MIN, MAX)),
                                            (3, 0, [False, False], (MIN, MIN, MAX, MAX))]:
            with self.subTest(limit=limit, cost=cost):
                doc = self.check(*args, MIN, str(limit), MAX, str(cost), data=HUB, failed=failed)
                layouts = [p["layout"] for p in doc["panels"]]
                self.assertEqual([d["checks"]["passed"] for d in layouts], passed)
                self.assertEqual([d["selection"]["distance"] for d in layouts], [32, 44])
                self.assertEqual([d["route_analysis"]["link_disjoint"]["count"] for d in layouts], [1, 2])

    def test_usage(self):
        for flag in (MIN, MAX, NODE):
            for args in [(), ROUTE, ("--check",), ("--check", "--focus", "start"),
                         ("--check", "--longest"), ("--check", *ROUTE, flag, "1")]:
                self.cli(*args, flag, "1", status=2)
            self.cli("--check", *ROUTE, flag, status=2)
            for value in ("", "-1", "1.5", "7x", str(UINT64+1)):
                self.cli("--check", *ROUTE, flag, value, status=2)

    def test_file_guards_and_input_errors(self):
        self.report.write_bytes(b"keep")
        alias = self.folder / "alias"
        os.link(self.base, alias)
        args = ("--check", *WEIGHTED, MIN, "2", MAX, "31")
        self.cli(self.base, *args, "--report", alias, status=1)
        with alias.open("ab") as err:
            self.cli(self.base, *args, "--report", self.report, status=1, stderr=err)
        self.assertEqual(self.base.read_bytes(), HARBOR)
        for bad in (b"node start\nnode gallery", b'start -> gallery "0"'):
            self.cli(*args, "--report", self.report, data=bad, status=1)
        self.assertEqual(self.report.read_bytes(), b"keep")
        self.assertFalse(list(self.folder.glob(".rankline-*")))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
