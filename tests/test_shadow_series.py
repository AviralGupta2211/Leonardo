import json
import shutil
import subprocess
from pathlib import Path

import pytest

from experiments.shadow_series import aggregate


def test_report_uses_faster_pair_control():
    row = {
        "frames": 96,
        "track": 0,
        "width": 640,
        "height": 360,
        "pair_s": 0.15,
        "axis_s": 0.05,
        "sweep_s": 1.5,
        "max_abs_error": 1e-13,
        "max_ray_difference": 0.01,
    }
    report = aggregate([row, dict(row, pair_s=1.33), row])
    assert report["relative_to_fastest"] == pytest.approx(3)
    assert report["fastest_control"] == "pair_s"
    assert report["relative_to_sweep"] == pytest.approx(30)
    with pytest.raises(ValueError):
        aggregate([row, dict(row, max_abs_error=1e-6)])
    with pytest.raises(ValueError):
        aggregate([row, dict(row, frames=3)])


@pytest.mark.skipif(not shutil.which("c++"), reason="needs a C++17 compiler")
def test_compiled_visibility(tmp_path):
    binary = tmp_path / "visibility"
    source = Path(__file__).resolve().parents[1] / "experiments/shadow_bench.cpp"
    subprocess.run(["c++", "-O2", "-std=c++17", str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary), "--test"], check=True)
    for track in ("0", "1"):
        cp = subprocess.run(
            [str(binary), "90", "51", "5", track], text=True, capture_output=True, check=True
        )
        row = json.loads(cp.stdout)
        assert row["probe_count"] == 140
        assert row["max_abs_error"] <= 1e-11
        assert row["max_ray_difference"] <= 0.04
        assert ("pair_s" in row) == (track == "0")
    assert subprocess.run([str(binary), "-1", "2", "2", "0"], check=False).returncode != 0


@pytest.mark.skipif(not shutil.which("c++"), reason="needs a C++17 compiler")
def test_direct_irradiance(tmp_path):
    binary = tmp_path / "irradiance"
    source = Path(__file__).resolve().parents[1] / "experiments/irradiance_bench.cpp"
    subprocess.run(["c++", "-O2", "-std=c++17", str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary), "--test"], check=True)
    for track in ("0", "1"):
        cp = subprocess.run(
            [str(binary), "90", "51", "5", track], text=True, capture_output=True, check=True
        )
        row = json.loads(cp.stdout)
        assert row["ray_probes"] == 140
        assert row["worst_bound_fraction"] <= 1
        assert row["max_direct_ray_gap"] < 0.01
        assert 1 <= row["min_rank"] <= row["max_rank"] <= 24
