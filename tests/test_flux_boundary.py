from math import acos, asin, atan, cos, fsum, hypot, pi, sin, sqrt, tau

import pytest

from experiments.flux_boundary import gauss_legendre, mass

N = (0.0, 0.0, 1.0)


def _dir(z, phi=0.0):
    s = sqrt((1 - z) * (1 + z))
    return s * cos(phi), s * sin(phi), z


def _light_integral(v, axis_z, r, rough, n):
    """Independent surface integral in (light.z, azimuth), for caps missing N."""
    vx, vy, w = v
    z = axis_z
    s = sqrt(1 - z * z)
    c = sqrt(1 - r * r)
    assert z < c
    lo, hi = max(0.0, c * z - r * s), c * z + r * s
    a2 = rough**4
    rule = gauss_legendre(n)
    total = 0.0
    for t, wt in rule:
        # Ease both endpoints to remove square-root behavior in azimuth width.
        u = (1 + t) * pi / 4
        h = lo + (hi - lo) * sin(u) ** 2
        dh = (hi - lo) * sin(2 * u) * pi / 4
        radial = sqrt(1 - h * h)
        limit = acos((c - z * h) / (s * radial))
        for f, wf in rule:
            x, y = radial * cos(f * limit), radial * sin(f * limit)
            # d omega_h / d omega_l = 1 / (4 v.half), normalized GGX D * half.z.
            length2 = (x + vx) ** 2 + (y + vy) ** 2 + (w + h) ** 2
            nz2 = (w + h) ** 2 / length2
            density = a2 * (w + h) / (2 * pi * length2 * (1 + (a2 - 1) * nz2) ** 2)
            total += wt * wf * dh * limit * density
    return total


@pytest.mark.parametrize(
    "v,z,r,rough",
    [
        (_dir(0.8, 2.1), 0.6, 0.32, 0.55),  # whole rim
        (_dir(0.6, 2.8), 0.5, 0.5, 0.7),  # lower tangent
        (_dir(0.25, 2.7), 0.15, 0.45, 0.8),  # clipped, center above
        (_dir(0.55, 3.2), -0.25, 0.65, 0.72),  # clipped, center below
        (_dir(0.8, 0.4), -0.5999, 0.6, 0.16),  # thin crescent
        (_dir(0.6, pi - 0.003), 0.6, 0.016, 0.1),  # small bright cap
    ],
)
def test_against_light_space_integral(v, z, r, rough):
    reference = _light_integral(v, z, r, rough, 48)
    assert _light_integral(v, z, r, rough, 32) == pytest.approx(reference, abs=3e-12)
    assert mass(v, _dir(z), r, rough) == pytest.approx(reference, abs=3e-12)


@pytest.mark.parametrize("rough", [0.1, 0.37, 1.0])
def test_centered_disk(rough):
    for r in (1e-5, 0.02, 0.4, 0.99, 1.0):
        slope = r / (1 + sqrt(1 - r * r))
        expected = slope**2 / (rough**4 + slope**2)
        assert mass(N, N, r, rough) == pytest.approx(expected, rel=2e-13)


@pytest.mark.parametrize("w", [0.8, 0.05, 0.002, 0.000002])
def test_glint_crossing_polar_rim(w):
    # Off-center circular slope disk. At small w the peak spans far less
    # than a uniform nodal spacing.
    v = _dir(w, 0.713)
    p = hypot(*v[:2])
    for offset in (-0.45, 0, 0.45):
        r = min(1 - 2e-16, p + offset * w * 0.01)
        c = sqrt((1 - r) * (1 + r))
        k = 0.01 * (w + c)
        diff = (w - c) * (w + c)
        expected = 0.5 + 0.5 * (diff - k * k) / hypot(diff, k * k, sqrt(2) * k * hypot(p, r))
        assert mass(v, N, r, 0.1) == pytest.approx(expected, abs=2e-13)


@pytest.mark.parametrize("w", [1.0, 0.5, 0.001, 1e-9])
@pytest.mark.parametrize("rough", [0.1, 0.5, 1.0])
def test_hemisphere_partition_and_symmetry(w, rough):
    v = _dir(w, 1.2)
    a = rough**2
    k = (1 - a * a) * w
    whole = 0.5 * (1 + k / hypot(k, 2 * a))
    assert mass(v, N, 1, rough) == pytest.approx(whole, abs=1e-14)
    for axis in (_dir(0.73, 0.33), _dir(-0.35, 1.2), _dir(0.0, 2.5)):
        other = tuple(-x for x in axis)
        parts = mass(v, axis, 1, rough) + mass(v, other, 1, rough)
        assert parts == pytest.approx(whole, abs=2e-13)
    symmetric = mass(_dir(w), (0, 1, 0), 1, rough)
    assert symmetric == pytest.approx(whole / 2, abs=2e-13)


def test_horizon_cuts_cap_in_half_at_normal_view_for_uniform_light_density():
    for r in (0.01, 0.6, 0.99):
        expected = (1 - sqrt(1 - r * r)) / 4
        assert mass(N, (0, 1, 0), r, 1) == pytest.approx(expected, abs=1e-15)


@pytest.mark.parametrize("r", [0.8, 0.01, 1e-7])
def test_glint_on_vertical_rim_has_only_horizon_flux(r):
    # v.x + light.x vanishes on the entire rim. Integrate the remaining
    # symmetric arc by the tangent half-angle substitution about its center.
    p = sqrt((1 - r) * (1 + r))
    a = 0.01
    low = hypot(r * r / (1 + p), a * r)
    high = hypot(1 + p, a * r)
    angle = 2 * atan(high * r / (low * (1 + p)))
    expected = (asin(r) + (1 - a * a) * r * r * angle / (low * high)) / tau
    assert mass((-p, 0, r), (1, 0, 0), r, 0.1) == pytest.approx(expected, rel=1e-12)


def test_almost_vertical_hemisphere_has_a_thin_complement():
    s = 1e-7
    z = sqrt(1 - s * s)
    v = (0, sqrt(0.99), 0.1)
    sliver = mass(v, (-s, 0, -z), 1, 0.1)
    assert sliver > 0
    total = sliver + mass(v, (s, 0, z), 1, 0.1)
    assert total == pytest.approx(mass(v, N, 1, 0.1), abs=2e-14)


def test_rotation_clipping_and_order():
    v, axis = _dir(0.015, pi + 0.014), _dir(0.01)
    expected = mass(v, axis, 0.018, 0.1, order=32)
    assert 0.1 < expected < 0.9
    for angle in (0, 0.37, 3.0):
        result = mass(_dir(0.015, pi + 0.014 + angle), _dir(0.01, angle), 0.018, 0.1, 15)
        assert result == pytest.approx(expected, abs=2e-12)


def test_empty_and_hidden():
    assert mass(N, N, 0, 0.1) == 0.0
    assert mass(N, _dir(-0.6), 0.6, 0.4) == 0.0
    assert mass(N, _dir(-0.6), 0.4, 1) == 0.0
    assert mass(N, (0, 0, -1), 1, 0.1) == 0.0


def test_rule_and_invalid_inputs():
    for n in (1, 5, 16):
        rule = gauss_legendre(n)
        assert len(rule) == n
        for k in range(0, 2 * n, 2):
            assert fsum(w * x**k for x, w in rule) == pytest.approx(2 / (k + 1), abs=3e-15)
    for args in [((1, 0, 0), N, 1, 1), (N, N, 1.01, 0.1), (N, N, 1, 0), (N, N, 1, 1, 0)]:
        with pytest.raises(ValueError):
            mass(*args)
