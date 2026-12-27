"""Camera, light and arm paths for the gear reveal. Pure Python, no Blender.

Frames count from 1. Every function also accepts fractions of a frame.
"""

import itertools
from bisect import bisect_right
from math import acos, atan2, cos, hypot, pi, radians, sin


def spline(knots, values):
    """Natural cubic through the keys. Returns f(t, order) for value, speed or acceleration."""
    n = len(knots)
    h = [b - a for a, b in itertools.pairwise(knots)]
    if n < 2 or min(h) <= 0:
        raise ValueError("Keys need increasing frames")
    slope = [(b - a) / s for a, b, s in zip(values, values[1:], h)]
    # Tridiagonal solve for the second derivatives, zero at both ends.
    m, upper, rhs = [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(1, n - 1):
        pivot = 2 * (h[i - 1] + h[i]) - h[i - 1] * upper[i - 1]
        upper[i] = h[i] / pivot
        rhs[i] = (6 * (slope[i] - slope[i - 1]) - h[i - 1] * rhs[i - 1]) / pivot
    for i in range(n - 2, 0, -1):
        m[i] = rhs[i] - upper[i] * m[i + 1]

    def at(t, order=0):
        if t > knots[-1] and order < 2:
            speed = at(knots[-1], 1)
            return speed if order else values[-1] + speed * (t - knots[-1])
        i = min(max(bisect_right(knots, t) - 1, 0), n - 2)
        s, k = t - knots[i], h[i]
        a = m[i] / 2
        b = slope[i] - k * (2 * m[i] + m[i + 1]) / 6
        c = (m[i + 1] - m[i]) / (6 * k)
        if order == 1:
            return b + s * (2 * a + 3 * c * s)
        if order == 2:
            return 2 * a + 6 * c * s
        return values[i] + s * (b + s * (a + s * c))

    return at


def blend(t0, start, t1, end):
    """Quintic between two (value, speed, acceleration) states."""
    k = t1 - t0
    p0, v0, a0 = start[0], start[1] * k, start[2] * k * k
    p1, v1, a1 = end[0], end[1] * k, end[2] * k * k
    c3 = 10 * (p1 - p0) - 6 * v0 - 4 * v1 - 1.5 * a0 + 0.5 * a1
    c4 = -15 * (p1 - p0) + 8 * v0 + 7 * v1 + 1.5 * a0 - a1
    c5 = 6 * (p1 - p0) - 3 * (v0 + v1) - 0.5 * a0 + 0.5 * a1

    def at(t):
        u = (t - t0) / k
        return p0 + u * (v0 + u * (a0 / 2 + u * (c3 + u * (c4 + u * c5))))

    return at


class Path:
    """Named channels, numbers or lists, through keys that each carry a frame."""

    def __init__(self, keys):
        knots = [k["frame"] for k in keys]
        self.first = knots[0]
        self.shape = {n: isinstance(v, list) for n, v in keys[0].items() if n != "frame"}
        self.curves = {}
        for name, wide in self.shape.items():
            rows = [k[name] if wide else [k[name]] for k in keys]
            self.curves[name] = [spline(knots, list(column)) for column in zip(*rows)]

    def state(self, t):
        return {n: [[f(t, o) for o in range(3)] for f in fs] for n, fs in self.curves.items()}

    def at(self, t):
        out = {n: [f(t) for f in fs] for n, fs in self.curves.items()}
        return {n: v if self.shape[n] else v[0] for n, v in out.items()}


def ease(u):
    """From 0 to 1 without a jump in speed or acceleration."""
    u = min(max(u, 0.0), 1.0)
    return u**3 * (10 - 15 * u + 6 * u * u)


class Camera:
    """A steady wide drift, a push, then macro keys that never depend on the other two.

    Hold keeps the wide drifting for that many extra frames. The push gives them up.
    Pull takes the focus from the wheels toward one spot and back, see pulled().
    """

    def __init__(self, wide, macro, hold=0, pull=None):
        self.wide, self.macro, self.pull = Path(wide), Path(macro), pull
        self.leave, self.join = wide[-1]["frame"] + hold, macro[0]["frame"]
        if len(wide) != 2 or self.leave >= self.join:
            raise ValueError("The wide drift has two keys and ends before the macro")
        a, b = self.wide.state(self.leave), self.macro.state(self.join)
        self.push = {
            n: [blend(self.leave, p, self.join, q) for p, q in zip(a[n], b[n], strict=True)]
            for n in a
        }

    def pulled(self, now, t):
        """Share is how far the focus goes toward the spot, counted in one over distance.

        Eye and aim stay. The iris closes on the way, so the wheels stay clear, and settles
        at its own f-stop when the focus is back.
        """
        start, there, leave, back = self.pull["frames"]
        go, home = ease((t - start) / (there - start)), ease((t - leave) / (back - leave))
        if not go:
            return now
        closed, settled = self.pull["fstop"], self.pull["settle"]
        fstop = now["fstop"] + (closed - now["fstop"]) * go + (settled - closed) * home
        ahead = [a - e for a, e in zip(now["aim"], now["eye"])]
        long = hypot(*ahead)
        near, far = (
            sum((p - e) * a for p, e, a in zip(point, now["eye"], ahead)) / long
            for point in (now["focus"], self.pull["spot"])
        )
        share = self.pull["share"] * (go - home)
        step = 1 / ((1 - share) / near + share / far) - near
        focus = [p + step * a / long for p, a in zip(now["focus"], ahead)]
        return now | {"focus": focus, "fstop": fstop}

    def at(self, t):
        if t <= self.leave:
            return self.wide.at(t)
        if t >= self.join:
            now = self.macro.at(t)
            return self.pulled(now, t) if self.pull else now
        out = {n: [f(t) for f in fs] for n, fs in self.push.items()}
        return {n: v if self.wide.shape[n] else v[0] for n, v in out.items()}


def camera(shot):
    """The camera of a shot. A pull is timed from the contact and aims at the ball there."""
    cam, arm = shot["camera"], shot["arm"]
    pull = cam.get("pull")
    if pull:
        spot = (*tip(arm, contact_angle(arm)), arm["ball_height"])
        frames = [arm["contact_frame"] + f for f in pull["around_contact"]]
        pull = pull | {"spot": spot, "frames": frames}
    return Camera(cam["wide"], cam["macro"], cam.get("wide_hold", 0), pull)


def contact_angle(arm):
    """Arm angle where the ball first touches the stop, approaching with falling angle."""
    px, py = arm["pivot"]
    sx, sy = arm["stop"]
    dx, dy = sx - px, sy - py
    d, r, gap = hypot(dx, dy), arm["reach"], arm["stop_radius"] + arm["ball_radius"]
    return atan2(dy, dx) % (2 * pi) + acos((d * d + r * r - gap * gap) / (2 * d * r))


def arm_angle(shot, t):
    """Leave the stop, swing out, pass the lens at full speed, brake and knock on the contact frame.

    Pass says when the arm crosses the lens, at which angle and how fast, so the picture is
    covered at the same time and for as long wherever the contact goes.
    """
    arm = shot["arm"]
    hit, out = contact_angle(arm), radians(arm["out"])
    leave, turn, end = arm["leave_frame"], arm["turn_frame"], arm["contact_frame"]
    if t <= leave:
        return hit
    if t < turn:
        return hit + (out - hit) * ease((t - leave) / (turn - leave))
    if t < end:
        cross, there, speed = (arm["pass"][n] for n in ("frame", "angle", "speed"))
        there, speed = radians(there), -radians(speed)
        # From rest to full speed the arm covers half of what it would at full speed.
        start = cross + 2 * (out - there) / speed
        if not turn <= start < cross < end:
            raise ValueError("The arm cannot turn, pass the lens and knock in this order")
        if t < start:
            return out
        if t < cross:
            return blend(start, (out, 0, 0), cross, (there, speed, 0))(t)
        # Some speed is left at the end, so the ball arrives with a real knock.
        return blend(cross, (there, speed, 0), end, (hit, -radians(arm["knock"]), 0))(t)
    s = t - end
    hop, life = radians(arm["rebound"]), arm["rebound_frames"]
    return hit + (hop * sin(pi * s / life) if s < life else 0.0)


def room_level(shot, t):
    """The workshop light goes down while the inspection strip comes across."""
    room = shot["light"]["room"]
    a, b = room["fade"]
    return 1 + (room["dim"] - 1) * ease((t - a) / (b - a))


def tip(arm, angle):
    px, py = arm["pivot"]
    return px + arm["reach"] * cos(angle), py + arm["reach"] * sin(angle)


def wheel_angle(spec, turns, t):
    """The plan states one driver turn across 95 intervals. Turns scales all wheels."""
    return spec["phase"] + spec["omega"] * turns * (t - 1) / 95
