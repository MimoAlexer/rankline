"""Locate Rankline crossing pairs in the SVG at its declared pixel size."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys


def pixels(value):
    # Round just once, after the exact viewport transform.
    cents = round(value * 100)
    return f"{cents // 100}.{cents % 100:02d}"


def show(report):
    canvas = report["canvas"]
    view = report.get("viewport", canvas)
    scale = Fraction(*view.get("scale", [1, 1]))
    left = (view["width"] - scale * canvas["width"]) / 2
    top = (view["height"] - scale * canvas["height"]) / 2
    single = {"view": report.get("comparison_view", "diagram"), "offset": [0, 0], "layout": report}

    for panel in report.get("panels", [single]):
        layout = panel["layout"]
        dx, dy = panel["offset"]
        page = layout["crossing_details"]["pairs"]
        points = layout["geometry"]["crossing_points"]
        if len(points) != len(page["items"]):
            raise ValueError("Crossing pairs and coordinates have different lengths.")

        def arrow(index):
            path = layout["paths"][index]
            return " → ".join(json.dumps(layout["nodes"][i]["id"], ensure_ascii=False)
                              for i in (path[0], path[-1]))

        name = panel["view"]
        if not points:
            print(f"{name}   No crossings at offset {page['offset']}.")
        for offset, (item, point) in enumerate(zip(page["items"], points), page["offset"]):
            # Local coordinates already include direction and title placement.
            x, y = point
            px = left + scale * (dx + x)
            py = top + scale * (dy + y)
            first, second = item["edges"]
            boundary = item["boundary"]
            print(f"{name}   offset {offset}   boundary {boundary} "
                  f"(layers {boundary+1:02d}–{boundary+2:02d})   "
                  f"{arrow(first)} × {arrow(second)}   ({pixels(px)}, {pixels(py)}) px")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",
                        help="JSON from --geometry --crossing-pairs N (or - for stdin)")
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read() if args.report == "-" else Path(args.report).read_bytes()
        show(json.loads(data, parse_float=Fraction))
    except KeyError as exc:
        parser.error(f"Missing {exc}. Generate a report with --geometry --crossing-pairs N.")
    except (OSError, ValueError, IndexError, TypeError, ZeroDivisionError, AttributeError) as exc:
        parser.error(str(exc))
