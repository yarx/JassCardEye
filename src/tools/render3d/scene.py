"""The scene of a counting sequence, resolved from its parameters and a seed.

Pure Python and no Blender: what a seed means - which cards, where they lie, how the hand moves, where
the light stands, how the camera shakes - is decided here, and `render_table.py` only builds and
renders it. The same seed therefore gives the same scene on every machine, whatever the renderer then
makes of it on a CPU or a GPU (see "3D counting sequences" in context/architecture/data-pipeline.md).

Units are metres; the tabletop ends at z = 0, the pile lies around the origin. Time is in seconds
from the start of the sequence.
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass

# A Jass card: 57 × 89 mm and 0.3 mm thick, like the cards the 2D generator draws.
CARD_W, CARD_H, CARD_T = 0.057, 0.089, 0.0003
CORNER_RADIUS = 0.0035

# The class order of JassCardEye.Dataset.Cards: class id = suit × 9 + rank.
SUITS = ["clubs", "diamonds", "hearts", "spades", "acorns", "roses", "bells", "shields"]
RANKS = ["6", "7", "8", "9", "10", "jack", "queen", "king", "ace"]
DECKS = {"french": SUITS[:4], "german": SUITS[4:]}

TABLES = ["felt", "solid", "speckle", "checker", "tartan", "wood", "laminate"]
TABLE_WEIGHTS = [0.15, 0.1, 0.1, 0.1, 0.1, 0.3, 0.15]
GLOSSY_TABLES = ("wood", "laminate")
LIGHTS = ["ceiling", "lamp", "diffuse", "hdri"]
LIGHT_WEIGHTS = [0.5, 0.15, 0.15, 0.2]
FRAMINGS = ["edge", "centre", "room"]
CAMERA_PATHS = ["handheld", "steady", "sweep"]
HDRIS = ["interior.exr", "courtyard.exr", "city.exr", "forest.exr", "studio.exr", "sunrise.exr", "sunset.exr",
         "night.exr"]

GLARE_SHARE = 0.3
AIMED_CEILING_SHARE = GLARE_SHARE / LIGHT_WEIGHTS[LIGHTS.index("ceiling")]
CEILING_LAMP_COUNTS, CEILING_LAMP_COUNT_WEIGHTS = (1, 2, 3), (0.6, 0.3, 0.1)
CEILING_LAMP_SIZE = (0.2, 0.6)
CEILING_LAMP_POWER = (40.0, 150.0)
AIMED_LAMP_SIZE = (0.05, 0.15)
AIMED_LAMP_ASPECT = (0.6, 1.0)
CEILING_HEIGHT = (1.4, 2.0)
PENDANT_HEIGHT = (0.7, 1.2)
PENDANT_SHARE = 0.3
CEILING_OFFSET = 0.35
NEIGHBOUR_LAMP_DISTANCE = (0.45, 1.2)
CEILING_AMBIENT_SHARE = (0.2, 0.6)
MAX_AIM_REACH = 1.5
AIM_TRIES = 8
AIM_SPAN = 0.4
BULB_REACH = (0.0, 1.1)
BULB_HEIGHT = (0.7, 1.6)
BULB_POWER = (60.0, 160.0)
BULB_RADIUS = (0.01, 0.06)
BULB_AMBIENT = (0.05, 0.25)
WINDOW_SIZE = 1.8
WINDOW_POWER_SHARE = 0.6
WINDOW_AMBIENT = (0.2, 0.45)
HDRI_AMBIENT = (0.6, 1.2)

TEMPERATURE = (2700, 6500)
WHITE_BALANCE = (0.2, 0.7)
WORLD_GREY = 0.8

GLOSSY_DECK_SHARE = 0.6
COAT_WEIGHT = (0.2, 0.5)
COAT_ROUGHNESS = (0.1, 0.22)
GLOSSY_BASE_ROUGHNESS = (0.4, 0.6)
MATTE_ROUGHNESS = (0.45, 0.7)
CLOTH_ROUGHNESS = 0.9
TABLE_COAT_ROUGHNESS = {"wood": (0.05, 0.3), "laminate": (0.1, 0.35)}
WOOD_HSV = ((0.065, 0.098), (0.38, 0.68), (0.41, 0.69))
WOOD_ROUGHNESS = (0.35, 0.6)
LAMINATE_HSV = (((0.0, 1.0), (0.0, 0.08), (0.6, 0.9)), ((0.0, 1.0), (0.0, 0.08), (0.3, 0.6)),
                ((0.08, 0.12), (0.15, 0.35), (0.55, 0.85)))
LAMINATE_ROUGHNESS = (0.3, 0.5)

VIEW_TRANSFORM = "Khronos PBR Neutral"
KHRONOS_START_COMPRESSION = 0.76
KHRONOS_DESATURATION = 0.15
ROLL_OFF_KNEE = 238.0
ROLL_OFF_CEILING = 248.0
PAPER_LEVELS = ((0.0, 133.0), (0.01, 145.0), (0.05, 161.6), (0.1, 203.0), (0.25, 221.0), (0.5, 229.0),
                (0.75, 234.0), (0.9, 238.0), (0.99, 240.0), (1.0, 244.0))
PAPER_RGB = {"french": (0.509, 0.611, 0.633), "german": (0.472, 0.601, 0.639)}
PAPER_CEILING = 246.0
INK_RATIO = 0.1

WASHED_CONTRAST = 0.15
FAINT_CONTRAST = 0.35
INDEX_U, INDEX_V = 0.25, 0.17
INDEX_WASHED_SHARE = 0.5
PIP_RANKS = {"french": ("6", "7", "8", "9", "10"), "german": ("6", "7", "8", "9")}
PIP_WASHED_NEGATIVE = 0.04
PIP_FAINT_DIFFICULT = 0.0
FIGURE_WASHED_NEGATIVE = 0.35
FIGURE_WASHED_DIFFICULT = 0.1
FIGURE_FAINT_DIFFICULT = 0.35

PHONE_SIZE = (0.075, 0.155, 0.008)
PHONE_OFFSET = (0.0, -0.05, 0.012)

# How long laying one card takes, and its phases as fractions of that: the hand comes in carrying the
# card, lowers it over the pile, lets go, and leaves while the card settles.
LAY_SECONDS = 1.6
RELEASE = 0.58
TOSS_SHARE = 0.7
GRAVITY = 9.81
SLIDE_SECONDS = 0.055
LEAD_SECONDS, TAIL_SECONDS = 0.2, 0.4

TAKE_SECONDS = 1.6
GRASP_SECONDS = 0.48
REACHING_PACE = 0.7
RIM_LIFT_BEFORE_GRASP = (0.18, 0.08)
DRAG_SECONDS = 0.65
LEAVE_AFTER_GRASP, LEAVE_SECONDS = 0.60, 0.45
LEAVE_METRES, LEAVE_RISE = 0.36, 0.08
TAKE_DRAG = (0.02, 0.11)
TAKE_RISE = (0.0, 0.035)
TAKE_TURN = 0.5
TAKE_EXTRA_PITCH = math.radians(8)
FINGER_ROOM = 0.024
LOOSE_CARD_BEHIND_GRIP = 0.030
GRIP_HALF_WIDTH = 0.045

HELD_SHARE = 0.6
PACKET_SHARE = 0.5
PACKET_SPREAD = math.radians(0), math.radians(3)
PACKET_SLIP = 0.002
PACKET_GRIP_DEPTH = (0.012, 0.032)
SIDEWAYS_GRIP_DEPTH = (0.012, 0.025)
PACKET_GRIP_SIDE = 0.010
PACKET_IN_VIEW = (0.55, 0.9)
PACKET_HIGHEST_OF_CAMERA_HEIGHT = 0.35
FAN_CARDS = (1, 9)
FAN_SPREAD = math.radians(8), math.radians(17)
FAN_REACH = (0.085, 0.20)
FAN_HEIGHT = (0.035, 0.11)
FAN_TILT = math.radians(-22), math.radians(12)
FAN_HIGHEST_OF_CAMERA_DISTANCE = 0.5
FAN_SWAY_METRES, FAN_SWAY_TURN = 0.012, 0.06
FAN_GRIP_DEPTH = 0.012
HELD_CARD_STEP = 1.2 * CARD_T
FOREARM_CLEARANCE = 0.30


def class_id(label: str) -> int:
    suit, rank = label.split("_", 1)
    return SUITS.index(suit) * len(RANKS) + RANKS.index(rank)


@dataclass(frozen=True)
class Params:
    """What the Dataset Tool asks for; "random" draws the value from the seed."""
    deck: str = "french"
    played: int = 8                # cards already on the pile when the sequence starts
    laid: int = 1                  # cards laid onto it during the sequence
    taken: int = 0
    table: str = "random"
    light: str = "random"
    hand: bool = True
    camera: str = "handheld"
    seed: int = 1
    fps: int = 30
    size: int = 640
    framing: str = "random"
    held_fan: bool = True          # now and then another player holds open cards beside the pile

    def validated(self) -> "Params":
        if self.deck not in DECKS:
            raise ValueError(f"deck must be one of {', '.join(DECKS)}")
        if self.played < 0 or self.laid < 0 or self.played + self.laid > 36:
            raise ValueError("played + laid must stay within the 36 cards of a deck")
        if self.taken and (self.laid or not self.hand or not 0 < self.taken <= self.played):
            raise ValueError("taken needs a hand, no laid card and at least as many cards on the pile")
        for value, allowed, name in ((self.table, TABLES, "table"), (self.light, LIGHTS, "light"),
                                     (self.camera, CAMERA_PATHS, "camera"), (self.framing, FRAMINGS, "framing")):
            if value != "random" and value not in allowed:
                raise ValueError(f"{name} must be random or one of {', '.join(allowed)}")
        return self


def smoothstep(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def lerp(a, b, t: float):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def resolve(params: Params) -> dict:
    """The whole sequence as plain data: everything `render_table.py` needs, nothing it has to draw."""
    p = params.validated()
    rng = random.Random(p.seed)
    suits = DECKS[p.deck]
    labels = [f"{s}_{r}" for s in suits for r in RANKS]
    rng.shuffle(labels)

    # Vary the spread once per pile. Separate draws keep the cards and lights comparable
    # when the motion model changes.
    motion = random.Random(f"motion/{p.seed}")
    spread = motion.uniform(0.20, 0.48) * CARD_H
    pile = []
    for i in range(p.played):
        radius = spread * math.sqrt(rng.random())
        angle = rng.uniform(0, 2 * math.pi)
        pile.append({"label": labels[i], "x": radius * math.cos(angle), "y": radius * math.sin(angle),
                     "rotation": rng.uniform(0, 2 * math.pi)})

    camera = _camera(p, rng)
    if p.framing == "room":
        # Look across the pile towards the opposite seat. Keep the wrist
        # to one side of the phone when the camera is low.
        camera["tilt"] = math.radians(motion.uniform(53, 59))
        camera["roll"] = motion.uniform(-0.14, 0.14)
        camera["distance"] = motion.uniform(3.3, 4.0) * CARD_H
    duration = LEAD_SECONDS + p.laid * LAY_SECONDS + (TAKE_SECONDS if p.taken else 0) + TAIL_SECONDS

    laid = []
    side = motion.choice((-1.38, 1.38)) if p.framing == "room" else motion.uniform(-1.45, 1.45)
    for j in range(p.laid):
        start = LEAD_SECONDS + j * LAY_SECONDS
        # The hand comes from the player's side of the table, which is roughly where the phone is.
        entry = camera["azimuth"] + side + rng.uniform(-0.18, 0.18)
        target_radius = 0.30 * CARD_H * math.sqrt(rng.random())
        target_angle = rng.uniform(0, 2 * math.pi)
        toss = motion.random() < TOSS_SHARE
        speed = motion.uniform(0.7, 1.2) if toss else motion.uniform(0.06, 0.19)
        slide = 0.5 * speed * SLIDE_SECONDS
        laid.append({
            "label": labels[p.played + j],
            "start": start,
            "entry": entry,
            "x": target_radius * math.cos(target_angle) + 0.65 * slide * math.cos(entry),
            "y": target_radius * math.sin(target_angle) + 0.65 * slide * math.sin(entry),
            "rotation": rng.uniform(0, 2 * math.pi),
            "carry_turn": rng.uniform(-0.45, 0.45),      # how far it still turns before it lands
            "carry_pitch": math.radians(rng.uniform(10, 24)),
            "toss": toss,
            "speed": speed,
            "drop_height": rng.uniform(0.040, 0.065) if toss else rng.uniform(0.025, 0.031),
            "approach": rng.uniform(0.27, 0.38) if toss else rng.uniform(0.45, 0.65),
            "spin": rng.uniform(-3.5, 3.5) if toss else rng.uniform(-0.5, 0.5),
            "slide": (-slide * math.cos(entry), -slide * math.sin(entry)),
            "z": CARD_T * (p.played + j + 0.5),
        })

    take = _take(p, camera, pile) if p.taken else None
    table = _table(p, rng)
    room = _room(p, camera, table, [take] if take else laid)
    finish = _finish(rng)
    light = _light(p, rng, camera, top_rest(pile, laid), duration)
    return {
        "params": asdict(p),
        "duration": duration,
        "frames": round(duration * p.fps),
        "pile": pile,
        "laid": laid,
        "take": take,
        "table": table,
        "room": room,
        "finish": finish,
        "light": light,
        "hand": _hand(rng) if p.hand else None,
        "fan": _fan(p, camera, duration, labels[p.played + p.laid:]) if p.held_fan else None,
        "camera": camera,
    }


def camera_distance(u: float) -> float:
    """Distance in card heights. Keep close-ups and a small tail of wider views."""
    if u < 0.4:
        return 1.8 + 1.1 * u / 0.4
    if u < 0.95:
        return 2.9 + (u - 0.4)
    return 3.45 + 0.75 * (u - 0.95) / 0.05


def _camera(p: Params, rng: random.Random) -> dict:
    path = p.camera
    # Most sessions look down on a pile slightly off centre. Keep oblique views as well.
    # Bias the distance towards the middle of the 2D range, keeping both tails.
    shake = {"handheld": 1.0, "steady": 0.12, "sweep": 1.0}[path]
    waves = [(rng.uniform(0.4, 2.8), rng.uniform(0, 2 * math.pi)) for _ in range(12)]
    return {
        "path": path,
        "tilt": math.radians(60 * rng.random() ** (2.8 if path == "steady" else 1.65)),
        "azimuth": rng.uniform(0, 2 * math.pi),
        "roll": rng.uniform(-math.pi, math.pi),
        "distance": CARD_H * camera_distance(rng.random()),
        "fov": math.radians(rng.uniform(45, 55)),
        "target": (rng.uniform(-0.29, 0.29) * CARD_H, rng.uniform(-0.29, 0.29) * CARD_H),
        "shake_position": 0.004 * shake,                # metres
        "shake_rotation": math.radians(0.8) * shake,
        "sweep": math.radians(rng.uniform(-14, 14)) if path == "sweep" else 0.0,
        "waves": waves,
    }


def _table(p: Params, rng: random.Random) -> dict:
    kind = p.table if p.table != "random" else rng.choices(TABLES, weights=TABLE_WEIGHTS)[0]
    # Cloth colours: the greens, blues, reds and browns of Jass mats and tablecloths, and some greys.
    hue = rng.choice([rng.uniform(0.25, 0.42), rng.uniform(0.55, 0.66), rng.uniform(-0.03, 0.04),
                      rng.uniform(0.06, 0.11), rng.uniform(0, 1)]) % 1.0
    saturation = rng.uniform(0.0, 0.15) if rng.random() < 0.2 else rng.uniform(0.35, 0.85)
    value = rng.uniform(0.12, 0.6)
    second = ((hue + rng.uniform(-0.15, 0.15)) % 1.0, saturation * rng.uniform(0.5, 1.0),
              min(1.0, value * rng.uniform(1.3, 2.2)))
    table = {"kind": kind, "color": (hue, saturation, value), "second": second,
             "scale": rng.uniform(18, 70), "rotation": rng.uniform(0, math.pi), "coat": 0.0,
             "coat_roughness": 0.0, "roughness": CLOTH_ROUGHNESS}
    if kind == "wood":
        grain = tuple(rng.uniform(*bounds) for bounds in WOOD_HSV)
        table.update(color=grain, second=(grain[0], min(1.0, grain[1] * rng.uniform(1.0, 1.2)),
                                          grain[2] * rng.uniform(0.46, 0.69)),
                     scale=rng.uniform(7, 14), roughness=rng.uniform(*WOOD_ROUGHNESS))
    elif kind == "laminate":
        tone = rng.choice([tuple(rng.uniform(*bounds) for bounds in hsv) for hsv in LAMINATE_HSV])
        table.update(color=tone, second=(tone[0], tone[1], tone[2] * rng.uniform(0.85, 0.97)),
                     scale=rng.uniform(30, 90), roughness=rng.uniform(*LAMINATE_ROUGHNESS))
    if kind in GLOSSY_TABLES:
        table.update(coat=1.0, coat_roughness=rng.uniform(*TABLE_COAT_ROUGHNESS[kind]))
    return table


def _room(p: Params, camera: dict, table: dict, plays: list[dict]) -> dict:
    """The long edge runs along local Y. Positive X points into the table from the player's seat."""
    rng = random.Random(f"room/{p.seed}")
    # Replaying the resolved framing from render3d.jsonl must give the same furniture.
    framing = p.framing
    if framing == "random":
        framing = "edge" if random.Random(f"framing/{p.seed}").random() < 0.55 else "centre"
    width, length = rng.uniform(0.80, 1.03), rng.uniform(1.45, 2.15)
    camera["aperture"] = rng.uniform(10, 17)  # equivalent f-number on Blender's 36 mm sensor
    if framing == "edge":
        # Give even a close view space for the pile, a margin and a strip of floor.
        camera["distance"] = max(camera["distance"], 2.65 * CARD_H)
        camera["target"] = tuple(x * 0.55 for x in camera["target"])
    eye, target = camera_pose(camera, 0, 1)
    right, up, back = camera_axes(eye, target, camera["roll"], camera["azimuth"])
    # Intersect the plane through the lens and a line in the image with the tabletop.
    # This keeps the edge in view across the range of roll, tilt and field of view.
    side = rng.choice((-1, 1))
    if plays:
        entry = plays[0]["entry"]
        side = 1 if math.cos(entry) * right[0] + math.sin(entry) * right[1] > 0 else -1
    slope = rng.uniform(-0.20, 0.20)
    span = rng.uniform(0.27, 0.42) * 2 * math.tan(camera["fov"] / 2)
    normal = _add(_add(_scale(right, side), _scale(up, slope)), _scale(back, span))
    horizontal = math.hypot(*normal[:2])
    angle = math.atan2(-normal[1], -normal[0])
    if framing == "room":
        camera["aperture"] *= 0.56
        angle = camera["azimuth"]
        inset = rng.uniform(0.125, 0.175)
    elif framing == "edge":
        # 43 mm of scatter plus a 53 mm half diagonal and clearance for the roundover.
        inset = _dot(normal, eye) / horizontal
        if inset < 0.103:
            correction = min(0.034, 0.103 - inset)
            camera["target"] = tuple(x + correction * n / horizontal
                                     for x, n in zip(camera["target"], normal))
            inset = 0.103
        inset = min(inset, width / 2)
    else:
        inset = width * rng.uniform(0.41, 0.50)
    table.update(width=width, length=length, height=rng.uniform(0.72, 0.77),
                 thickness=rng.uniform(0.029, 0.049), bevel=rng.uniform(0.003, 0.008),
                 inset=inset, angle=angle, along=rng.uniform(-0.20, 0.20))
    if table["kind"] == "wood":
        table["rotation"] = rng.uniform(-0.045, 0.045)
        table["seam"] = rng.uniform(0.10, 0.24) if rng.random() < 0.65 else None
        knots = random.Random(f"oak/{p.seed}")
        table["knot"] = (inset - width / 2 + knots.uniform(-0.10, 0.18), -table["along"] + knots.uniform(-0.18, 0.18))
    return {"framing": framing,
            "chair": rng.choice([(0.035, 0.044, 0.053), (0.095, 0.060, 0.044), (0.06, 0.089, 0.079),
                                 (0.18, 0.14, 0.09)]),
            "chair_offset": rng.uniform(-0.36, 0.36), "chair_angle": rng.uniform(-0.20, 0.20),
            "floor": rng.uniform(0.55, 1.4), "rug": rng.random() < 0.4,
            "mat": rng.choice([-1, 1]) if table["kind"] == "wood" and rng.random() < 0.45 else 0}


def _finish(rng: random.Random) -> dict:
    if rng.random() < GLOSSY_DECK_SHARE:
        return {"kind": "glossy", "coat": rng.uniform(*COAT_WEIGHT), "coat_roughness": rng.uniform(*COAT_ROUGHNESS),
                "roughness": rng.uniform(*GLOSSY_BASE_ROUGHNESS)}
    return {"kind": "matte", "coat": 0.0, "coat_roughness": 0.0, "roughness": rng.uniform(*MATTE_ROUGHNESS)}


def _light(p: Params, rng: random.Random, camera: dict, top: dict, duration: float) -> dict:
    kind = p.light if p.light != "random" else rng.choices(LIGHTS, weights=LIGHT_WEIGHTS)[0]
    temperature = light_temperature(rng.random())
    white_balance = rng.uniform(*WHITE_BALANCE)
    light = {
        "kind": kind,
        "temperature": temperature,
        "white_balance": white_balance,
        "cast": white_balanced_cast(temperature, white_balance),
        "paper_level": paper_level(rng.random()),
        "lamps": [],
        "ambient": 0.0,
        "hdri": None,
        "hdri_rotation": 0.0,
        "aimed": False,
        "aim_point": None,
        "aim_seen": False,
    }
    if kind == "ceiling":
        light.update(_ceiling(rng, camera, top, duration))
    elif kind == "hdri":
        light.update(ambient=rng.uniform(*HDRI_AMBIENT), hdri=rng.choice(HDRIS), hdri_rotation=rng.uniform(0, 2 * math.pi))
    else:
        angle = rng.uniform(0, 2 * math.pi)
        reach = rng.uniform(*BULB_REACH)
        position = (reach * math.cos(angle), reach * math.sin(angle), rng.uniform(*BULB_HEIGHT))
        power = rng.uniform(*BULB_POWER)
        if kind == "lamp":
            lamp = {"shape": "sphere", "position": position, "size": rng.uniform(*BULB_RADIUS), "size_y": 0.0,
                    "rotation": 0.0, "power": power}
            ambient = rng.uniform(*BULB_AMBIENT)
        else:
            lamp = {"shape": "rectangle", "position": position, "size": WINDOW_SIZE, "size_y": WINDOW_SIZE,
                    "rotation": 0.0, "power": power * WINDOW_POWER_SHARE}
            ambient = rng.uniform(*WINDOW_AMBIENT)
        light.update(lamps=[lamp], ambient=ambient)
    return light


def _ceiling(rng: random.Random, camera: dict, top: dict, duration: float) -> dict:
    count = rng.choices(CEILING_LAMP_COUNTS, weights=CEILING_LAMP_COUNT_WEIGHTS)[0]
    heights = PENDANT_HEIGHT if rng.random() < PENDANT_SHARE else CEILING_HEIGHT
    lamps = []
    for _ in range(count):
        shape = rng.choice(["disc", "rectangle"])
        size = lamp_size(rng.random())
        lamps.append({"shape": shape, "position": None, "size": size,
                      "size_y": size if shape == "disc" else lamp_size(rng.random()),
                      "rotation": rng.uniform(0, math.pi), "power": rng.uniform(*CEILING_LAMP_POWER)})
    angle, offset = rng.uniform(0, 2 * math.pi), rng.uniform(0, CEILING_OFFSET)
    height = top["z"] + rng.uniform(*heights)
    first = (offset * math.cos(angle), offset * math.sin(angle), height)
    aimed = rng.random() < AIMED_CEILING_SHARE
    aim_point, aim_seen = None, False
    if aimed:
        first, aim_point, aim_seen = _aim(rng, camera, top, duration, height)
        size = aimed_lamp_size(rng.random())
        lamps[0].update(size=size, size_y=size if lamps[0]["shape"] == "disc" else size * rng.uniform(*AIMED_LAMP_ASPECT))
    lamps[0]["position"] = first
    for lamp in lamps[1:]:
        angle, distance = rng.uniform(0, 2 * math.pi), rng.uniform(*NEIGHBOUR_LAMP_DISTANCE)
        lamp["position"] = (first[0] + distance * math.cos(angle), first[1] + distance * math.sin(angle),
                            max(top["z"] + heights[0], first[2] + rng.uniform(-0.1, 0.1)))
    share = rng.uniform(*CEILING_AMBIENT_SHARE)
    centre = (top["x"], top["y"], top["z"])
    lamp_irradiance = sum(irradiance(centre, lamp) for lamp in lamps)
    world_radiance = share / (1 - share) * lamp_irradiance / math.pi
    return {"lamps": lamps, "ambient": world_radiance / WORLD_GREY, "aimed": aimed, "aim_point": aim_point,
            "aim_seen": aim_seen, "ambient_share": share}


def _aim(rng: random.Random, camera: dict, top: dict, duration: float, height: float):
    position, target = camera_pose(camera, aim_time(top, duration), duration)
    axes = camera_axes(position, target, camera["roll"], camera["azimuth"])
    cos_r, sin_r = math.cos(top["rotation"]), math.sin(top["rotation"])
    lamp = point = None
    for _ in range(AIM_TRIES):
        u = rng.uniform(-AIM_SPAN, AIM_SPAN) * CARD_W
        v = rng.uniform(-AIM_SPAN, AIM_SPAN) * CARD_H
        point = (top["x"] + u * cos_r - v * sin_r, top["y"] + u * sin_r + v * cos_r, top["z"])
        lamp = mirror_lamp_position(point, position, height)
        if not phone_blocks(point, lamp, position, axes):
            return lamp, point, True
    return lamp, point, False


def light_temperature(u: float) -> float:
    low, high = TEMPERATURE
    return low + (high - low) * u * u


def lamp_size(u: float) -> float:
    low, high = CEILING_LAMP_SIZE
    return low + (high - low) * u * u


def aimed_lamp_size(u: float) -> float:
    low, high = AIMED_LAMP_SIZE
    return low + (high - low) * u


def top_rest(pile: list[dict], laid: list[dict]) -> dict:
    if laid:
        card = laid[-1]
        return {"x": card["x"] + card["slide"][0], "y": card["y"] + card["slide"][1], "z": card["z"] + CARD_T / 2,
                "rotation": card["rotation"], "start": card["start"], "settled": settle_time(card)}
    if pile:
        card = pile[-1]
        return {"x": card["x"], "y": card["y"], "z": CARD_T * len(pile), "rotation": card["rotation"], "start": 0.0}
    return {"x": 0.0, "y": 0.0, "z": 0.0, "rotation": 0.0, "start": 0.0}


def aim_time(top: dict, duration: float) -> float:
    settled = top.get("settled", 0.0)
    return (min(settled, duration) + duration) / 2


def _hand(rng: random.Random) -> dict:
    mostly_light = rng.uniform(0, 1) ** 2.2
    light, dark = (0.65, 0.375, 0.335), (0.16, 0.072, 0.050)
    return {"skin": lerp(light, dark, mostly_light), "size": rng.uniform(0.89, 1.09),
            "left": rng.random() >= 0.5, "curl": rng.uniform(0.78, 1.12)}


def _fan(p: Params, camera: dict, duration: float, undealt: list[str]) -> dict | None:
    rng = random.Random(f"fan/{p.seed}")
    if rng.random() >= HELD_SHARE or not undealt:
        return None
    count = min(rng.randint(*FAN_CARDS), len(undealt))
    side = rng.uniform(0, 2 * math.pi)
    reach = rng.uniform(*FAN_REACH)
    tilt = rng.uniform(*FAN_TILT)
    height = rng.uniform(*FAN_HEIGHT) + FOREARM_CLEARANCE * max(0.0, math.sin(-tilt))
    packet = rng.random() < PACKET_SHARE
    spread = rng.uniform(*(PACKET_SPREAD if packet else FAN_SPREAD))
    slip = PACKET_SLIP if packet else 0.0
    z = min(height, FAN_HIGHEST_OF_CAMERA_DISTANCE * camera["distance"])
    x, y = reach * math.cos(side), reach * math.sin(side)
    sideways = packet and rng.random() < 0.5
    depths = SIDEWAYS_GRIP_DEPTH if sideways else PACKET_GRIP_DEPTH
    grip_depth = rng.uniform(*depths) if packet else FAN_GRIP_DEPTH
    if packet:
        eye, target = camera_pose(camera, duration / 2, duration)
        z = min(z, PACKET_HIGHEST_OF_CAMERA_HEIGHT * eye[2])
        x, y = _in_view(rng, camera, eye, target, z)
        side = math.atan2(y, x)
    heading = side + math.pi + rng.uniform(-0.9, 0.9)
    hand = _hand(rng)
    away_from_fingers = 1 if hand["left"] else -1
    if packet:
        length = CARD_W if sideways else CARD_H
        x -= (length / 2 - grip_depth) * math.cos(heading)
        y -= (length / 2 - grip_depth) * math.sin(heading)
    return {
        "style": "packet" if packet else "fan",
        "hand": hand,
        "x": x, "y": y, "z": z, "heading": heading, "tilt": tilt,
        "sway": [(rng.uniform(-1, 1) * FAN_SWAY_METRES, rng.uniform(-1, 1) * FAN_SWAY_METRES,
                  rng.uniform(-1, 1) * FAN_SWAY_TURN) for _ in range(3)],
        "sideways": sideways,
        "grip_depth": grip_depth,
        "grip_side": away_from_fingers * rng.uniform(0 if sideways else -1, 1) * PACKET_GRIP_SIDE if packet else 0.0,
        "thickness": count * HELD_CARD_STEP,
        "cards": [{"label": label, "turn": (i - (count - 1) / 2) * spread + rng.uniform(-0.03, 0.03),
                   "slip": (rng.uniform(-1, 1) * slip, rng.uniform(-1, 1) * slip),
                   "upside_down": rng.random() < 0.5, "depth": -(count - 1 - i) * HELD_CARD_STEP}
                  for i, label in enumerate(undealt[:count])],
    }


def _in_view(rng: random.Random, camera: dict, eye, target, z: float) -> tuple[float, float]:
    right, up, back = camera_axes(eye, target, camera["roll"], camera["azimuth"])
    tangent = math.tan(camera["fov"] / 2)
    while True:
        u, v = (rng.uniform(-PACKET_IN_VIEW[1], PACKET_IN_VIEW[1]) for _ in range(2))
        ray = _sub(_add(_scale(right, u * tangent), _scale(up, v * tangent)), back)
        if max(abs(u), abs(v)) >= PACKET_IN_VIEW[0] and ray[2] < 0:
            return _add(eye, _scale(ray, (z - eye[2]) / ray[2]))[:2]


def _outline(card: dict) -> list[tuple[float, float]]:
    c, s = math.cos(card["rotation"]), math.sin(card["rotation"])
    steps = [i / 8 - 0.5 for i in range(9)]
    rim = [(u * CARD_W, v * CARD_H) for u in steps for v in steps if abs(u) == 0.5 or abs(v) == 0.5]
    return [(card["x"] + x * c - y * s, card["y"] + x * s + y * c) for x, y in rim]


def _rim_reach(towards: float) -> float:
    return 0.5 / max(abs(math.cos(towards)) / CARD_W, abs(math.sin(towards)) / CARD_H)


def _take(p: Params, camera: dict, pile: list[dict]) -> dict:
    rng = random.Random(f"take/{p.seed}")
    top = pile[-1]
    wished = camera["azimuth"] + rng.uniform(-1.45, 1.45)
    slant = rng.uniform(-0.18, 0.18)
    edges = sorted((top["rotation"] + k * math.pi / 2 for k in range(4)), key=lambda edge: -math.cos(edge - wished))

    def spans(edge: float, count: int) -> tuple[float, float]:
        heading = edge + slant + math.pi
        reach = _rim_reach(heading + math.pi - top["rotation"])
        behind = ahead = 0.0
        for card in pile[-count:]:
            for x, y in _outline(card):
                dx, dy = x - top["x"], y - top["y"]
                along = dx * math.cos(heading) + dy * math.sin(heading)
                across = dy * math.cos(heading) - dx * math.sin(heading)
                ahead = max(ahead, along)
                if abs(across) < GRIP_HALF_WIDTH:
                    behind = max(behind, -along - reach)
        return behind, ahead

    count, edge = next((n, e) for n in range(p.taken, 0, -1) for e in edges[:2]
                       if spans(e, n)[0] <= LOOSE_CARD_BEHIND_GRIP)
    heading = edge + slant + math.pi
    reach = _rim_reach(heading + math.pi - top["rotation"])
    ahead = spans(edge, count)[1]
    return {
        "count": count,
        "start": LEAD_SECONDS,
        "grasp": LEAD_SECONDS + GRASP_SECONDS,
        "entry": heading + math.pi,
        "heading": heading,
        "centre": (top["x"], top["y"], CARD_T * (len(pile) - 0.5)),
        "reach": reach,
        "ahead": ahead,
        "pitch": math.asin(FINGER_ROOM / (ahead + reach)) + rng.uniform(0, TAKE_EXTRA_PITCH),
        "drag": rng.uniform(*TAKE_DRAG),
        "rise": rng.uniform(*TAKE_RISE),
        "turn": rng.uniform(-TAKE_TURN, TAKE_TURN),
        "wrist_turn": rng.uniform(-0.45, 0.45),
    }


def fan_pose(fan: dict, progress: float) -> tuple[tuple[float, float, float], float]:
    """Where the fan is held and which way it points, `progress` running from 0 to 1 over the sequence."""
    before, after = (fan["sway"][:2], fan["sway"][1:])[progress >= 0.5]
    dx, dy, turn = lerp(before, after, smoothstep(progress * 2 % 1 if progress < 1 else 1))
    return (fan["x"] + dx, fan["y"] + dy, fan["z"]), fan["heading"] + turn


# --- Poses over time -------------------------------------------------------------------------------

def flight_time(card: dict) -> float:
    return math.sqrt(2 * card["drop_height"] / GRAVITY)


def settle_time(card: dict) -> float:
    return card["start"] + RELEASE * LAY_SECONDS + flight_time(card) + SLIDE_SECONDS


def laid_card_pose(card: dict, t: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Position and (pitch, 0, yaw). The pitch axis turns with the grip until the card leaves it."""
    elapsed = t - (card["start"] + RELEASE * LAY_SECONDS)
    flight = flight_time(card)
    speed = card["speed"]
    height = card["drop_height"]
    release_pitch = card["carry_pitch"] * (0.55 if card["toss"] else 0.3)
    if elapsed < 0:
        # Cubic Hermite approach, at rest outside the picture and matching the velocity
        # and spin at release. A placed card slows down, a tossed one keeps travelling.
        duration = card["approach"]
        u = max(0.0, 1 + elapsed / duration)
        s = smoothstep(u)
        tangent = duration * u * u * (u - 1)
        distance = 0.36 * (1 - s) + speed * (flight * s - tangent)
        z = 0.11 * (1 - s) + height * s
        pitch = card["carry_pitch"] * (1 - s) + release_pitch * s
        turn = card["carry_turn"] * (1 - s) + card["spin"] * (tangent - flight * s)
    elif elapsed < flight:
        distance = speed * (flight - elapsed)
        z = height - GRAVITY * elapsed ** 2 / 2
        pitch = release_pitch * (1 - elapsed / flight)
        turn = card["spin"] * (elapsed - flight)
    else:
        # Constant deceleration on the table until the card stops.
        u = min(1.0, (elapsed - flight) / SLIDE_SECONDS)
        distance = -speed * SLIDE_SECONDS * u * (1 - 0.5 * u)
        z = pitch = turn = 0.0
    position = (card["x"] + distance * math.cos(card["entry"]),
                card["y"] + distance * math.sin(card["entry"]), card["z"] + z)
    return position, (pitch, 0.0, card["rotation"] + turn)


def laid_card_resting(card: dict, t: float) -> bool:
    return t >= settle_time(card)


def grip_heading(card: dict, yaw: float) -> float:
    # Keep the pinch on a straight section of the rim. Approaching a corner
    # diagonally would put the supporting fingers through the face.
    angle = card["entry"] - card["rotation"]
    edge = round(angle / (math.pi / 2)) * (math.pi / 2)
    return yaw + math.pi + edge + max(-0.18, min(0.18, angle - edge))


def finger_release(card: dict, t: float) -> tuple[float, float]:
    """Open quickly enough to clear the tilting card, easing out as the rim slips free."""
    elapsed = t - (card["start"] + RELEASE * LAY_SECONDS)
    lift = min(1.0, max(0.0, elapsed / 0.052))
    return lift * (2 - lift), smoothstep(elapsed / 0.105)


def joint_angles(hand: dict, card: dict, t: float) -> dict:
    """Local joint rotations in degrees about the axes of the resting grip.

    The thumb and index stay locked until release. The outer fingers flex
    slightly during approach, then open in sequence as the wrist draws back.
    """
    elapsed = t - (card["start"] + RELEASE * LAY_SECONDS)
    reach = smoothstep(1 + elapsed / card["approach"])
    thumb, index = finger_release(card, t)
    flick = 1.0 if card["toss"] else 0.72
    withdraw = smoothstep(elapsed / 0.21)
    wrist = (3 * reach - 8 * withdraw, 10 * (1 - reach) - 8 * withdraw,
             math.degrees(card["carry_turn"]) * (1 - reach) * 0.7 + 7 * withdraw)
    lift = thumb * flick
    tip = smoothstep((elapsed - 0.012) / 0.070) * flick
    support = min(1.0, max(0.0, elapsed / 0.045))
    support *= 2 - support
    angles = {
        "wrist": wrist,
        "thumb": [(2 * lift, -4 * lift, 3 * lift), (0, -8 * lift, 4 * lift), (0, -9 * tip, 0)],
        "index": [(0, 0, -support), (0, 2 * support, -3 * index),
                  (-6 * support, 0, -10 * index), (-5 * index, 0, -6 * index)],
    }
    for i, name in enumerate(("middle", "ring", "little")):
        delay = 0.009 + 0.011 * i
        curl = 10 * (hand["curl"] - 0.95) - 2 * (1 - reach)
        extend = smoothstep((elapsed - delay) / 0.128) * flick
        distal = smoothstep((elapsed - delay - 0.018) / 0.135) * flick
        angles[name] = [(0, 0, curl * 0.25 - extend), (0, 2 * extend, curl - 5 * extend),
                        ((-4 + 2 * i) * extend, 0, curl - (16 - i * 2) * extend),
                        (0, 4 * distal, curl - 12 * distal)]
    return angles


def hand_pose(card: dict, t: float) -> tuple[tuple[float, float, float], float, float] | None:
    """The same point on the rim stays between thumb and fingertips until release."""
    if t < card["start"] or t > card["start"] + LAY_SECONDS:
        return None
    release = card["start"] + RELEASE * LAY_SECONDS
    centre, (pitch, _, yaw) = laid_card_pose(card, min(t, release))
    heading = grip_heading(card, yaw)
    grip = _rim_point(centre, heading, pitch, _rim_reach(heading + math.pi - yaw))
    if t <= release:
        return grip, heading, pitch
    away, pitch = _withdrawn(grip, card["entry"], pitch, t - release)
    return away, heading, pitch


def _rim_point(centre, heading: float, pitch: float, reach: float) -> tuple[float, float, float]:
    horizontal = reach * math.cos(pitch)
    return (centre[0] - horizontal * math.cos(heading), centre[1] - horizontal * math.sin(heading),
            centre[2] + reach * math.sin(pitch))


def _withdrawn(grip, entry: float, pitch: float, elapsed: float) -> tuple[tuple[float, float, float], float]:
    # Withdraw the supporting fingers before lifting the wrist.
    u = elapsed / 0.31
    s = smoothstep(u)
    retreat = 0.035 * smoothstep(elapsed / 0.055) + 0.305 * s
    away = (grip[0] + retreat * math.cos(entry), grip[1] + retreat * math.sin(entry),
            grip[2] + 0.09 * smoothstep(u - 0.18))
    return away, pitch * (1 - s)


def take_phase(take: dict, t: float) -> str:
    if t < take["grasp"] - RIM_LIFT_BEFORE_GRASP[0]:
        return "resting"
    return "held" if t >= take["grasp"] else "loosening"


def gone_time(take: dict) -> float:
    return take["grasp"] + LEAVE_AFTER_GRASP + LEAVE_SECONDS


def taken_pose(take: dict, t: float) -> tuple[tuple[float, float, float], float, float]:
    elapsed = t - take["grasp"]
    begins, ends = RIM_LIFT_BEFORE_GRASP
    pitch = take["pitch"] * smoothstep((elapsed + begins) / (begins - ends))
    dragged = smoothstep(elapsed / DRAG_SECONDS)
    leaving = smoothstep((elapsed - LEAVE_AFTER_GRASP) / LEAVE_SECONDS)
    distance = take["drag"] * dragged + LEAVE_METRES * leaving
    x, y, z = take["centre"]
    centre = (x + distance * math.cos(take["entry"]), y + distance * math.sin(take["entry"]),
              z + take["ahead"] * math.sin(pitch) + take["rise"] * dragged + LEAVE_RISE * leaving)
    return centre, pitch, take["turn"] * dragged


def taking_hand_pose(take: dict, t: float) -> tuple[tuple[float, float, float], float, float]:
    centre, pitch, turn = taken_pose(take, max(t, take["grasp"]))
    heading = take["heading"] + turn
    grip = _rim_point(centre, heading, pitch, take["reach"])
    if t >= take["grasp"]:
        return grip, heading, pitch
    away, pitch = _withdrawn(grip, take["entry"], pitch, (take["grasp"] - t) * REACHING_PACE)
    return away, heading, pitch


def taking_joint_angles(hand: dict, take: dict, t: float) -> dict:
    placement = {"start": 0.0, "approach": DRAG_SECONDS, "toss": False, "carry_turn": take["wrist_turn"]}
    return joint_angles(hand, placement, RELEASE * LAY_SECONDS + (take["grasp"] - t) * REACHING_PACE)


def playing_hand(scene: dict, t: float) -> tuple[tuple[tuple[float, float, float], float, float], dict]:
    if scene["take"]:
        return taking_hand_pose(scene["take"], t), taking_joint_angles(scene["hand"], scene["take"], t)
    # Park the hand off to the side between plays. Moving it below the
    # table in one frame would put a streak across the pile at the cut.
    card = scene["laid"][min(len(scene["laid"]) - 1, max(0, int((t - LEAD_SECONDS) / LAY_SECONDS)))]
    held_time = max(card["start"], min(t, card["start"] + LAY_SECONDS))
    return hand_pose(card, held_time), joint_angles(scene["hand"], card, held_time)


def camera_pose(camera: dict, t: float, duration: float) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Camera position and the point it looks at, with the shake of a phone held over the table."""
    azimuth = camera["azimuth"] + camera["sweep"] * (t / max(duration, 1e-6) - 0.5)
    tilt, distance = camera["tilt"], camera["distance"]
    tx, ty = camera["target"]
    waves = camera["waves"]

    def wave(i: int) -> float:
        # Three waves per axis, of different speeds, so the shake does not repeat within a sequence.
        return sum(math.sin(2 * math.pi * f * t + phase) for f, phase in waves[3 * i:3 * i + 3]) / 3

    shake = camera["shake_position"]
    position = (tx + distance * math.sin(tilt) * math.cos(azimuth) + shake * wave(0),
                ty + distance * math.sin(tilt) * math.sin(azimuth) + shake * wave(1),
                distance * math.cos(tilt) + shake * wave(2))
    turn = camera["shake_rotation"] * distance
    target = (tx + turn * wave(3), ty + turn * wave(1), 0.0)
    return position, target


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _scale(a, k: float):
    return tuple(x * k for x in a)


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    length = math.sqrt(_dot(a, a))
    return _scale(a, 1 / length) if length > 0 else a


def luminance(rgb) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def kelvin(temperature: float) -> tuple[float, float, float]:
    """Colour of a light of this temperature, normalised to its brightest channel."""
    t = temperature / 100
    r = 1.0 if t <= 66 else min(1, 1.2929 * (t - 60) ** -0.1332)
    g = min(1, 0.3901 * math.log(t) - 0.6318) if t <= 66 else min(1, 1.1299 * (t - 60) ** -0.0755)
    b = 1.0 if t >= 66 else (0 if t <= 19 else min(1, 0.5432 * math.log(t - 10) - 1.1962))
    return (r, max(g, 0), max(b, 0))


def white_balanced_cast(temperature: float, white_balance: float) -> tuple[float, float, float]:
    left = tuple(max(c, 1e-4) ** (1 - white_balance) for c in kelvin(temperature))
    return _scale(left, 1 / luminance(left))


def _srgb_encode(v: float) -> float:
    v = min(1.0, max(0.0, v))
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def tone(rgb) -> tuple[float, float, float]:
    lowest = min(rgb)
    offset = lowest - 6.25 * lowest * lowest if lowest < 0.08 else 0.04
    c = [v - offset for v in rgb]
    peak = max(c)
    if peak >= KHRONOS_START_COMPRESSION:
        d = 1 - KHRONOS_START_COMPRESSION
        new_peak = 1 - d * d / (peak + d - KHRONOS_START_COMPRESSION)
        c = [v * new_peak / peak for v in c]
        g = 1 - 1 / (KHRONOS_DESATURATION * (peak - new_peak) + 1)
        c = [v * (1 - g) + new_peak * g for v in c]
    return tuple(255 * _srgb_encode(v) for v in c)


def roll_off(level: float) -> float:
    if level <= ROLL_OFF_KNEE:
        return level
    span, room = 255.0 - ROLL_OFF_KNEE, ROLL_OFF_CEILING - ROLL_OFF_KNEE
    left = 1 - min(1.0, (level - ROLL_OFF_KNEE) / span)
    return ROLL_OFF_KNEE + room * (1 - left ** (span / room))


def display(rgb) -> tuple[float, float, float]:
    return tuple(roll_off(v) for v in tone(rgb))


def paper_level(u: float) -> float:
    for (u0, l0), (u1, l1) in zip(PAPER_LEVELS, PAPER_LEVELS[1:]):
        if u <= u1:
            return l0 + (l1 - l0) * (u - u0) / (u1 - u0)
    return PAPER_LEVELS[-1][1]


def _exposure_reaching(radiance, level: float, channel) -> float:
    low, high = -16.0, 16.0
    for _ in range(60):
        middle = (low + high) / 2
        if channel(display(_scale(radiance, 2 ** middle))) < level:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def exposure_for(paper, level: float) -> float:
    # Meter luminance so the weak red channel in a scan cannot lift the whole room.
    neutral = (luminance(paper),) * 3
    return min(_exposure_reaching(neutral, level, min), _exposure_reaching(paper, PAPER_CEILING, max))


def camera_axes(position, target, roll: float, azimuth: float = -math.pi / 2):
    forward = _unit(_sub(target, position))
    back = _scale(forward, -1)
    # A world-up tracking constraint can roll 180° as a handheld phone crosses
    # the vertical. Project a fixed horizontal axis into the image plane instead.
    horizontal = (-math.sin(azimuth), math.cos(azimuth), 0.0)
    up = _unit(_cross(back, horizontal))
    right = _cross(up, back)
    c, s = math.cos(roll), math.sin(roll)
    return _add(_scale(right, c), _scale(up, s)), _add(_scale(right, -s), _scale(up, c)), back


def phone_blocks(point, towards, camera_position, axes) -> bool:
    local = [_dot(_sub(point, camera_position), axis) for axis in axes]
    direction = [_dot(_sub(towards, point), axis) for axis in axes]
    enter, leave = 0.0, 1.0
    for k in range(3):
        low = PHONE_OFFSET[k] - PHONE_SIZE[k] / 2
        high = PHONE_OFFSET[k] + PHONE_SIZE[k] / 2
        if abs(direction[k]) < 1e-12:
            if not low <= local[k] <= high:
                return False
            continue
        a, b = (low - local[k]) / direction[k], (high - local[k]) / direction[k]
        enter, leave = max(enter, min(a, b)), min(leave, max(a, b))
        if enter > leave:
            return False
    return True


def mirror_lamp_position(point, camera_position, height: float, max_reach: float = MAX_AIM_REACH):
    incoming = _unit(_sub(point, camera_position))
    out = (incoming[0], incoming[1], -incoming[2])
    rise = height - point[2]
    reach = rise * math.hypot(out[0], out[1]) / out[2]
    if reach > max_reach:
        rise *= max_reach / reach
    return _add(point, _scale(out, rise / out[2]))


def lamp_area(lamp: dict) -> float:
    if lamp["shape"] == "sphere":
        return math.pi * lamp["size"] ** 2
    if lamp["shape"] == "disc":
        return math.pi * (lamp["size"] / 2) ** 2
    return lamp["size"] * lamp["size_y"]


def lamp_radiance(lamp: dict) -> float:
    if lamp["shape"] == "sphere":
        return lamp["power"] / (4 * math.pi ** 2 * lamp["size"] ** 2)
    return lamp["power"] / (math.pi * lamp_area(lamp))


def irradiance(point, lamp: dict, normal=(0.0, 0.0, 1.0), steps: int = 6) -> float:
    if lamp["shape"] == "sphere":
        towards = _sub(lamp["position"], point)
        distance2 = _dot(towards, towards)
        return lamp["power"] / (4 * math.pi) * max(0.0, _dot(normal, towards)) / distance2 ** 1.5
    radiance = lamp_radiance(lamp)
    c, s = math.cos(lamp["rotation"]), math.sin(lamp["rotation"])
    patches = []
    for i in range(steps):
        for j in range(steps):
            u, v = ((i + 0.5) / steps - 0.5) * lamp["size"], ((j + 0.5) / steps - 0.5) * lamp["size_y"]
            if lamp["shape"] == "disc" and math.hypot(u / lamp["size"], v / lamp["size_y"]) > 0.5:
                continue
            patches.append((lamp["position"][0] + u * c - v * s, lamp["position"][1] + u * s + v * c,
                            lamp["position"][2]))
    area = lamp_area(lamp) / len(patches)
    total = 0.0
    for patch in patches:
        towards = _sub(patch, point)
        distance2 = _dot(towards, towards)
        distance = math.sqrt(distance2)
        cos_point = max(0.0, _dot(normal, towards) / distance)
        cos_lamp = max(0.0, towards[2] / distance)
        total += radiance * cos_point * cos_lamp * area / distance2
    return total


def split_glare(glossy_paper, glossy_ink):
    paper = tuple(max(0.0, (p - i) / (1 - INK_RATIO)) for p, i in zip(glossy_paper, glossy_ink))
    mirrored = tuple(max(0.0, (i - INK_RATIO * p) / (1 - INK_RATIO)) for p, i in zip(glossy_paper, glossy_ink))
    return paper, mirrored


def darkest(rgb) -> float:
    return min(display(rgb))


def glare_contrast(glossy_paper, glossy_ink) -> float:
    paper, mirrored = split_glare(glossy_paper, glossy_ink)
    ink = _scale(paper, INK_RATIO)
    plain = darkest(paper) - darkest(ink)
    if plain <= 1e-6:
        return 1.0
    left = (darkest(_add(paper, mirrored)) - darkest(_add(ink, mirrored))) / plain
    return min(1.0, max(0.0, left))


def corner_of(u: float, v: float) -> str | None:
    if (u < INDEX_U or u > 1 - INDEX_U) and (v < INDEX_V or v > 1 - INDEX_V):
        return ("t" if v < 0.5 else "b") + ("l" if u < 0.5 else "r")
    return None


def glare_verdict(label: str, samples: list[tuple[float, float, float]]) -> tuple[str | None, str, dict]:
    suit, rank = label.split("_", 1)
    deck = next(name for name, suits in DECKS.items() if suit in suits)
    corners: dict[str, list[float]] = {"tl": [], "tr": [], "bl": [], "br": []}
    face: list[float] = []
    for u, v, contrast in samples:
        corner = corner_of(u, v)
        (corners[corner] if corner else face).append(contrast)
    corners_washed = sum(1 for values in corners.values()
                         if values and sum(c < WASHED_CONTRAST for c in values) >= INDEX_WASHED_SHARE * len(values))
    washed = sum(c < WASHED_CONTRAST for c in face) / max(1, len(face))
    faint = sum(c < FAINT_CONTRAST for c in face) / max(1, len(face))
    stats = {"washed": round(washed, 3), "faint": round(faint, 3), "corners_washed": corners_washed,
             "least_contrast": round(min((c for _, _, c in samples), default=1.0), 3)}
    if corners_washed == len(corners):
        return "negative", "glare washes out every corner", stats
    if rank in PIP_RANKS[deck]:
        if washed >= PIP_WASHED_NEGATIVE:
            return "negative", "glare washes out pips", stats
        if washed > 0 or faint > PIP_FAINT_DIFFICULT:
            return "difficult", "glare over the pips", stats
    else:
        if washed >= FIGURE_WASHED_NEGATIVE:
            return "negative", "glare washes out the picture", stats
        if washed >= FIGURE_WASHED_DIFFICULT or faint >= FIGURE_FAINT_DIFFICULT:
            return "difficult", "glare over the picture", stats
    return None, "", stats
