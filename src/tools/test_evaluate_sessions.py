from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "training"))
from evaluate_sessions import GROUND_TRUTH, SUITS, PileTracker, judge, replay, score_session, top_card  # noqa: E402

FAILURES: list[str] = []
RANKS = {"6", "7", "8", "9", "10", "jack", "queen", "king", "ace"}


def check(ok: bool, what: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        FAILURES.append(what)


def feed(tracker: PileTracker, rule: str, votes: int, labels: list[str | None], counting: bool = True) -> list[str]:
    for label in labels:
        tracker.observe(label, rule, votes, counting)
    return list(tracker.cards)


def test_pile() -> None:
    print("pile, the cases of check_pile.swift")
    t = PileTracker()
    check(feed(t, "run", 3, ["a", "a"]) == [], "run: two of three frames commit nothing")
    check(t.observe("a", "run", 3), "run: the third frame commits")
    check(feed(t, "run", 3, ["a", "a", "a"]) == ["a"], "run: a counted card is not committed again")

    t = PileTracker()
    check(feed(t, "run", 3, ["a", "a", None, "a", "a"]) == [], "run: an empty frame breaks the series")
    check(feed(t, "run", 3, ["a"]) == ["a"], "run: a new series of three commits")

    t = PileTracker()
    check(feed(t, "majority", 3, ["a", None, "a", "a"]) == ["a"], "majority: a dropout breaks nothing")

    t = PileTracker()
    check(feed(t, "majority", 3, ["a", "b", "a", "b", "a"]) == [], "majority: a rival seen twice blocks")

    t = PileTracker()
    t.add("b")
    check(feed(t, "majority", 3, ["a", "b", "a", "b", "a"]) == ["b", "a"],
          "majority: the card already on the pile does not block the next")

    t = PileTracker()
    check(feed(t, "run", 1, ["a", "a"], counting=False) == [], "nothing is committed before counting")

    t = PileTracker()
    feed(t, "run", 2, ["a", "a"])
    check(t.remove("a"), "remove: a card on the pile can be removed")
    check(feed(t, "run", 2, ["a", "a", "a"]) == [], "remove: the card stays off while it is on top")
    check(feed(t, "run", 2, ["b", "a", "a"]) == ["a"], "remove: after another card it may come back")

    t = PileTracker()
    check(not t.remove("a"), "remove: a card not on the pile changes nothing")
    check(t.add("a"), "add: a new card is added")
    check(not t.add("a"), "add: a card on the pile is not added twice")
    check(t.cards == ["a"], "add: the pile holds the card once")

    t = PileTracker()
    feed(t, "run", 2, ["a", "a", "b"])
    t.reset()
    check(t.cards == [], "reset: the pile is empty")
    check(feed(t, "run", 2, ["b"]) == [], "reset: frames from before do not count")

    t = PileTracker()
    versions = [t.version]
    t.observe("a", "run", 2)
    versions.append(t.version)
    t.observe("a", "run", 2)
    versions.append(t.version)
    t.remove("a")
    versions.append(t.version)
    t.add("a")
    versions.append(t.version)
    t.reset()
    versions.append(t.version)
    check(versions == [0, 0, 1, 2, 3, 4], f"version: {versions}")


def detection(label: str, conf: float) -> dict:
    return {"label": label, "conf": conf, "box": [0.5, 0.5, 0.2, 0.3]}


def test_frame() -> None:
    print("top card of a frame")
    check(top_card([detection("bells_6", 0.95), detection("shields_6", 0.7)], "german", 0.6) == "bells_6",
          "the best-scoring card of the deck is the top card")
    check(top_card([detection("spades_6", 0.99), detection("shields_6", 0.7)], "german", 0.6) == "shields_6",
          "a card of the other deck is not a card tonight, however strong")
    check(top_card([detection("shields_6", 0.59)], "german", 0.6) is None, "below the threshold the frame says nothing")
    check(top_card([detection("spades_6", 0.99)], "german", 0.6) is None, "only the other deck: nothing")
    check(replay(["a", "a", "a", None, "b", "b", "b"], "run", 3) == [(2, "a"), (6, "b")],
          "a replay reports the frame each card was committed on")


def test_judge() -> None:
    print("scoring a counted card")
    laid = {"x": 100, "y": 200, "z": 230}

    def outcome(frame: int, card: str) -> str:
        return judge([(frame, card)], laid)[0]["outcome"]

    check(outcome(300, "q") == "false", "a card that was not laid is a false count")
    check(outcome(185, "y") == "correct", "counted from 15 frames before it landed on is correct")
    check(outcome(184, "y") == "early", "the next card, counted just before that, is early")
    check(outcome(140, "y") == "early", "early reaches 60 frames before it landed")
    check(outcome(139, "y") == "premature", "further ahead it is premature")
    check(outcome(175, "z") == "premature", "within 2 s, but before the card laid ahead of it: premature, not early")
    verdicts = judge([(110, "x"), (90, "q")], laid)
    check([v["outcome"] for v in verdicts] == ["correct", "false", "missed", "missed"]
          and [v["card"] for v in verdicts[2:]] == ["y", "z"], "every laid card never counted is missed, in laying order")


def segments_from_events(truth: dict) -> list[dict]:
    cuts = sorted(e["frame"] for e in truth["pile_events"] if e["kind"] == "pile_cleared")
    bounds = [0, *cuts, truth["frames"]]
    segments = []
    for first, end in zip(bounds, bounds[1:]):
        laid: dict[str, int] = {}
        for event in truth["pile_events"]:
            if event["kind"] == "laid" and first <= event["frame"] < end and event["card"]:
                laid.setdefault(event["card"], event["frame"])
        segments.append({"first_frame": first, "end_frame": end,
                         "laid": [{"card": card, "frame": frame} for card, frame in laid.items()]})
    return segments


def test_ground_truth() -> None:
    print("session ground truth")
    files = sorted(GROUND_TRUTH.glob("session_*.json"))
    check(len(files) > 0, f"ground truth found in {GROUND_TRUTH.relative_to(ROOT)}")
    for path in files:
        truth = json.loads(path.read_text())
        info, name = truth["info"], path.stem
        check(truth["session"] == name, f"{name}: named after its session")
        check(truth["segments"] == segments_from_events(truth), f"{name}: the segments are the pile events, cut where the pile was cleared")
        check(info["deck"] in SUITS and info["stability_rule"] in ("run", "majority") and info["stability_frames"] >= 1,
              f"{name}: deck, rule and frames as the app writes them")
        cards = [e["card"] for e in truth["pile_events"] + truth["off_pile_cards"] if e["card"]]
        check(all(c.split("_", 1)[0] in SUITS[info["deck"]] and c.split("_", 1)[1] in RANKS for c in cards),
              f"{name}: every card is a card of the deck in play")
        empty = score_session(truth, [[] for _ in range(truth["frames"])], None, None, None)
        check(empty["missed"] == empty["laid"] and empty["laid"] > 0, f"{name}: a model that sees nothing misses every laid card")


def main() -> int:
    test_pile()
    test_frame()
    test_judge()
    test_ground_truth()
    if FAILURES:
        print("\nFAILED:")
        for failure in FAILURES:
            print(f"  {failure}")
        return 1
    print("\nall session scoring checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
