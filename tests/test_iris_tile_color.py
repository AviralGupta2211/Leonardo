"""Independent standards checks. No third-party media or GPU required."""

import io
import shutil
from pathlib import Path

import pytest

from experiments.iris import delivery, tile_color

np = pytest.importorskip("numpy")


def test_primaries_end_points_and_ramp():
    # Full-range R'G'B' primaries in the first row, grayscale in the next.
    source = np.zeros((180, 320, 3), dtype=np.uint16)
    source[:20, :60] = np.repeat(np.eye(3, dtype=np.uint16) * 65535, 20, axis=0)
    source[20:40] = np.repeat(np.arange(16) * 4369, 20)[None, :, None]
    expected = tile_color.expected(source)
    assert expected.shape == (3, 9, 16)
    # Published BT.709 limited-range values, expressed here in 8-bit codes.
    primaries = [[63, 173, 32], [102, 42, 240], [240, 26, 118]]
    np.testing.assert_array_equal(np.rint(expected[:, 0, :3]), primaries)
    np.testing.assert_allclose(expected[0, 1], np.linspace(16, 235, 16))
    np.testing.assert_allclose(expected[1:, 1], 128)
    assert abs(expected[0, 1, 8] - 132.8) < 1e-9


@pytest.mark.parametrize("fmt", list(tile_color.FORMATS))
def test_all_native_planes_and_corruptions(fmt):
    bits, stride = tile_color.FORMATS[fmt]
    dtype = "u1" if bits == 8 else "<u2"

    def generate(y, cb, cr):
        return b"".join(
            np.full((180 // sub, 320 // sub), code << (bits - 8), dtype).tobytes()
            for code, sub in [(y, 1), (cb, stride), (cr, stride)]
        )

    def measure(data):
        return tile_color.actual(io.BytesIO(data), fmt, 320, 180)

    source = np.zeros((180, 320, 3), dtype=np.uint16)
    source[..., 0] = 65535
    ref = tile_color.expected(source)
    data = generate(63, 102, 240)
    assert abs(measure(data) - ref).max() < 0.5
    assert abs(measure(generate(63, 240, 102)) - ref).max() > 130
    assert abs(measure(generate(54, 99, 255)) - ref).max() > 14
    with pytest.raises(ValueError, match="Incomplete"):
        measure(data[:-1])


def test_calibration_prefers_uncorrected_and_fails_closed(monkeypatch):
    errors = {delivery._SCALE: 0.1, delivery._NORMALIZE + delivery._SCALE: 0.12}
    monkeypatch.setattr(delivery, "_ramp_error", lambda fmt, option: errors[option])
    calibrate = delivery._calibrate.__wrapped__
    assert calibrate("yuv444p10le")[0] == delivery._SCALE
    errors[delivery._SCALE] = 0.85
    assert calibrate("yuv444p10le")[0] == delivery._NORMALIZE + delivery._SCALE
    errors[delivery._NORMALIZE + delivery._SCALE] = 1.2
    with pytest.raises(ValueError, match="RGB ramp"):
        calibrate("yuv444p10le")
    with pytest.raises(ValueError, match="Unknown"):
        calibrate("yuvj420p")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
@pytest.mark.parametrize("fmt, ceiling", [("yuv444p10le", 0.18), ("yuv420p", 0.51)])
def test_installed_converter_accepts_a_known_ramp(fmt, ceiling):
    conversion, error = delivery._calibrate(fmt)
    assert error <= ceiling
    assert delivery._ramp_error(fmt, conversion) == error


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg")
def test_primaries_wrong_gamma_and_missing_frames(tmp_path: Path):
    cv2 = pytest.importorskip("cv2")
    ramp = np.arange(16, dtype="float64") / 15
    image = np.broadcast_to(np.repeat(ramp, 20)[None, :, None], (180, 320, 3)).copy()
    image[:60] *= [1, 0.35, 0.5]
    image[120:] *= [0.7, 0.75, 0.95]

    def write(data):
        assert cv2.imwrite(str(tmp_path / "0001.png"), np.rint(data * 65535).astype("uint16"))

    write(image)
    movie = tmp_path / "levels.mov"
    fmt = "yuv444p10le"
    delivery._ff(
        *delivery._images(tmp_path),
        "-vf",
        f"{delivery._calibrate(fmt)[0]},format={fmt}",
        "-vcodec",
        "prores_ks",
        "-profile:v",
        "4444",
        "-threads:v",
        "1",
        movie,
    )
    assert tile_color.compare(tmp_path, movie, 1)["passed"]
    for wrong in (image**2.2, image[:, :, ::-1], image * 219 / 255 + 16 / 255):
        write(wrong)
        assert not tile_color.compare(tmp_path, movie, 1)["passed"]
    with pytest.raises(ValueError, match="Missing"):
        tile_color.compare(tmp_path, movie, 2)
