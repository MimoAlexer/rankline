"""Optional end-to-end check for transparent crossing gaps. Needs Inkscape and Pillow."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from PIL import Image


def opacity(svg, x, y):
    target = svg.with_suffix(".png")
    area = f"--export-area={x - 16}:{y - 16}:{x + 16}:{y + 16}"
    subprocess.run(["inkscape", svg, area, "--export-width=256", "--export-filename=" + str(target)],
                   capture_output=True, timeout=45, check=True)
    with Image.open(target) as image:
        if image.size != (256, 256):
            raise RuntimeError(f"Unexpected Inkscape output size {image.size}")
        return image.convert("RGBA").getchannel("A").tobytes()


def verify(binary, folder, name, data, direction, count):
    base, gaps, report = (folder / file for file in ("ordinary.svg", "bridges.svg", "location.json"))
    common = [binary, "--transparent", "--passes", "0", "--direction", direction]
    subprocess.run([*common, "-o", base], input=data, check=True)
    subprocess.run([*common, "--bridges", "5", "--geometry", "--report", report, "-o", gaps],
                   input=data, check=True)
    points = json.loads(report.read_bytes())["geometry"]["crossing_points"]
    if len(points) != count or len(set(map(tuple, points))) != 1:
        raise RuntimeError("Expected all selected pairs at the same position")
    cx, cy = points[0]
    x, y = round(cx), round(cy)
    old, new = opacity(base, x, y), opacity(gaps, x, y)
    # Sample pixel centers at eight pixels per logical unit. Allow a small
    # margin around each boundary for renderer antialiasing.
    cleared = center = outside = 0
    for i, (a, b) in enumerate(zip(old, new)):
        row, col = divmod(i, 256)
        dx = abs((col + 0.5) / 8 + x - 16 - cx)
        dy = abs((row + 0.5) / 8 + y - 16 - cy)
        if max(dx, dy) > 6.2:
            outside = max(outside, abs(a - b))
        if max(dx, dy) < 0.32:
            center = max(center, b)
        cleared += int(a >= 245 and b == 0)
    print(f"{name:7} {direction}   cleared {cleared:4}   center {center}   outside drift {outside}")
    if cleared <= 90 or center < 245 or outside >= 20:
        raise RuntimeError(f"Unexpected clipped opacity for {name} {direction}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="bridge pixels ") as folder:
        for name, data, count in [("single", b"a -> y\nb -> x\n", 1),
                                  ("triple", b"a -> z\nb -> y\nc -> x\n", 3)]:
            for direction in ("tb", "bt", "lr", "rl"):
                verify(args.binary.resolve(), Path(folder), name, data, direction, count)


if __name__ == "__main__":
    main()
