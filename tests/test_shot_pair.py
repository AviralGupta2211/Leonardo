"""Test pair identity, evidence retention and non-qualification."""

import shutil

import pytest

from experiments import shot_pair
from leonardo.studio.runtime import read, sha, write


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setattr(shot_pair, "observe", lambda *args: {"passed": True})
    monkeypatch.setattr(shot_pair, "verify_movie", lambda *args: {"frames": 96})
    monkeypatch.setattr(shot_pair, "compare", lambda *args: {"protocol_passed": True})

    def make(name, mode, *, width=640, device="CPU", valid=True, view=1):
        path = tmp_path / name
        (path / "frames").mkdir(parents=True)
        for n in range(1, 97):
            (path / f"frames/frame_{n:04}.png").write_bytes(bytes([n]))
        (path / "shot.blend").write_bytes(b"project")
        (path / "preview.mp4").write_bytes(b"movie")
        write(
            path / "settings.json", {"optimized": mode, "frames": 96, "width": width, "samples": 16}
        )
        write(path / "check.json", {"status": "pass", "camera": view})
        render = {"version": "4.5", "device": device, "samples": 16}
        write(path / "render.json", render)
        write(path / "pixels.json", {"passed": True})
        write(path / "test.json", {"status": "pass"})
        files = {str(p.relative_to(path)): sha(p) for p in path.rglob("*") if p.is_file()}
        write(path / "checksums.json", files)
        write(
            path / "summary.json",
            {
                "status": "technical_pass" if valid else "unresolved",
                "creative_acceptance": "incomplete",
                "render": render,
                "manifest": sha(path / "checksums.json"),
                "project": files["shot.blend"],
                "cpu_s": 4,
                "total_s": 2,
                "movie": {"frames": 96},
            },
        )
        return path

    def measure(a, b):
        return shot_pair.measure(
            a,
            b,
            tmp_path / "measurement.json",
            indicator="optimized",
            witness="test",
            detector=lambda _: {"status": "pass"},
            moving=False,
            validate=lambda *args: None,
        )

    return make, measure


@pytest.mark.parametrize("valid", [True, False])
def test_measured_quality_never_implies_creative_success(pair, valid):
    make, measure = pair
    result = measure(make("a", False), make("b", True, valid=valid))
    assert result["metric_pass"] is valid
    assert result["matched_quality"] == "unverified"
    assert result["wall_s"] == [2, 2]


@pytest.mark.parametrize("kwargs", [{"width": 1280}, {"device": "OTHER"}, {"view": 2}])
def test_mismatched_conditions(pair, kwargs):
    make, measure = pair
    with pytest.raises(ValueError, match="Unequal"):
        measure(make("a", False), make("b", True, **kwargs))


@pytest.mark.parametrize(
    "name", ["shot.blend", "frames/frame_0096.png", "check.json", "test.json", "checksums.json"]
)
def test_tampered_output(pair, name):
    make, measure = pair
    a, b = make("a", False), make("b", True)
    (b / name).write_bytes(b"changed")
    with pytest.raises(ValueError):
        measure(a, b)


def test_inverted_and_overwritten_paths(pair, tmp_path):
    make, measure = pair
    a, b = make("a", False), make("b", True)
    with pytest.raises(ValueError, match="Expected full"):
        measure(b, a)
    shutil.copyfile(a / "summary.json", tmp_path / "measurement.json")
    with pytest.raises(ValueError, match="fresh"):
        measure(a, b)
    assert read(tmp_path / "measurement.json") == read(a / "summary.json")


@pytest.mark.parametrize(
    "field,value", [("total_s", -1), ("total_s", 0), ("cpu_s", -1), ("cpu_s", True)]
)
def test_invalid_times(pair, field, value):
    make, measure = pair
    a, b = make("a", False), make("b", True)
    path = b / "summary.json"
    data = read(path)
    data[field] = value
    import json

    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="recorded time"):
        measure(a, b)
