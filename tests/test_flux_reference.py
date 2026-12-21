"""Deterministic checks for the scalar GGX sphere integral."""

from math import cos, isclose, log, pi, radians, sin, sqrt

import pytest

from experiments.flux_reference import _integrate, integrate
from experiments.lathe_disc import CASES, sphere_reference

NORMAL = (0.0, 0.0, 1.0)


def _directions(view, tilt, azimuth, radius, rough):
    v, t, p = map(radians, (view, tilt, azimuth))
    eye = (-sin(v), 0.0, cos(v))
    axis = (sin(t) * cos(p), sin(t) * sin(p), cos(t))
    return eye, axis, radius, rough


@pytest.mark.parametrize("nv", [1.0, 0.6, 1e-12])
@pytest.mark.parametrize("radius", [0.2, 0.8, 0.99999999])
def test_uniform_ndf_exact(nv, radius):
    # D = 1/pi. Integrate 2 mu/(1+mu) from the rim to the pole.
    v = (sqrt(1 - nv * nv), 0.0, nv)
    c = sqrt((1 - radius) * (1 + radius))
    exact = 2 * (1 - c - log(2 / (1 + c))) / (1 + nv)
    assert isclose(integrate(v, NORMAL, radius, 1), exact, rel_tol=1e-12)


@pytest.mark.parametrize("name", CASES)
def test_against_emitter_centered_quadrature(name):
    case = CASES[name]
    expected = sphere_reference(*case, order=96)[0]
    assert isclose(integrate(*_directions(*case)), expected, rel_tol=2e-11)


@pytest.mark.parametrize(
    "case",
    [
        (83, 84, 0.22, 0.009, 0.1),  # noncoplanar offset
        (88, 90, 0, 0.05, 0.1),  # clipped glint
        (85, 85, 0, 0.05, 0.1),  # centered glint
    ],
)
def test_glint_convergence(case):
    # Independent rings about the light axis, with a different Jacobian.
    expected = sphere_reference(*case, order=192)[0]
    assert isclose(sphere_reference(*case, order=144)[0], expected, rel_tol=1e-11)
    args = _directions(*case)
    coarse = _integrate(*args, 6)
    actual = integrate(*args)
    refined = _integrate(*args, 18)
    assert abs(actual - expected) < abs(coarse - expected)
    assert isclose(actual, expected, rel_tol=1e-11)
    assert isclose(actual, refined, rel_tol=1e-12)


def test_tangent_glint_and_rotation():
    z = 1e-12
    v, axis = (-1.0, 0.0, z), (sqrt(0.75), 0.5, 0.0)
    actual = integrate(v, axis, 0.5, 0.1)
    assert 0 < actual < 1
    assert isclose(actual, _integrate(v, axis, 0.5, 0.1, 18), rel_tol=2e-11)
    turned = integrate((0, -1, z), (-0.5, sqrt(0.75), 0), 0.5, 0.1)
    assert isclose(actual, turned, rel_tol=2e-11)


def test_cap_crossing_pole_and_azimuth_seam():
    case = (30, 10, 179, 0.3, 0.6)
    expected = sphere_reference(*case, order=96)[0]
    assert isclose(integrate(*_directions(*case)), expected, rel_tol=1e-12)


def test_horizon_tangency():
    axis = (0.8, 0.0, -0.6)
    assert integrate(NORMAL, axis, 0.5, 0.3) == 0.0
    assert integrate(NORMAL, axis, 0.6, 0.3) == 0.0
    assert 0 < integrate(NORMAL, axis, 0.600000001, 0.3) < 1e-20


def test_tiny_caps():
    # At the mirror with V=N the integrand tends to 1/(4 pi alpha²).
    # At the horizon G1(L) ~ 2 mu/alpha and the first moment of a
    # semicircle of angular radius r is 2 r³/3.
    r, rough = 1e-10, 0.3
    alpha = rough**2
    pole = r**2 / (4 * alpha**2)
    horizon = 4 * alpha * r**3 / (3 * pi * (1 + alpha**2) ** 2)
    assert isclose(integrate(NORMAL, NORMAL, r, rough), pole, rel_tol=1e-12)
    assert isclose(integrate(NORMAL, (1, 0, 0), r, rough), horizon, rel_tol=2e-9)


@pytest.mark.parametrize(
    "invalid",
    [
        {"v": (1, 0, 0)},
        {"v": (0, 0, -1)},
        {"v": (0, 0, 1.01)},
        {"v": (0, 1)},
        {"v": (0, 0, float("nan"))},
        {"axis": (0, 0, 0)},
        {"axis": (float("inf"), 0, 0)},
        {"axis": None},
        {"axis": (0, 0, "1")},
        {"radius": 0},
        {"radius": 1},
        {"radius": float("nan")},
        {"rough": 0.099},
        {"rough": 1.01},
        {"rough": True},
        {"rough": float("nan")},
    ],
)
def test_invalid_input(invalid):
    inputs = {"v": NORMAL, "axis": NORMAL, "radius": 0.2, "rough": 0.5}
    with pytest.raises(ValueError):
        integrate(**(inputs | invalid))
