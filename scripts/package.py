"""Create a deterministic, source-only tar.gz under build/ using the CLI version."""

import gzip
import hashlib
import io
from pathlib import Path
import re
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = (".gitignore", "Makefile", "README.md", "src/*.cpp", "src/*.hpp",
            "tests/*.cpp", "tests/*.hpp", "tests/*.py", "scripts/*.py", "examples/*.rank", "examples/*.dot", "examples/*.json", "examples/*.csv", "examples/*.order",
            "docs/*.md", "docs/*.svg", "docs/*.json")


def version():
    return re.search(r'version\[\] = "rankline ([0-9.]+)"',
                        (ROOT / "src/main.cpp").read_text(encoding="utf-8")).group(1)


def main():
    name = "rankline-" + version()
    target = ROOT / "build" / (name + "-source.tar.gz")
    target.parent.mkdir(exist_ok=True)
    files = sorted({p for pattern in PATTERNS for p in ROOT.glob(pattern)})
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as out:
            for file in files:
                if file.is_symlink() or not file.is_file():
                    raise ValueError(f"expected a regular source file: {file}")
                data = file.read_bytes()
                data.decode("utf-8")  # Exclude unexpected binary files.
                info = tarfile.TarInfo(f"{name}/{file.relative_to(ROOT).as_posix()}")
                info.mode = 0o644
                info.size = len(data)
                out.addfile(info, io.BytesIO(data))
    data = compressed.getvalue()
    target.write_bytes(data)
    print(f"{target.name}: {len(files)} files, {len(data)} bytes")
    print(f"SHA256 {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
