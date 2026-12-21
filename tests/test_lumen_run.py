import json
import random

import pytest
from PIL import Image

from experiments.lumen_run import composite, frames, plate, sha
from experiments.lumen_score import compare
from experiments.lumen_stage import align


def test_lattice_keeps_sample_phase_and_never_shrinks():
    rng = random.Random(448)
    for w, h in [(1920, 1080), (640, 360), (511, 277), (62, 99)]:
        for _ in range(100):
            x, u = sorted(rng.sample(range(w + 1), 2))
            y, v = sorted(rng.sample(range(h + 1), 2))
            a, b, c, d = align((x, y, u, v), w, h)
            assert 0 <= a <= x < u <= c <= w and 0 <= b <= y < v <= d <= h
            assert not any(edge % 32 for edge in (a, b, w - c, h - d))
            assert max(x - a, y - b, c - u, d - v) < 32


@pytest.mark.parametrize("value", ["1,1", "0", "97", "2,1", "1,,2"])
def test_frames(value):
    with pytest.raises(ValueError):
        frames(value)


def test_compose_bottom_left_and_detect_bad_border():
    base = plate(24, 16)
    layer = Image.new("RGBA", (5, 6))
    layer.putpixel((2, 1), (10, 11, 12, 255))
    output = composite(base, layer, (4, 1, 9, 7))
    assert output.getpixel((6, 10)) == (10, 11, 12)
    assert base.tobytes() == plate(24, 16).tobytes()
    for point in [(0, 2), (4, 2), (1, 0), (1, 5)]:
        other = layer.copy()
        other.putpixel(point, (0, 0, 0, 1))
        with pytest.raises(ValueError, match="Unsafe"):
            composite(base, other, (4, 1, 9, 7))
    with pytest.raises(ValueError, match="Unexpected film"):
        composite(base, layer, (4, 1, 10, 7))
    with pytest.raises(ValueError, match="Missing"):
        composite(base, Image.new("RGBA", (5, 6)), (4, 1, 9, 7))


def _case(folder):
    folder.mkdir()
    path = folder / "frame_0001.png"
    Image.new("RGB", (32, 16), "navy").save(path)
    r = {
        "frames": [1],
        "project": "sha",
        "size": [32, 16],
        "devices": ["test"],
        "blender": "4.5",
        "bounces": 8,
        "view": "AgX",
        "denoiser": "OIDN",
        "samples": 12,
        "writes": [{"frame": 1, "sha256": sha(path), "rect": [0, 0, 32, 16]}],
    }
    (folder / "result.json").write_text(json.dumps(r))
    return r


def test_reject_different_scene_and_unbound_frame(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _case(a)
    r = _case(b)
    result = compare(a, b)
    assert result["min_block_ssim"] == 1 and result["full_take"] is None
    (b / "result.json").write_text(json.dumps({**r, "project": "other"}))
    with pytest.raises(ValueError, match="Different project"):
        compare(a, b)
    (b / "result.json").write_text(json.dumps(r))
    (b / "frame_0001.png").write_bytes(b"")
    with pytest.raises(ValueError, match="Changed frame"):
        compare(a, b)
