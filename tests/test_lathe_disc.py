"""Scalar disk identity and unit-Fresnel spherical light checks, CPU only."""

from math import cos, isclose, log, radians, sin, sqrt

import pytest

from experiments.lathe_disc import (
    CASES,
    PLANAR_CASES,
    compare,
    disk_lobe,
    planar_reference,
    sphere_reference,
)


@pytest.mark.parametrize("r,ratio,width", PLANAR_CASES)
def test_planar_mass(r, ratio, width):
    d, a = ratio * r, width * r
    actual = disk_lobe(r * r, d * d, a * a)
    assert 0 <= actual <= 1
    assert isclose(actual, planar_reference(r, d, a), rel_tol=3e-10)


def test_tiny_tail_survives_cancellation():
    r, d, a = 1e-10, 2.0, 0.02
    u = r * r - d * d - a * a
    assert 0.5 * (1 + u / sqrt(u * u + 4 * r * r * a * a)) == 0
    tail = disk_lobe(r * r, d * d, a * a)
    assert isclose(tail, planar_reference(r, d, a), rel_tol=1e-13)
    assert isclose(tail, r * r * a * a / (d * d + a * a) ** 2, rel_tol=1e-13)


def test_disk_limits():
    assert disk_lobe(0, 1, 0.25) == planar_reference(0, 1, 0.5) == 0
    assert isclose(disk_lobe(1, 0, 0.25), 1 / 1.25)
    assert disk_lobe(2, 1, 1) == 0.5  # branch boundary
    assert isclose(disk_lobe(1, 1, 1e-16), 0.5 - 2.5e-9)
    with pytest.raises(ValueError):
        disk_lobe(1, 1, 0)


@pytest.mark.parametrize("name", CASES)
def test_sphere_convergence(name):
    case = CASES[name]
    result = compare(case)
    refined = compare(case, order=96)
    for key in ("ggx", "ggx_unmasked", "acceptance"):
        assert isclose(result[key], refined[key], rel_tol=1e-9)
    if name not in {"above", "below", "horizon"}:
        assert isclose(result["acceptance"], 1, rel_tol=1e-12)
    assert 0 < result["ggx"] <= result["ggx_unmasked"]


@pytest.mark.parametrize("name", ["tiny", "narrow", "rim", "wide cap", "off axis", "rough"])
def test_normal_view_exact_unmasked_cap(name):
    # At normal view, twice the GGX slope is a stereographic light coordinate.
    view, tilt, _, r, rough = CASES[name]
    assert view == 0
    t = radians(tilt)
    scale = 2 / (cos(t) + sqrt(1 - r * r))
    exact = disk_lobe((scale * r) ** 2, (scale * sin(t)) ** 2, 4 * rough**4)
    assert isclose(compare(CASES[name])["ggx_unmasked"], exact, rel_tol=1e-9)


def test_uniform_ndf():
    # alpha=1 gives D=1/pi. At normal incidence G1(L)=2 mu/(1+mu).
    smith, bare, _ = sphere_reference(0, 0, 0, 0.8, 1)
    assert isclose(bare, 0.2)
    assert isclose(smith, 0.4 - log(1.25))
    # Horizon bisects the cap, independent of view and light azimuth.
    _, half, acceptance = sphere_reference(60, 90, 35, 0.8, 1)
    assert isclose(half, 0.2)
    assert isclose(acceptance, 0.5)
    assert sphere_reference(60, 150, 0, 0.5, 1) == (0, 0, 0)


def test_directional_error_at_grazing_view():
    along, across = (compare(CASES[name]) for name in ("along", "across"))
    assert isclose(along["estimate"], across["estimate"], rel_tol=1e-13)
    assert 38 < along["ggx"] / across["ggx"] < 39
    assert -0.80 < along["relative_error"] < -0.78
    assert 6.9 < across["relative_error"] < 7.0


def test_tiny_cap_at_grazing_incidence():
    angle, rough = 85, 0.3
    result = compare((angle, angle, 0, 1e-7, rough))
    mu = cos(radians(angle))
    g1 = 2 / (1 + sqrt(1 + rough**4 * (1 / mu**2 - 1)))
    assert isclose(result["ggx"] / result["planar"], g1**2 / mu, rel_tol=1e-9)


def test_projected_horizon_gate():
    above, horizon, below = (compare(CASES[name]) for name in ("above", "horizon", "below"))
    assert isclose(above["acceptance"] + below["acceptance"], 1, rel_tol=1e-12)
    assert isclose(horizon["estimate"], horizon["planar"] / 2)
    assert 0.15 < below["acceptance"] < 0.16
    assert 1.47 < below["relative_error"] < 1.49
