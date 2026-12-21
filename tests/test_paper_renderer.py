"""Exercise real C++ output, the edit and the published provenance links."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from experiments import paper_scene

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "experiments/paper"
SCOPE = ROOT / "evidence/27-solstice"


@pytest.fixture(scope="module")
def paper(tmp_path_factory):
    if not shutil.which("c++"):
        pytest.skip("needs C++17")
    path = tmp_path_factory.mktemp("paper") / "renderer"
    subprocess.run(
        ["c++", "-O2", "-std=c++17", str(ROOT / "experiments/paper.cpp"), "-o", str(path)],
        check=True,
    )
    return path


def render(paper, samples, mode):
    p = subprocess.run(
        [paper, mode, "160", "90"],
        input=("\n".join(samples) + "\n").encode(),
        check=True,
        capture_output=True,
    )
    assert json.loads(p.stderr)["frames"] == len(samples)
    assert len(p.stdout) == len(samples) * 160 * 90 * 3
    return p.stdout


def test_structural_edit_and_raw_equivalence(paper):
    initial, revised = [
        paper_scene.load_scene(ASSETS / f"{s}.json") for s in ("solstice", "crossing")
    ]
    assert len(revised["layers"]) == 6
    assert revised["layers"][-1]["id"] == "crossing"
    assert {**revised, "layers": revised["layers"][:-1], "name": initial["name"]} == initial
    samples = []
    for scene in (initial, revised):
        assert all(min(row["visible_fraction"]) > 0.1 for row in paper_scene.audit(scene)["layers"])
        samples += [paper_scene.sample(scene, i) for i in (1, 48, 96)]
    exact = render(paper, samples, "exact")
    series = render(paper, samples, "series")
    stride = 160 * 90 * 3
    assert len({exact[i : i + stride] for i in range(0, len(exact), stride)}) == 6
    assert max(abs(a - b) for a, b in zip(exact, series, strict=True)) <= 1
    assert render(paper, [samples[1]], "series") == series[stride : 2 * stride]


def test_closed_projection_boundary(paper, tmp_path):
    path = tmp_path / "border.json"
    path.write_text(
        json.dumps(
            {
                "name": "border",
                "ground": "#808080",
                "layers": [],
                "camera": [[0, 0, 5]] * 2,
                "light": [[1.35, 0, 1.7, 0.1, 1, 2]] * 2,
            }
        )
    )
    row = paper_scene.sample(paper_scene.load_scene(path), 1)
    for mode in ("series", "exact"):
        subprocess.run(
            [paper, mode, "640", "360"], check=True, input=row.encode(), capture_output=True
        )


def test_zero_energy_and_bad_input(paper):
    sample = "0 0 8 0 0 4 2 2 0 255 0 0 0"
    assert set(render(paper, [sample], "exact")[::3]) == {158}
    for invalid in ("", sample + " nan", sample[:-1] + "12", sample[:-1] + "1"):
        p = subprocess.run(
            [paper, "series", "160", "90"], check=False, input=invalid.encode(), capture_output=True
        )
        assert p.returncode != 0


@pytest.mark.parametrize("name", ["solstice.360", "crossing.360", "solstice.720", "solstice.1080"])
def test_receipts(name):
    d = SCOPE / name
    scene = ASSETS / (name.split(".")[0] + ".json")
    report = json.loads((d / "report.json").read_text())
    witness = json.loads((d / "witness.json").read_text())
    assert (
        report["scene_sha256"]
        == witness["scene_sha256"]
        == hashlib.sha256(scene.read_bytes()).hexdigest()
    )
    assert report["artifacts"]["series.rgb"]["sha256"] == witness["raw_sha256"]
    assert report["frames"] == witness["frames"] == 96
    assert report["size"] == [witness["width"], witness["height"]]
    assert report["metrics"]["protocol_passed"] and witness["status"] == "pass"
    assert witness["frozen_control"]["detected"]
    assert report["integrity"]["repeat_deterministic"]
    for asset in d.glob("series.*"):
        assert (
            hashlib.sha256(asset.read_bytes()).hexdigest()
            == report["artifacts"][asset.name]["sha256"]
        )
