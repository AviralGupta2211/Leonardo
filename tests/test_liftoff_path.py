"""Controls for the weight transfer, with no DCC or project dependency."""

import math

import pytest

from experiments.liftoff import path


def test_preparation():
    def height(f):
        return path.action(f)[0][2]

    assert height(173) == height(197) == 0
    assert height(176.5) == -1.02
    assert height(181) == 2.05
    assert height(181) - height(176.5) == pytest.approx(3.07)
    assert height(186) == 4.65
    assert all(height(i / 32) < height((i + 1) / 32) for i in range(176 * 32 + 16, 186 * 32))
    for n in (173, 176.5, 181, 186, 197):
        up = (height(n + 1e-6) - height(n)) * 1e6
        down = (height(n) - height(n - 1e-6)) * 1e6
        assert math.isclose(up, down, abs_tol=2e-6)
        assert up == pytest.approx(0.84 if n == 181 else 0, abs=1e-6)
    with pytest.raises(ValueError):
        height(math.nan)


def test_guard_exposures_and_shutter():
    for f in (*range(1, 168), *range(205, 241)):
        for s in (-0.21, 0, 0.21):
            assert path.action(f + s) == ((0, 0, 0), (0, 0, 0))
            assert path.optics(f + s) == (0, 0.42)
    for n in range(8 * 168, 8 * 205):
        w, duration = path.optics(n / 8)
        assert 0 <= w <= 1 and 0.2239 < duration <= 0.42
    assert path.optics(186) == pytest.approx((1, 0.224))


def test_stagger():
    assert [path.follow(181, name) for name in ("Mid.L", "Hind.R")] == [0, 0]
    assert (
        0
        < path.follow(183, "Hind.L")
        < path.follow(183, "Hind.R")
        < path.follow(183, "Mid.L")
        < path.follow(183, "Mid.R")
        < 1
    )
    for name in ("Mid.L", "Mid.R", "Hind.L", "Hind.R"):
        assert path.follow(189, name) == 1
    with pytest.raises(ValueError):
        path.follow(181, "Wing.R")


def test_flag_envelope():
    assert path.transmittance(191) == path.transmittance(200) == 1.0
    assert path.transmittance(193) == path.transmittance(198) == pytest.approx(0.56)
    assert path.transmittance(195.2) == pytest.approx(0.12)
    assert all(0.12 <= path.transmittance(i / 32) <= 1 for i in range(240 * 32))
