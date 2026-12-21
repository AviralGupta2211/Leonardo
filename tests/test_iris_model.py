"""Geometric checks for Aster. No Blender, device selection, files or renders."""

import json
from collections import Counter
from itertools import pairwise
from math import atan2, cos, hypot, inf, pi, sin, sqrt, tau

import pytest

from experiments import iris_model as iris


@pytest.fixture(params=["original", "edit"])
def recipe(request):
    return iris.plan(request.param)


def test_structural_revision():
    original, edit = iris.plan("original"), iris.plan("edit")
    assert json.loads(json.dumps(original, allow_nan=False)) == original
    assert edit == {**original, "shot": "edit", "blades": 12}
    assert original["blades"] == 9
    original["stops"].clear()
    assert iris.plan("original")["stops"] == edit["stops"]
    with pytest.raises(ValueError):
        iris.plan("variant")


def test_delivery_path(recipe):
    assert (recipe["frames"], recipe["fps"]) == (96, 24)
    poses = [iris.pose(recipe, f) for f in range(1, 97)]
    for p, q in pairwise(poses):
        assert p["eye"] != q["eye"] and p["key"] != q["key"]
        assert p["driver"] < q["driver"] and p["swing"] < q["swing"]
        assert 0 < p["watts"] < q["watts"]
        assert p["shift"] > q["shift"]
    assert poses[0]["shift"] > 0.17 and poses[-1]["shift"] < -0.17
    assert poses[-1]["driver"] - poses[0]["driver"] > 0.2


def _edges(points):
    return pairwise([*points, points[0]])


def _distance(point, polygon):
    px, py = point
    best = inf
    for (x, y), (u, v) in _edges(polygon):
        dx, dy = u - x, v - y
        t = ((px - x) * dx + (py - y) * dy) / (dx * dx + dy * dy)
        t = min(1, max(0, t))
        best = min(best, hypot(x + t * dx - px, y + t * dy - py))
    return best


def _inside(point, polygon):
    a, b = point
    return (
        sum(
            x + (b - y) * (u - x) / (v - y) > a
            for (x, y), (u, v) in _edges(polygon)
            if (y > b) != (v > b)
        )
        % 2
    )


def test_real_cam_slot_and_rivet_clearance(recipe):
    # Extract a cut directly from the two walls of the first slot. Compute
    # the world pin from the rigid transforms, independently of follower().
    ring = iris.cam(recipe)
    n = len(ring.verts) // recipe["blades"]
    slot = [p[:2] for p in ring.verts[3:n:16]] + [p[:2] for p in ring.verts[4:n:16]][::-1]
    r = recipe["pitch_radius"]
    assert _inside(recipe["follower"], iris.outline())
    for f in range(1, 97):
        p = iris.pose(recipe, f)
        arm = pi - p["swing"]
        x, y = recipe["follower"]
        u, v = r + x * cos(arm) - y * sin(arm), x * sin(arm) + y * cos(arm)
        phase = p["body"] - p["driver"]
        pin = u * cos(phase) - v * sin(phase), u * sin(phase) + v * cos(phase)
        assert _inside(pin, slot)
        assert _distance(pin, slot) > 0.019
        cx, cy = iris.polar(r, p["swing"])
        for offset in (-1, 1):
            x, y = iris.polar(r, p["swing"] + offset * tau / recipe["blades"])
            assert _distance((cx - x, cy - y), iris.outline()) > 0.071


def _angular_span(polygon, radius):
    angles = []
    for (x, y), (u, v) in _edges(polygon):
        dx, dy = u - x, v - y
        d = dx**2 + dy**2
        b = x * dx + y * dy
        disc = b * b - d * (x * x + y * y - radius * radius)
        if disc < 0:
            continue
        for sign in (-1, 1):
            t = (-b + sign * sqrt(disc)) / d
            if 0 <= t < 1:
                angles.append(atan2(y + t * dy, x + t * dx))
    assert len(angles) == 2
    return abs(angles[1] - angles[0])


def test_monotone_aperture_and_shingling(recipe):
    apertures = []
    path = iris.outline()
    for f in range(1, 97):
        c, s = iris.polar(recipe["pitch_radius"], iris.pose(recipe, f)["swing"])
        polygon = [(c - x, s - y) for x, y in path]
        inner = _distance((0, 0), polygon)
        apertures.append(inner)
        # A leaf has to cover more than a pitch outside the polygonal pupil.
        for radius in (inner * 1.09, (1.095 + inner * 1.09) / 2, 1.095):
            assert _angular_span(polygon, radius) > tau / recipe["blades"]
    assert 0.28 < apertures[0] < 0.34 and apertures[-1] > 0.82
    assert all(a < b for a, b in pairwise(apertures))


def _band(polygon, angle, limit):
    c, s = cos(angle), sin(angle)
    points = [(x * c - y * s, x * s + y * c) for x, y in polygon]
    xs = [x for x, y in points if abs(y) <= limit]
    for (x, y), (u, v) in _edges(points):
        for h in (-limit, limit):
            if min(y, v) < h < max(y, v):
                xs.append(x + (u - x) * (h - y) / (v - y))
    return min(xs, default=inf), max(xs, default=-inf)


def test_no_leaf_intersection(recipe):
    # In axes bisecting two leaves' local x directions, the midplane
    # separation is 2 * rake * sin(half-angle) * |y|. Only the strip near
    # y=0 could collide. Clip to that strip and require disjoint x extents.
    n = recipe["blades"]
    path = iris.outline()
    for f in range(1, 97):
        c, s = iris.polar(recipe["pitch_radius"], iris.pose(recipe, f)["swing"])
        polygon = [(c - x, s - y) for x, y in path]
        for gap in range(1, n // 2 + 1):
            angle = pi * gap / n
            limit = (iris.GAUGE + 0.0005) / (2 * iris.RAKE * sin(angle))
            a, b = _band(polygon, -angle, limit)
            u, v = _band(polygon, angle, limit)
            assert b < u or v < a


def test_closed_consistently_wound_meshes(recipe):
    for stock in (
        iris.cam(recipe),
        iris.leaf(recipe, "graphite"),
        iris.barrel(),
        iris.lens(),
        iris.crown(recipe["flutes"]),
        iris.bezel(),
        iris.indices(),
        iris.dial(),
        iris.journal(0, recipe["pitch_radius"]),
        iris.grip(recipe["flutes"], 0),
    ):
        assert len(stock.faces) == len(stock.finish) == len(stock.smooth)
        edges = Counter(edge for face in stock.faces for edge in _edges(face))
        assert all(count == 1 and a != b and edges[b, a] == 1 for (a, b), count in edges.items())
        assert {a for a, b in edges} == set(range(len(stock.verts)))
