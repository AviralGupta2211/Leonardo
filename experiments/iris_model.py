"""Aster • a slotted-cam, shingled photographic diaphragm for Window.

plan("original" | "edit") is JSON data. build(bpy, recipe) consumes a fresh
factory startup and returns its scene without saving, rendering or hashing.
Lengths are model units (one unit represents 20 mm), angles are radians.
"""

from itertools import pairwise
from math import atan2, cos, hypot, pi, sin, sqrt, tau

if __package__:
    from . import alloy_cycles, interval_stage
else:
    import alloy_cycles
    import interval_stage


def plan(shot):
    if shot not in ("original", "edit"):
        raise ValueError("Expected original or edit")
    return {
        "design": "Aster / 01",
        "shot": shot,
        "blades": 9 if shot == "original" else 12,
        "pitch_radius": 1.50,
        "follower": [-0.224, 0.089],
        "stops": [0.235, 0.63],
        "travel": 0.373,
        "zero": -0.262,
        "flutes": 144,
        "frames": 96,
        "fps": 24,
    }


def pose(recipe, frame):
    """Independent camera and grip arcs. Keep velocity through both cuts."""
    t = (frame - 1) / (recipe["frames"] - 1)
    ease = t * t * (3 - 2 * t)
    u = 0.48 * t + 0.52 * ease
    v = 0.36 * t + 0.64 * ease
    az, tilt = 0.25 - 0.37 * u, 0.765 - 0.347 * u
    distance = 15.9 - 1.1 * u
    rho = distance * sin(tilt)
    body = 0.10 - 0.16 * u
    start, end = recipe["stops"]
    return {
        "eye": (rho * sin(az), -rho * cos(az), distance * cos(tilt)),
        "shift": 0.183 - 0.372 * u,
        "rise": -0.013 + 0.006 * u,
        "body": body,
        "driver": body + recipe["travel"] * v + recipe["zero"],
        "swing": start + (end - start) * v,
        "key": (-3.65 + 6.6 * t, 2.45 + 0.55 * sin(pi * t), 3.8 + 1.2 * u),
        "watts": 305 + 165 * u,
    }


def polar(r, angle):
    return r * cos(angle), r * sin(angle)


def follower(recipe, v):
    """Pin centre relative to a fixed pivot at three o'clock, in the cam frame."""
    a, b = recipe["stops"]
    swing = a + (b - a) * v
    x, y = recipe["follower"]
    dx = recipe["pitch_radius"] - x * cos(swing) - y * sin(swing)
    dy = x * sin(swing) - y * cos(swing)
    return hypot(dx, dy), atan2(dy, dx) - recipe["travel"] * v - recipe["zero"]


def outline():
    """CCW die line in the rotating leaf's coordinates, origin at its journal."""
    return [
        (-0.279, 0.092),
        (-0.264, 0.048),
        (-0.205, 0.009),
        (-0.048, -0.082),
        (0.14, -0.15),
        (0.45, -0.33),
        (0.65, -0.405),
        (1, -0.48),
        (1.25, -0.48),
        (1.63, -0.40),
        (1.86, -0.24),
        (1.97, -0.08),
        (1.96, 0.08),
        *[(x, 0.030 + 0.392 * (x - 1.32) ** 2) for x in (1.90 - i * 0.025 for i in range(67))],
        (0.20, 0.47),
        (0.12, 0.39),
        (0.05, 0.16),
        (0, 0.102),
        (-0.082, 0.105),
        (-0.213, 0.145),
        (-0.258, 0.134),
    ]


ROOT = 0.115
RAKE = 0.086
GAUGE = 0.006


class Stock:
    """Small offline mesh builder. Each finished piece has its own local origin."""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.finish = []
        self.smooth = []

    def row(self, points):
        start = len(self.verts)
        self.verts.extend(points)
        return list(range(start, len(self.verts)))

    def face(self, ids, finish, smooth=False):
        self.faces.append(tuple(ids))
        self.finish.append(finish)
        self.smooth.append(smooth)

    def join(self, a, b, finish, smooth=False, loop=True):
        for i in range(0 if loop else 1, len(a)):
            self.face((a[i - 1], b[i - 1], b[i], a[i]), finish, smooth)

    def lathe(self, profile, n=192, center=(0, 0), phase=0):
        """Closed cross section, clockwise from the bore. Finish on outgoing span."""
        x, y = center
        circle = [polar(1, phase + tau * i / n) for i in range(n)]
        rows = [self.row((x + r * c, y + r * s, z) for c, s in circle) for r, z, _ in profile]
        for i, (_, z, finish) in enumerate(profile):
            j = (i + 1) % len(profile)
            self.join(rows[i], rows[j], finish, z != profile[j][1] and n > 8)

    def prism(self, points, top, bottom, finish, side=None):
        hi = self.row((x, y, top(x)) for x, y in points)
        lo = self.row((x, y, bottom(x)) for x, y in points)
        self.face(hi, finish)
        self.face(reversed(lo), finish)
        self.join(hi, lo, side or finish)

    def mark(self, points, z, finish, height=0.003):
        self.prism(points, lambda x: z + height, lambda x: z, finish)

    def install(self, bpy, palette, name, bevel=0):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        keys = list(dict.fromkeys(self.finish))
        for key in keys:
            mesh.materials.append(palette[key])
        mesh.polygons.foreach_set("material_index", [keys.index(k) for k in self.finish])
        mesh.polygons.foreach_set("use_smooth", self.smooth)
        mesh.update()
        mesh.set_sharp_from_angle(angle=0.32)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        if bevel:
            edge = obj.modifiers.new("Break sharp edges", "BEVEL")
            edge.width, edge.segments, edge.harden_normals = bevel, 2, True
            obj.modifiers.new("Face weights", "WEIGHTED_NORMAL")
        return obj


def leaf(recipe, finish):
    part = Stock()
    # Shingle the leaves in a shallow helix instead of stacking one quadrant
    # above the other. The nearest root rides above the next blade's tip.
    path = outline()
    lo = part.row((x, y, ROOT - RAKE * x - GAUGE) for x, y in path)
    # A burnished chamfer follows the concave shearing edge.
    hi = part.row(
        (x, y, ROOT - RAKE * x - (0.002 if 13 <= i < 80 else 0)) for i, (x, y) in enumerate(path)
    )
    rim = part.row((x, y - 0.016, ROOT - RAKE * x) for x, y in path[13:80])
    part.face(hi[:13] + rim + hi[80:], finish)
    part.face((hi[12], hi[13], rim[0]), "edge")
    part.join(rim, hi[13:80], "edge", loop=False)
    part.face((rim[-1], hi[79], hi[80]), "edge")
    part.face(reversed(lo), finish)
    part.join(hi, lo, "edge")
    x, y = recipe["follower"]
    part.lathe(
        [
            (0.005, 0.13, "ink"),
            (0.005, 0.264, "ink"),
            (0.016, 0.264, "gold"),
            (0.016, 0.269, "gold"),
            (0.034, 0.269, "edge"),
            (0.043, 0.261, "gold"),
            (0.043, 0.247, "ink"),
            (0.019, 0.247, "steel"),
            (0.019, 0.13, "steel"),
        ],
        32,
        (x, y),
    )
    return part


def cam(recipe):
    """Cut one curved through-slot per follower with relief beyond both stops."""
    part = Stock()
    pitch = tau / recipe["blades"]
    path = [follower(recipe, 1.08 - 1.16 * i / 32) for i in range(33)]
    if path[-1][1] - path[0][1] >= pitch:
        raise ValueError("Overlapping cam slots")
    # Cross sections around the ring, shared radial edges across the solid webs.
    rows = []
    for j in range(recipe["blades"]):
        for radius, angle in path:
            radii = [
                1.578,
                1.588,
                radius - 0.034,
                radius - 0.028,
                radius + 0.028,
                radius + 0.034,
                1.754,
                1.764,
            ]
            rows.append(
                part.row(
                    (*polar(r, angle + j * pitch), z)
                    for zset in (
                        (0.231, 0.241, 0.241, 0.235, 0.235, 0.241, 0.241, 0.231),
                        (0.170,) * 8,
                    )
                    for r, z in zip(radii, zset, strict=True)
                )
            )
    for i, row in enumerate(rows):
        last = rows[i - 1]
        web = i % len(path) == 0
        for k, mat in enumerate(("edge", "steel", "gold", "steel", "gold", "steel", "edge")):
            if k == 3 and not web:
                continue
            part.face((last[k], last[k + 1], row[k + 1], row[k]), mat)
            part.face((row[k + 8], row[k + 9], last[k + 9], last[k + 8]), "ink")
        for k in [0, 7] if web else [0, 3, 4, 7]:
            ids = (last[k], row[k], row[k + 8], last[k + 8])
            part.face(reversed(ids) if k in (3, 7) else ids, "ink", True)
        if web:
            part.face((last[11], last[12], last[4], last[3]), "ink")
            part.face((row[12], row[11], row[3], row[4]), "ink")
    return part


def barrel():
    """Stationary mount, rear flange, threaded baffle, two witness bands."""
    stock = Stock()
    stock.lathe(
        [
            (1.21, -0.445, "ink"),
            (1.21, -0.39, "edge"),
            (1.274, -0.358, "ink"),
            (1.305, -0.34, "ink"),
            (1.305, -0.16, "blued"),
            (1.335, -0.127, "ink"),
            (1.413, -0.127, "edge"),
            (1.425, -0.136, "ink"),
            (1.535, -0.136, "steel"),
            (1.548, -0.123, "ink"),
            (1.795, -0.123, "ink"),
            (1.795, -0.287, "blue"),
            (1.846, -0.30, "edge"),
            (1.861, -0.315, "blue"),
            (1.861, -0.372, "ink"),
            (1.814, -0.372, "ink"),
            (1.814, -0.389, "gold"),
            (1.856, -0.389, "gold"),
            (1.866, -0.399, "gold"),
            (1.866, -0.428, "gold"),
            (1.853, -0.439, "ink"),
            (1.785, -0.439, "ink"),
            (1.785, -0.466, "edge"),
            (1.824, -0.484, "steel"),
            (1.824, -0.536, "blue"),
            (1.786, -0.574, "ink"),
            (1.665, -0.574, "steel"),
            (1.644, -0.55, "steel"),
            (1.644, -0.493, "ink"),
            (1.332, -0.493, "ink"),
        ]
    )
    return stock


def lens():
    """Crowned back element beneath the leaves. Smooth pole and rolled girdle."""
    part = Stock()
    (pole,) = part.row([(0, 0, -0.108)])
    prior = None
    for i in range(1, 29):
        r = 1.28 * i / 28
        z = -0.108 + sqrt(3.25**2 - r * r) - 3.25
        row = part.row((*polar(r, tau * j / 128), z) for j in range(128))
        if prior is None:
            for j in range(128):
                part.face((pole, row[j - 1], row[j]), "sapphire", True)
        else:
            part.join(prior, row, "sapphire", True)
        prior = row
    bottom = part.row((*polar(1.28, tau * j / 128), -0.389) for j in range(128))
    part.join(prior, bottom, "ink", True)
    part.face(reversed(bottom), "ink")
    return part


def bezel():
    stock = Stock()
    stock.lathe(
        [
            (1.089, 0.134, "ink"),
            (1.089, 0.170, "gold"),
            (1.102, 0.181, "gold"),
            (1.114, 0.181, "ink"),
            (1.121, 0.176, "ink"),
            (1.133, 0.176, "edge"),
            (1.158, 0.221, "blue"),
            (1.165, 0.226, "blue"),
            (1.344, 0.226, "edge"),
            (1.354, 0.216, "steel"),
            (1.354, 0.208, "gold"),
            (1.371, 0.208, "gold"),
            (1.380, 0.195, "steel"),
            (1.380, 0.145, "ink"),
            (1.358, 0.134, "ink"),
        ]
    )
    return stock


def journal(angle, r):
    """Bridge from the inner bezel to a recessed hex screw over a fixed pivot."""
    stock = Stock()
    stock.mark([(1.37, -0.092), (r, -0.066), (r, 0.066), (1.37, 0.092)], 0.15, "steel", 0.041)
    stock.lathe(
        [
            (0.020, -0.136, "ink"),
            (0.020, 0.105, "steel"),
            (0.046, 0.105, "steel"),
            (0.046, -0.136, "ink"),
        ],
        36,
        (r, 0),
    )
    head = len(stock.verts)
    stock.lathe(
        [
            (0.024, 0.120, "ink"),
            (0.024, 0.247, "steel"),
            (0.049, 0.247, "edge"),
            (0.056, 0.240, "blue"),
            (0.056, 0.228, "gold"),
            (0.065, 0.228, "gold"),
            (0.071, 0.221, "gold"),
            (0.071, 0.197, "steel"),
            (0.054, 0.197, "steel"),
            (0.054, 0.12, "ink"),
        ],
        48,
        (r, 0),
        angle,
    )
    # Recut the inner wall of the button head as six flats.
    for i in range(48):
        radius = 0.024 / cos((i % 8 - 4) * tau / 48)
        x, y = polar(radius, angle + tau * i / 48)
        stock.verts[head + i] = (r + x, y, 0.120)
        stock.verts[head + 48 + i] = (r + x, y, 0.247)
    stock.mark(
        [(r + x, y) for x, y in (polar(0.03, tau * i / 6 + angle) for i in range(6))],
        0.214,
        "ink",
        0.009,
    )
    return stock


def crown(count):
    """Continuous coupling between the brass cam rail and the fluted grip."""
    stock = Stock()
    stock.lathe(
        [
            (1.764, 0.170, "ink"),
            (1.764, 0.225, "gold"),
            (1.781, 0.242, "gold"),
            (1.801, 0.242, "ink"),
            (1.809, 0.234, "ink"),
            (1.824, 0.234, "edge"),
            (1.837, 0.265, "blue"),
            (1.850, 0.273, "blue"),
            (1.967, 0.273, "edge"),
            (1.987, 0.253, "ink"),
            (1.987, 0.212, "ink"),
            (1.975, 0.212, "gold"),
            (1.975, 0.192, "gold"),
            (1.994, 0.192, "gold"),
            (2.001, 0.185, "gold"),
            (2.001, 0.166, "ink"),
            (1.955, 0.166, "ink"),
            (1.955, -0.180, "steel"),
            (1.994, -0.180, "steel"),
            (1.994, -0.214, "edge"),
            (1.972, -0.236, "blue"),
            (1.884, -0.236, "steel"),
            (1.884, -0.259, "edge"),
            (1.863, -0.277, "ink"),
            (1.805, -0.277, "ink"),
            (1.805, 0.170, "ink"),
        ],
        count * 2,
    )
    return stock


def grip(count, section):
    """Twelve removable inserts. A gap and a broader leading rib every 30°."""
    stock = Stock()
    n = count // 12
    for i in range(n):
        a = tau * (i + n * section) / count
        width = tau * (0.34 if i else 0.43) / count
        if i == n - 1:
            continue
        pts = [
            polar(r, a + d * width)
            for r, d in (
                (1.954, -1),
                (2.006, -1),
                (2.025, -0.70),
                (2.025, 0.70),
                (2.006, 1),
                (1.954, 1),
            )
        ]
        stock.mark(pts, -0.164, "steel" if i == 0 else "blue", 0.316)
    return stock


# Compact monoline numerals. Vertical in the local outward radial direction.
_DIGITS = {
    "0": [
        (1, 0.4),
        (1, 2.6),
        (0.6, 3),
        (-0.6, 3),
        (-1, 2.6),
        (-1, 0.4),
        (-0.6, 0),
        (0.6, 0),
        (1, 0.4),
    ],
    "1": [(-0.68, 2.42), (0.06, 3), (0.06, 0)],
    "2": [(-1, 2.52), (-0.52, 3), (0.58, 3), (1, 2.58), (1, 1.94), (-1, 0), (1, 0)],
    "3": [
        (-1, 3),
        (1, 3),
        (-0.2, 1.7),
        (0.56, 1.7),
        (1, 1.26),
        (1, 0.4),
        (0.6, 0),
        (-0.6, 0),
        (-1, 0.4),
    ],
    "4": [(0.57, 0), (0.57, 3), (-1, 0.94), (1, 0.94)],
    "5": [
        (1, 3),
        (-1, 3),
        (-1, 1.64),
        (0.56, 1.64),
        (1, 1.2),
        (1, 0.4),
        (0.6, 0),
        (-0.62, 0),
        (-1, 0.38),
    ],
    "6": [
        (0.95, 2.66),
        (0.6, 3),
        (-0.4, 3),
        (-1, 2.4),
        (-1, 0.42),
        (-0.58, 0),
        (0.58, 0),
        (1, 0.42),
        (1, 1.2),
        (0.6, 1.6),
        (-1, 1.6),
    ],
    "7": [(-1, 3), (1, 3), (-0.49, 0)],
    "8": [
        (-0.6, 1.5),
        (-1, 1.9),
        (-1, 2.6),
        (-0.6, 3),
        (0.6, 3),
        (1, 2.6),
        (1, 1.9),
        (0.6, 1.5),
        (-0.6, 1.5),
        (-1, 1.1),
        (-1, 0.4),
        (-0.6, 0),
        (0.6, 0),
        (1, 0.4),
        (1, 1.1),
        (0.6, 1.5),
    ],
    "9": [
        (-x, 3 - y)
        for x, y in [
            (0.95, 2.66),
            (0.6, 3),
            (-0.4, 3),
            (-1, 2.4),
            (-1, 0.42),
            (-0.58, 0),
            (0.58, 0),
            (1, 0.42),
            (1, 1.2),
            (0.6, 1.6),
            (-1, 1.6),
        ]
    ],
}


def dial():
    stock = Stock()
    for i in range(180):
        a = pi / 2 - tau * i / 180
        long = i % 5 == 0
        width = 0.006 if long else 0.003
        r = 1.264 if long else 1.295
        stock.mark(
            [
                polar(rad, a + d)
                for rad, d in ((r, -width), (1.331, -width), (1.331, width), (r, width))
            ],
            0.226,
            "ivory" if long else "edge",
        )
        if i % 15:
            continue
        label = f"{i * 2:03}"
        for j, char in enumerate(label):
            path = _DIGITS[char]
            for (x, y), (u, v) in pairwise(path):
                k = 0.216 / hypot(u - x, v - y)
                dx, dy = k * (u - x), k * (v - y)
                pts = []
                for l, h in [
                    (x - dx + dy, y - dy - dx),
                    (u + dx + dy, v + dy - dx),
                    (u + dx - dy, v + dy + dx),
                    (x - dx - dy, y - dy + dx),
                ]:
                    radius, across = 1.18 + 0.021 * h, 0.021 * (l + (j - 1) * 3.19)
                    pts.append(
                        (radius * cos(a) + across * sin(a), radius * sin(a) - across * cos(a))
                    )
                stock.mark(pts, 0.226, "ivory" if i else "coral")
    return stock


def indices():
    stock = Stock()
    for i in range(72):
        a = pi / 2 - tau * i / 72
        if not i:
            stock.mark(
                [polar(1.855, a), polar(1.95, a - 0.041), polar(1.95, a + 0.041)],
                0.273,
                "coral",
                0.009,
            )
        else:
            length, w, finish = (0.088, 0.011, "gold") if i % 6 == 0 else (0.040, 0.004, "edge")
            stock.mark(
                [
                    polar(rad, a + d)
                    for rad, d in (
                        (1.862, -w),
                        (1.862 + length, -w),
                        (1.862 + length, w),
                        (1.862, w),
                    )
                ],
                0.273,
                finish,
                0.004,
            )
    return stock


def palette(bpy):
    # Linear albedos. Retain a diffuse component on the anodised stock so
    # that the blade contours survive when a softbox leaves the reflection.
    recipes = {
        "ink": ((0.008, 0.013, 0.021), 0.45, 0.38),
        "blue": ((0.022, 0.047, 0.079), 0.69, 0.28),
        "steel": ((0.116, 0.166, 0.211), 0.79, 0.30),
        "blued": ((0.053, 0.090, 0.143), 0.65, 0.35),
        "graphite": ((0.087, 0.126, 0.177), 0.72, 0.31),
        "indigo": ((0.063, 0.082, 0.137), 0.71, 0.33),
        "gold": ((0.86, 0.43, 0.14), 0.87, 0.24),
        "edge": ((0.49, 0.64, 0.73), 0.87, 0.23),
        "ivory": ((0.88, 0.84, 0.69), 0.16, 0.31),
        "coral": ((0.99, 0.083, 0.014), 0.19, 0.24),
        "sapphire": ((0.004, 0.032, 0.154), 0.38, 0.135),
    }
    result = {}
    for name, (rgb, metal, rough) in recipes.items():
        material = bpy.data.materials.new("Aster | " + name.title())
        result[name] = material
        material.use_nodes = True
        material.displacement_method = "BUMP"
        material.diffuse_color = (*rgb, 1)
        material.metallic, material.roughness = metal, rough
        tree = material.node_tree
        bsdf = tree.nodes.get("Principled BSDF")
        sockets = bsdf.inputs
        sockets["Base Color"].default_value = (*rgb, 1)
        sockets["Metallic"].default_value = metal
        sockets["Roughness"].default_value = rough
        if name == "sapphire":
            # Opaque AR-coated surrogate for the rear group. A subdued
            # angle-dependent blue return below the reflected strip lights.
            sockets["Coat Weight"].default_value = 0.56
            sockets["Coat Roughness"].default_value = 0.105
            sockets["Coat Tint"].default_value = (0.39, 0.89, 1, 1)
            sockets["Thin Film Thickness"].default_value = 420
            sockets["Thin Film IOR"].default_value = 1.38
            facing = tree.nodes.new("ShaderNodeLayerWeight")
            facing.location = (-730, -50)
            gradient = tree.nodes.new("ShaderNodeValToRGB")
            gradient.location = (-520, -50)
            ramp = gradient.color_ramp
            ramp.interpolation = "EASE"
            ramp.elements[0].color = (0.008, 0.012, 0.082, 1)
            ramp.elements[1].color = (0.023, 0.004, 0.06, 1)
            ramp.elements.new(0.115).color = (0.003, 0.064, 0.29, 1)
            ramp.elements.new(0.295).color = (0.002, 0.29, 0.36, 1)
            ramp.elements.new(0.50).color = (0.069, 0.027, 0.205, 1)
            tree.links.new(facing.outputs["Facing"], gradient.inputs[0])
            tree.links.new(gradient.outputs[0], sockets["Base Color"])
        elif name in ("blued", "graphite", "indigo", "steel", "blue", "gold"):
            # Leaf grain runs along the die. Barrel stock has lathe marks.
            coords = tree.nodes.new("ShaderNodeTexCoord")
            grain = tree.nodes.new("ShaderNodeTexWave")
            grain.inputs["Scale"].default_value = 47
            grain.inputs["Distortion"].default_value = 1.7
            grain.inputs["Detail"].default_value = 1
            if name in ("blued", "graphite", "indigo"):
                grain.bands_direction = "Y"
            else:
                grain.wave_type = "RINGS"
                grain.rings_direction = "Z"
            polish = tree.nodes.new("ShaderNodeMath")
            polish.operation = "MULTIPLY_ADD"
            polish.inputs[1].default_value = 0.047
            polish.inputs[2].default_value = rough - 0.0235
            for i, node in enumerate((coords, grain, polish)):
                node.location = (-880 + 215 * i, -90)
            tree.links.new(coords.outputs["Object"], grain.inputs[0])
            tree.links.new(grain.outputs["Fac"], polish.inputs[0])
            tree.links.new(polish.outputs[0], sockets["Roughness"])
        elif name in ("ivory", "coral"):
            sockets["Coat Weight"].default_value = 0.35
    return result


def studio(bpy, recipe):
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.name = interval_stage.STAGE
    scene.world.use_nodes = False
    scene.world.color = interval_stage.SKY
    scene.use_nodes = False
    scene.frame_start, scene.frame_end, scene.frame_step = 1, recipe["frames"], 1
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = alloy_cycles.LOOK
    r, c = scene.render, scene.cycles
    r.engine = "CYCLES"
    r.fps, r.fps_base = recipe["fps"], 1
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.dither_intensity = 0
    r.use_border = r.film_transparent = r.use_motion_blur = False
    for key, value in alloy_cycles.BOUNCES.items():
        setattr(c, key, value)
    c.pixel_filter_type = "BOX"
    c.use_denoising = bpy.context.view_layer.cycles.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_prefilter = "ACCURATE"
    c.denoising_quality = "HIGH"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    return scene


def rig(bpy, scene):
    def area(name, xyz, power, size, color):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "RECTANGLE"
        lamp.size, lamp.size_y = size
        lamp.color, lamp.energy = color, power
        obj = bpy.data.objects.new(name, lamp)
        scene.collection.objects.link(obj)
        obj.visible_camera = False
        obj.location = xyz
        obj.rotation_euler = (-obj.location).to_track_quat("-Z", "Y").to_euler()
        return obj

    key = area("Key", (-3, 2, 4), 305, (2.86, 1.18), (1, 0.856, 0.69))
    area("North silk", (-1.4, 4.3, 3.1), 165, (4.4, 0.48), (0.40, 0.71, 1))
    area("Cyan rake", (3.5, -1.7, 1.05), 186, (2.5, 0.53), (0.26, 0.73, 1))
    area("Amber edge", (-3.9, -1.35, 0.34), 122, (1.65, 0.38), (1, 0.43, 0.17))
    area("Bounce", (-0.6, -3.7, 4.85), 220, (4.1, 3.1), (0.68, 0.80, 1))
    data = bpy.data.cameras.new("Track")
    data.type, data.lens, data.sensor_width = "PERSP", 59, 36
    data.sensor_fit = "HORIZONTAL"
    data.dof.use_dof = False
    camera = bpy.data.objects.new("Track", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    return camera, key


def build(bpy, plan):
    scene = studio(bpy, plan)
    camera, key = rig(bpy, scene)
    materials = palette(bpy)

    def fit(stock, name, bevel=0, parent=None, angle=0):
        obj = stock.install(bpy, materials, name, bevel)
        obj.parent = parent
        obj.rotation_euler.z = angle
        return obj

    body = fit(barrel(), "Bayonet")
    fit(lens(), "Sapphire | rear group", parent=body)
    fit(bezel(), "Inner retainer", parent=body)
    fit(dial(), "Azimuth | ceramic inlay", parent=body)
    driver = fit(cam(plan), "driver")
    fit(crown(plan["flutes"]), "Control crown", parent=driver)
    fit(indices(), "Vernier | index marks", parent=driver)
    for i in range(12):
        fit(grip(plan["flutes"], i), f"Grip {i + 1:02}", 0.005, driver)
    leaves = []
    for i in range(plan["blades"]):
        theta = tau * i / plan["blades"]
        fit(
            journal(0.72 * i, plan["pitch_radius"]), f"Journal {i + 1:02}", parent=body, angle=theta
        )
        finish = ("graphite", "blued", "indigo")[i % 3]
        vane = fit(leaf(plan, finish), f"Leaf {i + 1:02}", parent=body)
        vane.location = (*polar(plan["pitch_radius"], theta), 0)
        leaves.append((theta, vane))
    for frame in range(1, plan["frames"] + 1):
        p = pose(plan, frame)
        camera.data.shift_x = p["shift"]
        camera.data.shift_y = p["rise"]
        camera.data.keyframe_insert("shift_x", frame=frame)
        camera.data.keyframe_insert("shift_y", frame=frame)
        key.data.energy = p["watts"]
        key.data.keyframe_insert("energy", frame=frame)
        for obj, location in ((camera, p["eye"]), (key, p["key"])):
            obj.location = location
            obj.rotation_euler = (-obj.location).to_track_quat("-Z", "Y").to_euler()
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)
        for obj, angle in ((body, p["body"]), (driver, p["driver"])):
            obj.rotation_euler.z = angle
            obj.keyframe_insert("rotation_euler", index=2, frame=frame)
        for theta, vane in leaves:
            vane.rotation_euler.z = theta + pi - p["swing"]
            vane.keyframe_insert("rotation_euler", index=2, frame=frame)
    scene.frame_set(1)
    return scene
