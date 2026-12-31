"""Checks that a dataset narrowed to one deck holds that deck's cards, numbered from 0, and nothing else.

The cards are invented, so nothing here depends on how many a real deck has: a deck is the folder of its
scans, and this is what holds src/training/decks.py to that. Runs in CI, standard library only.

    python src/tools/test_decks.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src" / "training"))
from dataset_files import read_class_names  # noqa: E402
from decks import cards_of, deck_classes, deck_ids, deck_in_name, narrow_to_deck  # noqa: E402

sys.path.insert(0, str(REPO / "src" / "tools" / "render3d"))
from make_dataset import sequence_params  # noqa: E402

CLASSES = ["moon_2", "moon_1", "sun_1", "tree_1", "tree_2"]
SCANS = ["night/moon/1", "night/moon/2", "day/tree/1", "day/sun/1", "day/tree/2"]
FAILURES: list[str] = []


def check(what: str, ok: bool, seen: object = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        FAILURES.append(f"{what}: {seen}")


def refuses(what: str, action) -> None:
    try:
        action()
    except SystemExit:
        check(what, True)
    else:
        check(what, False, "went through")


def invented_cards(root: Path) -> Path:
    for scan in SCANS:
        path = root / f"{scan}.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return root


def invented_dataset(root: Path, labels: dict[str, str | None], look: dict[str, str]) -> Path:
    (root / "images").mkdir(parents=True)
    (root / "detect" / "labels").mkdir(parents=True)
    (root / "classes.txt").write_text("\n".join(CLASSES) + "\n")
    for stem, label in labels.items():
        (root / "images" / f"{stem}.jpg").write_text(stem)
        if label is not None:
            (root / "detect" / "labels" / f"{stem}.txt").write_text(label)
    if look:
        rows = "".join(f"{stem},negative,{deck}\n" for stem, deck in look.items())
        (root / "look.csv").write_text("image,outcome,deck\n" + rows)
    return root


def test_invented_decks(root: Path) -> None:
    print("two invented decks of two and three cards:")
    cards = invented_cards(root / "cards")
    dataset = invented_dataset(root / "data", {
        "000000": "4 0.5 0.5 0.1 0.2\n", "000001": "0 0.1 0.2 0.3 0.4\n", "000002": "2 0.5 0.5 0.1 0.2\n",
        "000003": None, "000004": None, "000005": None, "video_day_cards_7": None, "video_night_cards_7": "",
    }, {"000003": "day", "000004": "night", "000005": ""})

    check("the decks are the folders of card scans", deck_ids(cards) == ["day", "night"], deck_ids(cards))
    check("a deck's classes keep the order of classes.txt",
          deck_classes("day", CLASSES, cards) == ["sun_1", "tree_1", "tree_2"]
          and deck_classes("night", CLASSES, cards) == ["moon_2", "moon_1"], deck_classes("day", CLASSES, cards))

    images = narrow_to_deck(dataset, "detect", "day", root / "stage" / "day", cards)
    kept = {image.stem for image in images.iterdir()}
    check("its own cards, its own empty tables and the photos of no deck stay, the other deck goes",
          kept == {"000000", "000002", "000003", "000005", "video_day_cards_7"}, kept)
    labels = {label.stem: label.read_text() for label in (images.parent / "labels").iterdir()}
    check("the labels count from 0 and keep their boxes",
          labels == {"000000": "2 0.5 0.5 0.1 0.2\n", "000002": "0 0.5 0.5 0.1 0.2\n"}, labels)
    check("the dataset itself keeps its class IDs",
          (dataset / "detect" / "labels" / "000000.txt").read_text() == "4 0.5 0.5 0.1 0.2\n")

    narrow_to_deck(dataset, "detect", "night", root / "stage" / "day", cards)
    kept = {image.stem for image in images.iterdir()}
    check("a second dataset in the same place replaces the first",
          kept == {"000001", "000004", "000005", "video_night_cards_7"}, kept)


def test_refusals(root: Path) -> None:
    print("\nwhat is refused:")
    cards = invented_cards(root / "cards")
    contradiction = invented_dataset(root / "contradiction", {"video_night_cards_1": "4 0.5 0.5 0.1 0.2\n"}, {})
    refuses("a label that contradicts the deck in the file name",
            lambda: narrow_to_deck(contradiction, "detect", "day", root / "stage", cards))
    foreign = invented_dataset(root / "foreign", {"000000": "0 0.5 0.5 0.1 0.2\n"}, {})
    refuses("a dataset without a single card of the deck",
            lambda: narrow_to_deck(foreign, "detect", "day", root / "stage", cards))
    refuses("a deck the dataset has no classes for", lambda: deck_classes("day", ["moon_1", "moon_2"], cards))


def test_the_real_cards() -> None:
    print("\nthe decks of the project:")
    names = read_class_names(REPO / "data" / "real" / "val")
    decks = {deck: deck_classes(deck, names) for deck in deck_ids()}
    check("every class belongs to exactly one deck", sorted(n for deck in decks.values() for n in deck) == sorted(names),
          {deck: len(classes) for deck, classes in decks.items()})
    check("every scan has a class", all(cards_of(deck) == set(classes) for deck, classes in decks.items()))
    sequences = [sequence_params(1, index, 2) for index in range(20)]
    check("the deck of a 3D frame without a label follows from its sequence",
          all(deck_in_name(f"{s['stem']}_{frame:03d}", list(decks)) == s["params"]["deck"]
              for s in sequences for frame in s["frames"]))


def main() -> int:
    for test in (test_invented_decks, test_refusals):
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(tmp))
    test_the_real_cards()
    if FAILURES:
        print("\nFAILED:")
        for failure in FAILURES:
            print(f"  {failure}")
        return 1
    print("\nall deck checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
