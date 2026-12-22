"""Measure named-output memory use on Linux. Run once per binary."""

import argparse
import hashlib
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", nargs="?", type=Path, default=Path("./rankline"))
    p.add_argument("--nodes", type=int, default=2500)
    opts = p.parse_args()
    if not sys.platform.startswith("linux"):
        p.error("the memory units in this benchmark assume Linux")
    if not 1 <= opts.nodes <= 4000:
        p.error("use between 1 and 4000 fixture nodes")
    with tempfile.TemporaryDirectory(prefix="rankline-bench-") as directory:
        base = Path(directory)
        graph = base / "labels.rank"
        output = base / "graph.svg"
        report = base / "layout.json"
        with graph.open("w", encoding="utf-8") as stream:
            for i in range(opts.nodes):
                stream.write(f'node step{i} "{i} ' + "A & B <C> " * 144 + '"\n')
                if i:
                    stream.write(f"step{i-1} -> step{i}\n")
        start = time.perf_counter()
        subprocess.run([opts.binary.resolve(), graph, "-o", output, "--report", report],
                       timeout=90, check=True)
        elapsed = time.perf_counter() - start
        memory = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        print(f"nodes={opts.nodes} peak_rss={memory} KiB elapsed={elapsed:.3f} s")
        for item in (graph, output, report):
            print(f"{item.name}: {item.stat().st_size} bytes, sha256 {checksum(item)}")


if __name__ == "__main__":
    main()
