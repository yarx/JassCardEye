"""Checks the scenes of the 3D counting sequences without Blender.

    python3 src/tools/render3d/test_scene.py

What a seed means is decided in scene.py, so the promises the 3D frames rest on can be held to account
here, on any runner: the same seed gives the same scene, a pile never mixes the decks or repeats a card,
the laid card ends up lying flat on top of the pile at the right height, the hand holds it by its edge
and has left it when it lies still, cards taken away move as one stack in the hand and never through the
pile, held cards stay in the picture and off the table, and the camera stays in the range the 2D generator
draws from.
Exits non-zero after listing the broken promises.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene as S  # noqa: E402

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    if not ok:
        failures.append(what)


def within(value: float, bounds, slack: float = 1e-9) -> bool:
    return bounds[0] - slack <= value <= bounds[1] + slack


def check_light_and_material() -> None:
    for seed in range(300):
        params = S.Params(deck=list(S.DECKS)[seed % 2], played=seed % 34, seed=seed)
        scene = S.resolve(params)
        light, finish, table = scene["light"], scene["finish"], scene["table"]
        top = S.top_rest(scene["pile"], scene["laid"])
        check(light["kind"] in S.LIGHTS, f"seed {seed}: unknown light {light['kind']}")
        check(within(light["temperature"], S.TEMPERATURE), f"seed {seed}: colour temperature out of range")
        check(within(light["white_balance"], S.WHITE_BALANCE), f"seed {seed}: white balance out of range")
        check(abs(S.luminance(light["cast"]) - 1) < 1e-9, f"seed {seed}: the colour cast changes the brightness")
        check(within(light["paper_level"], (S.PAPER_LEVELS[0][1], S.PAPER_LEVELS[-1][1])), f"seed {seed}: paper level out of range")
        if finish["kind"] == "glossy":
            check(within(finish["coat"], S.COAT_WEIGHT) and within(finish["coat_roughness"], S.COAT_ROUGHNESS)
                  and within(finish["roughness"], S.GLOSSY_BASE_ROUGHNESS), f"seed {seed}: a glossy deck out of range")
        else:
            check(finish["coat"] == 0.0 and within(finish["roughness"], S.MATTE_ROUGHNESS), f"seed {seed}: a matte deck out of range")
        if table["kind"] in S.GLOSSY_TABLES:
            check(table["coat"] == 1.0 and within(table["coat_roughness"], S.TABLE_COAT_ROUGHNESS[table["kind"]]),
                  f"seed {seed}: a {table['kind']} table without its coat")
        else:
            check(table["coat"] == 0.0 and table["roughness"] == S.CLOTH_ROUGHNESS, f"seed {seed}: a cloth with a coat")
        if light["kind"] == "ceiling":
            check(len(light["lamps"]) in S.CEILING_LAMP_COUNTS, f"seed {seed}: {len(light['lamps'])} ceiling lamps")
            highest = top["z"] + max(S.CEILING_HEIGHT[1], S.PENDANT_HEIGHT[1]) + 0.1
            for index, lamp in enumerate(light["lamps"]):
                sizes = S.AIMED_LAMP_SIZE if light["aimed"] and index == 0 else S.CEILING_LAMP_SIZE
                check(lamp["shape"] in ("disc", "rectangle"), f"seed {seed}: a ceiling lamp of shape {lamp['shape']}")
                aimed_lamp = light["aimed"] and index == 0
                aspect = (S.AIMED_LAMP_ASPECT[0] * lamp["size"], lamp["size"]) if lamp["shape"] == "rectangle" else (lamp["size"],) * 2
                size_y = within(lamp["size_y"], aspect) if aimed_lamp else within(lamp["size_y"], sizes)
                check(within(lamp["size"], sizes) and size_y,
                      f"seed {seed}: a ceiling lamp of {lamp['size']:.2f} × {lamp['size_y']:.2f} m")
                check(within(lamp["power"], S.CEILING_LAMP_POWER), f"seed {seed}: a ceiling lamp of {lamp['power']:.0f} W")
                check(top["z"] + 0.3 < lamp["position"][2] <= highest, f"seed {seed}: a ceiling lamp at {lamp['position'][2]:.2f} m")
            check(within(light["ambient_share"], S.CEILING_AMBIENT_SHARE), f"seed {seed}: room light out of range")
        deck = params.deck
        lit = 0.01 + seed / 30
        paper = tuple(p * c * lit for p, c in zip(S.PAPER_RGB[deck], light["cast"]))
        exposure = S.exposure_for(paper, light["paper_level"])
        neutral = min(S.display((S.luminance(paper) * 2 ** exposure,) * 3))
        brightest = max(S.display(S._scale(paper, 2 ** exposure)))
        check(brightest <= S.PAPER_CEILING + 0.5, f"seed {seed}: the paper's brightest channel at {brightest:.1f}")
        check(abs(neutral - light["paper_level"]) < 0.5 or abs(brightest - S.PAPER_CEILING) < 0.5,
              f"seed {seed}: the exposure misses the paper level ({neutral:.1f} for {light['paper_level']:.1f})")


def check_aimed_glare() -> None:
    aimed = seen = 0
    total = 800
    for seed in range(total):
        scene = S.resolve(S.Params(deck=list(S.DECKS)[seed % 2], played=seed % 34, seed=seed))
        light = scene["light"]
        if not light["aimed"]:
            continue
        aimed += 1
        seen += light["aim_seen"]
        top = S.top_rest(scene["pile"], scene["laid"])
        point, lamp = light["aim_point"], light["lamps"][0]["position"]
        dx, dy = point[0] - top["x"], point[1] - top["y"]
        c, s = math.cos(-top["rotation"]), math.sin(-top["rotation"])
        u, v = dx * c - dy * s, dx * s + dy * c
        check(abs(u) <= S.AIM_SPAN * S.CARD_W + 1e-9 and abs(v) <= S.AIM_SPAN * S.CARD_H + 1e-9 and abs(point[2] - top["z"]) < 1e-9,
              f"seed {seed}: the aim point is not on the top card")
        eye, _ = S.camera_pose(scene["camera"], S.aim_time(top, scene["duration"]), scene["duration"])
        view = S._unit(S._sub(eye, point))
        mirrored = (-view[0], -view[1], view[2])
        towards = S._unit(S._sub(lamp, point))
        check(S._dot(mirrored, towards) > 1 - 1e-9, f"seed {seed}: the aimed lamp is not where the camera sees its reflection")
        check(math.hypot(lamp[0] - point[0], lamp[1] - point[1]) <= S.MAX_AIM_REACH + 1e-9, f"seed {seed}: the aimed lamp is too far off")
    share = aimed / total
    check(abs(share - S.GLARE_SHARE) < 0.05, f"{share:.2f} of the sequences have a lamp aimed at the pile, not {S.GLARE_SHARE}")
    check(seen >= 0.95 * aimed, f"the phone hides {aimed - seen} of {aimed} aimed lamps")

    camera = (0.0, 0.0, 0.3)
    axes = S.camera_axes(camera, (0.0, 0.0, 0.0), 0.0)
    check(S.phone_blocks((0.0, 0.0, 0.0), (0.0, 0.0, 1.5), camera, axes), "the phone does not block a lamp straight behind it")
    check(not S.phone_blocks((0.0, 0.0, 0.0), (1.2, 0.0, 1.5), camera, axes), "the phone blocks a lamp far to the side")


def check_tone() -> None:
    measured = (((0.05, 0.05, 0.05), (33.9, 33.9, 33.9)), ((0.18, 0.18, 0.18), (104.9, 104.9, 104.9)),
                ((0.5, 0.5, 0.5), (181.2, 181.2, 181.2)), ((1.0, 1.0, 1.0), (238.8, 238.8, 238.8)),
                ((2.0, 2.0, 2.0), (250.4, 250.4, 250.4)), ((4.0, 4.0, 4.0), (253.1, 253.1, 253.1)),
                ((0.9, 0.6, 0.3), (234.6, 194.7, 138.2)), ((1.5, 1.6, 1.4), (242.6, 248.5, 236.1)),
                ((0.7, 0.75, 0.8), (210.9, 218.3, 225.0)), ((0.6, 0.55, 0.08), (197.9, 189.3, 56.8)))
    for linear, blender in measured:
        ours = S.tone(linear)
        check(all(abs(a - b) <= 1.4 for a, b in zip(ours, blender)), f"tone{linear} = {ours}, Blender's Khronos PBR Neutral gives {blender}")
    check(max(S.tone((100.0, 100.0, 100.0))) < 255, "the tone curve clips")
    steps = [S.ROLL_OFF_KNEE - 20 + k * (275 - S.ROLL_OFF_KNEE) / 1000 for k in range(1000)]
    rolled = [S.roll_off(v) for v in steps]
    check(all(a < b for a, b in zip(rolled, rolled[1:])), "the highlight roll-off does not rise")
    check(all(r == v for v, r in zip(steps, rolled) if v <= S.ROLL_OFF_KNEE), "the roll-off changes levels below its knee")
    check(abs((S.roll_off(S.ROLL_OFF_KNEE + 0.01) - S.ROLL_OFF_KNEE) / 0.01 - 1) < 0.01, "the roll-off bends at its knee")
    check(max(S.display((1000.0, 900.0, 800.0))) <= S.ROLL_OFF_CEILING, "glare goes above the roll-off's ceiling")
    check(abs(S.roll_off(255.0) - S.ROLL_OFF_CEILING) < 1e-9, "the roll-off does not reach its ceiling")
    levels = [S.paper_level(k / 100) for k in range(101)]
    check(all(a <= b for a, b in zip(levels, levels[1:])), "paper levels do not rise with the quantile")
    check(abs(S.paper_level(0.5) - 229) < 1e-9, "the median paper level is not the real one")
    check(S.PAPER_LEVELS[0] == (0.0, 133.0) and S.PAPER_LEVELS[-1] == (1.0, 244.0), "the paper levels lost the real extremes")


def check_glare_rule() -> None:
    clear = [((i + 0.5) / 12, (j + 0.5) / 18, 0.9) for i in range(12) for j in range(18)]
    check(S.glare_verdict("bells_9", clear)[0] is None, "a card without glare is not a positive")

    def spot(centre, radius, contrast):
        return [(u, v, contrast if math.hypot((u - centre[0]) * S.CARD_W, (v - centre[1]) * S.CARD_H) < radius else c)
                for u, v, c in clear]

    washed_pips = spot((0.5, 0.5), 0.3 * S.CARD_W, 0.05)
    check(S.glare_verdict("bells_9", washed_pips)[0] == "negative", "washed pips of a 9 are not a negative")
    check(S.glare_verdict("hearts_10", washed_pips)[0] == "negative", "washed pips of a French 10 are not a negative")
    check(S.glare_verdict("bells_king", washed_pips)[0] in ("difficult", None), "a small spot on a king is a negative")
    one_point = [(u, v, 0.05 if k == 100 else c) for k, (u, v, c) in enumerate(clear)]
    check(S.glare_verdict("acorns_7", one_point)[0] == "difficult", "one washed point on the pips is not difficult")
    check(S.glare_verdict("acorns_7", spot((0.5, 0.5), 0.3 * S.CARD_W, 0.25))[0] == "difficult", "faint pips are not difficult")
    faint_point = [(u, v, 0.3 if k == 100 else c) for k, (u, v, c) in enumerate(clear)]
    check(S.glare_verdict("bells_9", faint_point)[0] == "difficult", "one faint point on the pips is not difficult")
    check(S.glare_verdict("bells_king", faint_point)[0] is None, "one faint point on a picture is not a positive")
    check(S.glare_verdict("roses_queen", spot((0.5, 0.5), 0.6 * S.CARD_W, 0.05))[0] == "negative", "a washed picture is not a negative")
    corners = [(u, v, 0.05 if S.corner_of(u, v) else c) for u, v, c in clear]
    check(S.glare_verdict("spades_ace", corners)[0] == "negative", "a card with every corner washed is not a negative")
    check(abs(S.glare_contrast((0.8, 0.8, 0.8), (0.08, 0.08, 0.08)) - 1) < 1e-9, "contrast without glare is not 1")
    check(S.glare_contrast((20.8, 20.8, 20.8), (20.08, 20.08, 20.08)) < 0.05, "strong glare leaves contrast")
    for noisy in (((0.1, 0.1, 0.1), (0.3, 0.3, 0.3)), ((-0.2, 0.5, 0.4), (0.1, -0.1, 0.0)), ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))):
        left = S.glare_contrast(*noisy)
        check(0.0 <= left <= 1.0, f"a noisy render gives a contrast of {left}")
        paper, mirrored = S.split_glare(*noisy)
        check(min(paper + mirrored) >= 0.0, "a noisy render gives negative light")
    warm_paper, warm_mirror = (0.95, 0.78, 0.55), (0.6, 0.52, 0.4)
    glossy_paper = S._add(warm_paper, warm_mirror)
    glossy_ink = S._add(S._scale(warm_paper, S.INK_RATIO), warm_mirror)
    plain = min(S.display(warm_paper)) - min(S.display(S._scale(warm_paper, S.INK_RATIO)))
    left = (min(S.display(glossy_paper)) - min(S.display(glossy_ink))) / plain
    check(abs(S.glare_contrast(glossy_paper, glossy_ink) - left) < 1e-9, "the contrast is not the darkest channel's")


def check_motion(card: dict, seed: int) -> None:
    release = card["start"] + S.RELEASE * S.LAY_SECONDS
    contact = release + S.flight_time(card)
    rest = contact + S.SLIDE_SECONDS
    check(S.finger_release(card, release - 0.03) == (0.0, 0.0), "the grip opens during approach")
    thumb, fingers = S.finger_release(card, release + 0.025)
    check(0 < fingers < thumb < 1, "the thumb should lift before the index finger straightens")
    check(S.finger_release(card, rest) == (1.0, 1.0), "the hand stays closed after the slide")
    hand = {"curl": 0.95}
    hold = S.joint_angles(hand, card, release)
    before = S.joint_angles(hand, card, release - 0.12)
    after = S.joint_angles(hand, card, release + 0.22)
    for digit, count in (("thumb", 3), ("index", 4), ("middle", 4), ("ring", 4), ("little", 4)):
        check(len(hold[digit]) == count, f"{digit} has the wrong number of joints")
        check(all(a != b for a, b in zip(hold[digit], after[digit])), f"{digit} has a fixed joint")
        if digit in ("thumb", "index"):
            check(hold[digit] == before[digit], f"{digit} opens during approach")
    check(hold["wrist"] != before["wrist"] != after["wrist"], "the wrist is rigid")
    opening = S.joint_angles(hand, card, release + 0.016)
    check(opening["middle"] != hold["middle"] and opening["ring"] == hold["ring"]
          and opening["little"] == hold["little"], "outer fingers should open in order")
    # Undo the tilt and yaw, checking the grip in the plane of the card.
    initial = None
    for i in range(11):
        t = release - card["approach"] * (1 - i / 10)
        centre, (pitch, _, yaw) = S.laid_card_pose(card, t)
        grip, heading, tilt = S.hand_pose(card, t)
        delta = S._sub(grip, centre)
        along = delta[0] * math.cos(heading) + delta[1] * math.sin(heading)
        check(abs(tilt - pitch) < 1e-9 and abs(delta[2] + along * math.tan(pitch)) < 1e-9,
              f"seed {seed}: the grip is off the face")
        radius = along / math.cos(pitch)
        point = (radius * math.cos(heading - yaw), radius * math.sin(heading - yaw))
        edge = max(abs(point[0]) / S.CARD_W, abs(point[1]) / S.CARD_H)
        check(abs(edge - 0.5) < 1e-9, f"seed {seed}: the grip is off the rim")
        if initial is None:
            initial = point
        check(math.dist(initial, point) < 1e-9, f"seed {seed}: the grip slides along the edge")

    def position(t):
        return S.laid_card_pose(card, t)[0]

    for event in (release, contact, rest):
        check(math.dist(position(event - 1e-6), position(event + 1e-6)) < 5e-6,
              f"seed {seed}: a jump in the card path")
    mid = position((release + contact) / 2)
    check(abs(mid[2] - card["z"] - 0.75 * card["drop_height"]) < 1e-9,
          f"seed {seed}: card does not accelerate downwards")
    check(abs(math.dist(position(release)[:2], position(contact)[:2]) - card["speed"] * S.flight_time(card)) < 1e-9,
          f"seed {seed}: card loses horizontal speed before landing")
    check(not S.laid_card_resting(card, rest - 1e-6) and S.laid_card_resting(card, rest),
          f"seed {seed}: top card changes before the slide ends")
    top = S.top_rest([], [card])
    check(math.dist(position(rest)[:2], (top["x"], top["y"])) < 1e-9
          and math.dist(position(rest), position(rest + 1)) < 1e-9,
          f"seed {seed}: the final position differs from the glare target")


def check_framing() -> None:
    seen = set()
    for seed in range(180):
        mode = (S.FRAMINGS + ["random"])[seed % 4]
        params = S.Params(seed=seed, played=seed % 33, laid=seed % 3, framing=mode,
                          camera=S.CAMERA_PATHS[seed % 3], hand=seed % 5 != 0)
        d = S.resolve(params)
        table, view = d["table"], d["camera"]
        framing = d["room"]["framing"]
        if mode == "random":
            seen.add(framing)
            replay = S.resolve(S.Params(**{**d["params"], "framing": framing}))
            for field in ("table", "room", "camera"):
                check(d[field] == replay[field], f"seed {seed}: replay changed the {field}")
        else:
            check(framing == mode, f"seed {seed}: framing changed")
        check(0 < table["bevel"] < table["thickness"] / 2 < table["height"],
              f"seed {seed}: invalid table profile")
        inward = (math.cos(table["angle"]), math.sin(table["angle"]), 0.0)
        along = (-inward[1], inward[0], 0.0)
        radius = math.hypot(S.CARD_W, S.CARD_H) / 2
        for card in d["pile"] + d["laid"]:
            dx, dy = card.get("slide", (0, 0))
            centre = (card["x"] + dx, card["y"] + dy, 0.0)
            x = S._dot(inward, centre) + table["inset"]
            y = S._dot(along, centre) - table["along"]
            check(radius <= x <= table["width"] - radius and abs(y) + radius <= table["length"] / 2,
                  f"seed {seed}: card overhangs the table")

        if framing in ("edge", "room"):
            eye, target = S.camera_pose(view, d["duration"] / 2, d["duration"])
            right, up, back = S.camera_axes(eye, target, view["roll"], view["azimuth"])
            tangent = math.tan(view["fov"] / 2)
            # A corner ray looks past the table, but the optical axis still hits it.
            hits = []
            for x, y in [(0, 0), (-1, 1), (1, 1), (1, -1), (-1, -1)]:
                ray = S._sub(S._add(S._scale(right, x * tangent), S._scale(up, y * tangent)), back)
                hits.append(ray[2] < 0 and S._dot(inward, S._add(eye, S._scale(ray, -eye[2] / ray[2]))) > -table["inset"])
            check(hits[0] and not all(hits), f"seed {seed}: missing edge in {framing} view")
    check(seen == {"centre", "edge"}, "random views should cover the centre and edge")


def lowest_point(take: dict, t: float) -> float:
    (_, _, z), pitch, _ = S.taken_pose(take, t)
    return z - take["ahead"] * math.sin(pitch)


def check_taken_cards() -> None:
    counts = set()
    for seed in range(200):
        played = 1 + seed % 30
        params = S.Params(deck=("french", "german")[seed % 2], played=played, laid=0, taken=min(played, 1 + seed % 4), seed=seed)
        scene = S.resolve(params)
        take, top, end = scene["take"], scene["pile"][-1], scene["duration"]
        counts.add(take["count"])
        check(1 <= take["count"] <= params.taken, f"seed {seed}: {take['count']} cards taken of {params.taken} asked for")
        check(S.taken_pose(take, take["start"]) == (take["centre"], 0.0, 0.0) and S.take_phase(take, take["start"]) == "resting",
              f"seed {seed}: the cards move before the hand is there")
        check(take["centre"][:2] == (top["x"], top["y"]), f"seed {seed}: the stack does not turn about its top card")
        check(S.take_phase(take, take["grasp"] - 0.05) == "loosening" and S.take_phase(take, take["grasp"]) == "held",
              f"seed {seed}: the cards are not in the hand once it has closed")
        steps = [i / 240 for i in range(int(end * 240) + 1)]
        check(all(lowest_point(take, t) >= take["centre"][2] - 1e-9 for t in steps), f"seed {seed}: the stack goes through the pile")
        for step, limit, name in ((S.taken_pose, 0.012, "stack"), (S.taking_hand_pose, 0.016, "hand")):
            places = [step(take, t)[0] for t in steps]
            check(all(math.dist(a, b) < limit for a, b in zip(places, places[1:])), f"seed {seed}: the {name} jumps")
        grip, _, _ = S.taking_hand_pose(take, take["grasp"])
        check(grip[2] - take["centre"][2] >= S.FINGER_ROOM - 1e-9, f"seed {seed}: no room for the finger under the cards")
        for t in (take["grasp"], take["grasp"] + 0.3, S.gone_time(take)):
            grip, heading, pitch = S.taking_hand_pose(take, t)
            centre, tilt, _ = S.taken_pose(take, t)
            check(abs(math.dist(grip, centre) - take["reach"]) < 1e-9 and pitch == tilt, f"seed {seed}: the hand lets go of the stack")
        gone, _, _ = S.taken_pose(take, S.gone_time(take))
        check(S.gone_time(take) < end and math.dist(gone[:2], take["centre"][:2]) >= S.LEAVE_METRES, f"seed {seed}: the cards stay")
        start, close = (S.taking_joint_angles(scene["hand"], take, t)["index"] for t in (take["start"], take["grasp"]))
        check(start != close and not any(map(any, close)), f"seed {seed}: the hand does not close around the cards")
        without = S.resolve(S.Params(**{**scene["params"], "taken": 0}))
        check(all(scene[k] == without[k] for k in ("pile", "finish")), f"seed {seed}: taking cards changes the pile")
    check(counts == {1, 2, 3, 4}, f"stacks of {sorted(counts)} cards are taken")


def check_held_fan() -> None:
    held = packets = 0
    for seed in range(300):
        params = S.Params(deck=("french", "german")[seed % 2], played=seed % 35, laid=1, seed=seed)
        scene = S.resolve(params)
        without = S.resolve(S.Params(**{**scene["params"], "held_fan": False}))
        check(without["fan"] is None and all(scene[k] == without[k] for k in scene if k not in ("fan", "params")),
              f"seed {seed}: the held fan changes the rest of the scene")
        fan = scene["fan"]
        if fan is None:
            continue
        held += 1
        packet = fan["style"] == "packet"
        packets += packet
        turned = [card["turn"] for card in fan["cards"]]
        if packet:
            check(max(turned) - min(turned) <= S.FAN_CARDS[1] * S.PACKET_SPREAD[1] + 0.06, f"seed {seed}: a packet as wide as a fan")
            eye, target = S.camera_pose(scene["camera"], scene["duration"] / 2, scene["duration"])
            right, up, back = S.camera_axes(eye, target, scene["camera"]["roll"], scene["camera"]["azimuth"])
            into = (S.CARD_W if fan["sideways"] else S.CARD_H) / 2 - fan["grip_depth"]
            card = (fan["x"] + into * math.cos(fan["heading"]), fan["y"] + into * math.sin(fan["heading"]), fan["z"])
            ray = S._sub(card, eye)
            reach = -S._dot(ray, back) * math.tan(scene["camera"]["fov"] / 2)
            offset = max(abs(S._dot(ray, right)), abs(S._dot(ray, up))) / reach
            check(within(offset, S.PACKET_IN_VIEW), f"seed {seed}: a packet held at {offset:.2f} of the picture")
        on_table = {card["label"] for card in scene["pile"] + scene["laid"]}
        in_hand = [card["label"] for card in fan["cards"]]
        check(1 <= len(in_hand) == len(set(in_hand)) and not on_table & set(in_hand),
              f"seed {seed}: a card is held and lies on the table, or is held twice")
        check(all(label.split("_")[0] in S.DECKS[params.deck] for label in in_hand),
              f"seed {seed}: a held card of the other deck")
        poses = [S.fan_pose(fan, i / 60) for i in range(61)]
        check(all(0 < z <= S.FAN_HIGHEST_OF_CAMERA_DISTANCE * scene["camera"]["distance"] for (_, _, z), _ in poses),
              f"seed {seed}: the fan is in the table or in front of the phone")
        check(all(math.dist(a, b) < 0.002 and abs(turn - other) < 0.01
                  for (a, turn), (b, other) in zip(poses, poses[1:])), f"seed {seed}: the fan jumps")
    check(abs(held / 300 - S.HELD_SHARE) < 0.1, f"{held} of 300 scenes show held cards")
    check(abs(packets / held - S.PACKET_SHARE) < 0.1, f"{packets} of {held} held cards are a packet")


def main() -> int:
    left, right = [S.camera_axes((x, 0, 0.3), (0, 0, 0), 0.6, 0.4) for x in (-0.0001, 0.0001)]
    check(all(S._dot(a, b) > 0.999 for a, b in zip(left, right)), "the camera rolls across the vertical")

    for seed in range(40):
        for deck in S.DECKS:
            params = S.Params(deck=deck, played=seed % 30, laid=1 + seed % 3, seed=seed,
                              camera=S.CAMERA_PATHS[seed % 3], hand=seed % 5 != 0)
            a, b = S.resolve(params), S.resolve(params)
            check(json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), f"seed {seed}: the same seed gave two scenes")

            labels = [c["label"] for c in a["pile"]] + [c["label"] for c in a["laid"]]
            check(len(labels) == len(set(labels)), f"seed {seed}: a card lies twice")
            check(all(l.split("_")[0] in S.DECKS[deck] for l in labels), f"seed {seed}: a card of the other deck")
            check(all(0 <= S.class_id(l) < 72 for l in labels), f"seed {seed}: a class id out of range")

            camera = a["camera"]
            check(0 <= math.degrees(camera["tilt"]) <= 60, f"seed {seed}: tilt out of 0-60°")
            check(45 <= math.degrees(camera["fov"]) <= 55, f"seed {seed}: field of view out of 45-55°")
            check(1.8 * S.CARD_H <= camera["distance"] <= 4.2 * S.CARD_H, f"seed {seed}: distance out of range")

            end = a["duration"]
            for j, card in enumerate(a["laid"]):
                (x, y, z), (pitch, _, yaw) = S.laid_card_pose(card, end)
                check(abs(z - S.CARD_T * (params.played + j + 0.5)) < 1e-9, f"seed {seed}: laid card at the wrong height")
                check(abs(pitch) < 1e-9, f"seed {seed}: laid card not flat at the end")
                check(S.laid_card_resting(card, end), f"seed {seed}: laid card still moving at the end")
                (sx, sy, sz), _ = S.laid_card_pose(card, card["start"])
                check(math.hypot(sx, sy) > 0.25 and sz > 0.1, f"seed {seed}: laid card does not start off the pile")

                check_motion(card, seed)
                check(S.hand_pose(card, card["start"] + S.LAY_SECONDS + 0.01) is None,
                      f"seed {seed}: the hand is still there after its card")

            # The camera shakes by millimetres, not by centimetres.
            p0, _ = S.camera_pose(camera, 0.0, end)
            for k in range(1, 20):
                p1, _ = S.camera_pose(camera, k / 30, end)
                step = math.dist(p0, p1)
                limit = 0.02 if camera["path"] != "sweep" else 0.02 + camera["distance"] * abs(camera["sweep"]) / 30
                check(step < limit, f"seed {seed}: the camera jumps {step * 1000:.1f} mm in a frame")
                p0 = p1

    for bad in (S.Params(deck="spanish"), S.Params(played=36, laid=1), S.Params(table="marble"), S.Params(light="neon"),
                S.Params(framing="unknown"), S.Params(played=5, laid=1, taken=1), S.Params(played=2, laid=0, taken=3),
                S.Params(played=5, laid=0, taken=1, hand=False)):
        try:
            bad.validated()
            failures.append(f"{bad} was accepted")
        except ValueError:
            pass
    for table in S.TABLES:
        for light in S.LIGHTS:
            S.Params(table=table, light=light).validated()

    check_framing()
    check_held_fan()
    check_taken_cards()
    check_light_and_material()
    check_aimed_glare()
    check_tone()
    check_glare_rule()

    for failure in failures[:20]:
        print(f"FAIL: {failure}")
    if failures:
        print(f"{len(failures)} failure(s)")
        return 1
    print("OK: scenes of the 3D counting sequences hold")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
