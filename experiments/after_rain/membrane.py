"""Packed surface colors, a light-dependent flash and editable flexible skins."""

import hashlib
import json
from math import radians

from . import flight, planform

MAX_PIXELS = 4096


def ink(kind, atlas):
    """Use the two views as separate faces of a thin membrane."""
    import bpy

    book = json.loads((atlas / "maps.json").read_bytes())
    if not 256 <= book["size"] <= MAX_PIXELS:
        raise ValueError("atlas dimensions")
    mat = bpy.data.materials.new(kind + "   /   structural blue and umber")
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()

    def node(t, x, y, label=""):
        n = tree.nodes.new("ShaderNode" + t)
        n.location = x, y
        n.label = label
        return n

    def link(n, out, m, port):
        tree.links.new(n.outputs[out], m.inputs[port])

    def map_node(what, y):
        name = kind + "-" + what + ".png"
        file = atlas / name
        if (
            file.is_symlink()
            or not file.is_file()
            or file.stat().st_size > 52_000_000
            or hashlib.sha256(file.read_bytes()).hexdigest() != book["files"][name]
        ):
            raise ValueError("changed scale image")
        n = node("TexImage", -1280, y, what)
        im = bpy.data.images.load(str(file), check_existing=False)
        if tuple(im.size) != (book["size"], book["size"]):
            raise ValueError("image scale")
        if what == "Height":
            im.colorspace_settings.name = "Non-Color"
        im.pack()
        im.filepath = "//Patterns/" + name
        n.image = im
        n.extension = "EXTEND"
        n.interpolation = "Linear"
        return n

    upper = map_node("Blue", 610)
    lower = map_node("Bark", 290)
    relief = map_node("Height", -50)
    bands = node("SeparateXYZ", -930, -120, "Height, iridescence and vein mask")
    link(relief, "Color", bands, 0)
    # The structural flash is an art model of view-dependence, not a spectral simulation.
    layer = node("LayerWeight", -1160, 940)
    layer.inputs["Blend"].default_value = 0.5
    slope = node("ValToRGB", -920, 910, "Grazing angles lose cyan, then blue")
    palette = slope.color_ramp
    palette.elements[0].position = 0
    palette.elements[0].color = (0.65, 0.98, 1.10, 1)
    palette.elements[1].position = 0.91
    palette.elements[1].color = (0.37, 0.08, 0.27, 1)
    palette.elements.new(0.51).color = (0.87, 0.35, 0.95, 1)
    palette.interpolation = "EASE"
    link(layer, "Facing", slope, "Fac")
    shift = node("MixRGB", -550, 710, "Structural flash")
    shift.blend_type = "MULTIPLY"
    link(bands, "Y", shift, 0)
    link(upper, "Color", shift, 1)
    link(slope, "Color", shift, 2)
    orient = node("NewGeometry", -875, 410)
    sided = node("MixRGB", -235, 490, "Dorsal and ventral")
    link(orient, "Backfacing", sided, 0)
    link(shift, 0, sided, 1)
    link(lower, 0, sided, 2)
    bump = node("Bump", -240, -60, "Raised ridges in grazing light")
    bump.inputs["Strength"].default_value = 0.35
    bump.inputs["Distance"].default_value = 0.000020
    link(bands, "X", bump, "Height")
    shader = node("BsdfPrincipled", 100, 530)
    link(sided, 0, shader, "Base Color")
    link(bump, 0, shader, "Normal")
    shader.inputs["Roughness"].default_value = 0.46
    shader.inputs["Metallic"].default_value = 0.12
    shader.inputs["Specular IOR Level"].default_value = 0.13
    shader.inputs["Sheen Weight"].default_value = 0.012
    soft = node("BsdfTranslucent", 130, -220)
    link(sided, 0, soft, "Color")
    link(bump, 0, soft, "Normal")
    blend = node("MixShader", 485, 390)
    blend.inputs[0].default_value = 0.105
    link(shader, 0, blend, 1)
    link(soft, 0, blend, 2)
    out = node("OutputMaterial", 705, 390)
    link(blend, 0, out, "Surface")
    return mat


def positions(fore, side, steps):
    import numpy as np

    a, b = steps
    u, v = np.meshgrid(np.linspace(0, 1, a + 1), np.linspace(0, 1, b + 1), indexing="ij")
    x, y, z = planform.surface(fore, u.ravel(), v.ravel(), side)
    vertex = np.stack([side * x, y, z], axis=1)
    coords = np.stack([u.ravel(), v.ravel()], axis=1)
    grid = np.arange(vertex.shape[0], dtype=np.int32).reshape(u.shape)
    start = grid[:-1, :-1].ravel()
    quad = np.stack([start, start + 1, start + b + 2, start + b + 1], axis=1)
    if side < 0:
        quad = quad[:, ::-1].copy()
    return vertex, quad, coords


def membrane(parent, mat, side, fore, steps):
    import bpy
    import numpy as np

    name = ("Fore" if fore else "Hind") + (" · R" if side == 1 else " · L")
    points, faces, uv = positions(fore, side, steps)
    mesh = bpy.data.meshes.new(name)
    # Use metre coordinates without an inherited object scale.
    mesh.from_pydata((points * 0.001).tolist(), [], faces.tolist(), shade_flat=False)
    tex = mesh.uv_layers.new(name="Scale coordinates")
    tex.data.foreach_set("uv", np.ascontiguousarray(uv[faces].ravel(), dtype="f"))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    obj.location = (side * planform.HINGE * 0.001, 0, planform.DECK * 0.001)
    mesh.materials.append(mat)
    obj.shape_key_add(name="Rest")
    keys = []
    for title, (dx, dz) in planform.modes(points[:, 0] * side, points[:, 1], side):
        key = obj.shape_key_add(name=title, from_mix=False)
        key.slider_min = -1
        key.slider_max = 1
        altered = points.copy()
        altered[:, 0] += side * dx
        altered[:, 2] += dz
        key.data.foreach_set("co", np.asarray((altered * 0.001).ravel(), dtype="f"))
        keys.append(key)
    for t in flight.ticks():
        pose = flight.shape(t, side)
        obj.rotation_euler[1] = -side * radians(pose.angle)
        obj.keyframe_insert("rotation_euler", index=1, frame=t)
        for key, w in zip(keys, planform.weights(pose), strict=True):
            key.value = w
            key.keyframe_insert(data_path="value", frame=t)
    return obj


def build(root, atlas, steps=(104, 192)):
    return [
        membrane(root, mat, side, fore, steps)
        for fore in (True, False)
        for mat in (ink("Fore" if fore else "Hind", atlas),)
        for side in (-1, 1)
    ]
