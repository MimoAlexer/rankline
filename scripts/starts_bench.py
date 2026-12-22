"""Compare one and multiple sifting starts with full CLI timings and route recounts."""

import argparse
from itertools import permutations
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import time

import benchmark
from sift_bench import RADIUS, recount, require

STARTS = (0, 1, 2, 8)
EXAMPLES = Path(benchmark.__file__).resolve().parents[1] / "examples"
SIX = b"a->x\na->y\nb->x\nb->y\nb->z\nc->x\n"


def cases():
    for name in ("patchbay", "deliveries"):
        yield name, [EXAMPLES / f"{name}.rank"], b""
    yield "six", ["--exact-budget", "0"], SIX
    for name in ("medium", "large"):
        yield name, [], benchmark.fixture(*benchmark.SIZES[name])


def flags(starts):
    if not starts:
        return ()
    sift = ("--sift", str(RADIUS))
    return sift if starts == 1 else (*sift, "--sift-starts", str(starts))


def exact(rows, paths):
    """Try every adjacent pair of orders on the three small DAGs."""
    if max(map(len, rows)) > 5:
        return None
    scores = {order: 0 for order in permutations(rows[0])}
    for row in rows[1:]:
        targets = set(row)
        links = [(u, v) for p in paths for u, v in zip(p, p[1:]) if v in targets]
        scores = {b: min(score + recount((a, b), links) for a, score in scores.items())
                  for b in permutations(row)}
    return min(scores.values())


def measure(command, source, trials):
    samples = {k: [] for k in STARTS}
    stats = {}
    for i in range(trials + 1):
        # Warm up every variant once, then alternate forward and reverse order.
        for k in (STARTS if not i or i % 2 else reversed(STARTS)):
            args = [*command, *flags(k), "--stats"]
            t = time.perf_counter_ns()
            run = subprocess.run(args, input=source, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.PIPE, check=True, timeout=60)
            elapsed = (time.perf_counter_ns() - t) / 1e6
            if not i:
                stats[k] = run.stderr
            else:
                require(run.stderr == stats[k], f"non-repeatable SVG stats for {args}")
                samples[k].append(elapsed)
    return [median(samples[k]) for k in STARTS], stats


def runs_for(info, k, baseline, final, skipped):
    require(info["radius"] == RADIUS and info["crossings_before"] == baseline and
            info["crossings_removed"] == baseline - final, "incorrect net sifting gain")
    if k == 1:
        runs = [] if skipped else [dict(crossings_before=baseline, crossings_after=final,
                                        trials=info["trials"], moves=info["moves"])]
    else:
        runs = info["runs"]
        require(info["starts"] == k, "wrong number of starts requested")
        require(len(runs) <= k and (len(runs) == k or skipped or final == 0),
                "unexpected early stop")
        winner = min(range(len(runs)), key=lambda i: runs[i]["crossings_after"]) if runs else None
        require(info["winner"] == (None if winner is None else winner + 1),
                "wrong winner or tie break")
    require(bool(runs) != skipped, "wrong skip status")
    require(min((r["crossings_after"] for r in runs), default=baseline) == final,
            "final layout is not the best executed run")
    for run in runs:
        saved = run["crossings_before"] - run["crossings_after"]
        require(0 <= run["moves"] <= min(saved, run["trials"]) and run["crossings_after"] >= 0
                and bool(run["moves"]) == bool(saved),
                "invalid per-start movement or crossing counts")
    for key in ("trials", "moves"):
        require(info[key] == sum(run[key] for run in runs), f"wrong aggregate {key}")
    return runs


def verify(command, source, stats):
    counts, prefix = [], []
    for k in STARTS:
        args = [*command, *flags(k), "--output-format", "report"]
        raw = subprocess.check_output(args, input=source, timeout=60)
        repeat = [*args, "--sift-starts", "1"] if k == 1 else args
        require(subprocess.check_output(repeat, input=source, timeout=60) == raw,
                f"inconsistent layout for {args}")
        doc = json.loads(raw)
        rows, paths = doc["layers"], doc["paths"]
        # All inputs are unconstrained DAGs. The original order on each layer
        # is ascending real indices followed by ascending routing indices.
        ordered = [sorted(row) for row in rows]
        before, after = recount(ordered, paths), recount(rows, paths)
        match = re.search(rb"\bcrossings (\d+) -> (\d+)\b", stats[k])
        require(match and tuple(map(int, match.groups())) == (before, after) ==
                (doc["crossings_before"], doc["crossings_after"]), f"bad crossing count for {args}")
        if not k:
            require("sifting" not in doc and after <= before, "bad default result")
            base, initial = doc, ordered
            optimum = exact(rows, paths)
        else:
            require(paths == base["paths"] and ordered == initial, "changed routes or ranks")
            require(after <= counts[-1], f"additional starts increased crossings for {args}")
            if after == counts[-1]:
                require(rows == previous, "later run displaced an equal-scoring earlier layout")
            info = doc["sifting"]
            runs = runs_for(info, k, counts[0], after, base["optimal"])
            require(runs[:len(prefix)] == prefix, f"changed earlier starts for {args}")
            if len(runs) >= 2:
                require(runs[1]["crossings_before"] == before, "second start lost original order")
            prefix = runs
        previous = rows
        counts.append(after)
    require(optimum is None or counts[-1] >= optimum, "below exhaustive optimum")
    return len(base["nodes"]), len(base["paths"]), optimum, counts, info["winner"]


def verify_skip(binary):
    # The same six-node case with its normal budget is solved exactly.
    raw = subprocess.check_output([binary, *flags(8), "--output-format", "report"],
                                  input=SIX, timeout=60)
    doc = json.loads(raw)
    score = recount(doc["layers"], doc["paths"])
    require(doc["optimal"] and doc["crossings_after"] == score, "uncertified control case")
    runs_for(doc["sifting"], 8, score, score, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?", default=Path("./rankline"))
    parser.add_argument("--trials", type=int, help="override five timed trials per arm (three on large)")
    args = parser.parse_args()
    if args.trials is not None and args.trials < 1:
        parser.error("--trials must be positive")
    verify_skip(args.binary.resolve())
    print(f"SVG CLI medians in ms after one warmup per variant. Sift radius {RADIUS}.")
    print("Six uses --exact-budget 0. Optima for the small graphs are computed independently.")
    print("case         nodes   edges   n   optimum    default         1         2         8   winner"
          "   default ms      1 ms      2 ms      8 ms")
    for name, inputs, data in cases():
        command = [args.binary.resolve(), *inputs]
        trials = args.trials or (3 if name == "large" else 5)
        times, stats = measure(command, data, trials)
        nodes, edges, optimum, counts, winner = verify(command, data, stats)
        if name == "six":
            require(counts[-1] == optimum, "the six-node example missed its known optimum")
        best = "-" if optimum is None else str(optimum)
        print(f"{name:<11} {nodes:>6,} {edges:>7,} {trials:>3} {best:>9}"
              + "".join(f"{v:>10,}" for v in counts)
              + f" {winner or '-':>8}   " + "".join(f"{t:>10.2f}" for t in times), flush=True)


if __name__ == "__main__":
    main()
