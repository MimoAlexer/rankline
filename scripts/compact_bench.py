"""Time complete --compact-ranks SVG runs on graphs with known optimal ranks."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

# Spine length, number of attachments, whether each is a two-source fork.
CASES = {"comb": (5000, 4999, False), "forks": (2502, 2499, True), "shortcut": (7, 1, True)}


def fixture(name):
    depth, count, forks = CASES[name]
    edges = [(i, i + 1) for i in range(depth)]
    initial = list(range(depth + 1))
    best = initial.copy()
    for i in range(count):
        u = len(initial)
        if forks:
            # The two sources are blocked by their merge. Moving the merge
            # alone would lengthen two links and shorten only one.
            t = depth if name == "shortcut" else i + 3
            edges.extend(((u, u + 2), (u + 1, u + 2), (u + 2, t)))
            initial.extend((0, 0, 1))
            best.extend((t - 2, t - 2, t - 1))
        else:
            edges.append((u, i + 2))
            initial.append(0)
            best.append(i + 1)
    # Every link can be one step except this shortcut. Its endpoints are
    # forced to ranks zero and depth by the full-length spine.
    if name == "shortcut":
        edges.append((0, depth))
    edges.sort()
    data = "".join(f"n{u:04d} -> n{v:04d}\n" for u, v in edges).encode()
    return data, edges, initial, best


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify(binary, name, data, edges, initial, best):
    depth, count, forks = CASES[name]
    n = len(initial)
    before = sum(initial[v] - initial[u] - 1 for u, v in edges)
    after = depth - 1 if name == "shortcut" else 0
    command = [binary, "--output-format", "report"]
    plain = subprocess.run(command, input=data, capture_output=True, timeout=60)
    if before > 150000:
        require(plain.returncode == 1 and not plain.stdout and b"150000" in plain.stderr
                and b"routing" in plain.stderr, f"{name}: expected the default routing limit")
    else:
        plain.check_returncode()
        doc = json.loads(plain.stdout)
        require("compaction" not in doc and sum(len(p) - 2 for p in doc["paths"]) == before,
                f"{name}: unexpected default layout")

    raw = subprocess.check_output([*command, "--compact-ranks"], input=data, timeout=120)
    doc = json.loads(raw)
    info = doc["compaction"]
    require([node["id"] for node in doc["nodes"]] == [f"n{i:04d}" for i in range(n)]
            and doc["components"] == [[i] for i in range(n)], f"{name}: changed nodes or SCCs")
    require(info["initial_ranks"] == initial, f"{name}: wrong earliest ranks")
    rows, paths = doc["layers"], doc["paths"]
    ranks = {v: r for r, row in enumerate(rows) for v in row}
    require(len(rows) == depth + 1 and sum(map(len, rows)) == n + after
            and sorted(ranks) == list(range(n + after))
            and all(ranks[i] == best[i] for i in range(n)), f"{name}: wrong compact ranks")
    require([(p[0], p[-1]) for p in paths] == edges, f"{name}: changed original edges")
    require(sorted(v for p in paths for v in p[1:-1]) == list(range(n, n + after))
            and all(ranks[v] == ranks[u] + 1 for p in paths for u, v in zip(p, p[1:])),
            f"{name}: wrong routing vertices")
    require((info["routing_before"], info["routing_after"]) == (before, after),
            f"{name}: incorrect routing totals")
    require(info["moved_components"] == sum(a != b for a, b in zip(initial, best))
            and info["warm_components"] == (0 if forks else count),
            f"{name}: wrong number of moved components")
    shifts = info["shifts"]
    require((0 < shifts <= depth) if forks else shifts == 0, f"{name}: unexpected flow shifts")
    return info


def measure(binary, data, trials, name):
    samples = []
    command = [binary, "--compact-ranks", "--stats"]
    for i in range(trials + 1):
        start = time.perf_counter_ns()
        proc = subprocess.run(command, input=data, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, check=True, timeout=120)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if i == 0:
            stats = proc.stderr
            require(stats, f"{name}: missing stats")
        else:
            require(proc.stderr == stats, f"{name}: non-repeatable stats")
            samples.append(elapsed)
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=5, help="timed runs per graph (default 5)")
    parser.add_argument("--emit", choices=CASES, help="only write the selected Rank input to stdout")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    if args.emit:
        sys.stdout.buffer.write(fixture(args.emit)[0])
        return
    binary = args.binary.resolve()
    print(f"SVG CLI, {args.trials} trials in ms, one warmup excluded. Report checks are untimed.")
    print("case       nodes   edges    routing before -> after   moved    warm  shifts    median      min      max")
    for name in CASES:
        data, edges, initial, best = fixture(name)
        info = verify(binary, name, data, edges, initial, best)
        times = measure(binary, data, args.trials, name)
        print(f"{name:<9} {len(initial):>6,} {len(edges):>7,} {info['routing_before']:>17,}"
              f" -> {info['routing_after']:<5,} {info['moved_components']:>7,}"
              f" {info['warm_components']:>7,} {info['shifts']:>7,}"
              f" {median(times):>9.2f} {min(times):>8.2f} {max(times):>8.2f}", flush=True)


if __name__ == "__main__":
    main()
