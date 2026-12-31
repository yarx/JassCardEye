"""Renders counting sequences in Blender: a hand lays cards onto a pile, or takes some away, and a phone films it.

Runs inside Blender, without a window:

    blender --background --factory-startup --python src/tools/render3d/render_table.py -- job.json

`job.json` lists the sequences to render - their parameters (see `Params` in scene.py), which frames,
and where the output goes - and how to render them. `make_dataset.py` and the Dataset Tool's
*Simulate table* write it; the format is in src/tools/render3d/README.md.

A frame's label starts from the scene's geometry: the four corners of the top card resting on the pile,
how much of it the camera sees (rays from the camera to points on the card), and how far it smears in the
image while the shutter is open. From those, the same rules as the 2D generator decide whether the frame
is a positive, a negative, or in the ambiguous band the 2D generator never draws - here it is kept out of
a dataset instead (see "Only a completely visible card is labelled" in
context/architecture/data-pipeline.md). A frame that would be a positive is then checked for glare on two
small renders of the top card printed as plain paper and as ink, and the glare rule in scene.py may turn
it into a negative or the ambiguous band; that part of the label is measured on renders, so it can differ
between renderers near a limit.

Blender's own Python, with the numpy it ships, and the standard library only.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import time
from pathlib import Path

import bmesh
import bpy
import numpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene as S  # noqa: E402
from hand import CRADLE, build_hand, pose_hand  # noqa: E402
from interior import build_interior  # noqa: E402
from materials import principled  # noqa: E402

# The rules of the 2D generator (DatasetOptions and SceneRandomizer), applied to what the scene holds.
MARGIN_PIXELS = 3.0            # a positive lies this far clear of the border
MAX_VISIBLE_FOR_NEGATIVE = 0.85  # a top card at most this much in frame is a negative
POSITIVE_VISIBILITY = 0.95     # at most 5 % of it covered, like a card passing at the border
NEGATIVE_VISIBILITY = 0.70     # at least 30 % covered, like a card passing over the pile
SLIGHT_TRAVEL = 0.09           # smear during the shutter, in card heights: up to this is a positive
NEGATIVE_TRAVEL = 0.25         # from this on it is not reliably readable
SHUTTER = 0.5                  # of a frame: 1/60 s at 30 frames per second
SAMPLES_X, SAMPLES_Y = 12, 18  # points on the card that the visibility is measured on
GLARE_SCALE = 50
GLARE_SAMPLES = {"eevee": 4, "cycles": 16}
METER_PATCH = 0.02
JPEG_QUALITY = 90


# --- Building the scene ----------------------------------------------------------------------------

def reset() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def rounded_rectangle(width: float, height: float, radius: float, segments: int = 6) -> list[tuple[float, float]]:
    points = []
    corners = [(width / 2 - radius, height / 2 - radius, 0), (-width / 2 + radius, height / 2 - radius, 90),
               (-width / 2 + radius, -height / 2 + radius, 180), (width / 2 - radius, -height / 2 + radius, 270)]
    for cx, cy, start in corners:
        for i in range(segments + 1):
            a = math.radians(start + 90 * i / segments)
            points.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return points


def card_mesh(name: str) -> bpy.types.Mesh:
    """A card as a thin slab with rounded corners: face (material 0) on top, back (1) below, edge (2)."""
    bm = bmesh.new()
    outline = rounded_rectangle(S.CARD_W, S.CARD_H, S.CORNER_RADIUS)
    top = [bm.verts.new((x, y, S.CARD_T / 2)) for x, y in outline]
    bottom = [bm.verts.new((x, y, -S.CARD_T / 2)) for x, y in outline]
    face = bm.faces.new(top)
    face.material_index = 0
    back = bm.faces.new(list(reversed(bottom)))
    back.material_index = 1
    n = len(outline)
    for i in range(n):
        side = bm.faces.new([bottom[i], bottom[(i + 1) % n], top[(i + 1) % n], top[i]])
        side.material_index = 2
    uv = bm.loops.layers.uv.new()
    for f in bm.faces:
        for loop in f.loops:
            x, y, _ = loop.vert.co
            loop[uv].uv = (x / S.CARD_W + 0.5, y / S.CARD_H + 0.5)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def face_material(label: str, cards_root: Path, deck: str, finish: dict) -> bpy.types.Material:
    suit, rank = label.split("_", 1)
    material, bsdf = principled(f"face_{label}", roughness=finish["roughness"])
    bsdf.inputs["Coat Weight"].default_value = finish["coat"]
    bsdf.inputs["Coat Roughness"].default_value = finish["coat_roughness"]
    bsdf.inputs["Coat IOR"].default_value = 1.5
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = bpy.data.images.load(str(cards_root / deck / suit / f"{rank}.jpg"), check_existing=True)
    texture.interpolation = "Cubic"
    plain = material.node_tree.nodes.new("ShaderNodeMix")
    plain.name = "plain"
    plain.data_type = "RGBA"
    plain.inputs["Factor"].default_value = 0.0
    plain.inputs[7].default_value = (*S.PAPER_RGB[deck], 1)
    material.node_tree.links.new(texture.outputs["Color"], plain.inputs[6])
    material.node_tree.links.new(plain.outputs[2], bsdf.inputs["Base Color"])
    return material


def back_material() -> bpy.types.Material:
    # A Jass card's back: a small two-colour pattern. Only seen when a card is in the air.
    material, bsdf = principled("back", roughness=0.35)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    checker = nodes.new("ShaderNodeTexChecker")
    checker.inputs["Scale"].default_value = 60
    checker.inputs["Color1"].default_value = (0.35, 0.03, 0.04, 1)
    checker.inputs["Color2"].default_value = (0.75, 0.68, 0.6, 1)
    links.new(checker.outputs["Color"], bsdf.inputs["Base Color"])
    return material


def hsv(color) -> tuple[float, float, float]:
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(*color)
    return (r ** 2.2, g ** 2.2, b ** 2.2)          # sRGB to linear, near enough for cloth


def table_material(table: dict) -> bpy.types.Material:
    material, bsdf = principled("table", hsv(table["color"]), roughness=table["roughness"])
    bsdf.inputs["Coat Weight"].default_value = table["coat"]
    bsdf.inputs["Coat Roughness"].default_value = table["coat_roughness"]
    nodes, links = material.node_tree.nodes, material.node_tree.links
    coords = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (table["scale"],) * 3
    mapping.inputs["Rotation"].default_value = (0, 0, table["rotation"])
    links.new(coords.outputs["Object"], mapping.inputs["Vector"])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (*hsv(table["color"]), 1)
    mix.inputs[7].default_value = (*hsv(table["second"]), 1)
    kind = table["kind"]
    if kind == "checker":
        pattern = nodes.new("ShaderNodeTexChecker")
        links.new(mapping.outputs["Vector"], pattern.inputs["Vector"])
        pattern.inputs["Scale"].default_value = 0.4
        links.new(pattern.outputs["Fac"], mix.inputs["Factor"])
    elif kind == "tartan":
        across = nodes.new("ShaderNodeTexWave")
        along = nodes.new("ShaderNodeTexWave")
        along.bands_direction = "Y"
        for wave in (across, along):
            wave.inputs["Scale"].default_value = 0.6
            links.new(mapping.outputs["Vector"], wave.inputs["Vector"])
        maximum = nodes.new("ShaderNodeMath")
        maximum.operation = "MAXIMUM"
        links.new(across.outputs["Fac"], maximum.inputs[0])
        links.new(along.outputs["Fac"], maximum.inputs[1])
        links.new(maximum.outputs[0], mix.inputs["Factor"])
    elif kind == "wood":
        # Growth rings follow the broad contours of the board. The much narrower
        # vessels break up both the colour and the reflection of the varnish.
        stretch = nodes.new("ShaderNodeVectorMath")
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = (1.0, 0.17, 1.0)
        links.new(mapping.outputs["Vector"], stretch.inputs[0])

        def noise(scale, detail, elongation):
            vector = nodes.new("ShaderNodeVectorMath")
            vector.operation = "MULTIPLY"
            vector.inputs[1].default_value = (1, elongation, 1)
            links.new(stretch.outputs[0], vector.inputs[0])
            texture = nodes.new("ShaderNodeTexNoise")
            texture.inputs["Scale"].default_value = scale
            texture.inputs["Detail"].default_value = detail
            links.new(vector.outputs[0], texture.inputs["Vector"])
            return texture.outputs["Fac"]

        def multiply_add(value, gain, offset):
            node = nodes.new("ShaderNodeMath")
            node.operation = "MULTIPLY_ADD"
            links.new(value, node.inputs[0])
            node.inputs[1].default_value = gain
            if isinstance(offset, float):
                node.inputs[2].default_value = offset
            else:
                links.new(offset, node.inputs[2])
            return node.outputs[0]

        # The fibres flow around an elliptical knot. Displace the coordinates
        # across the grain, with a stronger deflection near the dark core.
        relative = nodes.new("ShaderNodeVectorMath")
        relative.operation = "SUBTRACT"
        links.new(coords.outputs["Object"], relative.inputs[0])
        relative.inputs[1].default_value = (*table["knot"], table["thickness"] / 2)
        ellipse = nodes.new("ShaderNodeVectorMath")
        ellipse.operation = "MULTIPLY"
        links.new(relative.outputs[0], ellipse.inputs[0])
        ellipse.inputs[1].default_value = (76, 33, 1)
        radius = nodes.new("ShaderNodeVectorMath")
        radius.operation = "LENGTH"
        links.new(ellipse.outputs[0], radius.inputs[0])
        warp = nodes.new("ShaderNodeMath")
        warp.operation = "EXPONENT"
        links.new(multiply_add(radius.outputs["Value"], -1.6, 0.0), warp.inputs[0])
        bend = nodes.new("ShaderNodeVectorMath")
        bend.operation = "SCALE"
        links.new(relative.outputs[0], bend.inputs[0])
        links.new(multiply_add(warp.outputs[0], 2.8, 0.0), bend.inputs["Scale"])
        warped = nodes.new("ShaderNodeVectorMath")
        warped.operation = "ADD"
        links.new(coords.outputs["Object"], warped.inputs[0])
        links.new(bend.outputs[0], warped.inputs[1])
        links.new(warped.outputs[0], mapping.inputs["Vector"])
        contour = noise(1.3, 2, 0.8)
        grain = noise(23, 4, 0.42)
        pores = noise(88, 2, 0.85)
        rings = nodes.new("ShaderNodeMath")
        rings.operation = "SINE"
        links.new(multiply_add(contour, 95, grain), rings.inputs[0])
        tone = multiply_add(grain, 0.95, multiply_add(pores, 1.48, -1.02))
        tone = multiply_add(contour, 0.44, tone)
        tone = multiply_add(rings.outputs[0], 0.13, tone)
        tone = multiply_add(warp.outputs[0], 0.48, tone)
        links.new(tone, mix.inputs["Factor"])
        if table["seam"] is not None:
            # An irregular join in the albedo and varnish, never a second surface
            # protruding through the underside of the bottom card.
            separate = nodes.new("ShaderNodeSeparateXYZ")
            links.new(coords.outputs["Object"], separate.inputs["Vector"])
            offset = multiply_add(contour, 0.011, table["width"] / 2 - table["seam"] - 0.0055)
            distance = nodes.new("ShaderNodeMath")
            distance.operation = "ABSOLUTE"
            links.new(multiply_add(separate.outputs["X"], 1.0, offset), distance.inputs[0])
            groove = multiply_add(distance.outputs[0], -1100, multiply_add(grain, 0.9, 1.25))
            groove.node.use_clamp = True
            joint = nodes.new("ShaderNodeMix")
            joint.data_type = "RGBA"
            links.new(groove, joint.inputs["Factor"])
            links.new(mix.outputs[2], joint.inputs[6])
            joint.inputs[7].default_value = (0.014, 0.008, 0.004, 1)
            pores = multiply_add(groove, -4.0, pores)
            mix = joint
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Distance"].default_value = 0.00012
        bump.inputs["Strength"].default_value = 0.32
        links.new(pores, bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Coat Normal"])
    elif kind == "laminate":
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 60
        noise.inputs["Detail"].default_value = 4
        links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
        links.new(noise.outputs["Fac"], mix.inputs["Factor"])
    elif kind in ("felt", "speckle"):
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 40 if kind == "felt" else 9
        noise.inputs["Detail"].default_value = 8
        links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.35 if kind == "felt" else 0.58
        ramp.color_ramp.elements[1].position = 0.65 if kind == "felt" else 0.62
        links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], mix.inputs["Factor"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.15
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        mix.inputs["Factor"].default_value = 0.0
    links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    return material


def build_lights(scene: bpy.types.Scene, light: dict) -> None:
    world = bpy.data.worlds.new("world")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    cast = light["cast"]
    brightest = max(cast)
    tint = tuple(c / brightest for c in cast)
    background.inputs["Strength"].default_value = light["ambient"] * brightest
    if light["kind"] == "hdri":
        folder = Path(bpy.utils.system_resource("DATAFILES", path="studiolights/world"))
        texture = world.node_tree.nodes.new("ShaderNodeTexEnvironment")
        texture.image = bpy.data.images.load(str(folder / light["hdri"]))
        mapping = world.node_tree.nodes.new("ShaderNodeMapping")
        mapping.inputs["Rotation"].default_value = (0, 0, light["hdri_rotation"])
        coords = world.node_tree.nodes.new("ShaderNodeTexCoord")
        tinted = world.node_tree.nodes.new("ShaderNodeMix")
        tinted.data_type = "RGBA"
        tinted.blend_type = "MULTIPLY"
        tinted.inputs["Factor"].default_value = 1.0
        tinted.inputs[7].default_value = (*tint, 1)
        world.node_tree.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
        world.node_tree.links.new(mapping.outputs["Vector"], texture.inputs["Vector"])
        world.node_tree.links.new(texture.outputs["Color"], tinted.inputs[6])
        world.node_tree.links.new(tinted.outputs[2], background.inputs["Color"])
    else:
        background.inputs["Color"].default_value = (*(S.WORLD_GREY * t for t in tint), 1)
    for index, lamp in enumerate(light["lamps"]):
        if lamp["shape"] == "sphere":
            data = bpy.data.lights.new(f"lamp{index}", "POINT")
            data.shadow_soft_size = lamp["size"]
        else:
            data = bpy.data.lights.new(f"lamp{index}", "AREA")
            data.shape = "DISK" if lamp["shape"] == "disc" else "RECTANGLE"
            data.size = lamp["size"]
            data.size_y = lamp["size_y"]
        # The default shadow texel can swallow an entire 0.3 mm card edge.
        data.shadow_maximum_resolution = 0.0002
        data.shadow_filter_radius = 0.6
        data.energy = lamp["power"] * brightest
        data.color = tint
        obj = bpy.data.objects.new(data.name, data)
        obj.location = lamp["position"]
        obj.rotation_euler = (0, 0, lamp["rotation"])
        scene.collection.objects.link(obj)


def pose_matrix(position, heading_or_yaw: float, tilt: float, tilt_heading: float) -> Matrix:
    """Turn about z by `heading_or_yaw`, then tilt about the horizontal axis left of `tilt_heading`."""
    axis = Vector((-math.sin(tilt_heading), math.cos(tilt_heading), 0))
    rotation = Matrix.Rotation(tilt, 4, axis) @ Matrix.Rotation(heading_or_yaw, 4, "Z")
    return Matrix.Translation(position) @ rotation


def key(obj: bpy.types.Object, matrix: Matrix, frame: float, previous: Quaternion | None) -> Quaternion:
    location, rotation, _ = matrix.decompose()
    if previous is not None and rotation.dot(previous) < 0:
        rotation.negate()                       # no half turn between two keys that mean the same pose
    obj.location = location
    obj.rotation_quaternion = rotation
    obj.keyframe_insert("location", frame=frame)
    obj.keyframe_insert("rotation_quaternion", frame=frame)
    return rotation


def build_fan(scene: bpy.types.Scene, fan: dict, frames: int, card_object) -> bpy.types.Object:
    grip = bpy.data.objects.new("held fan", None)
    grip.rotation_mode = "QUATERNION"
    scene.collection.objects.link(grip)
    build_hand(scene, fan["hand"], CRADLE, fan["thickness"] * 1000).parent = grip
    lengthwise = Matrix.Rotation(0 if fan["sideways"] else -math.pi / 2, 4, "Z")
    half_length = (S.CARD_W if fan["sideways"] else S.CARD_H) / 2
    for card in fan["cards"]:
        obj = card_object(card["label"])
        obj.parent = grip
        slip = card["slip"]
        along = Matrix.Translation((half_length - fan["grip_depth"] + slip[0], fan["grip_side"] + slip[1], card["depth"]))
        flip = Matrix.Rotation(math.pi if card["upside_down"] else 0, 4, "Z")
        location, rotation, _ = (Matrix.Rotation(card["turn"], 4, "Z") @ along @ lengthwise @ flip).decompose()
        obj.location, obj.rotation_quaternion = location, rotation
    previous = None
    for f in range(frames):
        position, heading = S.fan_pose(fan, f / max(1, frames - 1))
        previous = key(grip, pose_matrix(position, heading, fan["tilt"], heading), f, previous)
    return grip


def build(scene_data: dict, cards_root: Path, engine: str, samples: int) -> dict:
    scene = reset()
    params = scene_data["params"]
    fps, frames = params["fps"], scene_data["frames"]
    scene.render.fps = fps
    scene.frame_start, scene.frame_end = 0, frames - 1
    scene.render.resolution_x = scene.render.resolution_y = params["size"]
    scene.render.resolution_percentage = 100
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = SHUTTER
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_depth = "32"
    configure_engine(scene, engine, samples)

    # Table and lights.
    build_interior(scene, scene_data["table"], scene_data["room"], table_material(scene_data["table"]))
    build_lights(scene, scene_data["light"])
    scene.view_settings.view_transform = S.VIEW_TRANSFORM
    scene.view_settings.look = "None"

    back, edge = back_material(), principled("edge", (0.34, 0.31, 0.27), 0.6)[0]
    deck = params["deck"]

    def card_object(label: str) -> bpy.types.Object:
        mesh = card_mesh(f"card_{label}")
        for m in (face_material(label, cards_root, deck, scene_data["finish"]), back, edge):
            mesh.materials.append(m)
        obj = bpy.data.objects.new(label, mesh)
        scene.collection.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        return obj

    pile = []
    for i, card in enumerate(scene_data["pile"]):
        obj = card_object(card["label"])
        obj.matrix_world = pose_matrix((card["x"], card["y"], S.CARD_T * (i + 0.5)), card["rotation"], 0, 0)
        pile.append(obj)
    laid = [card_object(card["label"]) for card in scene_data["laid"]]
    take = scene_data["take"]
    taken = pile[-take["count"]:] if take else []
    at_rest = [obj.matrix_world.copy() for obj in taken]

    hand = None
    if scene_data["hand"] is not None and (laid or take):
        hand = build_hand(scene, scene_data["hand"])
    fan = build_fan(scene, scene_data["fan"], frames, card_object) if scene_data["fan"] is not None else None

    camera_data = bpy.data.cameras.new("phone")
    camera_data.angle = scene_data["camera"]["fov"]
    camera_data.clip_start = 0.005
    camera_data.dof.use_dof = True
    camera_data.dof.focus_distance = scene_data["camera"]["distance"]
    camera_data.dof.aperture_fstop = scene_data["camera"]["aperture"]
    camera = bpy.data.objects.new("phone", camera_data)
    camera.rotation_mode = "QUATERNION"
    scene.collection.objects.link(camera)
    scene.camera = camera

    # The phone itself: not in its own picture, but in the lamp's way, so its shadow falls on the table.
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    body = bpy.context.active_object
    body.scale = S.PHONE_SIZE
    body.data.materials.append(principled("phone", (0.02, 0.02, 0.02), 0.3)[0])
    body.visible_camera = False
    body.parent = camera
    body.location = S.PHONE_OFFSET                       # the lens sits near the top of the phone

    # A release can fall between two camera frames. Sample both the playing
    # hand and the card through separation, including for shutter-time rays.
    previous: dict[str, Quaternion | None] = {}
    samples_at = set(range(frames))
    for card in scene_data["laid"]:
        release = card["start"] + S.RELEASE * S.LAY_SECONDS
        samples_at.update(round((release + dt) * fps, 5) for dt in (0, 0.008, 0.018, 0.030, 0.045, 0.065))
    if take:
        samples_at.update(round((take["grasp"] - dt) * fps, 5) for dt in (0, 0.012, 0.026, 0.043, 0.064, 0.080))
    for f in sorted(samples_at):
        t = f / fps
        position, target = S.camera_pose(scene_data["camera"], t, scene_data["duration"])
        view = scene_data["camera"]
        axes = S.camera_axes(position, target, view["roll"], view["azimuth"])
        look = Matrix(axes).transposed().to_4x4()
        previous["phone"] = key(camera, Matrix.Translation(position) @ look, f, previous.get("phone"))

        for card, obj in zip(scene_data["laid"], laid):
            (x, y, z), (pitch, _, yaw) = S.laid_card_pose(card, t)
            heading = S.grip_heading(card, yaw)
            previous[obj.name] = key(obj, pose_matrix((x, y, z), yaw, pitch, heading), f, previous.get(obj.name))

        for obj, rest in zip(taken, at_rest):
            centre, pitch, turn = S.taken_pose(take, t)
            moved = pose_matrix(centre, turn, pitch, take["heading"] + turn) @ Matrix.Translation(take["centre"]).inverted()
            previous[obj.name] = key(obj, moved @ rest, f, previous.get(obj.name))

        if hand is not None:
            (grip, heading, pitch), angles = S.playing_hand(scene_data, t)
            matrix = pose_matrix(grip, heading, pitch, heading) @ pose_hand(hand, scene_data["hand"], angles, f)
            previous["hand"] = key(hand, matrix, f, previous.get("hand"))

    for obj in [camera, *laid, *taken, *([hand] if hand else []), *([fan] if fan else [])]:
        if obj.animation_data and obj.animation_data.action:
            for curve in fcurves(obj.animation_data):
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
    metered = meter_paper(scene, scene_data, frames - 1)
    exposure = S.exposure_for(metered, scene_data["light"]["paper_level"])
    scene.view_settings.exposure = exposure
    return {"scene": scene, "camera": camera, "pile": pile, "laid": laid, "exposure": exposure, "metered": metered}


def meter_paper(scene: bpy.types.Scene, scene_data: dict, frame: int) -> tuple[float, float, float]:
    top = S.top_rest(scene_data["pile"], scene_data["laid"])
    bpy.ops.mesh.primitive_plane_add(size=METER_PATCH, location=(top["x"], top["y"], top["z"] + S.CARD_T))
    patch = bpy.context.active_object
    material, bsdf = principled("meter", S.PAPER_RGB[scene_data["params"]["deck"]], 1.0)
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    patch.data.materials.append(material)
    lens = bpy.data.cameras.new("meter")
    lens.type = "ORTHO"
    lens.ortho_scale = METER_PATCH / 2
    meter = bpy.data.objects.new("meter", lens)
    meter.location = (top["x"], top["y"], top["z"] + 0.3)
    scene.collection.objects.link(meter)
    engine, samples_name = engine_samples(scene)
    kept = (scene.camera, scene.render.resolution_x, scene.render.resolution_y, scene.render.use_motion_blur,
            scene.render.filepath, getattr(engine, samples_name))
    scene.camera = meter
    scene.render.resolution_x = scene.render.resolution_y = 8
    scene.render.use_motion_blur = False
    setattr(engine, samples_name, GLARE_SAMPLES[engine_kind(scene)])
    scene.frame_set(frame)
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "meter.exr")
        bpy.ops.render.render(write_still=True)
        paper = numpy.maximum(linear_pixels(scene.render.filepath).reshape(-1, 3).mean(axis=0), 1e-6)
    (scene.camera, scene.render.resolution_x, scene.render.resolution_y, scene.render.use_motion_blur,
     scene.render.filepath) = kept[:5]
    setattr(engine, samples_name, kept[5])
    bpy.data.objects.remove(patch)
    bpy.data.objects.remove(meter)
    bpy.data.materials.remove(material)
    return tuple(float(c) for c in paper)


def engine_kind(scene: bpy.types.Scene) -> str:
    return "cycles" if scene.render.engine == "CYCLES" else "eevee"


def engine_samples(scene: bpy.types.Scene):
    if engine_kind(scene) == "cycles":
        return scene.cycles, "samples"
    return scene.eevee, "taa_render_samples"


def tone_image(linear: numpy.ndarray) -> numpy.ndarray:
    lowest = linear.min(axis=-1, keepdims=True)
    offset = numpy.where(lowest < 0.08, lowest - 6.25 * lowest * lowest, 0.04)
    c = linear - offset
    peak = c.max(axis=-1, keepdims=True)
    d = 1 - S.KHRONOS_START_COMPRESSION
    new_peak = 1 - d * d / (numpy.maximum(peak, S.KHRONOS_START_COMPRESSION) + d - S.KHRONOS_START_COMPRESSION)
    compressed = c * new_peak / numpy.maximum(peak, 1e-12)
    g = 1 - 1 / (S.KHRONOS_DESATURATION * (peak - new_peak) + 1)
    compressed = compressed * (1 - g) + new_peak * g
    c = numpy.where(peak >= S.KHRONOS_START_COMPRESSION, compressed, c)
    c = numpy.clip(c, 0.0, 1.0)
    encoded = numpy.where(c <= 0.0031308, 12.92 * c, 1.055 * numpy.power(c, 1 / 2.4) - 0.055)
    return 255 * encoded


def roll_off_image(levels: numpy.ndarray) -> numpy.ndarray:
    span, room = 255.0 - S.ROLL_OFF_KNEE, S.ROLL_OFF_CEILING - S.ROLL_OFF_KNEE
    left = 1 - numpy.clip((levels - S.ROLL_OFF_KNEE) / span, 0.0, 1.0)
    return numpy.where(levels <= S.ROLL_OFF_KNEE, levels, S.ROLL_OFF_KNEE + room * (1 - left ** (span / room)))


def display_image(linear: numpy.ndarray) -> numpy.ndarray:
    return roll_off_image(tone_image(linear))


def check_display_image() -> None:
    colours = [(0.0, 0.0, 0.0), (0.02, 0.05, 0.01), (0.18, 0.18, 0.18), (0.7, 0.75, 0.8), (0.9, 0.6, 0.3),
               (1.5, 1.6, 1.4), (3.0, 2.2, 1.1), (40.0, 35.0, 30.0)]
    ours = display_image(numpy.array(colours, dtype=numpy.float64))
    for colour, row in zip(colours, ours):
        expected = S.display(colour)
        if max(abs(a - b) for a, b in zip(row, expected)) > 1e-6:
            raise SystemExit(f"render3d: the image tone curve gives {row.tolist()} for {colour}, scene.py {expected}")


def write_frame(scene: bpy.types.Scene, target: Path, gain: float) -> None:
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "frame.exr")
        bpy.ops.render.render(write_still=True)
        levels = display_image(linear_pixels(scene.render.filepath) * numpy.float32(gain))
    height, width = levels.shape[:2]
    rgba = numpy.ones((height, width, 4), dtype=numpy.float32)
    rgba[..., :3] = numpy.round(levels[::-1]) / 255
    image = bpy.data.images.new("frame", width, height, alpha=False, float_buffer=False)
    image.pixels.foreach_set(rgba.ravel())
    image.filepath_raw = str(target)
    image.file_format = "JPEG"
    image.save(quality=JPEG_QUALITY)
    bpy.data.images.remove(image)


def fcurves(animation_data):
    """The F-curves of an object's action, in Blender's layered actions and in the older flat ones."""
    action = animation_data.action
    if hasattr(action, "fcurves") and len(action.fcurves):
        return list(action.fcurves)
    curves = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                curves.extend(bag.fcurves)
    return curves


def configure_engine(scene: bpy.types.Scene, engine: str, samples: int) -> None:
    if engine == "eevee":
        scene.render.engine = "BLENDER_EEVEE"
        scene.eevee.taa_render_samples = samples
        # Short-range occlusion in the gaps between cards and under the hand.
        scene.eevee.use_raytracing = True
        scene.eevee.ray_tracing_options.trace_max_roughness = 0.0
        scene.eevee.use_fast_gi = True
        scene.eevee.fast_gi_method = "AMBIENT_OCCLUSION_ONLY"
        scene.eevee.fast_gi_distance = 0.018
        scene.eevee.fast_gi_thickness_near = S.CARD_T
        return
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.samples = samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.05
    cycles.use_denoising = True
    cycles.max_bounces = 4
    preferences = bpy.context.preferences.addons["cycles"].preferences
    for device_type in ("OPTIX", "CUDA", "METAL", "HIP", "ONEAPI"):
        try:
            preferences.compute_device_type = device_type
        except TypeError:
            continue
        preferences.get_devices()
        gpus = [d for d in preferences.devices if d.type == device_type]
        if gpus:
            for d in preferences.devices:
                d.use = d.type == device_type
            cycles.device = "GPU"
            return
    cycles.device = "CPU"


def device_name(scene: bpy.types.Scene) -> str:
    if scene.render.engine != "CYCLES":
        return "EEVEE"
    if scene.cycles.device == "CPU":
        return "Cycles CPU"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    names = sorted({d.name for d in preferences.devices if d.use})
    return f"Cycles {preferences.compute_device_type} ({', '.join(names)})"


# --- Labels ----------------------------------------------------------------------------------------

def top_card(scene_data: dict, built: dict, t: float) -> bpy.types.Object | None:
    """The card lying on top of the pile at time t - a laid card counts once it has settled, a taken one no longer."""
    take = scene_data["take"]
    lying = built["pile"][:-take["count"]] if take and S.take_phase(take, t) != "resting" else built["pile"]
    top = lying[-1] if lying else None
    for card, obj in zip(scene_data["laid"], built["laid"]):
        if S.laid_card_resting(card, t):
            top = obj
    return top


def card_corners(obj: bpy.types.Object) -> list[Vector]:
    """Top left, top right, bottom right, bottom left of the card's face, as the scan has them."""
    w, h, z = S.CARD_W / 2, S.CARD_H / 2, S.CARD_T / 2
    return [obj.matrix_world @ Vector(c) for c in ((-w, h, z), (w, h, z), (w, -h, z), (-w, -h, z))]


def to_pixels(scene, camera, point: Vector) -> tuple[float, float, float]:
    v = world_to_camera_view(scene, camera, point)
    size = scene.render.resolution_x
    return v.x * size, (1 - v.y) * size, v.z


def visibility(scene, camera, obj) -> float:
    """Share of the card's face the camera sees: inside the frame and not covered by anything."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    origin = camera.matrix_world.translation
    w, h, z = S.CARD_W, S.CARD_H, S.CARD_T / 2 + 1e-5
    size = scene.render.resolution_x
    seen = 0
    for i in range(SAMPLES_X):
        for j in range(SAMPLES_Y):
            local = Vector(((i + 0.5) / SAMPLES_X * w - w / 2, (j + 0.5) / SAMPLES_Y * h - h / 2, z))
            point = obj.matrix_world @ local
            x, y, depth = to_pixels(scene, camera, point)
            if depth <= 0 or not (0 <= x < size and 0 <= y < size):
                continue
            direction = point - origin
            hit, _, _, _, hit_obj, _ = scene.ray_cast(depsgraph, origin, direction.normalized(),
                                                      distance=direction.length + 1e-4)
            if hit and hit_obj.name == obj.name:
                seen += 1
    return seen / (SAMPLES_X * SAMPLES_Y)


def linear_pixels(path: str) -> numpy.ndarray:
    image = bpy.data.images.load(path)
    width, height = image.size
    pixels = numpy.empty(width * height * 4, dtype=numpy.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[::-1, :, :3]


def bilinear(layer: numpy.ndarray, x: float, y: float) -> tuple[float, float, float]:
    height, width = layer.shape[:2]
    x, y = min(max(x - 0.5, 0.0), width - 1.001), min(max(y - 0.5, 0.0), height - 1.001)
    x0, y0 = int(x), int(y)
    fx, fy = x - x0, y - y0
    top = layer[y0, x0] * (1 - fx) + layer[y0, x0 + 1] * fx
    bottom = layer[y0 + 1, x0] * (1 - fx) + layer[y0 + 1, x0 + 1] * fx
    return tuple(float(c) for c in top * (1 - fy) + bottom * fy)


def measure_glare(scene_data: dict, built: dict, obj) -> list[tuple[float, float, float, float, float]]:
    scene, camera = built["scene"], built["camera"]
    face = obj.data.materials[0]
    plain = face.node_tree.nodes["plain"]
    gain = 2 ** built["exposure"]
    engine, samples_name = engine_samples(scene)
    kept = (scene.render.filepath, scene.render.resolution_percentage, scene.render.use_motion_blur,
            getattr(engine, samples_name))
    paper = S.PAPER_RGB[scene_data["params"]["deck"]]
    plain.inputs["Factor"].default_value = 1.0
    scene.render.resolution_percentage = GLARE_SCALE
    scene.render.use_motion_blur = False
    setattr(engine, samples_name, GLARE_SAMPLES[engine_kind(scene)])
    layers = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, albedo in (("glossy_paper", 1.0), ("glossy_ink", S.INK_RATIO)):
            plain.inputs[7].default_value = (*(albedo * c for c in paper), 1)
            scene.render.filepath = str(Path(folder) / f"{name}.exr")
            bpy.ops.render.render(write_still=True)
            layers[name] = linear_pixels(scene.render.filepath) * gain
    plain.inputs["Factor"].default_value = 0.0
    plain.inputs[7].default_value = (*paper, 1)
    scene.render.filepath, scene.render.resolution_percentage, scene.render.use_motion_blur = kept[:3]
    setattr(engine, samples_name, kept[3])

    depsgraph = bpy.context.evaluated_depsgraph_get()
    origin = camera.matrix_world.translation
    scale = GLARE_SCALE / 100
    w, h, z = S.CARD_W, S.CARD_H, S.CARD_T / 2 + 1e-5
    samples = []
    for i in range(SAMPLES_X):
        for j in range(SAMPLES_Y):
            point = obj.matrix_world @ Vector(((i + 0.5) / SAMPLES_X * w - w / 2, (j + 0.5) / SAMPLES_Y * h - h / 2, z))
            direction = point - origin
            hit, _, _, _, hit_obj, _ = scene.ray_cast(depsgraph, origin, direction.normalized(), distance=direction.length + 1e-4)
            if not hit or hit_obj.name != obj.name:
                continue
            x, y, depth = to_pixels(scene, camera, point)
            if depth <= 0:
                continue
            glossy_paper, glossy_ink = (bilinear(layers[name], x * scale, y * scale) for name in ("glossy_paper", "glossy_ink"))
            shown, mirrored = S.split_glare(glossy_paper, glossy_ink)
            u, v = (i + 0.5) / SAMPLES_X, 1 - (j + 0.5) / SAMPLES_Y
            samples.append((u, v, S.glare_contrast(glossy_paper, glossy_ink), S.luminance(mirrored), S.luminance(shown)))
    return samples


def glare_spot(samples: list[tuple[float, float, float, float, float]]) -> dict:
    if not samples:
        return {"peak": 0.0, "spot": 0.0}
    paper = float(numpy.median([shown for *_, shown in samples]))
    brightest = max(mirrored for _, _, _, mirrored, _ in samples)
    half = sum(1 for _, _, _, mirrored, _ in samples if brightest > 0 and mirrored >= brightest / 2)
    area = half * S.CARD_W * S.CARD_H / (SAMPLES_X * SAMPLES_Y)
    return {"peak": round(brightest / max(paper, 1e-6), 3), "spot": round(2 * math.sqrt(area / math.pi) / S.CARD_W, 3)}


def in_frame_share(corners: list[tuple[float, float]], size: int) -> float:
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    full = (max(xs) - min(xs)) * (max(ys) - min(ys))
    if full <= 0:
        return 0.0
    w = max(0.0, min(max(xs), size) - max(min(xs), 0))
    h = max(0.0, min(max(ys), size) - max(min(ys), 0))
    return w * h / full


def label_frame(scene_data: dict, built: dict, f: int) -> dict:
    scene, camera = built["scene"], built["camera"]
    fps, size = scene_data["params"]["fps"], scene_data["params"]["size"]
    t = f / fps

    def corners_at(obj, subframe: float):
        scene.frame_set(f + math.floor(subframe), subframe=subframe - math.floor(subframe))
        return [to_pixels(scene, camera, c)[:2] for c in card_corners(obj)]

    flying = any(not S.laid_card_resting(card, t) and card["start"] <= t for card in scene_data["laid"])
    obj = top_card(scene_data, built, t)
    take = scene_data["take"]
    phase = S.take_phase(take, t) if take else None
    record = {"frame": f, "time": round(t, 4), "flying_card": flying, "taking": phase}
    if phase == "loosening":
        scene.frame_set(f)
        record.update(kind="difficult", reason="being picked up", card=None)
        return record
    if obj is None:
        scene.frame_set(f)
        record.update(kind="negative", reason="no card on the table", card=None)
        return record

    # How far the corners travel while the shutter is open, in card heights on the picture.
    before = corners_at(obj, -SHUTTER / 2)
    seen_before = visibility(scene, camera, obj)
    after = corners_at(obj, SHUTTER / 2)
    seen_after = visibility(scene, camera, obj)
    scene.frame_set(f)
    corners = [to_pixels(scene, camera, c)[:2] for c in card_corners(obj)]
    height = max(1e-6, 0.5 * (math.dist(corners[0], corners[3]) + math.dist(corners[1], corners[2])))
    travel = max(math.dist(a, b) for a, b in zip(before, after)) / height
    # Covered at any moment the shutter is open counts: a hand smearing across the card hides it too.
    seen = min(visibility(scene, camera, obj), seen_before, seen_after)
    inside = all(MARGIN_PIXELS <= x <= size - MARGIN_PIXELS and MARGIN_PIXELS <= y <= size - MARGIN_PIXELS
                 for x, y in corners)
    share = in_frame_share(corners, size)
    motion = "still" if travel <= 0.02 else "slight" if travel <= SLIGHT_TRAVEL else \
        "moving" if travel >= NEGATIVE_TRAVEL else "blurred"

    if not inside:
        kind, reason = ("negative", "cut off by the border") if share <= MAX_VISIBLE_FOR_NEGATIVE \
            else ("difficult", "touches the border")
    elif travel >= NEGATIVE_TRAVEL:
        kind, reason = "negative", "smeared by motion"
    elif seen <= NEGATIVE_VISIBILITY:
        kind, reason = "negative", "covered"
    elif seen >= POSITIVE_VISIBILITY and travel <= SLIGHT_TRAVEL:
        kind, reason = "positive", "lies still and free"
    else:
        kind, reason = "difficult", "partly covered" if seen < POSITIVE_VISIBILITY else "blurred"

    if kind == "positive":
        samples = measure_glare(scene_data, built, obj)
        verdict, why, stats = S.glare_verdict(obj.name, [(u, v, c) for u, v, c, _, _ in samples])
        stats.update(glare_spot(samples))
        record["glare"] = stats
        if verdict is not None:
            kind, reason = verdict, why

    record.update(kind=kind, reason=reason, card=obj.name, class_id=S.class_id(obj.name),
                  corners=[[round(x, 2), round(y, 2)] for x, y in corners],
                  visibility=round(seen, 3), in_frame=round(share, 3), travel=round(travel, 3), motion=motion)
    return record


# --- Output ----------------------------------------------------------------------------------------

def detect_line(record: dict, size: int) -> str:
    xs = [min(max(c[0], 0), size) for c in record["corners"]]
    ys = [min(max(c[1], 0), size) for c in record["corners"]]
    cx, cy = (min(xs) + max(xs)) / 2 / size, (min(ys) + max(ys)) / 2 / size
    w, h = (max(xs) - min(xs)) / size, (max(ys) - min(ys)) / size
    return f"{record['class_id']} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n"


def locate_line(record: dict, size: int) -> str:
    values = " ".join(f"{min(max(v / size, 0.0), 1.0):.6f}" for c in record["corners"] for v in c)
    return f"0 {values}\n"


def render_sequence(job: dict, sequence: dict) -> dict:
    params = S.Params(**sequence["params"])
    scene_data = S.resolve(params)
    cards_root = Path(job["cards_root"])
    started = time.perf_counter()
    built = build(scene_data, cards_root, job.get("engine", "eevee"), job.get("samples", 16))
    build_seconds = time.perf_counter() - started
    scene = built["scene"]
    size = params.size
    output = Path(job["output"])
    dataset = job.get("mode") == "dataset"
    stem = sequence.get("stem", f"seed{params.seed}")
    frames = sequence.get("frames") or list(range(scene_data["frames"]))

    records, render_seconds = [], []
    for f in frames:
        record = label_frame(scene_data, built, f)
        records.append(record)
        if dataset and record["kind"] == "difficult":
            continue                          # the ambiguous band stays out of a dataset, unrendered
        name = f"{stem}_{f:03d}" if dataset else f"{f:03d}"
        target = output / "images" / f"{name}.jpg" if dataset else output / stem / f"{name}.jpg"
        target.parent.mkdir(parents=True, exist_ok=True)
        scene.frame_set(f)
        tick = time.perf_counter()
        write_frame(scene, target, 2 ** built["exposure"])
        render_seconds.append(time.perf_counter() - tick)
        record["image"] = str(target.relative_to(output))
        print(f"render3d: frame {f} of {len(frames)} {record['kind']}", flush=True)   # progress for the tool
        if dataset and record["kind"] == "positive":
            for folder, line in (("detect", detect_line(record, size)), ("locate", locate_line(record, size))):
                labels = output / folder / "labels"
                labels.mkdir(parents=True, exist_ok=True)
                (labels / f"{name}.txt").write_text(line)

    summary = {
        "stem": stem,
        "scene": scene_data,
        "frames": records,
        "device": device_name(scene),
        "engine": job.get("engine", "eevee"),
        "samples": job.get("samples", 16),
        "exposure": round(built["exposure"], 4),
        "metered_paper": [round(c, 6) for c in built["metered"]],
        "build_seconds": round(build_seconds, 3),
        "render_seconds": [round(s, 4) for s in render_seconds],
    }
    if not dataset:
        (output / stem).mkdir(parents=True, exist_ok=True)
        (output / stem / "frames.json").write_text(json.dumps(summary, indent=1))
    return summary


def main() -> int:
    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(arguments) != 1:
        print("usage: blender --background --factory-startup --python render_table.py -- job.json", file=sys.stderr)
        return 2
    check_display_image()
    job = json.loads(Path(arguments[0]).read_text())
    output = Path(job["output"])
    output.mkdir(parents=True, exist_ok=True)
    log = output / "render3d.jsonl" if job.get("mode") == "dataset" else None
    for sequence in job["sequences"]:
        summary = render_sequence(job, sequence)
        if log is not None:
            slim = {k: summary[k] for k in ("stem", "device", "engine", "samples", "build_seconds", "render_seconds")}
            slim["frames"] = [{k: r.get(k) for k in ("frame", "kind", "reason", "card", "corners", "visibility", "travel", "motion", "glare", "image", "taking")}
                              for r in summary["frames"]]
            slim["light"] = {k: summary["scene"]["light"].get(k) for k in ("kind", "aimed", "aim_seen", "temperature",
                                                                        "white_balance", "paper_level")}
            slim["light"].update(exposure=summary["exposure"], metered_paper=summary["metered_paper"])
            slim["finish"] = summary["scene"]["finish"]["kind"]
            slim["table"] = summary["scene"]["table"]["kind"]
            slim["framing"] = summary["scene"]["room"]["framing"]
            slim["taken"] = summary["scene"]["take"]["count"] if summary["scene"]["take"] else 0
            slim["held"] = summary["scene"]["fan"]["style"] if summary["scene"]["fan"] else None
            with log.open("a") as handle:
                handle.write(json.dumps(slim) + "\n")
        print(f"render3d: {summary['stem']}: {len(summary['render_seconds'])} frames on {summary['device']}, "
              f"{sum(summary['render_seconds']):.1f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
