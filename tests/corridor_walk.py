"""Black-box checks for the standalone corridor witness reader."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "rankline"
READER = ROOT / "scripts" / "corridor_walk.py"
EXAMPLE = Path("examples/connections.rank")
if not EXAMPLE.is_file():
    EXAMPLE = ROOT / EXAMPLE
AIRPORT = ("--corridor", "center", "terminal", "--weighted", "--detour", "8")


def report(*args, data=b""):
    return subprocess.check_output([BINARY, "--output-format", "report", "--explain-corridor", *args],
                                   input=data, timeout=15)


class CorridorWalk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.airport = report(EXAMPLE, *AIRPORT)

    def read(self, doc, *args, status=0, path="-"):
        p = subprocess.run([sys.executable, "-B", READER, path, *args],
                           input=doc, capture_output=True, timeout=8)
        self.assertEqual(p.returncode, status, (args, p.stderr[:300]))
        if status:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr.strip())
            self.assertNotIn(b"Traceback", p.stderr)
            self.assertLess(len(p.stderr), 1024)
            return
        self.assertFalse(p.stderr)
        result = json.loads(p.stdout)
        self.assertIs(type(result["selected"]), bool)
        return result

    def test_in_budget_and_excluded_walks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "flight report.json"
            path.write_bytes(self.airport)
            result = self.read(b"", "--node", "depot", path=path)
        self.assertEqual(result, dict(walk=["center", "depot", "station", "terminal"],
                                      cost=26, extra=8, selected=True))
        self.assertEqual(self.read(self.airport, "--edge", "center", "terminal"),
                         dict(walk=["center", "terminal"], cost=28, extra=10, selected=False))
        walk = "center park station park station terminal".split()
        self.assertEqual(self.read(self.airport, "--edge", "station", "park"),
                         dict(walk=walk, cost=32, extra=14, selected=False))

    def test_same_endpoint_loops_and_impossible_items(self):
        graph = 's->s\ns->"台 北"->s\ns->dead\nfeed->s\nnode alone\n'.encode()
        doc = report("--corridor", "s", "s", "--detour", "1", "--highlight", "--collapse-cycles",
                     data=graph)
        for args, walk, cost in [(("--node", "s"), ["s"], 0), (("--edge", "s", "s"), ["s", "s"], 1),
                                 (("--node", "台 北"), ["s", "台 北", "s"], 2)]:
            self.assertEqual(self.read(doc, *args),
                             dict(walk=walk, cost=cost, extra=cost, selected=cost <= 1))
        for args in [("--node", "alone"), ("--edge", "s", "dead"), ("--edge", "feed", "s")]:
            self.assertEqual(self.read(doc, *args), dict(walk=None, cost=None, extra=None, selected=False))
        unbounded = report("--corridor", "s", "s", data=graph)
        self.assertTrue(self.read(unbounded, "--node", "台 北")["selected"])

    def test_panels(self):
        doc = report(*AIRPORT, "--compare", EXAMPLE, "--compare-view", "both",
                     data=b'center -> depot "2" -> terminal "1"\n')
        via = ("--node", "depot")
        self.assertEqual(self.read(doc, *via, "--panel", "before"), self.read(self.airport, *via))
        self.assertEqual(self.read(doc, *via, "--panel", "after"),
                         dict(walk=["center", "depot", "terminal"], cost=3, extra=0, selected=True))
        self.read(doc, *via, status=2)
        self.read(doc, *via, "--panel", "unknown", status=2)
        self.read(self.airport, *via, "--panel", "before", status=2)

    def test_invalid_requests_and_reports(self):
        for args in [(), ("--edge", "center"), ("--node", "park", "--node", "river"),
                     ("--node", "park", "--edge", "park", "station")]:
            self.read(self.airport, *args, status=2)
        for args in [("--node", "missing"), ("--edge", "park", "depot"), ("--edge", "river", "lost")]:
            self.read(self.airport, *args, status=1)
        for raw in [b"{bad json", b"[]", b"{}", b'{"selection": {}, "corridor_analysis":null}']:
            self.read(raw, "--node", "park", status=1)
        self.read(b"", "--node", "park", path=READER.parent / "absent.json", status=1)

    def test_broken_certificates(self):
        for name, field, value in [
            ("node", "previous", "self"), ("node", "next", -1), ("node", "next", 999),
            ("node", "selected", 1), ("node", "extra", 9), ("node", "id", "center"),
            ("node", "id", "line\nbreak"), ("node", "id", "🛶" * 25),
            ("node", "to_target", None), ("edge", "cost", 0), ("edge", "cost", 13),
            ("edge", "from", False), ("edge", "extra", None), ("info", "next_detour", None),
            ("selection", "distance", 19), ("selection", "detour", -1),
            ("selection", "original_nodes", 5), ("selection", "original_edges", 11),
            ("selection", "cost_model", "unknown"),
        ]:
            with self.subTest(name=name, field=field, value=value):
                doc = json.loads(self.airport)
                info = doc["corridor_analysis"]
                i = next(i for i, n in enumerate(info["nodes"]) if n["id"] == "depot")
                edge = next(e for e in info["edges"] if e["to"] == i)
                tables = dict(node=info["nodes"][i], edge=edge, info=info, selection=doc["selection"])
                tables[name][field] = i if value == "self" else value
                self.read(json.dumps(doc).encode(), "--node", "depot", status=1)

    def test_unit_cost_on_unreachable_link(self):
        # An isolated edge has no distance or witness to reveal an incorrect fare.
        doc = json.loads(report("--corridor", "a", "b", data=b"a->b\nx->y\n"))
        edge = next(e for e in doc["corridor_analysis"]["edges"] if e["extra"] is None)
        edge["cost"] = 2
        self.read(json.dumps(doc).encode(), "--node", "a", status=1)

    def test_long_return_walk(self):
        ids = [f"v{i:04d}" for i in range(10000)]
        data = "".join(f'{u}->{v} "1000000000"\n' for u, v in zip(ids, ids[1:] + ids[:1]))
        doc = report("--corridor", ids[0], ids[-1], "--weighted", "--detour", "0",
                     "--passes", "0", data=data.encode())
        result = self.read(doc, "--edge", ids[-1], ids[0])
        self.assertEqual(result, dict(walk=ids + ids, cost=19999 * 10**9,
                                      extra=10000 * 10**9, selected=False))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
