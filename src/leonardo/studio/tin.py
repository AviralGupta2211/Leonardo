"""Stationary shaving soap study. Profiles are in mm, object coordinates in metres.

Importable directly from the worker directory. Only build() needs Blender.
"""

from math import cos, exp, radians, sin, tau

_SEGMENTS = 320
_FLOOR = 1.45
_FILL = 22.7


def _arc(r, z, radius, start, end, steps=8):
    for i in range(steps + 1):
        a = radians(start + (end - start) * i / steps)
        yield r + radius * cos(a), z + radius * sin(a)


def _lathe(profile):
    """Follow the section from lower pole to upper pole, winding outwards.

    A callable height in the section samples the soap surface around the ring.
    Share the seam and collapse each pole to a single vertex.
    """
    angles = (tau * i / _SEGMENTS for i in range(_SEGMENTS))
    circle = [(a, cos(a), sin(a)) for a in angles]
    vertices, faces = [], []
    previous = []
    for r, height in profile:
        ring = []
        for angle, x, y in circle if r else circle[:1]:
            z = height(r, angle) if callable(height) else height
            ring.append(len(vertices))
            vertices.append((r * x / 1000, r * y / 1000, z / 1000))
        if previous:
            for i in range(_SEGMENTS):
                j = (i + 1) % _SEGMENTS
                if len(previous) == 1:
                    faces.append((previous[0], ring[j], ring[i]))
                elif len(ring) == 1:
                    faces.append((previous[i], previous[j], ring[0]))
                else:
                    faces.append((previous[i], previous[j], ring[j], ring[i]))
        previous = ring
    return vertices, faces


def _tin():
    return _lathe(
        [
            (0, 0.55),
            (44.5, 0.55),
            (45.5, 0.50),
            (46.6, 0.14),
            (47.3, 0),
            *_arc(51.8, 1.2, 1.2, -90, 60, 10),
            (52.23, 2.50),
            (52.2, 2.8),
            (52.2, 23.45),
            (52.16, 23.85),
            (51.97, 24.35),
            (51.96, 24.73),
            # Rolled mouth with an undercut, then back down the inside wall.
            *_arc(51.5, 26.5, 1.5, -60, 240, 20),
            (51.16, 24.9),
            (51.34, 24.55),
            (51.4, 24.2),
            *_arc(49.4, _FLOOR + 2, 2, 0, -90),
            (48, _FLOOR),
            (0, _FLOOR),
        ]
    )


def _turned_face(r):
    # Shallow tool marks of varying pitch on a nearly flat stamped panel.
    # The envelope dies away at the axis and where the panel meets the bead.
    grain = (
        0.0026 * sin(tau * r / 0.94 + 0.64 * sin(1.7 * r))
        + 0.0013 * sin(tau * r / 0.71)
        + 0.0021 * sin(tau * r / 1.73 + 0.9 * sin(0.56 * r))
    )
    return 11.99 - 0.075 * (r / 47.5) ** 2 + grain * min(1, r, 47.5 - r)


def _lid():
    # Hollow underneath. The hem rests on the wood, the upper roll reaches 12 mm.
    radii = (i * 47.5 / 280 for i in range(280, -1, -1))
    return _lathe(
        [
            (0, 11.25),
            (46.8, 11.20),
            (47.7, 11.14),
            (48.8, 10.66),
            (49.4, 10.66),
            (50.3, 11.10),
            (50.8, 11.12),
            (51.3, 10.94),
            (51.62, 10.5),
            (51.65, 10.12),
            (51.65, 2.45),
            (51.55, 2.20),
            *_arc(51.9, 1.1, 1.1, 120, 360, 16),
            (52.94, 1.5),
            (52.53, 2.23),
            (52.42, 2.65),
            (52.42, 9.1),
            *_arc(51.65, 10.65, 1.35, -45, 90, 12),
            (50.75, 12),
            (50.34, 11.94),
            (49.97, 11.77),
            (49.55, 11.47),
            (49.28, 11.36),
            (49.0, 11.34),
            (48.72, 11.40),
            (48.24, 11.75),
            (47.9, 11.88),
            *((r, _turned_face(r)) for r in radii),
        ]
    )


def _smooth(x):
    t = min(1.0, max(0.0, x))
    return t * t * (3 - 2 * t)


def _soap_height(r, angle):
    """One continuous, asymmetric fold with a curled centre and feathered tail."""
    core = _smooth(r / 4.8)
    edge = _smooth((46 - r) / 8.5)
    # Vary the draw of the blade slightly over three turns. Keep the phase
    # periodic in angle so the surface and its slope agree across the seam.
    phase = tau * r / 13.4 - angle + 0.55 + 0.22 * sin(0.33 * r)
    phase += core * (0.24 * sin(angle + 0.11 * r) + 0.09 * cos(2 * angle - 0.17 * r))
    fold = phase + 0.37 * (1 - cos(phase))
    shoulder = (1 + cos(fold)) / 2
    crest = shoulder**2 * (0.58 + 0.42 * shoulder**3)
    lift = 3.85 + 0.24 * sin(2 * angle + 0.22 * r) + 0.18 * cos(0.45 * r)
    # A few fine drag lines catch grazing light on the steep side of the fold.
    lines = 0.045 * sin(6 * phase + 0.12 * r) + 0.023 * sin(10 * phase)
    curl = 2.6 * exp(-((r / 3.8) ** 2))
    return _FILL + edge * (curl + core * (lift * crest + shoulder * lines))


def _soap():
    # A shallow concavity leaves annular contact on the flat floor of the tin.
    return _lathe(
        [
            (0, _FLOOR + 0.15),
            (44, _FLOOR + 0.15),
            (46, _FLOOR + 0.04),
            *_arc(46.9, _FLOOR + 2, 2, -90, 0),
            *_arc(46.1, _FILL - 2.8, 2.8, 0, 90, 12),
            *((i * 0.23, _soap_height) for i in range(200, -1, -1)),
        ]
    )


def _material(bpy, name, color, roughness):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    inputs = mat.node_tree.nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = (*color, 1)
    inputs["Roughness"].default_value = roughness
    return mat, inputs


def _node(tree, kind, x, y):
    node = tree.nodes.new("ShaderNode" + kind)
    node.location = (x, y)
    return node


def _bump(tree, signal, inputs, strength, distance):
    bump = _node(tree, "Bump", -470, -310)
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    tree.links.new(signal, bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], inputs["Normal"])


def _aluminum(bpy, turned=False):
    mat, inputs = _material(bpy, "Spun aluminum", (0.90, 0.915, 0.925), 0.225)
    inputs["Metallic"].default_value = 1.0
    anisotropy = inputs.get("Anisotropic IOR Level")
    if anisotropy is None:
        anisotropy = inputs["Anisotropic"]
    anisotropy.default_value = 0.66
    tree = mat.node_tree
    link = tree.links.new
    # Circumferential scratches. Rotate the wide axis of the lobe across them.
    tangent = _node(tree, "Tangent", -470, -610)
    tangent.direction_type = "RADIAL"
    tangent.axis = "Z"
    link(tangent.outputs["Tangent"], inputs["Tangent"])
    inputs["Anisotropic Rotation"].default_value = 0.25

    # Sample finer grain by local XY radius, independent of panel depth,
    # world position and the moving light. No painted specular streak.
    coord = _node(tree, "TexCoord", -1570, 100)
    xy = _node(tree, "VectorMath", -1360, 100)
    xy.operation = "MULTIPLY"
    xy.inputs[1].default_value = (1, 1, 0)
    link(coord.outputs["Object"], xy.inputs[0])
    radius = _node(tree, "VectorMath", -1140, 100)
    radius.operation = "LENGTH"
    link(xy.outputs["Vector"], radius.inputs[0])
    grain = _node(tree, "TexNoise", -900, 100)
    grain.noise_dimensions = "1D"
    grain.inputs["Scale"].default_value = 1450
    grain.inputs["Detail"].default_value = 1.5
    link(radius.outputs["Value"], grain.inputs["W"])
    rough = _node(tree, "Math", -470, 90)
    rough.operation = "MULTIPLY_ADD"
    rough.inputs[1].default_value = 0.09
    rough.inputs[2].default_value = 0.18
    link(grain.outputs["Fac"], rough.inputs[0])
    link(rough.outputs[0], inputs["Roughness"])
    if turned:
        # Variation from pass to pass of a turning tool. Broader wear bands
        # survive pixel integration while the finer profile stays in the mesh.
        grain.inputs["Scale"].default_value = 710
        rough.inputs[1].default_value = 0.24
        rough.inputs[2].default_value = 0.115
        reflectance = _node(tree, "ValToRGB", -550, 410)
        dark, light = reflectance.color_ramp.elements
        dark.position, dark.color = 0.26, (0.47, 0.49, 0.51, 1)
        light.position, light.color = 0.74, (0.94, 0.96, 0.985, 1)
        link(grain.outputs["Fac"], reflectance.inputs[0])
        link(reflectance.outputs["Color"], inputs["Base Color"])
        _bump(tree, grain.outputs["Fac"], inputs, 0.7, 0.000065)
    else:
        _bump(tree, grain.outputs["Fac"], inputs, 0.32, 0.000012)
    return mat


def _mint(bpy):
    mat, inputs = _material(bpy, "Whipped mint", (0.32, 0.68, 0.445), 0.39)
    inputs["IOR"].default_value = 1.46
    inputs["Subsurface Weight"].default_value = 0.14
    inputs["Subsurface Radius"].default_value = (1.0, 0.86, 0.65)
    inputs["Subsurface Scale"].default_value = 0.0011
    tree = mat.node_tree
    coord = _node(tree, "TexCoord", -1130, 50)
    mottling = _node(tree, "TexNoise", -900, 100)
    mottling.inputs["Scale"].default_value = 85
    mottling.inputs["Detail"].default_value = 3
    tree.links.new(coord.outputs["Object"], mottling.inputs["Vector"])
    tint = _node(tree, "ValToRGB", -570, 140)
    tint.color_ramp.elements[0].color = (0.255, 0.61, 0.39, 1)
    tint.color_ramp.elements[1].color = (0.385, 0.75, 0.50, 1)
    tree.links.new(mottling.outputs["Fac"], tint.inputs["Fac"])
    tree.links.new(tint.outputs["Color"], inputs["Base Color"])
    pores = _node(tree, "TexNoise", -900, -300)
    pores.inputs["Scale"].default_value = 1850
    pores.inputs["Detail"].default_value = 2
    tree.links.new(coord.outputs["Object"], pores.inputs["Vector"])
    _bump(tree, pores.outputs["Fac"], inputs, 0.19, 0.00005)
    return mat


def build(scene, *, turned=False):
    """Link and return the open tin, its soap and the face-up lid."""
    import bpy

    metal = _aluminum(bpy, turned)
    objects = []
    for name, x, geometry, material in (
        ("Hero.Tin", -0.058, _tin, metal),
        ("Hero.Soap", -0.058, _soap, _mint(bpy)),
        ("Hero.Lid", 0.058, _lid, metal),
    ):
        mesh = bpy.data.meshes.new(name)
        vertices, faces = geometry()
        mesh.from_pydata(vertices, [], faces, shade_flat=False)
        mesh.materials.append(material)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        obj.location = (x, 0, 0)
        scene.collection.objects.link(obj)
        objects.append(obj)
    return objects
