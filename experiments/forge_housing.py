"""Machined lower case for the horizontal spur trains from transmission.design.

Coordinates are in scene units. The case owns the blind bores, not the shafts.
All profiles run from the bore outward across the visible face, then down.
"""

from dataclasses import dataclass, field
from itertools import pairwise
from math import atan2, ceil, cos, pi, radians, sin, sqrt, tau

_DECK = -0.065
_BASE = -0.42
_TRACK_Z = -0.068

# Linear RGB, metallic fraction, roughness. Keep the large fields quiet.
_FINISHES = {
    "Graphite": ((0.039, 0.049, 0.064), 0.69, 0.42),
    "Skirt": ((0.023, 0.030, 0.040), 0.65, 0.38),
    "Milled": ((0.108, 0.136, 0.163), 0.84, 0.29),
    "Land": ((0.068, 0.086, 0.108), 0.77, 0.34),
    "Well": ((0.014, 0.020, 0.027), 0.55, 0.47),
    "Gasket": ((0.005, 0.007, 0.010), 0.06, 0.58),
    "Black oxide": ((0.021, 0.026, 0.034), 0.81, 0.29),
    "Honed": ((0.26, 0.306, 0.36), 0.94, 0.245),
    "Bearing steel": ((0.59, 0.64, 0.69), 0.98, 0.185),
    "Champagne": ((0.64, 0.425, 0.208), 0.92, 0.29),
    "Shim": ((0.28, 0.18, 0.095), 0.89, 0.32),
    "Studio slate": ((0.032, 0.039, 0.049), 0.08, 0.56),
}
# Only the race objects are concentric about their own local origins.
_TURNED = {"Ground race": "Honed", "Race chamfer": "Bearing steel"}


def _point(center, radius, angle):
    return center[0] + radius * cos(angle), center[1] + radius * sin(angle)


@dataclass
class _Part:
    name: str
    center: tuple = (0, 0)
    vertices: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    finishes: list = field(default_factory=list)

    def row(self, xy, z):
        first = len(self.vertices)
        self.vertices.extend((x, y, z) for x, y in xy)
        return list(range(first, len(self.vertices)))

    def circle(self, center, radius, z, count, angle=0):
        return self.row((_point(center, radius, angle + tau * i / count) for i in range(count)), z)

    def face(self, finish, loop):
        self.faces.append(tuple(loop))
        self.finishes.append(finish)

    def bridge(self, finish, a, b):
        # A coarse inner polygon can meet a finer circular rim (socket heads).
        step, remainder = divmod(len(b), len(a))
        if remainder or not step:
            raise ValueError("incompatible rings")
        for i, start in enumerate(a):
            arc = b[i * step : (i + 1) * step]
            self.face(finish, [start, *arc, b[((i + 1) * step) % len(b)], a[(i + 1) % len(a)]])

    def turn(self, center, profile, count=144, *, solid=False, angle=0):
        """A finish labels the band arriving at that radius and height."""
        first = last = None
        for radius, z, finish in profile:
            ring = self.circle(center, radius, z, count, angle)
            if last is None:
                first = ring
            else:
                self.bridge(finish, last, ring)
            last = ring
        if solid:
            self.bridge(profile[0][2], last, first)
        return first, last


def _perimeter(axes):
    """Sample the fastener line and its outward normals, starting at +X.

    Each waist is a reverse arc tangent to both neighbouring lobes. Offsetting
    along the same normals preserves tangency down the entire case wall.
    """
    waist = 0.56
    upper = []

    def arc(center, radius, start, end):
        steps = ceil(radius * (end - start) / 0.022)
        for i in range(steps):
            a = start + (end - start) * i / steps
            upper.append((*_point(center, radius, a), a))

    start = 0
    for i in range(len(axes) - 1, 0, -1):
        right, r = axes[i]
        left, s = axes[i - 1]
        d = right[0] - left[0]
        a, b = s + 0.156 + waist, r + 0.156 + waist
        x = (d * d + a * a - b * b) / (2 * d)
        y = sqrt(a * a - x * x)
        end = atan2(y, x - d)
        arc(right, r + 0.156, start, end)
        start = atan2(y, x)
        arc((left[0] + x, left[1] + y), -waist, end, start)
    left, s = axes[0]
    arc(left, s + 0.156, start, pi)
    mirror = [(x, 2 * left[1] - y, -a) for x, y, a in upper[:0:-1]]
    return upper + [(left[0] - s - 0.156, left[1], pi)] + mirror


def _case_wall(case, path):
    # Deck engraving, bright break on the rolled shoulder, then a shadow
    # rebate, compression seal, thin metal shim and stepped lower casting.
    prior = None
    for offset, z, finish in (
        (0.074, _DECK, None),
        (0.079, -0.070, "Land"),
        (0.087, -0.070, "Well"),
        (0.092, _DECK, "Milled"),
        (0.118, _DECK, "Graphite"),
        (0.134, -0.081, "Milled"),
        (0.139, -0.091, "Land"),
        (0.139, -0.194, "Graphite"),
        (0.134, -0.199, "Land"),
        (0.122, -0.199, "Skirt"),
        (0.122, -0.207, "Gasket"),
        (0.129, -0.207, "Shim"),
        (0.129, -0.213, "Shim"),
        (0.122, -0.213, "Shim"),
        (0.122, -0.221, "Gasket"),
        (0.132, -0.221, "Skirt"),
        (0.137, -0.226, "Land"),
        (0.137, -0.250, "Graphite"),
        (0.114, -0.273, "Skirt"),
        (0.114, -0.368, "Skirt"),
        (0.105, -0.377, "Land"),
        (0.077, -0.377, "Skirt"),
        (0.077, -0.414, "Black oxide"),
        (0.071, _BASE, "Skirt"),
    ):
        ring = case.row((_point((x, y), offset, a) for x, y, a in path), z)
        if prior is None:
            outer = ring
        else:
            case.bridge(finish, prior, ring)
        prior = ring
    case.face("Skirt", prior[::-1])
    return outer


def _pierced_band(part, finish, inner, outer, holes, *, reverse=False):
    """Split a planar annulus at the radial diameter of each through-hole.

    Boundaries are CCW. Hole vertex zero points out along the local normal.
    Each span is one editable polygon, without booleans or overlapping caps.
    """
    for i, (end, right) in enumerate(holes):
        start, left = holes[i - 1]
        outside = outer[start : end + 1] if i else outer[start:] + outer[: end + 1]
        inside = inner[start : end + 1] if i else inner[start:] + inner[: end + 1]
        loop = (
            left[len(left) // 2 :: -1]
            + outside
            + [right[0]]
            + right[: len(right) // 2 - 1 : -1]
            + inside[::-1]
        )
        part.face(finish, loop[::-1] if reverse else loop)


def _socket(part, center, angle):
    # The key seats against six flat walls, with a lead-in and a blind floor.
    floor = part.circle(center, 0.021, -0.103, 6, angle)
    part.face("Well", floor)
    wall = part.circle(center, 0.021, -0.076, 6, angle)
    lip = part.circle(center, 0.024, -0.073, 6, angle)
    part.bridge("Black oxide", floor, wall)
    part.bridge("Land", wall, lip)
    crown, base = part.turn(
        center,
        [
            (0.041, -0.073, None),
            (0.046, -0.078, "Milled"),
            (0.046, -0.113, "Black oxide"),
            (0.043, -0.116, "Black oxide"),
            (0.025, -0.116, "Black oxide"),
            (0.025, -0.174, "Black oxide"),
        ],
        48,
        angle=angle,
    )
    part.bridge("Black oxide", lip, crown)
    part.face("Black oxide", base[::-1])


def _flange(case, path, screws, pins, count):
    outer = _case_wall(case, path)
    inner = case.row((_point((x, y), -0.074, a) for x, y, a in path), _DECK)
    # Half-pitch at both ends. Two smaller locating dowels lie between bolts.
    n = len(path)
    locations = {round((i + 0.5) * n / count): False for i in range(count)}
    opposite = round(n / count)
    locations.update({opposite: True, opposite + n // 2: True})
    holes = []
    for i, pin in sorted(locations.items()):
        x, y, normal = path[i]
        center = (x, y)
        if pin:
            top, bottom = pins.turn(center, [(0.024, -0.060, None), (0.024, -0.174, "Honed")], 48)
            pins.face("Honed", top)
            pins.face("Honed", bottom[::-1])
            r = 0.025
        else:
            _socket(screws, center, 0.71 * i)
            r = 0.054
        profile = [(0.025 if pin else 0.027, -0.176, None)]
        if not pin:
            profile.extend(
                [(0.027, -0.117, "Well"), (r - 0.004, -0.117, "Well"), (r, -0.113, "Well")]
            )
        profile.extend([(r, -0.071, "Skirt"), (r + 0.006, _DECK, "Milled")])
        floor, mouth = case.turn(center, profile, 48, angle=normal)
        case.face("Well", floor)
        holes.append((i, mouth))
    _pierced_band(case, "Graphite", inner, outer, holes)
    return inner


def _pocket(case, center, pitch, seat):
    # A deep central shaft pilot and bearing counterbore, surrounded by a
    # shallow relief with two turned witness lines visible through the web.
    rim = 0.856 * pitch
    floor, mouth = case.turn(
        center,
        [
            (0.070, -0.184, None),
            (0.070, -0.139, "Well"),
            (0.075, -0.134, "Land"),
            (seat, -0.134, "Well"),
            (seat, -0.075, "Skirt"),
            (seat + 0.006, -0.069, "Milled"),
            (seat + 0.018, -0.069, "Land"),
            (seat + 0.025, -0.076, "Milled"),
            (seat + 0.025, -0.098, "Skirt"),
            (seat + 0.031, -0.104, "Graphite"),
            (rim - 0.051, -0.104, "Well"),
            (rim - 0.048, -0.107, "Land"),
            (rim - 0.040, -0.107, "Well"),
            (rim - 0.037, -0.104, "Graphite"),
            (rim - 0.022, -0.104, "Well"),
            (rim - 0.016, -0.098, "Land"),
            (rim - 0.016, -0.075, "Skirt"),
            (rim - 0.006, _DECK, "Milled"),
            (rim, _DECK, "Land"),
        ],
    )
    case.face("Well", floor)
    return mouth


def _deck(case, inner, mouths):
    # Two faces meet along the shaft centreline between the circular pockets.
    upper = inner[: len(inner) // 2 + 1]
    lower = inner[len(inner) // 2 :] + inner[:1]
    for loop in mouths:
        upper.extend(loop[len(loop) // 2 :: -1])
    for loop in reversed(mouths):
        lower.extend([loop[0]] + loop[: len(loop) // 2 - 1 : -1])
    case.face("Graphite", upper)
    case.face("Graphite", lower)


def _races(fixed, rotating, track, ball, seat):
    lo, hi = track - ball, track + ball
    fixed.turn(
        (0, 0),
        [
            (hi + 0.002, -0.068, "Race chamfer"),
            (hi + 0.009, -0.059, "Race chamfer"),
            (hi + 0.009, -0.032, "Honed"),
            (hi + 0.014, -0.027, "Race chamfer"),
            (seat - 0.013, -0.027, "Ground race"),
            (seat - 0.010, -0.030, "Milled"),
            (seat - 0.006, -0.030, "Land"),
            (seat - 0.001, -0.035, "Honed"),
            (seat - 0.001, -0.129, "Land"),
            (seat - 0.005, -0.133, "Land"),
            (hi + 0.010, -0.133, "Skirt"),
            (hi + 0.010, -0.087, "Honed"),
        ],
        solid=True,
    )
    rotating.turn(
        (0, 0),
        [
            (0.066, -0.022, "Land"),
            (0.072, -0.016, "Race chamfer"),
            (0.090, -0.016, "Ground race"),
            (0.096, -0.022, "Race chamfer"),
            (0.096, -0.034, "Land"),
            (0.102, -0.040, "Milled"),
            (lo - 0.036, -0.040, "Land"),
            (lo - 0.032, -0.036, "Milled"),
            (lo - 0.032, -0.028, "Land"),
            (lo - 0.027, -0.023, "Race chamfer"),
            (lo - 0.014, -0.023, "Ground race"),
            (lo - 0.009, -0.028, "Race chamfer"),
            (lo - 0.009, -0.059, "Honed"),
            (lo - 0.002, -0.068, "Bearing steel"),
            (lo - 0.010, -0.087, "Bearing steel"),
            (lo - 0.010, -0.124, "Land"),
            (0.066, -0.124, "Skirt"),
        ],
        solid=True,
    )


def _ball(part, center, radius):
    # Uniform metal spheres, so their individual spin is visually invariant.
    rings = []
    for j in range(1, 16):
        a = pi * j / 16
        rings.append(part.circle(center, radius * sin(a), _TRACK_Z + radius * cos(a), 28))
    for a, b in pairwise(rings):
        part.bridge("Bearing steel", a, b)
    for sign, ring in [(1, rings[0]), (-1, rings[-1][::-1])]:
        pole = part.row([center], _TRACK_Z + sign * radius)[0]
        for i, vertex in enumerate(ring):
            part.face("Bearing steel", (pole, ring[i - 1], vertex))


def _retainer(part, track, ball, count):
    """A perforated bronze separator above the equator of the rolling elements."""
    top, bottom = [], []
    for i in range(count):
        angle = tau * i / count
        center = _point((0, 0), track, angle)
        _ball(part, center, ball)
        low, high = part.turn(
            center,
            [
                (ball, -0.058, None),
                (ball, -0.052, "Shim"),
                (ball + 0.002, -0.050, "Champagne"),
            ],
            28,
            angle=angle,
        )
        top.append((i * 12, high))
        bottom.append((i * 12, low))

    def edge(side, height):
        return part.circle((0, 0), track + side * (ball + 0.006), height, count * 12)

    inner, outer = edge(-1, -0.050), edge(1, -0.050)
    foot, heel = edge(-1, -0.058), edge(1, -0.058)
    _pierced_band(part, "Champagne", inner, outer, top)
    _pierced_band(part, "Shim", foot, heel, bottom, reverse=True)
    part.bridge("Shim", foot, inner)
    part.bridge("Shim", outer, heel)


def _geometry(plan):
    """Yield each mesh together with its wheel (if moving) and speed fraction."""
    axes = [(tuple(w["center"]), w["teeth"] * plan["module"] / 2) for w in plan["wheels"]]
    case = _Part("Lower case")
    screws = _Part("Socket caps")
    pins = _Part("Locating dowels")
    inner = _flange(case, _perimeter(axes), screws, pins, 4 + 2 * len(axes))
    mouths = []
    for spec, (center, pitch) in zip(plan["wheels"], axes, strict=True):
        track, ball = 0.49 * pitch, 0.012 + 0.041 * pitch
        seat = track + ball + 0.046
        mouths.append(_pocket(case, center, pitch, seat))
        name = spec["id"].title()
        fixed = _Part(name + " outer race", center)
        rotating = _Part(name + " inner race", center)
        cage = _Part(name + " separator and balls", center)
        _races(fixed, rotating, track, ball, seat)
        _retainer(cage, track, ball, round(tau * track / (3.1 * ball)))
        yield fixed, None, 0
        yield rotating, spec, 1
        # Rolling between a stationary outer ring and a driven inner ring.
        yield cage, spec, (track - ball) / (2 * track)
    _deck(case, inner, mouths)
    yield case, None, 0
    yield screws, None, 0
    yield pins, None, 0
    table = _Part("Studio tabletop")
    plane = table.row([(-40, -40), (40, -40), (40, 40), (-40, 40)], _BASE - 0.0002)
    table.face("Studio slate", plane)
    yield table, None, 0


def _material(bpy, finish):
    rgb, metallic, roughness = _FINISHES[finish]
    material = bpy.data.materials.new("Case | " + finish)
    material.use_nodes = True
    material.diffuse_color = (*rgb, 1)
    material.metallic = metallic
    material.roughness = roughness
    inputs = material.node_tree.nodes.get("Principled BSDF").inputs
    inputs["Base Color"].default_value = material.diffuse_color
    inputs["Metallic"].default_value = metallic
    inputs["Roughness"].default_value = roughness
    return material


def _materials():
    import bpy

    if __package__:
        from . import gear_finish
    else:  # Blender script with experiments on sys.path
        import gear_finish

    materials = {name: _material(bpy, name) for name in _FINISHES}
    for name, base in _TURNED.items():
        rgb, metallic, roughness = _FINISHES[base]
        materials[name] = gear_finish._metal("Case | " + name, rgb, roughness, metallic)
    return materials


def _animate(obj, spec, fraction, current):
    for frame in (1, 96):
        angle = spec["phase"] + spec["omega"] * (frame - 1) / 95
        obj.rotation_euler.z = fraction * angle
        obj.keyframe_insert("rotation_euler", index=2, frame=frame)
    for curve in obj.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    obj.rotation_euler.z = fraction * (spec["phase"] + spec["omega"] * (current - 1) / 95)


def create_housing(plan):
    """Add the case to the current scene once, leaving wheels and scene settings alone."""
    import bpy

    collection = bpy.data.collections.new("Transmission | Case and bearings")
    bpy.context.scene.collection.children.link(collection)
    materials = _materials()
    for part, spec, fraction in _geometry(plan):
        mesh = bpy.data.meshes.new(part.name)
        mesh.from_pydata(part.vertices, [], part.faces)
        slots = {}
        for finish in dict.fromkeys(part.finishes):
            slots[finish] = len(slots)
            mesh.materials.append(materials[finish])
        mesh.polygons.foreach_set("material_index", [slots[key] for key in part.finishes])
        mesh.update()
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=radians(21))
        obj = bpy.data.objects.new(part.name, mesh)
        obj.location = (*part.center, 0)
        collection.objects.link(obj)
        if part.name == "Locating dowels":
            bevel = obj.modifiers.new("Pin edge break", "BEVEL")
            bevel.limit_method = "ANGLE"
            bevel.width = 0.0025
            bevel.segments = 3
            bevel.harden_normals = True
            obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
        if spec is not None:
            _animate(obj, spec, fraction, bpy.context.scene.frame_current_final)
    return collection
