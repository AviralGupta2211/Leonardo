"""Scalar first-vertex MIS check in solid angle, with N = +Z.

One output channel, RGB sampling probabilities. Directions are unit vectors
pointing away from the vertex. No scene, renderer or random-number dependency.
"""

from dataclasses import dataclass
from itertools import pairwise
from math import asin, cos, fsum, hypot, pi, sin, sqrt, tau

from experiments.flux_boundary import gauss_legendre

Vec = tuple[float, float, float]


@dataclass(frozen=True)
class Surface:
    view: Vec
    rough: float
    f0: float
    diffuse: float
    p_spec: float

    @classmethod
    def material(cls, view: Vec, rough: float, base: Vec, metal: float, channel: int = 0):
        f0 = tuple(0.04 * (1 - metal) + metal * x for x in base)
        diffuse = tuple(0.96 * (1 - metal) * x for x in base)
        mean = sum(f0) / 3
        spec = mean + (1 - mean) * (1 - view[2]) ** 5
        p = spec / (spec + sum(diffuse) / 3 + 1e-8)
        return cls(view, rough, f0[channel], diffuse[channel], min(0.98, max(0.08, p)))


@dataclass(frozen=True)
class Response:
    target: float  # path BRDF times cosine
    pdf: float  # full BSDF proposal per steradian
    unit: float  # separable Smith, F=1, times cosine


def transport(surface: Surface, direction: Vec) -> Response:
    x, y, mu = direction
    if mu <= 0:
        return Response(0.0, 0.0, 0.0)
    vx, vy, w = surface.view
    length = hypot(x + vx, y + vy, mu + w)
    nh = min(1.0, (mu + w) / length)
    lh = min(1.0, length / 2)
    a2 = surface.rough**4
    d = a2 / (pi * (1 - nh * nh + a2 * nh * nh) ** 2)
    lv = sqrt(a2 + (1 - a2) * w * w)
    ll = sqrt(a2 + (1 - a2) * mu * mu)
    reflection = d / (2 * (w + lv))
    pdf = (1 - surface.p_spec) * mu / pi + surface.p_spec * reflection
    f = surface.f0 + (1 - surface.f0) * (1 - lh) ** 5
    target = surface.diffuse * mu / pi + f * d * mu / (2 * (mu * lv + w * ll))
    return Response(target, pdf, reflection * (2 * mu / (mu + ll)))


@dataclass(frozen=True)
class Light:
    axis: Vec
    radius: float  # R/d after the path's cap clamp
    radiance: float
    coefficient: float  # frozen before sampling, excludes radiance

    @property
    def omega(self) -> float:
        return tau * self.radius**2 / (1 + sqrt(1 - self.radius**2))

    def contains(self, direction: Vec) -> bool:
        # Test the forward ray's perpendicular distance. For a tiny cap,
        # comparing the squared cosine with 1 - radius**2 loses the entire cap.
        ax, ay, az = self.axis
        x, y, z = direction
        along = ax * x + ay * y + az * z
        return along > 0 and hypot(ax - along * x, ay - along * y, az - along * z) < self.radius


def light_factor(omega: float, pdf: float) -> float:
    """Power weight divided by light PDF, for a direction sampled on this cap."""
    return omega / (1 + (omega * pdf) ** 2)


def bsdf_factor(omega: float, pdf: float) -> float:
    """Power weight divided by BSDF PDF, extended by zero at pdf=0."""
    return pdf * omega**2 / (1 + (omega * pdf) ** 2)


def bsdf_control(lights: tuple[Light, ...], direction: Vec, response: Response) -> float:
    """Amount to subtract once for the shared BSDF draw, before any tracing."""
    return response.unit * fsum(
        light.radiance * light.coefficient * bsdf_factor(light.omega, response.pdf)
        for light in lights
        if light.contains(direction)
    )


@dataclass(frozen=True)
class Moments:
    direct: float
    baseline: float
    controlled: float
    variance: float
    residual_variance: float
    blocked_light: float
    blocked_bsdf: float
    bsdf_debit: float


def _cap_nodes(light: Light, blocked: tuple[float, float], order: int):
    """Integrate in polar angle from the light axis and azimuth from its uphill side."""
    sx, sy, z = light.axis
    if sy != 0 or sx < 0 or (z != 0 and z < light.radius):
        raise ValueError("study needs an XZ cap fully above or centered on the horizon")
    lo, hi = blocked
    if not -pi <= lo <= hi <= pi:
        raise ValueError("blocked azimuth must lie in [-pi, pi]")
    rule = gauss_legendre(order)
    half_angle = asin(light.radius) / 2
    # Split at blocker edges and quadrants (also the horizon for a horizontal axis).
    for a, b in pairwise(sorted({-pi, -pi / 2, 0.0, pi / 2, pi, lo, hi})):
        for u, wu in rule:
            phi = (a + b + (b - a) * u) / 2
            tx, ty, tz = -z * cos(phi), sin(phi), sx * cos(phi)
            for t, wt in rule:
                theta = (1 + t) * half_angle
                s, c = sin(theta), cos(theta)
                direction = (sx * c + tx * s, ty * s, z * c + tz * s)
                yield direction, lo < phi < hi, wu * wt * (b - a) / 2 * half_angle * s


def moments(
    surface: Surface, light: Light, flux: float, blocked: tuple[float, float], order: int = 20
) -> Moments:
    """One light and one independent BSDF draw. Off-cap BSDF samples contribute zero.

    flux is an independently supplied integral of the unit proxy. The blocker
    covers a wedge in cap azimuth. Misses and null draws are never resampled.
    """
    omega = light.omega
    credit = light.radiance * light.coefficient * flux
    direct = blocked_light = blocked_bsdf = bsdf_debit = 0.0
    # Accumulate each technique's raw first and second moments separately.
    mean, second, residual, square = ([0.0, 0.0] for _ in range(4))
    for direction, hidden, dw in _cap_nodes(light, blocked, order):
        r = transport(surface, direction)
        lf = light_factor(omega, r.pdf)
        bf = bsdf_factor(omega, r.pdf)
        dl = light.radiance * light.coefficient * r.unit * lf
        db = bsdf_control((light,), direction, r)
        bsdf_debit += dw * r.pdf * db
        if hidden:
            blocked_light += dw / omega * dl
            blocked_bsdf += dw * r.pdf * db
        target = 0.0 if hidden else light.radiance * r.target
        direct += dw * target
        for i, (mass, factor, debit) in enumerate(((dw / omega, lf, dl), (dw * r.pdf, bf, db))):
            value = target * factor
            mean[i] += mass * value
            second[i] += mass * value**2
            residual[i] += mass * (value - debit)
            square[i] += mass * (value - debit) ** 2
    return Moments(
        direct,
        sum(mean),
        credit + sum(residual),
        sum(s - m * m for s, m in zip(second, mean)),
        sum(s - m * m for s, m in zip(square, residual)),
        blocked_light,
        blocked_bsdf,
        bsdf_debit,
    )
