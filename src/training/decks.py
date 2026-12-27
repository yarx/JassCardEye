"""The decks a detector can be trained for, and a dataset narrowed to one of them.

A deck is a folder of card scans, data/cards/<deck>/<suit>/<rank>.jpg: its name is the deck's id and its
scans are the deck's cards. Generated and hand-labelled datasets keep the class IDs of classes.txt, over
every deck. A model of one deck knows that deck's cards only, so the narrowed dataset numbers them from 0
in the same order, and leaves out every picture that shows the other deck - labelled or not.
"""

from __future__ import annotations

import csv
import re
import shutil
from collections import Counter
from pathlib import Path

from dataset_files import link_or_copy_file, read_class_names

CARDS = Path(__file__).resolve().parents[2] / "data" / "cards"
EVERY_DECK = "both"
SEQUENCE_WITHOUT_DECK_NAME = re.compile(r"\d*s(\d{6})_\d+")
SEQUENCES_DEALT_IN_TURN = ("french", "german")


def deck_ids(cards: Path = CARDS) -> list[str]:
    return sorted(folder.name for folder in cards.iterdir() if folder.is_dir())


def cards_of(deck: str, cards: Path = CARDS) -> set[str]:
    return {f"{scan.parent.name}_{scan.stem}" for scan in (cards / deck).glob("*/*.jpg")}


def deck_classes(deck: str, names: list[str], cards: Path = CARDS) -> list[str]:
    own = cards_of(deck, cards)
    unknown = sorted(own - set(names))
    if not own or unknown:
        raise SystemExit(f"The dataset has no class for {', '.join(unknown) or f'any card of the deck {deck}'}")
    return [name for name in names if name in own]


def deck_in_name(stem: str, decks: list[str]) -> str | None:
    named = [deck for deck in decks if deck in stem.split("_")]
    if named:
        return named[0]
    sequence = SEQUENCE_WITHOUT_DECK_NAME.fullmatch(stem)
    return SEQUENCES_DEALT_IN_TURN[int(sequence[1]) % len(SEQUENCES_DEALT_IN_TURN)] if sequence else None


def recorded_decks(dataset: Path) -> dict[str, str]:
    look = dataset / "look.csv"
    if not look.exists():
        return {}
    with look.open(newline="") as handle:
        return {row["image"]: row["deck"] for row in csv.DictReader(handle) if row["deck"]}


def narrow_to_deck(dataset: Path, folder: str, deck: str, target: Path, cards: Path = CARDS) -> Path:
    names = read_class_names(dataset)
    decks = deck_ids(cards)
    deck_of_card = {card: d for d in decks for card in cards_of(d, cards)}
    new_id = {name: i for i, name in enumerate(deck_classes(deck, names, cards))}
    recorded = recorded_decks(dataset)

    shutil.rmtree(target, ignore_errors=True)
    images, labels = target / "images", target / "labels"
    images.mkdir(parents=True)
    labels.mkdir()

    kept = Counter()
    for image in sorted((dataset / "images").iterdir()):
        if not image.is_file():
            continue
        shown = recorded.get(image.stem) or deck_in_name(image.stem, decks)
        label = dataset / folder / "labels" / f"{image.stem}.txt"
        boxes = [line.split() for line in label.read_text().splitlines() if line.strip()] if label.exists() else []
        labelled = {deck_of_card[names[int(box[0])]] for box in boxes}
        if len(labelled) > 1 or (shown and labelled and labelled != {shown}):
            raise SystemExit(f"{image}: the label says {', '.join(sorted(labelled))}, the image is recorded as {shown}")
        if (labelled or {shown or deck}) != {deck}:
            kept["left out"] += 1
            continue
        link_or_copy_file(images / image.name, image)
        if boxes:
            renumbered = (" ".join([str(new_id[names[int(box[0])]]), *box[1:]]) for box in boxes)
            (labels / label.name).write_text("\n".join(renumbered) + "\n")
        kept["with a card" if boxes else "without"] += 1

    if not kept["with a card"]:
        raise SystemExit(f"{dataset} holds no labelled card of the deck {deck}")
    print(f"  {deck} in {dataset}: {kept['with a card']} images with a card, {kept['without']} without, "
          f"{kept['left out']} of another deck left out")
    return images
