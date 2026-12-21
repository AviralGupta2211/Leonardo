"""The render driver is an optional NumPy diagnostic."""

import pytest

np = pytest.importorskip("numpy")

from experiments.flux_render import MODES, distribution, metal_input, unpack


def test_cap_precision_limit():
    row = {"v": [-(0.9999**0.5), 0, 0.01], "axis": [0, 1, 0], "radius": 0.99, "rough": 0.1}
    assert metal_input(row)[6] == 0.99
    for radius in [0.99999998, 0.99999999999999]:
        assert np.float32(radius) == 1.0
        with pytest.raises(ValueError, match="Cap radius"):
            metal_input({**row, "radius": radius})


def test_unpack():
    color = np.ones((5, 4), dtype="<f4")
    color[0] = 0
    ref = np.array([0, -1, 0.25, -1, 0.5], dtype="<f8")
    arms = np.zeros((6, 5), dtype="<f4")
    raw = color.tobytes() + ref.tobytes() + arms.tobytes()
    c, r, a = unpack(raw, 5, 2)
    assert np.array_equal(c, color) and np.array_equal(r, ref) and tuple(a) == MODES
    with pytest.raises(ValueError, match="byte count"):
        unpack(raw[:-1], 5, 2)
    with pytest.raises(ValueError, match="reference"):
        unpack(raw, 5, 1)
    arms[3, 0] = 0.1
    with pytest.raises(ValueError, match="leak"):
        unpack(color.tobytes() + ref.tobytes() + arms.tobytes(), 5, 2)


def test_rgb_error_is_signed_before_absolute():
    result = distribution(np.array([0, 1], dtype=np.uint8), np.array([255, 0], dtype=np.uint8))
    assert result["worst"] == 255 and result["mae"] == 128
