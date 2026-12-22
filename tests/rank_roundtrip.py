"""Exercise the native graph format independently of the rendering API."""

import json
from pathlib import Path
import random
import re
import subprocess
import sys
import unittest

BINARY = Path(__file__).resolve().parents[1] / "rankline"
OUT = "--output-format"
TITLE = 'R&D "flow" #1'
SPECIAL = 'a "quote" \\ π'
LABELS = {
    "node": "Build\t& ship", "title": "title", "direction": "direction",
    "_sink.v1-": "_sink.v1-", "42": "42", "-2.5": "-2.5", " # -> ": "Wait\nhere",
    SPECIAL: "Ω", "🌱": "🌱", "isolated": "isolated",
}
EDGES = {
    ("node", "42"): 'a "yes" #', ("42", "title"): "", ("title", "direction"): "",
    ("direction", " # -> "): "go\nnow", (" # -> ", SPECIAL): "back\\slash",
    (SPECIAL, "_sink.v1-"): "", ("_sink.v1-", "🌱"): "", ("🌱", "🌱"): "again",
    ("42", "node"): "", ("node", "direction"): "fast",
}

# Equivalent to the independent fixture above, including implicit nodes,
# a duplicate label upgrade, and bare and quoted spellings of the same ID.
SOURCE = r'''title "R&D \"flow\" #1"
direction rl
node "node" "Build\t& ship"
node "42" "42"
node isolated
node "-2.5"
node " # -> " "Wait\nhere"
node "a \"quote\" \\ π" "Ω"
node -> "42"
"node"->"42" "a \"yes\" #" -> title # comment
title -> direction -> " # -> " "go\nnow"
" # -> " -> "a \"quote\" \\ π" "back\\slash" -> "_sink.v1-"
_sink.v1- -> "🌱" -> "🌱" "again"
"42" -> node
node -> direction "fast"
'''


def quote(value):
    return json.dumps(value, ensure_ascii=False)


def identifier(value):
    return value if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", value) else quote(value)


def expected():
    nodes = [{"id": v, "label": text} for v, text in sorted(LABELS.items())]
    edges = [{"from": u, "to": v, **({"label": text} if text else {})}
             for (u, v), text in sorted(EDGES.items())]
    return {"title": TITLE, "direction": "rl", "nodes": nodes, "edges": edges}


class RankRoundTrip(unittest.TestCase):
    def call(self, source, *options, status=0):
        data = source.encode() if isinstance(source, str) else source
        proc = subprocess.run([BINARY, *options], input=data, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, status, (options, data[:100], proc.stderr[:500]))
        if status:
            self.assertEqual(proc.stdout, b"")
            self.assertTrue(proc.stderr.strip())
        else:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout

    def test_all_release_examples(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        inputs = [p for p in sorted(examples.iterdir()) if p.suffix in {".rank", ".csv", ".dot", ".json"}]
        self.assertTrue(inputs)
        for path in inputs:
            raw = path.read_bytes()
            input_opts = ("--input-format", path.suffix[1:])
            canonical = self.call(raw, *input_opts, OUT, "rank")
            svg = self.call(raw, *input_opts)
            for fmt in ("rank", "csv", "dot", "json"):
                with self.subTest(example=path.name, target=fmt):
                    alternate = self.call(raw, *input_opts, OUT, fmt)
                    opts = ("--input-format", fmt)
                    self.assertEqual(self.call(alternate, *opts, OUT, "rank"), canonical)
                    self.assertEqual(self.call(alternate, *opts), svg)

    def test_canonical_spelling(self):
        self.assertEqual(json.loads(self.call(SOURCE, OUT, "json")), expected())
        raw = self.call(SOURCE, OUT, "rank")
        lines = [line for line in raw.decode().split("\n") if line]
        self.assertCountEqual(lines[:2], ["direction rl", "title " + quote(TITLE)])
        nodes = ["node " + identifier(v) + (" " + quote(t) if t != v else "")
                 for v, t in sorted(LABELS.items())]
        edges = [identifier(u) + " -> " + identifier(v) + (" " + quote(t) if t else "")
                 for (u, v), t in sorted(EDGES.items())]
        self.assertEqual(lines[2:], nodes + edges)
        self.assertEqual(self.call(raw, OUT, "rank"), raw)
        bare = self.call("node a", OUT, "rank").decode()
        self.assertEqual([line for line in bare.splitlines() if line], ["direction tb", "node a"])

    def test_shuffles_and_importers(self):
        native = self.call(SOURCE, OUT, "rank")
        svg = self.call(SOURCE)
        report = self.call(SOURCE, OUT, "report")
        for seed, fmt in enumerate(("rank", "dot", "json", "csv")):
            with self.subTest(fmt=fmt):
                lines = SOURCE.splitlines()
                random.Random(seed).shuffle(lines)
                self.assertEqual(self.call("\r\n".join(lines), OUT, "rank"), native)
                data = self.call(quote(expected()), "--input-format", "json", OUT, fmt)
                read = ("--input-format", fmt)
                self.assertEqual(self.call(data, *read, OUT, "rank"), native)
                self.assertEqual(self.call(data, *read), svg)
                self.assertEqual(self.call(data, *read, OUT, "report"), report)

    def test_direction_and_selection(self):
        for direct in ("tb", "bt", "lr", "rl", "auto"):
            graph = SOURCE.replace("direction rl", "direction " + direct)
            result = self.call(graph, OUT, "rank")
            resolved = json.loads(self.call(graph, OUT, "report"))["direction"]
            self.assertIn(resolved, ("tb", "lr") if direct == "auto" else (direct,))
            self.assertIn("direction " + resolved, result.decode().splitlines())
            self.assertEqual(self.call(result), self.call(graph))
            self.assertEqual(self.call(graph, "--direction", "rl", OUT, "rank"),
                             self.call(SOURCE, OUT, "rank"))
        for args, ids in [(("--route", "node", " # -> "), {"node", "direction", " # -> "}),
                          (("--focus", SPECIAL, "--hops", "0"), {SPECIAL})]:
            subset = self.call(SOURCE, *args, OUT, "rank")
            data = self.call(subset, OUT, "json")
            self.assertEqual(data, self.call(SOURCE, *args, OUT, "json"))
            self.assertEqual({n["id"] for n in json.loads(data)["nodes"]}, ids)

    def test_quoted_limits_and_errors(self):
        for name in ('"' * 96, "\\" * 96, "π" * 48, "🌱" * 24):
            graph = "node " + quote(name)
            self.assertEqual(json.loads(self.call(graph, OUT, "json"))["nodes"][0]["id"], name)
            self.assertIn(graph, self.call(graph, OUT, "rank").decode().splitlines())
            self.call("a -> " + quote(name + "x"), OUT, "rank", status=1)
        for bad in ['node ""', 'node 42', 'a -> 42', 'node "open', 'a -> "x" junk',
                    'node "raw\ttab"', r'node "a\tb"', r'"a\nb" -> c', r'a -> "\q"',
                    'node a\nnode "a"', '"node" x', '"title" "oops"', '"direction" lr',
                    'direction "lr"', 'direction north', 'direction tb extra',
                    'direction tb\ndirection tb', 'direction lr\ndirection auto']:
            with self.subTest(bad=bad):
                self.call("node base\n" + bad, OUT, "rank", status=1)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BINARY = Path(sys.argv.pop(1)).resolve()
    unittest.main()
