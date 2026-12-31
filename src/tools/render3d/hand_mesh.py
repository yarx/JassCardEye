"""Continuous skin for the playing hand. The bind pose and the skeleton share landmarks."""
from __future__ import annotations

import math

import bpy
from mathutils import Quaternion, Vector

from materials import principled


def skin_material():
    material, bsdf = principled("skin", roughness=0.58)
    bsdf.inputs["Subsurface Weight"].default_value = 0.20
    bsdf.inputs["Specular IOR Level"].default_value = 0.32
    bsdf.inputs["Subsurface Scale"].default_value = 0.0032
    nodes, links = material.node_tree.nodes, material.node_tree.links
    colour = nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "complexion"
    # Undeformed coordinates keep every pore attached during flexion.
    rest = nodes.new("ShaderNodeAttribute")
    rest.attribute_name = "skin_coordinates"

    def noise(scale, detail):
        layer = nodes.new("ShaderNodeTexNoise")
        layer.inputs["Scale"].default_value = scale
        layer.inputs["Detail"].default_value = detail
        links.new(rest.outputs["Vector"], layer.inputs["Vector"])
        return layer.outputs["Fac"]

    def maths(operation, source, value):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        links.new(source, node.inputs[0])
        node.inputs[1].default_value = value
        return node.outputs[0]

    # Distance to a flexion line in the bind pose. The narrow furrow and
    # its two shallower neighbours break up highlights over a bent joint.
    distance = nodes.new("ShaderNodeAttribute")
    distance.attribute_name = "folds"
    data = nodes.new("ShaderNodeSeparateXYZ")
    links.new(distance.outputs["Vector"], data.inputs[0])
    wrinkle = nodes.new("ShaderNodeMath")
    wrinkle.operation = "ADD"
    links.new(data.outputs["X"], wrinkle.inputs[0])
    links.new(maths("MULTIPLY", noise(240, 3), 1.85), wrinkle.inputs[1])
    offset = maths("ABSOLUTE", maths("SUBTRACT", wrinkle.outputs[0], 0.925), 0)
    furrow = maths("ADD", maths("MULTIPLY", offset, -1.25), 1.0)
    furrow.node.use_clamp = True
    outer = maths("ABSOLUTE", maths("SUBTRACT", offset, 2.0), 0)
    flank = maths("ADD", maths("MULTIPLY", outer, -0.65), 0.38)
    flank.node.use_clamp = True
    lines = nodes.new("ShaderNodeMath")
    lines.operation = "MULTIPLY_ADD"
    links.new(flank, lines.inputs[0])
    links.new(data.outputs["Z"], lines.inputs[1])
    links.new(furrow, lines.inputs[2])
    depth = nodes.new("ShaderNodeMath")
    depth.operation = "MULTIPLY"
    links.new(lines.outputs[0], depth.inputs[0])
    links.new(data.outputs["Y"], depth.inputs[1])

    tint = nodes.new("ShaderNodeMath")
    tint.operation = "MULTIPLY_ADD"
    tint.inputs[1].default_value = 0.59
    shade = maths("ADD", maths("MULTIPLY", depth.outputs[0], -0.18), 0.705)
    links.new(shade, tint.inputs[2])
    links.new(noise(185, 6), tint.inputs[0])
    mix = nodes.new("ShaderNodeVectorMath")
    mix.operation = "SCALE"
    links.new(colour.outputs["Color"], mix.inputs[0])
    links.new(tint.outputs[0], mix.inputs["Scale"])
    links.new(mix.outputs[0], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.44
    bump.inputs["Distance"].default_value = 0.00028
    links.new(noise(1420, 2), bump.inputs["Height"])
    folds = nodes.new("ShaderNodeBump")
    folds.invert = True
    folds.inputs["Strength"].default_value = 0.56
    folds.inputs["Distance"].default_value = 0.00038
    links.new(depth.outputs[0], folds.inputs["Height"])
    links.new(bump.outputs["Normal"], folds.inputs["Normal"])
    links.new(folds.outputs["Normal"], bsdf.inputs["Normal"])
    return material


def blend(a, b, amount):
    weights = {name: w * (1 - amount) for name, w in a.items()}
    for name, w in b.items():
        weights[name] = weights.get(name, 0) + amount * w
    return weights


class Skin:
    def __init__(self, hand, local):
        self.local = local
        self.base = Vector(hand["skin"])
        self.vertices, self.faces, self.colours, self.weights = [], [], [], []
        self.nails = []
        self.folds = []

    def vertex(self, point, weights, blush=0, fold=0, colour=None, lines=(-10, 0, 0)):
        self.vertices.append(self.local(point))
        self.weights.append(weights)
        self.folds.extend(lines)
        if colour is None:
            tone = Vector((1 + 0.07 * blush, 1 - 0.11 * blush, 1 - 0.05 * blush))
            crease = Vector((1 - 0.30 * fold, 1 - 0.48 * fold, 1 - 0.50 * fold))
            colour = self.base * tone * crease
        self.colours.append((*colour, 1))
        return len(self.vertices) - 1

    def bridge(self, a, b):
        assert len(a) == len(b)
        for j in range(len(a)):
            self.faces.append((a[j-1], a[j], b[j], b[j-1]))

    def bind(self, scene, rig, mirrored):
        mesh = bpy.data.meshes.new("Palm, fingers and nails")
        mesh.from_pydata(self.vertices, [], [face[::-1] for face in self.faces] if mirrored else self.faces)
        mesh.materials.append(skin_material())
        nail, bsdf = principled("keratin", roughness=0.32)
        bed = nail.node_tree.nodes.new("ShaderNodeVertexColor")
        bed.layer_name = "complexion"
        nail.node_tree.links.new(bed.outputs["Color"], bsdf.inputs["Base Color"])
        mesh.materials.append(nail)
        for poly in mesh.polygons:
            poly.use_smooth = True
        for index in self.nails:
            mesh.polygons[index].material_index = 1
        colour = mesh.color_attributes.new(name="complexion", type="FLOAT_COLOR", domain="POINT")
        colour.data.foreach_set("color", [v for rgb in self.colours for v in rgb])
        rest = mesh.attributes.new(name="skin_coordinates", type="FLOAT_VECTOR", domain="POINT")
        rest.data.foreach_set("vector", [v for xyz in self.vertices for v in xyz])
        folds = mesh.attributes.new(name="folds", type="FLOAT_VECTOR", domain="POINT")
        folds.data.foreach_set("vector", self.folds)
        obj = bpy.data.objects.new("Hand", mesh)
        scene.collection.objects.link(obj)
        obj.parent = rig
        groups = {b.name: obj.vertex_groups.new(name=b.name) for b in rig.data.bones}
        for i, weights in enumerate(self.weights):
            for name, weight in weights.items():
                if weight > 0:
                    groups[name].add([i], weight, "REPLACE")
        deform = obj.modifiers.new("Hand joints", "ARMATURE")
        deform.object = rig
        deform.use_deform_preserve_volume = True
        smooth = obj.modifiers.new("Skin", "SUBSURF")
        # The label rays use the viewport dependency graph. Occlusion must
        # follow the same surface that Blender renders.
        smooth.levels = smooth.render_levels = 2


def palm(skin, digits):
    """Branch a single wrist contour into five loops, sharing the four webs.

    Each column runs from the palmar to the dorsal side. The outside columns
    round off the sides of the hand. The inner four separate adjacent fingers.
    """
    bounds = [
        ((-50, 28, 23), (-50, 27, 5)),
        ((-45, -2, 9), (-47, -7, -10)),
        ((-34, -22, 1), (-42, -37, -10)),
        ((-49, -32, 16), (-59, -48, 7)),
        ((-62, -38, 30), (-71, -54, 23)),
        ((-75, -42, 42), (-80, -50, 37)),
    ]
    metas = [{digit + ".metacarpal": 1} for digit in digits]
    edges = [metas[0]] + [blend(a, b, 0.5) for a, b in zip(metas, metas[1:])] + [metas[-1]]
    columns = []
    for i, (top, bottom) in enumerate(bounds):
        points = []
        for j in range(5):
            p = Vector(top).lerp(Vector(bottom), j / 4)
            if i in (0, 5):
                p += Vector((1, 3, -1)) * (1 if i == 0 else -1) * math.sin(math.pi * j / 4)
            points.append((p, edges[i]))
        columns.append(points)

    # Four intervals over the pad of each knuckle on either side of the hand.
    rails = []
    for j in (0, 4):
        rail = []
        for i, meta in enumerate(metas):
            a, b = columns[i][j][0], columns[i+1][j][0]
            normal = Vector((0, 0, 1) if i == 0 else (0.38, 0.75, 0.54))
            for k in range(4):
                bulge = math.sin(math.pi * k / 4)
                p = a.lerp(b, k / 4) + normal * bulge * (3.6 if j == 0 else -3.1)
                weights = blend(edges[i if k < 2 else i+1], meta, bulge)
                rail.append((p, weights))
        rail.append(columns[-1][j])
        rails.append(rail)

    rim = columns[0][2:0:-1] + rails[0] + columns[5][1:4] + rails[1][::-1] + columns[0][3:4]
    previous = None
    # x, y, z, half width, half depth, forearm weight
    for x, y, z, w, h, weight in [(-394, 58, 82, 44, 39, 1), (-260, 35, 47, 39, 34, 1),
                                  (-171, 22, 20, 32, 23, 1), (-135, 14, 12, 29, 19, 1),
                                  (-119, 10, 9, 28, 17, 0.98), (-111, 8, 8, 28, 16, 0.82),
                                  (-107, 7, 7, 28, 16, 0.66), (-104, 6, 7, 28, 16, 0.5),
                                  (-101, 5, 7, 29, 16, 0.34), (-97, 3, 7, 30, 16, 0.14)]:
        wrist, ring = [], []
        for j in range(len(rim)):
            a = math.tau * j / len(rim)
            c, s = math.cos(a), math.sin(a)
            dorsal = max(0, -s)
            fold = max(s, 0) * math.exp(-((x + 104 + 4 * c) / 2.4) ** 2)
            tendons = math.exp(-((x + 122) / 37) ** 2) * math.cos(12 * c) * (0.32 * dorsal + 0.53 * max(s, 0))
            twist = max(0, 1 - abs(x + 97) / 65)
            p = Vector((x + c * twist * 6, y + w * c + 5 * s * twist,
                        z + h * s + tendons - fold + (8 - 11 * c) * twist))
            ring.append(skin.vertex(p, {"forearm": weight, "wrist": 1 - weight}, 0, fold))
            wrist.append(p)
        if previous is None:
            skin.faces.append(tuple(reversed(ring)))
        else:
            skin.bridge(previous, ring)
        previous = ring

    for t in (0.15, 0.28, 0.40, 0.48, 0.54, 0.61, 0.68, 0.74, 0.8, 0.87, 0.94, 1):
        ring = []
        for j, ((endpoint, weights), start) in enumerate(zip(rim, wrist)):
            a = math.tau * j / len(rim)
            c, s = math.cos(a), math.sin(a)
            p = start.lerp(endpoint, t)
            swell = math.sin(math.pi * t)
            p.y += (5.5 if c > 0 else 9) * c * swell
            thenar = math.exp(-((c - 0.68) / 0.32) ** 2)
            p.z += (2 * s + max(0, s) * (11 * c*c + 6 * thenar)) * swell
            # Thenar fold, transverse palmar creases and extensor tendons.
            fold = max(0, s) * sum(math.exp(-((t - line) / 0.032) ** 2)
                                   for line in (0.50 - c * 0.22, 0.75 + c * 0.12))
            p.z -= 0.9 * fold + max(0, -s) * math.cos(13 * c) * 0.75 * swell
            w = blend({"wrist": 1}, weights, min(1, t * 1.5))
            line = 65 * min(t - 0.5 + c * 0.22, 0.75 + c * 0.12 - t)
            fade = max(0, s - 0.43) * min(1, (1-t)*6) * (0.6 + 0.39 * math.cos(8*c))
            ring.append(skin.vertex(p, w, max(s, 0) * 0.82, fold,
                                    lines=(line, fade, 0)))
        skin.bridge(previous, ring)
        previous = ring

    top, bottom = ring[2:23], ring[26:47][::-1]
    webs = [[top[0], ring[1], ring[0], ring[-1], bottom[0]]]
    for i in range(1, 5):
        between = [skin.vertex(p, w, 0.5) for p, w in columns[i][1:4]]
        webs.append([top[4*i], *between, bottom[4*i]])
    webs.append(ring[22:27])
    loops = []
    for i in range(5):
        k = 4 * i
        loops.append(webs[i][2:0:-1] + top[k:k+5] + webs[i+1][1:4] + bottom[k:k+5][::-1] + webs[i][3:4])
    return loops


def below_the_cards(point, held_millimetres):
    if point.x <= -38 or point.y <= -47:
        return point.z
    return min(point.z, -0.05 - held_millimetres * min(1, (point.x + 38) / 8))


def finger(skin, digit, points, previous, radius, held_millimetres):
    """Fillet the two hinges with arcs, narrower at the joint folds."""
    thumb = digit == "thumb"
    supports = not thumb and points[-1].z < 0
    meta = {digit + ".metacarpal": 1}
    proximal = {digit + ".proximal": 1}
    middle = {digit + ".middle": 1}
    distal = {digit + ".distal": 1}
    rings = []
    up = Vector((0, 0, 1))
    if thumb:
        # The broad thenar pad tapers sharply at the neck. The flattened
        # underside of the last phalanx presses on the top of the paper.
        for x, y, z, w, h, fold in [
            (-37, 16, 16, 14, 13, 0), (-29, 14, 16, 12, 12, 0), (-22, 11, 15, 11.6, 11.7, 0),
            (-17, 9, 14, 12, 11.7, 0), (-15, 8, 13.4, 12, 11.6, 0.35),
            (-13, 7, 12.9, 12.1, 11.5, 0), (-11, 6, 12.2, 11.9, 11.2, 0.65),
            (-9, 5.3, 11.5, 11.9, 11, 0), (-7, 4.6, 11, 11.5, 10.6, 0.32),
            (-5, 4, 10.6, 11.2, 10.4, 0)]:
            weights = blend(meta, proximal, 0.64) if x == -37 else blend(proximal, distal, min(1, max(0, (x+18)/14)))
            rings.append((Vector((x, y, z)), Vector((1, 0, 0)), w, h, weights, fold))
        tip_start, tip_end = Vector((-5, 4, 10.6)), points[-1]
        tangent = Vector((1, 0, 0))
    else:
        _, mcp, pip, dip, tip_end = points
        d1, d2, tangent = [(b-a).normalized() for a, b in ((mcp, pip), (pip, dip), (dip, tip_end))]
        up = Vector((0.35, 0.73, 0.58))
        for offset, weight, width in ((6, 0.52, 1.06), (10, 0.93, 1.02), (14, 1, 1.0)):
            rings.append((mcp + offset*d1, d1, radius*width, radius*width, blend(meta, proximal, weight), 0))

        for joint, incoming, outgoing, before, after, r in (
                (pip, d1, d2, proximal, middle, radius * 0.98),
                (dip, d2, tangent, middle, distal, radius * 0.87)):
            bend = incoming.rotation_difference(outgoing)
            curvature = r + 2.5
            a = joint - (curvature * math.tan(bend.angle / 2)) * incoming
            centre = a + curvature * bend.axis.cross(incoming)
            for t in (0, 0.22, 0.38, 0.50, 0.62, 0.78, 1):
                rotation = Quaternion(bend.axis, bend.angle * t)
                pos = centre + rotation @ (a - centre)
                direction = rotation @ incoming
                fold = 1 if t == 0.5 else 0
                w = r * (0.98 + 0.075 * math.sin(math.pi * t) - 0.10 * fold)
                rings.append((pos, direction, w, w, blend(before, after, t), fold))
        tip_start = rings[-1][0]

    # The last rows follow the nail bed. One edge loop forms the cuticle,
    # the next few the translucent plate and finally a short free edge.
    for t, width in ((0.09, 0.99), (0.17, 1), (0.27, 1.01), (0.42, 1), (0.61, 0.96),
                     (0.75, 0.88), (0.81, 0.80), (0.87, 0.70), (0.95, 0.48), (1, 0.18)):
        pos = tip_start.lerp(tip_end, t)
        w = radius * (1 if thumb else 0.87) * width
        h = (pos.z + 0.09 if thumb else radius * 0.85) * width
        rings.append((pos, tangent, w, h, distal, 0))

    axis = rings[0][1]
    for i, (centre, direction, w, h, weights, fold) in enumerate(rings):
        up = axis.rotation_difference(direction) @ up
        axis = direction
        if supports:
            up = up.lerp(Vector((0, 0, 1)), 0.45)
        across = up.cross(axis).normalized()
        up = axis.cross(across).normalized()
        ring = []
        row = i - (len(rings) - 10)
        for j in range(16):
            angle = math.tau * j / 16
            c, s = math.cos(angle), math.sin(angle)
            nail_side = s if thumb else -s
            crease = fold * max(s, 0) ** 2
            p = centre + across * (c * w) + up * (s * h - 0.88 * crease)
            if supports:
                p.z = below_the_cards(p, held_millimetres)
            elif thumb:
                p.z = max(p.z, -0.12)
            colour = None
            if 0 <= row <= 7 and nail_side > 0.69:
                # Slightly arched root and free edge, with a pink nail bed.
                p += axis * ((3 - row) * c*c * 1.3)
                plate = row in range(1, 7)
                p += up * ((1 if thumb else -1) * (0.37 if plate else 0.06))
                colour = skin.base * (Vector((1.10, 0.97, 0.98)) if plate else Vector((1, 0.96, 0.95)))
                if row == 6:
                    colour = colour.lerp(Vector((0.80, 0.68, 0.58)), 0.35)
            blush = 0.26 + 0.7 * max(0, -nail_side) + 0.36 * i / len(rings)
            # Alternate the sign between successive hinges, keeping the
            # nail beds and fingertip pads outside the band of folds.
            if thumb:
                distance = centre.x + 11 + 1.1 * c*c
            else:
                distance = min(i - 6, 13 - i) * 3.2 + 0.95 * c*c
            depth = (0.8 if thumb else 0.6) * abs(s) ** 1.5
            ring.append(skin.vertex(p, weights, blush, crease, colour, (distance, depth, abs(s))))
        if 2 <= row <= 6:
            start = len(skin.faces) + (3 if thumb else 11)
            skin.nails.extend(range(start, start + 4))
        skin.bridge(previous, ring)
        previous = ring
    skin.faces.append(tuple(previous))


def build_skin(scene, rig, hand, rays, local, held_millimetres):
    skin = Skin(hand, local)
    bases = palm(skin, list(rays))
    for (name, points), loop, radius in zip(rays.items(), bases, (11.0, 9.3, 8.7, 8.1, 7.0)):
        finger(skin, name, points, loop, radius, held_millimetres)
    skin.bind(scene, rig, not hand["left"])
