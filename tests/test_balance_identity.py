"""Deterministic probability and moment checks for the depth-zero control."""

from dataclasses import replace
from math import pi, sqrt

import pytest

from experiments.balance_identity import (
    Light,
    Surface,
    bsdf_control,
    bsdf_factor,
    light_factor,
    moments,
    transport,
)
from experiments.flux_boundary import gauss_legendre
from experiments.flux_reference import integrate

N = (0.0, 0.0, 1.0)
BASE = (0.82, 0.42, 0.2)
SURFACE = Surface.material((-0.8, 0.0, 0.6), 0.5, BASE, 0.85)
LIGHT = Light((0.8, 0.0, 0.6), 0.55, 1.7, SURFACE.f0)
WEDGE = (0.1, 1.2)


def test_mixture_and_two_different_smith_terms():
    # Compute in terms of Smith Lambda and the VNDF half-vector Jacobian.
    w, mu = 0.6, 0.28
    s = Surface.material((-0.8, 0, w), 0.8, BASE, 0.5, channel=1)
    r = transport(s, (0.96, 0, mu))
    mean_f0 = 0.5 * (0.04 + 0.48)
    spec = mean_f0 + (1 - mean_f0) * (1 - w) ** 5
    p = spec / (spec + 0.96 * 0.5 * 0.48 + 1e-8)
    assert s.p_spec == pytest.approx(p, abs=1e-14)
    assert s.p_spec == Surface.material(s.view, s.rough, BASE, 0.5).p_spec
    assert Surface.material(N, 0.5, (1, 1, 1), 0).p_spec == 0.08
    assert Surface.material(N, 0.5, BASE, 1).p_spec == 0.98

    def masking(x):
        return (sqrt(1 + s.rough**4 * (1 / x**2 - 1)) - 1) / 2

    vh = sqrt((1 - 0.8 * 0.96 + w * mu) / 2)
    slope2 = (0.16 / (w + mu)) ** 2
    d = s.rough**4 * (1 + slope2) ** 2 / (pi * (s.rough**4 + slope2) ** 2)
    visible_normal = d * vh / (w * (1 + masking(w)))
    reflection = visible_normal / (4 * vh)
    f = 0.23 + 0.77 * (1 - vh) ** 5
    correlated = d / (4 * w * (1 + masking(w) + masking(mu)))
    assert r.pdf == pytest.approx(p * reflection + (1 - p) * mu / pi)
    assert r.target == pytest.approx(0.96 * 0.21 * mu / pi + f * correlated)
    assert r.unit == pytest.approx(reflection / (1 + masking(mu)))
    assert correlated > 1.05 * r.unit


def test_shared_bsdf_draw_debits_every_intersected_cap():
    near = Light(N, 0.75, 2.0, 0.25)
    far = Light((0.6, 0.0, 0.8), 0.8, 3.0, 0.65)
    miss = Light((0.6, 0.0, 0.8), 0.3, 7.0, 1.0)
    behind = Light((0.0, 0.0, -1.0), 0.9, 5.0, 1.0)
    r = transport(SURFACE, N)
    expected = 0
    for light in near, far:
        q = 1 / (2 * pi * (1 - sqrt(1 - light.radius**2)))
        expected += light.coefficient * light.radiance * r.unit * r.pdf / (q**2 + r.pdf**2)
        assert light_factor(light.omega, r.pdf) == pytest.approx(q / (q**2 + r.pdf**2))
    lights = near, miss, behind, far
    assert bsdf_control(lights, N, r) == pytest.approx(expected)
    down = (0.0, 0.0, -1.0)
    assert bsdf_control(lights, down, transport(SURFACE, down)) == 0
    assert bsdf_factor(near.omega, 0) == 0
    assert replace(near, radius=1e-10).contains(N)


def test_partial_occlusion_and_false_visibility_gates():
    flux = integrate(SURFACE.view, LIGHT.axis, LIGHT.radius, SURFACE.rough)
    m = moments(SURFACE, LIGHT, flux, WEDGE)
    refined = moments(SURFACE, LIGHT, flux, WEDGE, order=28)
    assert m.direct == pytest.approx(refined.direct, abs=1e-12)
    assert m.baseline == pytest.approx(m.direct, abs=1e-12)
    assert m.controlled == pytest.approx(m.direct, abs=1e-12)
    assert m.variance == pytest.approx(refined.variance, abs=1e-11)
    assert m.residual_variance == pytest.approx(refined.residual_variance, abs=1e-11)
    assert 0.49 < m.residual_variance / m.variance < 0.52

    # Omitting a debit adds its expected value back. With both gates, the
    # excess is exactly the unit flux in the shadow times radiance and gain.
    shadow = m.blocked_light + m.blocked_bsdf
    assert m.blocked_bsdf == pytest.approx(0.06812849341, abs=1e-10)
    assert m.blocked_light == pytest.approx(0.09041065252, abs=1e-10)
    assert m.controlled + shadow > 1.2 * m.direct
    assert m.bsdf_debit > 2 * shadow  # omit the entire BSDF subtraction


def test_fully_hidden_control_adds_noise_and_flux_error_is_bias():
    flux = integrate(SURFACE.view, LIGHT.axis, LIGHT.radius, SURFACE.rough)
    hidden = (-pi, pi)
    m = moments(SURFACE, LIGHT, flux, hidden)
    assert m.direct == m.baseline == m.variance == 0
    assert m.controlled == pytest.approx(0, abs=1e-12)
    assert m.residual_variance > 0.1
    assert m.blocked_light + m.blocked_bsdf == pytest.approx(
        LIGHT.radiance * LIGHT.coefficient * flux
    )
    shifted = moments(SURFACE, LIGHT, flux + 0.002, hidden)
    assert shifted.controlled == pytest.approx(0.002 * LIGHT.radiance * LIGHT.coefficient)
    assert shifted.residual_variance == m.residual_variance


@pytest.mark.parametrize("gain", [0.0, 0.23, -0.4])
def test_half_cap_below_horizon_keeps_full_cap_pdf(gain):
    light = replace(LIGHT, axis=(1.0, 0.0, 0.0), radius=0.65, coefficient=gain)
    flux = integrate(SURFACE.view, light.axis, light.radius, SURFACE.rough)
    m = moments(SURFACE, light, flux, WEDGE)
    assert m.direct == pytest.approx(0.25565235616808, abs=1e-11)
    assert m.controlled == pytest.approx(m.direct, abs=1e-11)
    if gain == 0:
        assert m.controlled == m.baseline
        assert m.variance == m.residual_variance


def test_moments_against_sampler_coordinates_at_normal_incidence():
    # Integrate each of the three sampling maps in its own uniform random
    # coordinate u. At V=N the VNDF has squared slope alpha^2 u/(1-u).
    s = Surface.material(N, 0.63, BASE, 0.4)
    light = Light(N, 0.8, 1.2, 0.32)
    flux = integrate(N, N, light.radius, s.rough)
    m = moments(s, light, flux, (-pi, -pi / 2))
    c = 0.6
    a2 = s.rough**4
    u_max = (1 - c) / (1 - c + a2 * (1 + c))
    maps = (
        (0, 1, 1, lambda u: 1 - u * (1 - c)),
        (1, 1 - s.p_spec, 1 - c * c, lambda u: sqrt(1 - u)),
        (1, s.p_spec, u_max, lambda u: (1 - u - a2 * u) / (1 - u + a2 * u)),
    )
    # The two BSDF branches share one random draw. Combine raw moments
    # before centering, keeping misses (including below-horizon draws) at zero.
    for gain, mean, variance in [
        (0, m.baseline, m.variance),
        (0.32, m.controlled, m.residual_variance),
    ]:
        first, second = [0.0, 0.0], [0.0, 0.0]
        for i, probability, end, sample in maps:
            for x, weight in gauss_legendre(32):
                mu = sample(end * (1 + x) / 2)
                r = transport(s, (sqrt(1 - mu * mu), 0.0, mu))
                q = 1 / (2 * pi * (1 - c))
                factor = (q, r.pdf)[i] / (q * q + r.pdf**2)
                for visible, fraction in [(0, 0.25), (1, 0.75)]:
                    mass = probability * weight * end / 2 * fraction
                    value = light.radiance * (visible * r.target - gain * r.unit) * factor
                    first[i] += mass * value
                    second[i] += mass * value**2
        assert sum(first) + gain * light.radiance * flux == pytest.approx(mean, abs=1e-11)
        assert sum(second) - sum(x * x for x in first) == pytest.approx(variance, abs=1e-11)
