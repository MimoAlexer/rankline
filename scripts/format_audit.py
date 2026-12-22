"""Audit opt-in format detection against explicit conversion, rendering and comparison."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess


FORMATS = ("rank", "dot", "json", "csv")


def adversarial():
    # The first token alone cannot identify DOT or distinguish a CSV header.
    yield "rank", "keywords", (
        "# strict digraph { }\r\ndigraph->strict->node\n"
        'node -> graph "from,to" -> direction -> title -> digraph\n')
    yield "rank", "quoted ID", (
        '"from,to" -> "source,target" "a # b" -> "{x}"\n'
        'node "{x}" "one\\ntwo\\t<&> \\"quote\\" \\\\"\n')
    yield "dot", "comments", (
        '# direction tb\n/* a -> b */ // from,to\n'
        'StRiCt DiGrApH "a,b" { rankdir=BT; "digraph" -> "A -> B" -> -2.50 '
        '[label="a, b # c"]; "alone" }')
    yield "json", "Unicode", " \n\t" + json.dumps({
        "title": "Trips 👩🏽‍🔧 & e\u0301", "direction": "auto",
        "nodes": ["🚉" * 24, {"id": "#1", "label": "A\nB\tC"}],  # 96-byte ID
        "edges": [["#1", "🚉" * 24, 'x"y\\z'], ["#1", "#1", "↺"]],
    }, ensure_ascii=True)
    yield "csv", "quoted header", (
        '\ufeff"source","target","label"\r\n'
        '"a,b","""quoted""","first\r\nsecond"\r\n'
        '"""quoted""",Musée,"""#"" & <end>"\r\n')
    yield "csv", "reordered", (
        '\nlabel,target,source\n"from,to",node,graph\n'
        'digraph,{x},"->"\n')


# Negative controls are named by their reason for rejection. No shipped
# graph is skipped. A saved .order file describes constraints, not a graph.
INVALID = (
    ("rank", "missing destination", "a ->\n"),
    ("dot", "undirected edge", "digraph G { a -- b }"),
    ("json", "duplicate node", '{"nodes":["x","x"]}'),
    ("json", "layout report", '{"schema":1,"nodes":["x"],"layers":[[0]]}'),
    ("csv", "empty destination", "from,to\nx,\n"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--examples", type=Path, default=Path(__file__).resolve().parents[1] / "examples")
    args = parser.parse_args()
    binary = args.binary.resolve()
    files = sorted(p for p in args.examples.rglob("*") if p.is_file() and p.suffix[1:] in FORMATS)
    counts = Counter(p.suffix[1:] for p in files)
    if set(counts) != set(FORMATS):
        parser.error(f"expected all four example formats in {args.examples}, found {dict(counts)}")

    def run(name, data, fmt, *options, status=0):
        cmd = [binary, "--input-format", fmt, *options]
        proc = subprocess.run(cmd, input=data, capture_output=True, timeout=10)
        if proc.returncode != status or (status and (proc.stdout or not proc.stderr)):
            raise RuntimeError(f"{name}: {cmd[1:]} expected status {status}, got {proc.returncode}, "
                               f"{len(proc.stdout)} output bytes, stderr {proc.stderr[:400]!r}")
        return proc.stdout

    extra = list(adversarial())
    cases = [(p.suffix[1:], p.name, p.read_bytes(), p) for p in files]
    cases.extend((fmt, name, text.encode(), None) for fmt, name, text in extra)
    comparisons = 0
    for source, name, data, path in cases:
        outputs = {fmt: run(name, data, source, "--output-format", fmt) for fmt in FORMATS}
        svg = run(name, data, source, "--output-format", "svg")
        # Pipes deliberately remove extension clues. Include original spelling,
        # comments and quoting before trying the four normalized encodings.
        for fmt, payload in [("original", data), *outputs.items()]:
            context = f"{name} via {fmt}"
            for target, expected in (("json", outputs["json"]), ("svg", svg)):
                actual = run(context, payload, "auto", "--output-format", target)
                if actual != expected:
                    raise RuntimeError(f"{context}: {target} differs from explicit {source} input")
            if path and fmt in FORMATS and fmt != source:
                # Auto-detect stdin and a different, named baseline independently.
                out = run(context, payload, "auto", "--compare", path, "--check", "--unchanged")
                if out:
                    raise RuntimeError(f"{context}: --check wrote to stdout")
                comparisons += 1

    for fmt, reason, text in INVALID:
        for parser_name in (fmt, "auto"):
            run(reason, text.encode(), parser_name, "--output-format", "json", status=1)
    print(f"{len(files)} shipped graphs ({', '.join(f'{counts[f]} {f}' for f in FORMATS)})"
          f" and {len(extra)} adversarial graphs")
    print(f"{len(cases) * (1 + len(FORMATS))} inputs matched explicit graph JSON and SVG byte for byte")
    print(f"{comparisons} mixed-format comparisons passed, {len(INVALID)} invalid inputs rejected"
          " in explicit and auto modes")


if __name__ == "__main__":
    main()
