"""Training augmentation for the detector, beyond what Ultralytics offers.

Whole cards: the generator labels a card only when it lies completely inside the image, but mosaic and
random scaling cut cards afterwards and Ultralytics keeps the label down to a tenth of the box. With
`whole_cards` a card that lost more than CUT_TOLERANCE of its box becomes background again.

Camera colours: a camera does not only tint the paper, it moves the hues of the print, each in its own
direction and with the paper still white. HUES_ON_CAMERA is how far, in degrees, against the scans in
PRINTED_HUES. A model that has only seen the scans' red reads a German ten with an orange banner as another
card.

Camera effects: blur from motion and focus, a low-resolution readout, sensor noise, exposure and video
compression, each drawn independently per image. The reflection of a lamp belongs to them: where it washes
out a patch as large as a pip, the card can no longer be told from its neighbour in rank and becomes
background.
"""

from __future__ import annotations

import random

import cv2
import numpy as np
from ultralytics.data.augment import Mosaic, RandomPerspective
from ultralytics.data.dataset import YOLODataset
from ultralytics.models.yolo.detect import DetectionTrainer

CUT_TOLERANCE = 0.05
EFFECT_PROBABILITY = 0.25
MOTION_BLUR_PIXELS = (3, 21)
DEFOCUS_SIGMA = (0.5, 2.5)
READOUT_SCALE = (0.4, 0.9)
NOISE_SIGMA = (2.0, 14.0)
GAMMA = (0.6, 1.7)
JPEG_QUALITY = (30, 85)
PRINTED_HUES = {"red": 4, "yellow": 48, "green": 148, "blue": 200}
HUES_ON_CAMERA = {"red": (-10, 30), "yellow": (44, 62), "green": (90, 150), "blue": (192, 224)}
UNPRINTED_HUE = 300
GLARE_PROBABILITY = 0.15
GLARE_RADIUS = (0.04, 0.30)
GLARE_STRENGTH = (0.4, 2.0)
HIDDEN_PIP = 0.12


def box_areas(boxes: np.ndarray) -> np.ndarray:
    return np.maximum(boxes[:, 2] - boxes[:, 0], 0) * np.maximum(boxes[:, 3] - boxes[:, 1], 0)


def remains_whole(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    return box_areas(after) >= (1 - CUT_TOLERANCE) * np.maximum(box_areas(before), 1e-9)


class WholeCardMosaic(Mosaic):
    def _cat_labels(self, mosaic_labels):
        canvas = self.imgsz * 2
        for labels in mosaic_labels:
            boxes = labels["instances"].bboxes
            whole = remains_whole(boxes, np.clip(boxes, 0, canvas))
            labels["instances"] = labels["instances"][whole]
            labels["cls"] = labels["cls"][whole]
        return super()._cat_labels(mosaic_labels)


class WholeCardPerspective(RandomPerspective):
    @staticmethod
    def box_candidates(box1, box2, **_):
        return remains_whole(box1.T, box2.T)


def hues_moved_to(hues_on_camera: dict[str, float]) -> np.ndarray:
    known = [*PRINTED_HUES.values(), UNPRINTED_HUE]
    moves = [hues_on_camera[ink] - printed for ink, printed in PRINTED_HUES.items()] + [0]
    degrees = np.arange(180) * 2
    table = np.zeros(256, np.uint8)
    table[:180] = np.round((degrees + np.interp(degrees, known, moves, period=360)) / 2) % 180
    return table


def camera_colours(image: np.ndarray, hues_on_camera: dict[str, float]) -> np.ndarray:
    hue, saturation, value = cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
    moved = cv2.LUT(hue, hues_moved_to(hues_on_camera))
    return cv2.cvtColor(cv2.merge((moved, saturation, value)), cv2.COLOR_HSV2BGR)


class CameraColours:
    def __call__(self, labels):
        drawn = {ink: random.uniform(*seen) for ink, seen in HUES_ON_CAMERA.items()}
        labels["img"] = camera_colours(labels["img"], drawn)
        return labels


def motion_blur(image: np.ndarray) -> np.ndarray:
    length = random.randint(*MOTION_BLUR_PIXELS)
    centre = (length - 1) / 2
    line = np.zeros((length, length), np.float32)
    line[int(centre)] = 1
    turned = cv2.warpAffine(line, cv2.getRotationMatrix2D((centre, centre), random.uniform(0, 180), 1),
                            (length, length))
    return cv2.filter2D(image, -1, turned / turned.sum())


def defocus(image: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(image, (0, 0), random.uniform(*DEFOCUS_SIGMA))


def low_resolution_readout(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    scale = random.uniform(*READOUT_SCALE)
    small = cv2.resize(image, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_LINEAR)


def exposure(image: np.ndarray) -> np.ndarray:
    curve = (np.linspace(0, 1, 256) ** random.uniform(*GAMMA) * 255).astype(np.uint8)
    return cv2.LUT(image, curve)


def sensor_noise(image: np.ndarray) -> np.ndarray:
    noise = np.zeros(image.shape, np.int16)
    cv2.setRNGSeed(random.getrandbits(31))
    cv2.randn(noise, 0, random.uniform(*NOISE_SIGMA))
    return np.clip(image.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def compression(image: np.ndarray) -> np.ndarray:
    _, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, random.randint(*JPEG_QUALITY)])
    return cv2.imdecode(encoded, cv2.IMREAD_COLOR)


class LampGlare:
    def __call__(self, labels):
        image, instances = labels["img"], labels["instances"]
        if not len(instances):
            return labels
        height, width = image.shape[:2]
        instances.convert_bbox("xyxy")
        instances.denormalize(width, height)
        readable = np.ones(len(instances), bool)
        for card, box in enumerate(instances.bboxes):
            if random.random() < GLARE_PROBABILITY:
                image, readable[card] = self.shine_on(image, box)
        labels["img"] = np.ascontiguousarray(image)
        labels["instances"], labels["cls"] = instances[readable], labels["cls"][readable]
        return labels

    @staticmethod
    def shine_on(image, box):
        x1, y1, x2, y2 = box
        side = min(x2 - x1, y2 - y1)
        radius, strength = side * random.uniform(*GLARE_RADIUS), random.uniform(*GLARE_STRENGTH)
        stretch, turn = random.uniform(1, 1.6), random.uniform(0, np.pi)
        x = (x1 + x2) / 2 + random.uniform(-0.3, 0.3) * (x2 - x1)
        y = (y1 + y2) / 2 + random.uniform(-0.3, 0.3) * (y2 - y1)
        rows, columns = np.ogrid[: image.shape[0], : image.shape[1]]
        along = (columns - x) * np.cos(turn) + (rows - y) * np.sin(turn)
        across = (rows - y) * np.cos(turn) - (columns - x) * np.sin(turn)
        distance = ((along / stretch) ** 2 + across ** 2) / max(radius, 1) ** 2
        light = np.minimum(strength * np.exp(-distance), 1)[..., None].astype(np.float32)
        washed_out = 2 * radius * np.sqrt(np.log(max(strength / 0.85, 1)))
        return (image + (255 - image.astype(np.float32)) * light).astype(np.uint8), washed_out < HIDDEN_PIP * side


class CameraEffects:
    IN_THE_ORDER_A_CAMERA_ADDS_THEM = (motion_blur, defocus, low_resolution_readout, exposure, sensor_noise,
                                       compression)

    def __call__(self, labels):
        for effect in self.IN_THE_ORDER_A_CAMERA_ADDS_THEM:
            if random.random() < EFFECT_PROBABILITY:
                labels["img"] = np.ascontiguousarray(effect(labels["img"]))
        return labels


class CardDataset(YOLODataset):
    whole_cards = False
    camera_colours = False
    camera_effects = False

    def build_transforms(self, hyp=None):
        transforms = super().build_transforms(hyp)
        if not self.augment:
            return transforms
        if self.whole_cards:
            geometry = transforms.transforms[0].transforms
            for position, step in enumerate(geometry):
                if type(step) is Mosaic:
                    geometry[position] = WholeCardMosaic(self, imgsz=self.imgsz, p=hyp.mosaic)
                elif type(step) is RandomPerspective:
                    geometry[position] = WholeCardPerspective(
                        degrees=hyp.degrees, translate=hyp.translate, scale=hyp.scale, shear=hyp.shear,
                        perspective=hyp.perspective, pre_transform=step.pre_transform)
        if self.camera_colours:
            transforms.insert(-1, CameraColours())
        if self.camera_effects:
            transforms.insert(-1, LampGlare())
            transforms.insert(-1, CameraEffects())
        return transforms


def card_trainer(whole_cards: bool, camera_colours: bool, camera_effects: bool) -> type[DetectionTrainer]:
    class CardTrainer(DetectionTrainer):
        def build_dataset(self, img_path, mode="train", batch=None):
            dataset = super().build_dataset(img_path, mode, batch)
            if mode == "train":
                dataset.__class__ = CardDataset
                dataset.whole_cards = whole_cards
                dataset.camera_colours = camera_colours
                dataset.camera_effects = camera_effects
                dataset.transforms = dataset.build_transforms(hyp=self.args)
            return dataset

    return CardTrainer
