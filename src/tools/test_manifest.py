"""Checks when a training run, and each of its variants, counts as finished.

That verdict decides more than the wording of a message: a release started without a run id ships
the newest run whose manifest says finished. It does not follow a variant's exit code - a variant
can abort while Python shuts down, after all of its results are written - but what the variant left
behind. `src/scripts/write_manifest.py` decides that, and this is what holds the rule to account.
It also checks that the manifest records the recipe of a run: what was trained on, from where and how.
Runs in CI, needs nothing but the standard library.

    python src/tools/test_manifest.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "src" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parent / "training"))
from notify import text_for  # noqa: E402
from write_manifest import ABORTED_AFTER_COMPLETION, variant_record  # noqa: E402

EPOCHS = 20
FAILURES: list[str] = []


def variant(root: Path, name: str, *, exit_code: int = 0, epochs: int = EPOCHS, best: bool = True,
            metrics: dict | None = None) -> None:
    """A variant's folder as the run script leaves it: run.json, and best.pt once an epoch improved."""
    folder = root / name
    (folder / "weights").mkdir(parents=True, exist_ok=True)
    if best:
        (folder / "weights" / "best.pt").write_bytes(b"weights")
    if metrics is None:
        metrics = {"mAP50": 0.93, "mAP50_95": 0.91, "best_epoch": epochs,
                   "epochs_completed": epochs, "fitness": 0.92}
    (folder / "run.json").write_text(json.dumps(
        {"variant": name, "train_seconds": 3600, "exit_code": exit_code, "metrics": metrics}))


def check(what: str, record: dict, state: str, note: str | None = None) -> None:
    # An unreadable run.json carries the parser's message as its note, which is not worth pinning.
    ok = record.get("state") == state and (state == "unreadable" or record.get("note") == note)
    said = record.get("state", "?") + (f", {record['note']}" if record.get("note") else "")
    print(f"  {'ok  ' if ok else 'FAIL'} {what}: {said}")
    if not ok:
        FAILURES.append(f"{what}: expected {state}{', ' + note if note else ''}, got {said}")


def test_variants() -> None:
    print("a variant:")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        variant(root, "c")
        check("every epoch, best.pt, exit 0", variant_record(root, "c", EPOCHS), "finished")

        variant(root, "b2", exit_code=134)
        check("every epoch, best.pt, then aborted while Python shut down",
              variant_record(root, "b2", EPOCHS), "finished", ABORTED_AFTER_COMPLETION)

        # The case best.pt and run.json alone would get wrong: Ultralytics writes best.pt after the first
        # epoch that improves, and the run script writes run.json after a crash as well.
        variant(root, "died", exit_code=137, epochs=12)
        check("died in epoch 12 of 20 - best.pt and run.json there all the same",
              variant_record(root, "died", EPOCHS), "failed")

        variant(root, "no-weights", best=False)
        check("every epoch in the metrics, but no best.pt", variant_record(root, "no-weights", EPOCHS), "failed")

        variant(root, "no-epoch", exit_code=1, best=False,
                metrics={"epochs_completed": 0, "note": "no results.csv at output/training/x/results.csv"})
        check("never finished an epoch", variant_record(root, "no-epoch", EPOCHS), "failed")

        variant(root, "unranked", metrics={"epochs_completed": EPOCHS, "note": "no rankable metric"})
        check("exit 0 and best.pt, but no metric that could be ranked",
              variant_record(root, "unranked", EPOCHS), "failed")

        variant(root, "nan", metrics={"mAP50": float("nan"), "mAP50_95": float("nan"), "best_epoch": 0,
                                      "epochs_completed": EPOCHS, "fitness": float("nan")})
        check("a fitness that is not a number", variant_record(root, "nan", EPOCHS), "failed")

        check("not trained yet", variant_record(root, "later", EPOCHS), "pending")

        (root / "cut-off").mkdir()
        (root / "cut-off" / "run.json").write_text("{\"variant\": ")
        check("run.json cut off", variant_record(root, "cut-off", EPOCHS), "unreadable")


def start(root: Path, variants: str, *recipe: str) -> None:
    subprocess.run([sys.executable, str(SCRIPTS / "write_manifest.py"), "--artifacts", str(root),
                    "--init", "--run-id", "test", "--variants", variants, "--size", "n", "--count", "500",
                    "--seed", "1", "--epochs", str(EPOCHS), "--imgsz", "640", "--batch", "64",
                    "--git-sha", "0000000", *recipe], check=True, capture_output=True)


def finish(root: Path, variants: str, *extra: str) -> subprocess.CompletedProcess:
    """A manifest for these variants, then the end of the run - through the script, as the run does it."""
    start(root, variants)
    return subprocess.run([sys.executable, str(SCRIPTS / "write_manifest.py"), "--artifacts", str(root),
                           "--finish", *extra], capture_output=True, text=True)


def expect(what: str, root: Path, result: subprocess.CompletedProcess, printed: str) -> None:
    manifest = json.loads((root / "manifest.json").read_text())
    state = printed.split()[0]
    ok = (result.returncode == 0 and result.stdout.strip() == printed
          and manifest["state"] == state and manifest["finished_at"])
    print(f"  {'ok  ' if ok else 'FAIL'} {what}: {result.stdout.strip() or result.stderr.strip()}")
    if not ok:
        FAILURES.append(f"{what}: expected '{printed}', got '{result.stdout.strip()}' "
                        f"and state {manifest['state']}")


def test_runs() -> None:
    print("\na run, through write_manifest.py --finish (prints the state and the variants that did not finish):")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Four complete variants, of which b2 aborted after completing.
        for name in ("c", "b1", "a"):
            variant(root, name)
        variant(root, "b2", exit_code=134)
        expect("four complete variants, one aborted afterwards", root, finish(root, "c,b1,b2,a"), "finished 0")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        variant(root, "c")
        variant(root, "b1", exit_code=137, epochs=12)
        expect("one variant died in its twelfth epoch", root, finish(root, "c,b1"), "failed 1")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        variant(root, "c")
        expect("one variant never ran", root, finish(root, "c,a"), "failed 1")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        variant(root, "c")
        result = finish(root, "c", "--state", "finished")
        ok = result.returncode != 0 and "--finish decides the state itself" in result.stderr
        print(f"  {'ok  ' if ok else 'FAIL'} --finish refuses a --state beside it")
        if not ok:
            FAILURES.append("--finish accepted a --state beside it")


def test_recipe() -> None:
    print("\nwhat a run was trained with:")
    unused = ("--fine-tune-rate", "0.002")
    plain = {"start_run": None, "fine_tune_rate": None, "extra_dataset": None, "extra_repeat": None,
             "whole_cards": False, "camera_colours": False, "camera_effects": False, "close_mosaic": None}
    fine_tuned = {"start_run": "20260101-1200-abc1234", "fine_tune_rate": 0.002, "extra_dataset": "table3d",
                  "extra_repeat": 1, "whole_cards": True, "camera_colours": True, "camera_effects": True,
                  "close_mosaic": 1}
    options = ("--start-run", "20260101-1200-abc1234", "--fine-tune-rate", "0.002", "--extra-dataset",
               "table3d", "--extra-repeat", "1", "--whole-cards", "--camera-colours", "--camera-effects",
               "--close-mosaic", "1")
    for what, given, expected in (("a plain run", unused, plain), ("a fine-tuning", options, fine_tuned)):
        with tempfile.TemporaryDirectory() as tmp:
            start(Path(tmp), "c", *given)
            recorded = json.loads((Path(tmp) / "manifest.json").read_text())["recipe"]
        print(f"  {'ok  ' if recorded == expected else 'FAIL'} {what}")
        if recorded != expected:
            FAILURES.append(f"{what}: expected {expected}, got {recorded}")


def test_second_stage() -> None:
    print("\na run of one deck with a second stage:")
    stage = ("--deck", "french", "--fine-tune-count", "200", "--fine-tune-seed", "5", "--fine-tune-dataset", "table3d",
             "--fine-tune-epochs", "4", "--fine-tune-batch", "32", "--fine-tune-close-mosaic", "1",
             "--fine-tune-rate", "0.002")
    recorded = {"count": 200, "seed": 5, "extra_dataset": "table3d", "epochs": 4, "batch": 32,
                "fine_tune_rate": 0.002, "close_mosaic": 1}
    for what, base_epochs, final_epochs, printed in (
            ("both stages complete", EPOCHS, 4, "finished 0"),
            ("the first stage died in its twelfth epoch", 12, 4, "failed 1"),
            ("the second stage stopped after two of its four epochs", EPOCHS, 2, "failed 1"),
            ("the second stage never ran", EPOCHS, None, "failed 1")):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            variant(root, "c-base", epochs=base_epochs)
            if final_epochs is not None:
                variant(root, "c", epochs=final_epochs)
            start(root, "c", *stage)
            result = subprocess.run([sys.executable, str(SCRIPTS / "write_manifest.py"), "--artifacts", str(root),
                                     "--finish"], capture_output=True, text=True)
            expect(what, root, result, printed)
            manifest = json.loads((root / "manifest.json").read_text())
            if (manifest["config"]["deck"], manifest["fine_tune"], list(manifest["variants"])) != (
                    "french", recorded, ["c-base", "c"]):
                FAILURES.append(f"{what}: the manifest does not record the deck and both stages: {manifest}")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        start(root, "c")
        manifest = json.loads((root / "manifest.json").read_text())
        ok = manifest["config"]["deck"] == "both" and manifest["fine_tune"] is None and list(manifest["variants"]) == ["c"]
        print(f"  {'ok  ' if ok else 'FAIL'} a run without a second stage records none, over both decks")
        if not ok:
            FAILURES.append(f"a run without a second stage records {manifest}")


def test_message() -> None:
    print("\nwhat the message about a run says:")
    with tempfile.TemporaryDirectory() as tmp:
        start(Path(tmp), "c", "--deck", "german", "--fine-tune-count", "200", "--fine-tune-epochs", "4")
        text = text_for(json.loads((Path(tmp) / "manifest.json").read_text()), "started", "")
    ok = "deck german" in text and "then 4 epochs · 200 images" in text
    print(f"  {'ok  ' if ok else 'FAIL'} the deck and the second stage")
    if not ok:
        FAILURES.append(f"the message names neither deck nor second stage: {text}")


def main() -> int:
    test_variants()
    test_runs()
    test_recipe()
    test_second_stage()
    test_message()
    if FAILURES:
        print("\nFAILED:")
        for failure in FAILURES:
            print(f"  {failure}")
        return 1
    print("\nall manifest checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
