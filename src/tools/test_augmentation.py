"""Checks which cards keep their label when the detector's training images are cut, lit, coloured and blurred.

A label on half a card teaches the model to guess a rank from half a card, and a label on a card whose
pips a lamp hides teaches it to guess the pips. `src/training/augmentation.py` takes both away, and this
holds it to that. Needs Ultralytics, so it runs in the training environment and not in CI.

    src/training/.venv/bin/python src/tools/test_augmentation.py
"""

from __future__ import annotations

import random
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from ultralytics.cfg import get_cfg

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "training"))
import augmentation  # noqa: E402

SIDE = 640
CARD_WIDTH, CARD_HEIGHT = 200, 300
SAMPLES = 200
FAILURES: list[str] = []


def expect(what: str, holds: bool, seen: object = "") -> None:
    print(f"  {'ok  ' if holds else 'FAIL'} {what} {seen}")
    if not holds:
        FAILURES.append(what)


def write_images_with_one_card(root: Path) -> Path:
    images, labels = root / "images", root / "labels"
    images.mkdir()
    labels.mkdir()
    for index in range(8):
        left, top = random.randint(0, SIDE - CARD_WIDTH), random.randint(0, SIDE - CARD_HEIGHT)
        image = np.full((SIDE, SIDE, 3), 90, np.uint8)
        image[top:top + CARD_HEIGHT, left:left + CARD_WIDTH] = 220
        cv2.imwrite(str(images / f"{index}.png"), image)
        (labels / f"{index}.txt").write_text(
            f"0 {(left + CARD_WIDTH / 2) / SIDE} {(top + CARD_HEIGHT / 2) / SIDE} "
            f"{CARD_WIDTH / SIDE} {CARD_HEIGHT / SIDE}\n")
    return images


def training_images(images: Path, whole_cards: bool, camera_effects: bool) -> augmentation.CardDataset:
    settings = get_cfg()
    settings.mosaic, settings.fliplr = 1.0, 0.0
    dataset = augmentation.YOLODataset(img_path=str(images), imgsz=SIDE, augment=True, hyp=settings,
                                       data={"names": {0: "card"}, "channels": 3}, task="detect")
    dataset.__class__ = augmentation.CardDataset
    dataset.whole_cards, dataset.camera_effects = whole_cards, camera_effects
    dataset.transforms = dataset.build_transforms(settings)
    return dataset


def labelled_shapes(dataset: augmentation.CardDataset) -> np.ndarray:
    boxes = [dataset[index % len(dataset)]["bboxes"].numpy() for index in range(SAMPLES)]
    return np.concatenate(boxes)[:, 3] / np.concatenate(boxes)[:, 2]


def test_whole_cards() -> None:
    print("cards cut off by mosaic and scaling:")
    whole_shape = CARD_HEIGHT / CARD_WIDTH
    with tempfile.TemporaryDirectory() as folder:
        images = write_images_with_one_card(Path(folder))
        for whole_cards in (False, True):
            shapes = labelled_shapes(training_images(images, whole_cards, camera_effects=False))
            cut = np.abs(shapes / whole_shape - 1) > augmentation.CUT_TOLERANCE + 0.01
            seen = f"({cut.sum()} of {len(shapes)} labels on a cut card)"
            if whole_cards:
                expect("whole cards only: no label on a cut card", len(shapes) > 0 and not cut.any(), seen)
            else:
                expect("Ultralytics alone labels cut cards", bool(cut.any()), seen)


def test_cut_tolerance() -> None:
    print("\nhow much of a card may be missing:")
    whole = np.array([[0, 0, 100, 100]])
    for lost, keeps_label in ((0, True), (4, True), (6, False), (50, False)):
        remaining = np.array([[0, 0, 100 - lost, 100]])
        expect(f"{lost} % cut off: label {'kept' if keeps_label else 'dropped'}",
               bool(augmentation.remains_whole(whole, remaining)[0]) == keeps_label)


def test_lamp_glare() -> None:
    print("\na lamp's reflection on a card:")
    image = np.full((SIDE, SIDE, 3), 120, np.uint8)
    card = (100, 100, 100 + CARD_WIDTH, 100 + CARD_HEIGHT)
    for what, radius, strength, readable in (("a faint one hides no pip", 0.30, 0.4, True),
                                             ("a tiny one hides no pip", 0.04, 2.0, True),
                                             ("a large, strong one hides pips", 0.30, 2.0, False)):
        augmentation.GLARE_RADIUS, augmentation.GLARE_STRENGTH = (radius, radius), (strength, strength)
        lit, stays_readable = augmentation.LampGlare.shine_on(image, card)
        expect(what, stays_readable == readable and lit.max() > image.max() and lit.dtype == np.uint8)


def patch_in(hue: float, saturation: int = 200, value: int = 200) -> np.ndarray:
    patch = np.full((8, 8, 3), (round(hue / 2) % 180, saturation, value), np.uint8)
    return cv2.cvtColor(patch, cv2.COLOR_HSV2BGR)


def hue_of(image: np.ndarray) -> float:
    return float(cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[0, 0, 0]) * 2


def degrees_apart(one: float, other: float) -> float:
    return abs((one - other + 180) % 360 - 180)


def test_camera_colours() -> None:
    print("\ncamera colours:")
    rounding = 4
    for end, extreme in enumerate(("nearest", "farthest")):
        seen = {ink: hues[end] for ink, hues in augmentation.HUES_ON_CAMERA.items()}
        for ink, printed in augmentation.PRINTED_HUES.items():
            shown = hue_of(augmentation.camera_colours(patch_in(printed), seen))
            expect(f"{ink} reaches the {extreme} hue a camera gave it",
                   degrees_apart(shown, seen[ink]) <= rounding, f"({shown:.0f} for {seen[ink]})")
        table = augmentation.hues_moved_to(seen)[:180].astype(int) * 2
        expect(f"{extreme}: no two hues change places",
               bool((np.diff(np.unwrap(table, period=360)) >= 0).all()))
    paper = np.full((8, 8, 3), 230, np.uint8)
    farthest = {ink: hues[1] for ink, hues in augmentation.HUES_ON_CAMERA.items()}
    expect("white paper stays white", bool((augmentation.camera_colours(paper, farthest) == paper).all()))


def test_camera_effects() -> None:
    print("\ncamera effects:")
    image = np.random.default_rng(1).integers(0, 256, (SIDE, SIDE, 3), np.uint8)
    for effect in augmentation.CameraEffects.IN_THE_ORDER_A_CAMERA_ADDS_THEM:
        changed = effect(image)
        expect(f"{effect.__name__} changes the picture and keeps its size and type",
               changed.shape == image.shape and changed.dtype == image.dtype and bool((changed != image).any()))


def main() -> int:
    random.seed(1)
    np.random.seed(1)
    test_whole_cards()
    test_cut_tolerance()
    test_lamp_glare()
    test_camera_colours()
    test_camera_effects()
    if FAILURES:
        print("\nFAILED:", *FAILURES, sep="\n  ")
        return 1
    print("\nall augmentation checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
