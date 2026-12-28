"""Synthetic meshes only. Run with python -B -m pytest -p no:cacheprovider tests/test_liftoff_ground.py."""

import importlib
import math
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
ground = importlib.import_module("experiments.liftoff.ground")


def _blade(dx=0):
    xyz = np.array([[-40, -40, 0], [40, -40, 0], [0, 40, 0]], float)
    return ground.Blade(xyz + (dx, 0, 0), np.array([[0, 1, 2]]))


def test_edge_crossing_without_either_triangle_containing_a_corner():
    # Narrow crossing strips. On the overlap z_a - z_b = y - 0.1.
    a = np.array([[[-2, 0, -0.1], [2, 0, -0.1], [-2, 0.4, -0.1]]])
    b = np.array([[[-0.25, -1, 1], [0.25, -1, 1], [0, 1, -1]]])
    low, high = ground._intervals(a, b)
    assert low[0] == pytest.approx(-0.1)
    assert high[0] > 0.1
    opposite, _ = ground._intervals(b, a[:, ::-1])
    assert opposite[0] == pytest.approx(-high[0])


def test_hidden_ridge_and_vertical_face():
    leaf = np.array([[0, 0, 0.4], [0.5, 0, 0], [0, 0.5, 0]])
    blade = ground.Blade(leaf, np.array([[0, 1, 2]]))
    # All leg vertices project outside the leaf. A high leaf vertex pierces the face.
    face = np.array([[[-2, -2, 0.1], [2, -2, 0.1], [0, 2, 0.1]]])
    result = blade.clearance(face, np.array([False]))
    assert result["other_pairs"] == 1
    assert result["lower_mm"] == pytest.approx(-0.3)
    assert result["worst_pair"] == [0, 0]
    assert blade.seat(np.array([0.25, 0, 0.21]))[0] == pytest.approx(0.01)
    assert blade.seat(face[0, 0]) == (None, None)
    vertical = np.array([[[0, 0, 1], [1, 0, 1], [0, 0, -1]]])
    assert _blade().clearance(vertical, np.array([False]))["other_pairs"] == 1


def test_penetration_even_without_surface_crossing():
    faces = np.array(
        [
            [[0, 0, -0.0004], [0.1, 0, 0.01], [0, 0.1, 0.01]],
            [[1, 1, -0.1], [1.1, 1, -0.2], [1, 1.1, -0.5]],
            [[2, 2, 8], [3, 2, 8], [2, 3, 8]],
        ]
    )
    result = _blade().clearance(faces, np.array([True, False, False]))
    assert result["fan_pairs"] == 1
    assert result["other_pairs"] == 0
    assert result["other_lower_mm"] == pytest.approx(-0.5)
    assert result["worst_pair"] == [1, 0]


def test_landmarks_ignore_bands_and_require_a_unique_membrane_fan():
    def polygon(indices, material=0):
        return SimpleNamespace(vertices=indices, loop_total=len(indices), material_index=material)

    # Shaft and two decorative bands, each with a pair of identical size caps.
    bands = [polygon(range(i, i + 14)) for i in range(0, 84, 14)]
    mesh = SimpleNamespace(polygons=bands)
    caps, _, _ = ground._landmarks(mesh, "Femur", None)
    assert caps[:, 0].tolist() == [0, 14]

    mesh.materials = [SimpleNamespace(name="Rain • Membrane"), SimpleNamespace(name="Horn")]
    mesh.polygons = [polygon(range(i, i + 10)) for i in range(0, 100, 10)]
    bottom = [[100, 101 + j, 101 + (j + 1) % 16] for j in range(16)]
    top = [[117, *reversed(f[1:])] for f in bottom]
    mesh.polygons.extend(polygon(f) for f in bottom)
    mesh.polygons.extend(polygon(f, 1) for f in top)
    faces = np.array([*bottom, *top, [90, 91, 92]])
    _, tip, (pad, tube) = ground._landmarks(mesh, "Tarsus", faces)
    assert tip == 100
    assert len(pad) == 32
    assert tube.tolist() == [[90, 91, 92]]
    mesh.materials[1] = mesh.materials[0]
    with pytest.raises(ValueError, match="membrane fan"):
        ground._landmarks(mesh, "Tarsus", faces)


def test_actual_cap_separation_and_change_of_basis():
    caps = [
        np.array([[0, 0, 2], [0, 0, 1]]),
        np.array([[0, 0, 1], [3, 0, 1]]),
        np.array([[3, 0.02, 1], [3, 0.02, -3]]),
        np.array([[3, 0.02, -3], [3, 0.02, -4]]),
    ]
    result = ground.anatomy(caps, np.array([3, 0.02, -4.1]))
    assert result["lengths_mm"] == pytest.approx([1, 3, 4, 1])
    assert result["joint_gap_mm"] == pytest.approx(0.02)
    parent = np.eye(4)
    parent[:3, :3] = _rotation(42)
    parent[:3, 3] = (0.1, 0.2, 0.3)
    local = np.eye(4)
    local[:3, 3] = (0.006, -0.004, 0.011)
    child = SimpleNamespace(matrix_world=parent @ local)
    pose = ground._pose(child, np.linalg.inv(parent))
    assert pose[:3, 3] == pytest.approx([6, -4, 11])


def _rotation(deg):
    s, c = math.sin(math.radians(deg)), math.cos(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def test_motion_checks_relative_rotation_and_vector_reversal():
    motion = ground.Motion()

    def move(d):
        return motion.sample(np.array([[d, 0, 0]]), np.stack([_rotation(d), _rotation(-d)]))

    assert not move(0)
    assert move(1)["turn_deg"] == pytest.approx(2)
    stop = move(0)
    assert stop["turn_change_deg"] == pytest.approx(4)
    assert stop["step_change_mm"] == pytest.approx(2)
    assert ground._angle(np.array([_rotation(180)])) == pytest.approx(180)
    # A volume-preserving stretch still changes limb geometry.
    assert ground._rigidity(np.diag([2, 0.5, 1])) > 1


def _sample(frame, name, anchors, motion, *, dx=0, blade_dx=0, extension=0):
    """An artificial 3-4-5 knee, five foot tubes and a loaded sixteen-face pad."""
    lift = 0.21 * max(frame - 181, 0) ** 2
    marker = np.array([*ground.PINS[name], lift - 0.0004])
    pad = marker + (dx, 0, 0)
    ankle = pad + (0, 0, 1)
    knee = ankle + (0, 0, 4)
    hip = knee + (-3 * math.cos(extension), 0, 3 * math.sin(extension))
    socket = hip + (0, 0, 1)
    pose = np.eye(4)
    pose[:3, 3] = hip - (*ground.PINS[name], 0)
    # Stand in for Blender BVH attachment counts only.
    shell = SimpleNamespace(overlap=lambda _: [(0, 0)])
    body = SimpleNamespace(pose=pose, shells=(shell,))
    parts = []
    for start, end in ((socket, hip), (hip, knee), (knee, ankle)):
        points = np.array([start, end, end + (0, 0.01, 0)])
        parts.append(
            ground.Mesh(points, np.array([[0, 1, 2]]), pose, points[:2], None, (shell,), 0)
        )
    t = np.arange(16) * math.tau / 16
    rim = pad + np.column_stack((0.1 * np.cos(t), 0.1 * np.sin(t), np.full(16, 0.02)))
    faces = np.array([[0, j + 1, (j + 1) % 16 + 1] for j in range(16)])
    joints = np.linspace(ankle, pad + (0, 0, 0.1), 6)
    caps = np.stack((joints[:-1], joints[1:]), axis=1).reshape(-1, 3)
    parts.append(ground.Mesh(np.vstack((pad, rim)), faces, pose, caps, 0, (shell, shell), 0))
    leg = ground._leg(frame, name, parts, marker, body, _blade(blade_dx), anchors, motion)
    return leg, pose[:3, 3].tolist()


def test_pad_and_material_pin_independent_of_marker():
    anchors, motion = {}, ground.Motion()
    fixed, _ = _sample(171, "Mid.L", anchors, motion)
    slip, _ = _sample(171.125, "Mid.L", anchors, motion, blade_dx=0.05)
    moved, _ = _sample(171.25, "Mid.L", anchors, motion, dx=0.04)
    assert fixed["fan_pairs"] == 16
    assert fixed["knee_deg"] == pytest.approx(90)
    assert fixed["hip_ankle_mm"] == pytest.approx(5)
    assert fixed["joint_gap_mm"] == pytest.approx(0)
    assert slip["marker_error_mm"] == 0
    assert slip["slip_mm"] == pytest.approx(0.05)
    assert moved["marker_error_mm"] == pytest.approx(0.04)
    assert moved["slip_mm"] == pytest.approx(0.04)


def _sequence(push=False):
    rows, anchors = [], {}
    motions = {k: ground.Motion() for k in ground.PINS}
    for f in ground.FRAMES:
        angle = 0.1 * (1 - math.cos(math.pi * min((f - 171) / 10, 1))) if push else 0
        legs = {}
        for name in ground.PINS:
            legs[name], thorax = _sample(f, name, anchors, motions[name], extension=angle)
        rows.append(
            {
                "frame": f,
                "legs": legs,
                "thorax_mm": thorax,
                "body_drift_mm": 0,
                "root_error_mm": 0,
                "basis_error": 0,
                "nonadjacent": {},
            }
        )
    return rows


@pytest.mark.parametrize("push", [False, True])
def test_extension_is_an_observation_and_contact_is_required(push):
    rows = _sequence(push)
    summary = ground.judge(rows)
    assert summary["failed_samples"] == 0
    assert summary["samples"] == 161
    assert summary["loaded_leg_samples"] == 324
    assert summary["airborne_leg_samples"] == 320
    assert summary["checks"]["released_lower_mm"]["frame"] == 181.125
    prep = summary["preparation"]
    assert prep["thorax_z_mm"]["excursion"] == pytest.approx(3 * math.sin(0.2) if push else 0)
    assert (prep["right_fraction"]["excursion"] > 0.001) is push
    assert prep["mid_fraction"]["excursion"] == pytest.approx(0)
    for p in prep["legs"].values():
        assert (p["hip_ankle_mm"]["end_minus_min"] > 0.4) is push
        assert p["knee_deg"]["excursion"] == pytest.approx(math.degrees(0.2) if push else 0)


def test_keep_misses_at_and_between_centres():
    rows = _sequence()
    at = {r["frame"]: r["legs"]["Hind.R"] for r in rows}
    at[174.25]["shape_drift_mm"] = 0.02
    at[177.5]["joint_gap_mm"] = 0.01
    at[178.75]["socket_pairs"] = 0
    at[180.875]["lower_mm"] = -0.004
    at[181]["slip_mm"] = 0.004
    at[181.125].update(fan_pairs=1, lower_mm=-0.00001)
    at[181.25]["other_lower_mm"] = -0.1
    at[182]["lengths_mm"][1] += 0.1
    at[184.375]["turn_change_deg"] = 1
    at[191]["step_change_mm"] = 0.4
    summary = ground.judge(rows)
    assert summary["failed_samples"] == 10
    checks = summary["checks"]
    assert checks["stretch_mm"]["part"] == "Hind.R"
    assert checks["loaded_lower_mm"]["frame"] == 180.875
    assert checks["slip_mm"]["frame"] == 181
    assert checks["released_fan_pairs"]["frame"] == 181.125
    assert ["Hind.R", "released_lower_mm"] in rows[81]["failures"]
    assert not checks["step_change_mm"]["pass"]
    with pytest.raises(ValueError, match="eighth frame"):
        ground.judge(rows[:81] + rows[82:])
    at[180]["marker_error_mm"] = math.nan
    with pytest.raises(ValueError, match="Nonfinite"):
        ground.judge(rows)
