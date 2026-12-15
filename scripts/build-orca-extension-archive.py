#!/usr/bin/env python3
"""Build the stand-alone archive of the optional Orca extension.

The archive lets someone who installed ScanOCR without a package that ships
the extension install it without the repository. It keeps the repository
layout, so the same command works inside it:

    tar xf scanocr-orca-extension-X.Y.Z.tar.gz
    cd scanocr-orca-extension-X.Y.Z
    ./scripts/install-orca-extension.sh

Usage: build-orca-extension-archive.py OUTPUT_DIRECTORY
The version is read from scanocr/__init__.py. The archive is reproducible:
names are sorted, owners are root, and times come from SOURCE_DATE_EPOCH.
"""

import gzip
import io
import os
from pathlib import Path
import re
import sys
import tarfile

ROOT = Path(__file__).resolve().parent.parent
EXTENSION = Path("orca-extension") / "scanocr"
INSTALLER = Path("scripts") / "install-orca-extension.sh"


def version() -> str:
    source = (ROOT / "scanocr" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"$', source, re.MULTILINE)
    if match is None:
        raise SystemExit("scanocr/__init__.py does not define __version__")
    return match.group(1)


def members() -> list[tuple[Path, int]]:
    """The files of the archive, relative to the repository, with their mode."""
    files = [(EXTENSION / "__init__.py", 0o644)]
    files += [
        (catalog.relative_to(ROOT), 0o644)
        for catalog in sorted((ROOT / EXTENSION / "locale").glob("*/LC_MESSAGES/scanocr.mo"))
    ]
    files += [(INSTALLER, 0o755), (Path("LICENSE"), 0o644)]
    return files


def build(output_directory: Path) -> Path:
    prefix = f"scanocr-orca-extension-{version()}"
    mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for relative, mode in sorted(members()):
            data = (ROOT / relative).read_bytes()
            info = tarfile.TarInfo(f"{prefix}/{relative.as_posix()}")
            info.size = len(data)
            info.mode = mode
            info.mtime = mtime
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            archive.addfile(info, io.BytesIO(data))
    output_directory.mkdir(parents=True, exist_ok=True)
    destination = output_directory / f"{prefix}.tar.gz"
    with open(destination, "wb") as raw, gzip.GzipFile(
        filename="", mode="wb", fileobj=raw, mtime=mtime
    ) as compressed:
        compressed.write(buffer.getvalue())
    return destination


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("Usage: build-orca-extension-archive.py OUTPUT_DIRECTORY", file=sys.stderr)
        return 2
    print(build(Path(arguments[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
