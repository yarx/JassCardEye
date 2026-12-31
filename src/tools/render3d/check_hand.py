"""Blender integration checks for the animated hand. Run as a background script."""
from __future__ import annotations

import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_table as renderer  # noqa: E402
import scene as S  # noqa: E402


def check_skin(skin):
    mesh = bmesh.new()
    mesh.from_mesh(skin.data)
    try:
        assert all(edge.is_manifold and edge.is_contiguous for edge in mesh.edges)
        assert len(mesh.verts) - len(mesh.edges) + len(mesh.faces) == 2
        assert mesh.calc_volume(signed=True) > 0
    finally:
        mesh.free()
    assert all(abs(sum(g.weight for g in v.groups) - 1) < 1e-5 for v in skin.data.vertices)
    used = {g.group for v in skin.data.vertices for g in v.groups}
    assert {skin.vertex_groups[i].name for i in used} == set(skin.parent.data.bones.keys())
    assert len(used) == 21


def check_pose(mesh, world, card, holding, description):
    # Work in millimetres in the card frame, with the print facing +Z.
    points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    z = np.array(world)[2]
    assert (points @ z[:3]).min() + z[3] >= 0, description + " goes through the table"
    transform = np.asarray(card.matrix_world.inverted() @ world)
    local = (points @ transform[:3, :3].T + transform[:3, 3]) * 1000
    x, y, z = local.T
    z = z[(abs(x) < 500 * S.CARD_W) & (abs(y) < 500 * S.CARD_H)]
    if holding:
        for side in (1, -1):
            gap = min(z[z * side > 0] * side) - 500 * S.CARD_T
            assert abs(gap) < 0.10, f"{description} pad gap {gap:.3f} mm"
    assert not np.any(abs(z) < 500 * S.CARD_T - 0.10), description + " crosses the card"
    # Exclude triangles that share an edge or vertex.
    faces = [tuple(p.vertices) for p in mesh.polygons]
    tree = BVHTree.FromPolygons(local, faces)
    for i, j in tree.overlap(tree):
        if i < j:
            assert not set(faces[i]).isdisjoint(faces[j]), f"{description} intersects itself ({i}, {j})"


CARDS = Path(__file__).resolve().parents[3] / "data/cards"


def skins(scene):
    return [obj for obj in scene.objects if obj.type == "MESH" and obj.parent and obj.parent.type == "ARMATURE"]


def posed(skin, scene, seconds):
    frame = seconds * scene.render.fps
    scene.frame_set(int(frame), subframe=frame % 1)
    return skin.evaluated_get(bpy.context.evaluated_depsgraph_get())


def check_taking():
    count = 0
    for seed, played, taken in ((3, 3, 3), (4, 12, 1), (9, 4, 4), (12, 20, 2)):
        data = S.resolve(S.Params(deck="german", played=played, laid=0, taken=taken, held_fan=False, seed=seed))
        data["hand"].update(left=seed % 2 == 0, curl=1.12 if seed % 2 else 0.78, size=0.89 if seed % 2 else 1.09)
        built = renderer.build(data, CARDS, "eevee", 4)
        skin, = skins(built["scene"])
        for dt in (-0.3, -0.08, -0.04, 0, 0.2, 0.5, 0.9):
            hand = posed(skin, built["scene"], data["take"]["grasp"] + dt)
            check_pose(hand.data, hand.matrix_world, built["pile"][-1], dt >= 0, f"seed {seed}, grasp {dt:+.2f} s")
            count += 1
    return count


def check_packets():
    seeds = (seed for seed in range(1000) if (S.resolve(S.Params(played=0, laid=0, seed=seed))["fan"] or {}).get("style") == "packet")
    count = 0
    for _, seed in zip(range(12), seeds):
        data = S.resolve(S.Params(played=0, laid=0, seed=seed))
        built = renderer.build(data, CARDS, "eevee", 4)
        skin, = skins(built["scene"])
        check_skin(skin)
        top = bpy.data.objects[data["fan"]["cards"][-1]["label"]]
        hand = posed(skin, built["scene"], data["duration"] / 2)
        check_pose(hand.data, hand.matrix_world, top, False, f"seed {seed}, held packet")
        count += 1
    return count


def main():
    if not bpy.app.background:
        raise RuntimeError("Run in a fresh background Blender session")
    count = check_taking() + check_packets()
    for seed, left, curl in ((14, False, 0.78), (1, True, 1.12), (28, True, 1.12), (1, False, 0.78)):
        data = S.resolve(S.Params(deck="german", played=5, table="wood", light="ceiling", framing="edge", seed=seed))
        data["hand"].update(left=left, curl=curl, size=1.09 if left else 0.89)
        data["fan"] = None
        built = renderer.build(data, CARDS, "eevee", 4)
        scene = built["scene"]
        skin, = skins(scene)
        check_skin(skin)
        assert skin.modifiers[-1].levels == skin.modifiers[-1].render_levels
        release = data["laid"][0]["start"] + S.RELEASE * S.LAY_SECONDS
        for dt in (-0.12, -0.028, 0, 0.006, 0.016, 0.025, 0.042, 0.060, 0.1, 0.15, 0.21):
            deformed = posed(skin, scene, release + dt)
            check_pose(deformed.data, deformed.matrix_world, built["laid"][0], dt <= 0,
                       f"seed {seed}, left {left}, release {dt:+.3f} s")
            count += 1
    print(f"OK: checked {count} hand poses on animated Blender meshes")


if __name__ == "__main__":
    main()
