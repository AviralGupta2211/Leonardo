"""Four independent membranes share a moving streamwise section.

The two coordinates live in [0,1]. The first moves radially towards the
margin. The second follows the rim from leading to trailing edge. All
lengths are in mm in the thoracic frame, before reflection or stroke.
"""

from __future__ import annotations

FORE = (
    (38.0, 30.8),
    (45.0, 34.3),
    (51.6, 35.8),
    (56.3, 34.1),
    (59.6, 30.0),
    (60.7, 24.5),
    (60.3, 18.8),
    (59.1, 12.0),
    (56.9, 5.6),
    (53.6, -0.8),
    (48.8, -6.5),
    (43.0, -11.5),
    (35.2, -14.5),
)
HIND = (
    (27.2, 1.7),
    (35.1, 0.3),
    (42.1, -3.8),
    (46.3, -9.1),
    (47.9, -15.3),
    (47.4, -21.6),
    (44.3, -27.6),
    (39.4, -33.5),
    (33.1, -37.9),
    (26.6, -40.0),
    (19.2, -39.7),
    (11.8, -37.5),
    (5.5, -33.0),
)

HINGE = 3.10
DECK = 1.43
VEINS = 12


def rim(fore, v, side=1):
    import numpy as np

    points = np.asarray(FORE if fore else HIND)
    tangents = np.gradient(points, axis=0)
    a = np.asarray(v) * VEINS
    k = np.clip(a.astype(int), 0, VEINS - 1)
    s = a - k
    blend = s * s * (3 - 2 * s)
    xy = []
    for i in (0, 1):
        p, m = points[:, i], tangents[:, i]
        xy.append(
            (1 - blend) * p[k] + blend * p[k + 1] + s * (1 - s) * ((1 - s) * m[k] - s * m[k + 1])
        )
    # Wear varies between individuals and between the two sides.
    scallop = (0.33 if fore else 0.52) * np.sin(np.pi * a) ** 2
    flick = 0.048 * np.sin(40 * a + side) + 0.045 * np.sin(17 * a - 2 * side)
    depth = (scallop + flick) * np.sin(np.pi * v) ** 0.5
    # Different wear at the trailing edges. Keep both anchored corners.
    centre = (0.574 if side < 0 else 0.773) if fore else (0.681 if side < 0 else 0.885)
    depth += (0.51 if fore else 0.82) * np.exp(-(((v - centre) / 0.006) ** 2))
    depth += 0.21 * np.exp(-(((v - centre - 0.018) / 0.004) ** 2))
    length = np.hypot(*xy)
    return tuple(x * (1 - depth / length) for x in xy)


def surface(fore, u, v, side=1):
    """XYZ position of the resting sheet, excluding the common lateral hinge."""
    import numpy as np

    outer_x, outer_y = rim(fore, v, side)
    start = 1.9 if fore else -1.8
    inner = 0.25 if fore else 0.19
    radial = np.sin(np.pi * u)
    # Spread the inner edge of the hindwing gently along the abdomen.
    sweep = radial * ((2.12 * (1 - v) ** 3 - 0.6 * v) if fore else (0.7 - 1.72 * v**4))
    x = (1 - u) * inner + u * outer_x + (0 if fore else sweep)
    y = (1 - u) * (start + 1.44 * (0.5 - v)) + u * outer_y + (sweep if fore else 0.0)
    # Both basal margins extend under the tegulae. They overlap before
    # emerging from the hairs but sit at different heights.
    y += 1.26 * (1 - u) ** 3 * (-(v**3) if fore else (1 - v) ** 3)
    # A common bend keeps the overlap shingled. Fine ribbing sits on top.
    q = x / 60
    section = 0.9 * np.sin(x * 0.065) + q * (0.059 * y - 1.3) + side * 0.01 * y * q
    rib = (0.05 + 0.09 * u) * np.cos(v * np.pi * 2 * VEINS) * (0.30 + 0.70 * u)
    z = section + rib + ((0.36 if fore else -0.36) * (0.46 + 0.54 * np.minimum(1, x / 5)))
    return x, y, z


def deflection(x, y):
    """Per-unit displacement fields for lag, curl and spanwise twist."""
    import numpy as np

    q = np.clip(x / 60, 0, None)
    return q * q, q * (1 - q), q * (y / 42)


def bow(x, y, side, bend, cup, twist, preserve=True):
    """Local length correction for a section at fixed chord position.

    h is the original camber. The extra slope is affine in the span coordinate,
    a+b*x. Preserve length through second order in the slopes by integrating
    -h'*(a+b*x) - (a+b*x)**2/2 from the hinge. The small local ribs stay
    outside the smooth beam model. No feedback or previous frame is needed.
    """
    import numpy as np

    b = 2 * (bend - cup) / 3600
    a = (cup + y * twist / 42) / 60
    dz = x * (a + 0.5 * b * x)
    if not preserve:
        return np.zeros_like(dz), dz
    slope = ((0.059 + 0.01 * side) * y - 1.3) / 60
    wx = 0.065 * x
    arc = 0.9 * ((a + b * x) * np.sin(wx) + b * (np.cos(wx) - 1) / 0.065)
    quadratic = x * (a * a + x * (a * b + x * b * b / 3))
    return -slope * dz - arc - 0.5 * quadratic, dz


LIMITS = (12.0, 4.0, 6.0)
NAMES = ("Lag", "Cup", "Twist")


def weights(pose):
    a, b, c = pose.bend / LIMITS[0], pose.cup / LIMITS[1], pose.twist / LIMITS[2]
    if max(map(abs, (a, b, c))) > 1:
        raise ValueError("outside membrane control range")
    return a, b, c, a * a, b * b, c * c, a * b, a * c, b * c


def modes(x, y, side):
    """Nine ordinary Blender shape keys reproduce the quadratic arc approximation."""
    import numpy as np

    linear = []
    for unit in np.diag(LIMITS):
        p = np.array(bow(x, y, side, *unit))
        m = np.array(bow(x, y, side, *(-unit)))
        linear.append(((p - m) * 0.5, (p + m) * 0.5, p))
    for name, (lin, _, _) in zip(NAMES, linear, strict=True):
        yield name, lin
    for name, (_, sq, _) in zip(NAMES, linear, strict=True):
        yield "Arc " + name, sq
    for i, j in ((0, 1), (0, 2), (1, 2)):
        command = np.diag(LIMITS)[i] + np.diag(LIMITS)[j]
        both = np.array(bow(x, y, side, *command))
        yield "Arc " + NAMES[i] + " " + NAMES[j], both - linear[i][2] - linear[j][2]
