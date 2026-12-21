"""Reject wrong inputs even if two images appear identical."""

import pytest
from PIL import Image

from experiments.halo_run import digest, write
from experiments.recover_record import compare, pairs


def render(folder, doc, device="gpu", index=1):
    folder.mkdir()
    path = folder / "frame_0001.png"
    Image.new("RGB", (32, 18), "white").save(path)
    worker = {"wall_s": 0.3, "gpu_s": 0.2, "index": index, "device": device}
    costs = {"display_s": 0.01, "filter_s": 0.2, "png_s": 0.01}
    write(
        folder / "result.json",
        {
            "scene_sha256": digest(doc),
            "backend": "finish",
            "code": {},
            "mode": 4,
            "samples": 8,
            "seed": 37,
            "filter": "color",
            "device": device,
            "machine": "arm64",
            "size": [32, 18],
            "frames": [1],
            "worker": {"wall_s": 0.6},
            "wall_s": 1,
            "prepare_s": 0.1,
            "filter_setup_s": 0.1,
            "gpu_s": 0.2,
            **costs,
            "writes": [{"frame": 1, "worker": worker, "sha256": digest(path), **costs}],
        },
    )
    return path


def test_probe_and_timeline():
    assert len(list(pairs(True))) == 2
    assert len(list(pairs(False))) == 5
    assert list(pairs(False))[-1] == ("movie", "recovered", "-local", 1080, "full")


def test_tamper(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    x, y = tmp_path / "x", tmp_path / "y"
    x.write_text("x")
    y.write_text("y")
    render(a, x)
    path = render(b, y)
    assert compare(a, b, x, y, {}, [1], 18)["max_rgb_mae"] == 0
    with pytest.raises(ValueError, match="scene_sha256"):
        compare(a, b, x, x, {}, [1], 18)
    for key, args, message in (
        ("device", {"device": "cpu"}, "Different device"),
        ("order", {"index": 2}, "Invalid receipt"),
    ):
        alternate = tmp_path / key
        render(alternate, y, **args)
        with pytest.raises(ValueError, match=message):
            compare(a, alternate, x, y, {}, [1], 18)
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Changed image"):
        compare(a, b, x, y, {}, [1], 18)
