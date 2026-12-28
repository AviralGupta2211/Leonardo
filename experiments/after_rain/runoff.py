"""A pendant bead at the drip tip. The leaf moves, the water goes into free flight.

The profile is a deliberately simple axisymmetric model. While attached it
stretches from its pinned pole. At separation the centre keeps its velocity
and the neck relaxes. This is animation with a volume constraint.
"""

from itertools import pairwise
from math import cos, exp, pi, sin, sqrt, tau

from .flight import plant, ramp
from .setpiece import item, mm

CLEARANCE = 0.004  # mm. Keep the surfaces optically touching across interpolated keys.
RADIUS = 1.86
RELEASE = 224
CAPTURE_HZ = 114
ROWS = 28


def shape(tension):
    """Dimensionless (z,r) meridian with finer samples at both poles."""
    out = []
    for i in range(ROWS + 1):
        phi = pi * i / ROWS
        z = cos(phi)
        w = exp(-3.45 * (1 - z))
        out.append((z + tension * 1.37 * w, sin(phi) * (1 - tension * 0.92 * w)))
    return out


def volume(profile):
    # Exact up to a constant factor for a ring mesh, including the taper.
    return sum((a - b) * (ra * ra + ra * rb + rb * rb) for (a, ra), (b, rb) in pairwise(profile))


def centre(profile):
    """First moment about the equator, divided by the piecewise frustum volume.

    Radius varies linearly along each ring pair. The same polygon factor
    cancels out of both integrals. Units are multiples of the base radius.
    """
    moment = 0
    for (a, u), (b, v) in pairwise(profile):
        h = a - b
        moment += h * a * (u * u + u * v + v * v)
        moment -= h * h * (u * u + 2 * u * v + 3 * v * v) / 4
    return moment / volume(profile)


def contact(vertices):
    """Use the lowest actual vertex of the folded lip, in the moving leaf frame."""
    end = max(p[1] for p in vertices)
    return min((p for p in vertices if end - p[1] < 0.5), key=lambda p: p[2])


BASE = volume(shape(0))


def strain(f):
    initial = 0.14 + 0.07 * sin(f * 0.27) + 0.04 * sin(f * 0.63)
    wobble = exp(-max(f - 181, 0) * 0.11) * sin(max(f - 181, 0) * 0.56)
    loading = ramp(f, 207, 219)
    necking = ramp(f, 219, RELEASE)
    attached = (initial + 0.12 * wobble) * (1 - loading) + 0.53 * loading + 0.47 * necking
    return attached * (1 - ramp(f, RELEASE, RELEASE + 1.9))


def body(f):
    """Vertical extension and compensating radius scale for each key."""
    e = strain(f)
    dt = max(f - RELEASE, 0)
    # Release tension by shortening first. Stretching here drives the neck
    # back through the blade between frames even under downward acceleration.
    axis = 1 - 0.16 * sin(dt * 2.25) * ramp(dt, 0, 0.88) * exp(-dt * 0.47)
    meridian = shape(e)
    cross = sqrt(BASE / (axis * volume(meridian)))
    return e, axis, cross, axis * (meridian[0][0] - centre(meridian)) * RADIUS


def pinned(f, pin):
    from math import radians

    from mathutils import Euler, Vector

    position, angles = plant(f)
    junction = Vector(position) + Euler(tuple(map(radians, angles))).to_matrix() @ Vector(pin)
    junction.z -= body(f)[3] + CLEARANCE
    return junction


def location(f, pin):
    from mathutils import Vector

    if f <= RELEASE:
        return pinned(f, pin)
    dt = f - RELEASE
    velocity = (pinned(RELEASE, pin) - pinned(RELEASE - 0.05, pin)) / 0.05
    return pinned(RELEASE, pin) + dt * velocity + Vector((0, 0, -4905 * (dt / CAPTURE_HZ) ** 2))


def points(tension, n=40):
    profile = shape(tension)
    yield 0.0, 0.0, RADIUS * profile[0][0]
    for z, r in profile[1:-1]:
        for i in range(n):
            yield RADIUS * r * cos(i * tau / n), RADIUS * r * sin(i * tau / n), RADIUS * z
    yield 0.0, 0.0, RADIUS * profile[-1][0]


def faces(n):
    pole = (ROWS - 1) * n + 1
    for i in range(n):
        a, b = i + 1, (i + 1) % n + 1
        yield 0, a, b
        for j in range(ROWS - 2):
            c, d = a + n, b + n
            yield a, c, d, b
            a, b = c, d
        yield a, pole, b


def build(blade):
    import bpy

    pin = contact([tuple(v.co * 1000) for v in blade.data.vertices])
    name = "Runoff   /   last water"
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([mm(v) for v in points(0)], [], list(faces(40)), shade_flat=False)
    mesh.materials.append(bpy.data.materials["Perch | Clear rain"])
    mesh.update()
    bead = item(name, mesh)
    bead.shape_key_add(name="Sphere")
    key = bead.shape_key_add(name="Pinned neck", from_mix=False)
    for point, coord in zip(key.data, points(1), strict=True):
        point.co = mm(coord)
    balance = bead.shape_key_add(name="Centre of mass", from_mix=False)
    balance.slider_min = -1
    for point in balance.data:
        point.co.z -= RADIUS / 1000
    for step in range(-8, 4 * 245 + 1):
        if step % 4 and step < 4 * 170:
            continue
        f = step / 4
        strength, axis, cross, _ = body(f)
        bead.location = mm(location(f, pin))
        balance.value = centre(shape(strength))
        balance.keyframe_insert("value", frame=f)
        bead.scale = (cross, cross, axis)
        bead.keyframe_insert("location", frame=f)
        bead.keyframe_insert("scale", frame=f)
        key.value = strength
        key.keyframe_insert("value", frame=f)
    return bead
