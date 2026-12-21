import json
import shutil
import subprocess
from pathlib import Path

import pytest

from experiments.tilt_series import summarize

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("c++"), reason="requires C++17")
@pytest.mark.parametrize(
    "source", ["flux_test", "policy_test", "rays_test", "moment_test", "study"]
)
def test_native_components(source, tmp_path):
    binary = tmp_path / source
    file = ROOT / "experiments" / f"tilt_{source}.cpp"
    subprocess.run(["c++", "-O2", "-std=c++17", str(file), "-o", str(binary)], check=True)
    if source != "study":
        subprocess.run([binary], check=True)
        return
    for track in range(3):
        cmd = [binary, str(track), "24", "16", "128", "0"]
        report = json.loads(subprocess.run(cmd, capture_output=True, check=True).stdout)
        assert report["grid_errors"]["max_abs"] < 0.005
        assert report["mean_probability"] == pytest.approx(0.25)
        assert report["min_probability"] >= 0.05
        assert report["max_probability"] <= 1
        assert report["methods"]["equal_rays"]["mean_rays_per_point"] == 32
        repeat = json.loads(subprocess.check_output(cmd))
        for name, row in report["methods"].items():
            for k, v in row.items():
                if not k.endswith("_s"):
                    assert repeat["methods"][name][k] == v
    with pytest.raises(ValueError):
        summarize([report])


def test_published_medians_and_costs():
    record = json.loads((ROOT / "evidence/31-tilt/uniform.json").read_text())
    for k, rows in record["runs"].items():
        assert summarize(rows) == record["summary"][k]
        for row in rows:
            for method, value in row["methods"].items():
                total = value["timed_s"] / row["repeats"]
                if method != "angular":
                    total += row["preparation_s"]
                if method in ("adaptive", "fixed"):
                    total += row["forecast_s"]
                if method == "adaptive":
                    total += row["allocation_s"]
                assert total == pytest.approx(value["one_pass_with_setup_s"], rel=1.0e-10)
