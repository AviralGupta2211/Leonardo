"""Check Nightshift from the serialized scene, independently of its construction math."""

import json
from itertools import combinations, pairwise
from math import cos, dist, hypot, radians, sin, sqrt, tan, tau

import pytest

from experiments.lathe_vinyl import build


@pytest.fixture(scope="module", params=[False, True], ids=["LP", "single"])
def shot(request):
    scene = json.loads(json.dumps(build(edit=request.param), allow_nan=False))
    return request.param, scene, {p["id"]: p for p in scene["objects"]}


def axis(pose):
    w, x, y, z = pose[3:]
    return 2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)


def along(pose, offset):
    return tuple(c + offset * a for c, a in zip(pose[:3], axis(pose), strict=True))


def radii(part):
    r = [v[0] for v in part["profile"]]
    return min(r), max(r)


def heights(part, frame=0):
    pose = part["poses"][frame]
    vertical = axis(pose)[2]
    radial = sqrt(max(0, 1 - vertical**2))
    levels = [pose[2] + vertical * z + k * r * radial for r, z in part["profile"] for k in (-1, 1)]
    return min(levels), max(levels)


def test_scene_contract_and_profile_edges(shot):
    _, scene, parts = shot
    assert scene["version"] == 1 and scene["name"] == "Nightshift"
    assert 1 <= len(parts) == len(scene["objects"]) <= 128
    assert len(scene["camera"]) == 96
    assert 1 <= len(scene["lights"]) <= 4
    assert 1 <= len(scene["materials"]) <= 32
    for p in parts.values():
        assert p["material"] in scene["materials"]
        assert len(p["poses"]) == 96
        assert all(abs(hypot(*pose[3:]) - 1) < 1e-12 for pose in p["poses"])
        profile = p["profile"]
        assert 3 <= len(profile) <= 96
        assert min(r for r, z in profile) >= 0
        # Include non-adjacent corners and the closing edge of thin ferrules.
        assert min(dist(a, b) for a, b in combinations(profile, 2)) > 1e-6, p["id"]
        edges = pairwise(profile + profile[:1])
        assert sum(r * v - u * z for (r, z), (u, v) in edges) > 0


def test_stack_and_adapter_fit(shot):
    single, scene, parts = shot
    assert scene["materials"][parts["Record"]["material"]]["finish"] == 3
    bore, radius = radii(parts["Record"])
    assert radius * 6 == pytest.approx(7 if single else 12)
    assert radii(parts["Label"])[0] == bore
    assert ("Adapter" in parts) == single
    if single:
        inner, outer = radii(parts["Adapter"])
        assert 0 < bore - outer < 0.005
        assert heights(parts["Adapter"])[0] == pytest.approx(heights(parts["Mat"])[1])
        bore = inner
    assert 0 < bore - radii(parts["Spindle"])[1] < 0.003
    stack = [
        "Stage",
        "Pad0",
        "Foot0",
        "Keel",
        "Reveal",
        "Plinth",
        "Bearing",
        "Flywheel",
        "Gilt",
        "Platter",
        "Lip",
        "Mat",
        "Record",
    ]
    for below, above in pairwise(stack):
        assert heights(parts[below])[1] == pytest.approx(heights(parts[above])[0]), above


def test_print_registration_and_clockwise_speed(shot):
    single, _, parts = shot
    rpm = 45 if single else 100 / 3
    mark = parts["Phase11" if single else "Sun"]["poses"]
    step = -tau * rpm / (24 * 60)
    for a, b in pairwise(mark):
        x, y = a[:2]
        assert b[:2] == pytest.approx(
            [x * cos(step) - y * sin(step), x * sin(step) + y * cos(step)]
        )
        assert b[4:6] == [0, 0]
        assert a[3] * b[6] - b[3] * a[6] == pytest.approx(sin(step / 2))
    rotor = ["Record", "Platter", "Label", "Mat", "Spindle"]
    if single:
        rotor.append("Adapter")
    for i, pose in enumerate(mark):
        assert all(parts[k]["poses"][i][3:] == pose[3:] for k in rotor)


def test_label_art_fits_and_does_not_overlap(shot):
    single, _, parts = shot
    # All inks rotate together, so the first frame determines the plane layout.
    inks = [
        p
        for p in parts.values()
        if p["material"] in {"Saffron", "Ink", "Lagoon", "Vermilion", "Bone"}
        and p["id"] not in {"Label", "Pearl"}
    ]
    assert len(inks) >= 12
    for p in inks:
        assert p["poses"][-1][3:] == parts["Record"]["poses"][-1][3:]
        lo, hi = radii(p)
        center = p["poses"][0][:2]
        depth = heights(p)[0]
        parents = [q for q in [parts["Label"], *inks] if abs(heights(q)[1] - depth) < 1e-9]
        for q in parents:
            d = dist(center, q["poses"][0][:2])
            inner, outer = radii(q)
            if d + hi <= outer and max(0, d - hi, lo - d) >= inner:
                break
        else:
            pytest.fail(f"Unsupported print layer {p['id']}")
    for p, q in combinations(inks, 2):
        if heights(p)[0] == heights(q)[0]:
            a, b = radii(p)
            c, d = radii(q)
            gap = dist(p["poses"][0][:2], q["poses"][0][:2])
            assert gap > b + d or gap + b < c or gap + d < a, (p["id"], q["id"])
    assert parts["Label"]["material"] == ("Vermilion" if single else "Bone")


def test_rigid_arm_and_clean_touchdown(shot):
    single, _, parts = shot
    record = parts["Record"]
    tip = parts["Stylus"]
    assert [0, 0] in tip["profile"]
    pivot = parts["Trunnion"]["poses"][0][:3]
    radius = radii(record)[1]
    distance = dist(tip["poses"][0][:3], pivot)
    assert 3 < distance < 3.2
    path = []
    for i, pose in enumerate(tip["poses"]):
        x, y, z = pose[:3]
        r = hypot(x, y)
        path.append(r)
        assert dist(pose[:3], pivot) == pytest.approx(distance)
        assert parts["Tonearm"]["poses"][i][:3] == pivot
        assert parts["Axle"]["poses"][i][:3] == pivot
        assert heights(tip, i)[0] == pytest.approx(z)
        for name in ("Weight", "Tonearm", "Pickup", "Cantilever", "Paddle"):
            assert heights(parts[name], i)[0] > heights(record)[1]
        # The tip is seated in the actual end of the inclined cantilever.
        rod = parts["Cantilever"]
        end = along(rod["poses"][i], max(z for r, z in rod["profile"]))
        assert dist(end, along(pose, 0.042)) < 1e-10
        if i < 74:
            assert z > 0
            if r > radius - 0.04:
                assert z > heights(record)[1]
        else:
            # Contact must lie on an actual horizontal edge of the record.
            assert abs(z) < 1e-10
            assert any(b < r < a and u == v == 0 for (a, u), (b, v) in pairwise(record["profile"]))
            dx, dy, _ = axis(parts["Bridge"]["poses"][i])
            assert (dx * y - dy * x) / r > cos(radians(2))
    assert path[0] > 2.5
    assert all(b <= a + 1e-12 for a, b in pairwise(path))
    assert path[74] == pytest.approx(radius - 0.062)
    rpm = 45 if single else 100 / 3
    assert path[74] - path[-1] == pytest.approx(0.003 * 21 * rpm / (24 * 60))


def test_cue_pad_follows_taper_then_releases(shot):
    _, _, parts = shot
    shaft, pad = parts["Tonearm"], parts["Cushion"]
    piston = parts["Piston"]
    assert radii(piston)[1] < radii(parts["Guide"])[0]
    floor = max(z for r, z in parts["Dashpot"]["profile"] if r == 0)
    (r0, x0), (r1, x1) = max(pairwise(shaft["profile"]), key=lambda edge: edge[1][1] - edge[0][1])
    rim = max(r for r, z in pad["profile"] if z == 0)
    for i, pose in enumerate(pad["poses"]):
        lower, upper = heights(piston, i)
        assert floor < lower < heights(parts["Guide"])[0]
        assert upper == pytest.approx(heights(pad, i)[0])
        tube = shaft["poses"][i]
        vector = [a - b for a, b in zip(pose[:3], tube[:3], strict=True)]
        length = hypot(*vector[:2])
        vector[:2] = [v * (length - rim) / length for v in vector[:2]]
        t = sum(v * a for v, a in zip(vector, axis(tube), strict=True))
        assert x0 < t < x1
        radius = r0 + (r1 - r0) * (t - x0) / (x1 - x0)
        clearance = sqrt(hypot(*vector) ** 2 - t * t) - radius
        if i <= 74:
            assert abs(clearance) < 1e-10
        else:
            assert clearance > 0
    assert clearance > 0.03


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def frustum(camera):
    """Inward unit normals for a level, z-up 16:9 camera."""
    view = [camera[k + 3] - camera[k] for k in range(3)]
    x, y, z = forward = [v / hypot(*view) for v in view]
    d = hypot(x, y)
    right, up = (y / d, -x / d, 0), (-x * z / d, -y * z / d, d)
    slope = tan(radians(camera[6] / 2))
    for direction, scale in ((right, slope * 16 / 9), (up, slope)):
        for sign in (-1, 1):
            yield [
                (scale * f + sign * v) / hypot(scale, 1)
                for f, v in zip(forward, direction, strict=True)
            ]


def test_framing_and_emitter_clearance(shot):
    _, scene, parts = shot
    assert all(len(light["poses"]) == 96 for light in scene["lights"])
    for i, camera in enumerate(scene["camera"]):
        eye = camera[:3]
        planes = list(frustum(camera))
        top = max(heights(p, i)[1] for p in parts.values())
        for light in scene["lights"]:
            pos = light["poses"][i][:3]
            assert pos[2] - light["radius"] > top
            assert any(dot(n, pos) + light["radius"] < dot(n, eye) for n in planes)
        # Full product on the opening frame. Keep the complete label and
        # pickup framed through the push-in, including the raised finger lift.
        names = ("Label", "Stylus", "Paddle", "Shell", "Spindle", "Lid", "Cantilever")
        for name in names if i else parts.keys() - {"Stage"}:
            pose = parts[name]["poses"][i]
            for n in planes:
                z = dot(n, axis(pose))
                radial = sqrt(max(0, 1 - z * z))
                low = min(h * z - r * radial for r, h in parts[name]["profile"])
                assert dot(n, pose[:3]) + low > dot(n, eye), (name, i)
