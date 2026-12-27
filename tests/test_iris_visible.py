"""Media frames must be read at their presentation index, without an inferred rate."""

import shutil
import subprocess
from pathlib import Path

import pytest

from experiments.iris import visible


def test_cutoff_and_underrun(tmp_path, monkeypatch):
    movie = tmp_path / "A.mov"
    movie.write_bytes(b"test")
    called = []

    def miss(*args):
        called.append(args)
        (Path(args[-1]).parent / "0065.png").touch()

    monkeypatch.setattr(visible.delivery, "_ff", miss)
    with pytest.raises(ValueError, match="span"):
        visible.extract(movie, tmp_path / "empty", first=0)
    with pytest.raises(ValueError, match="incomplete"):
        visible.extract(movie, tmp_path / "short")
    assert len(called) == 1
    args = called[0]
    assert args[args.index("-start_number") + 1] == "65"
    assert args[args.index("-vf") + 1].startswith("trim=start_frame=64:end_frame=195,")
    with pytest.raises(FileExistsError):
        visible.extract(movie, tmp_path / "short")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg")
def test_actual_presentation_order(tmp_path):
    np = pytest.importorskip("numpy")
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "reordered.mov"
    # Encode with unambiguous gray levels and a reordered middle picture.
    raw = np.broadcast_to(np.array([32, 64, 108, 191, 225], np.uint8)[:, None, None], (5, 16, 16))
    encoders = subprocess.check_output(["ffmpeg", "-v", "error", "-encoders"])
    if b"libx264 " not in encoders:
        pytest.skip("libx264")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-s",
            "16x16",
            "-r",
            "24",
            "-i",
            "-",
            "-vcodec",
            "libx264",
            "-threads",
            "1",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "8",
            "-bf",
            "2",
            str(path),
        ],
        input=raw.tobytes(),
        check=True,
    )
    out = tmp_path / "frames"
    visible.extract(path, out, 2, 4)
    observed = []
    for i in (2, 3, 4):
        im = cv2.imread(str(out / f"{i:04}.png"), cv2.IMREAD_UNCHANGED)
        assert im.dtype == np.uint16 and im.shape == (16, 16, 3)
        observed.append(float(np.mean(im)) / 257)
    assert observed == pytest.approx([64, 108, 191], abs=3)
    second = tmp_path / "offset"
    visible.extract(path, second, 2, 4, offset=60)
    for i in range(2, 5):
        assert (second / f"{i + 60:04}.png").read_bytes() == (out / f"{i:04}.png").read_bytes()
    with pytest.raises(ValueError):
        visible.extract(path, tmp_path / "over", 2, 4, offset=359)
