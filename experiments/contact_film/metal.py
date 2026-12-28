"""Machined surfaces for a fictional switch insert. Coordinates in millimetres."""

import math
from math import cos, sin, tau

import bpy
from mathutils import Vector

MM = 0.001


def vec(p):
    return Vector(p) * MM


def object_at(name, parent=None, data=None, xyz=(0, 0, 0)):
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = vec(xyz)
    if data is None:
        obj.empty_display_size = 0.001
    return obj


def make(name, verts, faces, material, parent=None, bevel=0, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata([vec(p) for p in verts], [], faces)
    data.materials.append(material)
    data.update()
    obj = object_at(name, parent, data)
    if smooth:
        for f in data.polygons:
            f.use_smooth = True
    if bevel:
        m = obj.modifiers.new("Broken edges", "BEVEL")
        m.width = bevel * MM
        m.segments = 4
        m.limit_method = "ANGLE"
        m.angle_limit = 0.25
        m.harden_normals = True
        w = obj.modifiers.new("Machined normals", "WEIGHTED_NORMAL")
        w.keep_sharp = True
    return obj


def polar(r, angle, h):
    return r * cos(angle), r * sin(angle), h


def lathe(parent, name, material, profile, n=192, flutes=0, depth=0):
    """A closed meridian, from the outside upwards and inside downwards."""
    rings = len(profile)
    # The horizontal bevel support must follow the outer wall all the way
    # down a flute. A stationary support can overtake a recessed edge.
    split = rings // 2
    if flutes:
        gap = min(r for r, _ in profile[:split]) - max(r for r, _ in profile[split:])
        if rings % 2 or not (0 <= depth < gap and 0 < flutes <= n // 4):
            raise ValueError("flute exceeds the available wall")
    verts = []
    faces = []
    for step in range(n):
        phase = tau * step / n
        for j, (r, z) in enumerate(profile):
            teeth = depth * (0.5 - 0.5 * cos(flutes * phase)) if j < split else 0
            verts.append(polar(r - teeth, phase, z))
            a = step * rings
            b = ((step + 1) % n) * rings
            k = (j + 1) % rings
            faces.append((a + j, b + j, b + k, a + k))
    return make(name, verts, faces, material, parent, smooth=True)


def stone(parent, name, material, profile, n=192):
    """Smooth, closed, solid of revolution. One vertex at each pole."""
    rings = len(profile)
    verts = [(0, 0, profile[0][1]), (0, 0, profile[-1][1])]
    faces = []
    for step in range(n):
        a, b = 2 + step * rings, 2 + ((step + 1) % n) * rings
        verts.extend(polar(r, tau * step / n, z) for r, z in profile)
        faces.extend((a + j, b + j, b + j + 1, a + j + 1) for j in range(rings - 1))
        faces.extend([(0, b, a), (1, a + rings - 1, b + rings - 1)])
    return make(name, verts, faces, material, parent, smooth=True)


def ring(parent, name, material, inner, outer, z, height, edge=0.015, **options):
    i, r, a, b = inner, outer, z, z + height
    e = min(edge, 0.42 * (r - i), 0.42 * height)
    if not (i > 0 and r > i and b > a and e > 0):
        raise ValueError("inverted ring")
    profile = [
        (r - e, a),
        (r - 0.26 * e, a + 0.26 * e),
        (r, a + e),
        (r, b - e),
        (r - 0.26 * e, b - 0.26 * e),
        (r - e, b),
        (r - 1.8 * e, b),
        (i + 1.8 * e, b),
        (i + e, b),
        (i + 0.26 * e, b - 0.26 * e),
        (i, b - e),
        (i, a + e),
        (i + 0.26 * e, a + 0.26 * e),
        (i + e, a),
    ]
    # Avoid reversing the path along the face of a very narrow ring.
    if 3.6 * e > r - i:
        del profile[6:8]
    return lathe(parent, name, material, profile, **options)


def prism(parent, name, material, outline, lo, hi, bevel=0):
    n = len(outline)
    if not (n >= 3 and hi > lo):
        raise ValueError("prism proportions")
    verts = [(x, y, z) for z in (lo, hi) for x, y in outline]
    faces = [list(reversed(range(n))), list(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    return make(name, verts, faces, material, parent, bevel)


def box(parent, name, mat, centre, size, edge=0):
    x, y, z = (w / 2 for w in size)
    obj = prism(parent, name, mat, [(-x, -y), (x, -y), (x, y), (-x, y)], -z, z, edge)
    obj.location = vec(centre)
    return obj


def radial(parent, name, mat, count, r, length, width, height, z, offset=0, edge=0):
    parts = []
    for index in range(count):
        angle = offset + index * tau / count
        part = box(parent, name, mat, polar(r, angle, z), (length, width, height), edge)
        part.rotation_euler.z = angle
        parts.append(part)
    return parts


def sector(parent, name, material, start, stop, inner, outer, a, b, edge=0.018, slip=0):
    count = max(6, math.ceil((stop - start) * 50))
    outline = []
    for r, p, q in ((outer, start + slip, stop + slip), (inner, stop, start)):
        for j in range(count + 1):
            t = p + (q - p) * j / count
            outline.append((r * cos(t), r * sin(t)))
    return prism(parent, name, material, outline, a, b, edge)


def surface(name, color, metal, rough, wear=0, coat=0.08, milled=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    graph = m.node_tree
    connect = graph.links.new
    shader = graph.nodes["Principled BSDF"]
    base = shader.inputs
    base["Base Color"].default_value = (*color, 1)
    base["Metallic"].default_value = metal
    base["Roughness"].default_value = rough
    base["Coat Weight"].default_value = coat
    base["Coat Roughness"].default_value = 0.16
    m.diffuse_color = (*color, 1)
    if wear:
        tex = graph.nodes.new("ShaderNodeTexCoord")
        tex.location = (-980, 0)
        noise = graph.nodes.new("ShaderNodeTexNoise")
        noise.location = (-705, 0)
        noise.inputs["Scale"].default_value = 2680
        noise.inputs["Detail"].default_value = 5
        noise.inputs["Roughness"].default_value = 0.66
        connect(tex.outputs["Object"], noise.inputs["Vector"])
        remap = graph.nodes.new("ShaderNodeMapRange")
        remap.location = (-290, 30)
        remap.inputs["From Min"].default_value = 0.27
        remap.inputs["From Max"].default_value = 0.74
        remap.inputs["To Min"].default_value = max(0.085, rough - 0.12 * wear)
        remap.inputs["To Max"].default_value = min(0.86, rough + 0.14 * wear)
        connect(noise.outputs["Fac"], remap.inputs["Value"])
        connect(remap.outputs[0], base["Roughness"])
        height = noise.outputs["Fac"]
        if milled:
            wave = graph.nodes.new("ShaderNodeTexWave")
            wave.location = (-680, -362)
            wave.wave_type = "RINGS"
            wave.rings_direction = "Z"
            wave.inputs["Scale"].default_value = 4120
            wave.inputs["Distortion"].default_value = 0.08
            wave.inputs["Detail Scale"].default_value = 6
            connect(tex.outputs["Object"], wave.inputs["Vector"])
            height = wave.outputs["Fac"]
        bump = graph.nodes.new("ShaderNodeBump")
        bump.location = (-262, -283)
        bump.inputs["Strength"].default_value = 0.22 * wear
        bump.inputs["Distance"].default_value = 0.000003 if milled else 0.000011
        connect(height, bump.inputs["Height"])
        connect(bump.outputs["Normal"], base["Normal"])
    return m


def light(name, position, target, w, h, power, color):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size = w * MM
    data.size_y = h * MM
    data.color = color
    data.energy = power
    lamp = object_at(name, None, data, position)
    lamp.rotation_euler = (lamp.location - vec(target)).to_track_quat("Z", "Y").to_euler()
    return lamp
