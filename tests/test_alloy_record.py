"""Protocol guards independent of Blender and Metal."""

import io
import struct

import pytest

from experiments import alloy_record as record
from experiments.alloy_relief import paired, restore
from experiments.alloy_run import pack
from experiments.alloy_transfer import SIZE, source


def test_matrix():
    entries = list(record.matrix())
    assert len({entry[0] for entry in entries}) == len(entries) == 38
    assert [entry[0] for entry in entries if entry[2]] == ["cycles", "movie", "sprint"]
    assert all(h == 1080 for _, h, full, _ in entries if full)
    assert ("largepair", 1080, False, (8, 2, "paired", "paired.metal")) in entries
    assert ("hd", 1080, False, (64, 0.02)) in entries


def test_shader():
    table = source([0.5] * SIZE)
    assert "constant half ringTable[16384]" in table
    shader = paired(table.encode()).decode()
    assert "priorDelta*k" in shader and "color-albedo" in shader
    with pytest.raises(ValueError):
        paired(shader.encode())
    with pytest.raises(ValueError):
        source([float("nan")] * SIZE)


def test_signed_restore():
    pytest.importorskip("numpy")
    smooth = struct.pack("<3f", 2, 1, 0.5)
    assert restore(smooth, struct.pack("<3f", -0.5, 0.25, -0.125)) == struct.pack(
        "<3f", 1.5, 1.25, 0.375
    )
    with pytest.raises(ValueError):
        restore(smooth, smooth[:4])
    with pytest.raises(ValueError):
        restore(smooth, struct.pack("<3f", 1, 2, float("nan")))


def test_packed_motion(tmp_path):
    triangles = tmp_path / "tri.bin"
    triangles.write_bytes(bytes(128))
    scene = {
        "objects": [{"offset": 0, "count": 1}],
        "sky": [0.0, 0.0, 0.0],
        "frames": [
            {"frame": i, "transforms": [[i] * 12], "lights": [[1] * 16] * 4, "camera": [3] * 16}
            for i in range(1, 97)
        ],
    }
    stream = io.BytesIO()
    pack(stream, scene, triangles, 1920, 1080, [1, 96], 8, 2, 37)
    data = stream.read()
    assert struct.unpack_from("<9I", data) == (1920, 1080, 2, 1, 1, 8, 2, 37, 1)
    assert len(data) == 36 + 128 + 2 * 96 * 4
    assert struct.unpack_from("<f", data, 36 + 128 + 96 * 4) == (96.0,)
    scene["frames"].pop()
    with pytest.raises(ValueError):
        pack(stream, scene, triangles, 1920, 1080, [1], 8, 2, 37)
    scene["objects"][0]["offset"] = 1
    with pytest.raises(ValueError):
        pack(stream, scene, triangles, 1920, 1080, [1], 8, 2, 37)


@pytest.mark.parametrize(
    "bad", ["setup_s", "wall_s", "device", "pose_s", "gpu_s", "index", "filter_s", "display_png_s"]
)
def test_times(bad):
    detail = {
        "index": 1,
        "setup_s": 0.05,
        "wall_s": 1,
        "gpu_s": 0.6,
        "device": "GPU",
        "pose_s": 0.1,
    }
    output = {"worker": detail, "filter_s": 0.8, "display_png_s": 0.2}
    r = {
        "worker": {"wall_s": 1.2},
        "wall_s": 1.4,
        "frames": [1],
        "setup_s": 0.1,
        "device": "GPU",
        "writes": [output],
    }
    record.validate_times(r)
    target = detail if bad in detail else output
    target[bad] = 5
    with pytest.raises(ValueError):
        record.validate_times(r)
