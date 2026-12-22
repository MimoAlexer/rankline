"""Measure feedback-arrow spans and the height of real SVG cycle panels."""

import argparse
from itertools import permutations
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


COMPACT = ("--compact-cycles",)
REPORT = ("--output-format", "report")
STOPS = (
    ("ash", "Ash Grove"), ("wharf", "West Quay"), ("birch", "Birch Way"),
    ("union", "Union Sq"), ("city", "City Hall"), ("theatre", "Theatre"),
    ("depot", "Old Depot"), ("school", "School Rd"), ("elm", "Elm Green"),
    ("river", "River Rd"), ("fair", "Fairview"), ("park", "Parkside"),
)
MINUTES = (3, 2, 4, 3, 5, 2, 3, 4, 2, 3, 5)


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def line(large):
    # For the larger shuttle 4051 is coprime to 10000, so this modular
    # stride visits every stop exactly once in a deliberately scrambled order.
    if large:
        route = [f"p{i * 4051 % 10000:04d}" for i in range(10000)]
        lines = []
    else:
        route = [key for key, _ in STOPS]
        lines = ['title "Crosstown tram · minutes between stops"']
        lines.extend(f'node {key} "{label}"' for key, label in STOPS)
    links = {}
    for i, (u, v) in enumerate(zip(route, route[1:])):
        label = None if large else str(MINUTES[i])
        suffix = "" if large else f' "{label}"'
        lines.append(f"{u} -> {v}{suffix} -> {u}{suffix}")
        links[u, v] = links[v, u] = label
    return ("\n".join(lines) + "\n").encode(), route, links


def span(order, links):
    position = {u: i for i, u in enumerate(order)}
    return sum(abs(position[u] - position[v]) for u, v in links)


def exhaustive(run):
    # Two separate feedback groups, a singleton loop and two one-way links.
    # The bridge links are excluded. Reciprocal arcs each contribute once.
    data = b"a->e->b->d->c->a\na->c\nb->b\nc->d\ne->f\nf->h->g->f\ng->i\ni->i\n"
    doc = json.loads(run(data, *COMPACT, *REPORT))
    expected = []
    for group, links in (("abcde", ("ae", "eb", "bd", "dc", "ca", "ac", "bb", "cd")),
                         ("fgh", ("fh", "hg", "gf"))):
        best, order = min((span(p, links), p) for p in permutations(group))
        i = len(expected)
        actual = tuple(doc["nodes"][j]["id"] for j in doc["components"][i])
        check(actual == order, "exact small-group order or lexicographic tie break changed")
        expected.append(dict(component=i, before=span(group, links), after=best, optimal=True))
    totals = {k: sum(e[k] for e in expected) for k in ("before", "after")}
    check(doc["cycle_span"] == dict(totals, components=expected), "incorrect per-component span")


def inspect(run, data, route, links, flags):
    exact = len(route) <= 12
    report = (*flags, *REPORT, "--geometry") if exact else (*flags, *REPORT)
    raw = run(data, *report)
    if flags:
        shuffled = b"\n".join(reversed(data.splitlines())) + b"\n"
        check(raw == run(shuffled, *report), "input order changed the compact report")
    doc = json.loads(raw)
    nodes = doc["nodes"]
    ids = [n["id"] for n in nodes]
    order = [ids[i] for i in doc["layers"][0]]
    check(ids == sorted(route) and len(doc["layers"]) == 1 and doc["components"] == doc["layers"],
          "line must be one layer and one component")
    check(order == [n["id"] for n in sorted(nodes, key=lambda n: n["bounds"][0])], "wrong visual order")
    check(doc["crossings_before"] == doc["crossings_after"] == 0, "unexpected external crossings")
    actual = {(ids[p[0]], ids[p[-1]]): label["text"] if label else None
              for p, label in zip(doc["paths"], doc["edge_labels"])}
    check(actual == links and len(doc["paths"]) == len(links), "link or duration changed")

    before, after = span(ids, links), span(order, links)
    if flags:
        summary = dict(component=0, before=before, after=after, optimal=exact)
        check(doc["cycle_span"] == dict(before=before, after=after, components=[summary]),
              "reported internal spans disagree with the actual order")
        check(after <= before, "compaction increased the span")
        if exact:
            # A line attains two units per adjacent pair only in geographic
            # order or its reversal. Ash Grove wins the lexicographic tie.
            check(order == route and after == 2 * (len(route) - 1), "nonoptimal tram order")
    else:
        check(order == ids and "cycle_span" not in doc, "default ordering changed")

    svg = ET.fromstring(run(data, *flags))
    width, height = int(svg.get("width")), int(svg.get("height"))
    check(doc["canvas"] == dict(width=width, height=height), "SVG canvas differs from report")
    panel, = svg.findall(".//{*}rect[@class='cycle']")
    bounds = [int(panel.get(k)) for k in ("x", "y", "width", "height")]
    if exact:
        check(doc["geometry"]["panels"] == [dict(component=0, bounds=bounds)], "wrong feedback panel")
    boxes = {g.get("data-id"): int(g.find("{*}rect").get("x"))
             for g in svg.findall(".//{*}g[@class='node']")}
    check(sorted(boxes, key=boxes.get) == order, "SVG member order differs from report")
    return after, bounds[3], width, height


def measure(run, large, trials):
    data, route, links = line(large)
    # The correctness pass also warms up a complete SVG export in each mode.
    arms = ((), COMPACT)
    plain, compact = (inspect(run, data, route, links, flags) for flags in arms)
    if not large:
        check(compact[1] < plain[1] and compact[2] <= plain[2] and compact[3] < plain[3],
              "expected a shorter tram panel and canvas without increasing width")
    times = [[], []]
    for i in range(trials):
        for arm in ((1, 0) if i % 2 else (0, 1)):
            start = time.perf_counter_ns()
            run(data, *arms[arm], output=subprocess.DEVNULL)
            times[arm].append((time.perf_counter_ns() - start) / 1e6)
    for mode, metrics, samples in zip(("ordinary", "compact"), (plain, compact), times):
        value, panel, width, height = metrics
        canvas = f"{width}x{height}"
        print(f"{len(route):>7,} {mode:>10} {value:>13,} {panel:>12,} {canvas:>17} {median(samples):>10.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed runs per variant (default 3)")
    parser.add_argument("--emit", nargs="?", choices=("tram", "shuttle"), const="tram",
                        help="only print a Rank graph (default tram)")
    args = parser.parse_args()
    if args.emit:
        sys.stdout.buffer.write(line(args.emit == "shuttle")[0])
        return
    if args.trials < 1:
        parser.error("--trials must be positive")
    binary = args.binary.resolve()

    def run(data, *flags, output=subprocess.PIPE):
        p = subprocess.run([binary, *flags], input=data, stdout=output,
                           stderr=subprocess.PIPE, timeout=30)
        check(p.returncode == 0 and not p.stderr, f"{flags}: {p.stderr[:300]!r}")
        return p.stdout

    exhaustive(run)
    print(f"Complete SVG CLI, {args.trials} alternating trials after warmup. Panel height in SVG units.")
    print("  stops       mode          span  panel height            canvas  median ms")
    for large in (False, True):
        measure(run, large, args.trials)


if __name__ == "__main__":
    main()
