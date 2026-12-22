"""Check a 10,000-node constrained graph with a closed-form crossing count."""

import argparse
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path, default=Path("./rankline"))
    parser.add_argument("--groups", type=int, default=500)
    args = parser.parse_args()
    groups = args.groups
    if not 1 <= groups <= 500:
        parser.error("--groups must be in the range 1..500")
    with tempfile.TemporaryDirectory(prefix="rankline-crossings-") as folder:
        graph = Path(folder) / "groups.rank"
        rules = Path(folder) / "groups.order"
        report = Path(folder) / "count.json"
        with graph.open("w", encoding="utf-8") as f:
            for block in range(groups):
                for i in range(10):
                    for j in range(10):
                        f.write(f"a{block * 10 + i:04} -> b{(groups - 1 - block) * 10 + j:04}\n")
        with rules.open("w", encoding="utf-8") as f:
            for side in "ab":
                for i in range(1, groups * 10):
                    f.write(f"{side}{i-1:04} < {side}{i:04}\n")

        # Each K10,10 has C(10,2)^2 crossing pairs. Distinct groups
        # reverse position, contributing 100 x 100 crossings per pair.
        overlap = groups * 45**2
        bonus = (groups * (groups-1) // 2) * 100**2
        total = overlap + bonus
        start = time.perf_counter()
        subprocess.run([args.binary.resolve(), graph, "--order-file", rules, "--passes", "0",
                        "--lower-bound", "--check", "--require-optimal", "--max-crossings",
                        str(total), "--report", report], timeout=120, check=True)
        elapsed = time.perf_counter() - start
        doc = json.loads(report.read_bytes())
        bound = doc["lower_bound"]
        expected = {"rectangles": overlap, "order_pairs": total, "order_overlap": overlap,
                    "order_bonus": bonus, "total": total, "gap": 0}
        if any(bound.get(k) != value for k, value in expected.items()):
            raise RuntimeError(f"incorrect bound {bound}")
        if doc["crossings_after"] != total or doc["search"]["proof"] != "lower_bound":
            raise RuntimeError("missing or incorrect certificate")
        print(f"nodes={20*groups} edges={100*groups} forced={total} overlap={overlap} "
              f"extra={bonus} elapsed={elapsed:.3f}s")
        if sys.platform.startswith("linux"):
            print(f"peak_rss={resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss} KiB")


if __name__ == "__main__":
    main()
