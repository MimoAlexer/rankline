"""Time native corridor tables and walks, checking the results against the offline reader."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import time

from corridor_walk import witness
from weighted_corridor_bench import fixture as weighted_fixture


TABLE = ("--output-format", "corridor")
WALK = ("--output-format", "walk")
LAYOUT = ("--output-format", "report", "--explain-corridor")
FIELDS = {"schema", "selection", "corridor_analysis"}


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def bypasses():
    # The chain fixes every rank. The links from p0000 to p0002 ... p9999
    # would need 1 + 2 + ... + 9998 = 49,985,001 intermediate routing points.
    ids = [f"p{i:04d}" for i in range(10000)]
    lines = [f"{a}->{b}\n" for a, b in zip(ids, ids[1:])]
    lines.extend(f"{ids[0]}->{b}\n" for b in ids[2:])
    return "".join(lines).encode(), ids


def measure(run, trials, name, data, query, via, counts, cost, extra):
    commands = {"table": (*query, *TABLE), "walk": (*query, *WALK, *via)}
    # One warmup per command. Decode the JSON outside the timed region.
    warm = {key: run(data, *cmd) for key, cmd in commands.items()}
    table, result = json.loads(warm["table"]), json.loads(warm["walk"])
    check(set(table) == FIELDS and table["schema"] == 1, f"{name}: unexpected table shape")
    info = table["corridor_analysis"]
    sizes = tuple(len(info[k]) for k in ("nodes", "edges"))
    chosen = tuple(sum(item["selected"] for item in info[k]) for k in ("nodes", "edges"))
    check(sizes + chosen == counts, f"{name}: table size or selected count changed")
    node = via[1] if via[0] == "--via-node" else None
    edge = via[1:] if via[0] == "--via-edge" else None
    check(result == witness(table, node, edge), f"{name}: native and offline witnesses differ")
    check(result["selected"] is True and (result["cost"], result["extra"]) == (cost, extra),
          f"{name}: wrong walk cost or selection")

    samples = {key: [] for key in commands}
    for i in range(trials):
        for key in (reversed(commands) if i % 2 else commands):
            start = time.perf_counter_ns()
            raw = run(data, *commands[key])
            samples[key].append((time.perf_counter_ns() - start) / 1e6)
            check(raw == warm[key], f"{name}: {key} changed between trials")

    for key in commands:
        print(f"{name:<12} {key:<7} {sizes[0]:>7,} {sizes[1]:>8,}"
              f" {len(warm[key]):>12,} {median(samples[key]):>11.2f}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, default=3, help="timed runs per variant (default 3)")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    binary = args.binary.resolve()

    def run(data, *options, expect_limit=False):
        p = subprocess.run([binary, *options], input=data, capture_output=True, timeout=30)
        if expect_limit:
            check(p.returncode == 1 and not p.stdout and b"150000 routing" in p.stderr,
                  "expected an oversized layout to fail at the routing limit")
        else:
            check(p.returncode == 0 and not p.stderr, f"{options} failed: {p.stderr[:300]!r}")
        return p.stdout

    # Establish field parity on a graph that can also be drawn.
    sample = b's->t "2"\ns->x "1" ->t "3"\nx->s\nnode out\n'
    query = ("--corridor", "s", "t", "--weighted", "--detour", "1")
    doc = json.loads(run(sample, *query, *LAYOUT))
    table = json.loads(run(sample, *query, *TABLE))
    check(table == {k: doc[k] for k in FIELDS}, "table differs from ordinary report")
    for key in ("out", "x"):
        actual = json.loads(run(sample, *query, *WALK, "--via-node", key))
        check(actual == witness(doc, key, None), f"wrong excluded walk through {key}")

    print(f"Complete stdin to JSON, {args.trials} alternating trials after one warmup each")
    print("fixture      output    nodes    edges   JSON bytes   median ms")
    data, ids = bypasses()
    query = ("--direction", "auto", "--corridor", ids[0], ids[-1])
    run(data, *query, *LAYOUT, expect_limit=True)
    path = measure(run, args.trials, "bypasses", data, query, ("--via-node", ids[1]),
                   (10000, 19997, 10000, 19997), 9999, 9998)
    check(path["walk"] == ids, "expected the full 9,999-link chain through p0001")

    # r2400 rewinds four billion-cost stages after the first arrival.
    # The two extra links bring the exact surcharge to 2**32.
    data, _ = weighted_fixture()
    limit = 1 << 32
    query = ("--corridor", "s0000", "s2400", "--weighted", "--detour")
    via = ("--via-edge", "s2400", "r2400")
    path = measure(run, args.trials, "weighted", data, (*query, str(limit)), via,
                   (10000, 50000, 9598, 31188), 2_400_000_000_000 + limit, limit)
    below = json.loads(run(data, *query, str(limit - 1), *WALK, *via))
    check(below == dict(path, selected=False), "crossing the 32-bit limit should change only selection")


if __name__ == "__main__":
    main()
