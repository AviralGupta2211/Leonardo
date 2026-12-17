"""Host checks on the meshes and keys supplied to the Studio worker."""

import unittest
from itertools import combinations, pairwise
from math import cos, hypot, pi, sin
from types import SimpleNamespace
from unittest.mock import patch

from leonardo.studio import kinetic
from leonardo.studio.contacts import audit
from leonardo.studio.pigment import rgb


def _build(mode="domino", *, art=None, effects=None, count=1, frames=96):
    objects = []

    def mesh(name, vertices, faces, mat, position=(0, 0, 0), bevel=0, parent=None):
        obj = SimpleNamespace(
            name=name,
            location=position,
            vertices=vertices,
            bevel=bevel,
            data=SimpleNamespace(materials=[mat], polygons=[SimpleNamespace() for _ in faces]),
            rotation_euler=SimpleNamespace(x=0, y=0, z=0),
            keys={},
            parent=parent,
        )
        objects.append(obj)
        return obj

    def ball(name, center, radius, body, *args):
        obj = mesh("Hero." + name, [], [], body, center)
        obj.radius = radius
        return obj

    def animate(obj, channel, axis, keys):
        obj.keys[channel, axis] = dict(keys)

    def material(name, color, *args, **kwargs):
        return SimpleNamespace(name=name, color=color)

    plan = {"subjects": [mode], "hue": "default", "seed": 51, "art": art or {}}
    if mode == "bounce":
        plan["count"] = count
    if effects is not None:
        plan["effects"] = effects
    with patch.multiple(
        kinetic, _mesh=mesh, _ball=ball, _material=material, _animate=animate, _tube=lambda *a: None
    ):
        view = kinetic.build(SimpleNamespace(frame_end=frames), plan)
    heroes = [obj for obj in objects if obj.name.startswith("Hero.")]
    return view, heroes, {obj.name: obj for obj in objects}


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return y * w - z * v, z * u - x * w, x * v - y * u


class _Box:
    """Apply the captured Euler transform to the core of an ideal rounded box."""

    def __init__(self, tile, tilt):
        yaw = tile.rotation_euler.z
        self.axes = (
            (cos(yaw) * cos(tilt), sin(yaw) * cos(tilt), -sin(tilt)),
            (-sin(yaw), cos(yaw), 0),
            (cos(yaw) * sin(tilt), sin(yaw) * sin(tilt), cos(tilt)),
        )
        self.r = tile.bevel
        dims = list(zip(*tile.vertices))
        self.half = [(max(d) - min(d)) / 2 - self.r for d in dims]
        mid = [(max(d) + min(d)) / 2 for d in dims]
        self.center = [p + _dot(row, mid) for p, row in zip(tile.location, zip(*self.axes))]

    def extent(self, axis):
        return self.r + sum(h * abs(_dot(axis, a)) for a, h in zip(self.axes, self.half))

    def gap_bound(self, other):
        # A separating plane is a lower bound on clearance. Include edge
        # cross products because the contacts need not be face-on.
        delta = [b - a for a, b in zip(self.center, other.center)]
        axes = self.axes + other.axes
        axes += tuple(_cross(a, b) for a in self.axes for b in other.axes)
        return max(
            abs(_dot(delta, n)) - self.extent(n) - other.extent(n)
            for axis in axes
            if (length := hypot(*axis)) > 1e-9
            for n in [tuple(x / length for x in axis)]
        )

    def contact_bound(self, other):
        # Independent upper bound. Find a point on the inside leading edge
        # close to the other box by minimizing distance in its local frame.
        x, y, z = self.half
        delta = [
            p - q + _dot(row, (x, -y, 0))
            for p, q, row in zip(self.center, other.center, zip(*self.axes))
        ]
        origin = [_dot(delta, a) for a in other.axes]
        slope = [_dot(self.axes[2], a) for a in other.axes]
        lo, hi = -z, z
        for _ in range(24):
            t = (lo + hi) / 2
            point = [a + t * b for a, b in zip(origin, slope)]
            error = [p - max(-h, min(p, h)) for p, h in zip(point, other.half)]
            if _dot(error, slope) > 0:
                hi = t
            else:
                lo = t
        return hypot(*error) - self.r - other.r


class StudioCurve(unittest.TestCase):
    def test_hook_contacts_support_and_framing(self):
        (target, eye, lens), tiles, scene = _build(
            art={"surface": "green_felt", "palette": {"domino": "cream"}},
            effects={"hook": True, "overhead": True, "terminal": "navy"},
        )
        self.assertEqual([o.name for o in tiles], [f"Hero.Domino {i}" for i in range(1, 10)])
        self.assertEqual(
            [o.data.materials[0].color for o in tiles], [rgb("cream")] * 8 + [rgb("navy")]
        )
        self.assertEqual(eye[0], target[0])
        self.assertTrue(0 < target[1] - eye[1] < 0.0002 * (eye[2] - target[2]))
        self.assertEqual(lens, 58)
        x, y, _ = tiles[0].location
        self.assertGreater(x, target[0] + 2)
        self.assertLess(y, target[1] - 0.8)
        self.assertGreater(tiles[-1].location[1], target[1] + 0.8)
        self.assertLess(min(o.location[0] for o in tiles), tiles[-1].location[0] - 0.8)
        self.assertAlmostEqual(tiles[0].rotation_euler.z - tiles[-1].rotation_euler.z, pi)
        deck = scene["Deck"]
        self.assertIs(deck.data.materials[0], scene["Ground"].data.materials[0])
        sizes = [max(d) for d in zip(*deck.vertices)]
        self.assertAlmostEqual(deck.location[2] - sizes[2], 0)
        top = deck.location[2] + sizes[2]
        tracks = [tile.keys["rotation_euler", 1] for tile in tiles]
        starts = [next(f for f in range(1, 97) if track[f] > 1e-7) for track in tracks]
        self.assertEqual(starts[0], 2)
        self.assertTrue(all(a < b for a, b in pairwise(starts)))
        self.assertLess(tracks[-1][95], pi / 2)
        self.assertAlmostEqual(tracks[-1][96], pi / 2)
        self.assertTrue(all(track.keys() == tracks[0].keys() for track in tracks))
        poses = [[track[f] for track in tracks] for f in tracks[0]]
        for a, b in pairwise(poses):
            self.assertTrue(all(x <= y + 1e-9 for x, y in zip(a, b)))
        # At the last upright key there must already be contact. The previous
        # key must still show separation, even across the change in yaw.
        for i in range(1, len(tiles)):
            start = next(j for j, angles in enumerate(poses) if angles[i] > 1e-8)
            follower = _Box(tiles[i], 0)
            before = _Box(tiles[i - 1], poses[start - 2][i - 1])
            strike = _Box(tiles[i - 1], poses[start - 1][i - 1])
            self.assertGreater(before.gap_bound(follower), 0)
            self.assertLess(strike.contact_bound(follower), 1e-6)
        # Include every subframe key and midpoint of each linear segment.
        samples = poses + [[(x + y) / 2 for x, y in zip(a, b)] for a, b in pairwise(poses)]
        for angles in samples:
            boxes = [_Box(o, a) for o, a in zip(tiles, angles)]
            for box in boxes:
                height = box.extent((0, 0, 1))
                self.assertAlmostEqual(box.center[2] - height, top)
                depth = eye[2] - box.center[2] - height
                for i, axis in enumerate(((1, 0, 0), (0, 1, 0))):
                    reach = box.extent(axis)
                    self.assertLess(
                        abs(box.center[i] - deck.location[i]) + reach, sizes[i] - deck.bevel
                    )
                    # Reserve more than the tiny tracking offset at the border.
                    span = (36, 36 * 9 / 16)[i] * depth / lens
                    self.assertLess(abs(box.center[i] - target[i]) + reach, 0.47 * span)
            for i, j in combinations(range(9), 2):
                gap = boxes[i].gap_bound(boxes[j])
                if j != i + 1:
                    self.assertGreater(gap, 0.01)
                else:
                    self.assertGreater(gap, -0.0005)
                    if angles[j] > 1e-8:
                        self.assertLess(boxes[i].contact_bound(boxes[j]), 0.0005)

    def test_options_are_independent(self):
        view, legacy, _ = _build()
        same, off, _ = _build(effects={"hook": False, "overhead": False})
        self.assertEqual(view, same)
        _, colored, _ = _build(effects={"terminal": "teal"})
        for old, default, edited in zip(legacy, off, colored):
            self.assertEqual(old.keys, default.keys)
            self.assertEqual(old.keys, edited.keys)
            self.assertEqual(old.location, edited.location)
        self.assertEqual(colored[-1].data.materials[0].color, rgb("teal"))
        self.assertEqual(
            [o.data.materials for o in legacy[:-1]], [o.data.materials for o in colored[:-1]]
        )
        _, curve, objects = _build(effects={"hook": True})
        self.assertIn("Deck", objects)
        self.assertNotIn("Lane inlay", objects)
        self.assertEqual(len(curve), 9)
        _, short, _ = _build(effects={"hook": True}, frames=12)
        self.assertEqual(short[-1].keys["rotation_euler", 1][12], 0)

    def test_settle_is_opt_in_and_keeps_the_pad(self):
        view, (legacy,), _ = _build("bounce")
        same, (off,), _ = _build("bounce", effects={"settle": False})
        self.assertEqual(view, same)
        self.assertEqual(legacy.keys, off.keys)
        self.assertIn(("rotation_euler", 2), off.keys)
        _, (ball,), objects = _build("bounce", effects={"settle": True})
        pad = objects["Strike pad"]
        top = pad.location[2] + max(z for _, _, z in pad.vertices)
        self.assertAlmostEqual(ball.keys["location", 2][96] - ball.radius, top)

    def test_settled_rebounds(self):
        for count, hold in [(1, 87), (2, 80), (3, 87)]:
            _, balls, objects = _build(
                "bounce",
                art={"bare_ground": True, "surface": "pale_wood", "eye": "low"},
                effects={"settle": True},
                count=count,
            )
            self.assertEqual(len(balls), count)
            self.assertNotIn("Strike pad", objects)
            rows = [{"frame": f, "heroes": {}} for f in range(1, 97)]
            last = []
            for ball in balls:
                self.assertEqual(list(ball.keys), [("location", 2)])
                heights = ball.keys["location", 2]
                x, y, _ = ball.location
                r = ball.radius
                self.assertGreater(heights[1], heights[2])
                self.assertEqual(min(heights.values()), r)
                last.append(max(f for f in range(1, 97) if heights[f] > r))
                self.assertTrue(all(heights[f] == r for f in range(hold, 97)))
                # Check each sampled arc against gravity and its own two
                # measured zeroes, including hops shorter than one frame.
                hits = [f for f, h in heights.items() if h == r]
                peaks = []
                for a, b in pairwise(hits):
                    arc = [(f, h - r) for f, h in heights.items() if a < f < b]
                    if not arc:
                        break
                    for f, h in arc:
                        self.assertAlmostEqual(h, 9.81 * (f - a) * (b - f) / (2 * 24**2), places=6)
                    peaks.append(max(h for _, h in arc))
                self.assertGreater(len(peaks), 5)
                self.assertGreater(heights[1] - r, peaks[0])
                self.assertTrue(all(a > b > 0 for a, b in pairwise(peaks)))
                for row in rows:
                    z = heights[row["frame"]]
                    row["heroes"][ball.name] = {
                        "world_bounds": [x - r, y - r, z - r, x + r, y + r, z + r]
                    }
            self.assertEqual(max(last) + 1, hold)
            report = audit({"subjects": ["bounce"]}, {"fps": 24, "frames": rows})
            self.assertEqual(report["status"], "pass", report["counterexamples"])
