"""Measure full CLI latency for the festival relay with one or more native builds."""

import argparse
import json
from pathlib import Path
import statistics
import subprocess
import time


GRAPH = Path(__file__).resolve().parents[1] / "examples" / "relay.rank"
FLAGS = ["--before", "n", "m", "--exact-budget", "726258", "--output-format", "report"]


def invoke(binary, source):
    start = time.perf_counter_ns()
    run = subprocess.run([binary, *FLAGS], input=source, capture_output=True,
                         timeout=30, check=True)
    duration = (time.perf_counter_ns() - start) / 1e6
    report = json.loads(run.stdout)
    if (report["crossings_before"], report["crossings_after"], report["optimal"]) != (7, 4, True):
        raise RuntimeError(f"{binary} did not certify the expected four crossings")
    return run.stdout, duration


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binaries", nargs="*", type=Path, default=[Path("./rankline")])
    parser.add_argument("--runs", type=int, default=31)
    args = parser.parse_args()
    if not 1 <= args.runs <= 1000:
        parser.error("--runs must be between 1 and 1000")
    programs = [path.resolve(strict=True) for path in args.binaries]
    source = GRAPH.read_bytes()
    warmups = [invoke(binary, source)[0] for binary in programs]
    times = [[] for _ in programs]
    for trial in range(args.runs):
        for offset in range(len(programs)):
            i = (trial + offset) % len(programs)
            output, ms = invoke(programs[i], source)
            if output != warmups[i]:
                raise RuntimeError(f"inconsistent report from {programs[i]}")
            times[i].append(ms)
    for binary, report, samples in zip(programs, warmups, times):
        version = subprocess.check_output([binary, "--version"], text=True, timeout=10).strip()
        work = json.loads(report)["search"]["work"]
        print(f"{version} runs={len(samples)} crossings=7->4 work={work} "
              f"median={statistics.median(samples):.3f}ms "
              f"min={min(samples):.3f}ms max={max(samples):.3f}ms")


if __name__ == "__main__":
    main()
