"""An articulated pinch. All landmarks are in mm relative to the edge of the card.

In the bind pose X points into the card and Z is the face normal. Mirror the
landmarks and the rotation axes together for a right hand.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Quaternion, Vector

from hand_mesh import build_skin

WRIST = (-104, 6, 15)
PALM = (-89, -2, 14)
# Each ray starts at the base of a metacarpal, passes through the knuckle
# and the interphalangeal joints and ends at the pad. The thumb opposes
# the index, so the two distal pads meet on opposite sides of the paper.
RAYS = {
    "thumb": ((-84, 18, 8), (-42, 17, 16), (-11, 6, 12), (20, -3, 9)),
    "index": ((-85, 9, 1), (-32, -22, -10), (3, -30, -10), (12, -11, -8), (9, 10, -7.5)),
    "middle": ((-87, 0, 9), (-50, -35, 4), (-14, -44, 6.5), (-12, -22, 11.5), (-27, -13, 12)),
    "ring": ((-92, -6, 19), (-64, -44, 19), (-31, -55, 21), (-30, -33, 28), (-46, -24, 25)),
    "little": ((-96, -11, 28), (-74, -48, 35), (-50, -57, 37), (-47, -40, 45), (-60, -33, 40)),
}
CRADLE = {
    "thumb": RAYS["thumb"],
    "index": ((-85, 9, 1), (-32, -22, -10), (4, -24, -14), (24, -17, -15), (36, -9, -8.5)),
    "middle": ((-87, 0, 9), (-50, -35, 4), (-16, -48, -9), (5, -46, -15), (21, -40, -9.5)),
    "ring": ((-92, -6, 19), (-64, -44, 19), (-36, -64, 8), (-17, -67, -6), (-2, -65, -10)),
    "little": ((-96, -11, 28), (-74, -48, 35), (-54, -68, 30), (-42, -78, 18), (-32, -84, 8)),
}


def segments(digit):
    if digit == "thumb":
        return ("metacarpal", "proximal", "distal")
    return ("metacarpal", "proximal", "middle", "distal")


def build_hand(scene, hand, landmarks=RAYS, held_millimetres=0.0):
    scale = hand["size"] * 0.001
    side = 1 if hand["left"] else -1

    def local(p):
        return Vector((p[0] * scale, p[1] * scale * side, p[2] * scale))

    armature = bpy.data.armatures.new("Hand skeleton")
    rig = bpy.data.objects.new("Playing hand", armature)
    scene.collection.objects.link(rig)
    rig.rotation_mode = "QUATERNION"
    armature.display_type = "STICK"
    rig.show_in_front = True
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, head, tail, parent=None, connected=True):
        b = armature.edit_bones.new(name)
        b.head, b.tail = local(head), local(tail)
        if parent is not None:
            b.parent = parent
            b.use_connect = connected
        return b

    try:
        forearm = bone("forearm", (-394, 58, 82), WRIST)
        wrist = bone("wrist", WRIST, PALM, forearm)
        rays = {digit: list(map(Vector, points)) for digit, points in landmarks.items()}
        for digit, points in rays.items():
            parent = wrist
            for part, a, b in zip(segments(digit), points, points[1:]):
                parent = bone(f"{digit}.{part}", a, b, parent, parent != wrist)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    build_skin(scene, rig, hand, rays, local, held_millimetres / hand["size"])
    return rig


def pose_hand(rig, hand, angles, frame):
    """Key local bone rotations. The wrist bends without moving the pinch off the card."""
    side = 1 if hand["left"] else -1

    def rotate(name, degrees):
        # Rotation vectors are axial vectors, so reflecting Y negates X and Z.
        x, y, z = degrees
        rv = Vector((side * x, y, side * z))
        rotation = Quaternion(rv.normalized(), math.radians(rv.length)) if rv.length else Quaternion()
        bone = rig.pose.bones[name]
        basis = bone.bone.matrix_local.to_quaternion()
        bone.rotation_quaternion = basis.inverted() @ rotation @ basis
        bone.keyframe_insert("rotation_quaternion", frame=frame)
        return rotation

    wrist = rotate("wrist", angles["wrist"])
    for digit in RAYS:
        for part, angle in zip(segments(digit), angles[digit]):
            rotate(f"{digit}.{part}", angle)
    pivot = rig.data.bones["wrist"].head_local
    return Matrix.Translation(pivot) @ wrist.inverted().to_matrix().to_4x4() @ Matrix.Translation(-pivot)
