"""Known solids, pinhole camera and a synthetic release. No Blender or scene required."""

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.after_rain import droptest as d


@pytest.fixture
def take():
    # Leaf and bead translate together. Airborne displacement adds 9.81 m/s².
    rows = []
    for i in range(181 * 8, 240 * 8 + 1):
        f = i / 8
        t = (f - 224) / 114
        fall = 4905 * max(0, t) ** 2
        x, y, z = 5 + 3 * t, 36 - 4 * t, 2 - 6 * t
        rows.append(
            {
                "frame": f,
                "volume_mm3": 26.8,
                "crossings": 0,
                "gap_mm": 0.01 + fall,
                "tip_inset_mm": 0.5,
                "pin_mm": [1, 35.5, 0],
                "nearest_mm": [x, y, z],
                "centre_mm": [x, y, z - 2 - fall],
                "origin_mm": [x, y, z - 2.1 - fall],
                "box_px": [830, 650 + 10 * fall, 875, 700 + 10 * fall],
            }
        )
    return rows


def test_known_world_trajectory_and_last_possible_projection(take):
    result = d.judge(take)
    assert result["pass"]
    assert result["first_bottom_crop"] == 234.125
    assert result["first_fully_below"] == 234.75
    for key in ("origin", "centre"):
        motion = result["motion"][key]
        for vector in ("in_mm_s", "out_mm_s", "launch_mm_s"):
            assert motion[vector] == pytest.approx([3, -4, -6])
        assert motion["accel_mm_s2"] == pytest.approx([0, 0, -9810], abs=1e-9)
    assert result["checks"]["leaf_travel_mm"]["value"] == pytest.approx(6 * 43 / 114)


@pytest.mark.parametrize(
    "frame,field,fault,name",
    [
        (213.125, "volume_mm3", 27.0, "volume_drift_fraction"),
        (223.875, "gap_mm", -0.06, "pin_gap_mm"),
        (224, "pin_mm", [1, 35.56, 0], "pin_slip_mm"),
        (211.25, "tip_inset_mm", 5, "tip_inset_mm"),
        (224.125, "crossings", 2, "triangle_crossings"),
        (225, "gap_mm", 0.02, "separation_mm"),
        (222, "box_px", [800, 800, 840, 1081], "framing_px"),
        (224, "box_px", [800, 800, 803, 850], "extent_px"),
        (228, "box_px", [-1, 800, 44, 850], "side_margin_px"),
        (239.875, "box_px", [830, 1080, 875, 1130], "below_frame"),
    ],
)
def test_single_sample_fault_is_localized(take, frame, field, fault, name):
    take[int((frame - 181) * 8)][field] = fault
    result = d.judge(take)
    assert not result["pass"]
    assert result["checks"][name]["failed_frames"] == [frame]


def test_stationary_leaf_and_late_exit(take):
    for row in take:
        row["nearest_mm"][2] = 0
        row["box_px"] = [830, 650, 875, 700]
    result = d.judge(take)
    assert not result["checks"]["leaf_travel_mm"]["pass"]
    assert result["first_fully_below"] is None
    assert result["checks"]["below_frame"]["frame"] == 235


def test_shape_change_can_hide_a_bad_centre_behind_a_good_origin(take):
    for row in take:
        f = row["frame"]
        if f == 224.25:
            row["centre_mm"][2] += 0.01
        if f == 225.375:
            row["centre_mm"][0] += 0.06
    checks = d.judge(take)["checks"]
    assert checks["centre_path_mm"]["failed_frames"] == [225.375]
    assert not checks["centre_jump_mm_s"]["pass"]
    assert checks["origin_path_mm"]["pass"] and checks["origin_jump_mm_s"]["pass"]


def test_kick_then_perfect_gravity_fails_launch(take):
    for row in take:
        row["origin_mm"][0] += 7 * max(0, row["frame"] - 224) / 114
    checks = d.judge(take)["checks"]
    assert checks["origin_gravity_error_mm_s2"]["pass"] and checks["origin_path_mm"]["pass"]
    assert not checks["origin_launch_error_mm_s"]["pass"]
    assert not checks["origin_jump_mm_s"]["pass"]


def test_delivery_clock_used_for_gravity(take):
    for row in take:
        dt = max(0, row["frame"] - 224)
        row["centre_mm"][2] -= 4905 * ((dt / 24) ** 2 - (dt / 114) ** 2)
    result = d.judge(take)
    assert result["motion"]["centre"]["accel_mm_s2"][2] == pytest.approx(-9810 * (114 / 24) ** 2)
    assert not result["checks"]["centre_gravity_error_mm_s2"]["pass"]
    assert not result["checks"]["centre_path_mm"]["pass"]


def test_incomplete_and_nonfinite_samples_fail_closed(take):
    with pytest.raises(ValueError, match="eighth-frame"):
        d.judge(take[::2])
    take[1]["gap_mm"] = math.nan
    with pytest.raises(ValueError, match="pin_gap"):
        d.judge(take)


def test_integrate_asymmetrically_subdivided_tetrahedron():
    np = pytest.importorskip("numpy")
    offset = np.array([3000.0, 170, -1100])
    points = offset + [[0, 0, 0], [2, 0, 0], [0, 3, 0], [0, 0, 4], [0.5, 1, 0]]
    faces = np.array([[0, 2, 4], [2, 1, 4], [1, 0, 4], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    volume, centre = d._solid(points, faces)
    assert volume == pytest.approx(4)
    assert centre == pytest.approx(offset + [0.5, 0.75, 1])
    with pytest.raises(ValueError, match="closed"):
        d._solid(points, faces[:-1])
    with pytest.raises(ValueError, match="volume"):
        d._solid(points, faces[:, ::-1])


def test_project_vertices_individually_at_their_own_depth():
    np = pytest.importorskip("numpy")
    matrix = np.diag([1.0, 1, 0, 0])
    matrix[3, 2] = -1
    points = np.array([[-5, 5, -10], [15, -15, -20], [0, -11, -10]])
    assert d._box(points, matrix) == pytest.approx([480, 270, 1680, 1134])
    with pytest.raises(ValueError, match="depth"):
        d._box(points + [0, 0, 12], matrix)


def test_probe_follows_highest_vertex_and_transforms_nearest_hit_to_leaf_space(monkeypatch):
    np = pytest.importorskip("numpy")

    class Vector(np.ndarray):
        y = property(lambda v: v[1])
        z = property(lambda v: v[2])

    class InverseLeaf:
        def __matmul__(self, point):
            return point - np.array([0, 0.002, 0.010])

    def nearest(point):
        assert point == pytest.approx([0, 2, 10])
        return np.array([0, 2, 9.99]).view(Vector), None, 31, 0.01

    points = np.array([[0, 2, 6], [2, 2, 6], [0, 5, 6], [0, 2, 10]], dtype=float)
    faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    ns = SimpleNamespace
    drop = ns(matrix_world=ns(translation=np.array([0.001, 0.002, 0.006])))
    blade = ns(matrix_world=ns(inverted=InverseLeaf), bound_box=[[0, 0.0005, 0]])
    tree = ns(find_nearest=nearest, overlap=lambda _: [(3, 7), (2, 8)])
    cam = ns(
        matrix_world=ns(inverted=lambda: np.eye(4)), calc_matrix_camera=lambda *a, **k: np.eye(4)
    )
    graph = ns(objects={d.DROP: drop, d.BLADE: blade, d.CAMERA: cam})
    monkeypatch.setattr(d, "_mesh", lambda obj: (points, faces, tree if obj is blade else None))
    row = d._sample(224.125, graph)
    assert row["pole_vertex"] == 3 and row["leaf_triangle"] == 31
    assert row["pin_mm"] == pytest.approx([0, 0, -0.01])
    assert row["gap_mm"] == -0.01 and row["tip_inset_mm"] == 0.5
    assert row["origin_mm"] == [1, 2, 6]
    assert row["centre_mm"] == pytest.approx([0.5, 2.75, 7])
    assert row["centre_px"] == pytest.approx([960.48, 538.515])
    assert row["crossings"] == 2 and row["first_leaf_water_pair"] == (2, 8)


def test_read_only_launcher_and_digest_guards(tmp_path, monkeypatch):
    source, out = tmp_path / "synthetic.blend", tmp_path / "fresh.json"
    ns, calls = SimpleNamespace, []
    fake = ns(
        app=ns(background=True, version_string="test"),
        context=ns(preferences=ns(filepaths=ns(use_scripts_auto_execute=True))),
        data=ns(filepath=str(source), libraries=[], texts=[]),
        ops=ns(wm=ns(open_mainfile=lambda **kwargs: calls.append(kwargs) or {"FINISHED"})),
    )
    monkeypatch.setitem(sys.modules, "bpy", fake)
    monkeypatch.setattr(Path, "is_file", lambda self: self == source)
    monkeypatch.setattr(Path, "samefile", lambda self, other: self == other)
    digest = d._digest(Path(d.__file__))
    monkeypatch.setattr(d, "_digest", lambda _: digest)
    monkeypatch.setattr(d, "inspect_scene", lambda: {"headline": {"checks": {}}})
    with pytest.raises(ValueError, match="digest"):
        d.main([source, "0" * 64, out])
    with pytest.raises(ValueError, match="disable-autoexec"):
        d.main([source, digest, out])
    assert not calls and not out.exists()
    fake.context.preferences.filepaths.use_scripts_auto_execute = False
    d.main([source, digest, out])
    assert calls == [{"filepath": str(source), "load_ui": False, "use_scripts": False}]
    assert json.loads(out.read_text())["scene_sha256"] == digest
    with pytest.raises(ValueError, match="fresh"):
        d.main([source, digest, out])
    altered = iter([digest, digest, "different"])
    monkeypatch.setattr(d, "_digest", lambda _: next(altered))
    with pytest.raises(ValueError, match="changed"):
        d.main([source, digest, tmp_path / "invalid.json"])
    assert not (tmp_path / "invalid.json").exists()
