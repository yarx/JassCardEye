"""Shader shared by the cards, hand and room."""
import bpy


def principled(name: str, color=(0.8, 0.8, 0.8), roughness: float = 0.5) -> tuple[bpy.types.Material, bpy.types.Node]:
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    return material, bsdf
