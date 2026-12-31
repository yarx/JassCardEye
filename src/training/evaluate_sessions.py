"""Counts what a detector would have put on the slate in the recorded sessions, card by card, as the apps count.

    src/training/.venv/bin/python src/training/evaluate_sessions.py output/training/c/weights/best.pt
    src/training/.venv/bin/python src/training/evaluate_sessions.py a/best.pt b/best.pt --device mps --json sessions.json
    src/training/.venv/bin/python src/training/evaluate_sessions.py best.pt --rule majority --frames 3 -v
    src/training/.venv/bin/python src/training/evaluate_sessions.py french.pt --deck french --conditions all

Every frame of every session video is run through the model, the apps' frame loop decides the top card, and a
port of src/app/ios/Sources/PileTracker.swift decides what is counted, at the threshold, rule and frames each
session was recorded with unless --threshold, --rule and --frames say otherwise. Each counted card is judged
against the ground truth in data/real/sessions as false, premature, early or correct, and each laid card never
counted as missed - the definitions and the ground truth are in context/architecture/data-pipeline.md, "The
session test set". The videos are not in the repository: unzip the session ZIPs from the YARX Dropbox into
output/sessions, or point --videos at the unzipped folders.

A model of one deck is asked with --deck: only the sessions played with that deck are counted. --conditions
asks the same sessions again under the harder pictures of conditions.py, each as a table of its own.

Detections are cached per weights file, device, condition and session under <videos>/_detections/, so a model is
run over a video once and later replays take seconds. Prints a table per session and in total, false counts
first; with --json, writes every number and every counted card.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import itertools
import json
from pathlib import Path

from conditions import AS_RECORDED, CONDITIONS, under
from decks import cards_of, deck_ids

ROOT = Path(__file__).resolve().parents[2]
GROUND_TRUTH = ROOT / "data" / "real" / "sessions"
DEFAULT_VIDEOS = ROOT / "output" / "sessions"
RULES = ("run", "majority")

DETECTION_FLOOR = 0.1
BATCH = 32
LANDING_TOLERANCE_FRAMES = 15
EARLY_WINDOW_FRAMES = 60
OUTCOMES = ("false", "premature", "early", "correct", "missed")


def window_size(votes: int) -> int:
    return max(1, votes * 2 - 1)


class PileTracker:
    def __init__(self) -> None:
        self.cards: list[str] = []
        self.version = 0
        self._suppressed: set[str] = set()
        self._candidate: str | None = None
        self._candidate_count = 0
        self._recent: list[str | None] = []

    def observe(self, label: str | None, rule: str, votes: int, counting: bool = True) -> bool:
        self._recent.append(label)
        window = window_size(votes)
        if len(self._recent) > window:
            del self._recent[:len(self._recent) - window]
        if label != self._candidate:
            self._candidate = label
            self._candidate_count = 0
            self._suppressed.clear()
        if label is None:
            return False
        self._candidate_count += 1
        if not counting or label in self._suppressed or label in self.cards or not self._qualifies(label, rule, votes):
            return False
        self._change(lambda cards: cards.append(label))
        return True

    def remove(self, label: str) -> bool:
        if label not in self.cards:
            return False
        self._suppressed.add(label)
        self._change(lambda cards: cards.remove(label))
        return True

    def add(self, label: str) -> bool:
        if label in self.cards:
            return False
        self._change(lambda cards: cards.append(label))
        return True

    def reset(self) -> None:
        self._suppressed.clear()
        self._candidate = None
        self._candidate_count = 0
        self._recent.clear()
        self._change(lambda cards: cards.clear())

    def _change(self, edit) -> None:
        edit(self.cards)
        self.version += 1

    def _qualifies(self, label: str, rule: str, votes: int) -> bool:
        if rule == "run":
            return self._candidate_count >= votes
        tally: dict[str, int] = {}
        for entry in self._recent:
            if entry is not None:
                tally[entry] = tally.get(entry, 0) + 1
        if tally.get(label, 0) < votes:
            return False
        return not any(card != label and card not in self.cards and seen > 1 for card, seen in tally.items())


def top_card(detections: list[dict], cards: set[str], threshold: float) -> str | None:
    own = [d for d in detections if d["label"] in cards]
    best = max(own, key=lambda d: d["conf"], default=None)
    return best["label"] if best is not None and best["conf"] >= threshold else None


def replay(labels: list[str | None], rule: str, votes: int) -> list[tuple[int, str]]:
    pile = PileTracker()
    return [(frame, label) for frame, label in enumerate(labels) if pile.observe(label, rule, votes)]


def judge(commits: list[tuple[int, str]], laid: dict[str, int]) -> list[dict]:
    order = sorted(laid, key=laid.get)
    verdicts = []
    for frame, card in commits:
        if card not in laid:
            outcome = "false"
        elif frame >= laid[card] - LANDING_TOLERANCE_FRAMES:
            outcome = "correct"
        elif frame >= laid[card] - EARLY_WINDOW_FRAMES and card == next(
                (c for c in order if laid[c] - LANDING_TOLERANCE_FRAMES > frame), None):
            outcome = "early"
        else:
            outcome = "premature"
        verdicts.append({"frame": frame, "card": card, "outcome": outcome, "laid_at": laid.get(card)})
    counted = {card for _, card in commits}
    verdicts += [{"frame": None, "card": card, "outcome": "missed", "laid_at": laid[card]}
                 for card in order if card not in counted]
    return verdicts


def score_session(truth: dict, frames: list[list[dict]], threshold: float | None, rule: str | None,
                  votes: int | None) -> dict:
    info = truth["info"]
    threshold = info["confidence_threshold"] if threshold is None else threshold
    rule = rule or info["stability_rule"]
    votes = votes or info["stability_frames"]
    cards = cards_of(info["deck"])
    labels = [top_card(detections, cards, threshold) for detections in frames]
    verdicts = []
    for segment in truth["segments"]:
        first, end = segment["first_frame"], segment["end_frame"]
        commits = [(first + frame, card) for frame, card in replay(labels[first:end], rule, votes)]
        verdicts += judge(commits, {entry["card"]: entry["frame"] for entry in segment["laid"]})
    counts = {outcome: sum(v["outcome"] == outcome for v in verdicts) for outcome in OUTCOMES}
    laid = sum(len(segment["laid"]) for segment in truth["segments"])
    return {"session": truth["session"], "deck": info["deck"], "threshold": threshold, "rule": rule, "frames": votes,
            "laid": laid, **counts, "counted": verdicts}


def load_truth(folder: Path) -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted(folder.glob("session_*.json"))]


def find_video(videos: Path, session: str) -> Path:
    for candidate in (videos / session / f"{session}.mov", videos / session / f"{session}.mp4",
                      videos / f"{session}.mov", videos / f"{session}.mp4"):
        if candidate.exists():
            return candidate
    raise SystemExit(f"No video for {session} in {videos} - unzip the session ZIPs from the YARX Dropbox there.")


def cache_key(weights: Path, device: str | None) -> str:
    digest = hashlib.sha256()
    with weights.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return f"{weights.stem}-{digest.hexdigest()[:12]}-{device or 'default'}"


def decoded_frames(video: Path):
    import cv2

    capture = cv2.VideoCapture(str(video))
    try:
        while True:
            ok, bgr = capture.read()
            if not ok:
                return
            yield bgr
    finally:
        capture.release()


def ultralytics_detector(weights: Path, device: str | None):
    from ultralytics import YOLO
    from ultralytics.utils import ops

    ops.non_max_suppression = functools.partial(ops.non_max_suppression, max_time_img=float("inf"))
    model = YOLO(str(weights))
    names = model.names

    def detect(batch: list) -> list[list[dict]]:
        results = model.predict(batch, imgsz=640, conf=DETECTION_FLOOR, verbose=False, device=device)
        return [[{"label": names[int(box.cls)], "conf": round(float(box.conf), 4),
                  "box": [round(float(v), 4) for v in box.xywhn[0]]} for box in result.boxes] for result in results]
    return detect


def detected(video: Path, conditions: list[str], detect) -> dict[str, list[list[dict]]]:
    found: dict[str, list[list[dict]]] = {condition: [] for condition in conditions}
    frames = enumerate(decoded_frames(video))
    while batch := list(itertools.islice(frames, BATCH)):
        for condition in conditions:
            found[condition] += detect([under(condition, frame, number) for number, frame in batch])
    return found


def store(path: Path, frames: list[list[dict]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text("".join(json.dumps(f) + "\n" for f in frames))
    partial.rename(path)


def detections(weights: Path, truths: list[dict], videos: Path, device: str | None,
               conditions: list[str]) -> dict[str, dict[str, list[list[dict]]]]:
    cache = videos / "_detections" / cache_key(weights, device)
    folders = {c: cache if c == AS_RECORDED else cache / c for c in conditions}
    detect = None
    found: dict[str, dict[str, list[list[dict]]]] = {condition: {} for condition in conditions}
    for truth in truths:
        session = truth["session"]
        missing = [c for c in conditions if not (folders[c] / f"{session}.jsonl").exists()]
        if missing:
            video = find_video(videos, session)
            detect = detect or ultralytics_detector(weights, device)
            for condition, frames in detected(video, missing, detect).items():
                store(folders[condition] / f"{session}.jsonl", frames)
                print(f"  detected {len(frames)} frames of {session}, {condition}", flush=True)
        for condition in conditions:
            frames = [json.loads(line) for line in (folders[condition] / f"{session}.jsonl").read_text().splitlines()]
            if len(frames) != truth["frames"]:
                raise SystemExit(f"{session}: {len(frames)} frames decoded, the ground truth expects {truth['frames']}.")
            found[condition][session] = frames
    return found


def evaluate(weights: Path, truths: list[dict], videos: Path, device: str | None, threshold: float | None,
             rule: str | None, votes: int | None, conditions: list[str]) -> list[dict]:
    results = []
    for condition, frames in detections(weights, truths, videos, device, conditions).items():
        sessions = [score_session(truth, frames[truth["session"]], threshold, rule, votes) for truth in truths]
        results.append({"weights": str(weights), "condition": condition, "total": summed(sessions), "sessions": sessions})
    return results


def summed(scores: list[dict]) -> dict[str, int]:
    return {key: sum(s[key] for s in scores) for key in ("laid", *OUTCOMES)}


def model_name(weights: str) -> str:
    path = Path(weights)
    return path.name if path.parent.name != "weights" else path.parent.parent.name


def print_result(result: dict, verbose: bool) -> None:
    header = f"{'session':<34}{'deck':<8}{'rule':<12}{'laid':>5}" + "".join(f"{o:>10}" for o in OUTCOMES)
    print(f"\n{model_name(result['weights'])}, {result['condition']}  ({result['weights']})")
    print(header)
    for s in result["sessions"]:
        rule = f"{s['rule']} {s['frames']}"
        print(f"{s['session'][8:42]:<34}{s['deck']:<8}{rule:<12}{s['laid']:>5}" + "".join(f"{s[o]:>10}" for o in OUTCOMES))
        if verbose:
            for v in s["counted"]:
                if v["outcome"] in ("false", "premature", "early"):
                    where = "" if v["laid_at"] is None else f", laid at {v['laid_at']}"
                    print(f"{'':<8}{v['outcome']:<10} {v['card']} at frame {v['frame']}{where}")
            missed = [v["card"] for v in s["counted"] if v["outcome"] == "missed"]
            if missed:
                print(f"{'':<8}missed     {' '.join(missed)}")
    print_total("total", result["total"])


def print_total(name: str, total: dict[str, int]) -> None:
    print(f"{name:<54}{total['laid']:>5}" + "".join(f"{total[o]:>10}" for o in OUTCOMES))


def print_conditions(results: list[dict]) -> None:
    print(f"\n{model_name(results[0]['weights'])}, every condition  ({results[0]['weights']})")
    for result in results:
        print_total(result["condition"], result["total"])
    print_total("total", summed([result["total"] for result in results]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("weights", type=Path, nargs="+", help="best.pt of each model to compare")
    parser.add_argument("--videos", type=Path, default=DEFAULT_VIDEOS, help="folder holding the session folders")
    parser.add_argument("--truth", type=Path, default=GROUND_TRUTH, help="folder of the ground-truth JSON files")
    parser.add_argument("--deck", choices=deck_ids(), default=None, help="only the sessions played with this deck")
    parser.add_argument("--conditions", nargs="+", choices=(*CONDITIONS, "all"), default=[AS_RECORDED],
                        help=f"pictures to ask, {AS_RECORDED} by default; 'all' for every one of them")
    parser.add_argument("--sessions", nargs="*", default=None, help="only sessions whose name contains one of these")
    parser.add_argument("--threshold", type=float, default=None, help="instead of each session's recorded threshold")
    parser.add_argument("--rule", choices=RULES, default=None, help="instead of each session's recorded rule")
    parser.add_argument("--frames", type=int, default=None, help="instead of each session's recorded number of frames")
    parser.add_argument("--device", default=None, help="cpu, mps or a CUDA device; Ultralytics' choice by default")
    parser.add_argument("--json", type=Path, default=None, help="write all numbers there")
    parser.add_argument("-v", "--verbose", action="store_true", help="list every false, premature, early and missed card")
    args = parser.parse_args()

    if args.threshold is not None and args.threshold < DETECTION_FLOOR:
        parser.error(f"--threshold below {DETECTION_FLOOR}, the score the detection cache starts at")
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be at least 1")
    conditions = [c for c in CONDITIONS if "all" in args.conditions or c in args.conditions]
    truths = [t for t in load_truth(args.truth) if args.deck in (None, t["info"]["deck"])]
    if args.sessions:
        truths = [t for t in truths if any(key in t["session"] for key in args.sessions)]
    if not truths:
        parser.error(f"no session to count in {args.truth}")

    models = [evaluate(w, truths, args.videos, args.device, args.threshold, args.rule, args.frames, conditions)
              for w in args.weights]
    for results in models:
        for result in results:
            print_result(result, args.verbose)
        if len(results) > 1:
            print_conditions(results)
    print(f"\n{len(truths)} sessions. false and premature are wrong numbers on the slate; early leaves it right;"
          f" correct counts from {LANDING_TOLERANCE_FRAMES} frames (0.5 s) before a card landed, early from"
          f" {EARLY_WINDOW_FRAMES} frames (2 s) before.")
    if args.json:
        args.json.write_text(json.dumps([result for results in models for result in results], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
