"""Brings the best weights of an earlier run onto the machine that trains, to start from them.

    python src/scripts/fetch_weights.py 20260917-0000-75d6401 c output/start.pt
"""

from __future__ import annotations

import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runstore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_id")
    parser.add_argument("variant")
    parser.add_argument("target", type=Path)
    arguments = parser.parse_args()
    arguments.target.parent.mkdir(parents=True, exist_ok=True)
    source = runstore.blob_url(f"{arguments.run_id}/{arguments.variant}/weights/best.pt")
    with urllib.request.urlopen(source, timeout=60) as response, arguments.target.open("wb") as target:
        shutil.copyfileobj(response, target)
    print(f"   {arguments.target}: {arguments.target.stat().st_size / 1e6:.1f} MB from {arguments.run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
