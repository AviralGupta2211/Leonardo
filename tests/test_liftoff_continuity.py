"""Synthetic owners. No Blender installation, scene files or authoring code."""

import importlib
import json
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
c = importlib.import_module("experiments.liftoff.continuity")

IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
POINTS = {name: np.array([[0, 0, 0], [0.003, 0.004, 0]]) for name in c.RIGID}
HOME = {
    **{"world/" + n: IDENTITY for n in c.RIGID},
    **{"rotation/" + n: (1, 0, 0, 0) for n in c.JOINTS},
}
FIXED = {
    **{"world/" + name: IDENTITY for name in c.CUTS.values()},
    **{"lens/" + name: 50 for name in c.CUTS.values()},
}
BASE = c.Sample(FIXED, HOME, 200, 6, c.ORIGINAL)


def moved(sample, dx, name=c.BODY):
    matrix = list(IDENTITY)
    matrix[3] = dx
    return replace(sample, moving={**sample.moving, "world/" + name: tuple(matrix)})


def launched():
    sample = moved(BASE, 0.001)
    for leg in c.LEGS:
        sample.moving["rotation/" + leg + " • Femur"] = (1, 0.02, 0, 0)
    return sample


def owners(launch=None, optical=False):
    """Leave three changed frame centres. Use an asymmetric motion sample."""
    if launch is None:
        launch = launched()
    for f in range(1, 241):
        width = 0.23 if optical and f == 180 else c.ORIGINAL
        times, _ = c.probes(f, width)
        base = dict.fromkeys(times, BASE)
        take = {t: launch if 179 <= t <= 181 else BASE for t in times}
        if width != c.ORIGINAL:
            take[f] = replace(take[f], shutter=width, focus_mm=201, f_number=7)
        yield base, take


def test_common_times_precision_and_coverage():
    assert c.ORIGINAL == float(np.float32(0.42)) != 0.42
    seen = set()
    for frame in range(1, 241):
        times, edges = c.probes(frame, 0.23)
        assert times == sorted(set(times))
        assert seen.isdisjoint(times)
        seen.update(times)
        assert frame in times
        assert edges == {frame + x for x in (-c.ORIGINAL / 2, c.ORIGINAL / 2, -0.115, 0.115)}
        assert edges.issubset(times)
    assert {f + 0.5 for f in range(1, 240)}.issubset(seen)
    for edge in (168, 204):
        times, _ = c.probes(edge, c.ORIGINAL)
        assert {edge + i / 64 for i in range(-32, 33)}.issubset(times)
    for bad in (0, -0.2, math.nan, math.inf, 1):
        with pytest.raises(ValueError):
            c.probes(1, bad)


@pytest.mark.parametrize("optical", (False, True))
def test_authorized_motion_with_optional_optics(optical):
    result = c.judge(owners(optical=optical), POINTS)
    assert json.loads(json.dumps(result, allow_nan=False))["pass"] is True
    s = result["summary"]
    assert s["reuse_intervals"] == [[1, 167], [205, 240]]
    assert s["exterior"]["frames"] == 203
    assert s["exterior"]["equal"]
    assert s["exterior"]["peak_vertex_mm"] == 0
    assert s["changes_at_centres_or_edges"]["focus_mm_delta"] == ([180] if optical else [])
    assert s["body_centres"] == s["changed_centres_or_edges"] == [179, 180, 181]
    assert s["peak_vertex"]["vertex_mm"] == pytest.approx(1)
    assert s["peak_bridge"]["bridge_mm_per_frame"] == 0
    assert min(s["peak_local_turn_deg"].values()) > 2


def test_same_scene_optics_only_or_partial_articulation_cannot_pass():
    for sample in (BASE, replace(BASE, focus_mm=220), moved(BASE, 0.001)):
        report = c.judge(owners(sample), POINTS)
        assert not report["pass"]
        assert not report["summary"]["substantive"]
    sample = launched()
    sample.moving["rotation/Hind.L • Femur"] = (-1, 0, 0, 0)
    assert not c.judge(owners(sample), POINTS)["pass"]
    assert not c.judge(owners(moved(launched(), 0.000001)), POINTS)["pass"]


def test_world_motion_only_at_exterior_shutter_edges_and_joins():
    pairs = list(owners())
    for f, t in (
        (1, 1 - c.ORIGINAL / 2),
        (167, 167 + c.ORIGINAL / 2),
        (168, 168),
        (204, 204),
        (205, 205 - c.ORIGINAL / 2),
        (240, 240 + c.ORIGINAL / 2),
    ):
        pairs[f - 1][1][t] = moved(BASE, 1e-9, c.JOINTS[0])
    result = c.judge(pairs, POINTS)
    assert not result["pass"]
    assert not result["summary"]["exterior"]["equal"]
    assert result["summary"]["edge_only_frames"] == [1, 167, 205, 240]
    assert not result["summary"]["joins"][204]["equal_at_join"]
    assert result["summary"]["failed_frames"] == [1, 167, 168, 204, 205, 240]
    assert result["frames"][0]["samples"][0]["failures"] == ["world/" + c.JOINTS[0]]


def test_protected_channels_even_at_take_only_times_and_between_centres():
    pairs = list(owners(optical=True))
    protected = (
        "world/camera",
        "lens/camera",
        "energy/light",
        "vertices/leg",
        "weights/water",
        "rotation/wing",
        "optics/other camera",
    )
    for t in (180 - 0.115, 180 + c.ORIGINAL / 2, 180.375):
        sample = pairs[179][1][t]
        pairs[179][1][t] = replace(sample, fixed={**FIXED, **dict.fromkeys(protected, 2)})
    result = c.judge(pairs, POINTS)
    assert not result["pass"]
    assert result["summary"]["failed_frames"] == [180]
    failures = [s for s in result["frames"][179]["samples"] if s["failures"]]
    assert len(failures) == 3
    assert all(s["failures"] == sorted(protected) for s in failures)


def test_inactive_camera_aim_position_and_lens_protected_on_every_probe():
    pairs = list(owners())
    t = 181.125
    cam = c.CUTS[1]
    # Rotate 90 degrees around Y. Keep this camera off the active cut.
    matrix = (0, 0, 1, 0, 0, 1, 0, 0.003, -1, 0, 0, 0.004)
    fixed = {**FIXED, "world/" + cam: matrix, "lens/" + cam: 51}
    pairs[180][1][t] = replace(pairs[180][1][t], fixed=fixed)
    result = c.judge(pairs, POINTS)
    assert not result["pass"]
    assert result["summary"]["failed_frames"] == [181]
    assert result["summary"]["camera_max_errors"] == {
        "position_mm": pytest.approx(5),
        "axis_distance": pytest.approx(math.sqrt(2)),
        "lens_mm": 1,
    }


def test_centre_only_would_miss_first_pose_and_last_focus_change():
    pairs = list(owners())
    pairs[167][1][168 + c.ORIGINAL / 2] = moved(BASE, 1e-7)
    pairs[200][1][201 - c.ORIGINAL / 2] = replace(BASE, focus_mm=200.1)
    result = c.judge(pairs, POINTS)
    assert result["pass"]
    assert result["summary"]["edge_only_frames"] == [168, 201]
    assert result["summary"]["changes_at_centres_or_edges"]["focus_mm_delta"] == [201]
    assert result["summary"]["joins"][168]["equal_at_join"]


def test_static_render_error_and_shutter_leaks():
    result = c.judge(owners(), POINTS, ["cycles.samples"])
    assert not result["pass"]
    assert result["summary"]["settings_errors"] == ["cycles.samples"]
    pairs = list(owners())
    pairs[3][1][4] = replace(BASE, focus_mm=199)
    pairs[203][1][203.75] = replace(BASE, f_number=5)
    pairs[204][1][205 - c.ORIGINAL / 2] = replace(BASE, shutter=0.42)
    pairs[179][0][180] = replace(BASE, shutter=0.3)
    result = c.judge(pairs, POINTS)
    assert not result["pass"]
    assert result["summary"]["failed_frames"] == [4, 180, 204, 205]


def test_seam_reversal_fails_on_vector_speed_even_with_small_offsets():
    pairs = list(owners())
    for frame, sign in ((168, 1), (204, -1)):
        take = pairs[frame - 1][1]
        take[frame + sign / 64] = moved(BASE, 1e-6)
        take[frame + 2 * sign / 64] = moved(BASE, -1e-6)
    result = c.judge(pairs, POINTS)
    assert not result["pass"]
    assert result["summary"]["failed_frames"] == [168, 204]
    peak = result["summary"]["peak_bridge"]
    assert peak["bridge_mm_per_frame"] == pytest.approx(0.128)
    assert peak["bridge_part"] == c.BODY


def test_rotation_moves_real_points_with_stationary_pivot():
    # A half turn around Z moves the second vertex across a 10 mm diameter.
    delta = np.zeros((len(c.RIGID), 3, 4))
    delta[2, 0, 0] = delta[2, 1, 1] = -2
    assert c._surface(delta, POINTS) == (pytest.approx(10), c.RIGID[2])
    assert c._angle((1, 0, 0, 0), (-2, 0, 0, 0)) == 0
    assert c._angle((1, 0, 0, 0), (0, 1, 0, 0)) == pytest.approx(180)
    with pytest.raises(ValueError):
        c._angle((1, 0, 0, 0), (0, 0, 0, 0))


def test_incomplete_and_nonfinite_comparisons_fail_closed():
    pairs = list(owners())
    with pytest.raises(ValueError):
        c.judge(pairs[:-1], POINTS)
    del pairs[0][0][1 + c.ORIGINAL / 2]
    with pytest.raises(ValueError, match="samples"):
        c.judge(pairs, POINTS)
    with pytest.raises(ValueError, match="pose"):
        c._compare(180, BASE, moved(BASE, math.nan), POINTS, None)
    with pytest.raises(ValueError, match="exposure"):
        c._compare(180, BASE, replace(BASE, focus_mm=math.inf), POINTS, None)


def test_action_inventory_uses_the_bound_datablock_slot():
    def bag(slot):
        curve = SimpleNamespace(data_path=slot, array_index=0, mute=False)
        return SimpleNamespace(fcurves=[curve])

    strip = SimpleNamespace(channelbag=bag)
    action = SimpleNamespace(layers=[SimpleNamespace(strips=[strip])])

    def owner(slot):
        anim = SimpleNamespace(drivers=[], nla_tracks=[], action=action, action_slot=slot)
        return SimpleNamespace(animation_data=anim)

    assert c._bindings(owner("location")) == (("location", 0, False),)
    assert c._bindings(owner("lens")) == (("lens", 0, False),)


@pytest.fixture
def camera_scene():
    def raw(name, focus, lens):
        data = SimpleNamespace(
            is_evaluated=True,
            lens=lens,
            dof=SimpleNamespace(focus_distance=focus, aperture_fstop=6),
        )
        zero = (0, 0, 0)
        evaluated = SimpleNamespace(
            name=name,
            type="CAMERA",
            is_evaluated=True,
            data=data,
            matrix_world=np.eye(4),
            location=zero,
            rotation_mode="QUATERNION",
            rotation_quaternion=(1, 0, 0, 0),
            scale=(1, 1, 1),
            delta_scale=(1, 1, 1),
            delta_location=zero,
            delta_rotation_euler=zero,
            delta_rotation_quaternion=(1, 0, 0, 0),
            hide_render=False,
            visible_camera=True,
            visible_diffuse=True,
            visible_glossy=True,
            visible_transmission=True,
            visible_shadow=True,
            visible_volume_scatter=True,
        )
        return SimpleNamespace(
            name=name, data=SimpleNamespace(lens=999), evaluated_get=lambda graph: evaluated
        )

    off = raw(c.CUTS[1], 0.1, 52)
    departure = raw(c.CUTS[169], 0.25, 64)
    return SimpleNamespace(
        camera=off,
        objects=(off, departure),
        render=SimpleNamespace(motion_blur_shutter=c.ORIGINAL),
    )


def test_evaluated_camera_and_datablock_override_stale_source_values(camera_scene):
    scene = camera_scene
    off, departure = scene.objects
    s = c._sample(scene, object(), {}, set())
    assert s.focus_mm == 250
    assert s.fixed["optics/" + off.name] == (100, 6)
    assert s.fixed["lens/" + departure.name] == 64
    assert s.fixed["lens/" + off.name] == 52
    departure.evaluated_get(None).data.is_evaluated = False
    with pytest.raises(ValueError, match="evaluated optics"):
        c._sample(scene, object(), {}, set())


@pytest.mark.parametrize("name", (c.BLADE, "Perch | Rain lens 01", c.RUNOFF))
def test_static_origin_does_not_exempt_a_changed_water_or_blade_mesh(camera_scene, name):
    class Vertices(list):
        def foreach_get(self, key, dest):
            assert key == "co"
            dest[:] = np.asarray(self).ravel()

    raw, camera_scene.camera = camera_scene.objects
    mesh = raw.evaluated_get(None)
    mesh.type = "MESH"
    raw.name = mesh.name = name
    vertices = mesh.data.vertices = Vertices([[0, 0, 0], [0.005, 0, 0]])
    before = c._sample(camera_scene, object(), {}, set())
    vertices[1][2] = 1e-6
    after = c._sample(camera_scene, object(), {}, set())
    assert c._different(before.fixed, after.fixed) == ["vertices/" + name]
    vertices[0][0] = math.nan
    with pytest.raises(ValueError, match="vertices"):
        c._sample(camera_scene, object(), {}, set())


def test_subframe_roundoff_allowed_but_frame_snapping_fails(camera_scene):
    def frame_set(frame, subframe):
        camera_scene.frame_current_final = float(np.float32(frame + subframe))

    camera_scene.frame_set = frame_set
    bpy = SimpleNamespace(
        context=SimpleNamespace(scene=camera_scene, evaluated_depsgraph_get=object)
    )
    assert set(c._frame(bpy, 240, {}, set())) == set(c.probes(240, c.ORIGINAL)[0])
    camera_scene.frame_set = lambda frame, subframe: frame_set(frame, round(subframe))
    with pytest.raises(ValueError, match="evaluation time"):
        c._frame(bpy, 168, {}, set())


def test_owner_guards_reject_script_execution_and_unpacked_data(monkeypatch):
    opened = []
    prefs = SimpleNamespace(use_scripts_auto_execute=True)
    bpy = SimpleNamespace(
        app=SimpleNamespace(background=True),
        context=SimpleNamespace(preferences=SimpleNamespace(filepaths=prefs)),
        ops=SimpleNamespace(
            wm=SimpleNamespace(open_mainfile=lambda **kw: opened.append(kw) or {"FINISHED"})
        ),
        data=SimpleNamespace(
            filepath=SimpleNamespace(samefile=lambda path: True),
            libraries=[],
            texts=[],
            scenes=[object()],
            images=[SimpleNamespace(source="FILE", packed_file=None)],
        ),
    )
    monkeypatch.setattr(c, "Path", lambda path: path)
    with pytest.raises(ValueError, match="disable-autoexec"):
        c._open(bpy, "trusted.blend")
    assert opened == []
    prefs.use_scripts_auto_execute = False
    with pytest.raises(ValueError, match="packed"):
        c._open(bpy, "trusted.blend")
    assert opened == [{"filepath": "trusted.blend", "load_ui": False, "use_scripts": False}]


def test_hash_recheck_and_link_rejection_without_files(monkeypatch):
    owner = SimpleNamespace(name="owner", is_absolute=lambda: True, is_file=lambda: True)
    owner.resolve = lambda: owner
    digests = iter(["a" * 64, "b" * 64])
    monkeypatch.setattr(c, "_digest", lambda path: next(digests))
    pins = [(owner, "a" * 64)]
    c._verify(pins)
    with pytest.raises(ValueError, match="SHA256"):
        c._verify(pins)
    owner.resolve = lambda: "someone else"
    with pytest.raises(ValueError, match="physical"):
        c._verify(pins)


def test_only_one_specific_backlight_cue_may_change():
    def with_lamp(watts, sample=BASE):
        return replace(sample, fixed={**sample.fixed, c.SHAFT: watts})

    base = with_lamp(8.7)
    t = 195.375
    good = with_lamp(8.7 * 0.12)
    assert not c._compare(t, base, good, POINTS, None, flag=True)[0]["failures"]
    for other, instant, expected in [
        (good, t, False),
        (base, t, True),
        (good, 201, True),
        (with_lamp(2.5), t, True),
    ]:
        assert (
            c.SHAFT in c._compare(instant, base, other, POINTS, None, flag=expected)[0]["failures"]
        )
    assert c.flagged_power(191) == c.flagged_power(200) == 8.7
    assert c.flagged_power(193) == pytest.approx(8.7 * 0.56)
    assert c.flagged_power(198.0625) == pytest.approx(
        (c.flagged_power(198) + c.flagged_power(198.125)) / 2
    )
