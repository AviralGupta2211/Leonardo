import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "experiments" / "tilt_texture.cpp"
BUDGETS = {"ordinary": (64, 0), "dense": (256, 0), "center": (64, 1), "center_2x2": (64, 4)}
BUDGETS.update(affine=(64, 1), quadratic=(64, 1), quadratic_16=(16, 1))
TIMINGS = ("control_ns", "ray_ns", "total_ns", "relative_to_ordinary")


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("needs a C++17 compiler")
    folder = tmp_path_factory.mktemp("tilt_texture")
    exe = folder / "tilt_texture"
    subprocess.run(
        [compiler, "-std=c++17", "-O2", str(SOURCE), "-o", str(exe)], cwd=folder, check=True
    )
    return exe


def run_small(binary):
    return json.loads(subprocess.check_output([binary, "--test"], cwd=binary.parent, timeout=30))


@pytest.fixture(scope="module")
def report(binary):
    return run_small(binary)


def test_public_cases_and_costs(report):
    assert report["mode"] == "test"
    assert report["fine_side"] == 2 * report["coarse_side"] == 96
    assert report["poses_per_track"] == 6
    assert report["repeats"] == 24
    fields = ("constant", "smooth", "stripes")
    assert len(report["cases"]) == 9
    assert {(c["track"], c["texture"]) for c in report["cases"]} == {
        (i, name) for i in range(3) for name in fields
    }
    seeds = set()
    trials = report["poses_per_track"] * report["repeats"]
    for case in report["cases"]:
        assert 0 < case["reference_mean"] < 1
        assert 0 < case["grid_rms_gap"] <= case["grid_max_gap"] < 0.002
        methods = case["methods"]
        assert methods.keys() == BUDGETS.keys()
        for name, (rays, calls) in BUDGETS.items():
            row = methods[name]
            assert all(math.isfinite(x) for x in row.values())
            assert row["seed"] not in seeds
            seeds.add(row["seed"])
            assert (row["rays"], row["flux_calls"]) == (rays, calls)
            assert row["ray_ns"] > 0
            assert row["control_ns"] > 0 if calls else row["control_ns"] == 0
            assert row["total_ns"] == pytest.approx(row["control_ns"] + row["ray_ns"])
            ratio = row["total_ns"] / methods["ordinary"]["total_ns"]
            assert row["relative_to_ordinary"] == pytest.approx(ratio)
            assert row["mean_error"] == pytest.approx(row["mean"] - case["reference_mean"])
            assert row["mean_se"] == pytest.approx(row["within_pose_sd"] / math.sqrt(trials))
            assert abs(row["mean_error"]) <= row["rmse"] <= row["max_abs_error"]
            # A regression check for these fixed streams, not a bound on quadrature error.
            assert abs(row["mean_error"]) < 5 * row["mean_se"] + case["grid_rms_gap"]
            assert 0 <= row["negative_count"] <= trials
            assert (row["negative_count"] > 0) == (row["minimum"] < 0)
            if not calls:
                assert row["minimum"] >= 0


def test_constant_cancels_and_cells_partition_light(report):
    for case in report["cases"]:
        if case["texture"] != "constant":
            continue
        methods = case["methods"]
        full, cells = methods["center"], methods["center_2x2"]
        for row in (full, cells, methods["affine"], methods["quadratic"], methods["quadratic_16"]):
            assert row["within_pose_sd"] == 0
            assert row["max_abs_error"] < 0.001
        for key in ("mean", "minimum", "rmse", "max_abs_error"):
            assert full[key] == pytest.approx(cells[key], abs=1e-12)
        assert methods["ordinary"]["within_pose_sd"] > 0


def test_texture_dependent_variance_and_signed_outliers(report):
    negatives = 0
    for case in report["cases"]:
        methods = case["methods"]
        if case["texture"] == "smooth":
            ordinary_sd = methods["ordinary"]["within_pose_sd"]
            assert 0 < methods["center_2x2"]["within_pose_sd"] < ordinary_sd
        if case["texture"] == "stripes":
            negatives += sum(methods[k]["negative_count"] for k in ("center", "center_2x2"))
    assert negatives > 0


def test_reproducible_except_timing(binary, report):
    def measurements(data):
        return [
            {k: v for k, v in row.items() if k not in TIMINGS}
            for case in data["cases"]
            for row in case["methods"].values()
        ]

    assert measurements(report) == measurements(run_small(binary))


def test_unknown_option(binary):
    invalid = subprocess.run(
        [binary, "--unknown"], cwd=binary.parent, capture_output=True, check=False
    )
    assert invalid.returncode != 0 and not invalid.stdout


@pytest.mark.skipif(not shutil.which("c++"), reason="needs C++17")
def test_quadratic_predictor_and_reverse_winding(tmp_path):
    target = tmp_path / "bilinear"
    path = Path(__file__).with_name("tilt_bilinear.cpp")
    subprocess.run(["c++", "-std=c++17", str(path), "-o", str(target)], check=True)
    subprocess.run([target], check=True)
