"""AFTER RAIN's brush-footed butterfly. Geometry is authored in mm about each pivot.

Only build() materializes the parts in Blender. The contact geometry and poses also
run in plain Python so a change to the perch or the takeoff can be checked cheaply.
"""

from itertools import combinations, pairwise
from math import atan2, cos, dist, exp, pi, radians, sin, sqrt, tau
from random import Random

_MM = 0.001
_ZERO = (0, 0, 0)
_RELEASE = 181
_FRAMES = (*range(-3, 244, 4), 244)


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return (y * w - z * v, z * u - x * w, x * v - y * u)


def _unit(a):
    return _mul(a, 1 / dist(a, _ZERO))


def _basis(direction):
    reference = (0, 0, 1) if abs(direction[2]) < 0.9 else (0, 1, 0)
    u = _unit(_cross(direction, reference))
    return u, _cross(direction, u)


def _along(a, b, factor):
    return _add(a, _mul(_sub(b, a), factor))


class _Mesh:
    """Batch the small scales, hairs and cuticle pieces that share a pivot."""

    def __init__(self):
        self.vertices = []
        self.faces = []
        self.paint = []

    def vertex(self, point):
        self.vertices.append(point)
        return len(self.vertices) - 1

    def face(self, indices, paint):
        self.faces.append(indices)
        self.paint.append(paint)

    def ring(self, center, u, v, count):
        return [
            self.vertex(
                _add(center, _add(_mul(u, cos(tau * i / count)), _mul(v, sin(tau * i / count))))
            )
            for i in range(count)
        ]

    def bridge(self, a, b, paint):
        for i in range(len(a)):
            self.face((a[i - 1], a[i], b[i], b[i - 1]), paint)

    def fan(self, ring, center, paint):
        for i in range(len(ring)):
            self.face((ring[i - 1], ring[i], center), paint)

    def oval(self, center, radii, paint, sides=20, steps=12):
        x, y, z = radii
        bottom = self.vertex(_add(center, (0, 0, -z)))
        prev = None
        for i in range(1, steps):
            t = pi * i / steps
            ring = self.ring(
                _add(center, (0, 0, -z * cos(t))), (x * sin(t), 0, 0), (0, y * sin(t), 0), sides
            )
            if prev is None:
                self.fan(ring[::-1], bottom, paint)
            else:
                self.bridge(prev, ring, paint)
            prev = ring
        self.fan(prev, self.vertex(_add(center, (0, 0, z))), paint)

    def tube(self, points, radii, paint, sides=10, flatten=1.0):
        """Transport the ring orientation along bends, including both turns of the coil."""
        prev = None
        for i, (point, r) in enumerate(zip(points, radii, strict=True)):
            tangent = _unit(_sub(points[min(i + 1, len(points) - 1)], points[max(i - 1, 0)]))
            if prev is None:
                u, v = _basis(tangent)
            else:
                u = _unit(_cross(v, tangent))
                v = _cross(tangent, u)
            ring = self.ring(point, _mul(u, r), _mul(v, r * flatten), sides)
            if prev is None:
                self.face(ring[::-1], paint)
            else:
                self.bridge(prev, ring, paint)
            prev = ring
        self.face(ring, paint)

    def seta(self, base, out, sweep, width, paint):
        """A blade with a short raised heel, swept tip and triangular cross section."""
        rise = _mul(out, dist(sweep, _ZERO) * 0.27)
        u = _mul(_unit(_cross(out, sweep)), width)
        v = _mul(_unit(_cross(sweep, u)), width * 0.48)
        heel = self.ring(_sub(base, _mul(out, 0.035)), _mul(u, 0.6), v, 3)
        bend = self.ring(_add(_add(base, rise), _mul(sweep, 0.42)), u, v, 3)
        self.face(heel[::-1], paint)
        self.bridge(heel, bend, paint)
        self.fan(bend, self.vertex(_add(_add(base, rise), sweep)), paint)


# Linear albedos for AgX. The pale scales pick up the colour of the incident light.
_PALETTE = {
    "Umber cuticle": ((0.031, 0.016, 0.011), 0.41),
    "Blue black": ((0.009, 0.009, 0.013), 0.49),
    "Membrane": ((0.059, 0.028, 0.014), 0.58),
    "Abdominal cuticle": ((0.018, 0.012, 0.011), 0.66),
    "Horn": ((0.12, 0.058, 0.021), 0.36),
    "Soot": ((0.013, 0.010, 0.011), 0.68),
    "Sable": ((0.052, 0.029, 0.018), 0.62),
    "Petrol": ((0.023, 0.047, 0.058), 0.48),
    "Ochre": ((0.23, 0.126, 0.046), 0.55),
    "Parchment": ((0.57, 0.399, 0.202), 0.59),
    "Cream": ((0.85, 0.734, 0.488), 0.54),
    "Amber lens": ((0.089, 0.046, 0.015), 0.31),
    "Bronze lens": ((0.041, 0.023, 0.013), 0.26),
    "Smoke lens": ((0.018, 0.014, 0.012), 0.23),
}


def _materials():
    import bpy

    palette = {}
    for name, (color, rough) in _PALETTE.items():
        mat = bpy.data.materials.new("Rain • " + name)
        mat.diffuse_color = (*color, 1)
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        bsdf = nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (*color, 1)
        bsdf.inputs["Roughness"].default_value = rough
        if name.endswith("lens"):
            # A dark moving pseudopupil where we look down the optical axes.
            angle = nodes.new("ShaderNodeLayerWeight")
            angle.location = (-650, 340)
            ramp = nodes.new("ShaderNodeValToRGB")
            ramp.location = (-430, 340)
            dark, light = ramp.color_ramp.elements
            dark.color = (*_mul(color, 0.18), 1)
            light.position = 0.64
            light.color = (*color, 1)
            ramp.color_ramp.interpolation = "EASE"
            links.new(angle.outputs["Facing"], ramp.inputs["Fac"])
            links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
            bsdf.inputs["Coat Weight"].default_value = 0.29
            bsdf.inputs["Coat Roughness"].default_value = rough * 0.54
        elif name in ("Umber cuticle", "Blue black", "Horn", "Abdominal cuticle"):
            coord = nodes.new("ShaderNodeTexCoord")
            noise = nodes.new("ShaderNodeTexNoise")
            bump = nodes.new("ShaderNodeBump")
            coord.location, noise.location, bump.location = (-880, -80), (-650, -80), (-370, -80)
            noise.inputs["Scale"].default_value = 13800
            noise.inputs["Detail"].default_value = 2.0
            bump.inputs["Strength"].default_value = 0.32
            bump.inputs["Distance"].default_value = 0.009 * _MM
            if name == "Abdominal cuticle":
                bsdf.inputs["Specular IOR Level"].default_value = 0.24
                noise.inputs["Scale"].default_value = 7400
                bump.inputs["Distance"].default_value = 0.018 * _MM
            links.new(coord.outputs["Object"], noise.inputs["Vector"])
            links.new(noise.outputs["Fac"], bump.inputs["Height"])
            links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        elif rough > 0.48:
            bsdf.inputs["Sheen Weight"].default_value = 0.14
        palette[name] = mat
    return palette


def _attach(parent, name, offset, geo=None, palette=None, origin=_ZERO):
    """Place a pivot in its parent's coordinates. Rebase vertices around this pivot."""
    import bpy

    data = None
    if geo is not None:
        data = bpy.data.meshes.new(name)
        data.from_pydata([_mul(_sub(v, origin), _MM) for v in geo.vertices], [], geo.faces)
        slots = {k: i for i, k in enumerate(dict.fromkeys(geo.paint))}
        for key in slots:
            data.materials.append(palette[key])
        data.polygons.foreach_set("material_index", [slots[k] for k in geo.paint])
        data.polygons.foreach_set("use_smooth", [True] * len(geo.faces))
        data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    obj.location = _mul(offset, _MM)
    if data is None:
        obj.empty_display_type = "PLAIN_AXES"
        obj.empty_display_size = 0.38 * _MM
    return obj


def _animate(obj, poses, *, quaternion=False):
    import bpy

    channel = "rotation_quaternion" if quaternion else "rotation_euler"
    if quaternion:
        obj.rotation_mode = "QUATERNION"
    for frame, angles in poses:
        setattr(obj, channel, angles if quaternion else tuple(map(radians, angles)))
        obj.keyframe_insert(data_path=channel, frame=frame, group="Local articulation")
    # Leave the newly built rig at the current time without advancing the scene.
    for curve in obj.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "BEZIER"
            key.handle_left_type = key.handle_right_type = "AUTO_CLAMPED"
        curve.update()
        getattr(obj, channel)[curve.array_index] = curve.evaluate(
            bpy.context.scene.frame_current_final
        )


def _leaf(x, y):
    return 0.007 * x * x + 0.009 * x - 0.0018 * y * y - 11.0


def _joints(kind, side):
    """Hip, femorotibial joint, tarsal hinge and loaded pad in thorax space."""
    if kind == "Mid":
        hip, knee, ankle = (2.68, 0.77, -3.77), (7.25, 5.65, -2.25), (7.33, 4.36, -7.39)
        x, y = 6.2 * side, 6.0
    else:
        hip, knee, ankle = (2.53, -3.1, -3.47), (7.2, -6.52, -1.7), (8.84, -10.08, -7.13)
        x, y = 7.6 * side, -9.2
    return tuple((side * x, y, z) for x, y, z in (hip, knee, ankle)) + ((x, y, _leaf(x, y)),)


def _leg_pose(kind, side, amount):
    """Local XYZ angles in degrees. Flex the knee and ankle as the femur sweeps aft."""
    if kind == "Mid":
        angles = ((0, -13 * side, -16 * side), (-55, 19 * side, 0), (-18, 9 * side, 0))
    else:
        angles = ((0, -6 * side, -21 * side), (-29, 16 * side, 0), (-44, 16 * side, 0))
    return tuple(_mul(a, amount) for a in angles)


def _fold(kind, side):
    # Hold both ends of the planted interval. Stagger the rear pair's follow-through.
    delay = (2 if kind == "Hind" else 0) + (1 if side < 0 else 0)
    yield -3, 0
    yield _RELEASE, 0
    yield 184 + delay, 0.23
    yield 190 + delay, 0.82
    for frame in (*range(195 + delay, 244, 4), 244):
        yield frame, 0.96 + 0.035 * sin(tau * (frame - delay) / 19)


def _limb_keys(kind, side, index):
    from mathutils import Euler, Quaternion

    # Swivel the bent knee about the line joining hip and ankle. Apply the
    # inverse turn at the ankle so neither pad nor claw slides during loading.
    hip, _, ankle, _ = _joints(kind, side)
    axis = _unit(_sub(ankle, hip))
    sign = side * (1 if kind == "Mid" else -1) * (1 - index)
    for frame, amount in _fold(kind, side):
        if frame == _RELEASE:
            delay = (3 if kind == "Hind" else 0) + side
            for f, tilt in ((24, 0.6), (52, -0.4), (93, 0.5), (123, 1.35), (148, -0.3)):
                yield f + delay, Quaternion(axis, radians(tilt * sign))
            yield 168, Quaternion(axis, 0)
            yield 176 + side, Quaternion(axis, radians(2.6 * sign))
            yield 180, Quaternion(axis, 0)
        yield (
            frame,
            Euler(tuple(map(radians, _leg_pose(kind, side, amount)[index]))).to_quaternion(),
        )


def _pad(geo, foot, side, forward):
    # Convex sole tangent to the wet surface. Keep a real vertex at the contact.
    x, y, z = foot
    bottom = geo.vertex(foot)
    prev = None
    for radius, lift in ((0.7, 0.022), (1.0, 0.084), (0.72, 0.19)):
        ring = []
        for j in range(16):
            dx = radius * 0.125 * cos(tau * j / 16)
            dy = radius * 0.20 * sin(tau * j / 16)
            ring.append(geo.vertex((x + dx, y + dy, _leaf(x + dx, y + dy) + lift)))
        if prev is None:
            geo.fan(ring[::-1], bottom, "Membrane")
        else:
            geo.bridge(prev, ring, "Membrane")
        prev = ring
    geo.fan(prev, geo.vertex((x, y, z + 0.24)), "Horn")
    for claw in (-1, 1):
        arc = []
        for width, length, height in (
            (0.08, -0.02, 0.18),
            (0.15, 0.09, 0.235),
            (0.18, 0.23, 0.19),
            (0.16, 0.30, 0.09),
            (0.118, 0.29, 0.034),
        ):
            u, v = x + side * claw * width, y + forward * length
            arc.append((u, v, _leaf(u, v) + height))
        geo.tube(arc, (0.065, 0.06, 0.046, 0.029, 0.007), "Horn", 8)


def _leg_shapes(kind, side):
    hip, knee, ankle, foot = _joints(kind, side)
    forward = 1 if kind == "Mid" else -1
    coxa, femur, tibia, tarsus = (_Mesh() for _ in range(4))
    socket = (side * 1.48, hip[1] * 0.64, -1.89)
    coxa.tube(
        [socket, _add(hip, (-side * 0.23, 0, 0.63)), hip], (0.74, 0.49, 0.32), "Umber cuticle", 14
    )
    # A scaly cuff over the coxa, clear of the moving trochanter.
    rng = Random(703 + 3 * forward + side)
    cuff = _along(socket, hip, 0.59)
    coxa.oval(cuff, (0.65, 0.78, 0.61), "Blue black")
    for _ in range(145):
        angle, t = rng.uniform(-1.74, 0.58), rng.uniform(-0.89, 0.89)
        r = sqrt(1 - t * t)
        out = (side * r * cos(angle), t, r * sin(angle))
        base = _add(cuff, (0.65 * out[0], 0.78 * out[1], 0.61 * out[2]))
        tone = rng.choice(("Sable", "Soot", "Petrol"))
        if -0.44 < t < 0.1 and angle > -0.85:
            tone = rng.choice(("Ochre", "Parchment", "Cream"))
        coxa.seta(base, out, (0.12 * side, -0.21, -rng.uniform(0.23, 0.52)), 0.042, tone)
    for geo, a, b, widths in (
        (femur, hip, knee, (0.31, 0.39, 0.34, 0.212, 0.244)),
        (tibia, knee, ankle, (0.183, 0.15, 0.156, 0.186, 0.143)),
    ):
        geo.oval(a, (widths[0] * 1.19,) * 3, "Membrane", 12, 8)
        geo.tube([_along(a, b, t) for t in (0, 0.14, 0.51, 0.91, 1)], widths, "Blue black", 14)
        d = _unit(_sub(b, a))
        u, v = _basis(d)
        # A broken line of buff scales and swept tibial spines on the trailing edge.
        for i in range(26):
            t = 0.11 + 0.031 * i
            theta = 2.4 * i + side
            out = _add(_mul(u, cos(theta)), _mul(v, sin(theta)))
            r = widths[1] + (widths[3] - widths[1]) * t
            base = _add(_along(a, b, t), _mul(out, r * 0.95))
            length = 0.27 + 0.12 * sin(2.7 * i)
            tone = "Parchment" if i % 7 in (0, 1) else "Sable"
            geo.seta(base, out, _mul(d, length), 0.036, tone)
        for t in (0.17, 0.86):
            r = widths[1] if t < 0.5 else widths[3]
            band = [_along(a, b, t + dt) for dt in (-0.015, 0, 0.023)]
            geo.tube(band, (r * 0.98, r * 1.08, r * 1.02), "Ochre", 14)
    for side_spur in (-1, 1):
        start = _along(knee, ankle, 0.935)
        tip = _add(ankle, (0.32 * side_spur, -forward * 0.15, -0.5))
        tibia.tube([start, _along(start, tip, 0.48), tip], (0.105, 0.076, 0.009), "Horn", 8)

    def instep(t):
        bend = (-0.33 * side, -0.55 * forward, -0.17)
        return _add(_along(ankle, _add(foot, (0, 0, 0.16)), t), _mul(bend, sin(pi * t)))

    a = ankle
    for i, t in enumerate((0.4, 0.61, 0.77, 0.9, 1.0)):
        b = instep(t)
        r = 0.124 - 0.01 * i
        tarsus.oval(a, (1.13 * r,) * 3, "Horn", 10, 6)
        tarsus.tube([a, _along(a, b, 0.71), b], (r, r * 0.72, r * 1.09), "Umber cuticle")
        a = b
    _pad(tarsus, foot, side, forward)
    return coxa, femur, tibia, tarsus


def _walking_leg(root, palette, kind, side, suffix):
    name = kind + suffix
    hip, knee, ankle, foot = _joints(kind, side)
    coxa, *limbs = _leg_shapes(kind, side)
    _attach(root, name + " • Coxa", hip, coxa, palette, hip)
    previous, parent = _ZERO, root
    for i, (label, pivot, geo) in enumerate(
        zip(("Femur", "Tibia", "Tarsus"), (hip, knee, ankle), limbs)
    ):
        parent = _attach(parent, name + " • " + label, _sub(pivot, previous), geo, palette, pivot)
        _animate(parent, _limb_keys(kind, side, i), quaternion=True)
        previous = pivot
    return _attach(parent, name + " • Contact", _sub(foot, ankle))


def _surface(y, rx, rz, z, angle, segment):
    """Keep the down rooted on the same irregular shell as the underlying plate."""
    size = 1
    if segment is not None:
        phase = 1.72 * segment + 0.56 * y
        y += 0.052 * sin(3 * angle + phase) + 0.021 * sin(7 * angle - phase)
        size += 0.009 * sin(6 * angle - phase) + 0.005 * cos(11 * angle + phase)
    return (rx * size * cos(angle), y, z + rz * size * sin(angle))


def _loft(geo, sections, paint, count=36, segment=None):
    """Cross sections (y, width radius, height radius, z), tail to head."""
    prev = None
    for y, rx, rz, z in sections:
        ring = [geo.vertex(_surface(y, rx, rz, z, -tau * j / count, segment)) for j in range(count)]
        if prev is None:
            geo.face(ring[::-1], paint)
        else:
            geo.bridge(prev, ring, paint)
        prev = ring
    geo.face(ring, paint)


def _flank_tuft(rng, segment, side):
    """Broken buff dashes above the spiracles, with finer echoes below and dorsally."""
    angle, along = rng.choice(((0.48, 0.46), (0.48, 0.46), (-0.30, 0.61), (0.97, 0.31)))
    angle += 0.094 * sin(segment * 1.85 + side * 0.25) + rng.gauss(0, 0.094)
    along += 0.096 * cos(segment * 2.47 + angle + 0.31 * side) + rng.gauss(0, 0.093)
    return (angle if side > 0 else pi - angle), max(0.15, min(0.81, along))


def _coat(geo, sections, rng, count, segment=None):
    """Comb the scales down the flanks. Break the collar into uneven light tufts."""
    for i in range(count):
        y = rng.uniform(sections[0][0], sections[-1][0])
        tuft = segment is not None and i < 0.16 * count
        if tuft:
            angle, along = _flank_tuft(rng, segment, 1 if i % 2 else -1)
            y = sections[0][0] * along
        else:
            angle = rng.random() * tau
        for low, high in pairwise(sections):
            if high[0] >= y:
                break
        span = high[0] - low[0]
        rx, rz, z = _along(low[1:], high[1:], (y - low[0]) / span)
        dw, dh, dz = _mul(_sub(high[1:], low[1:]), 1 / span)
        x, h = cos(angle), sin(angle)
        ny = -dw * x * x / rx - (dz + dh * h) * h / rz
        normal = _unit((x / rx, ny, h / rz))
        tangent = (-dw * x, -1, -dz - dh * h)
        swirl = 0.46 * x + rng.uniform(-0.27, 0.27)
        direction = _unit(_add(tangent, _mul((-rx * h, 0, rz * x), -swirl / rx)))
        point = _surface(y, rx, rz, z, angle, segment)
        tone = rng.choice(("Soot", "Soot", "Sable", "Blue black", "Petrol"))
        if segment is not None:
            # Broad lanceolate scales under a sparser layer of fine guard hairs.
            length = rng.uniform(0.25, 0.55)
            width = rng.uniform(0.028, 0.062)
            if tuft:
                tone = rng.choice(("Sable", "Ochre", "Ochre", "Parchment", "Parchment", "Cream"))
            elif rng.random() < 0.18:
                length, width = rng.uniform(0.45, 0.77), rng.uniform(0.009, 0.019)
                tone = rng.choice(("Soot", "Sable", "Sable", "Ochre"))
            elif rng.random() < 0.06:
                tone = rng.choice(("Ochre", "Sable", "Parchment"))
        else:
            length = rng.uniform(0.37, 0.94) * (1 + 0.17 * h)
            collar = abs(y - 3.85 + 1.4 * h + 0.18 * sin(9 * angle))
            flank = abs(y + 1.85 - h) < 0.52 and abs(h + 0.24) < 0.22
            pale = (collar < 0.56 and h > -0.58 and abs(x) > 0.24) or flank
            if pale and rng.random() < 0.76:
                tone = rng.choice(("Ochre", "Parchment", "Cream", "Cream"))
            width = rng.uniform(0.016, 0.052)
        geo.seta(point, normal, _mul(direction, length), width, tone)


def _thorax():
    rng = Random(250)
    geo = _Mesh()
    sections = [
        (-6.1, 1.76, 1.83, -0.24),
        (-5.1, 2.55, 2.49, -0.1),
        (-3.7, 3.14, 3.17, 0.04),
        (-1.9, 3.48, 3.54, 0.14),
        (-0.5, 3.57, 3.73, 0.23),
        (1.7, 3.55, 3.72, 0.24),
        (3.1, 3.21, 3.38, 0.18),
        (4.6, 2.58, 2.65, 0.12),
        (5.49, 1.91, 1.92, 0.08),
        (6.4, 1.45, 1.44, 0.15),
    ]
    _loft(geo, sections, "Blue black", 48)
    _coat(geo, sections, rng, 8200)
    for side in (-1, 1):
        # Tegulae cover both wing hinges, without inheriting the flapping motion.
        for x, y, z in ((3.15, 1.9, 1.65), (3.0, -1.8, 1.35)):
            shoulder = (side * (x - 0.20), y, z)
            geo.oval(shoulder, (0.84, 1.47, 0.97), "Umber cuticle")
            for _ in range(180):
                a = rng.uniform(-0.9, 1.72)
                t = rng.uniform(-0.86, 0.93)
                r = sqrt(1 - t * t)
                p = (side * cos(a) * r, t, sin(a) * r)
                base = _add(shoulder, (0.84 * p[0], 1.47 * p[1], 0.97 * p[2]))
                tone = (
                    "Parchment" if t > 0.6 and a < 0.25 else rng.choice(("Soot", "Petrol", "Sable"))
                )
                geo.seta(base, p, (0.1 * side, rng.uniform(-0.8, -0.36), -0.16), 0.051, tone)
        # Fine guard hairs catch the rim light along the back.
        for _ in range(140):
            y = rng.uniform(-2.1, 1.7)
            a = rng.uniform(0.13, 1.22)
            outward = (side * sin(a), 0, cos(a))
            point = (3.49 * outward[0], y, 0.13 + 3.63 * outward[2])
            geo.seta(
                point,
                outward,
                (side * rng.random() * 0.31, -rng.uniform(0.7, 1.56), 0.23),
                0.016,
                rng.choice(("Sable", "Soot", "Ochre", "Petrol")),
            )
    return geo


def _abdomen(root, palette):
    rng = Random(4371)
    parent = root
    offset = (0, -4.95, -0.23)
    # Eight overlapping plates. Their breathing angles accumulate toward the tip.
    lengths = (2.65, 3.05, 3.25, 3.2, 3.01, 2.86, 2.52, 2.24)
    widths = (2.17, 2.28, 2.19, 2.11, 1.96, 1.78, 1.51, 1.13, 0.33)
    for i, length in enumerate(lengths):
        geo = _Mesh()
        a, b = widths[i : i + 2]
        fall = -length * 0.075
        sections = [
            (-length - 0.18, b * 0.85, b * 0.8, fall),
            (-length + 0.04, b * 1.02, b * 0.94, fall),
            (-length * 0.58, (a + b) * 0.53, (a + b) * 0.5, fall * 0.55),
            (-0.24, a * 0.99, a * 0.91, -0.02),
            (0.18, a * 0.85, a * 0.81, 0.0),
        ]
        _loft(geo, sections, "Abdominal cuticle", segment=i)
        _coat(geo, sections, rng, int(a * 590), segment=i)
        if i < 7:
            # Lateral spiracles sit just above a broken buff stripe.
            for side in (-1, 1):
                spot = (side * (a + b) * 0.526, -length * 0.58, fall * 0.55)
                geo.oval(spot, (0.065, 0.21, 0.143), "Ochre", 14, 8)
                geo.oval(_add(spot, (0.046 * side, 0, 0)), (0.044, 0.144, 0.099), "Soot", 14, 8)
        else:
            geo.oval((0, -length, fall), (0.33, 0.46, 0.31), "Abdominal cuticle")
        parent = _attach(parent, f"Abdomen • A{i + 1}", offset, geo, palette)
        offset = (0, -length, fall)
        _animate(parent, ((f, _breath(i, f)) for f in _FRAMES))


def _breath(i, frame):
    cycle = sin(frame * tau / 61 - i * 0.19) + 0.29 * sin(frame * tau / 37 - i * 0.23)
    flight = min(1, max(0, (frame - _RELEASE) / 11))
    lift = -0.71 + 0.32 * sin(tau * (frame - _RELEASE) / 19 - i * 0.29)
    return (cycle * 0.29 + flight * lift, 0, 0.081 * sin(frame * tau / 73 - i * 0.33))


def _foreleg(root, palette, side, suffix):
    rng = Random(866 + side)
    geo = _Mesh()
    # The reduced forelimb folds back on itself under the prothorax.
    shoulder = (side * 1.50, 3.51, -1.72)
    elbow = (1.12 * side, 1.37, -2.6)
    wrist = (0.71 * side, 2.84, -0.98)
    tip = (0.37 * side, 3.33, -0.32)
    geo.tube([_ZERO, (0.79 * side, 0.26, -1.22), elbow], (0.5, 0.39, 0.21), "Umber cuticle", 14)
    geo.oval(elbow, (0.25, 0.26, 0.24), "Horn")
    geo.tube([elbow, _along(elbow, wrist, 0.7), wrist, tip], (0.19, 0.16, 0.22, 0.078), "Soot", 14)
    for _ in range(175):
        t, angle = rng.random(), rng.random() * tau
        base = _along(_along(elbow, wrist, 0.34), tip, t)
        out = (cos(angle), 0.71 * sin(angle), -0.71 * sin(angle))
        paint = rng.choice(("Sable", "Parchment", "Ochre")) if t > 0.64 else "Soot"
        geo.seta(_add(base, _mul(out, 0.12)), out, _mul(_add(out, (0, 0.9, 1)), 0.26), 0.03, paint)
    brush = _attach(root, "Fore • Brush" + suffix, shoulder, geo, palette)
    _animate(
        brush,
        (
            (f, (2.3 * sin(f * 0.135 + side), 0, side * 3.1 * sin(0.093 * f + side)))
            for f in _FRAMES
        ),
    )


def _cornea(level=5):
    """Dual of a subdivided icosahedron. Adjacent lenses share their whole rim."""
    phi = (1 + sqrt(5)) * 0.5
    points = []
    for i in (-1, 1):
        for j in (-phi, phi):
            points.extend(map(_unit, ((0, i, j), (i, j, 0), (j, 0, i))))
    triangles = [
        tri
        for tri in combinations(range(12), 3)
        if all(dist(points[i], points[j]) < 1.1 for i, j in combinations(tri, 2))
    ]

    for _ in range(level):
        edges = {}

        def middle(i, j, edges=edges):
            key = (min(i, j), max(i, j))
            if key not in edges:
                edges[key] = len(points)
                points.append(_unit(_add(points[i], points[j])))
            return edges[key]

        refined = []
        for a, b, c in triangles:
            ab, bc, ca = middle(a, b), middle(b, c), middle(c, a)
            refined.extend(((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)))
        triangles = refined

    def shape(p):
        x, y, z = p
        return (1.53 * x, 1.83 * y + 0.14 * z, 1.94 * z)

    rng = Random(305)
    geo = _Mesh()
    rims = [[] for _ in points]
    for p in points:
        # Vary the lens sag slightly to break up broad, glassy reflections.
        geo.vertex(shape(_mul(p, 1 + rng.uniform(0.00065, 0.00125))))
    for a, b, c in triangles:
        center = _unit(_add(points[a], _add(points[b], points[c])))
        idx = geo.vertex(shape(center))
        for i in (a, b, c):
            rims[i].append((idx, center))
    for i, p in enumerate(points):
        u, v = _basis(p)

        def angle(item, u=u, v=v):
            x, y, z = item[1]
            return atan2(x * v[0] + y * v[1] + z * v[2], x * u[0] + y * u[1] + z * u[2])

        tone = rng.choice(("Smoke lens", "Bronze lens", "Bronze lens", "Amber lens"))
        geo.fan([j for j, _ in sorted(rims[i], key=angle)], i, tone)
    return geo, len(points)


def _eyes(head, palette):
    import bpy

    geo, centers = _cornea()
    left = _attach(head, "Ommatidia.L", (-2.02, 0.58, 0.13), geo, palette)
    # Keep a smooth reflection within each facet and a small break at its edge.
    edges = left.data.edges
    edges.foreach_set("use_edge_sharp", [min(e.vertices) >= centers for e in edges])
    left.data.update()
    right = left.copy()
    right.name = "Ommatidia.R"
    bpy.context.collection.objects.link(right)
    right.location.x *= -1
    left.rotation_euler.y = radians(-6)
    right.rotation_euler.y = radians(6)


def _face():
    geo = _Mesh()
    rng = Random(556)
    geo.oval(_ZERO, (2.43, 1.89, 2.14), "Blue black", 40, 24)
    for side in (-1, 1):
        geo.oval((1.82 * side, 0.12, 0.1), (1.64, 1.925, 2.07), "Umber cuticle", 32, 20)
        geo.oval((0.94 * side, 1.14, 1.53), (0.46, 0.46, 0.39), "Sable")
        # A narrow ivory arc follows the back of each eye.
        for _ in range(310):
            angle = rng.uniform(-1.14, 1.87)
            t = rng.uniform(-0.64, -0.36)
            r = sqrt(1 - t * t)
            n = (side * r * cos(angle), t, r * sin(angle))
            p = (side * 1.82 + 1.64 * n[0], 0.12 + 1.925 * t, 0.1 + 2.07 * n[2])
            tone = (
                "Cream" if sin(5 * angle + 1.3) > -0.18 else rng.choice(("Sable", "Ochre", "Soot"))
            )
            geo.seta(p, n, (side * 0.044, -rng.uniform(0.24, 0.58), -0.075), 0.04, tone)

    for _ in range(2550):
        angle = rng.random() * tau
        h = rng.uniform(-1, 1)
        r = sqrt(1 - h * h)
        n = (r * cos(angle), r * sin(angle), h)
        x, y, z = 2.43 * n[0], 1.89 * n[1], 2.14 * h
        if abs(x) > 0.94 and y > -0.24 and abs(z) < 1.75:
            continue
        # Split the comb at the crown and draw the front tuft down to the palps.
        sweep = (0.29 * x, -z + 0.45, -1.28 * y + 0.17)
        tone = rng.choice(("Soot", "Sable", "Blue black", "Soot", "Petrol"))
        if 0.36 < abs(x) < 0.78 and 0.07 < z < 1.38 and y > 1 and rng.random() < 0.75:
            tone = rng.choice(("Cream", "Cream", "Parchment"))
        geo.seta(
            (x, y, z),
            n,
            _mul(_unit(sweep), rng.uniform(0.16, 0.54)),
            rng.uniform(0.018, 0.046),
            tone,
        )
    return geo


def _mouth():
    rng = Random(777)
    geo = _Mesh()
    for side in (-1, 1):
        # Furry labial palps flank, but do not conceal, the paired feeding tube.
        palp = [
            (side * x, y, z)
            for x, y, z in (
                (0.72, 0.86, -1.39),
                (0.83, 1.52, -1.8),
                (0.87, 2.22, -1.61),
                (0.79, 2.55, -1.08),
                (0.69, 2.66, -0.58),
                (0.65, 2.66, -0.38),
            )
        ]
        radii = (0.37, 0.42, 0.37, 0.29, 0.17, 0.047)
        geo.tube(palp, radii, "Soot", 16)
        for i, (a, b) in enumerate(pairwise(palp)):
            d = _unit(_sub(b, a))
            u, v = _basis(d)
            for _ in range(118):
                t, angle = rng.random(), rng.random() * tau
                out = _add(_mul(u, cos(angle)), _mul(v, sin(angle)))
                r = radii[i] * (1 - t) + radii[i + 1] * t
                base = _add(_along(a, b, t), _mul(out, r * 0.97))
                pale = (out[1] > 0.13 and i < 4) or (i == 1 and out[2] < 0)
                tone = rng.choice(("Cream", "Parchment", "Cream", "Sable")) if pale else "Soot"
                geo.seta(base, out, _mul(d, rng.uniform(0.22, 0.48)), 0.034, tone)

        path = [(0.07 * side, 1.41, -1.19), (0.07 * side, 2.17, -1.62), (0.07 * side, 2.76, -2.06)]
        widths = [0.139, 0.111, 0.087]
        for j in range(161):
            t = j / 160
            a = t * tau * 2.38
            r = 1.31 - 1.10 * t
            path.append(
                (side * (0.061 - 0.031 * t) + 0.15 * t, 1.62 + r * cos(a), -2.56 - r * sin(a))
            )
            widths.append(0.085 - 0.048 * t)
        geo.tube(path, widths, "Horn" if side < 0 else "Umber cuticle", 10)
    return geo


def _antenna(side):
    """Conical flagellomeres with dark seams, a slight bow and a flattened club."""
    geo = _Mesh()

    def shaft(t):
        return (
            side * (10.15 * t + 1.58 * sin(pi * t)),
            23.8 * t,
            8.65 * t + 2.09 * sin(1.32 * pi * t),
        )

    def radius(t):
        club = max(0, (t - 0.82) / 0.18)
        return 0.122 - 0.052 * t + 0.268 * sin(2.68 * club) ** 1.5

    geo.tube([shaft(t) for t in (0, 0.016, 0.038, 0.058)], (0.22, 0.28, 0.19, 0.161), "Horn", 16)
    for i in range(46):
        a, b = 0.055 + 0.945 * i / 46, 0.055 + 0.945 * (i + 1) / 46
        mid = a + 0.72 * (b - a)
        p, q = shaft(a), shaft(b)
        r = radius(a)
        tone = "Blue black" if i < 36 else "Umber cuticle"
        if i > 42:
            tone = "Ochre" if i == 45 else "Horn"
        geo.tube([p, shaft(mid), q], (r, radius(mid) * 1.11, radius(b) * 0.91), tone, 12, 0.87)
        # The narrow collar overlaps the joint so no daylight can leak through.
        geo.tube(
            [_along(p, q, 0.89), q, shaft(b + 0.001)],
            (radius(b) * 0.99, radius(b) * 1.03, radius(b)),
            "Parchment" if i % 4 == 0 else "Sable",
            12,
            0.87,
        )
    geo.oval(shaft(1), (0.144, 0.151, 0.138), "Ochre")
    return geo


def _sway(side, frame):
    # Two small asymmetric sampling gestures in the close-up. Airflow raises the clubs.
    t = frame + side * 4.3
    flick = exp(-(((t - 20) / 4.2) ** 2)) - 0.6 * exp(-(((t - 27) / 4.8) ** 2))
    flight = min(1, max(0, (frame - _RELEASE) / 14))
    pitch = 1.46 * sin(t * 0.147) + 0.51 * sin(t * 0.31 + side) + 3.45 * flick
    yaw = 1.7 * sin(t * 0.112 + side) - 1.6 * flick
    return (pitch + flight * (6.3 + sin(t * tau / 19)), 0, side * (yaw - flight * 3.4))


def _head(root, palette):
    head = _attach(root, "Head • Frons", (0, 7.8, 0.5), _face(), palette)
    _animate(
        head,
        (
            (f, (1.56 * sin(f * 0.09), 0.81 * sin(f * 0.116), 1.88 * sin(f * 0.067 - 0.36)))
            for f in _FRAMES
        ),
    )
    _eyes(head, palette)
    mouth = _attach(head, "Palps • Coiled proboscis", _ZERO, _mouth(), palette)
    _animate(mouth, ((f, (1.1 * sin(f * 0.124), 0, 0)) for f in _FRAMES))
    for side, suffix in ((-1, ".L"), (1, ".R")):
        scape = _attach(
            head, "Antenna" + suffix, (0.94 * side, 1.14, 1.53), _antenna(side), palette
        )
        _animate(scape, ((f, _sway(side, f)) for f in (*range(-3, 244, 3), 244)))


def build(root):
    """Build below the thorax root. Return four animated witness empties at the soles."""
    palette = _materials()
    _attach(root, "Thorax • Velvet and tegulae", _ZERO, _thorax(), palette)
    _abdomen(root, palette)
    _head(root, palette)
    contacts = {}
    for side, suffix in ((-1, ".L"), (1, ".R")):
        _foreleg(root, palette, side, suffix)
        for kind in ("Mid", "Hind"):
            contacts[kind + suffix] = _walking_leg(root, palette, kind, side, suffix)
    return contacts
