"""Mechanical studies in lacquer, enamel and brass. Units are metres and seconds.

The motion models are independent of Blender. Bake them to ordinary transform
keys so the saved shot needs neither a physics cache nor Python on playback.
"""

from bisect import bisect_right
from itertools import pairwise
from math import acos, asin, atan2, cos, hypot, pi, sin, sqrt, tau
from random import Random

_G = 9.81
_FPS = 24

# Target, eye, focal length on a 36 mm sensor. Keep the whole travel in view.
_VIEWS = {
    "bounce": ((0.07, 0.0, 1.015), (1.0, -7.55, 2.35), 50.0),
    "pendulum": ((0.0, 0.0, 0.91), (1.14, -8.64, 2.81), 55.0),
    "roll": ((-0.02, 0.0, 0.99), (0.81, -6.72, 4.15), 54.0),
    "domino": ((-0.21, 0.0, 0.59), (-6.52, -8.27, 4.66), 58.0),
}


def _view(mode, eye, *, hook=False, overhead=False):
    if overhead:
        # A millimetre towards -Y keeps track-to's up vector defined and +X
        # screen right. Allow for perspective at the tops of standing tiles.
        x = 0.18 if mode == "domino" and not hook else 0.0
        z = _VIEWS[mode][0][2]
        distance = {"bounce": 9.0, "pendulum": 10.0, "roll": 10.0, "domino": 12.0}[mode]
        return (x, 0.0, z), (x, -0.001, z + distance), _VIEWS[mode][2]
    if eye is None and not hook:
        return _VIEWS[mode]

    # Allow for both dolly travel and the full projected width when broadside.
    # The tile row extends further right as the last tile falls. From above
    # and below, look along it a little to show the faces carrying the pips.
    _, _, lens = _VIEWS[mode]
    x, z, distance = {
        "bounce": (0.0, 1.11, 7.7),
        "pendulum": (0.0, 0.91, 9.5),
        "roll": (0.0, 0.99, 7.6),
        "domino": (0.18 if eye == "side" else -0.10, 0.70, 13.0),
    }[mode]
    yaw = -0.44 if mode == "domino" and eye != "side" else 0.0
    if hook:
        eye = eye or "high"
        x = yaw = 0.0
    dz = {"low": 0.32 - z, "side": 0.0, "high": 0.63 * distance}[eye]
    run = sqrt(distance**2 - dz**2)
    return (x, 0.0, z), (x + run * sin(yaw), -run * cos(yaw), z + dz), lens


# Positions, pad height, ball radius, drop height, seconds past the initial apex.
_DROPS = (
    (-1.60, 0.18, 0.44, 0.30, 0.91, 0.25),
    (0.0, -0.26, 0.19, 0.43, _G / 8, 2 / _FPS),
    (1.60, 0.18, 0.32, 0.34, 1.04, 0.42),
)


def _flights(height, lead, restitution=0.92):
    """Parabolic flights between successive impacts, including the initial drop."""
    span = 2 * sqrt(2 * height / _G)
    start = -span / 2 - lead
    # Hard rubber on a rigid pad. Stop once even the apex is below a millimetre.
    while _G * span**2 / 8 >= 0.001:
        yield start, start + span
        start += span
        span *= restitution


def _clearance(flights, t):
    for start, end in flights:
        if start <= t < end:
            return 0.5 * _G * (t - start) * (end - t)
    return 0.0


# Five touching bobs. The two suspension points of each bob share a horizontal
# pivot axis. The effective length is measured to the centre of the ball.
_BOB = 0.245
_PIVOT = 1.93
_STRING = 1.29
_RELEASE = 0.565


def _period(length, amplitude):
    """Finite-amplitude pendulum period via the arithmetic-geometric mean."""
    a, b = 1.0, cos(amplitude / 2)
    for _ in range(3):
        a, b = (a + b) / 2, sqrt(a * b)
    return tau * sqrt(length / _G) / a


def _swing(amplitude, phase):
    # First nonlinear correction to a cosine, exact at apex and transfer.
    # The omitted harmonics are O(amplitude**5) for these sub-40-degree swings.
    c = cos(phase)
    return amplitude * c * (1 + amplitude**2 * (1 - c * c) / 48)


def _transfers(duration):
    """Half swings in a Newton's cradle, starting just after the left apex."""
    amplitude = _RELEASE
    start = -0.30 * _period(_STRING, amplitude)
    while start < duration:
        end = start + _period(_STRING, amplitude) / 2
        yield start, end, amplitude
        # Instantaneous impulse through the three stationary middle balls.
        # Bottom speed is proportional to sin(amplitude / 2) by energy balance.
        amplitude = 2 * asin(0.97 * sin(amplitude / 2))
        start = end


def _cradle(swings, t):
    """Local Y rotations of the two end suspensions, positive towards the left."""
    for i, (start, end, amplitude) in enumerate(swings):
        if start < t < end:
            angle = _swing(amplitude, pi * ((t - start) / (end - start) - 0.5))
            return (0.0, -angle) if i % 2 else (angle, 0.0)
    return 0.0, 0.0


# Lane centre Y, track low point, track radius, ball radius, amplitude, phase.
_LANES = (
    (-0.57, 0.22, 2.65, 0.435, 0.63, 2.62),
    (0.57, 0.77, 2.90, 0.345, 0.55, -0.44),
)


def _roll(lane, t):
    """Track angle from the nadir and absolute spin angle in world space."""
    _, _, track, radius, amplitude, phase = lane
    arm = track - radius
    # A uniform solid sphere rolls without slipping. Its I = 2mr²/5 increases
    # the effective pendulum length by 7/5. Ignore drag and rolling resistance.
    angle = _swing(amplitude, phase + tau * t / _period(1.4 * arm, amplitude))
    return angle, angle * arm / radius


_COUNT = 9
_HEIGHT = 1.28
_WIDTH = 0.72
_THICKNESS = 0.19
_PITCH = 0.56
_FILLET = 0.024
_DECK = 0.14
# Rotate about the centre of the lower leading fillet. The contact point can
# slip by the small arc length of the fillet. Its height stays on the deck.
_ARM = _HEIGHT - 2 * _FILLET
_BASE = _THICKNESS - 2 * _FILLET
_HIT = asin((_PITCH - _THICKNESS) / _ARM)
_PARALLEL = acos(_THICKNESS / _PITCH)


def _fall_table():
    """Time to tip about a lower edge, from conservation of mechanical energy."""
    # Model a travelling wave with the same incoming kick at each handoff.
    # The kick approximates the impulse from the train of leaning tiles.
    initial = 0.70 * sqrt(_G / _HEIGHT)
    inertia = (_HEIGHT**2 + _THICKNESS**2) / 12 + (_ARM**2 + _BASE**2) / 4

    def rate(angle):
        drop = (_ARM * (1 - cos(angle)) - _BASE * sin(angle)) / 2
        return sqrt(initial**2 + 2 * _G * drop / inertia)

    # Integrate dt = d(angle)/omega once, including the exact first contact.
    angles = sorted([i * pi / 256 for i in range(129)] + [_HIT, _PARALLEL])
    times = [0.0]
    for a, b in pairwise(angles):
        times.append(times[-1] + (b - a) / rate((a + b) / 2))
    return angles, times


_ANGLES, _TIMES = _fall_table()
_STEP = _TIMES[_ANGLES.index(_HIT)]
_FINISH = (_COUNT - 1) * _STEP + _TIMES[-1]


def _lean(next_angle, pitch=_PITCH, projection=1.0):
    """Tilt of a touching predecessor in the follower's vertical section.

    On a bend, project the inner leading edge onto that section. Its forward
    travel scales by the cosine of the yaw change, its height is unchanged.
    This assumes the contact stays within the follower's width.
    """
    # First, the top leading edge rests against the next tile's back. Once
    # the faces are parallel, its lower trailing edge takes over the contact.
    # At either contact the two inner rectangles are two fillet radii apart.
    gap = pitch * cos(next_angle) - _THICKNESS
    if gap >= 0:
        if projection == 1.0:
            return next_angle + asin(gap / _ARM)
        x, z = projection * cos(next_angle), sin(next_angle)
        return atan2(z, x) + asin(gap / (_ARM * hypot(x, z)))
    x = pitch - _BASE * cos(next_angle)
    z = _BASE * sin(next_angle)
    angle = atan2(x, z) - asin(2 * _FILLET / hypot(x, z))
    if projection == 1.0:
        return angle
    return atan2(sin(angle), projection * cos(angle))


def _interpolate(x, xs, ys):
    i = bisect_right(xs, x)
    if i == len(xs):
        return ys[-1]
    u = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
    return ys[i - 1] * (1 - u) + ys[i] * u


def _dominoes(t):
    front = min(int(t / _STEP), _COUNT - 1)
    local = t - front * _STEP
    angles = [0.0] * _COUNT
    angles[front] = _interpolate(local, _TIMES, _ANGLES)
    for j in reversed(range(front)):
        angles[j] = _lean(angles[j + 1])
    return angles


# Four straight steps from screen right, then a tangent semicircle back
# towards the open part of the frame.
_BEND = 4
_STEM = _COUNT - 1 - _BEND
_RADIUS = 1.08
_STRIDE = 0.94
_TURN = pi / _BEND


def _hook_lane():
    # Bias the upright row slightly down and right to leave room for the
    # falling corners, which swing out beyond the bend to the left and top.
    cx = (_RADIUS + _WIDTH / 2 - _STEM * _STRIDE - (_THICKNESS - _FILLET)) / 2 + 0.15
    cy = -0.15
    for i in range(_STEM):
        yield cx + (_STEM - i) * _STRIDE, cy - _RADIUS, pi
    for i in range(_BEND + 1):
        yaw = pi - i * _TURN
        yield cx - _RADIUS * sin(yaw), cy + _RADIUS * cos(yaw), yaw


def _hook_cascade(duration):
    # Pivots lie on the circle. The inside edge of the rounded core traces
    # a smaller radius, so it reaches the next tile before the centre does.
    pitch = (_RADIUS - (_WIDTH / 2 - _FILLET)) * sin(_TURN)
    links = [(_STRIDE, 1.0)] * _STEM + [(pitch, cos(_TURN))] * _BEND
    starts = [0.0]
    for link in links:
        hit = _lean(0.0, *link)
        starts.append(starts[-1] + _interpolate(hit, _ANGLES, _TIMES))
    finish = starts[-1] + _TIMES[-1]
    rate = min(1.0, finish / duration)

    def pose(time):
        front = bisect_right(starts, time) - 1
        angles = [0.0] * _COUNT
        angles[front] = _interpolate(time - starts[front], _TIMES, _ANGLES)
        for j in reversed(range(front)):
            angles[j] = _lean(angles[j + 1], *links[j])
        return angles

    # Each link can switch from tip-to-face to edge-to-edge contact, even
    # behind the wave front. Key these kinks in the monotone tilt curves.
    events = [t / rate for t in starts]
    # Limit the gap introduced by linear interpolation between curved poses.
    events.extend((f + 0.5) / _FPS for f in range(round(duration * _FPS)))
    final = pose(finish)
    for i, (pitch, _) in enumerate(links, 1):
        switch = acos(_THICKNESS / pitch)
        if final[i] < switch:
            continue
        lo, hi = starts[i], finish
        for _ in range(28):
            mid = (lo + hi) / 2
            if pose(mid)[i] < switch:
                lo = mid
            else:
                hi = mid
        events.append(hi / rate)
    for frame, t in _samples(duration, events):
        yield frame, pose(rate * t)


def _samples(duration, events=()):
    """Include exact contacts between frame centres for motion blur and scrubbing."""
    samples = {1 + f: f / _FPS for f in range(round(duration * _FPS) + 1)}
    # A contact on a frame boundary can differ by one floating-point ulp.
    samples.update((round(1 + t * _FPS, 6), t) for t in events if 0 < t < duration)
    return sorted(samples.items())


def _animate(obj, channel, axis, keys):
    for frame, value in keys:
        getattr(obj, channel)[axis] = value
        obj.keyframe_insert(data_path=channel, index=axis, frame=frame)
    # Bezier handles would round off the abrupt reversals at impact.
    for curve in obj.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"


def _material(name, color, roughness, metal=0.0, coat=0.0, grain=0.0, *, stretch=None, sheen=0):
    import bpy

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1.0)
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    inputs = nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = mat.diffuse_color
    inputs["Roughness"].default_value = roughness
    inputs["Metallic"].default_value = metal
    inputs["Coat Weight"].default_value = coat
    inputs["Coat Roughness"].default_value = 0.16
    if sheen:
        inputs["Sheen Weight"].default_value = sheen
    if grain:
        # Object coordinates keep the finish attached to the moving parts.
        coord = nodes.new("ShaderNodeTexCoord")
        coord.location = (-1050, 0)
        noise = nodes.new("ShaderNodeTexNoise")
        noise.location = (-840, 0)
        noise.inputs["Scale"].default_value = grain
        noise.inputs["Detail"].default_value = 2.0
        vector = coord.outputs["Object"]
        if stretch:
            coord.location = (-1250, 0)
            scale = nodes.new("ShaderNodeVectorMath")
            scale.location = (-1050, 0)
            scale.operation = "MULTIPLY"
            scale.inputs[1].default_value = stretch
            link(vector, scale.inputs[0])
            vector = scale.outputs[0]
        link(vector, noise.inputs["Vector"])
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (-535, 130)
        for stop, factor in zip(ramp.color_ramp.elements, (0.68, 1.26)):
            stop.color = (*(v * factor for v in color), 1)
        link(noise.outputs["Fac"], ramp.inputs[0])
        link(ramp.outputs["Color"], inputs["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.location = (-460, -150)
        bump.inputs["Strength"].default_value = 0.13
        bump.inputs["Distance"].default_value = 0.018 / grain
        link(noise.outputs["Fac"], bump.inputs["Height"])
        link(bump.outputs["Normal"], inputs["Normal"])
    return mat


def _surface(name):
    if name == "green_felt":
        return _material("Green felt", (0.009, 0.093, 0.038), 0.94, grain=156, sheen=0.25)
    if name in ("pale_wood", "dark_wood"):
        color = (0.61, 0.45, 0.27) if name == "pale_wood" else (0.14, 0.052, 0.02)
        return _material(name.replace("_", " ").title(), color, 0.45, grain=5, stretch=(1, 16, 6))
    color, roughness, grain = {
        "charcoal": ((0.036, 0.039, 0.044), 0.72, 26),
        "pale": ((0.71, 0.69, 0.62), 0.68, 32),
        "dark": ((0.015, 0.019, 0.025), 0.64, 32),
        "stone": ((0.28, 0.26, 0.24), 0.76, 8),
    }[name]
    return _material(name.title(), color, roughness, grain=grain)


def _pigment(name):
    if __package__:
        from .pigment import rgb
    else:
        from pigment import rgb
    return rgb(name)


def _enamel(color):
    return _material("Kiln enamel", color, 0.245, 0.14, 0.42, 84)


class _Finishes:
    def __init__(self, hue, name=None, surface=None, bare_ground=False):
        pigments = {
            "default": (0.67, 0.058, 0.016),
            "amber": (0.80, 0.30, 0.024),
            "blue": (0.023, 0.125, 0.55),
            "green": (0.015, 0.30, 0.112),
            "red": (0.56, 0.016, 0.024),
            "white": (0.86, 0.85, 0.78),
            "black": (0.009, 0.012, 0.018),
        }
        color = _pigment(name) if name else pigments[hue]
        self.surface = surface
        self.bare_ground = bare_ground
        if bare_ground:
            self.paint = _material("Rubber", color, 0.58, grain=112)
            return
        self.paint = _enamel(color)
        self.brass = _material("Spun brass", (0.84, 0.48, 0.15), 0.235, 0.90, 0.12, 155)
        self.cream = _material("Warm porcelain", (0.76, 0.65, 0.48), 0.26, 0.02, 0.24)
        self.ink = _material("Midnight lacquer", (0.011, 0.029, 0.046), 0.28, 0.21, 0.32)
        self.teal = _material("Peacock lacquer", (0.014, 0.16, 0.17), 0.29, 0.30, 0.25, 62)
        self.trim = self.ink if hue in ("white", "amber") else self.cream
        if name:
            self.trim = self.contrast(color)
        self.alternate = self.teal if hue == "default" and not name else self.paint

    def contrast(self, color):
        r, g, b = color
        return self.ink if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.30 else self.cream


def _object(name, data, position, parent=None):
    import bpy

    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    obj.location = position
    if data is None:
        obj.empty_display_size = 0.08
    return obj


def _mesh(name, vertices, faces, mat, position=(0, 0, 0), bevel=0, parent=None):
    import bpy

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    mesh.materials.append(mat)
    obj = _object(name, mesh, position, parent)
    if bevel:
        edge = obj.modifiers.new("Edge radius", "BEVEL")
        edge.width = bevel
        edge.segments = 4
        edge.harden_normals = True
    return obj


def _block(name, center, size, mat, bevel, parent=None, offset=(0, 0, 0)):
    w, d, h = (v / 2 for v in size)
    x, y, z = offset
    verts = [
        (x + u, y + v, z + t) for t in (-h, h) for u, v in ((-w, -d), (w, -d), (w, d), (-w, d))
    ]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7)]
    for i in range(4):
        j = (i + 1) % 4
        faces.append((i, j, j + 4, i + 4))
    return _mesh(name, verts, faces, mat, center, bevel, parent)


def _disc(name, center, radius, height, mat, bevel, parent=None):
    n = 96 if radius > 0.2 else 40
    verts = [
        (radius * cos(i * tau / n), radius * sin(i * tau / n), z)
        for z in (-height / 2, height / 2)
        for i in range(n)
    ]
    faces = [tuple(reversed(range(n))), tuple(range(n, n * 2))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    obj = _mesh(name, verts, faces, mat, center, bevel, parent)
    for face in obj.data.polygons[2:]:
        face.use_smooth = True
    return obj


def _tube(name, points, radius, mat, parent=None):
    import bpy

    path = bpy.data.curves.new(name, "CURVE")
    path.dimensions = "3D"
    path.bevel_depth = radius
    path.bevel_resolution = 3
    path.use_fill_caps = True
    path.materials.append(mat)
    line = path.splines.new("POLY")
    line.points.add(len(points) - 1)
    for point, xyz in zip(line.points, points):
        point.co = (*xyz, 1)
    return _object(name, path, (0, 0, 0), parent)


def _ball(name, center, radius, body, stripe=None, brass=None, parent=None):
    import bpy

    bpy.ops.mesh.primitive_uv_sphere_add(segments=80, ring_count=64, radius=radius)
    obj = bpy.context.object
    obj.name = "Hero." + name
    obj.parent = parent
    obj.location = center
    mesh = obj.data
    mesh.materials.append(body)
    if stripe is not None:
        mesh.materials.append(stripe)
        mesh.materials.append(brass)
    # Flush racing stripes and pole medallions. No raised geometry to skate
    # over the track or change the radius at contact.
    for poly in mesh.polygons:
        poly.use_smooth = True
        if stripe is None:
            continue
        z = abs(poly.center.z) / radius
        if z < 0.10 or z > 0.985:
            poly.material_index = 1
        elif 0.147 < z < 0.20 or 0.96 < z < 0.98:
            poly.material_index = 2
    return obj


def _ground(surface=None):
    # A flat floor rolling into a wide, shallow cove behind the set.
    profile = [(-30, 0)] + [(5 + i / 2, 0.004 * i**2) for i in range(51)]
    vertices = [(x, y, z) for y, z in profile for x in (-60, 60)]
    faces = [(i, i + 1, i + 3, i + 2) for i in range(0, len(vertices) - 2, 2)]
    if surface is None:
        surface = _material("Petrol blue plaster", (0.082, 0.144, 0.175), 0.54, grain=9)
    obj = _mesh("Ground", vertices, faces, surface)
    for face in obj.data.polygons:
        face.use_smooth = True


def _plinth(m, x, length, depth, top):
    _block("Recessed foot", (x, 0, 0.022), (length - 0.12, depth - 0.12, 0.044), m.ink, 0.014)
    _block("Gilt reveal", (x, 0, 0.054), (length - 0.04, depth - 0.04, 0.02), m.brass, 0.006)
    name = "Deck" if m.surface else "Lacquer deck"
    _block(name, (x, 0, top / 2 + 0.032), (length, depth, top - 0.064), m.surface or m.ink, 0.02)


def ball_count(brief, mode):
    """Compatibility helper for callers with a brief rather than a plan."""
    if __package__:
        from .language import ball_count
    else:
        from language import ball_count
    return ball_count(brief, mode)


def _strike_pad(m, x, y, pad, outer):
    _disc("Shadow foot", (x, y, 0.023), outer - 0.035, 0.046, m.ink, 0.012)
    _disc("Drum", (x, y, pad / 2 - 0.01), outer, pad - 0.10, m.teal, 0.024)
    _disc("Bezel", (x, y, pad - 0.049), outer - 0.012, 0.022, m.brass, 0.007)
    _disc("Strike pad", (x, y, pad - 0.019), outer - 0.035, 0.038, m.surface or m.ink, 0.012)
    for radius in (outer - 0.09, outer - 0.12):
        ring = [
            (x + radius * cos(j * tau / 96), y + radius * sin(j * tau / 96), pad) for j in range(97)
        ]
        _tube("Concentric inlay", ring, 0.005, m.brass)


def _bounce(m, rng, duration, count, *, settle=False):
    for i, (x, y, pad, r, height, lead) in enumerate(_DROPS):
        if count == 1 and i != 1 or count == 2 and i == 1:
            continue
        name = f"Rebound {i + 1}"
        if m.bare_ground:
            pad = 0.0
            ball = _ball(name, (x, y, 0), r, m.paint)
        else:
            _strike_pad(m, x, y, pad, r + 0.19)
            body = m.paint if i == 1 else m.alternate
            ball = _ball(name, (x, y, 0), r, body, m.trim, m.brass)
        if settle:
            # Release without spin from the apex. Constant restitution until
            # the next rise would be under 1 mm, then sustained support.
            flights = list(_flights(height, 0.0, restitution=0.76))
            events = [t for a, b in flights for t in ((a + b) / 2, b)]
        else:
            flights = list(_flights(height, lead))
            events = [end for _, end in flights]
        samples = _samples(duration, events)
        _animate(ball, "location", 2, ((f, pad + r + _clearance(flights, t)) for f, t in samples))
        if settle:
            continue
        # Spin about the contact normal, so the support supplies no lateral impulse.
        # Keep the unstriped sphere's pole on the vertical axis so a vertex
        # reaches the floor even on the discretized mesh.
        ball.rotation_euler.x = 0.0 if m.bare_ground else (0.86, -0.62, 1.12)[i]
        phase = rng.uniform(-pi, pi)
        spin = (2.5, -1.85, 2.2)[i]
        _animate(
            ball, "rotation_euler", 2, [(1, phase), (1 + duration * _FPS, phase + spin * duration)]
        )


def _pendulum(m, rng, duration):
    _plinth(m, 0, 4.46, 1.20, 0.18)
    nickel = _material("Satin nickel", (0.57, 0.64, 0.68), 0.19, 0.88, 0.14)
    # Two continuous bent rails with turned ferrules at their feet.
    for y in (-0.40, 0.40):
        rail = [(-2.04, y, 0.18)]
        for side in (-1, 1):
            x = 2.04 * side
            _disc("Socket", (x, y, 0.212), 0.106, 0.064, m.brass, 0.014)
            _disc("Ferrule", (x, y, 0.33), 0.074, 0.172, m.teal, 0.008)
            _disc("Cuff", (x, y, 0.43), 0.078, 0.028, m.brass, 0.006)
            for j in range(17):
                angle = (j if side == 1 else 16 - j) * pi / 32
                rail.append(
                    (side * (1.84 + 0.20 * sin(angle)), y, _PIVOT - 0.20 + 0.20 * cos(angle))
                )
        rail.append((2.04, y, 0.18))
        _tube("Bent rail", rail, 0.055, m.brass)

    swings = list(_transfers(duration))
    poses = [(f, _cradle(swings, t)) for f, t in _samples(duration, (s[1] for s in swings))]
    tilt = rng.uniform(0.10, 0.24)
    for i in range(5):
        x = (i - 2) * 2 * _BOB
        pivot = _object("Suspension", None, (x, 0, _PIVOT))
        for y in (-0.40, 0.40):
            collar = _disc("Bearing", (x, y, _PIVOT), 0.073, 0.091, m.ink, 0.01)
            collar.rotation_euler.y = pi / 2
            pin = _disc("Pin", (x, y, _PIVOT), 0.031, 0.156, nickel, 0.005)
            pin.rotation_euler.x = pi / 2
            _tube("Tension wire", [(0, y, 0), (0, 0, -_STRING + _BOB)], 0.006, nickel, pivot)
        _disc("Crown", (0, 0, -_STRING + _BOB), 0.058, 0.062, m.brass, 0.015, pivot)
        body = m.paint if i in (0, 4) else m.alternate
        bob = _ball(f"Bob {i + 1}", (0, 0, -_STRING), _BOB, body, nickel, m.brass, pivot)
        bob.rotation_euler.x = tilt
        if i in (0, 4):
            _animate(pivot, "rotation_euler", 1, ((f, ends[i // 4]) for f, ends in poses))


def _track(m, lane):
    """Extrude a circular race with a brass reveal just under the running surface."""
    y, low, radius, *_ = lane
    front, back = y - 0.535, y + 0.535
    half_angle = asin(2.08 / radius)
    verts, faces, rim = [], [], []
    for i in range(161):
        angle = (i / 80 - 1) * half_angle
        x, z = radius * sin(angle), low + radius * (1 - cos(angle))
        rim.append((x, z))
        verts.extend(
            [
                (x, front, 0.11),
                (x, back, 0.11),
                (x, back, z - 0.075),
                (x, back, z - 0.052),
                (x, back, z),
                (x, front, z),
                (x, front, z - 0.052),
                (x, front, z - 0.075),
            ]
        )
        if i:
            for j in range(8):
                a, b = 8 * (i - 1) + j, 8 * (i - 1) + (j + 1) % 8
                faces.append((a, b, b + 8, a + 8))
    faces.extend([tuple(reversed(range(8))), tuple(range(len(verts) - 8, len(verts)))])
    race = _mesh("Circular race", verts, faces, m.teal, bevel=0.009)
    race.data.materials.append(m.brass)
    race.data.materials.append(m.surface or m.cream)
    for i, poly in enumerate(race.data.polygons[:-2]):
        if i % 8 in (2, 6):
            poly.material_index = 1
        if i % 8 == 4:
            poly.material_index = 2
            poly.use_smooth = True
    for edge in (front + 0.065, back - 0.065):
        _tube("Edge piping", [(x, edge, z) for x, z in rim], 0.012, m.brass)


def _rolling(m, rng, duration, count):
    _plinth(m, 0, 4.26, 2.26, 0.11)
    for i, lane in enumerate(_LANES[:count]):
        _track(m, lane)
        y, low, track, r, *_ = lane
        # Nest spin under the track axis. Interpolation between keys therefore
        # follows the same circular arc as the machined surface.
        pivot = _object("Race centre", None, (0, y, low + track))
        body = m.paint if i == 0 else m.alternate
        ball = _ball(f"Roller {i + 1}", (0, 0, r - track), r, body, m.trim, m.brass, pivot)
        ball.rotation_euler.x = 0.40 if i == 0 else -0.58
        phase = rng.uniform(-pi, pi)
        poses = [(f, *_roll(lane, t)) for f, t in _samples(duration)]
        _animate(pivot, "rotation_euler", 1, ((f, -a) for f, a, _ in poses))
        _animate(ball, "rotation_euler", 1, ((f, phase + spin + a) for f, a, spin in poses))


def _dots(count):
    if count % 2:
        yield 0, 0
    if count >= 2:
        yield -1, -1
        yield 1, 1
    if count >= 4:
        yield -1, 1
        yield 1, -1
    if count == 6:
        yield -1, 0
        yield 1, 0


def _inlay(tile, numbers, fill, brass):
    # Batch all the pips of one tile into one nearly flush two-tone mesh.
    verts, faces = [], []
    x = -_THICKNESS + _FILLET - 0.0004
    for number, half in zip(numbers, (0.25, 0.75)):
        for col, row in _dots(number):
            y, z = col * 0.17, _HEIGHT * half - _FILLET + row * 0.155
            base = len(verts)
            for r in (0.047, 0.058):
                for j in range(28):
                    a = tau * j / 28
                    verts.append((x, y + r * cos(a), z - r * sin(a)))
            faces.append(tuple(range(base, base + 28)))
            for j in range(28):
                a, b = base + j, base + (j + 1) % 28
                faces.append((a, a + 28, b + 28, b))
    pips = _mesh("Ringed pips", verts, faces, fill, parent=tile)
    pips.data.materials.append(brass)
    for i, face in enumerate(pips.data.polygons):
        face.material_index = int(i % 29 != 0)
    _block("Divider", (x, 0, _ARM / 2), (0.002, 0.59, 0.022), brass, 0.0008, tile)


def _domino_x(i):
    return (i - (_COUNT - 1) / 2) * _PITCH - 0.36


def _cascade(duration):
    # Begin during the first tilt. Stretch the fall to the last frame of long
    # takes. Short takes show a real-time excerpt.
    start = 0.78 * _STEP
    rate = min(1.0, (_FINISH - start) / duration)
    events = [(i * _STEP - start) / rate for i in range(1, _COUNT)]
    # Key the contact change as the faces become parallel. Otherwise the
    # linear chord between frames briefly opens a gap between the last tiles.
    parallel = (_COUNT - 1) * _STEP + _TIMES[_ANGLES.index(_PARALLEL)]
    events.append((parallel - start) / rate)
    for frame, t in _samples(duration, events):
        yield frame, _dominoes(start + rate * t)


def _domino(m, rng, duration, *, hook=False, terminal=None):
    if m.surface or hook:
        # A broad playing surface catches the moving shadows. Replace the
        # entire stand so the top stays at the analytic contact plane.
        _block("Deck", (0.14, 0, _DECK / 2), (14.0, 9.0, _DECK), m.surface or m.ink, 0.02)
    else:
        _plinth(m, 0.14, 6.22, 1.25, _DECK)
        for y in (-0.51, 0.51):
            _block("Lane inlay", (0.14, y, _DECK), (6.00, 0.014, 0.003), m.brass, 0.001)
    pairs = [(a, b) for a in range(1, 7) for b in range(a, 7)]
    lane = list(_hook_lane()) if hook else [(_domino_x(i), 0, 0) for i in range(_COUNT)]
    poses = list(_hook_cascade(duration) if hook else _cascade(duration))
    for i, numbers in enumerate(rng.sample(pairs, _COUNT)):
        x, y, yaw = lane[i]
        if not (m.surface or hook):
            _block("Index mark", (x, -0.46, _DECK), (0.018, 0.08, 0.003), m.brass, 0.001)
        body = m.paint if i % 3 == 0 else m.alternate
        trim = m.trim
        if terminal and i == _COUNT - 1:
            color = _pigment(terminal)
            body, trim = _enamel(color), m.contrast(color)
        tile = _block(
            f"Hero.Domino {i + 1}",
            (x, y, _DECK + _FILLET),
            (_THICKNESS, _WIDTH, _HEIGHT),
            body,
            _FILLET,
            offset=(-_BASE / 2, 0, _ARM / 2),
        )
        if hook:
            # XYZ Euler applies the local Y tilt before the fixed world yaw.
            tile.rotation_euler.z = yaw
        _inlay(tile, numbers, trim, m.brass)
        _animate(tile, "rotation_euler", 1, ((f, angles[i]) for f, angles in poses))


def build(scene, plan):
    """Build the validated kinetic subject in the active scene and return its view."""
    mode = plan["subjects"][0]
    builders = {"bounce": _bounce, "pendulum": _pendulum, "roll": _rolling, "domino": _domino}
    art = plan.get("art", {})
    effects = plan.get("effects", {})
    surface = _surface(art["surface"]) if "surface" in art else None
    _ground(surface)
    finishes = _Finishes(
        plan["hue"],
        art.get("palette", {}).get(mode),
        surface,
        bare_ground=mode == "bounce" and art.get("bare_ground", False),
    )
    args = [finishes, Random(plan["seed"]), (scene.frame_end - 1) / _FPS]
    if mode in {"bounce", "roll"}:
        args.append(plan["count"])
    hook = mode == "domino" and effects.get("hook", False)
    options = {}
    if mode == "domino":
        options = {"hook": hook, "terminal": effects.get("terminal")}
    elif mode == "bounce":
        options = {"settle": effects.get("settle", False)}
    builders[mode](*args, **options)
    return _view(mode, art.get("eye"), hook=hook, overhead=effects.get("overhead", False))
