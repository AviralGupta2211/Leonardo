"""Offline contract tests for the Blender audit, without importing bpy."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from experiments import tandem_truth as truth


def test_half_open_edges_and_guard():
    band = {"max": 24, "edge": 4, "retained": 3}
    row = {"frame": 37, "rect": [0, 32, 1600, 1080], "guard": {"top": band, "right": band}}
    bounds = truth.pixels([(0, 50, 1587.99, 1040), (100, 44, 1500, 1079.2)])
    assert bounds == [0, 44, 1588, 1080]
    assert truth.coverage(row, bounds, False) == [0, 12, 12, 0]
    for box in [(0, 44, 1588, 100), (-0.1, 44, 90, 100), (0, 43.99, 90, 100), (0, 44, 90, 1080)]:
        with pytest.raises(ValueError, match="protected film"):
            truth.coverage(row, truth.pixels([box]), False)
    with pytest.raises(ValueError, match="cropped native"):
        truth.coverage(row, bounds, True)
    with pytest.raises(ValueError, match="guard inventory"):
        truth.coverage({**row, "guard": {"top": band}}, bounds, False)


def test_last_pose_checks_evaluated_shaft():
    spec = {"id": "driver", "teeth": 24, "phase": 0, "omega": 0, "center": [0, 0]}
    identity = [[int(i == j) for i in range(4)] for j in range(4)]
    wheel = SimpleNamespace(
        get={"leo_wheel": "driver", "teeth": 24}.get,
        rotation_mode="XYZ",
        rotation_euler=SimpleNamespace(z=0),
        matrix_world=identity,
    )
    shaft = SimpleNamespace(name="driver | Shaft", parent=wheel, matrix_world=identity)
    samples = {"driver": b"wheel", shaft.name: b"shaft"}
    args = (
        [spec],
        {"driver": wheel, shaft.name: shaft},
        samples,
        {"driver": (b"wheel", b"shaft")},
        {"driver": {"max_angle_error": 0}},
        96,
    )
    truth.check_train(*args)
    samples[shaft.name] = b"changed"
    with pytest.raises(ValueError, match="changing geometry"):
        truth.check_train(*args)
    shaft.matrix_world = [row.copy() for row in identity]
    shaft.matrix_world[0][3] = 0.001
    with pytest.raises(ValueError, match="matrix_world"):
        truth.check_train(*args)
    shaft.parent = None
    with pytest.raises(ValueError, match="assembly"):
        truth.check_train(*args)


@pytest.mark.parametrize("part", truth.PARTS)
def test_paired_reports(part):
    native = {
        "route": "native",
        "shot": "edit",
        "passed": True,
        "frames_checked": 96,
        "frames": [
            {"frame": f, "meshes": 20, "vertices": 85292, "bounds": [12, 14, 100, 400]}
            for f in range(1, 97)
        ],
        "shafts": {
            k: {
                "radius": 1,
                "bore_radius": 1.5,
                "radial_clearance": 0.5,
                "max_angle_error": 0,
                "z_min": -1,
                "z_max": 1,
            }
            for k in ("driver", "output")
        },
        "binding": {"delivery": "a", "audit_script": "worker"},
        "fingerprint": dict.fromkeys(truth.PARTS, "abc"),
    }
    tandem = {**native, "route": "tandem", "binding": {**native["binding"], "delivery": "b"}}
    assert truth.compare(native, tandem) == native["fingerprint"]
    changed = deepcopy(tandem)
    del changed["shafts"]
    with pytest.raises(ValueError, match="shafts"):
        truth.compare(native, changed)
    for key in ("meshes", "vertices", "bounds"):
        changed = deepcopy(tandem)
        changed["frames"][-1][key] = [112, 14, 200, 400] if key == "bounds" else 1
        with pytest.raises(ValueError, match="vertex support"):
            truth.compare(native, changed)
    changed = deepcopy(tandem)
    bad = deepcopy(native)
    for r in (bad, changed):
        r["shafts"]["driver"]["radial_clearance"] = -0.1
    with pytest.raises(ValueError, match="invalid shaft"):
        truth.compare(bad, changed)
    for bounds in ([200, 14, 112, 400], [112, 400, 200, 14], [0, 0, 1921, 1080]):
        bad, changed = deepcopy(native), deepcopy(tandem)
        for r in (bad, changed):
            r["frames"][-1]["bounds"] = bounds
        with pytest.raises(ValueError, match="invalid vertex bounds"):
            truth.compare(bad, changed)
    tandem["fingerprint"] = {**native["fingerprint"], part: "def"}
    with pytest.raises(ValueError, match="different " + part):
        truth.compare(native, tandem)
