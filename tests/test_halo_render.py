import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from experiments.halo_scene import payload, pose, scene, validate


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    compiler = shutil.which("c++")
    if not compiler:
        pytest.skip("Requires C++17")
    root = Path(__file__).resolve().parents[1]
    exe = tmp_path_factory.mktemp("halo") / "draw"
    subprocess.run(
        [
            compiler,
            "-std=c++17",
            "-O2",
            "-pthread",
            str(root / "experiments/halo.cpp"),
            "-o",
            str(exe),
        ],
        check=True,
    )
    return exe


def render(exe, p, grid=1, threads=1, w=1, h=1):
    run = subprocess.run(
        [str(exe), str(w), str(h), str(threads), str(grid)],
        input=payload(p),
        capture_output=True,
        check=True,
    )
    assert len(run.stdout) == w * h * 3
    return run.stdout, json.loads(run.stderr)["primary"]


def simple():
    p = pose(1)
    p.update(eye=[0, -2, 1], target=[0, 0, 0], floor={"diffuse": [1] * 3, "mirror": [0] * 3})
    p["lights"] = [{"id": "lamp", "center": [0, 0, 4], "radius": 1, "emission": [1, 2, 4]}]
    p["objects"] = [
        {"id": "block", "center": [2, 0, 2], "radius": 0.7, "diffuse": [0] * 3, "mirror": [0] * 3}
    ]
    return p


def test_central_irradiance_and_depth_order(binary):
    p = simple()
    rgb, _ = render(binary, p)
    # Normal incidence. Analytic irradiance/pi = radiance times (R/d)^2.
    expected = bytes(round(255 * (1.055 * (v / 16) ** (1 / 2.4) - 0.055)) for v in [1, 2, 4])
    assert rgb == expected
    p["objects"][0]["center"] = [0, 0, 2]
    assert render(binary, p)[0] == bytes(3)
    # Identical angular direction but behind the emitter cannot block it.
    p["objects"][0]["center"] = [0, 0, 7]
    assert render(binary, p)[0] == expected


def test_mirror_path(binary):
    p = simple()
    p["lights"][0].update(center=[0, 4, 2], emission=[1, 0, 0])
    p["floor"].update(diffuse=[0] * 3, mirror=[1] * 3)
    assert render(binary, p)[0] == bytes([255, 0, 0])
    p["objects"][0]["center"] = [0, 2, 1]
    assert render(binary, p)[0] == bytes(3)


@pytest.mark.parametrize("variant", ["orbit", "arc"])
def test_replay_all_poses(variant):
    doc = scene(variant)
    assert len(doc["frames"]) == 96
    assert all(payload(p) for p in doc["frames"])


@pytest.mark.parametrize("grid", [0, 1, 3])
def test_determinism_and_count(binary, grid):
    args = (binary, pose(60, "arc"), grid)
    a, n = render(*args, 1, 96, 54)
    b, m = render(*args, 4, 96, 54)
    assert a == b and len(set(a)) > 64 and m == n
    if grid:
        assert n == 96 * 54 * grid**2
    else:
        assert 96 * 54 < n < 96 * 54 * 17 and (n - 96 * 54) % 16 == 0


@pytest.mark.parametrize(
    "fault", ["duplicate", "overlap", "negative", "unphysical", "nan", "vertical"]
)
def test_bad_poses(fault):
    p = pose(3)
    if fault == "duplicate":
        p["objects"][0]["id"] = p["lights"][0]["id"]
    if fault == "overlap":
        p["objects"][1]["center"] = p["objects"][0]["center"]
    if fault == "negative":
        p["lights"][0]["emission"][0] = -0.1
    if fault == "unphysical":
        p["floor"]["mirror"] = [1] * 3
    if fault == "nan":
        p["eye"][1] = math.nan
    if fault == "vertical":
        p["eye"][:2] = p["target"][:2]
    with pytest.raises(ValueError):
        validate(p)


def test_malformed_stream(binary):
    p = payload(pose(30))
    for data in [p[:50], p + b"extra", b"", p.replace(b" 9 3 ", b" 900 3 ")]:
        proc = subprocess.run(
            [str(binary), "16", "9", "1", "1"], input=data, check=False, capture_output=True
        )
        assert proc.returncode and not proc.stdout
