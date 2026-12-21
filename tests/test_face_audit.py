import json
from math import hypot

import pytest

from leonardo import face_audit
from leonardo.fitting import solve


def _pair(parent, child, placement):
    return f"ground z {parent} oak\nfit a {child} teal onto z {placement}"


def _audit(brief):
    result = solve(brief)
    assert result["status"] == "verified"
    report = face_audit.inspect(brief, result)
    json.dumps(report, allow_nan=False)
    assert report["checked"] == 1
    return report


@pytest.mark.parametrize(
    "parent,child,placement,gap_mm",
    [
        ("sphere 40 40 40", "sphere 20 20 20", "top 3 4 0 0", 5),
        ("sphere 40 40 40", "box 20 20 20", "back -10 10 0 0", 0),
        ("box 40 40 40", "sphere 20 20 20", "front 23 24 0 0", 5),
        # Disk against disk, and a disk against a rectangle corner.
        ("cylinder 20 20 40", "cylinder 30 30 10", "top 15 20 0 0", 0),
        ("cylinder 20 20 40", "cylinder 30 30 10", "top 20 21 0 0", 4),
        ("box 20 40 40", "cylinder 20 10 10", "left 23 24 0 0", 0),
        ("box 20 40 40", "cylinder 10 20 10", "back 14 24 0 0", hypot(4, 4) - 5),
        # Side supports are line segments, including when the axis is shortest.
        ("cylinder 10 20 20", "sphere 10 10 10", "top 5 0 0 0", 0),
        ("cylinder 10 20 20", "sphere 10 10 10", "top 8 4 0 0", 5),
        ("cylinder 20 20 40", "cylinder 10 10 20", "right 2 5 0 0", 2),
        ("cylinder 40 20 20", "cylinder 10 30 10", "top 20 15 0 0", 0),
        ("cylinder 40 20 20", "cylinder 10 30 10", "top 23 19 0 0", 5),
        ("cylinder 40 20 20", "cylinder 10 10 30", "top 24 4 0 0", hypot(4, 4) - 5),
    ],
)
def test_ideal_supports(parent, child, placement, gap_mm):
    report = _audit(_pair(parent, child, placement))
    assert report["passed"] is (gap_mm == 0)
    if not gap_mm:
        assert report["gaps"] == []
        return
    assert [g["endpoint"] for g in report["gaps"]] == ["start", "end"]
    for gap in report["gaps"]:
        assert (gap["parent"], gap["child"], gap["face"]) == ("z", "a", placement.split()[0])
        assert gap["normal_gap_m"] == pytest.approx(0)
        assert gap["tangent_gap_m"] == pytest.approx(gap_mm / 1000)


@pytest.mark.parametrize(
    "travel,failed", [("0 0 11 0", "end"), ("11 0 -11 0", "start"), ("-10 0 20 0", None)]
)
def test_both_endpoints_and_inherited_motion(travel, failed):
    brief = f"""ground bed box 200 100 10 oak
fit stage cylinder 20 20 30 teal onto bed top -40 0 80 0
fit bead sphere 10 10 10 brass onto stage top {travel}"""
    result = solve(brief)
    result["decisions"].reverse()
    report = face_audit.inspect(brief, result)
    assert report["checked"] == 2
    assert report["passed"] is (failed is None)
    if failed:
        (gap,) = report["gaps"]
        assert (gap["parent"], gap["child"], gap["endpoint"]) == ("stage", "bead", failed)
        assert gap["tangent_gap_m"] == pytest.approx(0.001)


def test_selected_face_and_actual_signed_plane():
    brief = _pair("box 40 40 40", "box 10 10 10", "bottom|left * * 0 0")
    result = solve(brief)
    assert result["decisions"][1]["face"] == "left"
    assert face_audit.inspect(brief, result)["passed"]
    child = result["plan"]["parts"][0]
    child["start"][0] += 0.5e-9
    child["end"][0] += 2e-9
    report = face_audit.inspect(brief, result)
    assert not report["passed"]
    (gap,) = report["gaps"]
    assert gap["endpoint"] == "end"
    assert gap["normal_gap_m"] == pytest.approx(2e-9)
    assert gap["tangent_gap_m"] == 0
    child["start"][0] = 0.025  # Flush with the opposite face.
    assert len(face_audit.inspect(brief, result)["gaps"]) == 2


def test_bottom_face_overhang():
    brief = """ground base box 20 20 40 oak
fit arm box 100 20 10 teal onto base top 40 0 0 0
fit drop sphere 10 10 10 brass onto arm bottom 0 0 0 0"""
    assert face_audit.inspect(brief, solve(brief)) == {"passed": True, "checked": 2, "gaps": []}


def test_large_coordinates_cannot_hide_coincident_centres():
    brief = _pair("box 40 40 40", "box 10 10 10", "top 0 0 0 0")
    result = solve(brief)
    for part in result["plan"]["parts"]:
        part["end"][2] = 1e100
    assert not face_audit.inspect(brief, result)["passed"]


def test_tangent_tolerance_is_euclidean():
    brief = _pair("sphere 40 40 40", "sphere 20 20 20", "top 0 0 0 0")
    result = solve(brief)
    child = result["plan"]["parts"][0]
    child["start"][:2] = [0.6e-9, 0.8e-9]
    child["end"][:2] = [0.8e-9, 0.8e-9]
    report = face_audit.inspect(brief, result)
    assert not report["passed"]
    assert [gap["endpoint"] for gap in report["gaps"]] == ["end"]


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda r: r.update(status="infeasible"),
        lambda r: r.pop("plan"),
        lambda r: r["decisions"].pop(),
        lambda r: r["decisions"][1].update(id="z"),
        lambda r: r["decisions"][1].update(face="right"),
        lambda r: r["decisions"][1].update(offset_mm=[1, 0]),
        lambda r: r["plan"]["parts"][0].update(id="z"),
        lambda r: r["plan"]["parts"][0].update(shape="sphere"),
        lambda r: r["plan"]["parts"][0].update(size=[1, 1, 1]),
        lambda r: r["plan"]["parts"][0].update(start=[0, 0]),
        lambda r: r["plan"]["parts"][0].update(end=[False, 0, 0.045]),
        lambda r: r["plan"]["parts"][0].update(end=[float("nan"), 0, 0.045]),
        lambda r: r["plan"]["parts"][0].update(end=[0.001, 0, 0.045]),
    ],
)
def test_malformed_results_fail_closed(corrupt):
    brief = _pair("box 40 40 40", "box 10 10 10", "top 0 0 0 0")
    result = solve(brief)
    corrupt(result)
    report = face_audit.inspect(brief, result)
    assert not report["passed"] and report["checked"] == 0
    assert report["gaps"][0]["error"]
    json.dumps(report, allow_nan=False)


def test_malformed_brief_cannot_pass_vacuously():
    result = solve(_pair("box 40 40 40", "box 10 10 10", "top 0 0 0 0"))
    assert not face_audit.inspect("ground z box 40 40 40 oak", result)["passed"]
