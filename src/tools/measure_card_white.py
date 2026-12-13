"""Measures the colour of the top card's paper white in a dataset or in recorded sessions.

    src/training/.venv/bin/python src/tools/measure_card_white.py dataset output/dataset data/real/val
    src/training/.venv/bin/python src/tools/measure_card_white.py sessions output/sessions
    src/training/.venv/bin/python src/tools/measure_card_white.py sessions output/sessions \
        --detections output/sessions/_detections/best-08b270ac612d-mps
    src/training/.venv/bin/python src/tools/measure_card_white.py dataset output/dataset --json white.json

The measure is the one of context/architecture/data-pipeline.md, "Light colour": inside the top card's
axis-aligned box, the 90th percentile of each channel, and the ratios B90/R90 and G90/R90.

A dataset is measured on every image with a detect label; the deck follows from the class ID (French
0-35, German 36-71). A sessions folder holds one folder per recording with its video, its recognition
log and its session info (data-pipeline.md, "Session recordings"). By default every tenth frame with a
box in the log is measured - only frames where the app's model passed the threshold. With --detections,
a cache folder of src/training/evaluate_sessions.py, the frames come from the ground truth in
data/real/sessions instead: every tenth frame from each laid card's landing to the next landing, boxed by
the best detection of the deck in play at any score the cache holds.

Prints, per source and deck, the percentiles of B90/R90 and the share of cards in each band, and with
--json writes every value.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GROUND_TRUTH = ROOT / "data" / "real" / "sessions"
SUITS = {"french": {"clubs", "diamonds", "hearts", "spades"}, "german": {"acorns", "roses", "bells", "shields"}}
FRENCH_CLASSES = 36
SESSION_FRAME_STEP = 10
PERCENTILES = (1, 5, 10, 25, 50, 75, 90, 95, 99)
BANDS = (0.80, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15)


def paper_white(pixels_rgb: np.ndarray) -> tuple[float, float] | None:
    flat = pixels_rgb.reshape(-1, 3).astype(np.float32)
    if len(flat) < 64:
        return None
    r, g, b = (float(np.percentile(flat[:, k], 90)) for k in range(3))
    if r < 1:
        return None
    return b / r, g / r


def crop(image: np.ndarray, cx: float, cy: float, w: float, h: float) -> np.ndarray:
    height, width = image.shape[:2]
    x0, x1 = int(max(0, (cx - w / 2) * width)), int(min(width, (cx + w / 2) * width))
    y0, y1 = int(max(0, (cy - h / 2) * height)), int(min(height, (cy + h / 2) * height))
    return image[y0:y1, x0:x1]


def measure_dataset(root: Path) -> list[dict]:
    from PIL import Image

    found = []
    for label in sorted((root / "detect" / "labels").glob("*.txt")):
        values = label.read_text().split()
        if not values:
            continue
        image = next((root / "images" / f"{label.stem}{ext}" for ext in (".jpg", ".png")
                      if (root / "images" / f"{label.stem}{ext}").exists()), None)
        if image is None:
            continue
        class_id = int(values[0])
        pixels = np.asarray(Image.open(image).convert("RGB"))
        white = paper_white(crop(pixels, *(float(v) for v in values[1:5])))
        if white is not None:
            found.append({"source": root.name, "item": label.stem,
                          "deck": "french" if class_id < FRENCH_CLASSES else "german",
                          "b_over_r": round(white[0], 4), "g_over_r": round(white[1], 4)})
    return found


def logged_boxes(session: Path) -> dict[int, list[float]]:
    log = session / f"{session.name}.csv"
    return {int(row["frame"]): [float(row[k]) for k in "xywh"]
            for row in csv.DictReader(log.open()) if row["label"] and int(row["frame"]) % SESSION_FRAME_STEP == 0}


def landed_boxes(session: Path, deck: str, detections: Path) -> dict[int, list[float]]:
    truth = json.loads((GROUND_TRUTH / f"{session.name}.json").read_text())
    frames = [json.loads(line) for line in (detections / f"{session.name}.jsonl").read_text().splitlines()]
    boxes = {}
    for segment in truth["segments"]:
        landings = sorted(entry["frame"] for entry in segment["laid"])
        for start, end in zip(landings, landings[1:] + [segment["end_frame"]]):
            for frame in range(start, end, SESSION_FRAME_STEP):
                own = [d for d in frames[frame] if d["label"].split("_", 1)[0] in SUITS[deck]]
                best = max(own, key=lambda d: d["conf"], default=None)
                if best is not None:
                    cx, cy, w, h = best["box"]
                    boxes[frame] = [cx - w / 2, cy - h / 2, w, h]
    return boxes


def measure_sessions(folder: Path, detections: Path | None) -> list[dict]:
    import cv2

    found = []
    for session in sorted(p for p in folder.iterdir() if p.is_dir() and p.name.startswith("session_")):
        video = next((session / f"{session.name}{ext}" for ext in (".mov", ".mp4")
                      if (session / f"{session.name}{ext}").exists()), None)
        log, info = session / f"{session.name}.csv", session / f"{session.name}.json"
        if video is None or not log.exists() or not info.exists():
            continue
        deck = json.loads(info.read_text())["deck"]
        boxes = landed_boxes(session, deck, detections) if detections else logged_boxes(session)
        capture = cv2.VideoCapture(str(video))
        index = 0
        while boxes:
            ok, bgr = capture.read()
            if not ok:
                break
            if index in boxes:
                x, y, w, h = boxes.pop(index)
                white = paper_white(crop(bgr[..., ::-1], x + w / 2, y + h / 2, w, h))
                if white is not None:
                    found.append({"source": session.name, "item": index, "deck": deck,
                                  "b_over_r": round(white[0], 4), "g_over_r": round(white[1], 4)})
            index += 1
        capture.release()
    return found


def describe(title: str, values: list[float]) -> str:
    if not values:
        return f"{title:<44} no cards"
    array = np.array(values)
    shown = " ".join(f"p{p}={np.percentile(array, p):.3f}" for p in PERCENTILES)
    edges = (-np.inf, *BANDS, np.inf)
    shares = [((array >= lo) & (array < hi)).mean() for lo, hi in zip(edges, edges[1:])]
    names = [f"<{BANDS[0]:.2f}"] + [f"{lo:.2f}-{hi:.2f}" for lo, hi in zip(BANDS, BANDS[1:])] + [f">={BANDS[-1]:.2f}"]
    bands = " ".join(f"{n}:{s:.0%}" for n, s in zip(names, shares))
    return f"{title:<44} n={len(array):<6} {shown}\n{'':<44} {bands}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=("dataset", "sessions"))
    parser.add_argument("paths", type=Path, nargs="+", help="dataset roots, or folders of session recordings")
    parser.add_argument("--detections", type=Path, default=None,
                        help="sessions: an evaluate_sessions.py cache folder; measures the ground truth's landed cards")
    parser.add_argument("--json", type=Path, default=None, help="write every measured card there")
    args = parser.parse_args()

    measured = []
    for path in args.paths:
        path = path if path.is_absolute() else Path.cwd() / path
        found = measure_dataset(path) if args.kind == "dataset" else measure_sessions(path, args.detections)
        measured += found
        print(f"B90/R90 of the top card's paper white, {path}")
        groups = sorted({(f["source"], f["deck"]) for f in found}) if args.kind == "sessions" else []
        for source, deck in groups:
            print(describe(f"  {source[8:23]} {deck}", [f["b_over_r"] for f in found if f["source"] == source and f["deck"] == deck]))
        for deck in ("french", "german"):
            print(describe(f"  all {deck}", [f["b_over_r"] for f in found if f["deck"] == deck]))
        print(describe("  all", [f["b_over_r"] for f in found]))
    if args.json:
        args.json.write_text(json.dumps(measured, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
