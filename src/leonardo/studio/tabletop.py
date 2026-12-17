"""A potter's table. Dimensions are in metres, with the tabletop at Z=0."""

import random
from math import cos, pi, sin, tau

import bpy
from mathutils import Vector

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
    ramp = texture(mat, "ValToRGB", -530)
    r = ramp.color_ramp
    r.elements[0].position, r.elements[1].position = 0.24, 0.84
    r.elements[0].color, r.elements[1].color = (*low, 1), (*high, 1)
    if fleck:
        r.elements.new(0.74).color = (*high, 1)
        r.elements.new(0.77).color = (0.023, 0.012, 0.006, 1)
        r.elements[3].color = (0.014, 0.009, 0.005, 1)
    link(noise.outputs["Fac"], ramp.inputs[0])
    link(ramp.outputs[0], shader(mat).inputs["Base Color"])
    relief(mat, noise.outputs["Fac"], 0.24, depth)
    return mat


def mesh(name, verts, faces, mat, smooth=True):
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
            (0.047, 0.0954),
            (0, 0.0954),
        ],
        coffee,
    )
    return 0.108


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


def build(scene, plan, wood=None):
    color = PALETTE[plan["hue"]]
    glaze = finish(
        material("Kiln glaze", color, 0.23),
        290,
        tuple(c * 0.52 for c in color),
        tuple(c * 1.32 for c in color),
        0.00009,
        fleck=True,
    )
    shader(glaze).inputs["Coat Weight"].default_value = 0.34
    shader(glaze).inputs["Coat Roughness"].default_value = 0.15
    clay = finish(
        material("Biscuit", (0.4, 0.25, 0.14)), 550, (0.26, 0.15, 0.07), (0.55, 0.39, 0.21), 0.00021
    )
    bronze = material("Satin brass", (0.88, 0.54, 0.21), 0.235, 0.94)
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
    glass = material(
        "Fluted crystal", (0.74, 0.39, 0.14) if plan["hue"] == "default" else color, 0.07
    )
    shader(glass).inputs["Transmission Weight"].default_value = 1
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
    wall = finish(
        material("Lime plaster", (0.4, 0.28, 0.16), 0.86),
        18,
        (0.29, 0.236, 0.168),
        (0.53, 0.44, 0.33),
        0.0013,
    )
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
    heights = []
    for i, kind in enumerate(subjects):
        x = 0.275 * i - span / 2
        xy = x, 0.035 * (i % 2)
        group = bpy.data.objects.new("Assembly." + kind.title(), None)
        bpy.context.collection.objects.link(group)
        group.empty_display_type = "CIRCLE"
        group.empty_display_size = 0.085
        group.location = (*xy, 0)
        prior = set(scene.objects)
        heights.append(vessel(kind, xy, glaze, clay, bronze, coffee, glass))
        # Parts were designed in world space. Set local origins under the
        # vessel's own pivot so the entire assembly remains easy to move.
        for part in set(scene.objects) - prior:
            part.parent = group
            part.location -= group.location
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
    target = (0.024, -0.014, max(heights) * 0.49)
    distance = 0.78 + span * 1.6 + (max(heights) - 0.11) * 1.05
    return target, (0.18 * distance, -0.93 * distance, target[2] + 0.36 * distance), 58.0
