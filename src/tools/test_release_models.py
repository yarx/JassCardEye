"""Checks which models a release accepts: exactly the approved run of every deck, nothing beside them.

    python src/tools/test_release_models.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src" / "scripts"), str(REPO / "src" / "training")]
from decks import deck_ids  # noqa: E402
from release_models import approved_runs, model_name, problems  # noqa: E402

RUNS = {"french": "run-f", "german": "run-g", "invented": "run-i"}
EXTENSIONS = ["tflite", "labels.txt"]
FAILED = []


def check(what: str, holds: bool) -> None:
    print(f"{'ok  ' if holds else 'FAIL'} {what}")
    if not holds:
        FAILED.append(what)


def fill(folder: Path, recorded: dict[str, str], files: list[str]) -> Path:
    folder.mkdir()
    for file in files:
        (folder / file).touch()
    (folder / "models.json").write_text(json.dumps({"models": {n: {"run_id": r} for n, r in recorded.items()}}))
    return folder


def main() -> int:
    recorded = {model_name("c", deck): run for deck, run in RUNS.items()}
    files = [f"JassCardEye-{name}.{extension}" for name in recorded for extension in EXTENSIONS]
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)

        def found(name: str, record: dict[str, str], present: list[str]) -> list[str]:
            return problems(fill(root / name, record, present), EXTENSIONS, RUNS)

        check("the approved models and nothing else pass", found("complete", recorded, files) == [])
        check("a missing model is refused", len(found("missing", recorded, files[2:])) == 2)
        check("a model without its labels is refused", len(found("labels", recorded, files[:-1])) == 1)
        check("an extra model is refused", len(found("extra", recorded, [*files, "JassCardEye-c.tflite"])) == 1)
        check("a model of another run is refused", len(found("other", {**recorded, "c-german": "run-x"}, files)) == 1)
        check("two decks swapped are refused",
              len(found("swapped", {**recorded, "c-german": "run-f", "c-french": "run-g"}, files)) == 2)
        check("a leftover record is refused", len(found("leftover", {**recorded, "c": "run-f"}, files)) == 1)
        check("an empty folder is refused", len(problems(root / "nowhere", EXTENSIONS, RUNS)) == 9)

        (root / "runs.json").write_text(json.dumps({"french": "run-f", "german": ""}))
        try:
            approved_runs(root / "runs.json")
            check("a deck without an approved run is refused", False)
        except SystemExit as refusal:
            check("a deck without an approved run is refused", "german" in str(refusal))

    check("a model of every deck keeps the variant's name", model_name("a", "both") == "a")
    named = json.loads((REPO / "src" / "app" / "model_runs.json").read_text())
    check("model_runs.json names decks that exist", bool(named) and set(named) <= set(deck_ids()))

    print(f"\n{len(FAILED)} failed" if FAILED else "\nall release model checks passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
