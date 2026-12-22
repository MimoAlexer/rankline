"""Compare anonymous DOT groups with independently expanded flat input."""

from itertools import product
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


BINARY = Path(__file__).resolve().parents[1] / "rankline"
AUTO, DOT = ("--input-format", "auto"), ("--input-format", "dot")
JSON = ("--output-format", "json")
TITLE = 'Sets & "links" Δ'


def quote(value):
    return json.dumps(value, ensure_ascii=False)


def graph(body):
    return ('/* nested set test */ StRiCt DiGrApH name {\n'
            f'graph [rankdir=LR, label={quote(TITLE)}]\n'
            'node [shape=box] edge [color=blue]\n'+body+'\n}').encode()


def flat(nodes, edges, labels=None):
    lines = ["direction lr", "title "+quote(TITLE)]
    for name in sorted(nodes):
        line = "node "+quote(name)
        if labels and name in labels:
            line += " "+quote(labels[name])
        lines.append(line)
    for (a, b), text in sorted(edges.items()):
        lines.append(quote(a)+" -> "+quote(b)+(" "+quote(text) if text else ""))
    return "\n".join(lines).encode()


def links(label, *terms):
    return {e: label for left, right in zip(terms, terms[1:]) for e in product(left, right)}


def nested(rng, names, depth=0):
    """Render a set in different recursive forms without changing membership."""
    if not names:
        return "subgraph {}"
    if len(names) == 1 or depth == 3:
        body = " ".join(quote(v) for v in names)
    else:
        split = rng.randrange(1, len(names))
        body = (nested(rng, names[:split], depth+1) + rng.choice([";", ",", " /* } -> */ "])
                + nested(rng, names[split:], depth+1))
    keyword = rng.choice(["", "SuBgRaPh "])
    return keyword+"{ "+body+"; "+quote(names[0])+" }"


class DotGroups(unittest.TestCase):
    def call(self, data, *args, status=0):
        p = subprocess.run([BINARY, *args], input=data, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, status, (args, data[:300], p.stderr[:400]))
        self.assertEqual(bool(p.stderr.strip()), bool(status))
        if status or "--check" in args:
            self.assertFalse(p.stdout)
        return p.stdout

    def verify(self, body, nodes, edges, labels=None, *, render=False):
        data, native = graph(body), flat(nodes, edges, labels)
        expected = self.call(native, *JSON)
        for fmt in [DOT, AUTO]:
            self.assertEqual(self.call(data, *fmt, *JSON), expected)
        if render:
            args = ("--pack", "flow", "--direction", "auto", "--explain-crossings")
            svg = self.call(data, *DOT, *args)
            self.assertEqual(svg, self.call(native, *args))
            self.assertFalse(list(ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}script")))
            args += ("--geometry", "--output-format", "report")
            self.assertEqual(self.call(data, *AUTO, *args), self.call(native, *args))
        return data, native

    def test_chain_and_mixed_comparison(self):
        body = '''{ b a; a, b } -> subgraph { x, y; x } -> t [label="go"]
                  s -> {a b} [label="begin"]; {spare}
                  subgraph {a b} -> x [label="go"]'''
        edges = links("go", "ab", "xy", "t")
        edges.update(links("begin", "s", "ab"))
        data, native = self.verify(body, set("absxyt") | {"spare"}, edges, render=True)
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)/"original.rank"
            base.write_bytes(native)
            args = (*AUTO, "--compare", base, "--check", "--unchanged")
            self.call(data, *args)
            self.call(data.replace(b"x, y", b"x, y, z"), *args, status=3)
        for cap in (2, 3):
            self.call(data, *DOT, "--route", "s", "t", "--check", "--min-disjoint",
                      str(cap), status=0 if cap == 2 else 3)

    def test_inner_chains_and_escaped_text(self):
        special = 'Stop "A" \\ Ω'
        inside, outside = 'next\n"quoted" \\ ok', 'R&D\t<script> → #'
        label = 'Node // "quoted" { } /* literal */'
        body = f'''
        origin -> SuBgRaPh {{
          {quote(special)} [style=filled][label={quote(label)}]
          {{b, c}} -> subgraph {{d; e}} -> "node" [label={quote(inside)}]
          {{ -3.50 ; 室 ; {{b}} }} // duplicate b
        }} -> {{ y -> {{ p q }} [label="right"]; "graph" }} [label={quote(outside)}]
        '''
        left = {special, "b", "c", "d", "e", "node", "-3.50", "室"}
        right = {"y", "p", "q", "graph"}
        edges = links(outside, ["origin"], left, right)
        edges.update(links(inside, "bc", "de", ["node"]))
        edges.update(links("right", "y", "pq"))
        self.verify(body, left | right | {"origin"}, edges, {special: label}, render=True)

    def test_empty_groups_and_overlapping_sets(self):
        body = '''a -> {} -> b -> {c} [label="last"]
                  {} -> {x->y [label="internal"]} -> subgraph {} [label="external"]
                  subgraph {} -> orphan; {alone}; {}'''
        self.verify(body, set("abcxy") | {"orphan", "alone"},
                    {("b", "c"): "last", ("x", "y"): "internal"}, render=True)
        cyclic, _ = self.verify("{a b b} -> {a b a} -> c", set("abc"),
                                links(None, "ab", "ab", "c"), render=True)
        self.call(cyclic, *AUTO, "--check", "--acyclic", status=3)
        self.call(cyclic, *AUTO, "--check", "--acyclic", "--collapse-cycles", status=3)

    def test_seeded_expansion(self):
        rng = random.Random(166)
        ids = ["a", "b", "x", "Ω", "node", "subgraph", "two words", "-1", "q→r"]
        for trial in range(14):
            terms = [rng.sample(ids, rng.randrange(8)) for _ in range(rng.randint(2, 6))]
            terms[0].append("anchor")
            body = " -> ".join(nested(rng, part) for part in terms)+' [label="same"]'
            with self.subTest(trial=trial):
                self.verify(body, set().union(*terms), links("same", *terms))

    def test_expansion_budget(self):
        # 100 unique members on each side, repeated 100 times. Member
        # duplicates disappear before expansion. Repeated products still count.
        def group(v):
            return "{ "+" ".join(f"{v}{i}" for i in range(100))+f" {v}0 {v}1 }}"

        statement = group("a")+" -> "+group("b")+";\n"
        body = statement*100+"x->y;"
        doc = json.loads(self.call(graph(body), *DOT, *JSON))
        self.assertEqual((len(doc["nodes"]), len(doc["edges"])), (202, 10001))
        self.call(graph(body+"{a0}->{b0}"), *AUTO, *JSON, status=1)
        # The ordinary distinct-edge cap still applies below the product budget.
        side = "{ "+" ".join(f"v{i}" for i in range(224))+" }"
        self.call(graph(side+" -> "+side), *DOT, *JSON, status=1)

    def test_depth_and_unsupported_syntax(self):
        for depth in (32, 33):
            body = "subgraph { "*depth+"a"+" }"*depth+" -> b"
            self.call(graph(body), *DOT, *JSON, status=0 if depth == 32 else 1)
        for bad in [
            "subgraph cluster {a b}", 'a -> subgraph "named" {b c}', "subgraph a",
            "{graph [rankdir=LR]; a}", "{label=title; a}", "a -> {rankdir=LR; b}",
            "{node [shape=box]; a}", "{edge [color=red]; a->b}",
            "{a b} [color=red]", 'subgraph {a} [label="bad"]',
            "{a {b}", "a -> {b -> }", "{a b} ->", "{a -- b}", "a -> {b:port}",
            '{a [label="foo"]} a [label="bar"]',
            '{a b} -> {x y} [label="one"]; b -> x [label="two"]',
            '{a->b [label="inside"]} -> b [label="outside"]',
        ]:
            with self.subTest(body=bad):
                self.call(graph(bad), *DOT, *JSON, status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
