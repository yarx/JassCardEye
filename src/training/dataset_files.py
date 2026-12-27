from __future__ import annotations

import shutil
from pathlib import Path


def read_class_names(dataset: Path) -> list[str]:
    names = [n.strip() for n in (dataset / "classes.txt").read_text().splitlines() if n.strip()]
    if not names:
        raise SystemExit(f"classes.txt in {dataset} is empty")
    return names


def link_or_copy_file(link: Path, source: Path) -> None:
    """Hard-link a file, or copy it where that is not possible (different volume, odd file system).

    Deliberately not a symlink: Ultralytics resolves those before deriving the class from the parent
    folder, which would throw the class away.
    """
    if link.exists() or link.is_symlink():
        link.unlink()
    try:
        link.hardlink_to(source)
    except (OSError, NotImplementedError):
        shutil.copy2(source, link)
