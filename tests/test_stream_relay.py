"""The renderer, encoder and independent readback must agree on exact frames."""

import io
import sys
from tempfile import TemporaryFile

import pytest
from PIL import Image

from experiments import stream_record, stream_relay


@pytest.mark.parametrize("suffix", [b"x", b"xyz"])
def test_extra_bytes(suffix):
    with pytest.raises(ValueError, match="Extra"):
        list(stream_relay.rgb_frames(io.BytesIO(b"abc" * 2 + suffix), (1, 1), 2))


def test_truncated_tail():
    with pytest.raises(ValueError, match="frame 2"):
        list(stream_relay.rgb_frames(io.BytesIO(b"abcde"), (1, 1), 2))


def test_child_must_succeed_even_after_last_frame():
    cmd = [sys.executable, "-c", "import sys;sys.stdout.buffer.write(b'abc'*96);sys.exit(7)"]
    worker = {}
    with (
        TemporaryFile() as inp,
        TemporaryFile() as log,
        pytest.raises(ValueError, match="process failed"),
    ):
        list(stream_relay.produce(cmd, inp, log, (1, 1), worker))
    assert not worker


def test_corrupt_worker_timing():
    rows = [
        {
            "index": i,
            "device": "GPU",
            "wall_s": 0.02,
            "setup_s": 0.01,
            "pose_s": 0.001,
            "gpu_s": 0.017,
        }
        for i in stream_relay.FRAMES
    ]
    stream_relay.validate_worker(rows, 2)
    with pytest.raises(ValueError):
        stream_relay.validate_worker(rows, 1.91)
    rows[21]["setup_s"] = 0.02
    with pytest.raises(ValueError):
        stream_relay.validate_worker(rows, 2)
    rows[21].update(setup_s=0.01, gpu_s=float("nan"))
    with pytest.raises(ValueError):
        stream_relay.validate_worker(rows, 2)


def test_pixel_comparison_detects_one_code_change(tmp_path, monkeypatch):
    monkeypatch.setattr(stream_record, "SIZE", (1, 1))
    monkeypatch.setattr(stream_record, "FRAMES", [1, 2])
    for i, code in enumerate((10, 11), 1):
        Image.new("RGB", (1, 1), (code, 0, 0)).save(tmp_path / f"frame_{i:04d}.png")
    a, b = bytes([10, 0, 0]), bytes([11, 0, 0])
    assert len(stream_record.compare_frames([a, b], [a, b], tmp_path)) == 2
    with pytest.raises(ValueError, match="Changed RGB pixels at frame 2"):
        stream_record.compare_frames([a, b], [a, a], tmp_path)
    with pytest.raises(ValueError, match="differs from PNG 1"):
        stream_record.compare_frames([b, b], [b, b], tmp_path)
    with pytest.raises(ValueError):
        stream_record.compare_frames([a, b], [a], tmp_path)
