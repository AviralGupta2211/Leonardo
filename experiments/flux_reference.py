"""Direct solid-angle quadrature for a unit-radiance spherical emitter.

Use incoming directions (mu = L.z, azimuth from the mirror direction), so
domega = dmu dphi and clipping to the upper hemisphere is just mu >= 0.
"""

from functools import cache
from heapq import heappop, heappush
from itertools import pairwise
from math import asin, atan2, cos, fsum, hypot, isfinite, pi, sin, sqrt
from numbers import Real

Vec3 = tuple[float, float, float]


def _number(value: Real, name: str) -> float:
    if isinstance(value, Real) and not isinstance(value, bool):
        try:
            x = float(value)
            if isfinite(x):
                return x
        except OverflowError:
            pass
    raise ValueError(f"{name} must be a finite real number")


def _unit(vector: Vec3, name: str) -> Vec3:
    try:
        x, y, z = vector
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must have three components") from exc
    x, y, z = (_number(a, name) for a in (x, y, z))
    length = hypot(x, y, z)
    if abs(length - 1) > 1e-7:
        raise ValueError(f"{name} must have unit length")
    return x / length, y / length, z / length


@cache
def _rule(n):
    """Gauss-Legendre on [0, 1]. Only solve for the positive roots (even n)."""
    nodes = []
    for i in range(n // 2):
        x = cos(pi * (i + 0.75) / (n + 0.5))
        for _ in range(16):
            p, prev = 1.0, 0.0
            for j in range(1, n + 1):
                p, prev = ((2 * j - 1) * x * p - (j - 1) * prev) / j, p
            dp = n * (prev - x * p) / (1 - x * x)
            if abs(p / dp) < 2e-16:
                break
            x -= p / dp
        else:
            raise ArithmeticError("Gauss-Legendre iteration failed")
        w = 1 / ((1 - x * x) * dp * dp)
        nodes.extend((((1 - x) / 2, w), ((1 + x) / 2, w)))
    return nodes


def _adaptive(f, cuts, order):
    """Refine the largest estimated error relative to the entire band."""
    panels = []

    def add(lo, hi):
        width = hi - lo

        def estimate(n):
            return width * fsum(w * f(lo + width * x) for x, w in _rule(n))

        coarse, fine = estimate(order), estimate(2 * order)
        heappush(panels, (-abs(fine - coarse), lo, hi, fine))

    for a, b in pairwise(cuts):
        add(a, b)
    while True:
        total = fsum(p[3] for p in panels)
        # Bound work if roundoff dominates at an almost tangent glint.
        if len(panels) >= 128 or -fsum(p[0] for p in panels) <= 2e-12 * total:
            return total
        _, lo, hi, _ = heappop(panels)
        mid = (lo + hi) / 2
        add(lo, mid)
        add(mid, hi)


def _azimuth(offset, limit, k, peak, order):
    """Integrate (1 + peak / (1 + (1/k² - 1) sin²(phi/2)))² over one arc.

    Separate the constant term. Stretch the narrow peak with
    tan(phi/2) = k tan(q). The reciprocal denominator becomes
    b = cos²(q) + k² sin²(q), and dphi = 2 k dq / b. Thus even at
    grazing incidence we only need to sample a smooth trigonometric function.
    """
    if limit == pi:
        return 2 * pi * (1 + k * peak * (2 + peak * (1 + k * k) / 2))
    start, end = (offset - limit) / 2, (offset + limit) / 2
    x, y = k * cos(start), sin(start)
    # Oriented angle between transformed endpoints, including arcs that
    # cross the azimuth seam. Use the original span for tiny emitters.
    span = atan2(k * sin(limit), x * k * cos(end) + y * sin(end))
    q0 = atan2(y, x)
    mean = fsum(
        w * (cos(q0 + span * t) ** 2 + (k * sin(q0 + span * t)) ** 2) for t, w in _rule(order)
    )
    return 2 * (limit + k * peak * span * (2 + peak * mean))


def _integrate(v, axis, radius, rough, order):
    vx, vy, nv = v
    ax, ay, nz = axis
    if nz <= -radius:
        return 0.0
    sv, sa = hypot(vx, vy), hypot(ax, ay)
    offset = atan2(abs(vx * ay - vy * ax), -(vx * ax + vy * ay))
    alpha = rough * rough
    a2 = alpha * alpha
    # G1(V) / nv is finite even in the grazing limit.
    factor = a2 / (2 * pi * (nv + hypot(nv, alpha * sv)))

    def ring(mu, s, limit):
        # H = V + L before normalization. Its GGX denominator is
        # A + 4 sv s sin²(phi/2), A = (sv - s)² + alpha² H.z².
        # Compute A / H.z² without subtracting nearly equal sines.
        hz = mu + nv
        delta = (mu - nv) / (s + sv) if hz < 1 else (sv - s) / hz
        d = a2 + delta * delta
        k = hz * sqrt(d / (hz * hz * d + 4 * sv * s))
        peak = (1 - a2) / d
        g1 = 2 * mu / (mu + hypot(mu, alpha * s))
        return factor * g1 * _azimuth(offset, limit, k, peak, order)

    def band(low, height, sample):
        # A sine-squared map smooths both tangencies. Seed panels at the
        # mirror and on both flanks so a narrow glint cannot hide between nodes.
        def mapped(theta):
            u, t = sin(theta) ** 2, cos(theta) ** 2
            return sin(2 * theta) * sample(low + height * u, u, t)

        width = alpha * (sv + alpha)
        cuts = [0.0, pi / 2]
        for mu in (alpha, nv - width, nv, nv + width):
            if low < mu < low + height:
                cuts.append(asin(sqrt(min(1.0, (mu - low) / height))))
        return height * _adaptive(mapped, sorted(set(cuts)), order)

    c = sqrt((1 - radius) * (1 + radius))
    half = sa * radius
    # The rim spans mu = nz*c +/- half. At a fraction t down from its
    # top, the rim's horizontal coordinates in the axis frame are
    # (sa*c - nz*r*(1-2t), +/- 2r sqrt(t(1-t))). This avoids acos near 1.
    top_x = sa * c - nz * radius
    result = 0.0
    if half:
        if nz >= radius:
            low = (nz - radius) * (nz + radius) / (nz * c + half)
            height = 2 * half
            fraction = 1.0
        else:
            low = 0.0
            height = nz * c + half
            if nz < 0:
                height = (radius + nz) * (radius - nz) / (half - nz * c)
            fraction = min(1.0, height / (2 * half))

        def partial(mu, u, t):
            down = fraction * t
            up = u + (1 - fraction) * t
            x = top_x + 2 * nz * radius * down
            y = 2 * radius * sqrt(down * up)
            return ring(mu, hypot(x, y), atan2(y, x))

        result = band(low, height, partial)
    if sa < radius and nz > 0:
        # Complete rings from the highest point on the rim to the pole.
        low = nz * c + half
        height = top_x * top_x / (1 + low)

        def full(mu, u, t):
            return ring(mu, sqrt(height * t * (2 - height * t)), pi)

        result += band(low, height, full)
    return result


def integrate(v: Vec3, axis: Vec3, radius: float, rough: float) -> float:
    """Return the GGX response with unit Fresnel and separable Smith masking.

    Unit vectors point from the surface to the eye and emitter center, with
    normal +Z. Length errors up to 1e-7 are normalized. Radius is R/d, the
    sine of the cap half-angle. Perceptual roughness gives alpha = rough².
    """
    v, axis = _unit(v, "v"), _unit(axis, "axis")
    radius, rough = _number(radius, "radius"), _number(rough, "rough")
    if v[2] <= 0:
        raise ValueError("v.z must be positive")
    if not 0 < radius < 1:
        raise ValueError("radius must be in (0, 1)")
    if not 0.1 <= rough <= 1:
        raise ValueError("rough must be in [0.1, 1]")
    return _integrate(v, axis, radius, rough, 12)
