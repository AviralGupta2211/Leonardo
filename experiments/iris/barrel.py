"""The IRIS prime. Original numerically turned optics and barrel in millimetres."""

import math
from math import cos, pi, radians, sin, tau

import bpy
from diaphragm import build_iris
from mathutils import Matrix, Vector


def attach(name, data=None, parent=None):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    if data is None:
        obj.empty_display_size = 4
    return obj


def metal(name, rgb, rough, metallic=0.85, grain=0.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = rough
    if grain:
        space = nodes.new("ShaderNodeTexCoord")
        space.location = (-930, -220)
        noise = nodes.new("ShaderNodeTexNoise")
        noise.location = (-700, -220)
        noise.inputs["Scale"].default_value = 6.0
        noise.inputs["Detail"].default_value = 2.0
        links.new(space.outputs["Object"], noise.inputs["Vector"])
        bump = nodes.new("ShaderNodeBump")
        bump.location = (-410, -240)
        bump.inputs["Strength"].default_value = grain
        bump.inputs["Distance"].default_value = 0.000024
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return mat


def coating(name, tint, strength):
    """Art-directed thin-film reflection over a clear ray. No refractive caustics."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    clear = nodes.new("ShaderNodeBsdfTransparent")
    sheen = nodes.new("ShaderNodeBsdfAnisotropic")
    sheen.inputs["Color"].default_value = (*tint, 1)
    sheen.inputs["Roughness"].default_value = 0.103
    mix = nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = strength
    out = nodes.new("ShaderNodeOutputMaterial")
    clear.location, sheen.location, mix.location = (-600, 200), (-600, 0), (-250, 80)
    links.new(clear.outputs[0], mix.inputs[1])
    links.new(sheen.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def mesh(name, parent, verts, faces, material):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(material)
    data.update()
    return attach(name, data, parent)


def turn(parent, mat, name, path, count=320, *, closed=True, ridges=0.0):
    """Turn an (r,z) section, winding from the outer wall up to the front face."""
    verts, faces = [], []
    for j, (r, z) in enumerate(path):
        for i in range(count):
            a = tau * i / count
            # One shallow facet, one deep valley and a polished shoulder on each rib.
            cut = (0, 0.06, 0.28, 0.89, 1, 0.89, 0.28, 0.06)[i % 8] if ridges and r > 38 else 0
            radius = r - cut * ridges
            verts.append((radius * cos(a), radius * sin(a), z))
            if j or closed:
                a0, a1 = (j - 1) % len(path) * count, j * count
                k = (i + 1) % count
                faces.append((a0 + i, a0 + k, a1 + k, a1 + i))
    obj = mesh(name, parent, verts, faces, mat)
    obj.data.shade_smooth()
    if closed:
        obj.data.set_sharp_from_angle(angle=radians(32))
    return obj


def ring(parent, material, name, r, inner, bottom, top, b=0.10, *, flutes=0):
    """A real annulus. Quarter circle returns on the four edges."""
    b = min(b, (top - bottom) * 0.48, (r - inner) * 0.48)
    path = []
    for dr, dz, corner in (
        (r - b, top - b, 0),
        (inner + b, top - b, 1),
        (inner + b, bottom + b, 2),
        (r - b, bottom + b, 3),
    ):
        for i in range(4):
            a = pi / 2 * (corner + i / 3)
            path.append((dr + b * cos(a), dz + b * sin(a)))
    return turn(parent, material, name, path, flutes * 8 or 320, ridges=0.56 if flutes else 0)


def inscription(parent, mat, body, r, z, phi, size, tracking, *, face=False, reverse=False):
    """Place each enamel glyph tangentially on the rim or along the barrel."""
    # Bfont travels with the Blender project.
    advances = [tracking * (0.52 if c in "I1i.l " else (1.27 if c == "m" else 1)) for c in body]
    offset = -sum(advances) / 2
    sign = -1 if face and not reverse else 1
    for letter, w in zip(body, advances, strict=True):
        a = radians(phi) + sign * (offset + w / 2) / r
        offset += w
        if letter == " ":
            continue
        data = bpy.data.curves.new(body, "FONT")
        data.body = letter
        data.align_x = "CENTER"
        data.align_y = "CENTER"
        data.size = size
        data.extrude = 0.013
        data.bevel_depth = 0.007
        data.bevel_resolution = 2
        data.resolution_u = 6
        data.materials.append(mat)
        obj = attach(body, data, parent)
        obj.location = (r * sin(a), -r * cos(a), z)
        obj.rotation_euler = (0 if face else pi / 2, 0, a + (pi if face and not reverse else 0))


def ticks(parent, mat, r, z, marks):
    vertices, faces = [], []
    for degrees, width, height in marks:
        # A slightly proud ceramic inlay, bounded away from the moving ring.
        a = radians(degrees)
        k = len(vertices)
        for rad in (r - 0.02, r + 0.034):
            for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                b = a + x * width / (2 * rad)
                vertices.append((rad * sin(b), -rad * cos(b), z + y * height / 2))
        for face in (
            (4, 5, 6, 7),
            (0, 3, 2, 1),
            (0, 1, 5, 4),
            (1, 2, 6, 5),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
        ):
            faces.append(tuple(i + k for i in face))
    mesh("Graduations", parent, vertices, faces, mat)


def spot(parent, mat, r, z, phi, size):
    obj = ring(parent, mat, "Datum", size, 0.001, 0, 0.09, 0.037)
    a = radians(phi)
    obj.location = ((r - 0.03) * sin(a), -(r - 0.03) * cos(a), z)
    obj.rotation_euler = (pi / 2, 0, a)


def travel(node, keys):
    for f, d in keys:
        node.rotation_euler.z = radians(d)
        node.keyframe_insert("rotation_euler", index=2, frame=f)


def assembly():
    prime = attach("IRIS   /   50 mm    •    front +Z")
    prime.scale = (0.001,) * 3
    ink = metal("Black zirconium", (0.020, 0.023, 0.028), 0.298, 0.79, 0.21)
    oxide = metal("Graphite anodized", (0.028, 0.031, 0.038), 0.34, 0.81, 0.21)
    grooves = metal("Knurl   /   satin", (0.023, 0.027, 0.035), 0.29, 0.73, 0.32)
    velvet = metal("Baffle flocking", (0.007, 0.009, 0.013), 0.55, 0.1)
    steel = metal("Burnished nickel", (0.48, 0.50, 0.53), 0.22, 0.97, 0.045)
    blue = metal("Gunmetal", (0.17, 0.20, 0.24), 0.25, 0.9, 0.14)
    copper = metal("Brushed copper", (0.80, 0.26, 0.069), 0.245, 0.88, 0.14)
    orange = metal("Vermilion ceramic", (0.92, 0.13, 0.018), 0.32, 0.14)
    ivory = metal("Silk enamel", (0.85, 0.851, 0.818), 0.32, 0.16)
    grey = metal("Secondary paint", (0.40, 0.46, 0.54), 0.37, 0.24)

    rim = attach("01   /   Filter and engraving", parent=prime)
    ring(rim, ink, "Filter rim", 37.9, 35.45, 13.65, 24, 0.42)
    ring(rim, steel, "Scribed silver edge", 37.921, 37.7, 21.85, 22.04, 0.035)
    ring(rim, oxide, "Nameplate", 35.53, 25.35, 15, 22.25, 0.29)
    for i in range(5):
        ring(rim, ink, "Screw thread", 35.58, 35.24, 22.28 + i * 0.29, 22.45 + i * 0.29, 0.08)
    ring(rim, ink, "Optical retaining ring", 25.65, 23.32, 13, 21.86, 0.32)
    for i in range(7):
        ring(rim, oxide, "Light trap", 23.38, 23.00, 14.8 + i * 0.92, 15.2 + i * 0.92, 0.16)
    for r in (25.96, 26.46, 34.62):
        ring(rim, ink, "Facing line", r + 0.10, r - 0.10, 22.18, 22.29, 0.04)
    inscription(rim, ivory, "I R I S", 30.45, 22.26, 180, 5.7, 4.1, face=True)
    inscription(rim, ivory, "50 mm    1:1.8", 30.4, 22.26, 0, 3.5, 2.5, face=True, reverse=True)
    inscription(rim, grey, "ASPHERICAL", 30.4, 22.26, 91, 2.35, 1.73, face=True)
    inscription(rim, grey, "No.  018752", 30.4, 22.26, -91, 2.35, 1.73, face=True)
    ring(rim, copper, "Copper witness", 38.03, 35.41, 12.05, 13.47, 0.13)
    ring(rim, ink, "Isolation recess", 37.43, 34.4, 10.8, 14.95, 0.16)
    inscription(rim, ivory, "I R I S", 37.91, 17.7, 3, 4.65, 3.5)
    inscription(rim, grey, "50 mm   F1.8", 37.91, 17.7, 59, 3.0, 2.05)
    spot(rim, orange, 37.91, 17.7, -18, 0.86)

    focus = attach("02   /   Helicoid", parent=prime)
    travel(focus, [(1, -39), (71, -39), (108, 0), (310, 0)])
    ring(focus, grooves, "Focus rails   /   156", 39.72, 36.78, -5.66, 11.43, 0.69, flutes=156)
    ring(focus, ink, "Focus scale", 39.12, 36.66, -13.76, -5.7, 0.35)
    ring(focus, blue, "Polished shoulder", 38.97, 36.65, -5.95, -5.59, 0.095)
    ring(prime, velvet, "Main tube", 36.82, 32.82, -32.4, 15.7, 0.15)
    for a, val in (
        (-65, "0.45"),
        (-45, "0.6"),
        (-29, "0.8"),
        (-14, "1"),
        (0, "1.5"),
        (14, "2"),
        (29, "3"),
        (44, "5"),
        (60, "10"),
        (89, "m"),
    ):
        inscription(focus, ivory, val, 39.13, -9, a, 3.53, 2.36)
    data = bpy.data.curves.new("Infinity", "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = 0.128
    data.bevel_resolution = 3
    line = data.splines.new("POLY")
    line.points.add(63)
    for j, pt in enumerate(line.points):
        theta = tau * j / 64
        a = radians(76) + 1.49 * sin(theta) / 39.12
        pt.co = (39.14 * sin(a), -39.14 * cos(a), -9 + 0.74 * sin(theta * 2), 1)
    line.use_cyclic_u = True
    data.materials.append(ivory)
    attach("Infinity", data, focus)
    ticks(
        focus,
        ivory,
        39.12,
        -12.14,
        [(a, 0.18, 1.82) for a in (-65, -45, -29, -14, 0, 14, 29, 44, 60, 76)],
    )
    ticks(
        focus,
        grey,
        39.12,
        -12.49,
        [
            (a, 0.115, 0.94)
            for a in (-39, -34, -24, -19, -10, -5, 5, 10, 19, 24, 34, 39, 49, 54, 65, 70)
        ],
    )

    index = attach("03   /   Depth scale", parent=prime)
    ring(index, oxide, "Index", 38.85, 35.92, -21.46, -14.04, 0.37)
    ticks(index, orange, 38.85, -17.65, [(0, 0.51, 5.75)])
    for sign in (1, -1):
        for a, s in ((5, "4"), (11, "8"), (18, "16")):
            ticks(index, ivory, 38.85, -15.9, [(sign * a, 0.19, 2.27)])
            inscription(index, ivory, s, 38.86, -18.9, sign * a, 2.65, 1.79)
    inscription(index, grey, "C I N E", 38.86, -17.5, -43, 3.05, 2.07)
    inscription(index, ivory, "50", 38.86, -17.65, 46, 6.75, 4.04)

    lock = attach("04   /   Bayonet lock", parent=prime)
    travel(lock, [(1, 34), (218, 34), (249, 0), (360, 0)])
    ring(lock, ink, "Sliding collar", 38.46, 35.44, -27.6, -21.8, 0.29)
    ring(lock, grooves, "Grip   /   120", 39.01, 36.1, -30.78, -27.6, 0.39, flutes=120)
    ring(lock, copper, "Locator bezel", 38.48, 36, -22.73, -21.88, 0.18)
    spot(lock, steel, 38.47, -24.92, 0, 1.53)
    spot(lock, orange, 38.56, -24.92, 0, 1.26)
    inscription(lock, ivory, "LOCK", 38.47, -24.83, -12, 2.52, 1.92)
    ring(prime, ink, "Skirt", 37.56, 30.88, -35.54, -30.86, 0.53)
    ring(prime, steel, "Skirt stripe", 37.58, 36.2, -33.72, -33.29, 0.11)
    ring(prime, blue, "Flange", 35.56, 29.7, -37.38, -35.41, 0.42)
    ring(prime, steel, "Bayonet", 33.19, 27.2, -41.86, -37.38, 0.36)
    ring(prime, ink, "Rear mount", 30.5, 18, -42.0, -40.10, 0.17)
    for i in range(6):
        spot(prime, blue, 37.5, -32.25, 30 + 60 * i, 0.86)
        spot(prime, ink, 37.6, -32.25, 30 + 60 * i, 0.39)

    optic = attach("05   /   Optical group", parent=prime)
    ring(optic, velvet, "Rear black", 32.9, 0.001, -40.12, -39.38, 0.2)
    ring(optic, velvet, "Sleeve", 33.04, 19.85, -39.94, -1.05, 0.37)
    ring(optic, ink, "Baffle", 33.03, 19.88, 1.15, 6.60, 0.24)
    turn(optic, ink, "Cone", [(33, 6.4), (33, 13.5), (23.5, 13.5), (19.88, 6.5)])
    for i in range(9):
        z = 6.55 + i * 0.74
        r = 20 + i * 0.376
        ring(optic, oxide, "Anti flare", r + 0.49, r - 0.13, z, z + 0.45, 0.15)
    for i in range(6):
        ring(optic, ink, "Trap", 20, 17 + i * 0.41, -6 + i * 0.77, -5.72 + i * 0.77)
    for z, rad, sag, tone, power in (
        (13.8, 23.4, 6, (0.024, 0.41, 0.68), 0.034),
        (7.1, 20.1, 3, (0.32, 0.085, 0.71), 0.029),
        (-15, 19.75, 7, (0.17, 0.065, 0.053), 0.05),
    ):
        radius = (rad * rad + sag * sag) / (2 * sag)
        path = []
        for i in range(49):
            r = max(0.0004, rad * (1 - i / 48))
            path.append((r, z + sag - radius + math.sqrt(radius**2 - r**2)))
        turn(optic, coating("AR mask", tone, power), "Crown", path, closed=False)
    pupil = metal("Exit pupil", (0.004, 0.009, 0.012), 0.42, 0.20)
    ring(optic, pupil, "Rear element", 19.9, 0.001, -18, -16)
    blade = metal("Blued spring steel", (0.063, 0.073, 0.098), 0.33, 0.74, 0.26)
    build_iris(attach("06   /   Nine leaf iris", parent=prime), blade, blue)
    return prime


def mm(p):
    return Vector(p) * 0.001


def rotation(back, roll=0):
    z = back.normalized()
    x = Vector((0, 0, 1)).cross(z).normalized()
    if x.length < 0.9:
        raise ValueError("ambiguous roll")
    return (
        Matrix((x, z.cross(x), z)).transposed().to_quaternion()
        @ Matrix.Rotation(radians(roll), 3, "Z").to_quaternion()
    )


def box(name, rgb, power, size, keys, roll=0, aim=(0, 0, 0)):
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.shape = "RECTANGLE"
    lamp.size, lamp.size_y = size[0] * 0.001, size[1] * 0.001
    lamp.color = rgb
    obj = attach(name, lamp)
    obj.rotation_mode = "QUATERNION"
    previous = None
    for frame, position, level in keys:
        obj.location = mm(position)
        angle = rotation(obj.location - mm(aim), roll)
        if previous is not None and previous.dot(angle) < 0:
            angle.negate()
        previous = angle
        obj.rotation_quaternion = angle
        lamp.energy = level * power
        if len(keys) > 1:
            for field in ("location", "rotation_quaternion"):
                obj.keyframe_insert(field, frame=frame)
            lamp.keyframe_insert("energy", frame=frame)
    return obj


def studio(scene):
    world = scene.world = bpy.data.worlds.new("Night studio")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.22, 0.26, 0.34, 1)
    bg.inputs[1].default_value = 0.28
    table = metal("Graphite sweep", (0.013, 0.022, 0.040), 0.44, 0.78, 0.09)
    mesh(
        "Stage",
        None,
        [(x, y, -0.04201) for x, y in ((-3, -3), (3, -3), (3, 3), (-3, 3))],
        [(0, 1, 2, 3)],
        table,
    )
    cold = (0.42, 0.70, 1)
    warm = (1, 0.45, 0.18)
    white = (1, 0.96, 0.94)
    box(
        "Key   /   overhead", white, 0.68, (98, 60), [(1, (-87, -71, 152), 1)], -14
    ).data.shape = "ELLIPSE"
    box("Book light   /   rim", cold, 1.74, (47, 185), [(1, (-122, 65, 68), 1)])
    box("Amber kick", warm, 0.68, (17, 125), [(1, (111, 28, 53), 1)], 14)
    box("Sky   /   reflection", cold, 0.67, (91, 23), [(1, (85, 119, 106), 1)], 17)
    box("Face   /   bounce", cold, 0.38, (78, 85), [(1, (86, -112, 33), 1)])
    box("Soft return", white, 0.46, (24, 111), [(1, (-83, -114, 6), 1)], -6)
    box("Mount kicker", cold, 0.12, (64, 13), [(1, (58, -113, -32), 1)], 0, (0, 0, -29))
    box(
        "Coating   /   rake",
        (0.45, 0.74, 1),
        0.22,
        (138, 47),
        [
            (268, (-115, 164, 106), 0),
            (278, (-114, 164, 107), 0.93),
            (322, (-34, 159, 112), 1),
            (360, (41, 173, 134), 0.85),
        ],
        29,
        (0, 0, 19),
    ).data.shape = "ELLIPSE"
    box(
        "Strip   /   clock",
        white,
        0.42,
        (13, 110),
        [
            (1, (-137, 143, 88), 0.29),
            (53, (103, 102, 119), 0.74),
            (61, (110, 55, 76), 0.70),
            (126, (-99, 82, 76), 0.56),
            (142, (-72, 60, 162), 0.63),
            (189, (62, 63, 166), 0.68),
            (214, (-116, -44, 45), 0.7),
            (270, (69, -127, 70), 0.92),
            (284, (117, -32, 54), 0.78),
            (360, (77, -86, 64), 0.67),
        ],
        -19,
    )
