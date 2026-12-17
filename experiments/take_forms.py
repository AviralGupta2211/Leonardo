"""Section-built products. Geometry functions also run without Blender."""

import itertools
import math


def sections(stations, steps=5):
    """Monotone cubic Hermite interpolation of equally indexed design sections.

    Stop a component at local extrema. In particular, a level tread stays level
    and a rounded toe cannot overshoot the end of the outsole.
    """
    slopes = [tuple(b - a for a, b in zip(p, q)) for p, q in itertools.pairwise(stations)]
    tangents = [slopes[0]]
    for left, right in itertools.pairwise(slopes):
        tangents.append(tuple(2 * a * b / (a + b) if a * b > 0 else 0 for a, b in zip(left, right)))
    tangents.append(slopes[-1])
    for i, (a, b) in enumerate(itertools.pairwise(stations)):
        for j in range(steps):
            u = j / steps
            yield tuple(
                x + (y - x) * u * u * (3 - 2 * u) + u * (1 - u) * ((1 - u) * m - u * n)
                for x, y, m, n in zip(a, b, tangents[i], tangents[i + 1])
            )
    yield stations[-1]


def loft(rings, loop=False):
    """Join consistently wound closed contours, optionally returning through a bore."""
    rings = list(rings)
    n = len(rings[0])
    if n < 3 or len(rings) < 2 or any(len(r) != n for r in rings):
        raise ValueError("Incompatible section contours")
    verts = list(itertools.chain.from_iterable(rings))
    faces = []
    for j in range(len(rings) if loop else len(rings) - 1):
        a, b = j * n, ((j + 1) % len(rings)) * n
        for i in range(n):
            k = (i + 1) % n
            faces.append((a + i, a + k, b + k, b + i))
    if not loop:
        faces.extend((tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))))
    return verts, faces


def shell(s, name, rings, material, loop=False):
    o = s.mesh(name, *loft(rings, loop), material)
    if not loop:
        for face in o.data.polygons[-2:]:
            face.use_smooth = False
    return o


def rounded(x, y, r):
    """Four circular corners joined by straight tangents."""
    return [
        (sx * (x - r) + r * math.cos(a), sy * (y - r) + r * math.sin(a))
        for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1)))
        for j in range(13)
        for a in [(i + j / 12) * math.pi / 2]
    ]


def sleeve(s, name, x, y, bottom, top, r, bore, material):
    edge = min((r - bore) * 0.35, 0.008)
    return s.lathe(
        name,
        [
            (r - edge, bottom),
            (r, bottom + edge),
            (r, top - edge),
            (r - edge, top),
            (bore, top),
            (bore, bottom),
        ],
        material,
        (x, y, 0),
        48,
        seal=False,
    )


def luggage(s):
    top = 4.32
    s.height, s.width, s.depth, s.front = top + 0.21, 2.76, 0.88, 0
    tire = s.part("wheels", "black", 0.53, "Rubber tread")
    rail = s.part("rails", s.steel, 0.22)
    grip = s.part("handle", s.black, 0.38)
    edge = s.part("trim", s.black, 0.44)

    def panel(depth, inset, side=1):
        return [
            (side * x, -side * depth, 2.42 + z)
            for x, z in rounded(1.36 - inset, 1.9 - inset, 0.29 - inset)
        ]

    for side in (-1, 1):
        shell(
            s,
            "Compression shell",
            [
                panel(d, r, side)
                for d, r in (
                    (0.045, 0.05),
                    (0.065, 0.018),
                    (0.093, 0),
                    (0.57, 0),
                    (0.665, 0.009),
                    (0.74, 0.04),
                    (0.798, 0.09),
                    (0.829, 0.155),
                    (0.84, 0.222),
                )
            ],
            s.body_material,
        )
        s.pipe("Edge welt", panel(0.098, 0.003, side), 0.015, edge, True, True)
        # Rolled ribs taper into the front and rear panels.
        for i in range(-4, 5):
            h = 1.61 - 0.027 * abs(i) ** 1.6
            shell(
                s,
                "Pressed flute",
                [
                    [
                        (side * (x + i * 0.236), -side * d, z + 2.42)
                        for x, z in rounded(w, h - 0.087 + w, w * 0.94)
                    ]
                    for d, w in ((0.829, 0.087), (0.843, 0.078), (0.866, 0.057), (0.875, 0.028))
                ],
                s.body_material,
            )
    shell(s, "Zip tape", [panel(d, 0.021) for d in (-0.08, 0.08)], edge)
    s.pipe("Coil seam", panel(0, 0.018), 0.012, s.part("trim", s.metal), True, True)
    for x, y in itertools.product((-1.08, 1.08), (-0.575, 0.575)):
        s.box("Reinforced corner", (x, y, 0.536), (0.47, 0.414, 0.18), edge, 0.087)
        s.cyl("Swivel bearing", 0.144, 0.105, 0.42, s.black, x=x, y=y)
        s.box("Caster fork", (x, y, 0.279), (0.121, 0.302, 0.317), edge, 0.056)
        for sign in (-1, 1):
            cx = x + sign * 0.115
            s.cyl("Spinner wheel", 0.197, 0.106, 0.197, tire, 0.031, cx, y, "x")
            s.cyl("Hub", 0.122, 0.012, 0.197, edge, 0.005, cx + sign * 0.053, y, "x")
            s.cyl("Axle end", 0.043, 0.015, 0.197, s.metal, 0.005, cx + sign * 0.061, y, "x")
    # Two sliding tubes per side with retained overlaps at both travel limits.
    # The upper stage is articulated relative to the first, including its grip.
    gap, y, travel = 0.568, 0.453, 1.06
    s.box("Handle recess", (0, y, top), (1.58, 0.372, 0.083), edge, 0.041)
    for x in (-gap, gap):
        sleeve(s, "Rail socket", x, y, top - 0.085, top + 0.076, 0.109, 0.082, edge)
    outer = s.group("Telescoping rails", (0, y, top))
    for x in (-gap, gap):
        sleeve(s, "Lower rail", x, 0, -travel - 0.14, 0.078, 0.078, 0.062, rail)
        sleeve(s, "Guide bush", x, 0, 0.068, 0.095, 0.085, 0.059, edge)
    inner = s.group("Handle carriage")
    for x in (-gap, gap):
        sleeve(s, "Upper rail", x, 0, -travel - 0.136, 0.156, 0.056, 0.042, rail)
        s.box("Grip ferrule", (x, 0, 0.163), (0.201, 0.225, 0.134), grip, 0.051)
    s.box("Crossbar", (0, 0, 0.183), (1.342, 0.226, 0.148), grip, 0.069)
    s.box("Release key", (0, 0, 0.254), (0.361, 0.112, 0.032), s.part("trim", s.metal), 0.015)
    for stage in (outer, inner):
        s.move(stage, (0, 0, travel))
    s.parent = s.root
    s.pipe(
        "Carry loop",
        [
            (-0.47, -0.322, top - 0.021),
            (-0.394, -0.322, top + 0.053),
            (0, -0.322, top + 0.093),
            (0.394, -0.322, top + 0.053),
            (0.47, -0.322, top - 0.021),
        ],
        0.054,
        grip,
    )


def supported(points):
    """Roll a long article onto the lower hull segment straddling its origin.

    Rigid rotation preserves thickness, unlike flattening the underside. Collapse
    rows to their lowest point before constructing the monotone hull in XZ.
    """
    bottom = {}
    for x, _, z in points:
        bottom[x] = min(bottom.get(x, z), z)
    hull = []
    for x, z in sorted(bottom.items()):
        while len(hull) >= 2:
            (a, h), (b, k) = hull[-2:]
            if (k - h) * (x - b) < (z - k) * (b - a):
                break
            hull.pop()
        hull.append((x, z))
    (a, h), (b, k) = next((p, q) for p, q in itertools.pairwise(hull) if p[0] <= 0 <= q[0])
    angle = math.atan2(k - h, b - a)
    c, d = math.cos(angle), math.sin(angle)
    return [(c * x + d * z, y, c * (z - h) - d * (x - a)) for x, y, z in points]


def cutlery(tines=4):
    """Forge a continuous blank. At the last full row each alternate bay
    becomes a slot. The uncut bays continue into independently tapered tips.
    A zero count retains the full width and dishes the centre of each row.
    """
    # X, half breadth, underside centre, stock thickness, edge lift.
    stock = [
        (-2.29, 0.028, 0.034, 0.046, 0),
        (-2.266, 0.116, 0.018, 0.069, 0),
        (-2.207, 0.181, 0.004, 0.084, -0.009),
        (-2.08, 0.211, 0, 0.089, -0.013),
        (-1.78, 0.194, 0.026, 0.081, -0.014),
        (-1.26, 0.154, 0.088, 0.075, -0.012),
        (-0.47, 0.109, 0.162, 0.068, -0.009),
        (0.28, 0.091, 0.22, 0.061, -0.006),
        (0.535, 0.099, 0.23, 0.056, 0),
    ]
    if tines:
        stock.extend(
            [
                (0.734, 0.14, 0.199, 0.052, 0.011),
                (0.932, 0.226, 0.126, 0.049, 0.024),
                (1.068, 0.267, 0.069, 0.048, 0.031),
                (1.221, 0.273, 0.026, 0.046, 0.033),
            ]
        )
    else:
        stock.extend(
            [
                (0.708, 0.143, 0.228, 0.049, 0.02),
                (0.86, 0.271, 0.139, 0.041, 0.081),
                (1.06, 0.384, 0.054, 0.034, 0.162),
                (1.348, 0.447, 0.002, 0.032, 0.216),
                (1.587, 0.435, 0.009, 0.031, 0.221),
                (1.847, 0.369, 0.059, 0.03, 0.187),
                (2.078, 0.255, 0.15, 0.028, 0.123),
                (2.229, 0.135, 0.237, 0.027, 0.055),
                (2.278, 0.052, 0.283, 0.026, 0.013),
                (2.287, 0.014, 0.295, 0.025, 0.002),
            ]
        )
    # Multiple samples across each tine give a broad centre and rolled edges.
    bays = max(1, tines)
    pitch = 2 / (bays - 0.23)
    span = 0.77 * pitch
    samples = 4 if tines else 32
    columns = [-1 + i * pitch + span * j / samples for i in range(bays) for j in range(samples + 1)]
    verts, faces = [], []

    def row(x, w, z, thick, lift, coords):
        start = len(verts)
        for v in coords:
            floor = z + lift * v * v
            verts.extend([(x, w * v, floor), (x, w * v, floor + thick + 0.008 * (1 - v * v))])
        return list(range(start, len(verts), 2))

    def end(a, b):
        faces.append((a, b, b + 1, a + 1))

    def join(prev, cur):
        for (a, b), (c, d) in zip(itertools.pairwise(prev), itertools.pairwise(cur)):
            faces.extend(((a, b, d, c), (a + 1, c + 1, d + 1, b + 1)))
        a, b, c, d = prev[0], prev[-1], cur[0], cur[-1]
        faces.extend(((a, c, c + 1, a + 1), (b, b + 1, d + 1, d)))

    last = None
    for station in sections(stock, 6):
        line = row(*station, columns)
        if last is None:
            for a, b in itertools.pairwise(line):
                end(b, a)
        else:
            join(last, line)
        last = line
    if not tines:
        for a, b in itertools.pairwise(last):
            end(a, b)
    for i in range(tines):
        j = i * (samples + 1)
        if i:
            end(last[j - 1], last[j])
        tip = last[j : j + samples + 1]
        center = columns[j] + span / 2
        path = [
            (1.221, 0.273, 0.026, 0.046, 0.033, 1),
            (1.28, 0.272, 0.013, 0.045, 0.032, 0.88),
            (1.49, 0.267, 0, 0.043, 0.029, 0.79),
            (1.84, 0.251, 0.033, 0.038, 0.022, 0.64),
            (2.164, 0.232, 0.101, 0.027, 0.014, 0.45),
            (2.264, 0.225, 0.125, 0.022, 0.011, 0.27),
            (2.28, 0.224, 0.131, 0.017, 0.01, 0.13),
        ]
        for x, w, z, h, lift, width in itertools.islice(sections(path, 5), 1, None):
            new = row(
                x,
                w,
                z,
                h,
                lift,
                [center + (v - center) * width for v in columns[j : j + samples + 1]],
            )
            join(tip, new)
            tip = new
        for a, b in itertools.pairwise(tip):
            end(a, b)
    return supported(verts), faces


def flatware(s):
    s.body_material = s.mat(
        "Forged finish",
        s.hue,
        0.035 if "opaque" in s.finishes.get("body", []) else 0.957,
        s.roughness("body", 0.178),
        grain=0.012,
        pattern="brush" if "brushed" in s.finishes.get("body", []) else None,
    )
    verts, faces = cutlery(s.f.get("tines", 0))
    obj = s.mesh("Dinner fork" if s.k == "fork" else "Dished spoon", verts, faces, s.body_material)
    s.bevel(obj, 0.0075, 4)
    if s.specified("handle"):
        obj.data.materials.append(s.part("handle", s.body_material))
        for face in obj.data.polygons:
            if face.center.x < 0.42:
                face.material_index = 1
    s.width, s.height, s.depth = 4.6, max(v[2] for v in verts), 0.45


# Horizontal last sections: height, toe, heel and half girth. Keep a common
# perimeter parameter from the welt to the rim so sewn panels follow the last.
_VAMP = [
    (0.247, -2.061, 2.012, 0.746),
    (0.447, -2.069, 2.035, 0.749),
    (0.628, -1.986, 2.039, 0.733),
    (0.742, -1.786, 2.025, 0.706),
    (0.788, -1.485, 2.01, 0.69),
    (0.848, -1.118, 1.987, 0.67),
    (0.979, -0.744, 1.972, 0.649),
    (1.166, -0.364, 1.966, 0.641),
    (1.344, -0.008, 1.94, 0.628),
]
_LOW = [(1.454, 0.236, 1.923, 0.588), (1.507, 0.427, 1.894, 0.55), (1.529, 0.513, 1.864, 0.515)]
_SHAFT = [
    (1.548, 0.17, 1.881, 0.607),
    (1.89, 0.248, 1.837, 0.595),
    (2.36, 0.225, 1.858, 0.617),
    (3.34, 0.117, 1.982, 0.699),
    (4.38, -0.003, 2.031, 0.779),
    (4.65, -0.03, 2.044, 0.804),
]


def last(station, angle, hand=1, inset=0):
    z, front, back, w = station
    a = math.sin(angle)
    u = (1 - math.cos(angle)) * 0.5
    y = front + (back - front) * u + inset * (1 - 2 * u)
    # Slightly medial toe, broad ball, concave waist, rounded heel. Blend
    # out the footprint as the sections climb onto the ankle.
    foot = max(0, min(1, (1.55 - z) / 1.1))
    width = (
        w
        * (
            1
            + foot
            * (
                0.126 * math.exp(-(((y + 1.06) / 0.63) ** 2))
                - 0.153 * math.exp(-(((y - 0.59) / 0.58) ** 2))
            )
        )
        - inset
    )
    bias = (
        hand
        * foot
        * (
            0.103 * math.exp(-(((y + 1.7) / 0.72) ** 2))
            - 0.048 * math.exp(-(((y - 0.48) / 0.56) ** 2))
        )
    )
    x = bias + width * math.copysign(abs(a) ** (0.96 - 0.375 * foot), a)
    # Toe spring and heel counter. A dipped topline clears the ankle.
    z += foot * 0.14 * max(0, (-y - 1.37) / 0.75) ** 2
    z -= 0.134 * a * a * max(0, 1 - abs(z - 1.55) / 0.395)
    return x, y, z


def perimeter(station, hand, inset=0):
    return [last(station, i * math.tau / 96, hand, inset) for i in range(96)]


def outsole(s, hand, sole, boot):
    base = (0.26, -2.118, 2.079, 0.787)

    def ring(z, offset):
        return [(x, y, h + z - base[0]) for x, y, h in perimeter(base, hand, offset)]

    shell(
        s,
        "Moulded outsole",
        [
            ring(z, off)
            for z, off in (
                (0.078, 0.046),
                (0.086, 0.021),
                (0.112, 0.006),
                (0.17, 0),
                (0.29, 0),
                (0.337, 0.006),
                (0.355, 0.021),
                (0.358, 0.043),
                (0.34, 0.082),
            )
        ],
        sole,
    )
    s.pipe("Welt", ring(0.33, 0.002), 0.016, sole, True, True)
    s.pipe(
        "Rand",
        ring(0.173, 0.001),
        0.012,
        s.part("trim", s.body_material if not boot else sole),
        True,
        True,
    )
    # Each tread spans two sampled cross-sections of the same footprint.
    # Leave a higher instep gap between the block heel and the forefoot.
    for i in range(18):
        y = -1.89 + i * 0.217
        if boot and 0.26 < y < 0.96:
            continue
        rings = []
        for z, inset in ((0, 0.066), (0.023, 0.037), (0.116, 0.036)):
            pts = []
            for sign in (-1, 1):
                for end in (-sign, sign):
                    angle = math.acos(1 - 2 * (y + end * 0.087 - base[1]) / (base[2] - base[1]))
                    x, _, h = last(base, angle * sign, hand)
                    pts.append((x - sign * inset, y + end * 0.087, h - base[0] + z))
            rings.append(pts)
        s.bevel(shell(s, "Heel lug" if y > 0.96 else "Tread", rings, sole), 0.012, 3)


def lacing(s, hand, lace, upper):
    from mathutils import Vector

    rows = list(sections(_VAMP[5:] + _LOW[:1], 8))

    def surface(v, a):
        i = min(len(rows) - 2, int(v))
        u = v - i
        return Vector(last(tuple(x + (y - x) * u for x, y in zip(rows[i], rows[i + 1])), a, hand))

    def frame(v, a):
        tangent = (surface(v, a + 0.002) - surface(v, a - 0.002)).normalized()
        slope = (surface(v + 0.02, a) - surface(v - 0.02, a)).normalized()
        normal = tangent.cross(slope).normalized()
        return surface(v, a), normal, tangent

    def raised(v, a, d):
        pt, n, _ = frame(v, a)
        return tuple(pt + n * d)

    # Padded tongue and facings use the same surface frame as the eyelets.
    for sign in (-1, 1):
        for angle, d, r in ((0.465, 0.008, 0.012), (0.512, 0.006, 0.005)):
            s.pipe(
                "Facing seam", [raised(i, sign * angle, d) for i in range(32)], r, upper, poly=True
            )
    s.pipe(
        "Tongue binding",
        [raised(31, a / 40, 0.022) for a in range(-16, 17)],
        0.024,
        upper,
        poly=True,
    )
    lines = (2, 7, 12, 17, 22, 27)

    def angle(v):
        return 0.327 + 0.005 * v

    for v in lines:
        for sign in (-1, 1):
            p, n, t = frame(v, sign * angle(v))
            b = n.cross(t)
            s.pipe(
                "Rolled eyelet",
                [
                    tuple(p + n * 0.016 + 0.052 * (t * math.cos(a) + b * math.sin(a)))
                    for a in (i * math.tau / 24 for i in range(24))
                ],
                0.013,
                s.steel,
                True,
                True,
            )
    # The two runs pass at distinct heights at each crossing, diving into
    # the metal grommets at either end. The top row is tucked under the facing.
    for low, high in [(lines[0], lines[0]), *itertools.pairwise(lines)]:
        for sign in (1,) if low == high else (-1, 1):
            path = []
            for i in range(33):
                u = i / 32
                v = low + (high - low) * u
                a = sign * (1 - 2 * u) * angle(v)
                d = -0.008 + min(1, math.sin(math.pi * u) * 6) * 0.052
                if sign == 1 and low != high:
                    d += 0.066 * math.sin(math.pi * u) ** 2
                path.append(raised(v, a, d))
            s.pipe("Cotton lace", path, 0.028, lace, poly=True)


def footwear(s):
    boot = s.k == "boot"
    pair = s.f["pair"]
    s.width, s.height, s.depth, s.front = 4.65 if pair else 4.23, 4.66 if boot else 1.56, 0.85, 69
    upper = s.body_material = s.mat(
        "Vulcanised rubber" if boot else "Canvas",
        s.hue,
        0.018,
        s.roughness("body", 0.47 if boot else 0.63),
        grain=0.082 if boot else 0.32,
    )
    sole = s.part("sole", upper if boot else "off white", 0.55)
    lining = s.mat("Sock lining", "222329", rough=0.81, grain=0.18)
    lace = None if boot else s.part("laces", "off white", 0.69)
    for hand in (-1, 1) if pair else (1,):
        offset = hand if pair else 0
        foot = s.group("Last", (0.96 * offset, 0.39 * offset, 0))
        foot.rotation_euler.z = -offset * 0.073
        outsole(s, hand, sole, boot)
        stations = list(sections(_VAMP + (_SHAFT if boot else _LOW), 5))
        rim = stations[-1]
        rings = [perimeter(st, hand) for st in stations]
        for dz, inset in ((0.017, 0.016), (0.019, 0.039), (0.004, 0.062)):
            rings.append(perimeter((rim[0] + dz, *rim[1:]), hand, inset))
        inside = len(rings) - 1
        rings.extend(perimeter(st, hand, 0.078) for st in reversed(stations[4:-1]))
        body = shell(s, "Rubber upper" if boot else "Canvas upper", rings, upper)
        body.data.materials.append(lining)
        for face in body.data.polygons[inside * 96 :]:
            face.material_index = 1
        s.pipe(
            "Bound collar", perimeter(rim, hand, 0.018), 0.038 if boot else 0.051, upper, True, True
        )
        if boot:
            s.pipe("Cuff bead", perimeter(stations[-5], hand), 0.017, upper, True, True)
            s.pipe(
                "Backstay", [last(st, math.pi, hand) for st in stations], 0.022, upper, poly=True
            )
        else:
            lacing(s, hand, lace, upper)
            for angle in (math.pi - 0.29, math.pi + 0.29):
                s.pipe(
                    "Counter stitching",
                    [last(st, angle, hand) for st in stations],
                    0.009,
                    upper,
                    poly=True,
                )
            # A raised foxing bumper follows the toe spring.
            for i in range(4):
                s.pipe(
                    "Toe bumper",
                    [
                        last(
                            (0.326 + i * 0.04, -2.105 + i * 0.012, 2.07, 0.783 - i * 0.008),
                            j * math.pi / 48,
                            hand,
                        )
                        for j in range(-16, 17)
                    ],
                    0.024,
                    sole,
                    poly=True,
                )
        s.parent = s.root


def build(studio):
    if studio.k == "suitcase":
        luggage(studio)
    elif studio.k in {"shoe", "boot"}:
        footwear(studio)
    else:
        flatware(studio)
