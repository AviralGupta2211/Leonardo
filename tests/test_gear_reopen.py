"""Offline tests for the plan, measurements and read-only report contract."""

import hashlib
import json
import math
from types import SimpleNamespace

import pytest

from experiments import gear_reopen as verifier


def plan():
    # Intentionally unphysical polygons and motion. No gearing checks on reopen.
    driver = {
        "id": "driver",
        "teeth": 20,
        "center": [-0.4, 0],
        "phase": 0.25,
        "omega": math.tau,
        "profile": [[0.4, 0], [0, 0.4], [-0.4, 0]],
    }
    return {
        "module": 0.04,
        "turns": 1.0,
        "goal": {
            "ratio": [5, 2],
            "direction": "opposite",
            "max_width": 5.1,
            "max_height": 2.5,
            "min_driver": 18,
            "max_driver": 30,
        },
        "wheels": [driver, dict(driver, id="output", center=[0.4, 0], omega=7.0)],
    }


def test_plan_accepts_fault_and_idler():
    data = plan()
    assert verifier.read_plan(json.dumps(data)) == data
    data["wheels"].insert(1, dict(data["wheels"][0], id="idler"))
    data["goal"]["direction"] = "same"
    assert verifier.read_plan(json.dumps(data)) == data


@pytest.mark.parametrize(
    "change",
    [
        {"id": "output"},
        {"phase": math.inf},
        {"omega": True},
        {"center": [0, math.nan]},
        {"profile": [[0, 0], [1, 0], [1]]},
        {"teeth": 85},
    ],
)
def test_bad_wheel(change):
    data = plan()
    data["wheels"][0].update(change)
    with pytest.raises(verifier.Mismatch):
        verifier.read_plan(json.dumps(data))


class Mesh(dict):
    type = "MESH"
    data = SimpleNamespace(shape_keys=None)
    modifiers = (SimpleNamespace(type="WEIGHTED_NORMAL"),)


def test_tagged_wheels():
    wheels = plan()["wheels"]
    driver, output = Mesh(leo_wheel="driver"), Mesh(leo_wheel="output")
    scene = SimpleNamespace(objects=[Mesh(), output, driver])
    assert verifier.tagged_wheels(scene, wheels) == {"driver": driver, "output": output}
    for invalid in ([driver], [driver, driver, output], [output, Mesh(leo_wheel="other")]):
        with pytest.raises(verifier.Mismatch):
            verifier.tagged_wheels(SimpleNamespace(objects=invalid), wheels)
    driver.modifiers = (SimpleNamespace(type="BEVEL"),)
    with pytest.raises(verifier.Mismatch, match="modifier"):
        verifier.tagged_wheels(scene, wheels)


def pose(angle, x=-0.4):
    c, s = math.cos(angle), math.sin(angle)
    return [[c, -s, 0, x], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def test_order_and_measurement_from_actual_values():
    w = plan()["wheels"][0]
    xyz = verifier.expected_vertices(w["profile"])
    assert xyz == [
        (0.4, 0, 0),
        (0, 0.4, 0),
        (-0.4, 0, 0),
        (0.4, 0, 0.15),
        (0, 0.4, 0.15),
        (-0.4, 0, 0.15),
    ]
    xyz[0] = (0.4000001, 0, 0)
    first, last = 0.2500001, -6.03
    actual = verifier.measured_wheel(w, xyz[:3], pose(first, -0.4000001), first, last)
    assert actual == dict(
        w,
        center=[-0.4000001, 0],
        phase=first,
        omega=last - first,
        profile=[[0.4000001, 0], [0, 0.4], [-0.4, 0]],
    )


def test_all_frames_unwrapped_and_world_transform():
    w = plan()["wheels"][0]
    for f in range(1, 97):
        angle = 0.25 + (f - 1) / 95 * math.tau
        verifier.check_pose(w, f, angle, pose(angle))
    with pytest.raises(verifier.Mismatch, match="angle"):
        verifier.check_pose(w, 96, 0.25, pose(0.25))
    for i, j, bad in [(0, 3, -0.400002), (1, 1, math.nan), (2, 2, 0.9), (0, 1, 0)]:
        world = pose(0.25)
        world[i][j] = bad
        with pytest.raises(verifier.Mismatch, match="matrix_world"):
            verifier.check_pose(w, 1, 0.25, world)


def test_rig_motion_can_return_to_start():
    still = [(0, 0, 1)] * 3
    moving = [still[0], (1, 0, 1), still[0]]
    positions = {"camera": moving, "key": moving}
    report = {}
    verifier.check_motion(positions, [10, 11, 10], report)
    assert report == {"camera_motion": 1, "key_motion": 1, "key_energy_change": 1}
    for name in positions:
        with pytest.raises(verifier.Mismatch, match="stationary"):
            verifier.check_motion({**positions, name: still}, [10, 11, 10], {})
    with pytest.raises(verifier.Mismatch, match="energy"):
        verifier.check_motion(positions, [10, 10, 10], {})


def test_bound_fresh_outputs(tmp_path, monkeypatch):
    blend, source = tmp_path / "shot.blend", tmp_path / "plan.json"
    output = tmp_path / "report.json"
    sibling = tmp_path / "report.measured.json"
    blend.write_bytes(b"saved project")
    data = plan()
    data["goal"]["unused"] = str(tmp_path)
    source.write_text(json.dumps(data))
    bpy = SimpleNamespace(data=SimpleNamespace(is_saved=True, filepath=str(blend)))

    def fake_audit(bpy, parsed, report):
        report["frames_checked"] = 96
        return parsed

    monkeypatch.setattr(verifier, "audit", fake_audit)
    verifier.run(bpy, source, output)
    report = json.loads(output.read_text())
    assert report["passed"] and report["frames_checked"] == 96
    assert json.loads(sibling.read_text()) == plan()
    assert str(tmp_path) not in output.read_text() + sibling.read_text()
    for key, path in (("plan", source), ("blend", blend), ("measured", sibling)):
        assert report[key + "_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    before = output.read_bytes(), sibling.read_bytes()
    with pytest.raises(FileExistsError):
        verifier.run(bpy, source, output)
    assert before == (output.read_bytes(), sibling.read_bytes())
    output.unlink()
    with pytest.raises(FileExistsError):
        verifier.run(bpy, source, output)
    assert not output.exists() and sibling.read_bytes() == before[1]


def test_failure_leaks_no_paths_or_measurement(tmp_path):
    blend, source = tmp_path / "shot.blend", tmp_path / "plan.json"
    blend.write_bytes(b"saved project")
    output = tmp_path / "report.json"
    bpy = SimpleNamespace(data=SimpleNamespace(is_saved=True, filepath=str(blend)))
    verifier.run(bpy, source, output)
    report = json.loads(output.read_text())
    assert not report["passed"] and report["failures"]
    assert str(tmp_path) not in output.read_text()
    assert not output.with_suffix(".measured.json").exists()


def test_image_margin_in_image_units():
    assert verifier.image_margin(0.5, "driver") == 0.25
    assert verifier.image_margin(1.0, "driver") == 0
    assert verifier.image_margin(1.000018, "driver") == pytest.approx(-0.000009)
    for extent in (1.000022, math.inf, math.nan):
        with pytest.raises(verifier.Mismatch, match="framing"):
            verifier.image_margin(extent, "driver")


def test_visibility_requires_active_collection_and_render_flags():
    child = SimpleNamespace(
        exclude=False,
        holdout=False,
        indirect_only=False,
        collection=SimpleNamespace(name="wheels", hide_render=False),
        children=[],
    )
    parent = SimpleNamespace(
        exclude=False,
        holdout=False,
        indirect_only=False,
        collection=SimpleNamespace(name="root", hide_render=False),
        children=[child],
    )
    evaluated = SimpleNamespace(visible_camera=True, hide_render=False, is_holdout=False)
    wheel = SimpleNamespace(
        type="MESH",
        users_collection=[child.collection],
        visible_get=lambda: True,
        evaluated_get=lambda graph: evaluated,
    )
    assert verifier.visible(wheel, None, list(verifier.render_collections(parent))) is evaluated
    for obj, field in (
        (parent, "exclude"),
        (child, "indirect_only"),
        (parent.collection, "hide_render"),
        (evaluated, "hide_render"),
        (evaluated, "is_holdout"),
        (evaluated, "visible_camera"),
    ):
        previous = getattr(obj, field)
        setattr(obj, field, not previous)
        with pytest.raises(verifier.Mismatch, match="hidden"):
            verifier.visible(wheel, None, list(verifier.render_collections(parent)))
        setattr(obj, field, previous)
