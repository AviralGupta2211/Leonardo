"""Satsuma, a four-second porcelain tea service study. Run to emit the scene as JSON."""

import json
from itertools import pairwise
from math import atan, cos, hypot, pi, radians, sin

_FRAMES = 96
_SEAT = 3.02
_WELL = 0.14
_SAUCER = 1.29


def _palette():
    def glaze(rgb, rough, metal=0.0, finish=0):
        return {"base": rgb, "metal": metal, "rough": rough, "finish": finish}

    return {
        "Bone": glaze([0.84, 0.728, 0.55], 0.28, finish=2),
        "Rice": glaze([0.92, 0.855, 0.73], 0.23, finish=2),
        "Arita": glaze([0.014, 0.057, 0.255], 0.205, finish=2),
        "Ink": glaze([0.006, 0.018, 0.076], 0.25),
        "Shu": glaze([0.63, 0.039, 0.012], 0.195),
        "Madder": glaze([0.30, 0.012, 0.006], 0.24),
        "Brass": glaze([0.94, 0.57, 0.18], 0.245, 0.93, 1),
        "Gilt": glaze([0.99, 0.687, 0.29], 0.165, 0.96),
        "Slate": glaze([0.021, 0.032, 0.048], 0.39),
    }


def _belly(z):
    return 1.88 - 0.21 * (z - 1.64) ** 2


_WALL = tuple((_belly(i / 100), i / 100) for i in range(112, 241, 4))


def _round_arc(points, passes=2):
    """Chaikin corner cuts on the exposed arc only. Preserve both end joints."""
    for _ in range(passes):
        arc = [points[0]]
        for a, (r, z), b in zip(points, points[1:], points[2:]):
            for x, y in (a, b):
                arc.append(((3 * r + x) / 4, (3 * z + y) / 4))
        points = [*arc, points[-1]]
    return points


# Keep the profile coordinates in rows, following the contours.
# fmt: off
def _caddy(add):
    # Horizontal joins run through the thickness of the pot. Each new band
    # continues both contours of the previous one, leaving the inside hollow.
    add("Foot", "Ink", [
        (0.945, 0), (1.065, 0), (1.08, 0.005), (1.09, 0.022), (1.09, 0.046),
        (1.082, 0.083), (1.084, 0.103), (0.92, 0.103), (0.922, 0.03), (0.93, 0.01),
    ])
    add("FootWire", "Brass", [
        (0.92, 0.103), (1.084, 0.103), (1.093, 0.11), (1.094, 0.137),
        (1.089, 0.145), (0.92, 0.145),
    ])
    add("Heel", "Arita", [
        (0, 0.185), (0.9, 0.185), (0.914, 0.179), (0.92, 0.165), (0.92, 0.145),
        (1.089, 0.145), (1.093, 0.168), (1.107, 0.189), (1.14, 0.208),
        *_round_arc([
            (1.223, 0.232), (1.297, 0.262), (1.37, 0.30), (1.44, 0.348),
            (1.503, 0.403), (1.564, 0.47), (1.621, 0.55), (1.67, 0.634),
            (1.708, 0.716), (1.735, 0.79), (1.75, 0.847),
        ]), (1.757, 0.861),
        (1.768, 0.874), (1.776, 0.896), (1.778, 0.918), (1.776, 0.933),
        (1.778, 0.95), (_belly(0.98), 0.98), (1.62, 0.98), (1.581, 0.85),
        (1.53, 0.74), (1.46, 0.64), (1.38, 0.56), (1.29, 0.497),
        (1.19, 0.45), (1.08, 0.42), (0.94, 0.402), (0.74, 0.397), (0, 0.397),
    ])
    add("Hem", "Brass", [
        (1.62, 0.98), (_belly(0.98), 0.98), (1.798, 0.986),
        (1.808, 1.021), (_belly(1.03), 1.03), (1.636, 1.03),
    ])
    add("Selvedge", "Arita", [
        (1.636, 1.03), (_belly(1.03), 1.03), (_belly(1.087), 1.087), (1.65, 1.087),
    ])
    add("Thread", "Gilt", [
        (1.65, 1.087), (_belly(1.087), 1.087), (_belly(1.105), 1.105), (1.655, 1.105),
    ])
    add("Porcelain", "Bone", [
        (1.655, 1.105), (_belly(1.105), 1.105), *_WALL[:-1],
        *_round_arc([
            _WALL[-1], (1.736, 2.464), (1.71, 2.525),
            (1.68, 2.58), (1.646, 2.63), (1.608, 2.676),
        ]),
        (1.404, 2.676), (1.485, 2.596), (1.555, 2.498), (1.607, 2.38),
        (1.65, 2.24), (1.688, 2.08), (1.714, 1.92), (1.728, 1.76),
        (1.73, 1.6), (1.722, 1.44), (1.697, 1.28),
    ])
    add("ShoulderLine", "Arita", [
        (1.404, 2.676), (1.608, 2.676), (1.584, 2.701), (1.375, 2.701),
    ])
    add("Shoulder", "Bone", [
        (1.375, 2.701), *_round_arc([
            (1.584, 2.701), (1.545, 2.738), (1.499, 2.775),
            (1.437, 2.816), (1.364, 2.857), (1.32, 2.886), (1.293, 2.91),
            (1.278, 2.933), (1.274, 2.956), (1.28, 2.98),
        ]), (0.967, 2.98),
        (0.98, 2.94), (1.013, 2.902), (1.08, 2.862), (1.263, 2.777),
    ])
    # Rebate for the lid foot. Its flat land is wider than the bearing surface.
    add("Seat", "Arita", [
        (0.967, 2.98), (1.28, 2.98), (1.296, 2.995), (1.307, 3.017),
        (1.31, 3.045), (1.304, 3.069), (1.292, 3.087), (1.272, 3.1),
        (1.123, 3.1), (1.118, 3.083), (1.118, 3.035), (1.109, _SEAT),
        (0.989, _SEAT), (0.975, 3.015), (0.967, 3.002),
    ])
    add("Mouth", "Brass", [
        (1.123, 3.1), (1.272, 3.1), (1.254, 3.107), (1.221, 3.111),
        (1.149, 3.111), (1.134, 3.108),
    ])


# fmt: on


def _blossoms(add):
    # Small slip appliqués. Place each on the actual conical facet under
    # its centre, so the petals follow the curve of the belly independently.
    def bead(name, glaze, azimuth, z, radius, height):
        (r0, z0), (r1, z1) = next((a, b) for a, b in pairwise(_WALL) if a[1] <= z < b[1])
        slope = (r1 - r0) / (z1 - z0)
        r = r0 + slope * (z - z0)
        x, y = sin(azimuth), -cos(azimuth)
        angle = 0.5 * (pi / 2 + atan(slope))
        pose = [x * r, y * r, z, cos(angle), -y * sin(angle), x * sin(angle), 0]
        profile = [
            (0, 0),
            (0.8, 0),
            (0.92, 0.05),
            (0.98, 0.17),
            (1, 0.34),
            (0.96, 0.54),
            (0.84, 0.72),
            (0.65, 0.86),
            (0.39, 0.96),
            (0, 1),
        ]
        add(name, glaze, [(u * radius, v * height) for u, v in profile], pose)

    for i in range(10):
        azimuth = i * pi / 5
        scale, z, glaze = (0.62, 1.57, "Arita") if i % 2 else (1, 1.89, "Shu")
        bead(f"Heart{i}", "Gilt", azimuth, z, 0.109 * scale, 0.065 * scale)
        for j in range(5):
            a = 2 * pi * j / 5 + 0.37 * i
            dz = 0.276 * scale * cos(a) / hypot(1, 0.42 * (z - 1.64))
            da = 0.276 * scale * sin(a) / _belly(z)
            bead(f"Plum{i}_{j}", glaze, azimuth + da, z + dz, 0.15 * scale, 0.042 * scale)
        bead(f"Dew{i}", "Brass", azimuth + pi / 10, 2.07 if i % 2 else 1.48, 0.052, 0.03)


# fmt: off
def _lid(add):
    # All parts use the bearing plane as their local origin.
    add("Stopper", "Rice", [
        (0, -0.07), (0.679, -0.07), (0.743, -0.08), (0.785, -0.103),
        (0.814, -0.148), (0.824, -0.217), (0.836, -0.239), (0.859, -0.25),
        (0.89, -0.25), (0.91, -0.241), (0.923, -0.217), (0.942, -0.041),
        (0.945, -0.019), (0.954, 0.002), (0.965, 0.008), (0.982, 0.008),
        (0.995, 0), (1.073, 0),
        (1.085, 0.007), (1.092, 0.021), (1.092, 0.094), (1.104, 0.113),
        (1.131, 0.122), (0, 0.122),
    ])
    add("Eave", "Madder", [
        (0, 0.122), (1.131, 0.122), (1.269, 0.122), (1.326, 0.13),
        (1.367, 0.147), (1.392, 0.17), (1.402, 0.196), (0, 0.196),
    ])
    add("Edge", "Gilt", [
        (0, 0.196), (1.402, 0.196), (1.406, 0.205), (1.406, 0.227),
        (1.401, 0.236), (0, 0.236),
    ])
    add("Canopy", "Shu", [
        (0, 0.236), *_round_arc([
            (1.401, 0.236), (1.394, 0.256), (1.379, 0.277),
            (1.356, 0.295), (1.318, 0.312), (1.271, 0.325), (1.235, 0.33),
            (1.211, 0.34), (1.199, 0.355), (1.177, 0.372), (1.141, 0.392),
            (1.079, 0.42), (0.996, 0.451), (0.89, 0.483), (0.775, 0.511),
            (0.66, 0.534), (0.565, 0.549), (0.494, 0.555), (0.442, 0.555),
            (0.414, 0.549), (0.394, 0.534), (0.371, 0.526),
        ]), (0, 0.526),
    ])
    add("Rosette", "Brass", [
        (0, 0.526), (0.363, 0.526), (0.374, 0.535), (0.379, 0.55),
        (0.375, 0.564), (0.357, 0.576), (0.283, 0.588), (0.245, 0.603),
        (0.218, 0.636), (0.212, 0.667), (0.22, 0.69), (0, 0.69),
    ])
    add("Bud", "Arita", [
        (0, 0.69), *_round_arc([
            (0.22, 0.69), (0.261, 0.71), (0.297, 0.738),
            (0.321, 0.772), (0.334, 0.813), (0.332, 0.855), (0.32, 0.892),
            (0.297, 0.925), (0.259, 0.953), (0.212, 0.974), (0.16, 0.984),
            (0.117, 0.982), (0.098, 0.977),
        ]), (0, 0.977),
    ])
    add("Pollen", "Gilt", [
        (0, 0.977), (0.098, 0.977), (0.106, 0.99), (0.102, 1.007),
        (0.085, 1.021), (0.053, 1.031), (0, 1.035),
    ])


def _setting(emit, i, x, y, scale, color, contrast):
    def add(name, material, profile):
        scaled = [(r * scale, z * scale) for r, z in profile]
        emit(f"Cup{i}{name}", material, scaled, [x, y, 0, 1, 0, 0, 0])

    # The saucer turns up just outside a shallow, flat well for the ring foot.
    add("Dish", contrast, [
        (0, 0.045), (0.487, 0.045), (0.514, 0.034), (0.53, 0.006), (0.543, 0),
        (0.626, 0), (0.637, 0.009), (0.644, 0.049), (0.658, 0.069),
        (0.69, 0.081), (0.832, 0.107), (0.966, 0.142), (1.08, 0.18),
        (1.175, 0.219), (1.247, 0.256), (1.274, 0.279), (1.205, 0.279),
        (1.076, 0.235), (0.942, 0.203), (0.801, 0.18), (0.689, 0.17),
        (0.605, 0.168), (0.572, 0.162), (0.55, 0.146), (0.53, _WELL), (0, _WELL),
    ])
    add("DishLip", "Brass", [
        (1.205, 0.279), (1.274, 0.279), (_SAUCER, 0.3), (1.289, 0.316),
        (1.278, 0.325), (1.261, 0.324), (1.238, 0.314),
    ])
    add("Ring", "Bone", [
        (0.341, _WELL), (0.44, _WELL), (0.453, 0.148), (0.456, 0.165),
        (0.447, 0.192), (0.447, 0.212), (0.334, 0.212), (0.334, 0.153),
    ])
    add("Wire", "Gilt", [
        (0.334, 0.212), (0.447, 0.212), (0.456, 0.225), (0.456, 0.24),
        (0.449, 0.25), (0.334, 0.25),
    ])
    lining = [
        (0, 0.333), (0.339, 0.333), (0.458, 0.355), (0.531, 0.397),
        (0.617, 0.477), (0.682, 0.583), (0.732, 0.72), (0.77, 0.907),
        (0.79, 1.058), (0.823, 1.199), (0.833, 1.225), (0.863, 1.303),
    ]
    add("Bowl", color, [
        (0, 0.277), (0.306, 0.277), (0.327, 0.269), (0.334, 0.25), (0.449, 0.25),
        (0.46, 0.268), *_round_arc([
            (0.485, 0.28), (0.55, 0.304), (0.609, 0.338),
            (0.664, 0.386), (0.711, 0.445), (0.75, 0.515), (0.784, 0.599),
            (0.81, 0.691), (0.83, 0.794), (0.843, 0.903), (0.855, 1.025),
            (0.87, 1.116), (0.888, 1.195), (0.909, 1.256), (0.931, 1.303),
        ]),
        *reversed(lining),
    ])
    add("Glaze", "Rice", [
        *lining[:-2], (0.805, 1.199), (0.796, 1.17),
        (0.772, 1.066), (0.749, 0.918), (0.724, 0.786), (0.69, 0.664),
        (0.645, 0.561), (0.588, 0.483), (0.519, 0.426), (0.44, 0.388),
        (0.36, 0.367), (0.263, 0.358), (0, 0.358),
    ])
    # A fine cobalt brush line just inside each cup.
    add("Stroke", "Arita", [
        (0.805, 1.199), lining[-3], lining[-2], (0.812, 1.225),
    ])
    add("Brim", "Rice", [
        (0.812, 1.225), lining[-2], lining[-1], (0.841, 1.303), (0.819, 1.247),
    ])
    add("Lip", "Gilt", [
        (0.841, 1.303), (0.931, 1.303), (0.943, 1.33), (0.942, 1.342),
        (0.932, 1.351), (0.91, 1.354), (0.887, 1.351), (0.867, 1.341),
    ])


# fmt: on


def _layout(edit):
    # Angle from the front, diameter scale and extra breathing room. Lay out
    # from left to right, preserving a gap even between adjacent saucers.
    settings = (
        [(-70, 0.86, 0.16), (-6, 0.73, 0.1), (65, 0.81, 0.25)]
        if edit
        else [(-63, 1, 0.11), (67, 0.94, 0.18)]
    )
    for i, (angle, scale, gap) in enumerate(settings):
        distance = _belly(1.64) + _SAUCER * scale + gap
        yield i, distance * sin(radians(angle)), -distance * cos(radians(angle)), scale


def _ease(t):
    t = max(0, min(1, t))
    return t * t * t * (10 + t * (6 * t - 15))


def _motion(edit):
    lid, camera = [], []
    lights = [
        {"id": name, "radius": r, "poses": []}
        for name, r in (("Key", 2.15), ("Pearl", 1.46), ("Sun", 0.94), ("Bounce", 1.52))
    ]
    for frame in range(_FRAMES):
        t = frame / (_FRAMES - 1)
        sweep = (1 - cos(pi * t)) / 2
        rise = _ease((t - 0.08) / 0.44) * _ease((0.95 - t) / 0.39)
        # The tenon moves axially until it clears the mouth, and on return
        # straightens before re-entering it. Drift continues across the apex.
        drift = _ease((t - 0.25) / 0.29) * _ease((0.795 - t) / 0.25)
        tilt = radians(-12) * drift
        lid.append(
            [
                -drift * (0.74 + 0.43 * sweep),
                drift * 0.47,
                _SEAT + 1.58 * rise,
                cos(tilt / 2),
                0,
                sin(tilt / 2),
                0,
            ]
        )

        # Crane up to see into the pot, then settle on the other side.
        crane = sin(pi * t) ** 2
        yaw = radians(-21 + 42 * sweep)
        elevation = radians(22 + 11 * crane + 0.5 * sweep)
        distance = 15.6 - 1.05 * crane
        horizontal = distance * cos(elevation)
        tx = -0.06 - 0.04 * drift
        ty = -0.7 if edit else -0.4
        tz = 1.49 - 0.18 * crane if edit else 1.37 + 0.08 * sweep
        tz += 1.05 * rise - 0.09 * crane
        camera.append(
            [
                tx + horizontal * sin(yaw),
                ty - horizontal * cos(yaw),
                tz + distance * sin(elevation),
                tx,
                ty,
                tz,
                22.6 + 3.3 * crane + 4.1 * rise + (1.7 if edit else 0),
            ]
        )

        key = radians(-68 + 48 * sweep)
        lights[0]["poses"].append(
            [6.2 * sin(key), -6.2 * cos(key), 8.2 + 2.7 * crane, 19, 16, 12.7]
        )
        lights[1]["poses"].append([4.9, 2.8 - 2 * sweep, 8.15, 11, 15.4, 22])
        lights[2]["poses"].append([2.4 - 6 * sweep, 4.7, 6.1 + 1.2 * crane, 26, 13, 5])
        lights[3]["poses"].append([6.8, -9.5, 1.8, 7.5, 8.2, 11])
    return lid, camera, lights


def build(edit=False) -> dict:
    """Build the two-place service, or three smaller tasting cups with edit=True."""
    objects = []
    lid, camera, lights = _motion(edit)

    def add(name, material, profile, pose=None, *, poses=None):
        if poses is None:
            poses = [list(pose or [0, 0, 0, 1, 0, 0, 0]) for _ in range(_FRAMES)]
        objects.append(
            {
                "id": name,
                "material": material,
                "profile": [list(p) for p in profile],
                "poses": poses,
            }
        )

    add("Stage", "Slate", [(0, -0.4), (35, -0.4), (35, 0), (0, 0)])
    _caddy(add)
    _blossoms(add)
    _lid(lambda name, mat, profile: add(name, mat, profile, poses=lid))
    colors = [("Arita", "Madder"), ("Shu", "Ink"), ("Bone", "Arita")]
    for i, x, y, scale in _layout(edit):
        _setting(add, i, x, y, scale, *colors[i])

    return {
        "version": 1,
        "name": "Satsuma",
        "materials": _palette(),
        "objects": objects,
        "camera": camera,
        "lights": lights,
    }


if __name__ == "__main__":
    print(json.dumps(build(), separators=(",", ":"), allow_nan=False))
