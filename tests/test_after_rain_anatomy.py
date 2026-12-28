"""Check the butterfly in millimetres, without importing Blender or loading a scene."""

from collections import Counter
from itertools import pairwise
from math import cos, dist, radians, sin
from types import SimpleNamespace

import pytest

from experiments.after_rain import anatomy as body


def _clearance(point):
    x, y, z = point
    return z + 11 - (0.007 * x**2 + 0.009 * x - 0.0018 * y**2)


def _rotate(point, pivot, angles):
    """Independently apply Blender's local XYZ rotation about a rest pivot."""
    x, y, z = (v - p for v, p in zip(point, pivot, strict=True))
    a, b, c = map(radians, angles)
    y, z = y * cos(a) - z * sin(a), y * sin(a) + z * cos(a)
    x, z = x * cos(b) + z * sin(b), z * cos(b) - x * sin(b)
    x, y = x * cos(c) - y * sin(c), x * sin(c) + y * cos(c)
    return x + pivot[0], y + pivot[1], z + pivot[2]


def test_build_binds_each_marker_to_its_own_tarsus(monkeypatch):
    # Record the assembly at the Blender boundary, retaining actual mesh coordinates.
    def attach(parent, name, offset, geo=None, palette=None, origin=(0, 0, 0)):
        return SimpleNamespace(parent=parent, offset=offset, geo=geo, origin=origin, name=name)

    monkeypatch.setattr(body, "_attach", attach)
    monkeypatch.setattr(body, "_materials", dict)
    monkeypatch.setattr(body, "_eyes", lambda head, palette: None)
    monkeypatch.setattr(body, "_animate", lambda obj, poses, **options: None)
    root = object()
    markers = body.build(root)
    assert set(markers) == {"Mid.L", "Mid.R", "Hind.L", "Hind.R"}
    for name, marker in markers.items():
        assert marker.geo is None
        foot = marker.parent
        assert foot.name.startswith(name)
        assert foot.parent.parent.parent is root
        local = [body._sub(v, foot.origin) for v in foot.geo.vertices]
        assert min(dist(v, marker.offset) for v in local) < 1e-9
        position = marker.offset
        while foot is not root:
            position = body._add(foot.offset, position)
            foot = foot.parent
        kind, side = name.split(".")
        assert position == pytest.approx(body._joints(kind, -1 if side == "L" else 1)[-1])


@pytest.mark.parametrize("side", [-1, 1])
@pytest.mark.parametrize(("kind", "x", "y"), [("Mid", 6.2, 6.0), ("Hind", 7.6, -9.2)])
def test_sole_and_claws_clear_the_perch(kind, side, x, y):
    *pivots, contact = body._joints(kind, side)
    parts = body._leg_shapes(kind, side)
    assert contact[:2] == (side * x, y)
    assert _clearance(contact) == pytest.approx(0, abs=1e-9)
    assert min(dist(v, contact) for v in parts[-1].vertices) < 1e-9
    assert min(_clearance(v) for part in parts for v in part.vertices) >= -1e-9
    keys = list(body._fold(kind, side))
    assert keys[:2] == [(-3, 0), (181, 0)]
    assert keys[-1][0] == 244
    assert all(amount > 0 for _, amount in keys[2:])

    # No help from the departing parent. Check the swept claws as well as the witness.
    for amount in (0.001, 0.05, 0.2, 0.45, 0.8, 1.0):
        turns = body._leg_pose(kind, side, amount)
        moved = parts[-1].vertices
        for pivot, turn in reversed(list(zip(pivots, turns, strict=True))):
            moved = [_rotate(point, pivot, turn) for point in moved]
        assert min(map(_clearance, moved)) > 0
    assert min(map(_clearance, moved)) > 3


def test_independent_antenna_gestures_and_breathing():
    left = [body._sway(-1, f)[0] for f in range(1, 49)]
    right = [body._sway(1, f)[0] for f in range(1, 49)]
    assert abs(left.index(max(left)) - right.index(max(right))) >= 4
    for values in (left, right):
        assert 1 < max(values) - min(values) < 10
        assert max(abs(a - b) for a, b in pairwise(values)) < 1.5
    base = [body._breath(0, f)[0] for f in body._FRAMES]
    tip = [body._breath(7, f)[0] for f in body._FRAMES]
    assert max(base) - min(base) > 0.5
    assert base != tip


def test_compound_lenses_share_a_closed_outward_shell():
    # The same construction at lower resolution makes a fast topology regression.
    eye, lenses = body._cornea(level=2)
    perimeter = Counter()
    valence = Counter()
    for a, b, center in eye.faces:
        assert a >= lenses and b >= lenses > center
        perimeter[(a, b)] += 1
        valence[center] += 1
        u, v, w = (eye.vertices[i] for i in (a, b, center))
        normal = body._cross(body._sub(v, u), body._sub(w, u))
        assert sum(n * c for n, c in zip(normal, w, strict=True)) > 0
    assert all(perimeter[(b, a)] == count == 1 for (a, b), count in perimeter.items())
    assert Counter(valence.values()) == {5: 12, 6: lenses - 12}
