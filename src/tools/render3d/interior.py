"""Dining table and the part of the room a phone can see past its edge. Dimensions in metres."""
from __future__ import annotations

import bmesh
import bpy
from mathutils import Matrix, Vector

from materials import principled


def parquet(brightness):
    material, bsdf = principled("parquet", roughness=0.52)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    coords = nodes.new("ShaderNodeTexCoord").outputs["Object"]
    boards = nodes.new("ShaderNodeTexBrick")
    links.new(coords, boards.inputs["Vector"])
    for name, value in (("Scale", 1.0), ("Brick Width", 1.15), ("Row Height", 0.145),
                        ("Mortar Size", 0.001), ("Mortar Smooth", 0.65)):
        boards.inputs[name].default_value = value
    for socket, rgb in zip(("Color1", "Color2", "Mortar"),
                           [(0.27, 0.15, 0.074), (0.17, 0.083, 0.04), (0.05, 0.027, 0.01)]):
        boards.inputs[socket].default_value = (*(c * brightness for c in rgb), 1)
    stretch = nodes.new("ShaderNodeVectorMath")
    stretch.operation = "MULTIPLY"
    stretch.inputs[1].default_value = (0.08, 1.0, 1.0)
    links.new(coords, stretch.inputs[0])
    grain = nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 95
    grain.inputs["Detail"].default_value = 4
    links.new(stretch.outputs[0], grain.inputs[0])
    tint = nodes.new("ShaderNodeVectorMath")
    tint.operation = "SCALE"
    links.new(boards.outputs["Color"], tint.inputs[0])
    links.new(grain.outputs["Fac"], tint.inputs["Scale"])
    links.new(tint.outputs[0], bsdf.inputs["Base Color"])
    return material


def woven(name, color):
    material, bsdf = principled(name, roughness=0.82)
    bsdf.inputs["Sheen Weight"].default_value = 0.18
    nodes, links = material.node_tree.nodes, material.node_tree.links
    fibre = nodes.new("ShaderNodeTexNoise")
    fibre.inputs["Scale"].default_value = 360
    fibre.inputs["Detail"].default_value = 4
    links.new(nodes.new("ShaderNodeTexCoord").outputs["Object"], fibre.inputs["Vector"])
    tone = nodes.new("ShaderNodeMix")
    tone.data_type = "RGBA"
    for i, gain in enumerate((0.35, 1.65)):
        tone.inputs[6 + i].default_value = (*(c * gain for c in color), 1)
    links.new(fibre.outputs["Fac"], tone.inputs["Factor"])
    links.new(tone.outputs[2], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.0012
    links.new(fibre.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return material


def build_interior(scene, table, room, surface):
    # The origin stays at the pile. Work in the furniture's axes so moving the pile
    # along the edge never separates the legs, seat or grain from the tabletop.
    axes = Matrix.Rotation(table["angle"], 4, "Z")
    width, length, height = table["width"], table["length"], table["height"]
    edge, along, thick = -table["inset"], table["along"], table["thickness"]
    oak = principled("oiled oak", (0.18, 0.084, 0.032), 0.41)[0]
    frame = principled("dark walnut", (0.068, 0.026, 0.014), 0.42)[0]
    paint = principled("plaster", (0.52, 0.49, 0.44), 0.89)[0]
    metal, bsdf = principled("brushed steel", (0.30, 0.32, 0.34), 0.32)
    bsdf.inputs["Metallic"].default_value = 0.85
    fabric = woven("upholstery", room["chair"])

    def box(name, centre, dimensions, material, radius=0, basis=axes, tilt=0):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, verts=list(bm.verts), vec=Vector(dimensions))
        if radius:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=radius, segments=5, affect="EDGES", clamp_overlap=True)
            for face in bm.faces:
                face.smooth = True
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        obj.matrix_world = basis @ Matrix.Translation(centre) @ Matrix.Rotation(tilt, 4, "Y")
        mesh.materials.append(material)
        scene.collection.objects.link(obj)
        if radius:
            obj.modifiers.new("flat faces", "WEIGHTED_NORMAL")
        return obj

    box("top", (edge + width / 2, along, -thick / 2), (width, length, thick), surface, table["bevel"])
    for x in (edge + 0.085, edge + width - 0.085):
        for y in (along - length / 2 + 0.085, along + length / 2 - 0.085):
            box("table leg", (x, y, -(height + thick) / 2), (0.072, 0.072, height - thick), oak, 0.004)
    # A woven place mat just past the pile as in the evening recordings.
    if room["mat"]:
        cloth = woven("linen", (0.082, 0.203, 0.182))
        hem = woven("folded hem", (0.060, 0.145, 0.136))
        mat = axes @ Matrix.Translation((0.068, room["mat"] * 0.259, 0))
        mat @= Matrix.Rotation(0.13 * room["mat"], 4, "Z")
        box("place mat", (0, 0, 0.001), (0.30, 0.29, 0.002), cloth, 0.0009, mat)
        for side in [-1, 1]:
            box("selvedge", (0.146 * side, 0, 0.0021), (0.008, 0.29, 0.0006), hem, 0.00025, mat)
            box("hem", (0, 0.141 * side, 0.0022), (0.30, 0.008, 0.0006), hem, 0.00025, mat)

    box("floor", (0, 0, -height - 0.02), (5.6, 6.0, 0.04), parquet(room["floor"]))
    if room["rug"]:
        box("rug", (edge + width / 2, along, -height + 0.004), (2.20, 2.9, 0.008), fabric, 0.003)
    for sign in (-1, 1):
        box("wall", (sign * 2.8, 0, 0.65), (0.08, 6.0, 3.0), paint)
        box("wall", (0, sign * 3, 0.65), (5.6, 0.08, 3.0), paint)
        box("baseboard", (sign * 2.75, 0, -height + 0.05), (0.025, 6, 0.10), paint)

    # At the edge of the crop one often sees the seat, the slim metal armrest and
    # part of the chair next to it. Keep the backs low enough to clear the arm.
    for i in (-1, 0, 1):
        y = room["chair_offset"] + 0.64 * i
        distance = 0.32 if room["framing"] == "room" else 0.235
        chair = axes @ Matrix.Translation((edge - distance, y, -height))
        chair @= Matrix.Rotation(room["chair_angle"] * (1 if i == 0 else -0.5), 4, "Z")
        box("seat", (0, 0, 0.425), (0.45, 0.465, 0.079), fabric, 0.038, chair)
        box("seat trim", (0, 0, 0.400), (0.453, 0.468, 0.009), frame, 0.004, chair)
        back = chair @ Matrix.Translation((-0.22, 0, 0.61)) @ Matrix.Rotation(-0.14, 4, "Y")
        box("backrest", (0, 0, 0), (0.074, 0.467, 0.33), fabric, 0.035, back)
        box("top rail", (0, 0, 0.158), (0.064, 0.47, 0.031), frame, 0.015, back)
        for y_pad in (-0.144, 0, 0.144):
            box("quilted panel", (0.015, y_pad, 0), (0.072, 0.147, 0.302), fabric, 0.035, back)
        for sign in (-1, 1):
            for x in (-0.183, 0.17):
                box("chair leg", (x, sign * 0.20, 0.199), (0.026, 0.026, 0.398), frame, 0.004, chair)
            box("upright", (0.111, sign * 0.228, 0.535), (0.029, 0.021, 0.236), metal, 0.004, chair)
            box("armrest", (-0.03, sign * 0.228, 0.644), (0.326, 0.035, 0.023), frame, 0.009, chair)
            box("armrest tip", (0.118, sign * 0.228, 0.644), (0.05, 0.036, 0.0235), metal, 0.005, chair)

    # Low furniture against the far wall in oblique shots. The room is open
    # overhead so that the existing panorama or room fill still lights the pile.
    box("sideboard", (-2.51, 0, 0.40 - height), (0.46, 2.06, 0.72), frame, 0.006)
    for col in (-2, -1, 1, 2):
        box("cabinet door", (-2.27, col * 0.405, 0.405 - height), (0.024, 0.398, 0.68), oak, 0.004)
        box("handle", (-2.24, col * 0.405, 0.65 - height), (0.032, 0.124, 0.013), metal, 0.005)
    for z in (0.06, 0.40, 0.78):
        box("shelf", (-2.24, 0, z - height), (0.1, 0.407, 0.019), oak)
    for i, cover in enumerate((paint, frame, oak, metal, paint, frame, paint)):
        h = (0.23, 0.28, 0.21)[i % 3]
        box("book", (-2.235, 0.035*i-0.18, 0.07 + h/2 - height), (0.084, 0.033, h), cover)
    for i in range(4):
        box("book", (-2.237, 0.04, 0.43 + i*0.04 - height), (0.085, 0.24, 0.036), paint if i%2 else frame)
    box("cabinet top", (-2.46, 0, 0.78 - height), (0.56, 2.09, 0.045), oak, 0.006)
