"""Optional, offline semantic comparison with Graphviz's non-layout DOT reader."""

import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def generated(seed):
    rng = random.Random(seed)
    names = ["start", "42", "3.5", '"task #2"', '"A & B"', "α", '"node"', '"edge"']
    names += [f"n{i}" for i in range(rng.randrange(10))]
    rng.shuffle(names)
    direction = rng.choice(["LR", "RL", "TB", "BT"])
    rows = [f'strict digraph G {{ graph [label="Test {seed}", rankdir={direction}]',
            "node [shape=box]; edge [color=blue]"]
    for i, name in enumerate(names):
        label = f' [label="job {i} #✓"]' if rng.random() < 0.5 else ""
        rows.append(f"  {name}{label};")
    for a in names:
        for b in names:
            if rng.random() < 0.25:
                label = rng.choice(["", ' [label="yes"]', ' [label="A&B <C>"]'])
                rows.append(f"  {a} -> {b}{label};")
    return "\n".join(rows + ["}"]).encode()


def canonical_graphviz(d):
    objects = d.get("objects", [])
    ids = {n["_gvid"]: n["name"] for n in objects}
    nodes = {n["name"]: n["name"] if n.get("label", r"\N") == r"\N" else n["label"]
             for n in objects}
    edges = {(ids[e["tail"]], ids[e["head"]]): e.get("label", "")
             for e in d.get("edges", [])}
    return d["label"], d["rankdir"].lower(), nodes, edges


def canonical_rankline(d):
    ids = [n["id"] for n in d["nodes"]]
    nodes = {n["id"]: n["label"] for n in d["nodes"]}
    edges = {(ids[p[0]], ids[p[-1]]): label["text"] if label else ""
             for p, label in zip(d["paths"], d["edge_labels"])}
    return d["title"], d["direction"], nodes, edges


def main():
    binary = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "rankline"
    dot = shutil.which("dot")
    if not dot:
        raise SystemExit("The optional comparison requires Graphviz with dot -Tdot_json")
    cases = [("retry.dot", (ROOT / "examples/retry.dot").read_bytes())]
    cases.extend((f"seed {i}", generated(i)) for i in range(128))
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "report.json"
        for name, data in cases:
            expected = subprocess.check_output([dot, "-Tdot_json"], input=data, timeout=20)
            subprocess.run([binary, "--input-format", "dot", "--report", output],
                           input=data, check=True, stdout=subprocess.DEVNULL, timeout=20)
            a = canonical_graphviz(json.loads(expected))
            b = canonical_rankline(json.loads(output.read_bytes()))
            if a != b:
                raise AssertionError(f"{name}: Graphviz gave {a}, Rankline gave {b}")
    print(f"Graphviz agrees on nodes, edges, labels and direction for {len(cases)} DOT graphs")


if __name__ == "__main__":
    main()
