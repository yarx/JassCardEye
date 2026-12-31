"""The models a release ships: one detector per deck, each from the training run approved for it.

`src/app/model_runs.json` names that run for every deck, and its decks are the models both apps need. A
release takes nothing else: `src/training/fetch_run.py --approved` fetches and exports exactly these runs,
and the release scripts ask here whether the folder an app bundles holds them.

    python3 src/scripts/release_models.py src/app/ios/Models mlpackage
    python3 src/scripts/release_models.py src/app/android/app/src/main/assets/models tflite labels.txt

Prints every problem and exits non-zero when a model is missing, comes from another run, or lies there
beside the approved ones.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src" / "training"))
from decks import EVERY_DECK  # noqa: E402

MODEL_RUNS = REPO / "src" / "app" / "model_runs.json"
RELEASE_VARIANT = "c"
PREFIX = "JassCardEye-"


def model_name(variant: str, deck: str) -> str:
    return variant if deck == EVERY_DECK else f"{variant}-{deck}"


def approved_runs(path: Path = MODEL_RUNS) -> dict[str, str]:
    runs = json.loads(path.read_text())
    unnamed = sorted(deck for deck, run_id in runs.items() if not run_id)
    if not runs or unnamed:
        raise SystemExit(f"{path} names no training run for {', '.join(unnamed) or 'any deck'}")
    return runs


def bundled_models(folder: Path, extension: str) -> set[str]:
    return {file.name[len(PREFIX):-len(extension) - 1] for file in folder.glob(f"{PREFIX}*.{extension}")}


def recorded_runs(folder: Path) -> dict[str, str]:
    record = folder / "models.json"
    if not record.exists():
        return {}
    return {name: model.get("run_id") for name, model in json.loads(record.read_text())["models"].items()}


def problems(folder: Path, extensions: list[str], runs: dict[str, str]) -> list[str]:
    needed = {model_name(RELEASE_VARIANT, deck): run_id for deck, run_id in runs.items()}
    recorded = recorded_runs(folder)
    found = []
    for extension in extensions:
        bundled = bundled_models(folder, extension)
        found += [f"{PREFIX}{name}.{extension} is missing" for name in sorted(needed.keys() - bundled)]
        found += [f"{PREFIX}{name}.{extension} is not part of a release - remove it"
                  for name in sorted(bundled - needed.keys())]
    found += [f"models.json names the run {recorded.get(name)} for {name}, approved is {run_id}"
              for name, run_id in sorted(needed.items()) if recorded.get(name) != run_id]
    found += [f"models.json names {name}, which is not part of a release"
              for name in sorted(recorded.keys() - needed.keys())]
    return found


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    folder, runs = Path(sys.argv[1]), approved_runs()
    found = problems(folder, sys.argv[2:], runs)
    for problem in found:
        print(f"{folder}: {problem}", file=sys.stderr)
    if not found:
        for deck, run_id in runs.items():
            print(f"   {PREFIX}{model_name(RELEASE_VARIANT, deck)} from run {run_id}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
