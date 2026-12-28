"""Fault injection against the independent AFTER RAIN witness. Blender is optional."""

import json
import math
import sys
from types import SimpleNamespace

import pytest

from experiments.after_rain import witness as w


def _angle(f):
    if f <= 181:
        return min(70, max(10, 70 - (f - 115) * 3, 10 + (f - 171) * 6))
    return 25 + 45 * math.cos((f - 181) * math.tau / 19)


@pytest.fixture
def take():
    rows = []
    for f in range(1, 241):
        camera = {
            "name": w._camera_name(f),
            "world_mm": [150 + f / 5, 30, 48],
            "healthy": True,
        }
        feet = {
            key: {"xyz_mm": [*p, 0], "vertex_mm": 0, "gap_mm": max(0, f - 181)}
            for key, p in w.FEET.items()
        }
        wings = {
            key: {
                "side_mm": 2,
                "root_mm": 0.2,
                "dorsal_cos": 1,
                "sample_mm": 4,
                "angle_deg": _angle(f),
                "span_mm": 60 if key.startswith("Fore") else 48,
                "exposed_px": 8 if 49 <= f <= 191 else -400,
                "clip_mm": 50,
                "outside": f > 222,
            }
            for key in w.WINGS
        }
        grass = {"with": 75 if 75 <= f <= 80 else 100, "without": 100}
        rows.append(
            {"frame": f, "camera": camera, "feet": feet, "wings": wings, "grass": grass, "hits": {}}
        )
    return rows


def test_four_shot_control_and_clock(take):
    result = w.judge(take)
    assert result["pass"]
    assert result["last_possible_wing_frame"] == 222
    assert result["peak_occlusion"] == {"frame": 75, "fraction": 0.25}
    assert result["checks"]["framing"]["margin"] == 8
    take[103]["frame"] = 105
    with pytest.raises(ValueError, match="exactly once"):
        w.judge(take)


def test_one_frame_delayed_feet_despite_continuous_camera_and_clock(take):
    for i in range(239, 180, -1):
        take[i]["feet"] = take[i - 1]["feet"]
    checks = w.judge(take)["checks"]
    assert checks["plant"]["pass"] and checks["camera"]["pass"]
    assert checks["release"]["frame"] == 186
    assert checks["release"]["failed_frames"] == [182, 186]


@pytest.mark.parametrize(
    "frame, path, value, rule",
    [
        (4, "feet/Mid.L/xyz_mm", [6.2, 6, 0], "slide"),
        (72, "feet/Hind.R/gap_mm", -0.06, "plant"),
        (181, "feet/Mid.R/gap_mm", 0.15, "plant"),
        (182, "feet/Hind.L/gap_mm", 0, "release"),
        (202, "feet/Mid.L/vertex_mm", 0.05, "sole_vertex"),
        (49, "camera/name", "01   /   Shelter", "camera"),
        (107, "camera/world_mm", [0, 0, 0], "camera_step"),
        (49, "wings/Fore · R/exposed_px", -2.5, "framing"),
        (191, "wings/Hind · L/exposed_px", -4.5, "framing"),
        (151, "wings/Hind · L/clip_mm", -3.0, "depth"),
        (151, "wings/Fore · L/side_mm", -1, "handedness"),
        (151, "wings/Hind · R/dorsal_cos", -1, "dorsal"),
        (154, "wings/Fore · R/angle_deg", 64, "open"),
        (209, "wings/Hind · R/angle_deg", 6, "downstroke"),
        (226, "wings/Fore · L/outside", False, "departure"),
        (175, "wings/Hind · R/sample_mm", 0.002, "clearance"),
        (178, "hits", {"Fore · R / Hind · R": {"pairs": 8}}, "intersections"),
        (104, "grass/with", 24, "grass_clear"),
    ],
)
def test_localize_fault(take, frame, path, value, rule):
    *parts, field = path.split("/")
    target = take[frame - 1]
    for key in parts:
        target = target[key]
    target[field] = value
    report = w.judge(take)
    issue = report["checks"][rule]
    assert not report["pass"] and not issue["pass"]
    assert frame in issue["failed_frames"] and issue["margin"] < 0
    if len(parts) == 2:
        assert issue["part"] == parts[-1]


def test_no_occlusion_credit_for_empty_rays(take):
    for r in take:
        r["grass"] = {"with": 0, "without": 0}
    checks = w.judge(take)["checks"]
    assert not checks["visible_landmarks"]["pass"]
    assert not checks["grass_crossing"]["pass"]


def test_frozen_camera_and_nonfinite_measurement(take):
    for row in take[104:168]:
        row["camera"]["world_mm"] = [180, 30, 48]
    failure = w.judge(take)["checks"]["camera_travel"]
    assert failure["failed_frames"] == [168]
    take[70]["feet"]["Mid.L"]["gap_mm"] = math.nan
    with pytest.raises(ValueError, match="plant on frame 71"):
        w.judge(take)


@pytest.mark.parametrize(
    "layers,visible",
    [
        ([], (1, 1)),
        ([w.GRASS], (0, 1)),
        ([w.GRASS, w.GRASS], (0, 1)),
        ([w.GRASS, "Fore · L"], (0, 0)),
        ([w.BLADE, w.GRASS], (0, 0)),
    ],
)
def test_mathematical_removal_respects_other_blockers(layers, visible):
    # Simulate the successive distances along a unit ray, including an object past the target.
    class Point(float):
        def __sub__(self, other):
            return Point(float(self) - other)

        def __add__(self, other):
            return Point(float(self) + other)

        def normalized(self):
            return 1

        @property
        def length(self):
            return abs(self)

    def cast(eye, direction, distance):
        for x, name in enumerate(layers + ["behind"], 1):
            if eye < x < eye + distance:
                return True, Point(x), None, None, SimpleNamespace(name=name), None
        return False, None, None, None, None, None

    assert w._visibility(cast, Point(0), Point(len(layers) + 0.5)) == visible


def test_projection_checks_all_edges_and_exempts_only_hidden_vertices():
    np = pytest.importorskip("numpy")
    lens = np.eye(4) * 0.001
    lens[3] = [0, 0, -0.001, 0]
    points = np.array([[-5.0, 5, -10], [11, -2, -10], [0, 0, -10]])
    screen = w._project(points, lens, 1, 100, lambda p: p[0] > 10)
    assert screen["box_px"] == pytest.approx([480, 270, 2016, 648])
    assert screen["margin_px"] == pytest.approx(-96)
    assert screen["exposed_px"] == pytest.approx(270)
    assert not screen["outside"]
    assert w._project(points + [0, 0, 11], lens, 1, 100)["outside"]
    assert w._project(points, lens, 12, 100)["clip_mm"] == pytest.approx(-2)
    assert w._project(points + [22, 0, 0], lens, 1, 100)["outside"]


def test_span_and_facing_come_from_anatomical_geometry():
    np = pytest.importorskip("numpy")
    hinge = (3.15, 1.9, 1.65)
    points = np.array([[0, 0, 0], [30, 0, 30], [30, 10, 30]]) + hinge
    faces = np.array([[0, 1, 2]])
    shape, _, _ = w._shape(points, faces, hinge)
    assert shape["angle_deg"] == pytest.approx(45)
    assert shape["span_mm"] == pytest.approx(math.hypot(30, 30))
    assert shape["dorsal_cos"] == pytest.approx(1)
    assert w._shape(points, faces[:, ::-1], hinge)[0]["dorsal_cos"] == pytest.approx(-1)


def test_root_exemption_requires_two_roots_and_never_applies_to_perch():
    np = pytest.importorskip("numpy")
    tree = SimpleNamespace(overlap=lambda other: [(0, 0), (0, 1)])
    mesh = (tree, np.eye(3), np.array([[0, 1, 2], [2, 0, 1]]), [True, False])
    hits, ignored = w._overlaps({"fore": mesh, "hind": mesh, w.BLADE: mesh})
    assert ignored == 1 and hits["fore / hind"]["triangles"] == [0, 1]
    assert sum(h["pairs"] for h in hits.values()) == 5


def test_mismatched_digest_and_existing_output_fail_before_loading_blender(tmp_path):
    source, out = tmp_path / "Scene.blend", tmp_path / "result.json"
    source.write_text("untrusted placeholder")
    with pytest.raises(ValueError, match="digest"):
        w.main([source, "0" * 64, out])
    assert not out.exists()
    out.write_text("previous take")
    with pytest.raises(ValueError, match="fresh"):
        w.main([source, w._digest(source), out])
    assert out.read_text() == "previous take"


def test_reopen_disables_scripts_and_does_not_publish_a_changed_take(tmp_path, monkeypatch):
    scene, out = tmp_path / "Scene.blend", tmp_path / "report.json"
    scene.write_text("synthetic")
    args = [scene, w._digest(scene), out]
    calls = []

    def reopen(**kwargs):
        calls.append(kwargs)
        return {"FINISHED"}

    ns = SimpleNamespace
    fake = ns(
        app=ns(background=True, version_string="test"),
        context=ns(preferences=ns(filepaths=ns(use_scripts_auto_execute=False))),
        data=ns(filepath=str(scene), libraries=[], texts=[]),
        ops=ns(wm=ns(open_mainfile=reopen)),
    )
    monkeypatch.setitem(sys.modules, "bpy", fake)
    monkeypatch.setattr(w, "inspect_scene", lambda: {"headline": {"pass": True, "checks": {}}})
    w.main(args)
    assert calls == [{"filepath": str(scene), "load_ui": False, "use_scripts": False}]
    assert json.loads(out.read_text())["scene_sha256"] == args[1]

    changed = tmp_path / "changed.json"
    monkeypatch.setattr(w, "inspect_scene", lambda: scene.write_text("replaced"))
    with pytest.raises(ValueError, match="changed"):
        w.main([scene, args[1], changed])
    assert not changed.exists()
