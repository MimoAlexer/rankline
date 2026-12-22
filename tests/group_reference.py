"""Optional offline comparison of anonymous DOT group expansion with Graphviz."""

import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time


FIXED = {
    "adjacent": "digraph { {a b} -> {c d} -> e [label=send] }",
    "nested": """strict digraph Q {
        graph [label="Dispatch & collect", rankdir=RL]
        subgraph { a [label="Intake"]; b -> c [label="check"]; { d; e } }
          -> { f -> g -> h [label="local"]; subgraph { i } } [label="handoff"]
        b [label="Inspect"]; g [label="Approve"]
    }""",
    "inner expansion": """digraph {
        root -> { { a b } -> { c d } -> e [label="join"]; lonely }
             -> subgraph { left; {right} } -> sink [label="outer"]
    }""",
    "standalone": """digraph {
        { a -> b [label=internal]; subgraph { c [label="Island"]; d } }
        { isolated } subgraph { q -> { r s } }
    }""",
    "overlap": """strict digraph {
        { a b a } -> { b c b } -> { c a } [label="go"]
        a -> b [label="go"]
    }""",
    "empty endpoints": "digraph { a -> {} -> b; c -> {d e} -> subgraph {} -> f; { {} } }",
    "syntax": r'''DiGraph G {
        // Names are literal, even with punctuation, braces or arrows.
        { "edge" "node" "a -> b" "x\"y" } /* between */ ->
        subgraph { 9 -3.5 π "a,b" } [label="Shared \"quote\" & <ok>"]
        "a -> b" [label="From {start}"]
    }''',
    "depth 32": "digraph { " + "{" * 32 + " a b " + "}" * 32 + " -> done }",
}


def generated(seed):
    rng = random.Random(seed)
    names = ["alpha", "42", "-1.5", "δ", '"node"', '"strict"', '"subgraph"', '"#ticket"',
             '"A & B"', '"left {right}"', '"a -> b"', '"slot 9"'] + [f"k{i}" for i in range(8)]
    rng.shuffle(names)

    def group(members, depth):
        # Each split uses disjoint sets, so inner and outer links can safely
        # carry different captions without relying on parallel-edge semantics.
        intro = rng.choice(("", "subgraph ", "SuBgRaPh "))
        if depth and len(members) >= 3:
            cut = rng.randrange(1, len(members))
            a = group(members[:cut], depth - 1)
            b = group(members[cut:], depth - 1)
            body = f'{a} -> {b} [label="inside {depth}"]' if rng.randrange(2) else f"{a}; {b}"
        else:
            body = rng.choice((" ", "; ", " -> ")).join(members)
        return f"{intro}{{ {body}; {rng.choice(members)}; }}"

    parts = []
    for _ in range(rng.randint(2, 4)):
        count = rng.randint(2, 5)
        members, names = names[:count], names[count:]
        parts.append(group(members, 2))
    if rng.randrange(2):
        parts.insert(0, "start")
    direction = rng.choice(("TB", "BT", "LR", "RL"))
    rows = [f'digraph G{seed} {{ label="Case {seed}"; rankdir={direction}',
            'alpha [label="A ✓"]', " -> ".join(parts) + f' [label="transfer {seed}"]',
            '"slot 9" [label="Final #9"]', "}"]
    return "\n".join(rows)


def chain(sizes):
    groups = ["{ " + " ".join(f"{prefix}{i}" for i in range(size)) + " }"
              for prefix, size in zip("abc", sizes)]
    return "strict digraph { " + " -> ".join(groups) + ' [label="job"] }'


def graphviz(doc):
    # Graphviz places synthetic subgraph objects first. Link indices refer
    # to _gvid values in the original objects table, not the filtered array.
    objects = doc["objects"][doc["_subgraph_cnt"]:]
    ids = {n["_gvid"]: n["name"] for n in objects}
    nodes = {n["name"]: n["name"] if n.get("label", r"\N") == r"\N" else n["label"]
             for n in objects}
    edges = {(ids[e["tail"]], ids[e["head"]]): e.get("label", "") for e in doc.get("edges", [])}
    return doc.get("label", ""), doc.get("rankdir", "TB").lower(), nodes, edges


def rankline(binary, source, name):
    p = subprocess.run([binary, "--input-format", "dot", "--output-format", "json"],
                       input=source.encode(), capture_output=True, timeout=15)
    if p.returncode or p.stderr:
        raise AssertionError(f"{name}: {p.stderr[:300]!r}\n{source[:800]}")
    doc = json.loads(p.stdout)
    nodes = {n["id"]: n["label"] for n in doc["nodes"]}
    edges = {(e["from"], e["to"]): e.get("label", "") for e in doc["edges"]}
    if len(nodes) != len(doc["nodes"]) or len(edges) != len(doc["edges"]):
        raise AssertionError(f"{name}: duplicate output node or link")
    return doc.get("title", ""), doc["direction"], nodes, edges


def cases():
    return [*FIXED.items(), ("320 links", chain((10, 16, 10))),
            *((f"seed {i}", generated(i)) for i in range(64))]


def references(dot, graphs):
    # One local process accepts a sequence of graphs and produces consecutive
    # JSON documents. Decode objects explicitly rather than splitting on braces.
    raw = subprocess.check_output([dot, "-Tdot_json"],
                                  input="\n".join(text for _, text in graphs).encode(), timeout=30)
    stream, decoder = raw.decode(), json.JSONDecoder()
    cursor = 0
    for name, _ in graphs:
        while cursor < len(stream) and stream[cursor].isspace():
            cursor += 1
        try:
            doc, cursor = decoder.raw_decode(stream, cursor)
        except ValueError as exc:
            raise AssertionError(f"Graphviz produced no usable document for {name}") from exc
        yield graphviz(doc)
    if stream[cursor:].strip():
        raise AssertionError("extra Graphviz documents")


def scale_case(binary):
    # Full Cartesian expansion at the edge limit. Keep this check independent
    # of the reference tool's cost on dense graphs.
    sizes = (150, 200, 100)
    layers = [[f"{prefix}{i}" for i in range(n)] for prefix, n in zip("abc", sizes)]
    nodes = {x: x for layer in layers for x in layer}
    edges = {(u, v): "job" for a, b in zip(layers, layers[1:]) for u in a for v in b}
    start = time.perf_counter()
    actual = rankline(binary, chain(sizes), "50,000 links")
    elapsed = time.perf_counter() - start
    if actual != ("", "tb", nodes, edges):
        raise AssertionError("expected exactly 150×200 + 200×100 directed, labeled edges")
    print(f"450 nodes and 50,000 labeled links verified in {elapsed * 1000:.1f} ms including JSON readback")


def main():
    binary = Path(sys.argv[1] if len(sys.argv) > 1 else "./rankline").resolve()
    dot = shutil.which("dot")
    if not dot:
        raise SystemExit("This optional comparison needs Graphviz with dot -Tdot_json")
    graphs = cases()
    expected = list(references(dot, graphs))
    for (name, source), ref in zip(graphs, expected):
        actual = rankline(binary, source, name)
        for field, a, b in zip(("title", "direction", "nodes", "edges"), ref, actual):
            if a != b:
                raise AssertionError(f"{name}: {field} differ\n{source}\nGraphviz: {a}\nRankline: {b}")
    print(f"Graphviz agrees on IDs, labels, directed links and metadata for {len(graphs)} group graphs")
    # Graphviz 2.42.4 anonymizes even quoted names starting with '%'.
    # Check Rankline's literal IDs separately from that implementation detail.
    literal = 'digraph { { "%real" "%7" } -> out }'
    nodes = {key: key for key in ("%real", "%7", "out")}
    edges = {(key, "out"): "" for key in ("%real", "%7")}
    if rankline(binary, literal, "literal percent IDs") != ("", "tb", nodes, edges):
        raise AssertionError("percent-prefixed IDs must remain distinct and literal")
    scale_case(binary)


if __name__ == "__main__":
    main()
