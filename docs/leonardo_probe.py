"""Two analytic Leonardo experiments. Run with Python 3.10+ and no packages.

Geometry only, no rendering, dynamics, collision checking or learned model.
Lengths are mm and angles are radians internally. The two setups have three
equally scaled controls and two observed coordinates. Do not mix units in
this tiny solver. It deliberately fails on an ill-conditioned step.
"""
import json
import math
import random

AXES = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def add(a, b, k=1.):
    return tuple(x + k * y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return y*k - z*j, z*i - x*k, x*j - y*i


def unit(v):
    length = math.hypot(*v)
    if length < 1e-10:
        raise ValueError("Degenerate direction")
    return tuple(u / length for u in v)


def probe(observe, q, h):
    """Six samples give two rows of a local Jacobian and their common null."""
    columns = []
    for e in AXES:
        hi, lo = observe(add(q, e, h)), observe(add(q, e, -h))
        columns.append(tuple((x-y) / (2*h) for x, y in zip(hi, lo)))
    a, b = tuple(zip(*columns))
    if math.hypot(*cross(unit(a), unit(b))) < 1e-6:
        raise ValueError("Dependent observation rows")
    return a, b, unit(cross(a, b))


def directional(sx, sy):
    return lambda p: (p[0] + p[2]*sx, p[1] + p[2]*sy)


def point_source(p):
    # Perspective projection from a finite lamp at (-150, 210, 250).
    x, y, z = p
    return (250*x + 150*z)/(250-z), (250*y - 210*z)/(250-z)


def smooth(x):
    x = max(0., min(1., x))
    return x*x*(3-2*x)


def fraction(t, i):
    # Higher plates start earlier and settle later.
    start = 0.45 - 0.025*i
    stop = 0.73 + 0.037*i
    return (0.45 + 0.55*i/6)*smooth((t-start)/0.085)*(1-smooth((t-0.54)/(stop-0.54)))


def wing_points(t, i):
    z = 50. + 1.4*i
    angle = math.radians(6 + i*(3.4 + 9.3*smooth((t-0.045)/0.86)))
    length = 132 - 7*i
    c, s = math.cos(angle), math.sin(angle)
    # Four landmarks per feather, including the probe anchor on the first.
    for u, w in [(0., 0.), (length, 0.), (0.56*length, 9.), (0.56*length, -9.)]:
        yield -0.75*z+u*c-w*s, 1.05*z+u*s+w*c, z


def discover(observe):
    _, _, rail = probe(observe, (-37.5, 52.5, 50.), 1.)
    return rail if rail[2] > 0 else tuple(-x for x in rail)


def evaluate(observe, rail):
    drift, tested = 0., 0
    for frame in range(96):
        t = frame / 95
        for i in range(7):
            d = 32*fraction(t, i)
            for p in wing_points(t, i):
                moved = add(p, rail, d)
                drift = max(drift, math.dist(observe(p), observe(moved)))
                tested += 1
    return {"max_drift_mm": drift, "landmark_pairs": tested}


def screen_gain(rail, view):
    return math.hypot(*cross(unit(rail), unit(view)))


def wing():
    base = directional(0.75, -1.05)
    rail = discover(base)
    angle = math.radians(18)
    c, s = math.cos(angle), math.sin(angle)
    turned = directional(0.75*c+1.05*s, 0.75*s-1.05*c)
    gain = screen_gain(rail, (0., -0.8, 0.6))
    rng = random.Random(2211)
    worst = 0.
    for _ in range(100):
        other = directional(rng.uniform(-2, 2), rng.uniform(-2, 2))
        worst = max(worst, evaluate(other, discover(other))["max_drift_mm"])
    cases = {
        "directional": evaluate(base, rail),
        "vertical_baseline": evaluate(base, AXES[2]),
        "rotated_old_axis": evaluate(turned, rail),
        "rotated_new_axis": evaluate(turned, discover(turned)),
        "point_lamp_single_anchor": evaluate(point_source, discover(point_source)),
        "random_100_worst_mm": worst,
        "max_projected_mm_for_32mm_rail": 32*gain,
        "projected_mm_if_aligned": 32*screen_gain(rail, rail),
        "40mm_screen_request_possible": 40 <= 32*gain,
    }
    for key in ("directional", "rotated_new_axis"):
        if cases[key]["max_drift_mm"] >= 1e-8:
            raise AssertionError(key)
    for key in ("vertical_baseline", "rotated_old_axis", "point_lamp_single_anchor"):
        if cases[key]["max_drift_mm"] <= 1:
            raise AssertionError(key)
    if worst >= 1e-8 or cases["40mm_screen_request_possible"]:
        raise AssertionError("Verification failed")
    return cases


def arm(lengths):
    def tip(q):
        a, b, c = q
        angles = (a, a+b, a+b+c)
        return tuple(dot(lengths, tuple(fn(x) for x in angles))
                     for fn in (math.cos, math.sin))

    q0 = tuple(map(math.radians, (25., -70., 80.)))
    desired = math.radians(15)
    locked = tip(q0)
    heading_row = (1., 1., 1.)

    def change_heading(q, step):
        _, _, tangent = probe(tip, q, 1e-5)
        g = dot(heading_row, tangent)
        if abs(g) < 1e-5:
            raise ValueError("Cannot rotate at this pose")
        return add(q, tangent, step/g)

    unchecked = math.dist(locked, tip(change_heading(q0, desired)))
    q = q0
    worst = heading_error = 0.
    corrections = 0
    for frame in range(1, 97):
        heading = sum(q0) + desired*smooth(frame/96)
        q = change_heading(q, heading-sum(q))
        # Newton correction in the plane of constant heading.
        for _ in range(6):
            err = add(locked, tip(q), -1)
            if math.hypot(*err) < 1e-9:
                break
            a, b, _ = probe(tip, q, 1e-5)
            c0, c1 = cross(b, heading_row), cross(heading_row, a)
            det = dot(a, c0)
            if abs(det) < 1e-5:
                raise ValueError("Singular correction")
            q = add(add(q, c0, err[0]/det), c1, err[1]/det)
            corrections += 1
        worst = max(worst, math.dist(locked, tip(q)))
        heading_error = max(heading_error, abs(heading-sum(q)))
    if worst > 1e-7 or heading_error > 1e-8:
        raise AssertionError("Contact or heading failed")
    return {"link_lengths_mm": lengths, "unverified_one_step_tip_error_mm": unchecked,
            "max_corrected_tip_error_mm": worst, "corrections": corrections,
            "rotation_degrees": math.degrees(sum(q)-sum(q0)),
            "max_heading_error_degrees": math.degrees(heading_error)}


if __name__ == "__main__":
    print(json.dumps({"wing": wing(), "arms": [arm(lengths) for lengths in
                      [(55, 42, 28), (60, 30, 35), (40, 58, 21)]]}, indent=2))
