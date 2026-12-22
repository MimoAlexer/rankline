"""Find a cheapest walk through one original node or directed edge in a Rankline report."""

import argparse
import json
from pathlib import Path
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(x):
    return type(x) is int and x >= 0


def same(actual, expected):
    return type(actual) is type(expected) and actual == expected


def validate(selection, analysis):
    """Check both shortest-distance certificates and the complete budget partition."""
    nodes, edges = analysis["nodes"], analysis["edges"]
    require(isinstance(nodes, list) and nodes and isinstance(edges, list), "invalid corridor tables")
    require(same(selection["original_nodes"], len(nodes)) and
            same(selection["original_edges"], len(edges)), "original counts disagree with the tables")
    weighted = "cost_model" in selection
    require(not weighted or selection["cost_model"] == "edge_labels", "unknown corridor cost model")
    distance, limit = selection["distance"], selection["detour"]
    require(number(distance) and (limit is None or number(limit) and limit < 2**64),
            "invalid distance or detour")
    ids, links = {}, {}
    for i, node in enumerate(nodes):
        key = node["id"]
        require(isinstance(key, str) and 1 <= len(key.encode()) <= 96 and key not in ids and
                not any(ord(c) < 32 or c == "\x7f" for c in key), "invalid or duplicate node ID")
        ids[key] = i
        for field in ("from_start", "to_target"):
            require(node[field] is None or number(node[field]), f"invalid {field}")
    start, goal = (ids.get(selection[field]) for field in ("start", "target"))
    require(start is not None and goal is not None, "missing corridor endpoint")
    require(nodes[start]["to_target"] == nodes[goal]["from_start"] == distance,
            "inconsistent endpoint distances")

    def index(x):
        return number(x) and x < len(nodes)

    next_detour = None

    def check_item(item, u, v, cost):
        nonlocal next_detour
        left, right = nodes[u]["from_start"], nodes[v]["to_target"]
        extra = None if left is None or right is None else left + cost + right - distance
        require((extra is None or extra >= 0) and same(item["extra"], extra), "inconsistent extra cost")
        selected = extra is not None and (limit is None or extra <= limit)
        require(item["selected"] is selected, "inconsistent selection")
        if extra is not None and not selected and (next_detour is None or extra < next_detour):
            next_detour = extra

    for edge in edges:
        u, v, cost = edge["from"], edge["to"], edge["cost"]
        require(index(u) and index(v) and (u, v) not in links, "invalid or duplicate directed edge")
        require(number(cost) and 1 <= cost <= (1_000_000_000 if weighted else 1), "invalid edge cost")
        links[u, v] = edge
        check_item(edge, u, v, cost)
        # No edge may improve either distance or cross into a falsely unreachable set.
        for a, b, field in ((u, v, "from_start"), (v, u, "to_target")):
            x, y = nodes[a][field], nodes[b][field]
            require(x is None or (y is not None and y <= x + cost), f"inconsistent {field}")

    # Positive costs and a tight link at every non-root prove the claimed
    # distances. Checking each link once avoids walking every chain separately.
    for i, node in enumerate(nodes):
        check_item(node, i, i, 0)
        for root, field, pointer in ((start, "from_start", "previous"), (goal, "to_target", "next")):
            d, j = node[field], node[pointer]
            if i == root or d is None:
                require(j is None and (i != root or d == 0), f"invalid {pointer} root or unreachable node")
                continue
            require(index(j), f"invalid {pointer} index")
            edge = links.get((j, i) if pointer == "previous" else (i, j))
            prior = nodes[j][field]
            require(edge and prior is not None and prior + edge["cost"] == d, f"broken {pointer} chain")
    require(same(analysis["next_detour"], next_detour), "inconsistent next_detour")
    return ids, links


def witness(layout, node_id, edge_ids):
    require(isinstance(layout, dict) and "selection" in layout and "corridor_analysis" in layout,
            "use a --corridor A B --explain-corridor layout report")
    selection, analysis = layout["selection"], layout["corridor_analysis"]
    require(selection["mode"] == "corridor", "expected a corridor selection")
    nodes = analysis["nodes"]
    ids, links = validate(selection, analysis)
    query = edge_ids or [node_id]
    require(all(key in ids for key in query), "requested node ID is absent from the analysis")
    u, v = ids[query[0]], ids[query[-1]]
    item = links.get((u, v)) if edge_ids else nodes[u]
    require(item is not None, "requested directed edge is absent from the analysis")
    result = dict(walk=None, cost=None, extra=item["extra"], selected=item["selected"])
    if item["extra"] is None:
        return result

    def chain(i, field):
        path = []
        for _ in range(len(nodes)):
            path.append(i)
            i = nodes[i][field]
            if i is None:
                return path
        raise ValueError(f"cyclic {field} chain")

    prefix, suffix = chain(u, "previous"), chain(v, "next")
    walk = prefix[::-1] + (suffix if edge_ids else suffix[1:])
    cost = sum(links[a, b]["cost"] for a, b in zip(walk, walk[1:]))
    require(cost == selection["distance"] + item["extra"], "inconsistent witness cost")
    result.update(walk=[nodes[i]["id"] for i in walk], cost=cost)
    return result


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} may only appear once")
        setattr(namespace, self.dest, values)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog="Over-budget walks have selected=false. An impossible walk has null cost and walk.")
    parser.add_argument("report", metavar="REPORT", help="--explain-corridor JSON file or - for stdin")
    query = parser.add_mutually_exclusive_group(required=True)
    query.add_argument("--node", action=Once, metavar="ID", help="visit this node")
    query.add_argument("--edge", action=Once, nargs=2, metavar=("FROM", "TO"), help="traverse this link")
    parser.add_argument("--panel", action=Once, choices=("before", "after"), help="required for paired reports")
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read() if args.report == "-" else Path(args.report).read_bytes()
        layout = json.loads(data)
        require(isinstance(layout, dict), "expected a JSON report object")
        if "panels" in layout or layout.get("comparison_view") == "both":
            panels = layout["panels"]
            require(isinstance(panels, list) and len(panels) == 2, "invalid paired report")
            views = {p["view"]: p["layout"] for p in panels}
            require(set(views) == {"before", "after"}, "expected before and after panels")
            if not args.panel:
                parser.error("choose --panel before or --panel after for a paired report")
            layout = views[args.panel]
        elif args.panel:
            parser.error("--panel requires a paired report")
        print(json.dumps(witness(layout, args.node, args.edge), ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError) as exc:
        print(f"corridor_walk: cannot read witness: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
