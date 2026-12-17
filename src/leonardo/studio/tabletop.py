"""A potter's table in metres, with the tabletop at Z=0.

Unstyled plans keep the original dressed set, shared glaze and camera.
With art direction, give each assembly its own glaze and a clear silhouette
on an open table. Move the Assembly empties to adjust spacing after the build.
The camera rig and lighting live in film.py. No brief text is read here.
"""

import random
from math import cos, pi, radians, sin, tau

if __package__:
    from .pigment import rgb
else:  # film.py imports the worker modules directly.
    from pigment import rgb

_COFFEE_Z = 0.0954
_STEAM_HEIGHT = 0.102

PALETTE = {
    "default": (0.055, 0.205, 0.185),
    "amber": (0.42, 0.14, 0.025),
    "blue": (0.035, 0.115, 0.26),
    "green": (0.058, 0.235, 0.11),
    "red": (0.37, 0.036, 0.017),
    "white": (0.84, 0.78, 0.65),
    "black": (0.012, 0.014, 0.018),
}


def material(name, color, roughness=0.38, metal=0.0):
    import bpy

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    return mat


def shader(mat):
    return mat.node_tree.nodes.get("Principled BSDF")


def texture(mat, kind, x=-700, y=0):
    node = mat.node_tree.nodes.new("ShaderNode" + kind)
    node.location = (x, y)
    return node


def relief(mat, signal, strength, depth):
    bump = texture(mat, "Bump", -240, -240)
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = depth
    mat.node_tree.links.new(signal, bump.inputs["Height"])
    mat.node_tree.links.new(bump.outputs[0], shader(mat).inputs["Normal"])


def finish(mat, scale, low, high, depth, grain=(1, 1, 1), fleck=False):
    link = mat.node_tree.links.new
    coords = texture(mat, "TexCoord", -1320)
    stretch = texture(mat, "VectorMath", -1120)
    stretch.operation = "MULTIPLY"
    stretch.inputs[1].default_value = grain
    link(coords.outputs["Object"], stretch.inputs[0])
    noise = texture(mat, "TexNoise", -900)
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 4
    noise.inputs["Roughness"].default_value = 0.67
    link(stretch.outputs[0], noise.inputs[0])
    return _tint(mat, noise.outputs["Fac"], low, high, depth, fleck)


def _tint(mat, signal, low, high, depth, fleck=False):
    link = mat.node_tree.links.new
    ramp = texture(mat, "ValToRGB", -530)
    r = ramp.color_ramp
    r.elements[0].position, r.elements[1].position = 0.24, 0.84
    r.elements[0].color, r.elements[1].color = (*low, 1), (*high, 1)
    if fleck:
        r.elements.new(0.74).color = (*high, 1)
        r.elements.new(0.77).color = (0.023, 0.012, 0.006, 1)
        r.elements[3].color = (0.014, 0.009, 0.005, 1)
    link(signal, ramp.inputs[0])
    link(ramp.outputs[0], shader(mat).inputs["Base Color"])
    relief(mat, signal, 0.24, depth)
    return mat


def mesh(name, verts, faces, mat, smooth=True):
    import bpy

    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    data.materials.append(mat)
    for poly in data.polygons:
        poly.use_smooth = smooth
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def turn(name, xy, profile, mat, ribs=0, detail=192):
    # Trace the exterior from the base up, then the interior back down.
    verts, faces = [], []
    previous = None
    for radius, z in profile:
        ring = []
        for i in range(detail if radius else 1):
            a = tau * i / detail
            r = radius * (1 + (0.008 * cos(ribs * a) if ribs else 0))
            ring.append(len(verts))
            verts.append((r * cos(a), r * sin(a), z))
        if previous is not None:
            for i in range(detail):
                j = (i + 1) % detail
                if len(previous) == 1:
                    faces.append((previous[0], ring[j], ring[i]))
                elif len(ring) == 1:
                    faces.append((previous[i], previous[j], ring[0]))
                else:
                    faces.append((previous[i], previous[j], ring[j], ring[i]))
        previous = ring
    obj = mesh(name, verts, faces, mat)
    obj.location.xy = xy
    return obj


def tube(name, points, radius, mat):
    import bpy

    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.resolution_u = 16
    data.bevel_depth = radius
    data.bevel_resolution = 6
    data.use_fill_caps = True
    data.materials.append(mat)
    curve = data.splines.new("BEZIER")
    curve.bezier_points.add(len(points) - 1)
    for b, p in zip(curve.bezier_points, points):
        b.co = p[:3]
        b.handle_left_type = b.handle_right_type = "AUTO"
        b.radius = p[3] if len(p) == 4 else 1
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def trim(xy, r, z, mat, width=0.001):
    import bpy

    bpy.ops.mesh.primitive_torus_add(
        location=(*xy, z), major_radius=r, minor_radius=width, major_segments=128, minor_segments=10
    )
    obj = bpy.context.object
    obj.name = "Burnished edge"
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()


def vessel(kind, xy, glaze, clay, bronze, coffee, glass):
    x, y = xy
    if kind == "bottle":
        profile = [
            (0, 0),
            (0.041, 0),
            (0.048, 0.003),
            (0.05, 0.007),
            (0.05, 0.101),
            (0.049, 0.106),
            (0.045, 0.11),
            (0.017, 0.119),
            (0.015, 0.122),
            (0.015, 0.139),
            (0.011, 0.139),
            (0.011, 0.117),
            (0.043, 0.103),
            (0.044, 0.014),
            (0, 0.014),
        ]
        turn("Hero.Bottle", xy, profile, glass, 48)
        turn(
            "Hero.Atomizer",
            xy,
            [
                (0, 0.122),
                (0.018, 0.122),
                (0.019, 0.125),
                (0.019, 0.15),
                (0.017, 0.153),
                (0.011, 0.153),
                (0.011, 0.165),
                (0, 0.165),
            ],
            bronze,
        )
        turn(
            "Hero.Stopper",
            xy,
            [(0, 0.157), (0.025, 0.157), (0.026, 0.16), (0.026, 0.191), (0.024, 0.194), (0, 0.194)],
            glaze,
        )
        trim(xy, 0.0258, 0.163, bronze)
        return 0.194
    if kind == "vase":
        profile = [(0, 0), (0.043, 0), (0.047, 0.003)]
        for i in range(65):
            t = i / 64
            r = 0.022 + 0.025 * (1 - t) ** 4 + 0.043 * sin(pi * t**0.78) ** 2
            profile.append((r, 0.003 + t * 0.212))
        profile.extend([(0.023, 0.217), (0.022, 0.22), (0.019, 0.22), (0.018, 0.218)])
        profile.extend((r - 0.005, z) for r, z in profile[7:68][::-1])
        profile.append((0, 0.017))
        turn("Hero.Vase", xy, profile, glaze, 40)
        trim(xy, 0.0223, 0.218, bronze, 0.0007)
        return 0.22
    if kind == "teapot":
        profile = [(0, 0), (0.046, 0), (0.05, 0.005)]
        for i in range(49):
            a = -0.932 + 1.925 * i / 48
            profile.append((0.087 * cos(a), 0.066 + 0.074 * sin(a)))
        profile.extend([(0.048, 0.132), (0.042, 0.132), (0.041, 0.119), (0, 0.111)])
        turn("Hero.Teapot", xy, profile, glaze, 36)
        turn(
            "Hero.Lid",
            xy,
            [
                (0, 0.131),
                (0.049, 0.131),
                (0.05, 0.134),
                (0.048, 0.137),
                (0.033, 0.144),
                (0.016, 0.147),
                (0.009, 0.148),
                (0.009, 0.156),
                (0.014, 0.16),
                (0.013, 0.166),
                (0, 0.168),
            ],
            glaze,
        )
        trim(xy, 0.049, 0.134, bronze, 0.0013)
        tube(
            "Spout",
            [
                (x - 0.065, y, 0.047, 1.55),
                (x - 0.099, y, 0.064, 1.18),
                (x - 0.122, y, 0.109, 0.68),
                (x - 0.148, y, 0.133, 0.63),
            ],
            0.018,
            glaze,
        )
        tube(
            "Handle",
            [
                (x + 0.06, y, 0.112),
                (x + 0.128, y, 0.109),
                (x + 0.134, y, 0.065),
                (x + 0.074, y, 0.032),
            ],
            0.009,
            glaze,
        )
        return 0.168
    bowl = kind == "bowl"
    foot = 0.042 if bowl else 0.047
    turn(
        "Unglazed foot",
        xy,
        [(0, 0), (foot, 0), (foot + 0.001, 0.004), (foot, 0.011), (0, 0.011)],
        clay,
    )
    if bowl:
        profile = [
            (0, 0.006),
            (0.042, 0.006),
            (0.058, 0.011),
            (0.072, 0.021),
            (0.085, 0.04),
            (0.096, 0.069),
            (0.096, 0.072),
            (0.093, 0.073),
            (0.091, 0.072),
            (0.089, 0.067),
            (0.078, 0.04),
            (0.068, 0.026),
            (0.051, 0.017),
            (0, 0.016),
        ]
        turn("Hero.Bowl", xy, profile, glaze, 48)
        trim(xy, 0.0945, 0.072, bronze, 0.0007)
        return 0.073
    profile = [
        (0, 0.007),
        (0.045, 0.007),
        (0.049, 0.008),
        (0.053, 0.012),
        (0.055, 0.02),
        (0.058, 0.071),
        (0.059, 0.102),
        (0.059, 0.105),
        (0.058, 0.107),
        (0.056, 0.108),
        (0.054, 0.107),
        (0.053, 0.105),
        (0.053, 0.102),
        (0.051, 0.063),
        (0.049, 0.021),
        (0.046, 0.017),
        (0, 0.017),
    ]
    turn("Hero.Mug", xy, profile, glaze)
    tube(
        "Thrown handle",
        [
            (x + 0.054, y, 0.088, 1.35),
            (x + 0.089, y, 0.092),
            (x + 0.102, y, 0.072),
            (x + 0.096, y, 0.048),
            (x + 0.052, y, 0.027, 1.37),
        ],
        0.0075,
        glaze,
    )
    trim(xy, 0.0579, 0.1068, bronze, 0.00065)
    turn(
        "Coffee",
        xy,
        [
            (0, 0.088),
            (0.053, 0.088),
            (0.053, 0.098),
            (0.052, 0.096),
            (0.051, 0.0955),
            (0.047, _COFFEE_Z),
            (0, _COFFEE_Z),
        ],
        coffee,
    )
    return 0.108


def _steam(scene, xy):
    """Advect one scattering plume in mug-local metres. No simulation cache."""
    import bpy

    mat = bpy.data.materials.new("Steam")
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.remove(tree.nodes["Principled BSDF"])
    link = tree.links.new

    def vector(op, x, y, source, operand):
        node = texture(mat, "VectorMath", x, y)
        node.operation = op
        link(source, node.inputs[0])
        if isinstance(operand, tuple):
            node.inputs[1].default_value = operand
        else:
            link(operand, node.inputs[1])
        return node

    coords = texture(mat, "TexCoord", -2400).outputs["Object"]
    height = texture(mat, "SeparateXYZ", -2150, -300)
    link(coords, height.inputs[0])
    z = height.outputs["Z"]

    # Sample the field below each point as time advances, so both the bend
    # and the smaller eddies rise together at 6 cm/s even on a locked shot.
    flow = vector("ADD", -2150, 300, coords, (0, 0, 0))
    flow.label = "Updraft (m)"
    offset = flow.inputs[1]
    for frame in (scene.frame_start, scene.frame_end):
        elapsed = (frame - scene.frame_start) / scene.render.fps
        offset.default_value = (0, 0, -0.060 * elapsed)
        offset.keyframe_insert("default_value", index=2, frame=frame)
    for key in tree.animation_data.action.fcurves[0].keyframe_points:
        key.interpolation = "LINEAR"

    # Different wavelengths across and into the shot keep the curl asymmetric.
    moving = texture(mat, "SeparateXYZ", -1930, 540)
    link(flow.outputs[0], moving.inputs[0])
    phase = vector("MULTIPLY_ADD", -1730, 540, moving.outputs["Z"], (94, 71, 0))
    phase.inputs[2].default_value = (0, 1.4, 0)
    curl = texture(mat, "VectorMath", -1530, 540)
    curl.operation = "SINE"
    link(phase.outputs[0], curl.inputs[0])
    noise = texture(mat, "TexNoise", -1930, 100)
    link(flow.outputs[0], noise.inputs["Vector"])
    noise.inputs["Scale"].default_value = 75
    noise.inputs["Detail"].default_value = 1.5
    eddy = vector("MULTIPLY_ADD", -1600, 100, noise.outputs["Color"], (1, 1, 0))
    eddy.inputs[2].default_value = (-0.5, -0.5, 0)
    bend = vector("ADD", -1290, 460, curl.outputs[0], eddy.outputs[0])

    def spread(label, y, base, tip):
        node = texture(mat, "MapRange", -1290, y)
        node.label = label
        link(z, node.inputs["Value"])
        node.inputs["From Max"].default_value = _STEAM_HEIGHT
        node.inputs["To Min"].default_value = base
        node.inputs["To Max"].default_value = tip
        return node.outputs[0]

    drift = spread("Drift (m)", 100, 0.001, 0.011)
    radius = spread("Radius (m)", -230, 0.006, 0.015)
    axis = vector("MULTIPLY", -1060, 460, bend.outputs[0], drift)
    point = vector("MULTIPLY", -1060, 100, coords, (1, 1, 0))
    distance = vector("DISTANCE", -850, 460, point.outputs[0], axis.outputs[0])
    falloff = texture(mat, "MapRange", -640, 460)
    falloff.interpolation_type = "SMOOTHSTEP"
    link(distance.outputs["Value"], falloff.inputs["Value"])
    link(radius, falloff.inputs["From Max"])
    falloff.inputs["To Min"].default_value = 1
    falloff.inputs["To Max"].default_value = 0

    # Dissipate above the rim. The thin volume catches the rig's existing
    # back light by forward scattering, with no emissive or surface layer.
    fade = texture(mat, "MapRange", -850, -150)
    fade.interpolation_type = "SMOOTHSTEP"
    link(z, fade.inputs["Value"])
    fade.inputs["From Min"].default_value = 0.025
    fade.inputs["From Max"].default_value = _STEAM_HEIGHT
    fade.inputs["To Min"].default_value = 34
    fade.inputs["To Max"].default_value = 0
    strength = texture(mat, "Math", -600, -100)
    strength.operation = "MULTIPLY"
    link(fade.outputs[0], strength.inputs[0])
    link(noise.outputs["Fac"], strength.inputs[1])
    density = texture(mat, "Math", -380, 230)
    density.operation = "MULTIPLY"
    link(falloff.outputs[0], density.inputs[0])
    link(strength.outputs[0], density.inputs[1])
    scatter = texture(mat, "VolumeScatter", -150, 230)
    scatter.inputs["Color"].default_value = (0.98, 0.99, 1, 1)
    scatter.inputs["Anisotropy"].default_value = 0.32
    link(density.outputs[0], scatter.inputs["Density"])
    link(scatter.outputs[0], tree.nodes["Material Output"].inputs["Volume"])

    # Bound the ray march to the expanding plume. The hull encloses even
    # the maximum lateral excursion (1.5 * sqrt(2) * drift + radius).
    profile = [(0, 0), (0.009, 0), (0.040, _STEAM_HEIGHT), (0, _STEAM_HEIGHT)]
    plume = turn("Coffee steam", xy, profile, mat, detail=20)
    # Keep the volume boundary off the coplanar liquid surface.
    plume.location.z = _COFFEE_Z + 0.0003
    return plume.location.z + _STEAM_HEIGHT


def linen(center, mat, stripe):
    nx, ny = 132, 84
    vertices, faces = [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            u, v = i / nx, j / ny
            x, y = (u - 0.5) * 0.47, (v - 0.5) * 0.32
            z = (
                0.002
                + 0.003 * (1 + sin(40 * u + 4 * v))
                + 0.009 * (1 + cos(19 * u + 1.6 * sin(5 * v))) ** 2 * 0.24
            )
            z += 0.0014 * cos(68 * u - 7 * v)
            vertices.append(
                (x + 0.005 * sin(6 * v), y + 0.006 * cos(10 * u + v), max(0.002, z - 0.003))
            )
            if i and j:
                k = len(vertices) - 1
                faces.append((k - nx - 2, k - nx - 1, k, k - 1))
    item = mesh("Folded flax napkin", vertices, faces, mat)
    item.location.xy = center
    item.rotation_euler.z = -0.37
    item.data.materials.append(stripe)
    for poly in item.data.polygons:
        if poly.index % nx in (5, 7, 8, 122, 125) or poly.index // nx in (3, 6, 76, 80):
            poly.material_index = 1
    item.modifiers.new("Thickness", "SOLIDIFY").thickness = 0.002
    edge = item.modifiers.new("Hem", "BEVEL")
    edge.width, edge.segments = 0.0008, 2


def spoon(p, mat):
    verts, faces = [(0, 0, 0.001)], []
    n = 72
    for i in range(1, 13):
        t = i / 12
        for j in range(n):
            a = tau * j / n
            verts.append(
                (0.031 * t * cos(a), 0.020 * t * sin(a) * (1 + 0.16 * cos(a)), 0.001 + 0.009 * t**2)
            )
            x = 1 + (i - 1) * n + j
            y = 1 + (i - 1) * n + (j + 1) % n
            faces.append((0, x, y) if i == 1 else (x - n, x, y, y - n))
    obj = mesh("Brushed teaspoon", verts, faces, mat)
    obj.location.xy = p
    obj.rotation_euler.z = -0.115
    obj.modifiers.new("Silver gauge", "SOLIDIFY").thickness = 0.001
    handle = tube(
        "Spoon stem",
        [
            (0.029, 0, 0.026, 0.83),
            (0.048, 0, 0.030, 0.67),
            (0.132, 0, 0.009),
            (0.158, 0, 0.0063, 1.36),
            (0.17, 0, 0.006, 0.34),
        ],
        0.0045,
        mat,
    )
    handle.scale = (1, 1, 0.34)
    handle.location.z = 0
    handle.parent = obj


def _glaze(color, name="Kiln glaze"):
    glaze = finish(
        material(name, color, 0.23),
        290,
        tuple(c * 0.52 for c in color),
        tuple(c * 1.32 for c in color),
        0.00009,
        fleck=True,
    )
    shader(glaze).inputs["Coat Weight"].default_value = 0.34
    shader(glaze).inputs["Coat Roughness"].default_value = 0.15
    return glaze


def _glass(color, tinted=False):
    glass = material("Fluted crystal", color, 0.07)
    # An enamel fraction keeps the pigment readable through both ribbed walls.
    shader(glass).inputs["Transmission Weight"].default_value = 0.65 if tinted else 1
    return glass


def _colors(hue, pigment=None, *, reveal=False):
    """Return glaze and glass, retaining amber crystal for the default bottle."""
    if pigment is not None:
        color = rgb(pigment)
        return color, color
    color = PALETTE[hue]
    if reveal and hue == "default":
        # Leave the foreground crystal untinted unless a color was specified.
        return color, (1.0, 1.0, 1.0)
    return color, (0.74, 0.39, 0.14) if hue == "default" else color


# Low/high reflectance, roughness, texture frequency per metre and bump depth.
_SURFACES = {
    "pale_wood": ((0.46, 0.29, 0.15), (0.87, 0.72, 0.49), 0.43, 8, 0.00024),
    "dark_wood": ((0.022, 0.008, 0.004), (0.16, 0.059, 0.019), 0.38, 7, 0.00025),
    "charcoal": ((0.023, 0.025, 0.028), (0.064, 0.067, 0.071), 0.75, 310, 0.00012),
    "green_felt": ((0.006, 0.044, 0.019), (0.024, 0.16, 0.057), 0.91, 980, 0.00033),
    "pale": ((0.61, 0.58, 0.53), (0.82, 0.8, 0.76), 0.55, 160, 0.00006),
    "dark": ((0.009, 0.01, 0.013), (0.026, 0.029, 0.032), 0.45, 160, 0.00006),
    "stone": ((0.16, 0.15, 0.14), (0.51, 0.49, 0.45), 0.68, 38, 0.00065),
}


def _surface(name, wood):
    low, high, roughness, scale, depth = _SURFACES[name]
    base = tuple((a + b) / 2 for a, b in zip(low, high))
    mat = material(name.replace("_", " ").title(), base, roughness)
    timber = name.endswith("_wood")
    if wood is not None:
        # The packed diffuse scan is dark walnut. Remap its linear luminance
        # to retain the pores without imposing the source stain on pale wood.
        link = mat.node_tree.links.new
        y = 0 if timber else -540
        coords = texture(mat, "TexCoord", -1450, y)
        tex = texture(mat, "TexImage", -1210, y)
        tex.image = wood
        link(coords.outputs["Object"], tex.inputs[0])
        tone = texture(mat, "MapRange", -830, y)
        link(tex.outputs["Color"], tone.inputs["Value"])
        tone.inputs["From Min"].default_value = 0.004
        tone.inputs["From Max"].default_value = 0.04
        if timber:
            return _tint(mat, tone.outputs[0], low, high, depth)
        # On other materials only use the scan for subtle variation in polish.
        tone.inputs["To Min"].default_value = roughness - 0.05
        tone.inputs["To Max"].default_value = roughness + 0.05
        link(tone.outputs[0], shader(mat).inputs["Roughness"])
    if name == "green_felt":
        shader(mat).inputs["Sheen Weight"].default_value = 0.32
    grain = (1, 22, 8) if timber else (1, 1, 1)
    return finish(mat, scale, low, high, depth, grain)


def _walnut(wood):
    ground = material("Waxed walnut", (0.29, 0.13, 0.05), 0.44)
    if wood is None:
        finish(ground, 6, (0.042, 0.012, 0.004), (0.39, 0.16, 0.045), 0.00055, (1.1, 19, 8))
    else:
        tex = texture(ground, "TexImage")
        tex.image = wood
        coords = texture(ground, "TexCoord", -1000)
        ground.node_tree.links.new(coords.outputs["Object"], tex.inputs[0])
        ground.node_tree.links.new(tex.outputs[0], shader(ground).inputs["Base Color"])
        relief(ground, tex.outputs[0], 0.17, 0.0007)
    return ground


# Left reach, right reach and radius of the body, including curves and ribs.
_REACH = {
    "mug": (0.060, 0.112, 0.060),
    "bottle": (0.051, 0.051, 0.051),
    "vase": (0.070, 0.070, 0.070),
    "bowl": (0.097, 0.097, 0.097),
    "teapot": (0.161, 0.152, 0.088),
}


def _layout(subjects, gap=0.060):
    """Centre the full outlines, leaving air for the camera to orbit."""
    x = 0.0
    centers = []
    for kind in subjects:
        left, right, _ = _REACH[kind]
        centers.append(x + left)
        x += left + right + gap
    width = x - gap
    return [(center - width / 2, 0.0) for center in centers], width


def _reveal_layout(plan):
    """Stage only a two-piece reveal on the standard rightward orbit."""
    subjects = plan["subjects"]
    if not (
        plan.get("effects", {}).get("overlap")
        and len(subjects) == 2
        and set(subjects) == {"bottle", "vase"}
        and plan["camera"] == "orbit"
        and plan.get("direction", 1) == 1
        and plan.get("art", {}).get("eye") in (None, "side")
    ):
        return None

    # At mid-orbit the bounding circles just touch in projection. Stagger
    # them by 48 mm in depth for ~9 mm parallax either way at +/-0.19 rad.
    bottle, vase = _REACH["bottle"][2], _REACH["vase"][2]
    positions = {"bottle": (-vase, -0.024), "vase": (bottle, 0.024)}
    return [positions[kind] for kind in subjects], 2 * (bottle + vase)


def _view(plan, width, height, *, reveal=False):
    # Look across +Y so handles on +X read on the right. Fit the projected
    # depth as well as height, especially for high angles and orbit endpoints.
    eye = plan.get("art", {}).get("eye")
    # A shallow angle lets the wall show through the opening above the table.
    tilt = radians({None: 3 if reveal else 20, "high": 50, "side": 0, "low": 0}[eye])
    motion, speed = plan["camera"], plan["speed"]
    swing = 0.19 * speed if motion == "orbit" else 0
    depth = 2 * max(_REACH[k][2] for k in plan["subjects"]) + width * sin(swing)
    rise = height * cos(tilt) + depth * sin(tilt)
    # 36 mm sensor, 16:9 frame. Account for the rig's lateral travel and
    # fit at the nearest point of the dolly, including at maximum speed.
    shift = {"scan": 0.07, "pan": 0.026 * 58 / 36}.get(motion, 0) * speed
    distance = 58 / 36 * max(width / (0.74 - 2 * shift), rise * 16 / 9 / 0.73)
    if motion in ("push", "pull"):
        distance /= 1 - 0.06 * speed
    target = (0, 0, height / 2)
    z = 0.024 if eye == "low" else target[2] + distance * sin(tilt)
    return target, (0, -distance * cos(tilt), z), 58.0


def build(scene, plan, wood=None):
    import bpy

    effects = plan.get("effects", {})
    layout = _reveal_layout(plan)
    reveal = layout is not None
    # Sky controls the environment and reveal wall, never the staging.
    art = {key: value for key, value in plan.get("art", {}).items() if key != "sky"}
    if not art:
        color, crystal = _colors(plan["hue"], reveal=reveal)
        glaze = _glaze(color)
    clay = finish(
        material("Biscuit", (0.4, 0.25, 0.14)), 550, (0.26, 0.15, 0.07), (0.55, 0.39, 0.21), 0.00021
    )
    bronze = material("Satin brass", (0.88, 0.54, 0.21), 0.235, 0.94)
    if not art:
        silver = finish(
            material("Brushed pewter", (0.7, 0.67, 0.59), 0.285, 0.94),
            380,
            (0.56, 0.51, 0.43),
            (0.86, 0.81, 0.74),
            0.000016,
            (0.18, 7, 2),
        )
        if "Anisotropic IOR Level" in shader(silver).inputs:
            shader(silver).inputs["Anisotropic IOR Level"].default_value = 0.48
    coffee = material("Dark roast", (0.027, 0.006, 0.0014), 0.13)
    if not art:
        glass = _glass(crystal)
        text = finish(
            material("Natural flax", (0.5, 0.4, 0.34), 0.79),
            660,
            (0.24, 0.17, 0.087),
            (0.61, 0.5, 0.31),
            0.00032,
            (1.2, 3, 1),
        )
        shader(text).inputs["Sheen Weight"].default_value = 0.34
        stripe = material("Dyed yarn", (0.018, 0.047, 0.058), 0.9)
    if reveal and "sky" in plan.get("art", {}):
        wall = material("Painted backdrop", rgb(plan["art"]["sky"]), 0.86)
    else:
        wall = finish(
            material("Lime plaster", (0.4, 0.28, 0.16), 0.86),
            18,
            (0.29, 0.236, 0.168),
            (0.53, 0.44, 0.33),
            0.0013,
        )
    ground = _surface(art["surface"], wood) if "surface" in art else _walnut(wood)
    mesh("Ground", [(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)], [(0, 1, 2, 3)], ground, False)
    mesh(
        "Backdrop",
        [(-4, 0.72, 0), (4, 0.72, 0), (4, 0.72, 4), (-4, 0.72, 4)],
        [(0, 1, 2, 3)],
        wall,
        False,
    )
    subjects = plan["subjects"]
    span = 0.275 * (len(subjects) - 1)
    if layout:
        centers, width = layout
    elif art:
        centers, width = _layout(subjects)
    else:
        centers = [(0.275 * i - span / 2, 0.035 * (i % 2)) for i in range(len(subjects))]
    heights = []
    for kind, xy in zip(subjects, centers):
        # Only the stopper uses the bottle glaze. Keep the glass, brass and
        # shared glaze for any following vessels independent of the cap.
        cap = effects.get("cap") if kind == "bottle" else None
        if art:
            pigment = art.get("palette", {}).get(kind)
            color, crystal = _colors(plan["hue"], pigment, reveal=reveal)
            if not cap:
                glaze = _glaze(color, "Kiln glaze." + kind.title())
            glass = _glass(crystal, pigment is not None) if kind == "bottle" else None
        finish_mat = _glaze(rgb(cap), "Bottle cap") if cap else glaze
        group = bpy.data.objects.new("Assembly." + kind.title(), None)
        bpy.context.collection.objects.link(group)
        group.empty_display_type = "CIRCLE"
        group.empty_display_size = 0.085
        group.location = (*xy, 0)
        prior = set(scene.objects)
        heights.append(vessel(kind, xy, finish_mat, clay, bronze, coffee, glass))
        if kind == "mug" and effects.get("steam"):
            heights.append(_steam(scene, xy))
        # Parts were designed in world space. Set local origins under the
        # vessel's own pivot so the entire assembly remains easy to move.
        for part in set(scene.objects) - prior:
            part.parent = group
            part.location -= group.location
    if art:
        return _view(plan, width, max(heights), reveal=reveal)

    from mathutils import Vector

    linen((-0.286 - span / 2, 0.175), text, stripe)
    spoon((0.028 + span / 2, -0.092), silver)
    rng = random.Random(plan["seed"])
    leaf = finish(
        material("Olive foliage", (0.08, 0.13, 0.01)),
        130,
        (0.024, 0.046, 0.011),
        (0.17, 0.22, 0.038),
        0.0002,
    )
    # A small sprig on the table, with paired curved needles.
    start = Vector((-0.222 - span / 2, -0.092, 0.002))
    axis = Vector((0.14, 0.045, 0))
    tube("Rosemary stem", [start, start + axis * 0.43, start + axis], 0.0013, clay)
    vertices, faces = [], []
    for i in range(74):
        t = (i + 1) / 75
        pos = start + axis * t
        angle = rng.uniform(0.38, 1.2) * (1 if i % 2 else -1) + 0.28
        d = Vector((cos(angle), sin(angle), rng.uniform(0.02, 0.45)))
        side = Vector((-sin(angle), cos(angle), 0.08))
        size = rng.uniform(0.012, 0.03) * (1 - 0.35 * t)
        for j in range(7):
            f = j / 6
            for a in (-1, 0, 1):
                q = pos + d * f * size + side * (a * 0.00165 * sin(pi * f) ** 0.7)
                q.z += 0.003 * sin(f * pi) - 0.00058 * abs(a)
                vertices.append(q)
            if j:
                m = len(vertices) - 3
                faces.extend([(m - 3, m - 2, m + 1, m), (m - 2, m - 1, m + 2, m + 1)])
    mesh("Rosemary needles", vertices, faces, leaf)
    # Recessed window slats cast moving shafts across the table.
    for j in (-2, -1, 0, 1, 2):
        bpy.ops.mesh.primitive_cube_add(location=(-0.62, j * 0.42 + 0.09, 0.62))
        bar = bpy.context.object
        bar.name = "Window mullion"
        bar.scale = (0.017, 0.028, 1.0)
        bar.data.materials.append(wall)
    # The darker back jar anchors the soft out-of-focus foliage.
    p = (0.165 + span / 2, 0.37)
    turn(
        "Olive jar",
        p,
        [
            (0, 0),
            (0.046, 0),
            (0.059, 0.009),
            (0.068, 0.07),
            (0.063, 0.095),
            (0.032, 0.119),
            (0.031, 0.14),
            (0.025, 0.14),
            (0.024, 0.124),
            (0, 0.099),
        ],
        clay,
    )
    for i in range(6):
        ang = i * 2.4
        a = Vector((*p, 0.122))
        stem = Vector((cos(ang) * 0.095, sin(ang) * 0.09, rng.uniform(0.175, 0.32)))
        tube("Stem", [a, a + stem * 0.56, a + stem], 0.0018, leaf)
        for j in range(6):
            pos = a + stem * (0.26 + 0.13 * j)
            theta = ang + j * 2.44
            bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, location=pos)
            bud = bpy.context.object
            bud.name = "Bay leaf"
            bud.scale = (0.045, 0.016, 0.002)
            bud.rotation_euler = (0.38, -0.52, theta)
            bud.location += Vector((cos(theta) * 0.036, sin(theta) * 0.036, 0.022))
            bud.data.materials.append(leaf)
    if reveal:
        return _view(plan, width, max(heights), reveal=True)
    target = (0.024, -0.014, max(heights) * 0.49)
    distance = 0.78 + span * 1.6 + (max(heights) - 0.11) * 1.05
    return target, (0.18 * distance, -0.93 * distance, target[2] + 0.36 * distance), 58.0
