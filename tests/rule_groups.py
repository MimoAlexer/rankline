"""Black-box checks for strict and reusable mixed rank and order snapshots."""

import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest


BINARY = Path(__file__).resolve().parents[1] / "rankline"
STRICT, REUSE = "--order-file", "--reuse-order"
REPORT, ORDER = ("--output-format", "report"), ("--output-format", "order")
GRAPH = b"a->d->p\nb->e->q\nc->f->r\na->p\nnode x\nnode y\nnode z\n"
IDENT = r'(?:[A-Za-z_][A-Za-z0-9_.-]*|"(?:[^"\\]|\\["\\])+")'
LINE = re.compile(rf'\s*({IDENT})\s*([=<])\s*({IDENT})\s*(?:#.*)?')


def links(chains):
    return [(a, b) for row in chains for a, b in zip(row, row[1:])]


def flags(option, pairs):
    return [item for a, b in pairs for item in (option, a, b)]


def rules(equal, order, shuffled=False):
    rows = [("=", c) for c in equal] + [("<", c) for c in order]
    if shuffled:
        rows = [("=", (b, a)) for a, b in links(equal)] + [("<", e) for e in links(order)]
        rows += rows[:2]
        random.Random(147).shuffle(rows)
    lines = [(f" {op} ".join(json.dumps(v, ensure_ascii=False) for v in row)) + " # = <"
             for op, row in rows]
    return ("\ufeff# Saved constraints\r\n" + "\r\n".join(lines)).encode()


def groups(equal):
    """Undirected connectivity is established before projecting onto visible IDs."""
    result = []
    for row in equal:
        joined = set(row)
        for group in result[:]:
            if group & joined:
                joined.update(group)
                result.remove(group)
        result.append(joined)
    return sorted(sorted(g) for g in result)


def rows(doc):
    ids = [v["id"] for v in doc["nodes"]]
    return [[ids[v] for v in rank if v < len(ids)] for rank in doc["layers"]]


class RuleGroups(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "saved rules.order"
        self.report = Path(tmp.name) / "drawing.json"

    def cli(self, graph, *args, status=0):
        p = subprocess.run([BINARY, *args], input=graph, capture_output=True, timeout=12)
        self.assertEqual(p.returncode, status, (args, p.stderr[:500]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status:
            self.assertFalse(p.stdout)
        return p.stdout

    def replay(self, graph, equal, order, *opts, saved=None):
        ids = [n["id"] for n in json.loads(self.cli(graph, *opts, *REPORT))["nodes"]]
        index = {v: i for i, v in enumerate(ids)}
        names = {v for row in [*equal, *order] for v in row}
        visible = [[v for v in group if v in index] for group in groups(equal)]
        layer_pairs = links(visible)
        args = [*opts, *flags("--same-layer", layer_pairs)]
        # A newly co-located pair can now inherit its old relative order.
        grouped = json.loads(self.cli(graph, *args, *REPORT))
        before = [pair for row in rows(grouped) for chain in order
                  for pair in links([[v for v in chain if v in row]])]
        expected = json.loads(self.cli(graph, *args, *flags("--before", before), *REPORT))
        info = dict(chains=len(order), matched=len(names & index.keys()),
                    missing=sorted(names - index.keys()),
                    pairs=sorted([index[a], index[b]] for a, b in before))
        if layer_pairs:
            info["layer_pairs"] = sorted([index[a], index[b]] for a, b in layer_pairs)
        self.path.write_bytes(saved if saved is not None else rules(equal, order))
        raw = self.cli(graph, REUSE, self.path, *opts, *REPORT)
        doc = json.loads(raw)
        self.assertEqual(doc.pop("order_reuse"), info)
        self.assertEqual(doc, expected)
        self.path.write_bytes(rules(equal, order, True))
        self.assertEqual(self.cli(graph, *opts, REUSE, self.path, *REPORT), raw)
        return json.loads(raw)

    def snapshot(self, graph, equal, order):
        opts = (*flags("--same-layer", links(equal)), *flags("--before", links(order)))
        raw = self.cli(graph, *opts, *REPORT)
        for shuffle in (False, True):
            self.path.write_bytes(rules(equal, order, shuffle))
            self.assertEqual(self.cli(graph, STRICT, self.path, *REPORT), raw)
        data = self.cli(graph, STRICT, self.path, *ORDER, "--report", self.report)
        doc = json.loads(self.report.read_bytes())
        self.assertEqual(doc, json.loads(raw))
        ids = [v["id"] for v in doc["nodes"]]
        canonical = [[ids[i] for i in group] for group in doc.get("layer_groups", [])]
        records = []
        for line in data.decode().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = LINE.fullmatch(line)
            self.assertIsNotNone(match, line)
            a, op, b = match.groups()
            records.append((op, *(json.loads(v) if v.startswith('"') else v for v in (a, b))))
        real = [row for row in rows(doc) if len(row) > 1]
        self.assertEqual(records, [("=", *p) for p in links(canonical)] +
                                  [("<", *p) for p in links(real)])
        self.path.write_bytes(data)
        self.assertEqual(self.cli(graph, STRICT, self.path, *ORDER), data)
        self.replay(graph, canonical, real, saved=data)
        return canonical

    def test_strict_branching_and_export(self):
        equal = ["dxz", "ey", "xf", "zd", "dfxd"]
        order = ["zexd", "ac"]
        self.assertEqual(self.snapshot(GRAPH, equal, order), [list("dfxz"), list("ey")])
        self.replay(GRAPH, equal, order)
        self.assertEqual(self.snapshot(GRAPH, [], ["df"]), [])
        self.assertEqual(self.cli(b"a->b", *ORDER), b"# Rankline node order\n")

    def test_quoted_ids(self):
        a, b, c, d = "α = 01", "a < b = #1", 'quote " & \\', "003"
        def q(v):
            return json.dumps(v, ensure_ascii=False)
        graph = (f"s->{q(a)}->t\ns->t\nnode {q(b)}\nnode {q(c)}\nnode {q(d)}").encode()
        self.snapshot(graph, [[a, b, c], [b, d]], [[d, b, a]])
        self.replay(graph, [[a, "gone = x", b], [c, b]], [[b, "absent #", c, a]])

    def test_projection_and_scc_closure(self):
        self.replay(GRAPH, ["dWx", "xVf", "Vy"], ["yfxd", "zWa"],
                    "--compact-ranks", "--same-layer", "x", "z")
        self.replay(GRAPH, ["dW", "UV"], [])
        self.replay(GRAPH, ["dWx", "eUy"], [])
        cycle = b"s->a->z->a\ns->b->t\na->t\nnode x\nnode f\n"
        equal, order = ["zx", "af"], ["xbaz"]
        self.assertEqual(self.snapshot(cycle, equal, order), [list("afxz")])
        self.replay(cycle, equal, order)
        self.replay(cycle, equal, order, "--collapse-cycles")

    def test_paired_projection(self):
        old = GRAPH + b"node gone\n"
        equal, order = [["d", "gone", "x"], ["e", "y"]], [["x", "gone", "d"], ["a", "c"]]
        opts = ("--geometry", "--direction", "lr")
        base = self.path.with_suffix(".rank")
        base.write_bytes(old)
        both = ("--compare", base, "--compare-view", "both", *opts, *REPORT)
        singles = [self.replay(graph, equal, order, *opts) for graph in (old, GRAPH)]
        self.path.write_bytes(rules(equal, order))
        paired = json.loads(self.cli(GRAPH, *both, REUSE, self.path))
        self.assertEqual([p["layout"] for p in paired["panels"]], singles)
        self.cli(GRAPH, *both, STRICT, self.path, status=1)

    def test_combined_limits(self):
        data = b"node a\nnode b\nnode c"
        full = b"a=b=c\na<b<c\n" * 12500
        for mode in [STRICT, REUSE]:
            self.path.write_bytes(full)
            self.cli(data, mode, self.path, *REPORT)
            for extra in (b"a=c", b"a<b"):
                self.path.write_bytes(full + extra)
                self.cli(data, mode, self.path, *REPORT, status=1)
        many = b"b<c\n" + b"".join(f"a=gone{i}\n".encode() for i in range(9997))
        self.path.write_bytes(many)
        self.cli(data, REUSE, self.path, *REPORT)
        self.path.write_bytes(many + b"a=extra")
        self.cli(data, REUSE, self.path, *REPORT, status=1)

    def test_malformed_and_conflicts(self):
        for bad in (b"a=b<c", b"a<b=c", b"a==b", b"=b", b"a=", b"a=a", b"a=b=b",
                    b'a="a"', b'a="b\\q"', b'a=""', b'a=b c', b"a=b\nb<a\na<b"):
            self.path.write_bytes(bad)
            for mode in (STRICT, REUSE):
                with self.subTest(bad=bad, mode=mode):
                    self.cli(GRAPH, mode, self.path, *REPORT, status=1)
        for mode in (STRICT, REUSE):
            self.path.write_bytes(b"a=p")
            self.cli(GRAPH, mode, self.path, *REPORT, status=1)
        self.path.write_bytes(b"a=gone=p")
        self.cli(GRAPH, REUSE, self.path, *REPORT, status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
