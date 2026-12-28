"""Synthetic plate, camera and shutter checks. No scene or Blender required."""

import importlib.util
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "experiments" / "liftoff" / "optics.py"
SPEC = importlib.util.spec_from_file_location("liftoff_optics", SOURCE)
optics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(optics)


def test_centred_exposure_and_constant_motion():
    offsets = optics.shutter_offsets(True, 0.42, "CENTER")
    assert offsets == pytest.approx((-0.21, -0.105, 0, 0.105, 0.21))
    # 50 px/frame, so 21 px open-to-close regardless of frame index.
    assert optics.motion([(30 * t, -40 * t) for t in offsets]) == pytest.approx((21, 21))
    assert optics.shutter_offsets(False, 0.42, "CENTER") == (0.0,)
    assert optics.motion([(21, 34)]) == (0, 0)
    with pytest.raises(ValueError):
        optics.shutter_offsets(True, 0.42, "START")


def test_reversal_and_gap_do_not_look_like_a_hold():
    assert optics.motion([(1, 1), (4, 5), (1, 1)]) == (10, 5)
    assert optics.motion([(1, 1), None, (1, 1)]) == (None, None)


def test_camera_projection_shift_depth_and_clipping():
    def plate(x, y, depth):
        return optics.project((x, y, -depth), (200, 100), 100, (90, 60), (2, 200))

    assert plate(10, 20, 100) == ([100, 40], 40, [])
    assert plate(10, 20, 50) == ([110, 20], 20, [])
    assert plate(110, 0, 100) == ([200, 60], 0, ["right"])
    assert plate(-100, 61, 100) == ([-10, -1], -10, ["left", "top"])
    assert plate(0, -40, 100)[2] == ["bottom"]
    assert plate(0, 0, 1)[2] == ["near"]
    assert plate(0, 0, 201)[2] == ["far"]
    assert plate(0, 0, -1) == (None, None, ["behind"])
    with pytest.raises(ValueError):
        plate(math.nan, 0, 100)


def test_pupil_diameter_at_two_depths_and_stop_change():
    # 50 mm f/5, focus at 1 m. At 0.5 m, a 10 mm pupil has converged to
    # 5 mm across. A 1000 px focal length maps each mm there to 2 px.
    assert optics.defocus_px(1000, 1000, 50, 5, 1000) == 0
    assert optics.defocus_px(500, 1000, 50, 5, 1000) == pytest.approx(10)
    assert optics.defocus_px(2000, 1000, 50, 5, 1000) == pytest.approx(5)
    assert optics.defocus_px(500, 1000, 50, 10, 1000) == pytest.approx(5)
    assert optics._blur({"dof": False}, 500) == 0
    assert optics._blur({"dof": True}, -1) is None
    for invalid in (0, -1, math.inf, math.nan):
        with pytest.raises(ValueError):
            optics.defocus_px(500, invalid, 50, 5, 1000)


def test_visible_area_counts_only_own_first_surfaces_inside_gate():
    spec = {"dof": True, "lens_mm": 50, "focus_mm": 1000, "f_stop": 5, "focal_px": 1000}

    # Crop to 90x90. An opaque foreground covers the first three 10 px columns.
    def ray(xy):
        assert 0 <= xy[0] < 90 and 0 <= xy[1] < 90
        return ("wing", 300) if xy[0] < 30 else ("eye", 500)

    visible = optics._area([-30, -10, 120, 90], (90, 90), ("face", "eye"), ray, spec)
    assert visible["visible_px2"] == 5400
    assert visible["surface_defocus_px"] == pytest.approx(10)
    absent = optics._area([20, -40, 70, -1], (90, 90), ("eye",), ray, spec)
    assert absent["box_margin_px"] == -40
    assert absent["visible_px2"] == 0
    assert absent["surface_defocus_px"] is None


def test_evaluated_mesh_bounds_include_disjoint_parts():
    np = pytest.importorskip("numpy")

    class Vertices(list):
        def foreach_get(self, key, array):
            assert key == "co"
            array[:] = np.asarray(self).ravel()

    def piece(x):
        obj = SimpleNamespace(data=SimpleNamespace(vertices=Vertices([(0, 0.5, 0), (0, -1, 0)])))
        obj.matrix_world = np.eye(4)
        obj.matrix_world[0, 3] = x
        return obj

    points = [piece(-1.5), piece(0.5)]
    assert optics._box(points, np.eye(4), [200, 100]) == [-50, 25, 150, 100]
    with pytest.raises(ValueError):
        optics._box(points, -np.eye(4), [200, 100])


def test_subframe_exit_and_occlusion_separate_from_missing_measurements():
    def sample(x, hit=None, outside=None):
        return {
            "head": {
                "xy_px": [x, 1],
                "world_mm": [x / 2, 0, 0],
                "hit": hit,
                "outside": outside or [],
                "margin_px": x,
                "defocus_px": 1,
            }
        }

    series = [sample(-1, outside=["left"]), sample(1, "Ommatidia.R"), sample(3, "wing")]
    track = optics._track(series, "head", {"xy_px": [0, 1], "world_mm": [0, 0, 0]})
    assert track["step_px"] == [1, 0] and track["step_mm"] == [0.5, 0, 0]
    assert track["first_hits"] == [None, "head", "wing"]
    assert track["outside"] == [[0, ["left"]]]
    assert track["min_margin_px"] == -1 and track["smear_path_px"] == 4
    assert track["shutter_world_path_mm"] == 2
    series[0] = {}
    missing = optics._track(series, "head", {})
    assert missing["outside"] == []
    assert missing["smear_path_px"] is None and missing["min_margin_px"] is None
    assert missing["max_defocus_px"] is None and missing["step_px"] is None


def test_relative_motion_subtracts_common_motion_in_each_space():
    tracks = {
        "leaf": {"xy_px": [100, 200], "world_mm": [1, 2, 3]},
        "thorax": {"xy_px": [120, 110], "world_mm": [2, 4, 13]},
    }
    first = optics._relative([tracks], {})
    assert first["xy_px"] == [20, -90] and first["world_mm"] == [1, 2, 10]
    assert first["step_px"] is None
    tracks["leaf"].update(xy_px=[105, 205], world_mm=[1, 4, 5])
    tracks["thorax"].update(xy_px=[125, 108], world_mm=[2, 6, 18])
    later = optics._relative([tracks], first)
    assert later["step_px"] == [0, -7] and later["step_mm"] == [0, 0, 3]


def test_camera_quaternion_sign_and_transient_subframe_cut():
    a = {
        "name": optics.CAMERA,
        "world_mm": (0, 0, 0),
        "wxyz": (1, 0, 0, 0),
        "lens_mm": 50,
        "focal_px": 1000,
        "principal_px": [50, 50],
        "focus_mm": 1000,
        "f_stop": 5,
    }
    b = dict(a, name="other", world_mm=(3, 4, 0), wxyz=(1, 0, 1, 0), lens_mm=52)
    c = dict(a, wxyz=(-1, 0, 0, 0))
    assert optics.camera_step(a, c)["rotation_deg"] == 0
    result = optics._continuity({0: a, 0.25: b, 1: c})
    gap = optics._continuity({0: a, 0.25: None, 1: b})
    assert gap["switches"] == [] and gap["peak_abs_per_frame"] == {}
    assert len(result["switches"]) == 2
    assert result["unexpected_times"] == [0.25]
    rates = result["peak_abs_per_frame"]
    assert rates["travel_mm"] == [20, 0, 0.25]
    assert rates["rotation_deg"] == pytest.approx([360, 0, 0.25])
    assert rates["lens_mm"] == [8, 0, 0.25]


def test_launch_extrema_are_windowed_but_outside_is_shot_wide():
    def row(f, value):
        track = {"smear_path_px": value, "visible_px2": 100 - value, "outside": value > 5}
        return {"frame": f, "tracks": dict.fromkeys(optics.PARTS, track)}

    result = optics._summary([row(180, 12), row(181, 2), row(190, 6), row(191, 15)])
    assert result["launch"]["head"] == {"smear_path_px": [6, 190], "visible_px2": [94, 190]}
    assert result["outside_frames"]["head"] == [180, 190, 191]


def test_reject_existing_output_or_wrong_digest_before_importing_blender(monkeypatch):
    monkeypatch.setattr(Path, "is_file", lambda self: True)
    monkeypatch.setattr(Path, "is_symlink", lambda self: False)
    monkeypatch.setattr(optics.os.path, "lexists", lambda _: True)
    args = ["/synthetic.blend", "a" * 64, "/new.json"]
    with pytest.raises(ValueError, match="fresh"):
        optics.main(args)
    monkeypatch.setattr(optics.os.path, "lexists", lambda _: False)
    monkeypatch.setattr(optics, "_digest", lambda _: "b" * 64)
    with pytest.raises(ValueError, match="SHA256"):
        optics.main(args)


def test_common_camera_pan_cancels_through_shutter_and_half_path_is_resampled():
    samples = []
    for i in (-2, -1, 0, 1, 2):
        shift = [3 * i, 2 * i]
        body = {
            "xy_px": [3 * i + 1, 2 * i - i**2],
            "world_mm": [1, 0, 10 + i**2],
            "box_px": [-1, 0, 9, 10],
            "box_margin_px": -1,
            "visible_px2": 70 - i,
        }
        leaf = {"xy_px": shift, "world_mm": [0, 0, 0]}
        samples.append({"thorax": body, "leaf": leaf})
    relative = optics._relative(samples, {})
    assert relative["shutter_path_px"] == 8
    assert relative["shutter_path_mm"] == 8
    assert relative["shutter_delta_px"] == [0, 0]
    assert relative["shutter_delta_mm"] == [0, 0, 0]
    track = optics._track(samples, "thorax", {})
    assert track["central_half_path_px"] == pytest.approx(math.hypot(3, 3) + math.hypot(3, 1))
    assert track["central_half_path_px"] != pytest.approx(track["smear_path_px"] / 2)
    assert track["smear_over_height"] == pytest.approx(track["smear_path_px"] / 10)
    assert track["min_visible_px2"] == 68 and track["visible_px2"] == 70
    row = {"frame": 181, "tracks": dict.fromkeys(optics.PARTS, track)}
    summary = optics._summary([row])
    assert summary["body_crop_frames"]["thorax"] == [181]
    assert summary["outside_frames"]["thorax"] == []


def test_fixed_tip_uses_deformed_vertices_and_refuses_a_changed_count():
    np = pytest.importorskip("numpy")
    base = SimpleNamespace(
        vertices=[SimpleNamespace(co=SimpleNamespace(x=x)) for x in (-4, -3, -2, 2, 3, 4)],
        loop_triangles=[SimpleNamespace(vertices=t) for t in [(0, 1, 2), (3, 4, 5)]],
    )
    mesh = SimpleNamespace(
        original=SimpleNamespace(data=base),
        data=SimpleNamespace(
            vertices=[SimpleNamespace(co=np.array([v.co.x, 1, 0])) for v in base.vertices]
        ),
        matrix_world=np.eye(3),
    )
    anchors = {}
    assert optics._anchor(mesh, "tip_L", anchors) == pytest.approx([-3, 1, 0])
    assert optics._anchor(mesh, "tip_R", anchors) == pytest.approx([3, 1, 0])
    mesh.data.vertices[0].co = np.array([20, 1, 3])
    assert optics._anchor(mesh, "tip_L", anchors) == pytest.approx([5, 1, 1])
    mesh.data.vertices.pop()
    with pytest.raises(ValueError, match="topology"):
        optics._anchor(mesh, "tip_L", anchors)


def test_shot_sampling_reads_animated_shutter_and_factory_frame_clock(monkeypatch):
    render = SimpleNamespace(
        use_border=False,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
        frame_map_old=1,
        frame_map_new=1,
        resolution_percentage=50,
        resolution_x=800,
        resolution_y=400,
        fps=24,
        fps_base=1,
        motion_blur_position="CENTER",
        use_motion_blur=True,
    )

    def frame_set(frame, subframe=0.0):
        assert isinstance(frame, int) and 0 <= subframe < 1
        scene.t = frame + subframe
        render.motion_blur_shutter = 0.2 if scene.t < 181 else 0.4

    scene = SimpleNamespace(render=render, cycles=SimpleNamespace(), frame_set=frame_set)
    context = SimpleNamespace(scene=scene, evaluated_depsgraph_get=lambda: None)
    monkeypatch.setitem(optics.sys.modules, "bpy", SimpleNamespace(context=context))
    times = []

    def sample(scene, graph, gate, anchors, t, gaps):
        assert scene.t == t
        times.append(t)
        camera = {
            "name": optics.CAMERA,
            "world_mm": [t, 0, 0],
            "wxyz": [1, 0, 0, 0],
            "lens_mm": 36,
            "focus_mm": 200,
            "f_stop": 4,
            "principal_px": [200, 100],
            "focal_px": 400,
        }
        tracks = {
            name: {"world_mm": [t, 0, 0], "xy_px": [t, 100], "hit": parts[0]}
            for name, parts in optics.PARTS.items()
        }
        return camera, tracks

    monkeypatch.setattr(optics, "_sample", sample)
    result = optics.inspect_scene()
    rows = result["frames"]
    assert result["summary"]["gate_px"] == [400, 200]
    assert result["summary"]["samples"] == len(times) == 165
    assert [row["frame"] for row in rows] == list(range(172, 205))
    assert times[:5] == pytest.approx([171.9, 171.95, 172, 172.05, 172.1])
    assert times[-5:] == pytest.approx([203.8, 203.9, 204, 204.1, 204.2])
    assert rows[8]["tracks"]["thorax"]["smear_path_px"] == pytest.approx(0.2)
    assert rows[9]["tracks"]["thorax"]["smear_path_px"] == pytest.approx(0.4)
    assert rows[9]["tracks"]["head"]["step_px"] == [1, 0]
    assert rows[9]["thorax_minus_leaf"]["shutter_path_px"] == 0
