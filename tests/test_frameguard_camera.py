"""Exercise the Forge camera edit with tiny in-memory poses, without Blender."""

import hashlib
import json
import sys
from array import array
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from experiments import forge_audit
from experiments import frameguard_camera as guard
from experiments.gear_trial import REQUESTS
from leonardo.transmission import design


class Matrix(list):
    def __matmul__(self, other):
        return Matrix(
            [sum(a * b for a, b in zip(row, col, strict=True)) for col in zip(*other, strict=True)]
            for row in self
        )

    def normalized(self):
        return self

    def inverted(self):
        # Rigid pose inverse [R.T | -R.T eye].
        rows = [list(row[:3]) for row in list(zip(*self, strict=True))[:3]]
        for row in rows:
            row.append(-sum(row[i] * self[i][3] for i in range(3)))
        return Matrix([*rows, [0, 0, 0, 1]])


def projection(sx=0, sy=0):
    return Matrix([[2, 0, sx, 0], [0, 32 / 9, sy, 0], [0, 0, -1, -0.2], [0, 0, -1, 0]])


def pose(x, y, z, turned=False):
    if turned:  # Camera looks down world -X, image right points along -Z.
        return Matrix([[0, 0, 1, x], [0, 1, 0, y], [-1, 0, 0, z], [0, 0, 0, 1]])
    return Matrix([[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]])


@pytest.mark.parametrize("shift", [(0, 0), (0.15, -0.08)])
@pytest.mark.parametrize(
    "point, axis, side",
    [
        ((-2, 0, -2), "x", "left"),
        ((2, 0, -2), "x", "right"),
        ((0, -2, -2), "y", "bottom"),
        ((0, 2, -2), "y", "top"),
    ],
)
def test_support_is_tight_against_audit_projection(shift, point, axis, side):
    # A vertex farther from the axis but deeper must not set the bound.
    points = [(3, 3, -20), (0, 0, -0.5), point]
    p = projection(*shift)
    cam = NS(clip_start=0.1, clip_end=100)
    lower, hit, upper = guard.support(points, p, p, cam.clip_start, cam.clip_end)
    assert (hit["axis"], hit["side"], hit["vertex"]) == (axis, side, 2)
    assert upper == 80

    def margin(d):
        l, b, r, t = forge_audit.screen_bounds(points, p @ pose(0, 0, -d), cam)
        return min(l, b, 1 - r, 1 - t)

    assert margin(lower) == pytest.approx(0.035, abs=1e-12)
    assert margin(lower - 1e-6) < 0.035 < margin(lower + guard.PAD)


def test_clip_planes_and_invalid_input():
    p = projection()
    lower, hit, upper = guard.support([(0, 0, 1), (0, 0, -4)], p, p, 0.1, 5)
    assert lower == pytest.approx(1.1)
    assert hit["side"] == "near" and upper == 1
    with pytest.raises(ValueError, match="perspective"):
        guard.support([(0, 0, -1)], p, projection(1), 0.1, 5)
    with pytest.raises(ValueError, match="empty"):
        guard.support([], p, p, 0.1, 5)


class Vertices:
    reads = 0

    def __len__(self):
        return 2

    def foreach_get(self, attr, buf):
        assert attr == "co"
        self.reads += 1
        buf[:] = array("f", [0, 0, 0, 0.25, 0, 0])


class Wheel(dict):
    type = "MESH"
    modifiers = ()
    data = NS(shape_keys=None, animation_data=None)

    def __init__(self, name):
        super().__init__(leo_wheel=name)
        self.name = name + " mesh"
        self.evaluated = NS(data=NS(vertices=Vertices()))

    def evaluated_get(self, graph):
        return self.evaluated


def opened(tmp_path, monkeypatch, shot="edit"):
    monkeypatch.setattr(sys, "argv", ["blender", "--factory-startup", "--disable-autoexec", "--"])
    blend = tmp_path / (shot + ".blend")
    blend.write_bytes(b"original scene")
    plan = design(json.loads(REQUESTS.read_text())[shot])
    source = tmp_path / (shot + ".json")
    source.write_text(json.dumps(plan))
    props = {"leo_source_hash": guard.gear.digest(source), "forge_preset": "hero"}
    wheels = [Wheel(w["id"]) for w in plan["wheels"]]
    curves = []
    for axis in range(3):
        keys = [NS(co=[f, ((0, 0, 4) if f <= 48 else (4, 0, 0))[axis]]) for f in range(1, 97)]
        curves.append(
            NS(data_path="location", array_index=axis, keyframe_points=keys, update=lambda: None)
        )
    curves.append(NS(data_path="rotation_euler", keyframe_points=[NS(co=[1, 0.5])]))

    def calc(graph, **kwargs):
        assert kwargs == {"x": 1920, "y": 1080, "scale_x": 1, "scale_y": 1}
        return projection()

    camera = NS(
        name="Track",
        parent=None,
        constraints=[],
        data=NS(type="PERSP", lens=59, sensor_width=36, clip_start=0.1, clip_end=100),
        animation_data=NS(action=NS(fcurves=curves)),
        calc_matrix_camera=calc,
        evaluated_get=lambda graph: camera,
    )
    render = NS(
        resolution_x=1920,
        resolution_y=1080,
        resolution_percentage=100,
        pixel_aspect_x=1,
        pixel_aspect_y=1,
        use_border=False,
    )
    scene = NS(
        camera=camera,
        objects=wheels,
        render=render,
        get=props.get,
        frame_start=1,
        frame_end=96,
        frame_step=1,
    )

    def frame_set(frame, subframe=0):
        scene.frame_current = scene.frame_current_final = frame
        scene.frame_subframe = subframe
        eye = [c.keyframe_points[frame - 1].co[1] for c in curves[:3]]
        camera.matrix_world = pose(*eye, turned=frame > 48)
        for wheel in wheels:
            z = -3 if frame == 67 and wheel["leo_wheel"] == "output" else 0
            wheel.evaluated.matrix_world = pose(0, 0, z)

    scene.frame_set = frame_set
    frame_set(11, 0.25)

    def save(filepath, **kwargs):
        assert kwargs["copy"] and not kwargs["relative_remap"]
        Path(filepath).write_bytes(b"edited copy")
        return {"FINISHED"}

    bpy = NS(
        app=NS(background=True, version=(4, 5, 18), autoexec_fail=False),
        context=NS(
            scene=scene,
            evaluated_depsgraph_get=lambda: object(),
            preferences=NS(filepaths=NS(use_scripts_auto_execute=False)),
        ),
        data=NS(is_saved=True, filepath=str(blend)),
        ops=NS(wm=NS(save_as_mainfile=save)),
    )
    return bpy, source, tmp_path / "new.blend", tmp_path / "receipt.json"


@pytest.mark.parametrize("shot", ["original", "edit"])
def test_one_global_dolly_preserves_track_and_sources(tmp_path, monkeypatch, shot):
    bpy, source, destination, receipt = opened(tmp_path, monkeypatch, shot)
    scene = bpy.context.scene
    report = guard.run(bpy, source, destination, receipt)
    assert json.loads(receipt.read_bytes()) == report
    assert report["frames_checked"] == 96 and report["margin"] == 0.035
    assert report["resolution"] == [1920, 1080]
    hit = report["witness"]
    assert (hit["object"], hit["frame"], hit["vertex"]) == ("output mesh", 67, 1)
    assert (hit["axis"], hit["side"]) == ("x", "right")
    assert report["lower_bound"] == pytest.approx(6 / 0.93 - 3.75)
    distance = report["applied_dolly"]
    assert distance == report["lower_bound"] + 0.0001
    assert all(w.evaluated.data.vertices.reads == 1 for w in scene.objects)
    assert (scene.frame_current, scene.frame_subframe) == (11, 0.25)
    curves = scene.camera.animation_data.action.fcurves
    assert curves[-1].keyframe_points[0].co == [1, 0.5] and scene.camera.data.lens == 59
    for f in range(1, 97):
        scene.frame_set(f)
        expected = (0, 0, 4 + distance) if f <= 48 else (4 + distance, 0, 0)
        assert tuple(row[3] for row in scene.camera.matrix_world[:3]) == expected
    assert Path(bpy.data.filepath).read_bytes() == b"original scene"
    assert report["source_blend_sha256"] == hashlib.sha256(b"original scene").hexdigest()
    assert (
        report["destination_blend_sha256"] == hashlib.sha256(destination.read_bytes()).hexdigest()
    )
    assert report["plan_sha256"] == scene.get("leo_source_hash") == guard.gear.digest(source)


def test_refuse_overwrite_wrong_plan_and_impossible_clip(tmp_path, monkeypatch):
    bpy, source, destination, receipt = opened(tmp_path, monkeypatch)
    with pytest.raises(FileExistsError):
        guard.run(bpy, source, Path(bpy.data.filepath), receipt)
    with pytest.raises(FileExistsError):
        guard.run(bpy, source, destination, source)
    other = tmp_path / "other.json"
    other.write_bytes(source.read_bytes() + b" ")
    with pytest.raises(ValueError, match="source hash"):
        guard.run(bpy, other, destination, receipt)
    bpy.context.scene.camera.data.clip_end = 5
    with pytest.raises(ValueError, match="far clip"):
        guard.run(bpy, source, destination, receipt)
    assert not destination.exists() and not receipt.exists()


@pytest.mark.parametrize("missing", ["--factory-startup", "--disable-autoexec"])
def test_startup_flags_must_precede_separator(tmp_path, monkeypatch, missing):
    args = opened(tmp_path, monkeypatch)
    sys.argv.remove(missing)
    sys.argv.append(missing)
    with pytest.raises(ValueError, match="factory startup"):
        guard.run(*args)
    assert not args[2].exists() and not args[3].exists()


def test_already_inside_requires_no_forward_motion(tmp_path, monkeypatch):
    bpy, source, destination, receipt = opened(tmp_path, monkeypatch)
    scene = bpy.context.scene
    for curve in scene.camera.animation_data.action.fcurves[:3]:
        for point in curve.keyframe_points:
            point.co[1] *= 2
    report = guard.run(bpy, source, destination, receipt)
    assert report["witness"]["required_dolly"] < 0
    assert report["lower_bound"] == 0
    assert report["applied_dolly"] == guard.PAD
