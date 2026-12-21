"""Nightshift. A four-second cueing shot, with the playing surface at z = 0.

One unit is three inches. All dimensions, including the arm's rigid local
coordinates, are in that scale. Run this file to write the scene to stdout.
"""

import json
from math import acos, atan, atan2, cos, hypot, pi, radians, sin, tan, tau

_FRAMES = range(96)
_FPS = 24
_PIVOT = (2.23, 1.78, 0.354)
_ELBOW = 2.635
_BEND = radians(-27)
_TIP = 0.467  # along the headshell from the elbow
_CARTRIDGE = 0.382
_TOUCH = 74
_TAPER_START = (0.087, 0.439)
_TAPER_END = (0.066, 2.274)


def _materials():
    def surface(rgb, metal, rough, finish=0):
        return {"base": list(rgb), "metal": metal, "rough": rough, "finish": finish}

    return {
        "Slate": surface((0.012, 0.018, 0.029), 0.09, 0.53, 2),
        "Midnight": surface((0.009, 0.036, 0.106), 0.32, 0.19),
        "Peacock": surface((0.009, 0.105, 0.165), 0.38, 0.21),
        "Rubber": surface((0.014, 0.018, 0.026), 0.02, 0.62),
        "Carbon": surface((0.038, 0.05, 0.069), 0.77, 0.31, 1),
        "Gunmetal": surface((0.136, 0.167, 0.208), 0.91, 0.25, 1),
        "Alloy": surface((0.655, 0.686, 0.736), 0.95, 0.235, 1),
        "Chrome": surface((0.74, 0.78, 0.83), 0.98, 0.135),
        "Brass": surface((0.87, 0.512, 0.202), 0.92, 0.235, 1),
        "Gold": surface((0.97, 0.641, 0.263), 0.96, 0.15),
        "Ruby": surface((0.53, 0.008, 0.012), 0.34, 0.135),
        "Diamond": surface((0.71, 0.87, 0.93), 0.27, 0.12),
        "Vinyl": surface((0.009, 0.011, 0.017), 0.055, 0.235, 3),
        "Bone": surface((0.905, 0.763, 0.534), 0.0, 0.52, 2),
        "Ink": surface((0.006, 0.014, 0.036), 0.0, 0.46),
        "Vermilion": surface((0.88, 0.064, 0.023), 0.0, 0.45),
        "Lagoon": surface((0.008, 0.293, 0.331), 0.0, 0.47),
        "Saffron": surface((0.962, 0.445, 0.051), 0.0, 0.48),
    }


def _ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * t * (10 + t * (6 * t - 15))


def _round(radius, lo, hi, fillet, bore=0.0):
    """Round both outside corners with three facets, chamfer a bore if present."""
    if hi - lo - 2 * fillet < 1e-6 or radius - bore - 1.5 * fillet < 1e-6:
        raise ValueError("Insufficient space for fillet")
    points = []
    for center, start in ((lo + fillet, -3), (hi - fillet, 0)):
        for i in range(start, start + 4):
            a = i * pi / 6
            points.append((radius - fillet + fillet * cos(a), center + fillet * sin(a)))
    if bore:
        b = fillet * 0.5
        points.extend([(bore + b, hi), (bore, hi - b), (bore, lo + b), (bore + b, lo)])
    else:
        points.extend([(0, hi), (0, lo)])
    return points


def _add(parts, name, material, profile, poses):
    parts.append(
        {"id": name, "material": material, "profile": [list(p) for p in profile], "poses": poses}
    )


def _fixed(x=0, y=0, z=0):
    return [[x, y, z, 1, 0, 0, 0] for _ in _FRAMES]


def _spin(angles, x=0, y=0):
    return [
        [x * cos(a) - y * sin(a), x * sin(a) + y * cos(a), 0, cos(a / 2), 0, 0, sin(a / 2)]
        for a in angles
    ]


def _chassis(parts, single):
    def fixed(name, material, profile, x=0.49, y=0.39):
        _add(parts, name, material, profile, _fixed(x, y))

    fixed("Stage", "Slate", _round(35, -1.1, -0.955, 0.035), 0, 0)
    for i in range(4):
        a = radians(45 + i * 90)
        x, y = 0.49 + 2.27 * cos(a), 0.39 + 2.27 * sin(a)
        fixed(f"Pad{i}", "Rubber", _round(0.252, -0.955, -0.875, 0.023), x, y)
        fixed(f"Foot{i}", "Gunmetal", _round(0.28, -0.875, -0.742, 0.022), x, y)
        fixed(f"Trim{i}", "Brass", _round(0.295, -0.831, -0.809, 0.005, 0.28), x, y)
    fixed("Keel", "Carbon", _round(2.673, -0.742, -0.657, 0.026))
    fixed("Reveal", "Brass", _round(2.764, -0.657, -0.631, 0.007))
    fixed("Plinth", "Midnight", _round(2.79, -0.631, -0.369, 0.057))
    fixed("Rim", "Gold", _round(2.723, -0.369, -0.365, 0.001, 2.706))
    fixed("Bearing", "Carbon", _round(1.72, -0.369, -0.308, 0.012), 0, 0)

    # Detented speed selector with a single pearl index and two brass stops.
    x, y = 2.53, -0.59
    fixed("Bezel", "Brass", _round(0.263, -0.369, -0.335, 0.009), x, y)
    fixed("Dial", "Carbon", _round(0.234, -0.335, -0.318, 0.004), x, y)
    fixed("Speed", "Gunmetal", _round(0.174, -0.318, -0.2, 0.015), x, y)
    fixed("Crown", "Midnight", _round(0.149, -0.2, -0.19, 0.004), x, y)
    for i, a in enumerate((radians(-130), radians(-50))):
        fixed(
            f"Stop{i}",
            "Gold",
            _round(0.014, -0.318, -0.314, 0.001),
            x + 0.208 * cos(a),
            y + 0.208 * sin(a),
        )
        if i == (1 if single else 0):
            fixed(
                "Pearl",
                "Bone",
                _round(0.018, -0.19, -0.186, 0.001),
                x + 0.11 * cos(a),
                y + 0.11 * sin(a),
            )


def _platter(parts, angles):
    def rotor(name, material, profile):
        _add(parts, name, material, profile, _spin(angles))

    rotor("Flywheel", "Gunmetal", _round(2.064, -0.308, -0.25, 0.014))
    rotor("Gilt", "Brass", _round(2.075, -0.25, -0.218, 0.008))
    # Turned relief on the skirt catches alternating warm and cold reflections.
    skirt = [(0, -0.218), (2.045, -0.218), (2.075, -0.198)]
    for i in range(5):
        z = -0.194 + i * 0.023
        skirt.extend([(2.075, z), (2.063, z + 0.005), (2.075, z + 0.011)])
    skirt.extend([(2.075, -0.083), (2.063, -0.071), (0, -0.071)])
    rotor("Platter", "Alloy", skirt)
    rotor("Lip", "Carbon", _round(2.048, -0.071, -0.05, 0.006))
    mat = [(0, -0.05), (1.985, -0.05), (1.994, -0.041), (1.994, -0.033), (1.989, -0.028)]
    for i in range(17):
        r = 1.956 - i * 0.054
        mat.extend([(r, -0.028), (r - 0.006, -0.034), (r - 0.021, -0.034), (r - 0.027, -0.028)])
    mat.append((0, -0.028))
    rotor("Mat", "Rubber", mat)
    rotor(
        "Spindle",
        "Chrome",
        [
            (0, -0.028),
            (0.047, -0.028),
            (0.047, 0.113),
            (0.045, 0.124),
            (0.039, 0.133),
            (0.03, 0.137),
            (0, 0.137),
        ],
    )


def _pressing(parts, angles, radius, single):
    label = 0.54 if single else 0.655
    hole = 0.252 if single else 0.049
    # Raised outer bead, smooth landing band and unevenly spaced track breaks.
    # The fine pitch within each track is supplied by the vinyl finish.
    profile = [
        (hole, -0.028),
        (radius - 0.016, -0.028),
        (radius - 0.004, -0.022),
        (radius, -0.015),
        (radius, -0.007),
        (radius - 0.006, 0.001),
        (radius - 0.014, 0.004),
        (radius - 0.023, 0.004),
        (radius - 0.034, 0),
    ]
    for r in (0.934, 0.687) if single else (1.787, 1.552, 1.291, 1.138, 0.885, 0.764):
        profile.extend([(r, 0), (r - 0.004, -0.002), (r - 0.016, -0.002), (r - 0.02, 0)])
    profile.extend(
        [
            (label + 0.036, 0),
            (label + 0.027, 0.003),
            (label + 0.012, 0.003),
            (label + 0.003, -0.003),
            (hole, -0.003),
        ]
    )
    _add(parts, "Record", "Vinyl", profile, _spin(angles))
    _add(
        parts,
        "Label",
        "Vermilion" if single else "Bone",
        _round(label, -0.003, 0.002, 0.001, hole),
        _spin(angles),
    )

    def print_disc(name, material, x, y, r, bore=0, layer=0):
        # Each level sits on the preceding disc. No coplanar printed faces.
        z = 0.002 + layer * 0.001
        edge = [
            (label * bore, z),
            (label * r, z),
            (label * r, z + 0.001),
            (label * bore, z + 0.001),
        ]
        _add(parts, name, material, edge, _spin(angles, label * x, label * y))

    print_disc("Keyline", "Ink", 0, 0, 0.965, 0.948)
    if single:
        _add(
            parts,
            "Adapter",
            "Brass",
            [
                (0.049, -0.028),
                (0.248, -0.028),
                (0.248, 0.016),
                (0.236, 0.035),
                (0.222, 0.041),
                (0.102, 0.041),
                (0.086, 0.063),
                (0.074, 0.068),
                (0.054, 0.068),
                (0.049, 0.063),
            ],
            _spin(angles),
        )
        for i in range(3):
            a = tau * i / 3
            _add(
                parts,
                f"Plug{i}",
                "Carbon",
                _round(0.042, 0.041, 0.046, 0.002),
                _spin(angles, 0.166 * cos(a), 0.166 * sin(a)),
            )
        # An accelerating sequence around the large centre adapter.
        print_disc("Inner", "Saffron", 0, 0, 0.493, 0.48)
        for i in range(12):
            a = radians(4 + i * 30)
            x, y = 0.715 * cos(a), 0.715 * sin(a)
            r = 0.041 + 0.012 * i
            print_disc(f"Phase{i}", "Bone" if i < 8 else "Ink", x, y, r)
            if i >= 8:
                print_disc(f"Moon{i}", "Saffron", x + 0.031, y + 0.012, r * 0.53, layer=1)
    else:
        # Eclipse, concentric echo and a small counterpoint in the negative space.
        print_disc("Sun", "Vermilion", -0.48, 0.19, 0.398)
        print_disc("Eclipse", "Ink", -0.418, 0.253, 0.297, layer=1)
        print_disc("Moon", "Bone", -0.305, 0.35, 0.117, layer=2)
        for i in range(5):
            r = 0.331 - 0.051 * i
            print_disc(f"Echo{i}", "Ink", 0.45, -0.072, r, r - 0.02 - 0.004 * i)
        print_disc("Core", "Vermilion", 0.45, -0.072, 0.073)
        print_disc("Sea", "Lagoon", -0.16, -0.55, 0.278)
        print_disc("Ochre", "Saffron", -0.227, -0.492, 0.164, layer=1)
        for i in range(4):
            print_disc(f"Beat{i}", "Ink", 0.029 + 0.146 * i, 0.723 - 0.079 * i, 0.027 + 0.015 * i)


def _mul(a, b):
    w, x, y, z = a
    s, i, j, k = b
    return (
        w * s - x * i - y * j - z * k,
        w * i + x * s + y * k - z * j,
        w * j - x * k + y * s + z * i,
        w * k + x * j - y * i + z * s,
    )


def _rotate(q, v):
    w, x, y, z = q
    return _mul(_mul(q, (0, *v)), (w, -x, -y, -z))[1:]


def _yaw(a):
    return cos(a / 2), 0, 0, sin(a / 2)


def _pitch(a):
    return cos(a / 2), 0, sin(a / 2), 0


_UP = _yaw(0)
_FORWARD = _pitch(pi / 2)
_SIDE = (cos(pi / 4), -sin(pi / 4), 0, 0)


def _cue(radius, rpm):
    """Solve the spindle/pivot/tip triangle after projecting the pitched arm."""
    px, py, height = _PIVOT
    d = hypot(px, py)
    y = _TIP * sin(_BEND)
    reach = _ELBOW + _TIP * cos(_BEND)
    landing = radius - 0.062
    swivels, arms, lifts = [], [], []
    for f in _FRAMES:
        lift = 0.058 * (1 - _ease((f - 48) / (_TOUCH - 48)))
        x = reach * cos(lift) + height * sin(lift)
        length = hypot(x, y)
        r = 2.85 + (landing - 2.85) * _ease((f - 4) / 47)
        # Feed inward at a lead-in pitch of 0.23 mm per revolution.
        r -= 0.003 * max(0, f - _TOUCH) * rpm / (60 * _FPS)
        spread = acos((d * d + length * length - r * r) / (2 * d * length))
        swing = _yaw(atan2(py, px) - pi + spread - atan2(y, x))
        swivels.append(swing)
        arms.append(_mul(swing, _pitch(-lift)))
        lifts.append(lift)
    return swivels, arms, lifts


def _mount(parts, swivel):
    x, y, height = _PIVOT

    def base(name, material, profile):
        _add(parts, name, material, profile, _fixed(x, y))

    base("Flange", "Brass", _round(0.462, -0.369, -0.299, 0.018))
    base(
        "Tower",
        "Gunmetal",
        [
            (0, -0.299),
            (0.359, -0.299),
            (0.359, -0.267),
            (0.317, -0.23),
            (0.317, -0.119),
            (0.309, -0.109),
            (0, -0.109),
        ],
    )
    base("Race", "Gold", _round(0.325, -0.109, -0.074, 0.008))
    base("Azimuth", "Carbon", _round(0.319, -0.074, 0.013, 0.012))
    for i in range(4):
        a = radians(45 + 90 * i)
        _add(
            parts,
            f"Stud{i}",
            "Chrome",
            _round(0.029, -0.299, -0.282, 0.006),
            _fixed(x + 0.401 * cos(a), y + 0.401 * sin(a)),
        )

    def fork(name, material, profile, offset=0, axis=_UP):
        poses = []
        for q in swivel:
            dx, dy, _ = _rotate(q, (0, offset, 0))
            poses.append([x + dx, y + dy, height if axis == _SIDE else 0, *_mul(q, axis)])
        _add(parts, name, material, profile, poses)

    fork("Yoke", "Peacock", _round(0.322, 0.013, 0.091, 0.015))
    fork("Axle", "Chrome", _round(0.055, -0.306, 0.306, 0.007), axis=_SIDE)
    for sign, suffix in ((-1, "L"), (1, "R")):
        fork("Post" + suffix, "Alloy", _round(0.068, 0.091, 0.422, 0.028), sign * 0.236)
        for name, material, radius, a, b, fillet in (
            ("Bush", "Brass", 0.108, 0.297, 0.335, 0.009),
            ("Seat", "Carbon", 0.087, 0.335, 0.351, 0.005),
            ("Jewel", "Ruby", 0.046, 0.351, 0.378, 0.012),
        ):
            lo, hi = sorted((sign * a, sign * b))
            fork(name + suffix, material, _round(radius, lo, hi, fillet), axis=_SIDE)


def _lifter(parts, swivels, lifts):
    """The dashpot turns with the yoke, keeping the pad under the arm."""
    x, y, height = _PIVOT
    reach = 0.573
    pad_radius, fillet = 0.055, 0.008
    _add(
        parts,
        "Outrigger",
        "Peacock",
        _round(0.038, 0.26, reach - 0.057, 0.008),
        [[x, y, 0.052, *_mul(q, _FORWARD)] for q in swivels],
    )
    r0, x0 = _TAPER_START
    r1, x1 = _TAPER_END
    taper = atan((r0 - r1) / (x1 - x0))
    fixed, sliding = [], []
    for f, (q, lift) in enumerate(zip(swivels, lifts, strict=True)):
        dx, dy, _ = _rotate(q, (reach, 0, 0))
        fixed.append([x + dx, y + dy, 0, *q])
        # The inboard edge of the flat pad touches the underside of the
        # inclined cone. Withdraw it once the diamond is in the lead-in.
        start = x0 * cos(lift) + r0 * sin(lift)
        bottom = height + x0 * sin(lift) - r0 * cos(lift)
        contact = bottom + (reach - (pad_radius - fillet) - start) * tan(lift + taper)
        z = contact - 0.037 * _ease((f - _TOUCH) / 11)
        sliding.append([x + dx, y + dy, z, *q])
    barrel = _round(0.083, 0.018, 0.167, 0.013)
    barrel[-2:] = [(0.041, 0.167), (0.041, 0.059), (0, 0.059), (0, 0.018)]
    _add(parts, "Dashpot", "Carbon", barrel, fixed)
    _add(parts, "Guide", "Brass", _round(0.085, 0.167, 0.19, 0.006, 0.04), fixed)
    _add(parts, "Piston", "Chrome", _round(0.039, -0.149, -0.025, 0.004), sliding)
    _add(parts, "Cushion", "Rubber", _round(pad_radius, -0.025, 0, fillet), sliding)


def _tonearm(parts, arms):
    def arm(name, material, profile, origin=(0, 0, 0), axis=_FORWARD):
        poses = []
        for q in arms:
            point = [a + b for a, b in zip(_PIVOT, _rotate(q, origin))]
            poses.append([*point, *_mul(q, axis)])
        _add(parts, name, material, profile, poses)

    arm("Trunnion", "Carbon", _round(0.164, -0.16, 0.16, 0.019, 0.055), axis=_SIDE)
    arm("Tail", "Chrome", _round(0.08, -0.539, -0.085, 0.012))
    arm("Lock", "Brass", _round(0.11, -0.386, -0.319, 0.012, 0.08))
    weight = [(0, -1.018), (0.224, -1.018), (0.254, -0.989)]
    for i in range(8):
        x = -0.971 + i * 0.034
        weight.extend([(0.254, x), (0.241, x + 0.009), (0.254, x + 0.018)])
    weight.extend([(0.254, -0.683), (0.24, -0.67), (0, -0.67)])
    arm("Weight", "Gunmetal", weight)
    arm("Balance", "Brass", _round(0.249, -0.67, -0.616, 0.01))
    arm("Damper", "Carbon", _round(0.243, -0.616, -0.465, 0.028))
    arm("EndCap", "Midnight", _round(0.194, -1.049, -1.018, 0.012))
    arm("Seal", "Gold", _round(0.129, -1.057, -1.049, 0.003, 0.11))

    arm("Socket", "Brass", [(0, 0.084), (0.109, 0.084), (0.109, 0.287), (0.094, 0.303), (0, 0.303)])
    arm("Collet", "Carbon", _round(0.102, 0.303, 0.382, 0.01))
    arm(
        "Tonearm",
        "Alloy",
        [(0, 0.382), (0.087, 0.382), _TAPER_START, _TAPER_END, (0.066, 2.356), (0, 2.356)],
    )
    arm("Ferrule", "Brass", _round(0.082, 2.356, 2.405, 0.006))
    arm("Grip", "Carbon", _round(0.089, 2.405, 2.5, 0.011))
    arm("Coupler", "Chrome", _round(0.068, 2.5, 2.625, 0.007))

    # Coordinates of the pickup are measured along the offset headshell.
    def head(name, material, profile, along=0, out=0, z=0, axis=_UP):
        c, s = cos(_BEND), sin(_BEND)
        origin = (_ELBOW + along * c - out * s, along * s + out * c, z)
        arm(name, material, profile, origin, _mul(_yaw(_BEND), axis))

    head("Elbow", "Brass", _round(0.103, -0.09, 0.09, 0.019))
    head("Screw", "Gunmetal", _round(0.056, 0.09, 0.103, 0.005))
    head("Bridge", "Alloy", _round(0.069, 0.022, 0.292, 0.01), axis=_FORWARD)
    head("Band", "Carbon", _round(0.078, 0.129, 0.177, 0.004, 0.069), axis=_FORWARD)
    d = _CARTRIDGE
    head("Shell", "Peacock", _round(0.161, -0.095, 0.081, 0.029), d)
    head("Lid", "Brass", _round(0.141, 0.081, 0.107, 0.009), d)
    head("Lacquer", "Midnight", _round(0.119, 0.107, 0.116, 0.003), d)
    for i, offset in enumerate((-0.071, 0.071)):
        head(f"Bolt{i}", "Chrome", _round(0.026, 0.116, 0.13, 0.005), d, offset)
        head(f"Drive{i}", "Carbon", _round(0.012, 0.13, 0.133, 0.001), d, offset)
    head("Gasket", "Gold", _round(0.144, -0.119, -0.095, 0.006), d)
    head(
        "Pickup",
        "Carbon",
        [(0, -0.211), (0.108, -0.211), (0.129, -0.186), (0.129, -0.119), (0, -0.119)],
        d,
    )
    head("Shoe", "Ruby", _round(0.102, -0.234, -0.211, 0.008), d)
    # Swept finger lift with a rolled lip, on the outside of the shell.
    lift = _mul(_yaw(pi / 2), _pitch(pi / 2 - 0.29))
    head("Lift", "Brass", _round(0.021, 0.104, 0.394, 0.004), d, axis=lift)
    head(
        "Paddle",
        "Midnight",
        _round(0.078, -0.024, 0.024, 0.015),
        d,
        0.394 * cos(0.29),
        0.394 * sin(0.29),
    )
    head(
        "Button",
        "Gold",
        _round(0.048, 0.024, 0.031, 0.003),
        d,
        0.394 * cos(0.29),
        0.394 * sin(0.29),
    )

    # The diamond apex is the point used for both stages of the cue solve.
    drop = _PIVOT[2]
    run, fall = _TIP - (d - 0.043), drop - 0.042 - 0.225
    head(
        "Cantilever",
        "Gold",
        _round(0.012, 0, hypot(run, fall), 0.003),
        d - 0.043,
        z=-0.225,
        axis=_pitch(pi / 2 + atan2(fall, run)),
    )
    head("Stylus", "Diamond", [(0, 0), (0.016, 0.027), (0.014, 0.046), (0, 0.05)], _TIP, z=-drop)


def _studio(tip, single):
    camera = []
    key, rim, edge, fill = [], [], [], []
    for f in _FRAMES:
        t = f / 95
        # A slow start and finish with some travel remaining at both cuts.
        u = 0.24 * t + 0.76 * (3 - 2 * t) * t * t
        azimuth = radians(-14 + (20 if single else 44) * u)
        elevation = radians(41 - 23 * u)
        size = 4.98 * (0.222 if single else 0.26) ** u
        distance = size / (2 * tan(radians(14)))
        across = distance * cos(elevation)
        x = 0.49 + u * ((0.665 if single else 0.625) * tip[0] - 0.49)
        y = 0.17 + u * ((0.53 if single else 0.59) * tip[1] - 0.17)
        z = -0.32 + (0.40 if single else 0.33) * u
        eye = (x + across * sin(azimuth), y - across * cos(azimuth), z + distance * sin(elevation))
        camera.append([*eye, x, y, z, 28])

        key.append([-4.8 + 2.5 * t, -2.1 - 1.8 * t, 4.6, 11.8, 9.5, 7.4])
        edge.append([4.7, 2.8 - 2 * t, 2.4 + 0.6 * t, 17.5, 9.8, 4.6])
        fill.append([3.5 - t, -2.6, 5.4, 4.6, 5.6, 7.4])
        # Walk a blue reflection over the back of the record. Continue the
        # ray from the mirrored eye through the desired point on the vinyl.
        scale = 0.65 if single else 1
        hx = scale * (-1.29 + 2.08 * u)
        hy = scale * (0.48 + 0.23 * u + 0.5 * sin(pi * u))
        h = 3.7 - 2.08 * u
        rim.append(
            [hx + (hx - eye[0]) * h / eye[2], hy + (hy - eye[1]) * h / eye[2], h, 6.2, 9.2, 14.6]
        )
    lights = [
        {"id": name, "radius": r, "poses": poses}
        for name, r, poses in (
            ("Key", 1.84, key),
            ("RimLight", 0.92, rim),
            ("Edge", 1.04, edge),
            ("Fill", 1.36, fill),
        )
    ]
    return camera, lights


def build(edit=False) -> dict:
    """Return a fresh JSON-ready scene. The edit cues a large-hole seven-inch single."""
    radius, rpm = (7 / 6, 45) if edit else (2, 100 / 3)
    angles = [0.44 - tau * rpm * f / (60 * _FPS) for f in _FRAMES]
    swivels, arms, lifts = _cue(radius, rpm)
    parts = []
    _chassis(parts, edit)
    _platter(parts, angles)
    _pressing(parts, angles, radius, edit)
    _mount(parts, swivels)
    _lifter(parts, swivels, lifts)
    _tonearm(parts, arms)
    tip = next(p for p in parts if p["id"] == "Stylus")["poses"][_TOUCH]
    camera, lights = _studio(tip, edit)
    return {
        "version": 1,
        "name": "Nightshift",
        "materials": _materials(),
        "objects": parts,
        "camera": camera,
        "lights": lights,
    }


if __name__ == "__main__":
    print(json.dumps(build(), allow_nan=False))
