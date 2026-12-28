"""A small understory set in three depths. Curved leaves pass through the camera.

The distant canopy is a set of modeled, defocused color shapes in world space.
Sunlit openings belong to the scenic background. The insect, perch, nearby
plants and passing leaf receive actual light and shadow.
"""

from math import cos, exp, pi, radians, sin, tau
from random import Random

from . import flight
from .setpiece import item, mm


class Foliage:
    def __init__(self):
        self.points = []
        self.faces = []
        self.colors = []

    def add(self, xyz, color, gain=1):
        self.points.append(tuple(x * 0.001 for x in xyz))
        self.colors.append(tuple(max(0, c * gain) for c in color) + (1,))

    def bridge(self, k, width, loop=False):
        for i in range(width if loop else width - 1):
            a = k + i
            b = k + (i + 1) % width
            self.faces.append((a, b, b + width, a + width))

    def stem(self, path, r, color):
        """Tube with a transported cross section."""
        from mathutils import Vector

        side = None
        n = 9
        rows = list(map(Vector, path))
        for i, p in enumerate(rows):
            t = (rows[min(i + 1, len(rows) - 1)] - rows[max(i - 1, 0)]).normalized()
            side = (
                t.orthogonal().normalized()
                if side is None
                else (side - t.dot(side) * t).normalized()
            )
            up = t.cross(side).normalized()
            radius = r * (1 - 0.39 * i / (len(rows) - 1))
            start = len(self.points)
            for j in range(n):
                q = j * tau / n
                self.add(p + radius * (cos(q) * side + sin(q) * up), color, 1 + 0.2 * cos(3 * q))
            if i:
                self.bridge(start - n, n, True)

    def blade(self, base, vector, half, normal, color, rng, rows=8, columns=4):
        from mathutils import Vector

        direction = Vector(vector)
        across = direction.cross(Vector(normal)).normalized()
        normal = across.cross(direction).normalized()
        phase = rng.uniform(-pi, pi)
        curl = rng.uniform(-0.66, 1.0)
        fold = rng.uniform(0.15, 0.36)
        bend = rng.uniform(-0.5, 0.5)
        roll = rng.uniform(-0.55, 0.55)
        for j in range(rows + 1):
            t = j / rows
            s = sin(t * pi)
            hinge = sin(pi * t * 0.85)
            width = half * (0.002 + s**0.8) * (1.2 - 0.39 * t)
            centre = (
                Vector(base) + direction * t + half * (across * hinge * bend + normal * s * curl)
            )
            start = len(self.points)
            for i in range(columns + 1):
                a = 2 * i / columns - 1
                vein = exp(-a * a * 465)
                shape = (
                    fold * abs(a) ** 1.23 + a * roll * (t - 0.30) + 0.06 * a * sin(22 * t + phase)
                )
                z = shape + 0.037 * vein + 0.04 * a * a * sin(10.3 * t + phase * 2)
                distortion = 1 + 0.02 * a * cos(phase + 42 * t) + 0.03 * a * sin(phase + 13 * t)
                p = centre + width * (across * a * distortion + normal * z)
                light = (
                    0.56
                    + 0.36 * s
                    + 0.12 * a
                    + 0.3 * vein
                    + 0.09 * sin(phase + 23 * t - 7 * abs(a))
                )
                self.add(p, color, light)
            if j:
                self.bridge(start - columns - 1, columns + 1)

    def frond(self, base, vector, half, color, rng, count=11):
        from mathutils import Vector

        v = Vector(vector)
        w = v.cross(Vector((0, 0, 1))).normalized()
        z = w.cross(v).normalized()
        stem = []
        for i in range(count + 1):
            t = i / count
            c = Vector(base) + t * v + z * half * (sin(pi * t) - 0.35 * t)
            stem.append(c)
            for side in (-1, 1):
                length = (
                    half * (sin(pi * t) ** 0.53 + 0.23) * (1.4 - 0.62 * t) * rng.uniform(0.88, 1.2)
                )
                start = c + v * (0.32 / count if side > 0 else 0)
                d = (
                    v.normalized() * (0.43 + 0.5 * t) + side * w + z * rng.uniform(0.1, 0.42)
                ) * length
                self.blade(start, d, 0.15 * length, z + 0.33 * side * w, color, rng, 7, 4)
        self.stem(stem, max(0.5, half * 0.025), color)

    def model(self, name, mat, parent=None, far=False):
        import bpy
        import numpy as np

        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.points, [], self.faces, shade_flat=False)
        palette = mesh.color_attributes.new(name="Canopy", type="FLOAT_COLOR", domain="POINT")
        palette.data.foreach_set("color", np.asarray(self.colors, dtype="f").ravel())
        mesh.materials.append(mat)
        mesh.update()
        model = item(name, mesh, parent)
        if far:
            model.visible_diffuse = False
            model.visible_shadow = False
            model.visible_glossy = False
        return model


def leaf_material(name, far=False):
    import bpy

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    n = mat.node_tree.nodes
    link = mat.node_tree.links.new
    shade = n.get("Principled BSDF")
    pigment = n.new("ShaderNodeVertexColor")
    pigment.layer_name = "Canopy"
    pigment.location = (-700, 260)
    if far:
        n.remove(shade)
        em = n.new("ShaderNodeEmission")
        link(pigment.outputs["Color"], em.inputs[0])
        link(em.outputs[0], n.get("Material Output").inputs[0])
        mat.cycles.emission_sampling = "NONE"
        return mat

    shade.inputs["Roughness"].default_value = 0.30
    shade.inputs["Specular IOR Level"].default_value = 0.25
    tex = n.new("ShaderNodeTexNoise")
    tex.location = (-900, -50)
    tex.inputs["Scale"].default_value = 65
    tex.inputs["Detail"].default_value = 4
    bump = n.new("ShaderNodeBump")
    bump.location = (-360, -140)
    bump.inputs["Strength"].default_value = 0.32
    bump.inputs["Distance"].default_value = 0.00039
    link(tex.outputs[0], bump.inputs["Height"])
    tint = n.new("ShaderNodeValToRGB")
    tint.location = (-560, 330)
    ramp = tint.color_ramp
    ramp.elements[0].position = 0.235
    ramp.elements[0].color = (0.042, 0.078, 0.153, 1)
    ramp.elements[1].position = 0.73
    ramp.elements[1].color = (1.44, 1.21, 0.53, 1.0)
    link(tex.outputs[0], tint.inputs[0])
    stain = n.new("ShaderNodeMixRGB")
    stain.location = (-280, 370)
    stain.blend_type = "MULTIPLY"
    stain.inputs[0].default_value = 1.0
    link(tint.outputs[0], stain.inputs[2])
    link(pigment.outputs[0], stain.inputs[1])
    link(stain.outputs[0], shade.inputs["Base Color"])
    link(bump.outputs["Normal"], shade.inputs["Normal"])
    soft = n.new("ShaderNodeBsdfTranslucent")
    soft.location = (-80, 320)
    link(stain.outputs[0], soft.inputs[0])
    mix = n.new("ShaderNodeMixShader")
    mix.location = (315, 330)
    mix.inputs[0].default_value = 0.24
    link(shade.outputs[0], mix.inputs[1])
    link(soft.outputs[0], mix.inputs[2])
    link(mix.outputs[0], n.get("Material Output").inputs[0])
    return mat


def near(perch, rng, mat):
    from .leaf import petiole_end

    # Continue the rib through a bending stem. All local junctions move together.
    base, tangent = petiole_end()
    node = (-19, -169, -48)
    jade = (0.022, 0.057, 0.014)
    dark = (0.006, 0.026, 0.019)
    fresh = (0.092, 0.140, 0.026)
    stem = Foliage()
    stem.stem(
        [
            (-45, -195, -258),
            (-25, -183, -172),
            (-23, -176, -84),
            node,
            tuple(a + 10 * b for a, b in zip(base, tangent, strict=True)),
            base,
        ],
        2.1,
        (0.036, 0.092, 0.019),
    )
    stem.blade(node, (136, 37, 24), 32, (0.02, 0.23, 1), jade, rng, 28, 12)
    stem.blade(node, (-89, 68, -46), 21, (-0.3, 0.5, 1), dark, rng, 24, 12)
    stem.blade(node, (-94, -21, 73), 19, (0.55, 0.39, 1), jade, rng, 24, 12)
    stem.blade((-23, -176, -84), (88, 135, -10), 31, (0.61, 0.15, 1), fresh, rng, 21, 10)
    stem.model("Plant   /   petiole junction", mat, perch)
    arms = Foliage()
    arms.frond((-223, -93, -107), (281, 234, -15), 30, jade, rng, 14)
    arms.frond((184, -48, -92), (-178, -38, 46), 34, dark, rng)
    arms.frond((140, 123, -99), (-33, -229, 8), 48, jade, rng)
    arms.frond((99, 97, -130), (-180, 81, 58), 30, dark, rng, 13)
    arms.frond((181, -115, -111), (-45, 177, 198), 29, fresh, rng, 12)
    arms.frond((-17, 180, -176), (-91, -57, 148), 26, fresh, rng, 14)
    for p, d in (
        ((-158, -86, -148), (184, 157, 59)),
        ((208, 17, -143), (-143, -31, 74)),
        ((12, -241, -166), (124, 274, -4)),
        ((15, 248, -174), (-119, -210, 121)),
        ((211, 71, -124), (-91, -69, 145)),
        ((-130, 76, -155), (121, 157, 86)),
        ((-69, 76, -136), (-60, -73, 116)),
    ):
        arms.blade(
            p, d, rng.uniform(22, 45), (0.46, 0.12, 1), rng.choice((jade, dark)), rng, 20, 10
        )
    fronds = arms.model("Ground cover   /   ferns and wet leaves", mat)
    for f in range(-4, 247, 4):
        fronds.rotation_euler.y = radians(1.3 * sin(0.041 * f) + 0.67 * sin(0.063 * f - 0.27))
        fronds.rotation_euler.z = radians(
            1.12 * sin(0.058 * f) + 2.3 * sin((f - 83) * 0.113) * exp(-(((f - 83) / 23) ** 2))
        )
        fronds.keyframe_insert("rotation_euler", frame=f)
    blade = Foliage()
    blade.blade((0, 0, 0), (2, 2, 296), 18.6, (-1, 0.42, 0.01), (0.081, 0.159, 0.024), rng, 58, 14)
    passing = blade.model("Passing grass   /   wind", mat)
    passing.location = mm((-130, -99, -175))
    for f in range(-4, 245):
        yaw = -1.6 - 44 * flight.ramp(f, 69, 97) + 3.45 * flight.ramp(f, 96, 112)
        passing.rotation_euler.x = radians(yaw + 0.83 * sin(0.17 * f))
        passing.keyframe_insert("rotation_euler", index=0, frame=f)
    return passing


def canopy(rng):
    from mathutils import Vector

    palette = (
        (0.027, 0.155, 0.097),
        (0.093, 0.153, 0.016),
        (0.06, 0.254, 0.11),
        (0.011, 0.08, 0.078),
        (0.064, 0.151, 0.044),
    )
    trees = Foliage()
    # Thick cover on a slope under the macro set.
    for i in range(175):
        x, y, z = rng.uniform(-780, 780), rng.uniform(-810, 810), rng.uniform(-855, -420)
        for j in range(5):
            phi = tau * j / 5 + i * 0.89
            length = rng.uniform(100, 252)
            direction = (length * cos(phi), length * sin(phi), rng.uniform(-96, 106))
            soil = (0.092, 0.055, 0.018)
            col = rng.choice(palette if i % 5 else (soil,))
            trees.blade(
                (x, y, z),
                direction,
                length * rng.uniform(0.12, 0.31),
                (0.1, 0.4, 1),
                tuple(q * rng.uniform(0.09, 0.24) for q in col),
                rng,
                5,
                4,
            )
    for i in range(52):
        phi = rng.uniform(-2.32, 1.04)
        d = rng.uniform(580, 1720)
        x, y = d * cos(phi), d * sin(phi)
        trees.stem(
            [(x + u * 65, y + u * 123, -412 + u * 1761) for u in (0, 0.3, 0.7, 1)],
            rng.uniform(17, 104),
            rng.choice(((0.011, 0.018, 0.012), (0.043, 0.031, 0.012))),
        )
    for i in range(204):
        phi = rng.uniform(-2.3, 1.33)
        d = rng.uniform(424, 1380)
        base = Vector((d * cos(phi), d * sin(phi), rng.uniform(-676, 516)))
        tint = rng.choice(palette)
        gain = rng.uniform(0.08, 0.71) if i % 6 else rng.uniform(0.9, 2.1)
        for j in range(5):
            turn = tau * j / 5 + i * 0.235
            length = rng.uniform(0.084, 0.36) * d
            v = Vector((cos(turn) * length, sin(turn) * length, rng.uniform(-0.7, 0.6) * length))
            col = tuple(c * gain * rng.uniform(0.65, 1.07) for c in tint)
            trees.blade(base, v, 0.23 * length, (0.06, 0.7, 1), col, rng, 5, 4)
    # Broken sun through the remote canopy. Finite world positions preserve parallax.
    for i in range(54):
        phi = rng.uniform(-1.95, 0.92)
        d = rng.uniform(492, 774)
        x, y = d * cos(phi), d * sin(phi)
        z = rng.uniform(-368, 336)
        heat = rng.choice(((1, 0.71, 0.34), (0.86, 1, 0.71), (0.37, 0.81, 0.68)))
        light = 10 ** rng.uniform(-0.55, 1.18)
        for j in range(rng.randint(4, 19)):
            spread = rng.uniform(12, 91)
            p = (x + rng.gauss(0, spread), y + rng.gauss(0, spread), z + rng.gauss(0, spread))
            size = rng.uniform(1.5, 15)
            color = tuple(light * rng.uniform(0.8, 1.12) * c for c in heat)
            trees.blade(
                p,
                (size * 0.31, rng.uniform(-1, 1) * size, size),
                size * 0.4,
                (0.8, -0.4, 0.12),
                color,
                rng,
                3,
                2,
            )
    return trees.model(
        "Canopy   /   morning radiance", leaf_material("Distant boughs", True), far=True
    )


def build(perch):
    rng = Random(208314)
    canopy(rng)
    return near(perch, rng, leaf_material("Foliage   /   wet jade"))
