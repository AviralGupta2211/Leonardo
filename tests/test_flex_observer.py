"""Independent, synthetic world observations. No builder or Blender required."""

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import mock_open

import pytest

from leonardo.studio import flex_observer as observer

SETTINGS = {
    "frame_start": 1,
    "frame_end": 96,
    "frame_step": 1,
    "fps": 24,
    "fps_base": 1,
    "frame_map_old": 100,
    "frame_map_new": 100,
}
RIM = [(x, y, 0.0) for x in (-0.65, 0, 0.65) for y in (-0.65, 0, 0.65) if x or y]


def geometry(bottom, depth, *, rim=RIM, extra=(), reference=None, radius=0.12):
    z = bottom + radius
    sphere = [
        (radius, 0, z),
        (-radius, 0, z),
        (0, radius, z),
        (0, -radius, z),
        (0, 0, z + radius),
        (0, 0, bottom),
    ]
    cloth = [*rim, (0, 0, -depth), *extra]
    return observer.measure_geometry((0, 0, z), sphere, cloth, range(len(rim)), reference)


@pytest.fixture
def shot():
    # Independent textbook free falls in a stationary frame, hand-sampled contact dips.
    scale = 9.81 / (2 * 24**2)
    samples = [(scale * (10**2 - t**2), 0) for t in range(10)]
    for half_duration, dip in [(7, 0.09), (4, 0.055)]:
        samples.extend((-d, d) for d in [0, dip * 0.7, dip, dip * 0.6, 0])
        samples.extend(
            (scale * (half_duration**2 - t**2), 0) for t in range(1 - half_duration, half_duration)
        )
    samples.extend((-d, d) for d in [0, 0.03, 0.04, 0.03])
    samples.extend([(-0.02, 0.02)] * (96 - len(samples)))
    rows = []
    for frame, (bottom, depth) in enumerate(samples, 1):
        row, _ = geometry(bottom, depth)
        row.update(frame=frame, time=(frame - 1) / 24, camera=[1, 2], camera_margin=0.05)
        rows.append(row)
    return rows


def rejected(shot, reason, settings=SETTINGS):
    result = observer.audit(shot, settings)
    assert result["status"] != "pass"
    assert any(reason in err for err in result["failures"]), result["failures"]


def test_complete_shot_and_measured_events(shot):
    result = observer.audit(shot, SETTINGS)
    assert result["status"] == "pass", result["failures"]
    assert result["failures"] == []
    assert result["limitations"]
    m = result["measurements"]
    assert [e["gravity_samples"] for e in m["flights"]] == [8, 11, 5]
    assert [e["dip_frame"] for e in m["contacts"]] == [13, 31, 43]
    assert m["max_clamp_error"] == 0
    assert m["max_penetration"] < 1e-9
    assert shot[-1]["depth"] == -shot[-1]["center_z"] == 0.02
    assert json.loads(json.dumps(result, allow_nan=False))["frames"][-1]["frame"] == 96


def test_off_axis_vertex_intersects_despite_center_tangency(shot):
    row, _ = geometry(0, 0, extra=[(0.06, 0, 0.04), (0.13, 0, 0.12)])
    assert row["gap"] == pytest.approx(0)
    assert row["samples_under_ball"] == 2
    assert row["penetration"] == pytest.approx(0.02)
    shot[10].update(row)
    rejected(shot, "penetration")


def test_clamp_tests_inward_lift_and_sliding_even_with_unchanged_corners(shot):
    _, reference = geometry(0, 0)
    for point in [(-0.63, 0, 0), (-0.65, 0, 0.02), (-0.65, 0.02, 0)]:
        rim = RIM.copy()
        rim[1] = point
        row, _ = geometry(0, 0, rim=rim, reference=reference)
        assert row["clamp_error"] == pytest.approx(0.02)
        shot[10].update(row)
        rejected(shot, "clamped")


def test_no_invented_center_or_missing_boundary():
    sphere = [(0, 0, 0), (0, 0, 0.24)]
    with pytest.raises(ValueError, match="center"):
        observer.measure_geometry((0, 0, 0.12), sphere, RIM, range(8))
    with pytest.raises(ValueError, match="boundary"):
        geometry(0, 0, rim=[])
    with pytest.raises(ValueError, match="Non-finite"):
        geometry(0, 0, extra=[(0.05, 0, math.nan)])


@pytest.mark.parametrize("index", [3, 20, 35])
def test_checks_gravity_in_each_free_flight(shot, index):
    row, _ = geometry(shot[index]["gap"] + 0.01, 0)
    shot[index].update(row)
    rejected(shot, "non-gravitational")


@pytest.mark.parametrize(
    ("index", "change", "reason"),
    [
        (40, {"time": 1}, "time"),
        (0, {"camera_margin": -0.01}, "clips"),
        (95, {"camera": [1, 2.01]}, "projection"),
        (14, {"ball": (0.02, 0, 0.12)}, "strays"),
        (1, {"gap": -0.3}, "pass-through"),
        (3, {"depth": 0.05}, "before first impact"),
        (95, {"depth": 0.0}, "shallow"),
        (95, {"gap": 0.02}, "supported rest"),
        (10, {"lowest_z": -0.44}, "ground"),
    ],
)
def test_single_bad_frame(shot, index, change, reason):
    shot[index].update(change)
    rejected(shot, reason)


def test_wrong_world_radius(shot):
    row, _ = geometry(0, 0, radius=0.1)
    shot[10].update(row)
    rejected(shot, "sphere")


def test_flat_support_cannot_claim_a_bounce(shot):
    for i in range(10, 15):
        shot[i].update(geometry(0, 0)[0])
    rejected(shot, "compression")


def test_second_rebound_cannot_be_higher_even_with_correct_gravity(shot):
    for i in range(33, 40):
        shot[i].update(geometry(shot[i]["gap"] + 0.4, 0)[0])
    rejected(shot, "lower airborne peaks")


def test_frozen_or_missing_data(shot):
    assert observer.audit([], SETTINGS)["status"] == "inconclusive"
    rejected(shot[:-1], "Incomplete")
    rejected(shot[:5] + shot[4:95], "unordered")
    for row in shot:
        row.update(geometry(-0.02, 0.02)[0])
    rejected(shot, "two separate rebounds")


@pytest.mark.parametrize(
    "changes", [{"fps_base": 1.001}, {"frame_map_old": 80}, {"frame_step": 2}, {"frame_end": 97}]
)
def test_wrong_timeline(shot, changes):
    rejected(shot, "24 fps", SETTINGS | changes)


def test_script_reports_missing_scene_evidence(monkeypatch):
    render = NS(**SETTINGS, resolution_x=640, resolution_y=360, resolution_percentage=100)
    scene = NS(**SETTINGS, render=render, objects={}, frame_set=lambda _: None)
    context = NS(scene=scene, evaluated_depsgraph_get=lambda: None)
    monkeypatch.setitem(sys.modules, "bpy", NS(context=context))
    monkeypatch.setattr(sys, "argv", ["script", "--", "observed.json"])
    output = mock_open()
    monkeypatch.setattr(Path, "open", output)
    observer.main()
    result = json.loads(output().write.call_args.args[0])
    assert result["status"] == "inconclusive"
    assert "Hero.Ball" in result["failures"][0]
    assert result["frames"] == []


def test_no_splice_at_contact_even_when_airborne_gravity_and_peak_order_hold(shot):
    for i in range(33, 40):
        shot[i].update(geometry(shot[i]["gap"] + 0.025, 0)[0])
    rejected(shot, "Discontinuous flight")


def test_no_teleport_while_in_contact(shot):
    shot[12].update(geometry(-0.37, 0.37)[0])
    rejected(shot, "frame-to-frame")


def test_deepest_dip_cannot_be_detached_from_the_ball(shot):
    shot[20].update(geometry(shot[20]["gap"], 0.25)[0])
    rejected(shot, "Unloaded fabric")


def test_short_flight_is_not_gravity_evidence(shot):
    for i in range(34, 40):
        shot[i].update(geometry(0, 0)[0])
    rejected(shot, "Insufficient")


@pytest.mark.parametrize("change", [{"gap": math.nan}, {"camera": []}, {"samples_under_ball": 0}])
def test_missing_or_corrupt_measurements_are_inconclusive(shot, change):
    shot[12].update(change)
    result = observer.audit(shot, SETTINGS)
    assert result["status"] == "inconclusive" and result["failures"]
    json.dumps(result, allow_nan=False)


def test_frustum_checks_extent_and_depth():
    center = (0, 0, 0, 1)
    assert observer._margin([center, (0, -1, 0, 2)]) == 0.25
    for point in [(1.1, 0, 0, 1), (0, 0, -2, 1), (0, 0, 2, 1), (0, 0, 0, -1)]:
        assert observer._margin([center, point]) < 0


def test_adapter_reads_evaluated_world_geometry_on_each_frame(shot, monkeypatch):
    class Transform:
        def __init__(self, z):
            self.translation = (0, 0, z)

        def __matmul__(self, point):
            x, y, z = point
            return (x, y, z + self.translation[2])

    class Loops:
        # Four triangles sharing a center vertex and four interior edges.
        def __init__(self):
            self.indices = {
                "vertex_index": (0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0, 4),
                "edge_index": (0, 5, 4, 1, 6, 5, 2, 7, 6, 3, 4, 7),
            }

        def __len__(self):
            return len(self.indices["vertex_index"])

        def foreach_get(self, field, target):
            for i, value in enumerate(self.indices[field]):
                target[i] = value

    def mesh(points, z):
        data = NS(
            vertices=[NS(co=p) for p in points],
            edges=[NS(vertices=(i, (i + 1) % 4)) for i in range(4)],
            polygons=[True],
            loops=Loops(),
        )
        return NS(
            data=data,
            type="MESH",
            matrix_world=Transform(z),
            hide_render=False,
            is_holdout=False,
            visible_camera=True,
        )

    def evaluated_ball(row):
        sphere = mesh(
            [(0.12, 0, 0), (-0.12, 0, 0), (0, 0.12, 0), (0, -0.12, 0), (0, 0, -0.12), (0, 0, 0.12)],
            row["ball"][2],
        )
        sphere.data.loops.indices = {"vertex_index": range(6)}
        return sphere

    def evaluated_cloth(row):
        points = [(x, y, 0.2) for x, y, _ in RIM if x and y]
        return mesh([*points, (0, 0, 0.2 - row["depth"])], -0.2)

    def frame_set(frame):
        scene.frame_current = scene.frame_current_final = frame

    def camera(scene, row, points):
        assert points[4][2] == pytest.approx(row["ball"][2] - 0.12)
        assert points[-1][2] == pytest.approx(-row["depth"])
        return row["camera"], row["camera_margin"]

    objects = {
        "Hero.Ball": NS(evaluated_get=evaluated_ball),
        "Hero.Fabric": NS(evaluated_get=evaluated_cloth),
    }
    render = NS(**SETTINGS, resolution_x=640, resolution_y=360, resolution_percentage=100)
    scene = NS(**SETTINGS, objects=objects, render=render, frame_set=frame_set)
    context = NS(scene=scene, evaluated_depsgraph_get=lambda: shot[scene.frame_current - 1])
    monkeypatch.setattr(observer, "_camera", camera)
    result = observer.inspect_scene(NS(context=context))
    assert result["status"] == "pass", result["failures"]
    assert len(result["frames"]) == 96
    assert result["frames"][-1]["time"] == 95 / 24
    assert result["frames"][12]["center_z"] == pytest.approx(-0.09)
