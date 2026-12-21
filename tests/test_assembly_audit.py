"""Synthetic measurements only. No Blender, compiler or shot data."""

import json
import math
import sys

import pytest

from experiments import assembly_audit as audit


@pytest.fixture
def shot():
    part = {
        "id": "slider",
        "shape": "box",
        "size": [2, 1, 1],
        "start": [0, 0, 0.5],
        "end": [1, 0, 0.5],
        "finish": "oak",
    }
    rows = []
    for i in range(96):
        t = i / 95
        x = 3 * t**2 - 2 * t**3
        rows.append(
            {
                "frame": i + 1,
                "camera": [0, -4, 1],
                "light": [t, -1, 2],
                "energy": 100,
                "parts": [
                    {
                        "id": "slider",
                        "materials": ["Oak satin"],
                        "lo": [x - 1, -0.5, 0],
                        "hi": [x + 1, 0.5, 1],
                        "margin": 0.05,
                    }
                ],
            }
        )
    return {"parts": [part]}, rows


def test_summary_and_round_trip_motion(shot):
    plan, rows = shot
    rows[60]["camera"][2] += 0.25
    rows[60]["light"][0] = 2
    rows[-1]["light"] = rows[0]["light"]
    rows[17]["parts"][0]["margin"] = 0.01
    report = audit.validate(plan, iter(rows))
    assert report["passed"], report
    assert report["frames_checked"] == 96
    assert report["materials"] == {"slider": ["Oak satin"]}
    assert report["max_bounds_error_m"] < 1e-12
    assert report["min_image_margin_fraction"] == 0.01
    assert report["max_light_displacement_m"] == 2
    assert report["max_camera_displacement_m"] == 0.25
    json.dumps(report, allow_nan=False)


def test_fixed_camera_and_single_face_tolerance(shot):
    plan, rows = shot
    mesh = rows[70]["parts"][0]
    mesh["hi"][1] += 0.00009
    report = audit.validate(plan, rows)
    assert report["passed"]
    assert report["max_camera_displacement_m"] == 0
    assert report["max_bounds_error_m"] == pytest.approx(0.00009)
    mesh["hi"][1] += 0.00002
    assert not audit.validate(plan, rows)["passed"]


def test_intermediate_linear_pose_fails(shot):
    plan, rows = shot
    mesh = rows[20]["parts"][0]
    mesh["lo"][0], mesh["hi"][0] = 20 / 95 - 1, 20 / 95 + 1
    report = audit.validate(plan, rows)
    assert not report["passed"]
    assert report["frames_checked"] == 20


def test_floor_independent_of_plan_match(shot):
    plan, rows = shot
    part = plan["parts"][0]
    part["start"][2] = part["end"][2] = 0.6
    for row in rows:
        mesh = row["parts"][0]
        mesh["lo"][2], mesh["hi"][2] = 0.1, 1.1
    assert "floor contact" in audit.validate(plan, rows)["failures"]


def test_frame_coverage_and_light_motion(shot):
    plan, rows = shot
    for invalid in ([], rows[:-1], rows[::-1], rows + [rows[-1]], rows[:8] + rows[7:95]):
        assert not audit.validate(plan, invalid)["passed"]
    for row in rows:
        row["light"] = [1, 2, 3]
    assert "stationary softbox" in audit.validate(plan, rows)["failures"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("frame", True),
        ("energy", 0),
        ("energy", math.inf),
        ("camera", [0, 1]),
        ("light", [True, 0, 1]),
        ("parts", []),
        ("parts", None),
    ],
)
def test_bad_frame(shot, field, value):
    plan, rows = shot
    rows[0][field] = value
    assert not audit.validate(plan, rows)["passed"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("lo", [math.nan, 0, 0]),
        ("hi", [1, 0.5, True]),
        ("hi", [1, 0, 1, 2]),
        ("margin", -0.001),
        ("margin", math.nan),
        ("id", "extra"),
        ("materials", []),
        ("materials", [None]),
        ("materials", ["/private/example"]),
    ],
)
def test_bad_mesh(shot, field, value):
    plan, rows = shot
    rows[13]["parts"][0][field] = value
    report = audit.validate(plan, rows)
    assert not report["passed"]
    assert "private" not in json.dumps(report, allow_nan=False)


def test_duplicate_ids(shot):
    plan, rows = shot
    assert not audit.validate({"parts": plan["parts"] * 2}, rows)["passed"]
    rows[7]["parts"] *= 2
    assert not audit.validate(plan, rows)["passed"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("start", [False, 0, 0.5]),
        ("end", [math.inf, 0, 0.5]),
        ("size", [2, 1, 0]),
        ("shape", "sphere"),
        ("finish", ""),
        ("id", []),
        ("size", [10**400, 1, 1]),
    ],
)
def test_bad_plan(shot, field, value):
    plan, rows = shot
    plan["parts"][0][field] = value
    assert not audit.validate(plan, rows)["passed"]


@pytest.mark.parametrize("source", ['{"parts": [], "parts": []}', '"/private/example"', "{"])
def test_cli_writes_safe_failure_before_raising(monkeypatch, tmp_path, source):
    plan, report = tmp_path / "plan.json", tmp_path / "report.json"
    plan.write_text(source)
    monkeypatch.setattr(sys, "argv", ["blender", "--", str(plan), str(report)])
    with pytest.raises(RuntimeError):
        audit.main()
    assert not json.loads(report.read_text())["passed"]
    assert "private" not in report.read_text()


def test_multiple_parts_matched_by_id_with_one_on_floor(shot):
    plan, rows = shot
    plan["parts"].append(dict(plan["parts"][0], id="shelf", start=[0, 0, 1.5], end=[0, 0, 1.5]))
    for row in rows:
        row["parts"].insert(
            0,
            {
                "id": "shelf",
                "lo": [-1, -0.5, 1],
                "hi": [1, 0.5, 2],
                "margin": 0.04,
                "materials": ["Pale oak"],
            },
        )
    report = audit.validate(plan, rows)
    assert report["passed"]
    assert report["part_count"] == 2
    assert report["materials"]["shelf"] == ["Pale oak"]
    rows[-1]["parts"].pop()
    assert not audit.validate(plan, rows)["passed"]
