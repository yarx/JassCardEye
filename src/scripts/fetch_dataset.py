"""Brings a dataset that was rendered elsewhere onto the machine that trains.

    python src/scripts/fetch_dataset.py table3d-20k output/extra
    python src/scripts/fetch_dataset.py --upload table3d-20k output/dataset3d

The 2D dataset is generated on the pod because its seed is its identity and rendering it is cheap. The
3D sequences need Blender and hours, so they are rendered once and kept as `00-datasets/<name>.tar` beside
the runs; the prefix sorts behind every run id. Standard library only.
"""

from __future__ import annotations

import argparse
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runstore  # noqa: E402

PREFIX = "00-datasets"
SOURCES_OF_TRUTH = ("classes.txt", "images", "detect/labels", "locate/labels")


def fetch(name: str, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(runstore.blob_url(f"{PREFIX}/{name}.tar"), timeout=60) as response:
        with tarfile.open(fileobj=response, mode="r|") as archive:
            archive.extractall(target, filter="data")
    print(f"   {name}: {sum(1 for _ in (target / 'images').iterdir())} images in {target}")


def upload(name: str, source: Path) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        archive_path = Path(scratch) / f"{name}.tar"
        with tarfile.open(archive_path, "w") as archive:
            for part in SOURCES_OF_TRUTH:
                archive.add(source / part, arcname=part)
        runstore.az("storage", "blob", "upload", "--account-name", runstore.account(),
                    "--container-name", runstore.CONTAINER, "--name", f"{PREFIX}/{name}.tar",
                    "--file", str(archive_path), "--overwrite", "--only-show-errors", *runstore.az_auth())
        print(f"   {name}: {archive_path.stat().st_size / 1e6:.0f} MB uploaded")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--upload", action="store_true", help="send the folder instead of fetching into it")
    arguments = parser.parse_args()
    (upload if arguments.upload else fetch)(arguments.name, arguments.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
