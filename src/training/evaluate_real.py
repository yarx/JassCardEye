"""Counts what a detector would do on the real validation set, frame by frame, the way the apps decide.

    src/training/.venv/bin/python src/training/evaluate_real.py output/training/c/weights/best.pt
    python evaluate_real.py src/app/android/app/src/main/assets/models/JassCardEye-c.tflite   # needs ai-edge-litert

A `.pt` is read by Ultralytics; a `.tflite` - the model the Android app ships - through LiteRT and the
Android app's own decoding (`decode` in src/tools/compare_capture.py), with its labels file beside it.

Ultralytics' validation reports mAP - how well boxes and classes rank - but the question for a counting
app is simpler and harsher: on a frame, does the best detection above the apps' threshold name the right
card, the wrong one, or nothing? A card named that is not on the pile puts a wrong number on the slate,
which is why every change is judged by these false counts first (context/architecture/recognition.md); a
miss only costs a frame, because the stability rule waits for the next.

Every frame of data/real/val is asked once, as the apps ask: the whole square at 640, the best-scoring
detection of the deck in play (the deck is in the sample's name; card-free photos have none, so any card
counts against them), kept when its score reaches the threshold. Single frames only - the stability rule,
which needs several frames to agree, is not applied, so these are the raw errors it has to catch.

A model of one deck is asked with --deck: the frames of that deck, and the card-free photos with that deck
in play, so that a model of both decks can be held against it.

Prints a table and, with --json, writes the numbers for a comparison of several models.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from decks import cards_of, deck_ids, deck_in_name

ROOT = Path(__file__).resolve().parents[2]
APP_THRESHOLD = 0.6          # both apps count with this (context/architecture/recognition.md)


def ultralytics_detections(weights: Path, device: str | None):
    """Every detection of a .pt model per image, as (class name, score)."""
    from ultralytics import YOLO

    model = YOLO(str(weights))
    names = model.names

    def detect(batch: list[Path]) -> list[list[tuple[str, float]]]:
        results = model.predict([str(p) for p in batch], imgsz=640, conf=0.05, verbose=False, device=device)
        return [[(names[int(b.cls)], float(b.conf)) for b in r.boxes] for r in results]
    return detect


def litert_detections(weights: Path):
    """The shipped LiteRT model, read and decoded as the Android app does it."""
    import sys

    import numpy as np
    from ai_edge_litert.interpreter import Interpreter
    from PIL import Image

    sys.path.insert(0, str(ROOT / "src" / "tools"))
    from compare_capture import SIZE, decode

    names = weights.with_suffix(".labels.txt").read_text().splitlines()
    interpreter = Interpreter(model_path=str(weights))
    interpreter.allocate_tensors()
    source, target = interpreter.get_input_details()[0], interpreter.get_output_details()[0]

    def detect(batch: list[Path]) -> list[list[tuple[str, float]]]:
        found = []
        for path in batch:
            pixels = np.asarray(Image.open(path).convert("RGB").resize((SIZE, SIZE), Image.BILINEAR), dtype=np.float32)[None] / 255.0
            if source["shape"][1] == 3:
                pixels = pixels.transpose(0, 3, 1, 2)
            interpreter.set_tensor(source["index"], pixels)
            interpreter.invoke()
            found.append([(r.label, r.score) for r in decode(interpreter.get_tensor(target["index"])[0], names, 1.0)])
        return found
    return detect


def source_of(stem: str) -> tuple[str, int | None]:
    name, _, number = stem.rpartition("_")
    if not number.isdigit():
        return stem, None
    return (name, int(number)) if "_video_" in name else (stem, None)


def series_of(stem: str) -> str:
    name, _, number = stem.rpartition("_")
    return name if name and number.isdigit() else stem


def pile_context(frames: list[tuple[str, str | None]]) -> dict[str, tuple[set[str], str | None]]:
    ordered = sorted(frames, key=lambda f: source_of(f[0])[1])
    first_seen: dict[str, int] = {}
    for i, (_, card) in enumerate(ordered):
        if card is not None:
            first_seen.setdefault(card, i)
    context = {}
    for i, (stem, _) in enumerate(ordered):
        on_pile = {c for c, at in first_seen.items() if at <= i}
        later = [(at, c) for c, at in first_seen.items() if at > i]
        context[stem] = (on_pile, min(later)[1] if later else None)
    return context


def evaluate(weights: Path, dataset: Path, threshold: float, device: str | None, only: str | None = None) -> dict:
    names = (dataset / "classes.txt").read_text().split()
    detect = litert_detections(weights) if weights.suffix == ".tflite" else ultralytics_detections(weights, device)
    decks = deck_ids()
    cards = {deck: cards_of(deck) for deck in decks}
    in_play = {image: deck_in_name(image.stem, decks) or only for image in sorted((dataset / "images").glob("*.jpg"))}
    images = [image for image, deck in in_play.items() if only in (None, deck)]

    truth: dict[str, str | None] = {}
    for image in images:
        label = dataset / "detect" / "labels" / f"{image.stem}.txt"
        text = label.read_text().split() if label.exists() else []
        truth[image.stem] = names[int(text[0])] if text else None
    videos: dict[str, list[tuple[str, str | None]]] = {}
    for stem, card in truth.items():
        source, place = source_of(stem)
        if place is not None:
            videos.setdefault(source, []).append((stem, card))
    context = {stem: c for frames in videos.values() for stem, c in pile_context(frames).items()}

    frames: list[dict] = []
    for start in range(0, len(images), 32):
        batch = images[start:start + 32]
        for image, detections in zip(batch, detect(batch)):
            deck = in_play[image]
            best = None
            for name, score in detections:
                if deck is not None and name not in cards[deck]:
                    continue                                   # the other deck is not a card tonight
                if best is None or score > best[1]:
                    best = (name, score)
            said = best[0] if best is not None and best[1] >= threshold else None
            card = truth[image.stem]
            on_pile, next_card = context.get(image.stem, ({card} - {None}, None))
            if said is None:
                outcome = "missed" if card is not None else "abstained"
            elif said == card:
                outcome = "correct"
            elif said in on_pile:
                outcome = "already on the pile"
            elif said == next_card:
                outcome = "next card"
            else:
                outcome = "false count"
            frames.append({"image": image.stem, "series": series_of(image.stem), "truth": card, "said": said,
                           "score": None if best is None else round(best[1], 3), "outcome": outcome})
    return {"weights": str(weights), "threshold": threshold, **summarise(frames), "frames": frames}


def summarise(frames: list[dict]) -> dict:
    positives = [f for f in frames if f["truth"] is not None]
    negatives = [f for f in frames if f["truth"] is None]
    false = [f for f in frames if f["outcome"] == "false count"]
    counts = {
        "positives": len(positives),
        "negatives": len(negatives),
        "correct": sum(f["outcome"] == "correct" for f in positives),
        "missed": sum(f["outcome"] == "missed" for f in positives),
        "wrong_card": sum(f["said"] not in (None, f["truth"]) for f in positives),
        "card_on_negative": sum(f["said"] is not None for f in negatives),
        "already_on_pile": sum(f["outcome"] == "already on the pile" for f in frames),
        "next_card": sum(f["outcome"] == "next card" for f in frames),
        "false_counts": len(false),
        "false_on_positive": sum(f["truth"] is not None for f in false),
        "false_on_negative": sum(f["truth"] is None for f in false),
    }
    total = counts["positives"] + counts["negatives"]
    for rate, (n, d) in RATES.items():
        counts[rate] = round(counts[n] / max(1, total if d == "frames" else counts[d]), 4)
    return counts


BOOTSTRAP = 2000
BOOTSTRAP_SEED = 0
RATES = {
    "recall": ("correct", "positives"),
    "miss_rate": ("missed", "positives"),
    "false_count_rate": ("false_counts", "frames"),
    "false_on_positive_rate": ("false_on_positive", "positives"),
    "false_on_negative_rate": ("false_on_negative", "negatives"),
}


def resampled(results: list[dict]) -> list[dict]:
    import numpy as np

    series = sorted({f["series"] for f in results[0]["frames"]})
    keys = sorted({k for pair in RATES.values() for k in pair})
    tables = []
    for r in results:
        grouped: dict[str, list[dict]] = {}
        for f in r["frames"]:
            grouped.setdefault(f["series"], []).append(f)
        rows = []
        for s in series:
            counts = summarise(grouped[s])
            counts["frames"] = counts["positives"] + counts["negatives"]
            rows.append([counts[k] for k in keys])
        tables.append(np.array(rows, dtype=float))
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    weights = np.array([np.bincount(rng.integers(0, len(series), len(series)), minlength=len(series))
                        for _ in range(BOOTSTRAP)])

    def rates(table) -> dict:
        totals = weights @ table
        column = {k: totals[:, i] for i, k in enumerate(keys)}
        return {rate: column[n] / np.maximum(1, column[d]) for rate, (n, d) in RATES.items()}

    def interval(values) -> list[float]:
        return [round(float(v), 4) for v in np.percentile(values, [2.5, 97.5])]

    drawn = [rates(t) for t in tables]
    out = []
    for i, r in enumerate(results):
        entry = {"recordings": len(series), "interval": {k: interval(v) for k, v in drawn[i].items()}}
        if i:
            entry["difference_to_first"] = {k: [round(r[k] - results[0][k], 4), *interval(drawn[i][k] - drawn[0][k])]
                                            for k in RATES}
        out.append(entry)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("weights", type=Path, nargs="+", help="best.pt of each model to compare")
    parser.add_argument("--data", type=Path, default=ROOT / "data/real/val")
    parser.add_argument("--deck", choices=deck_ids(), default=None,
                        help="only this deck's frames and the card-free photos, asked with this deck in play")
    parser.add_argument("--threshold", type=float, default=APP_THRESHOLD)
    parser.add_argument("--device", default=None, help="cpu, mps or a CUDA device; Ultralytics' choice by default")
    parser.add_argument("--json", type=Path, default=None, help="write all numbers there")
    args = parser.parse_args()

    results = [evaluate(w, args.data, args.threshold, args.device, args.deck) for w in args.weights]
    for r, spread in zip(results, resampled(results)):
        r.update(spread)

    def label(r: dict) -> str:
        return Path(r["weights"]).name if r["weights"].endswith(".tflite") else Path(r["weights"]).parent.parent.name

    def rate(r: dict, key: str) -> str:
        low, high = r["interval"][key]
        return f"{r[key]:.1%} [{low:.1%}-{high:.1%}]"

    columns = [("recall", "correct"), ("miss_rate", "missed"), ("false_count_rate", "false counts"),
               ("false_on_positive_rate", "on a card"), ("false_on_negative_rate", "on empty")]
    print(f"{'model':<30}" + "".join(f"{title:>22}" for _, title in columns) + f"{'harmless':>10}")
    for r in results:
        print(f"{label(r):<30}" + "".join(f"{rate(r, key):>22}" for key, _ in columns)
              + f"{r['already_on_pile'] + r['next_card']:>10}")
        print(f"{'':<30}" + "".join(f"{r[RATES[key][0]]:>22}" for key, _ in columns))
    if results:
        r = results[0]
        print(f"{r['positives']} frames with a card, {r['negatives']} without, from {r['recordings']} recordings;"
              f" threshold {args.threshold}. Rates with their 95 % interval over {BOOTSTRAP} resamplings of the"
              " recordings, counts below them. 'on a card' is out of the frames with a card, 'on empty' out of"
              " those without, 'false counts' out of all.")
        print("harmless: named a card already on the pile, or the card about to be laid - not a false count")
    for r in results[1:]:
        shown = []
        for key, title in columns[:3]:
            diff, low, high = r["difference_to_first"][key]
            verdict = "" if low > 0 or high < 0 else ", could be chance"
            shown.append(f"{title} {diff:+.1%} [{low:+.1%} to {high:+.1%}{verdict}]")
        print(f"{label(r)} against {label(results[0])}: " + "; ".join(shown))
    if args.json:
        args.json.write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
