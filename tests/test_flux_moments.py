"""Internal examples and independent checks of the Smith slope correction."""

from math import cos, log, pi, radians, sin, sqrt

import pytest

from experiments.flux_boundary import mass
from experiments.flux_moments import corrected
from experiments.flux_reference import integrate
from experiments.lathe_disc import CASES

N = (0.0, 0.0, 1.0)


def _case(view, tilt, azimuth, radius, rough):
    v, t, p = map(radians, (view, tilt, azimuth))
    return (-sin(v), 0.0, cos(v)), (sin(t) * cos(p), sin(t) * sin(p), cos(t)), radius, rough


@pytest.mark.parametrize("name", CASES)
def test_internal_examples(name):
    args = _case(*CASES[name])
    expected = integrate(*args)
    assert corrected(*args) == pytest.approx(expected, rel=2e-5, abs=0)


@pytest.mark.parametrize(
    "args",
    [
        _case(30, 10, 179, 0.3, 0.6),  # pole and azimuth seam
        _case(88, 90, 0, 0.05, 0.1),  # clipped mirror
        _case(89.99, 90, 1, 0.04, 0.1),  # arc loses the mirror meridian
        _case(89.995, 90.215, 0.857, 0.01694, 0.1),  # glint on a crescent
        _case(88, 130, 13, 0.7, 0.45),  # below horizon, wide emitter
        _case(85, 85, 170, 0.21, 0.1),  # large positive slope correction
        ((-1, 0, 1e-12), (sqrt(0.75), 0.5, 0), 0.5, 0.1),  # tangent
        ((-1, 0, 1e-12), (sqrt(1 - 0.02002**2), 0.02002, 0), 0.02, 0.1),  # near miss
    ],
)
def test_against_direct_light_integral(args):
    expected = integrate(*args)
    assert corrected(*args) == pytest.approx(expected, rel=5e-4, abs=0)
    assert corrected(*args, order=32) == pytest.approx(expected, rel=1e-7, abs=0)


def test_correction_can_increase_or_decrease_mass():
    for args, increase in [
        (_case(85, 85, 170, 0.21, 0.1), True),
        (_case(85, 94, 0, 0.12, 0.5), False),
    ]:
        raw = mass(*args)
        value = corrected(*args)
        assert (value > raw) == increase
        assert abs(value - integrate(*args)) < 1e-3 * abs(value - raw)


@pytest.mark.parametrize("w", [1.0, 0.1, 1e-12])
def test_uniform_ndf_hemisphere(w):
    # With D=1/pi the remaining light integral is proportional to
    # integral_0^1 2 mu/(1+mu) dmu.
    v = (-sqrt(1 - w * w), 0, w)
    expected = 2 * (1 - log(2)) / (1 + w)
    assert corrected(v, N, 1, 1) == pytest.approx(expected, rel=2e-8)
    assert corrected(v, N, 1, 1, order=16) == pytest.approx(expected, rel=1e-13)


def test_tiny_horizon_cap_and_thin_crescent():
    # Semicircular cap, G1(l) ~ 2 l.z / alpha, integral of l.z ~ 2 r³ / 3.
    r, rough = 1e-10, 0.3
    a = rough**2
    expected = 4 * a * r**3 / (3 * pi * (1 + a * a) ** 2)
    assert corrected(N, (1, 0, 0), r, rough) == pytest.approx(expected, rel=1e-7, abs=0)
    args = ((-0.8, 0, 0.6), (0.8, 0, -0.6), 0.600000001, rough)
    assert corrected(*args) == pytest.approx(integrate(*args), rel=1e-7, abs=0)


def test_rotation_and_reflection():
    v, axis, r, rough = _case(89.99, 90, 1, 0.04, 0.1)
    expected = corrected(v, axis, r, rough)
    assert corrected((0, v[0], v[2]), (-axis[1], axis[0], axis[2]), r, rough) == pytest.approx(
        expected, rel=1e-12
    )
    assert corrected(v, (axis[0], -axis[1], axis[2]), r, rough) == expected


def test_empty_and_boundary_contract():
    assert corrected(N, N, 0, 0.4) == 0
    assert corrected(N, (0.8, 0, -0.6), 0.6, 0.4) == 0
    assert corrected(N, (0, 0, -1), 1, 0.4) == 0
    for args in [((1, 0, 0), N, 1, 0.5), (N, N, 2, 1), (N, N, 1, 0), (N, N, 1, 1, 0)]:
        with pytest.raises(ValueError):
            corrected(*args)
