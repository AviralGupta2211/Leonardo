"""Smith correction to GGX slope mass by conditional first moments.

Write H = v + l, h = H.z, B = H.H, a = rough², Q = B - (1-a²)h².
Under reflection the slope measure in d(l.z) d(phi) is

    dM = a²/(4 pi) * 2h B/Q².

The projected first moment is particularly simple: w + v.xy.m = B/(2h)
for w = v.z and m = H.xy/h. Thus the two angular integrals we need are
of 2h B/Q² and (B/Q)². Smith G1(l) is constant around each such arc.
Estimate the mean weight by dividing the two height quadratures, then
apply it to the more accurate boundary mass. This retains the correlation
between slope and light-side masking, even for a sliver above the horizon.
"""

from functools import lru_cache
from itertools import pairwise
from math import atan2, hypot, pi, sqrt, tau

from experiments.flux_boundary import Vec, gauss_legendre, mass


@lru_cache(maxsize=32)
def _rule(order):
    # Cubic change of variable with zero derivative at both tangencies.
    return tuple(
        ((1 + t) ** 2 * (2 - t) / 4, (1 - t) ** 2 * (2 + t) / 4, 0.75 * w * (1 - t * t))
        for t, w in gauss_legendre(order)
    )


def _arc(x, y, s, co, so, k):
    """Return integrals of 1, A/Q, (A/Q)², where A = min_phi Q.

    Q/A = 1 + (1/k² - 1) sin²(phi/2). Put tan(phi/2) = k tan(q).
    Then (A/Q) dphi = 2k dq and A/Q = cos²(q) + k² sin²(q).
    Difference and sum angles below use both endpoints together, avoiding
    subtraction of nearly equal arctangents and handling the azimuth seam.
    """
    limit = atan2(y, x)
    # Rationalize cos(limit) - cos(offset) near the mirror meridian.
    diff = x - s * co
    if abs(x + s * co) > 0.5 * s:
        diff = (s * so - y) * (s * so + y) / (x + s * co)
    k2 = k * k
    common = k2 * (x + s * co)
    sn, cs = 2 * k * y, common + diff
    span = atan2(sn, cs)
    # sin(span) cos(q_end + q_start)
    cross = sn * (common - diff) / (sn * sn + cs * cs)
    return 2 * limit, 2 * k * span, k * ((1 + k2) * span + (1 - k2) * cross)


def _rim_cuts(w, s, z, co, so, c, r, a):
    """Seed the sharp transition where an arc gains the mirror azimuth.

    In the mirror meridian, the rim satisfies b sqrt(1-mu²) + z mu = c.
    Also cut on both flanks about two GGX widths away. A transverse
    displacement ±2a(w+mu) adds ±2a lateral (w+mu) to the dot product.
    This split matters when the meridian is tangent.
    """
    b, lateral = s * co, s * so
    cuts = []
    flank = 2 * a * lateral
    for shift in (0.0, flank, -flank) if flank else (0.0,):
        dz, dc = z + shift, c - w * shift
        norm2 = b * b + dz * dz
        # norm2 - dc², without cancellation for small emitters
        disc = (r - lateral) * (r + lateral) + shift * (2 * (z + w * c) + shift * (1 - w * w))
        if not norm2 or (disc < 0 and (shift != 0 or b <= 0)):
            continue
        # For a near miss use the distance of the complex roots from
        # the real axis as a scale on either side of closest approach.
        chord = sqrt(abs(disc))
        for side in (-chord, chord):
            if b * dc - dz * side > 0:
                cuts.append((dz * dc + b * side) / norm2)
    return cuts


def _bands(s, z, c, r):
    """Yield (bottom, height, fraction of rim height) with 0 for full rings."""
    gap = (s - c) * (s + c) if abs(z) > 0.8 and r > 0.8 else (r - abs(z)) * (r + abs(z))
    if z < 0 and gap <= 0:
        return
    top = c * z + r * s if z >= 0 else gap / (r * s - c * z)
    if s:
        if gap <= 0:
            yield -gap / top, 2 * r * s, 1.0
        else:
            yield 0.0, top, min(1.0, top / (2 * r * s))
    if z > 0 and s < r:
        yield top, (c * s - r * z) ** 2 / (1 + top), 0.0


def _moments(v, axis, r, a, order):
    """Estimate slope mass and masked projected moment in the same pass."""
    vx, vy, w = v
    ax, ay, z = axis
    p, s = hypot(vx, vy), hypot(ax, ay)
    a2 = a * a
    rule = _rule(order)
    c = sqrt((1 - r) * (1 + r))
    top_x = c * s - r * z
    if p and s:
        co = -(vx * ax + vy * ay) / (p * s)
        so = abs(vx * ay - vy * ax) / (p * s)
        crossings = _rim_cuts(w, s, z, co, so, c, r, a)
    else:
        co, so = 1.0, 0.0
        crossings = []

    # Spread outward from the mirror on the scale of the GGX peak.
    width = 2 * a * (p + a)
    den = num = 0.0
    for low, height, fraction in _bands(s, z, c, r):
        if not height:
            continue
        cuts = [0.0, 1.0]
        # Resolve the light-side Smith transition if far from the mirror.
        if low < a and height > 5 * a and w > 3 * a:
            cuts.append((a - low) / height)
        if fraction:
            for crossing in crossings:
                if low < crossing < low + height:
                    cuts.append((crossing - low) / height)
        for sign in (-1, 1):
            step = width
            while step < 1:
                t = (w - low + sign * step) / height
                if 0 < t < 1:
                    cuts.append(t)
                step *= 5
        for left, right in pairwise(sorted(set(cuts))):
            scale = height * (right - left)
            for u, t, weight in rule:
                up = left * t + right * u
                down = (1 - left) * t + (1 - right) * u
                mu = low + height * up
                if fraction:
                    # Coordinates of the positive-azimuth rim endpoint.
                    d = fraction * down
                    x = top_x + 2 * z * r * d
                    y = 2 * r * sqrt(d * (up + (1 - fraction) * down))
                    radial = hypot(x, y)
                else:
                    radial = sqrt(height * down * (1 + mu))
                h = w + mu
                # Rationalize (p-radial)/h near opposing grazing directions.
                delta = (mu - w) / (p + radial) if h < 1 else (p - radial) / h
                d0 = a2 + delta * delta  # A/h²
                k = h * sqrt(d0 / (h * h * d0 + 4 * p * radial))
                peak = (1 - a2) / d0
                if fraction:
                    i0, i1, i2 = _arc(x, y, radial, co, so, k)
                else:
                    i0, i1, i2 = tau, tau * k, pi * k * (1 + k * k)
                # B/Q = 1 + peak A/Q. The common term integrates (B/Q)(A/Q).
                moment = i1 + peak * i2
                g1 = 2 * mu / (mu + hypot(mu, a * radial))
                den += scale * weight * 2 * moment / (h * d0)
                num += scale * weight * g1 * (i0 + peak * (i1 + moment))

    return den * a2 / (4 * pi), num * a2 / (4 * pi)


def corrected(v: Vec, axis: Vec, radius: float, rough: float, order: int = 8) -> float:
    """Approximate unit-Fresnel, separable Smith GGX for a spherical light.

    As for flux_boundary.mass, use unit directions away from the surface,
    N = +Z, v.z > 0, radius = sin(half-angle) in [0,1], rough in [0.1,1].
    Order is per boundary panel and height interval, with at most one
    doubling if the two mass estimates disagree. This is an error indicator,
    not a bound on the masked moment.
    """
    base = mass(v, axis, radius, rough, order)
    if not radius or (radius < 1 and axis[2] <= -radius):
        return 0.0
    a = rough * rough
    w = v[2]
    # G1(v)/w stays finite all the way to grazing.
    view = 2 / (w + hypot(w, a * hypot(v[0], v[1])))
    den, num = _moments(v, axis, radius, a, order)
    if abs(den - base) > 2e-4 * base and max(den, base) > 1e-9:
        base = mass(v, axis, radius, rough, 2 * order)
        den, num = _moments(v, axis, radius, a, 2 * order)
    # Signed boundary flux can cancel for tiny or thin caps. In this
    # regime use the positive moment quadrature directly.
    if base > 1e-9 and den > 0:
        num *= base / den
    return min(1.0, max(0.0, view * num))
