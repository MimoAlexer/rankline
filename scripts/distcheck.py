"""Check a new source distribution, temporary installation and offline examples."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import xml.etree.ElementTree as ET

from package import ROOT, version


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def unpack(archive, folder, name):
    """Accept only the source packager's plain files under its one root."""
    with tarfile.open(archive, "r:gz") as bundle:
        for item in bundle:
            path = PurePosixPath(item.name)
            require(item.isfile() and not path.is_absolute() and ".." not in path.parts
                    and len(path.parts) >= 2 and path.parts[0] == name
                    and str(path) == item.name, f"unexpected archive member {item.name}")
            target = folder.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(item) as src, target.open("xb") as dst:
                data = src.read()
                data.decode("utf-8")
                dst.write(data)
    return folder / name


def documents(source):
    pages = [source / "README.md", *sorted((source / "docs").glob("*.md"))]
    for page in pages:
        body = page.read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)\n]+)\)", body):
            path, _, anchor = link.partition("#")
            target = (page.parent / path).resolve() if path else page
            require(target.is_relative_to(source) and target.is_file(),
                    f"{page.name} missing local file {link}")
            if anchor and target.suffix == ".md":
                text = target.read_text(encoding="utf-8")
                titles = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
                slugs = {re.sub(r"[^\w -]", "", t.lower()).replace(" ", "-") for t in titles}
                require(anchor in slugs, f"{page.name} missing heading {link}")
    for image in (source / "docs").glob("*.svg"):
        require(ET.parse(image).getroot().tag == "{http://www.w3.org/2000/svg}svg", image.name)
    for data in (source / "docs").glob("*.json"):
        json.loads(data.read_text(encoding="utf-8"))


def installed(binary, work, source, expected_version):
    """Use the installed command by name, with no source-relative working directory."""
    work.mkdir()
    env = {"PATH": str(binary.parent), "LC_ALL": "C", "HOME": str(work)}

    def cli(*flags, data=b"", status=0):
        p = subprocess.run(["rankline", *flags], cwd=work, env=env, input=data,
                           capture_output=True, timeout=30)
        require(p.returncode == status, f"{flags}: status {p.returncode}, stderr {p.stderr[:400]!r}")
        return p.stdout

    require(cli("--version").decode().strip() == f"rankline {expected_version}", "wrong installed version")
    cli("--help")
    require(b"--input-format auto" in cli("--help", "auto"), "missing automatic guide")
    require(b"packing.row_lengths = [1, 3]" in cli("--help", "pack"), "missing packing guide")
    require(b"[0,3,2]" in cli("--help", "report"), "missing report example")
    example = json.loads(cli("--output-format", "report", data=b"a -> b -> c\na -> c\n"))
    require(example["paths"][1] == [0, 3, 2], "report example routing index changed")
    svg = cli("--report", "drawing data.json", data=(source / "examples/release.rank").read_bytes())
    require(svg == (source / "docs/release.svg").read_bytes(), "installed diagram differs")
    require((work / "drawing data.json").read_bytes() == (source / "docs/release.json").read_bytes(),
            "installed report differs")
    tram = source / "examples/tram.rank"
    require(cli(tram, "--compact-cycles", "--report", "stops.json") == (source / "docs/tram.svg").read_bytes(),
            "installed compact cycle differs")
    require((work / "stops.json").read_bytes() == (source / "docs/tram.json").read_bytes(),
            "installed compact cycle report differs")
    require(cli(tram, "--compact-cycles", "--reuse-order", source / "examples/tram.order")
            == (source / "docs/tram.svg").read_bytes(), "saved SCC member order differs")
    cli(tram, "--compact-cycles", "--collapse-cycles", status=2)
    episode = source / "examples/episode.dot"
    require(cli(episode, "--input-format", "auto", "--output-format", "rank")
            == (source / "examples/episode.rank").read_bytes(), "installed DOT grouping differs")
    require(cli(episode, "--input-format", "dot", "--bridges", "12")
            == (source / "docs/episode.svg").read_bytes(), "installed group SVG differs")
    cli("--input-format", "dot", "--output-format", "rank",
        data=b"digraph { {a b}->x [label=one] b->x [label=two] }", status=1)
    show = (source / "examples/broadcast.rank", "--fit", "1920x1080", "--wrap", "auto")
    require(cli(*show, "--pack", "flow") == (source / "docs/broadcast.svg").read_bytes(),
            "installed variable-row drawing differs")
    cli(*show, "--pack", "auto", "--check", "--min-label-px", "16", status=3)
    cli(*show, "--pack", "flow", "--check", "--min-label-px", "16", "--report", "show check.json")
    require((work / "show check.json").read_bytes() == (source / "docs/broadcast-check.json").read_bytes(),
            "installed variable-row check differs")
    survey = (source / "examples/survey.rank", "--pack", "auto", "--direction", "lr", "--fit", "1600x1200")
    require(cli(*survey, "--wrap", "auto") == (source / "docs/survey.svg").read_bytes(),
            "installed wrapped sheet differs")
    cli(*survey, "--check", "--min-label-px", "17", status=3)
    cli(*survey, "--wrap", "auto", "--check", "--min-label-px", "17", "--report", "survey check.json")
    require((work / "survey check.json").read_bytes() == (source / "docs/survey-check.json").read_bytes(),
            "installed wrapped sheet check differs")
    festival = source / "examples/festival.rank"
    fitted = (festival, "--fit", "1280x720")
    require(cli(*fitted, "--pack", "auto") == (source / "docs/festival.svg").read_bytes(),
            "installed packed drawing differs")
    cli(*fitted, "--check", "--min-label-px", "12", status=3)
    cli(*fitted, "--pack", "auto", "--check", "--min-label-px", "12", "--max-crossings",
        "0", "--require-optimal", "--report", "festival check.json")
    require((work / "festival check.json").read_bytes() == (source / "docs/festival-check.json").read_bytes(),
            "installed packed checks differ")
    airport = source / "examples/connections.rank"
    for allowance, name, extra in [("8", "eight", ["--highlight"]), ("14", "fourteen", [])]:
        command = [airport, "--corridor", "center", "terminal", "--weighted", "--detour", allowance]
        require(cli(*command, *extra, "--report", f"{name}.json")
                == (source / f"docs/{name}.svg").read_bytes(), f"{name} weighted corridor SVG differs")
        require((work / f"{name}.json").read_bytes() == (source / f"docs/{name}.json").read_bytes(),
                f"{name} weighted corridor report differs")
    require(cli(airport, "--corridor", "center", "terminal", "--detour", "8", "--weighted",
                "--explain-corridor", "--highlight", "--report", "allowance.json") ==
            (source / "docs/eight.svg").read_bytes(), "explaining changed airport SVG")
    require((work / "allowance.json").read_bytes() == (source / "docs/allowance.json").read_bytes(),
            "weighted corridor analysis differs")
    native = [airport, "--corridor", "center", "terminal", "--weighted", "--detour", "8"]
    require(cli(*native, "--via-edge", "station", "park", "--output-format", "walk")
            == (source / "docs/return-walk.json").read_bytes(), "installed walk differs")
    require(cli(*native, "--output-format", "corridor", "--direction", "auto")
            == (source / "docs/airport-table.json").read_bytes(), "installed table differs")
    city = source / "examples/transit.rank"
    require(cli(city, "--corridor", "west", "gate", "--via-node", "depot", "--output-format", "walk")
            == (source / "docs/no-walk.json").read_bytes(), "impossible walk differs")
    require(cli(city, "--corridor", "west", "gate", "--detour", "1", "--explain-corridor",
                "--output-format", "report") == (source / "docs/change-link.json").read_bytes(),
            "unweighted corridor analysis differs")
    corridor = [city, "--corridor", "west", "gate"]
    require(cli(*corridor, "--detour", "0", "--output-format", "json") ==
            cli(city, "--route", "west", "gate", "--output-format", "json"), "zero-detour graph")
    for suffix, options in [("", ["--detour", "1"]), ("-full", ["--highlight"]),
                            ("-groups", ["--detour", "2", "--collapse-cycles"])]:
        name = "corridor" + suffix
        require(cli(*corridor, *options, "--report", f"{name}.json")
                == (source / f"docs/{name}.svg").read_bytes(), f"{name} SVG differs")
        require((work / f"{name}.json").read_bytes() == (source / f"docs/{name}.json").read_bytes(),
                f"{name} JSON differs")
    require(cli(source / "examples/transit.rank", "--route", "west", "gate", "--highlight",
                "--direction", "lr", "--report", "highlight data.json") ==
            (source / "docs/highlight.svg").read_bytes(), "installed highlight SVG differs")
    require((work / "highlight data.json").read_bytes() == (source / "docs/highlight.json").read_bytes(),
            "installed highlight report differs")
    require(cli(source / "examples/exhibition.rank", "--longest", "--highlight", "--collapse-cycles",
                "--theme", "dark", "--direction", "lr") ==
            (source / "docs/chain-highlight.svg").read_bytes(), "installed overview highlight differs")
    require(cli(source / "examples/connections.rank", "--route", "center", "terminal", "--weighted",
                "--highlight", "--report", "travel times.json") ==
            (source / "docs/weighted.svg").read_bytes(), "installed weighted diagram differs")
    require((work / "travel times.json").read_bytes() == (source / "docs/weighted.json").read_bytes(),
            "installed weighted report differs")
    require(cli(source / "examples/harbor.rank", "--route", "start", "gallery", "--weighted",
                "--highlight", "--explain-route", "--report", "required links.json") ==
            (source / "docs/harbor.svg").read_bytes(), "installed route analysis SVG differs")
    require((work / "required links.json").read_bytes() == (source / "docs/harbor.json").read_bytes(),
            "installed route analysis differs")
    interchange = (source / "examples/interchange.rank", "--route", "start", "end")
    require(cli(*interchange, "--explain-route", "--output-format", "report") ==
            (source / "docs/interchange.json").read_bytes(), "installed route certificate differs")
    cli(*interchange, "--check", "--max-route-cost", "4", "--min-disjoint", "2")
    cli(source / "examples/harbor.rank", "--route", "start", "gallery", "--weighted",
        "--check", "--max-route-cost", "32", "--min-disjoint", "2", status=3)
    cli(*interchange, "--check", "--min-disjoint", "2", "--min-node-disjoint", "2", status=3)
    express = (source / "examples/express.rank", "--route", "start", "end", "--weighted")
    require(cli(*express, "--explain-route", "--output-format", "report") ==
            (source / "docs/express.json").read_bytes(), "installed stop certificate differs")
    cli(*express, "--check", "--min-node-disjoint", "3", "--max-route-cost", "18")
    deliveries = source / "examples/deliveries.rank"
    cli(deliveries, "--check", "--max-crossings", "5", status=3)
    cli(deliveries, "--sift", "12", "--check", "--max-crossings", "5")
    require(cli(deliveries, "--sift", "12", "--explain-crossings", "--output-format", "report") ==
            (source / "docs/deliveries.json").read_bytes(), "installed sifting differs")
    book = source / "examples/book.rank"
    require(cli(book, "--compact-ranks", "--report", "book production.json") ==
            (source / "docs/book.svg").read_bytes(), "installed rank compaction SVG differs")
    require((work / "book production.json").read_bytes() == (source / "docs/book.json").read_bytes(),
            "installed rank compaction report differs")
    gala = source / "examples/gala.rank"
    peers = ("--same-layer", "crew", "rehearsal", "--same-layer", "proofs", "crew",
             "--before", "proofs", "rehearsal", "--before", "rehearsal", "crew")
    require(cli(gala, *peers, "--output-format", "report") ==
            (source / "docs/gala.json").read_bytes(), "installed layer groups differ")
    cli(gala, "--same-layer", "drafts", "proofs", "--check", status=1)
    rules = source / "examples/gala.order"
    exported = cli(gala, "--order-file", rules, "--output-format", "order")
    require(b"proofs = rehearsal" in exported, "order export lost layer groups")
    saved_rules = work / "opening night.order"
    saved_rules.write_bytes(exported)
    require(cli(gala, "--order-file", saved_rules, "--output-format", "order") ==
            exported, "installed order replay changed grouping")
    require(cli(source / "examples/matinee.rank", "--reuse-order", rules, "--output-format", "report") ==
            (source / "docs/matinee.json").read_bytes(), "installed saved peers differ")
    for spacing in ("compact", "roomy"):
        require(cli(source / "examples/release.rank", "--spacing", spacing, "--fit", "920x620",
                    "--report", "spacing.json") == (source / "docs" / f"{spacing}.svg").read_bytes(),
                f"installed {spacing} drawing differs")
        require((work / "spacing.json").read_bytes() == (source / "docs" / f"{spacing}.json").read_bytes(),
                f"installed {spacing} report differs")
    page = [source / "examples/concert.rank", "--direction", "auto", "--fit", "600x1024"]
    require(cli(*page) == (source / "docs/concert-page.svg").read_bytes(),
            "installed concert page differs")
    require(cli(*page, "--wrap", "auto", "--report", "concert fit.json")
            == cli(*page, "--wrap", "13") == (source / "docs/concert-fit.svg").read_bytes(),
            "installed automatic wrap differs")
    require((work / "concert fit.json").read_bytes() == (source / "docs/concert-fit.json").read_bytes(),
            "installed wrap report differs")
    paired_page = [source / "examples/lanes-next.rank", "--compare", source / "examples/lanes.rank",
                   "--compare-view", "both", "--direction", "auto", "--fit", "1024x768"]
    require(cli(*paired_page, "--wrap", "auto", "--report", "pair fit.json")
            == cli(*paired_page, "--wrap", "9") == (source / "docs/lanes-fit.svg").read_bytes(),
            "installed paired wrap differs")
    require((work / "pair fit.json").read_bytes() == (source / "docs/lanes-fit.json").read_bytes(),
            "installed paired wrap report differs")
    size_check = [*page, "--check", "--min-label-px", "15"]
    for flags, name, status in [([], "concert-small", 3), (["--wrap", "auto"], "concert-readable", 0)]:
        require(not cli(*size_check, *flags, status=status), "label check wrote to stdout")
        require(not cli(*size_check, *flags, "--report", "size check.json", status=status),
                "label report check wrote to stdout")
        require((work / "size check.json").read_bytes() == (source / "docs" / f"{name}.json").read_bytes(),
                f"installed {name} check differs")
    cli(*paired_page, "--wrap", "auto", "--check", "--min-label-px", "13")
    cli(*paired_page, "--wrap", "auto", "--check", "--min-label-px", "14", status=3)
    patch = [source / "examples/patchbay.rank", "--direction", "lr", "--exact-budget", "0", "--sift", "12"]
    require(cli(*patch) == cli(*patch, "--sift-starts", "1") ==
            (source / "docs/patchbay-first.svg").read_bytes(), "default sifting differs")
    require(cli(*patch, "--sift-starts", "8", "--report", "starts.json") ==
            cli(*patch, "--sift-starts", "3") == (source / "docs/patchbay-starts.svg").read_bytes(),
            "installed search did not keep start three")
    require((work / "starts.json").read_bytes() == (source / "docs/patchbay-starts.json").read_bytes(),
            "installed starting order report differs")
    cli(*patch, "--sift-starts", "8", "--check", "--max-crossings", "11")
    cli(*patch, "--sift-starts", "8", "--check", "--require-optimal", status=3)
    studio = [source / "examples/biclique.rank", "--crossing-pairs", "2"]
    require(cli(*studio, "--report", "pair list.json") == (source / "docs/crossings.svg").read_bytes(),
            "paired paths changed SVG")
    require((work / "pair list.json").read_bytes() == (source / "docs/studio-page.json").read_bytes(),
            "first crossing page differs")
    require(cli(*studio, "--crossing-offset", "2", "--output-format", "report")
            == (source / "docs/studio-tail.json").read_bytes(), "last crossing page differs")
    cli(*studio, "--crossing-offset", "18446744073709551615", "--check", "--max-crossings", "2",
        "--report", "empty list.json", status=3)
    require(json.loads((work / "empty list.json").read_bytes())["crossing_details"]["pairs"]["items"] == [],
            "offset overflow in installed CLI")
    freight = source / "examples/freight.rank"
    for passes, total, limit, name in [(0, 2, 1, "freight"), (8, 0, 0, "freight-clear")]:
        require(cli(freight, "--passes", str(passes), "--check", "--max-crossings", str(total),
                    "--max-edge-crossings", str(limit), "--max-boundary-crossings", str(limit),
                    "--report", f"{name}.json", status=3 if passes == 0 else 0) == b"",
                "per-arrow check emitted output")
        require((work / f"{name}.json").read_bytes() == (source / f"docs/{name}.json").read_bytes(),
                f"{name} peak report differs")
    require(cli(freight, "--passes", "0", "--mark-crossings", "2")
            == (source / "docs/freight.svg").read_bytes(), "freight crossing marks differ")
    live = [source / "examples/studio-live.rank", "--direction", "auto", "--geometry", "--crossing-pairs", "3"]
    for extra, name in [(["--fit", "960x620"], "studio-live"),
                        (["--fit", "1280x720", "--compare", studio[0], "--compare-view", "both"], "studio-both")]:
        require(cli(*live, *extra, "--report", "positions.json") == (source / "docs" / (name + ".svg")).read_bytes(),
                f"installed {name} drawing differs")
        require((work / "positions.json").read_bytes() == cli(*live, *extra, "--output-format", "report")
                == (source / "docs" / (name + ".json")).read_bytes(), f"installed {name} points differ")
    marks = [live[0], "--direction", "auto", "--fit", "960x620"]
    require(cli(*marks, "--mark-crossings", "3") == (source / "docs/marked.svg").read_bytes(),
            "marked drawing differs on installation")
    require(cli(*marks, "--mark-crossings", "1", "--crossing-offset", "1", "--theme", "dark")
            == (source / "docs/marked-single.svg").read_bytes(), "single crossing marker differs")
    require(cli(live[0], "--compare", studio[0], "--compare-view", "both", "--direction", "auto",
                "--fit", "1280x720", "--geometry", "--mark-crossings", "3", "--report", "marked.json")
            == (source / "docs/marked-pair.svg").read_bytes(), "paired crossing markers differ")
    require((work / "marked.json").read_bytes() == (source / "docs/studio-both.json").read_bytes(),
            "rings changed the report")
    require(cli(*marks, "--bridges", "3") == (source / "docs/bridges.svg").read_bytes(),
            "installed broadcast bridges differ")
    require(cli(*patch, "--sift-starts", "8", "--bridges", "11")
            == (source / "docs/bridges-mix.svg").read_bytes(), "patch bay bridges differ")
    require(cli(live[0], "--compare", studio[0], "--compare-view", "both", "--direction", "auto",
                "--fit", "1280x720", "--geometry", "--bridges", "3", "--report", "gaps.json")
            == (source / "docs/bridges-both.svg").read_bytes(), "paired bridges differ")
    require((work / "gaps.json").read_bytes() == (source / "docs/studio-both.json").read_bytes(),
            "bridges changed the route geometry")
    mixed = cli(source / "examples/lanes-next.rank", "--output-format", "csv")
    require(cli("--input-format", "auto", "--compare", source / "examples/lanes.rank",
                "--compare-view", "both", "--report", "mixed.json", data=mixed)
            == (source / "docs/lanes.svg").read_bytes(), "mixed-input SVG differs")
    require((work / "mixed.json").read_bytes() == (source / "docs/lanes.json").read_bytes(),
            "mixed-input report differs")
    old, new = source / "examples/release.rank", source / "examples/release-next.rank"
    require(cli(new, "--compare", old, "--output-format", "changes") ==
            (source / "docs/changes.json").read_bytes(), "installed comparison differs")
    require(cli(new, "--compare", "-", data=old.read_bytes()) ==
            (source / "docs/release-changes.svg").read_bytes(), "installed comparison SVG differs")
    require(cli(new, "--compare", old, "--compare-view", "before") ==
            (source / "docs/baseline.svg").read_bytes(), "installed baseline SVG differs")
    require(cli(new, "--compare", old, "--compare-view", "both", "--report", "both revisions.json")
            == (source / "docs/pair.svg").read_bytes(), "installed paired SVG differs")
    require((work / "both revisions.json").read_bytes() == (source / "docs/pair.json").read_bytes(),
            "installed paired report differs")
    require(cli(source / "examples/lanes-next.rank", "--compare", source / "examples/lanes.rank",
                "--compare-view", "both", "--align-order", "--report", "aligned panels.json")
            == (source / "docs/aligned.svg").read_bytes(), "installed aligned SVG differs")
    require((work / "aligned panels.json").read_bytes() == (source / "docs/aligned.json").read_bytes(),
            "installed aligned report differs")
    require(cli(source / "examples/restoration-next.rank", "--compare", source / "examples/restoration.rank",
                "--change-context", "1", "--compare-view", "both", "--report", "edit context.json")
            == (source / "docs/context-review.svg").read_bytes(), "installed context SVG differs")
    require((work / "edit context.json").read_bytes() == (source / "docs/context-review.json").read_bytes(),
            "installed context report differs")
    require(cli(new, "--compare", old, "--compare-view", "both", "--fit", "1600x400",
                "--direction", "auto", "--report", "wide pair.json")
            == (source / "docs/wide-pair.svg").read_bytes(), "installed fitted pair SVG differs")
    require((work / "wide pair.json").read_bytes() == (source / "docs/wide-pair.json").read_bytes(),
            "installed fitted pair report differs")
    limits = (source / "examples/lanes-next.rank", "--compare", source / "examples/lanes.rank",
              "--compare-view", "both", "--check", "--max-reversed-pairs", "0", "--max-layer-moves", "7")
    cli(*limits, "--report", "movement checks.json", status=3)
    require((work / "movement checks.json").read_bytes() == (source / "docs/movement-check.json").read_bytes(),
            "installed movement witness differs")
    cli(*limits, "--align-order")
    cli(new, "--compare", old, "--check", "--acyclic", status=3)
    cli(new, "--compare", old, "--check", "--unchanged", status=3)
    cli(new, "--compare", new, "--check", "--unchanged")
    braid = (source / "examples/braid.rank").read_bytes()
    cli("--order-file", source / "examples/channels.order", "--output-format", "order",
        "-o", "mixer lanes.order", data=braid)
    cli("--order-file", "mixer lanes.order", "--check", "--require-optimal", "--max-crossings", "1",
        data=braid)
    replay = cli("--reuse-order", "mixer lanes.order", "--explain-crossings", "--report",
                 "replay.json", data=(source / "examples/second-show.rank").read_bytes())
    require(replay == (source / "docs/second-show.svg").read_bytes(), "installed replay diagram differs")
    require((work / "replay.json").read_bytes() == (source / "docs/second-show.json").read_bytes(),
            "installed replay report differs")
    require(cli("--order-file", "mixer lanes.order", "--output-format", "order", data=braid)
            == (work / "mixer lanes.order").read_bytes(), "installed order replay changed")
    for fmt in ("rank", "dot", "json", "csv"):
        help_page = cli("--help", fmt)
        data = help_page.split(b"Begin example\n", 1)[1].split(b"End example", 1)[0]
        cli("--input-format", fmt, "--check", "--acyclic", data=data, status=3)
        cli("--input-format", fmt, "-o", f"from {fmt}.svg", data=data)
        require(cli("--input-format", "auto", data=data) == (work / f"from {fmt}.svg").read_bytes(),
                f"automatic detection of {fmt}")
        text = cli("--input-format", fmt, "--output-format", "rank", data=data)
        require(cli("--output-format", "rank", data=text) == text, f"noncanonical rank export from {fmt}")
        require(cli(data=text) == (work / f"from {fmt}.svg").read_bytes(), f"rank conversion from {fmt}")
    require(len({p.read_bytes() for p in work.glob("from *.svg")}) == 1, "help examples disagree")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--make", default="make")
    args = parser.parse_args()
    release = version()
    name = "rankline-" + release
    archive = ROOT / "build" / (name + "-source.tar.gz")
    env = dict(os.environ, LC_ALL="C", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    for key in ("MAKEFLAGS", "GNUMAKEFLAGS", "MFLAGS", "MAKELEVEL", "DESTDIR", "PREFIX", "BINDIR"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix="release check ", dir=ROOT / "build") as scratch:
        folder = Path(scratch)
        source = unpack(archive, folder, name)
        documents(source)
        readme = (source / "README.md").read_text(encoding="utf-8")
        require(f"release={name}\n" in readme, "extraction example must match the archive")

        # Exercise command-line flag overrides in the one clean build. The
        # native tests include headers from src/ through the project's -I flag.
        flags = ["CPPFLAGS=" + env.get("CPPFLAGS", "-DRANKLINE_DISTCHECK"),
                 "CXXFLAGS=" + env.get("CXXFLAGS", "-O2")]

        def make(*targets):
            subprocess.run([args.make, "-j1", *flags, *targets], cwd=source, env=env, check=True)

        make()
        staging = folder / "staged files"
        make("install", "DESTDIR=" + str(staging), "PREFIX=/local tools")
        binary = staging / "local tools/bin/rankline"
        require(binary.is_file() and os.access(binary, os.X_OK), "binary was not staged")
        installed(binary, folder / "independent working directory", source, release)
        make("test", "check-demo", "package")
        require(archive.read_bytes() == (source / "build" / archive.name).read_bytes(),
                "reproduced archive differs")
    print(f"{name} clean build, installed CLI, docs, tests, demos and repack passed")
    print(f"SHA256 {hashlib.sha256(archive.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
