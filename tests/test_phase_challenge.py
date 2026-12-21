"""Exercise the phase worker on synthetic actions without importing Blender."""

import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.phase_challenge import CASES, build, displace


def test_challenge_coverage():
    assert list(CASES) == list("abcd")
    assert {project for project, _, _ in CASES.values()} == {"repair", "edit", "variation"}
    faults = []
    for project, wheel, offset in CASES.values():
        assert wheel in {"driver", "idler", "output"}
        assert project != "edit" or wheel != "idler"
        if offset:
            assert 0.28 <= abs(offset) <= 0.55
            faults.append(wheel)
    assert sorted(faults) == ["driver", "idler", "output"]


def _curve(path, index, values):
    points = [
        SimpleNamespace(
            co=[frame, value],
            handle_left=(frame - 0.25, value),
            handle_right=(frame + 0.25, value),
            interpolation="LINEAR",
        )
        for frame, value in enumerate(values, 1)
    ]
    return SimpleNamespace(
        data_path=path, array_index=index, keyframe_points=points, update=lambda: None
    )


class Wheel(dict):
    def __init__(self, spec):
        super().__init__(leo_wheel=spec["id"], teeth=spec["teeth"])
        self.rotation_euler = SimpleNamespace(z=0)
        # A tiny residual distinguishes translating the keys from rebuilding them.
        values = [spec["phase"] + spec["omega"] * i / 95 + 1e-7 for i in range(96)]
        self.z = _curve("rotation_euler", 2, values)
        action = SimpleNamespace(
            name=spec["id"], fcurves=[_curve("rotation_euler", 0, [0]), self.z]
        )
        self.animation_data = SimpleNamespace(action=action)


class Scene(dict):
    frame_start, frame_end, frame_current = 1, 96, 17

    def __init__(self, idler=True):
        specs = [
            {"id": "driver", "teeth": 18, "phase": 0.3, "omega": 9.0},
            {"id": "output", "teeth": 54, "phase": -0.2, "omega": -3.0},
        ]
        if idler:
            specs.insert(1, {"id": "idler", "teeth": 27, "phase": 0.12, "omega": -6.0})
        super().__init__(leo_source=json.dumps({"wheels": specs}), leo_source_hash="authored")
        self.objects = [Wheel(s) for s in specs]
        self.actions = [w.animation_data.action for w in self.objects]
        self.actions.append(SimpleNamespace(name="Key", fcurves=[_curve("energy", 0, [4])]))
        self.visited = []

    def frame_set(self, frame):
        self.visited.append(frame)
        self.frame_current = frame
        for wheel in self.objects:
            wheel.rotation_euler.z = wheel.z.keyframe_points[frame - 1].co[1]


def _keys(scene):
    return {
        (action.name, curve.data_path, curve.array_index): [
            (k.co[0], k.co[1], k.interpolation) for k in curve.keyframe_points
        ]
        for action in scene.actions
        for curve in action.fcurves
    }


def test_each_copy_preserves_authorship_and_only_translates_selected_keys(tmp_path):
    def save(*, filepath, copy, relative_remap):
        assert copy and not relative_remap
        Path(filepath).write_bytes(b"saved")
        return {"FINISHED"}

    for key, (project, name, offset) in CASES.items():
        scene = Scene(idler=project != "edit")
        metadata = dict(scene)
        expected = _keys(scene)
        wheel = next(w for w in scene.objects if w["leo_wheel"] == name)
        channel = (name, "rotation_euler", 2)
        delta = offset * 2 * math.pi / wheel["teeth"]
        expected[channel] = [(t, v + delta, mode) for t, v, mode in expected[channel]]
        dest = tmp_path / f"{key}.blend"
        app = SimpleNamespace(
            context=SimpleNamespace(scene=scene),
            data=SimpleNamespace(filepath=f"{project}.blend", actions=scene.actions),
            ops=SimpleNamespace(wm=SimpleNamespace(save_as_mainfile=save)),
        )
        build(app, key, dest)
        assert dest.read_bytes() == b"saved"
        assert _keys(scene) == expected
        assert dict(scene) == metadata
        assert scene.visited == [*range(1, 97), 17]
        with pytest.raises(ValueError, match="new .blend"):
            build(app, key, dest)
        assert _keys(scene) == expected


@pytest.mark.parametrize("problem", ["duplicate", "missing", "teeth", "key", "angle", "time"])
def test_rejects_inconsistent_train_before_edit(problem):
    scene = Scene()
    wheel = scene.objects[-1]
    points = wheel.z.keyframe_points
    if problem == "duplicate":
        scene.objects.append(wheel)
    elif problem == "missing":
        scene.objects.pop()
    elif problem == "teeth":
        wheel["teeth"] += 1
    elif problem == "key":
        points.pop()
    elif problem == "angle":
        points[52].co[1] += 0.01
    else:
        points[50].co[0] += 0.5
    before = _keys(scene)
    with pytest.raises(ValueError):
        displace(scene, scene.actions, "driver", 0.25)
    assert _keys(scene) == before


def test_detects_single_bad_evaluated_frame_and_restores_playhead():
    scene = Scene()
    evaluate = scene.frame_set

    def slip(frame):
        evaluate(frame)
        if frame == 73:
            scene.objects[-1].rotation_euler.z += 0.01

    scene.frame_set = slip
    with pytest.raises(ValueError, match="evaluated"):
        displace(scene, scene.actions, "driver", -0.2)
    assert scene.frame_current == 17


def test_detects_collateral_light_edit():
    scene = Scene()

    def change_light():
        scene.actions[-1].fcurves[0].keyframe_points[0].co[1] += 1

    scene.objects[0].z.update = change_light
    with pytest.raises(ValueError, match="unrelated"):
        displace(scene, scene.actions, "driver", 0.25)
