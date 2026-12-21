"""Check Satsuma from its serialized contours and tracks alone."""

import json
from itertools import combinations, pairwise
from math import dist, hypot, isclose, radians, sqrt, tan

import pytest

from experiments.lathe_ceramic import build


@pytest.fixture(scope="module", params=[False, True], ids=["pair", "trio"])
def scene(request):
    data = build(edit=request.param)
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    return data


def _edges(profile):
    return list(pairwise(profile + profile[:1]))


def _side(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def test_scene_and_contours(scene):
    assert set(scene) == {"name", "version", "objects", "camera", "lights", "materials"}
    assert scene["name"] == "Satsuma" and scene["version"] == 1
    objects, lights, materials = scene["objects"], scene["lights"], scene["materials"]
    assert len(objects) <= 128 and len(materials) <= 32 and 1 <= len(lights) <= 4
    names = list(materials) + [item["id"] for item in objects + lights]
    assert len(set(names)) == len(names) and all(n.isascii() for n in names)
    for material in materials.values():
        assert len(material["base"]) == 3
        assert all(0 <= x <= 1 for x in [*material["base"], material["metal"]])
        assert 0.1 <= material["rough"] <= 1 and material["finish"] in range(4)
    assert len(scene["camera"]) == 96 and all(len(c) == 7 for c in scene["camera"])
    for light in lights:
        assert light["radius"] > 0 and len(light["poses"]) == 96
        assert all(len(p) == 6 and min(p[3:]) > 0 for p in light["poses"])
    for obj in objects:
        assert obj["material"] in materials and len(obj["poses"]) == 96
        assert all(len(p) == 7 and isclose(hypot(*p[3:]), 1) for p in obj["poses"])
        profile = obj["profile"]
        assert 3 <= len(profile) <= 96 and min(r for r, z in profile) >= 0
        assert len(set(map(tuple, profile))) == len(profile)
        edges = _edges(profile)
        assert sum(x * v - u * y for (x, y), (u, v) in edges) > 0
        for (a, b), (c, d) in combinations(edges, 2):
            if b == c or a == d:
                continue
            if any(
                max(a[k], b[k]) < min(c[k], d[k]) or max(c[k], d[k]) < min(a[k], b[k])
                for k in (0, 1)
            ):
                continue
            assert _side(a, b, c) * _side(a, b, d) > 0 or _side(c, d, a) * _side(c, d, b) > 0, obj[
                "id"
            ]


def _axis(pose):
    w, x, y, z = pose[3:]
    return (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _extent(obj, frame, direction):
    """Farthest point along a vector, maximizing over each complete lathe circle."""
    pose = obj["poses"][frame]
    axial = _dot(_axis(pose), direction)
    radial = sqrt(max(0, _dot(direction, direction) - axial**2))
    return _dot(pose[:3], direction) + max(radial * r + axial * z for r, z in obj["profile"])


def test_lid_bears_on_rebate_and_clears_before_tilting(scene):
    parts = {o["id"]: o for o in scene["objects"]}
    stopper, seat, mouth = (parts[n] for n in ("Stopper", "Seat", "Mouth"))
    poses = stopper["poses"]
    assert poses[0] == poses[-1]
    land = poses[0][2]
    assert min(p[2] for p in poses) == land
    assert max(p[2] for p in poses) > land + 1.4
    assert max(abs(p[5]) for p in poses) > 0.08
    inner, outer = sorted(r for r, z in seat["profile"] if z == land)
    foot_in, foot_out = sorted(r for r, z in stopper["profile"] if z == 0)
    assert inner < foot_in < foot_out < outer
    assert min(z for r, z in stopper["profile"]) < -0.2
    # Clip each tenon segment at the seat plane, including the sloped bevel.
    bore = min(r for n in ("Seat", "Shoulder") for r, z in parts[n]["profile"])
    for (r, z), (s, h) in _edges(stopper["profile"]):
        if z < 0:
            assert r < bore
        if z * h < 0:
            assert r + (s - r) * (-z) / (h - z) < bore
    rim = max(z for r, z in mouth["profile"])
    recess = min(r for r, z in seat["profile"] + mouth["profile"] if z > land)
    assert max(r for r, z in stopper["profile"] if z <= rim - land) < recess
    lid = [parts[n] for n in ("Stopper", "Eave", "Edge", "Canopy", "Rosette", "Bud", "Pollen")]
    assert all(o["poses"] == poses for o in lid)
    for i, pose in enumerate(poses):
        if pose[:2] != [0, 0] or pose[3:] != [1, 0, 0, 0]:
            assert min(-_extent(o, i, (0, 0, -1)) for o in lid) > rim


def test_applique_tangent_and_separate(scene):
    wall = next(o for o in scene["objects"] if o["id"] == "Porcelain")
    beads = [o for o in scene["objects"] if o["id"].startswith(("Heart", "Plum", "Dew"))]
    assert beads
    for bead in beads:
        pose = bead["poses"][0]
        normal = _axis(pose)
        assert min(z for r, z in bead["profile"]) == 0
        assert _extent(wall, 0, normal) == pytest.approx(_dot(pose[:3], normal), abs=1e-9)
    bounds = [(o["poses"][0][:3], max(hypot(*p) for p in o["profile"])) for o in beads]
    for (p, r), (q, s) in combinations(bounds, 2):
        assert dist(p, q) > r + s


def test_cup_seating_and_spacing(scene):
    parts = {o["id"]: o for o in scene["objects"]}
    assert max(z for r, z in parts["Stage"]["profile"]) == 0
    assert min(z for r, z in parts["Foot"]["profile"]) == 0
    circles = [([0, 0], max(r for r, z in parts["Porcelain"]["profile"]))]
    for name, dish in parts.items():
        if not name.endswith("Dish"):
            continue
        prefix = name.removesuffix("Dish")
        group = [o for n, o in parts.items() if n.startswith(prefix)]
        pose = dish["poses"][0]
        assert pose[2:] == [0, 1, 0, 0, 0]
        assert all(o["poses"] == [pose] * 96 for o in group)
        assert min(z for r, z in dish["profile"]) == 0
        well = max(z for r, z in dish["profile"] if r == 0)
        width = max(r for r, z in dish["profile"] if z == well)
        foot = parts[prefix + "Ring"]["profile"]
        assert min(z for r, z in foot) == well and max(r for r, z in foot) < width
        circles.append((pose[:2], max(r for o in group for r, z in o["profile"])))
    for (p, r), (q, s) in combinations(circles, 2):
        assert dist(p, q) > r + s + 0.05


def test_edit_rebuilds_the_service():
    def settings(edit):
        return [
            (o["poses"][0][:2], max(r for r, z in o["profile"]))
            for o in build(edit)["objects"]
            if o["id"].endswith("Bowl")
        ]

    pair, trio = settings(False), settings(True)
    assert len(pair) == 2 and len(trio) == 3
    assert max(r for _, r in trio) < min(r for _, r in pair)
    assert all(a != b for a, _ in pair for b, _ in trio)


def test_widescreen_composition(scene):
    for i, camera in enumerate(scene["camera"]):
        eye = camera[:3]
        dx, dy, dz = [b - a for a, b in zip(eye, camera[3:6])]
        h, d = hypot(dx, dy), hypot(dx, dy, dz)
        forward = (dx / d, dy / d, dz / d)
        right = (dy / h, -dx / h, 0)
        up = (-dx * dz / (h * d), -dy * dz / (h * d), h / d)
        v = tan(radians(camera[6]) / 2)
        planes = []
        for axis, span in [(right, v * 16 / 9), (up, v)]:
            for sign in (-1, 1):
                n = tuple(sign * a - span * b for a, b in zip(axis, forward))
                limit = _dot(eye, n)
                planes.append((n, limit))
                for o in scene["objects"]:
                    if o["id"] != "Stage":
                        assert _extent(o, i, n) < limit, (i, o["id"])
        for light in scene["lights"]:
            centre = light["poses"][i][:3]
            assert centre[2] > light["radius"]
            assert any(_dot(centre, n) > limit + light["radius"] * hypot(*n) for n, limit in planes)
