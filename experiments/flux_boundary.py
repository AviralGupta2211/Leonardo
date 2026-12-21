"""GGX slope probability of a spherical light, without any Smith or Fresnel factors."""

from functools import lru_cache
from math import atan2, cos, fsum, hypot, pi, sqrt, tau

Vec = tuple[float, float, float]


@lru_cache(maxsize=32)
def gauss_legendre(order: int) -> tuple[tuple[float, float], ...]:
    """Return immutable (node, weight) pairs on [-1, 1], in increasing order."""
    if not isinstance(order, int) or order < 1:
        raise ValueError("order must be a positive integer")
    pairs = []
    for i in range(order // 2):
        x = cos(pi * (i + 0.75) / (order + 0.5))
        for _ in range(16):
            prev, poly = 1.0, x
            for k in range(2, order + 1):
                prev, poly = poly, ((2 * k - 1) * x * poly - (k - 1) * prev) / k
            derivative = order * (prev - x * poly) / (1 - x * x)
            step = poly / derivative
            if abs(step) < 2e-16:
                break
            x -= step
        pairs.append((-x, 2 / ((1 - x * x) * derivative**2)))
    middle = []
    if order % 2:
        # P'_n(0) = n P_{n-1}(0).
        derivative = float(order)
        for k in range(2, order, 2):
            derivative *= (1 - k) / k
        middle.append((0.0, 2 / derivative**2))
    return tuple(pairs + middle + [(-x, w) for x, w in reversed(pairs)])


@lru_cache(maxsize=32)
def _paired_rule(order):
    return tuple(
        (x * x, 1 - x * x, x * x * (1 - x * x), 2 * w if x else w)
        for x, w in gauss_legendre(order)
        if x >= 0
    )


def _panel(p, q, r, rule):
    """Integrate one homogeneous quadratic Bezier arc, in units of 1/(2 pi)."""
    # A fractional linear change of parameter gives equal endpoint norms.
    lp, lr = hypot(*p), hypot(*r)
    scale = sqrt(lp) * sqrt(lr)
    px, py, pz = p[0] / lp, p[1] / lp, p[2] / lp
    qx, qy, qz = q[0] / scale, q[1] / scale, q[2] / scale
    rx, ry, rz = r[0] / lr, r[1] / lr, r[2] / lr

    # H(t) = A + B t + C t^2, -1 <= t <= 1.
    ax, ay, az = (px + rx + 2 * qx) / 4, (py + ry + 2 * qy) / 4, (pz + rz + 2 * qz) / 4
    bx, by, bz = (rx - px) / 2, (ry - py) / 2, (rz - pz) / 2
    cx, cy, cz = ax - qx, ay - qy, az - qz
    d0 = ax * ax + ay * ay + az * az
    d1 = 2 * (ax * bx + ay * by + az * bz)
    d4 = cx * cx + cy * cy + cz * cz

    # Bound the nonconstant Chebyshev terms of |H|^2 on a Bernstein ellipse.
    # Split before sampling, so even a peak between all nodes is detected.
    if 1.65 * abs(d0 - 1) + 2.33 * abs(d1) + 2.45 * d4 > (1 + d0) / 2 - d4 / 8:
        left = (px + qx) / 2, (py + qy) / 2, (pz + qz) / 2
        right = (rx + qx) / 2, (ry + qy) / 2, (rz + qz) / 2
        mid = ax, ay, az
        return _panel((px, py, pz), left, mid, rule) + _panel(mid, right, (rx, ry, rz), rule)

    n0 = ax * by - ay * bx
    n1 = 2 * (ax * cy - ay * cx)
    n2 = bx * cy - by * cx
    # Average the two rational values at +/-sqrt(s) before multiplying by weight.
    result = 0.0
    for s, u, su, weight in rule:
        even = d0 * u + s - d4 * su
        result += weight * ((n0 + n2 * s) * even - n1 * d1 * su) / (even * even - d1 * d1 * su * u)
    return result


def _horizon(x, y, w, a, cosine, sine):
    """Exact flux times 2 pi on the equator from -beta to +beta."""
    p = hypot(x, y)
    low = hypot(w * w / (1 + p), a * w)
    high = hypot(1 + p, a * w)
    # Stable half-angle primitive, including when -v.xy points at an endpoint.
    offset = p * cosine + x
    if x < -0.5 * p:
        offset = (abs(y) - p * sine) * (abs(y) + p * sine) / (p * cosine - x)
    angle = atan2(low * high * sine, low * low * cosine + 2 * offset)
    return atan2(sine, cosine) + (1 - a * a) * (w / low) * (w / high) * angle


def mass(v: Vec, axis: Vec, radius: float, rough: float, order: int = 16) -> float:
    """Return unweighted GGX slope mass for a cap clipped to light.z > 0.

    Supply unit directions away from the surface, v.z > 0, radius = R/d
    in [0, 1], rough in [0.1, 1]. Order is per accepted rim panel.
    """
    vx, vy, w = v
    ux, uy, z = axis
    if not (0 < w <= 1 and 0 <= radius <= 1 and 0.1 <= rough <= 1):
        raise ValueError("expected v.z in (0, 1], radius in [0, 1] and rough in [0.1, 1]")
    rule = _paired_rule(order)
    if radius == 0:
        return 0.0

    a = rough * rough
    r = radius
    c = sqrt((1 - r) * (1 + r))
    s = hypot(ux, uy)
    # r² - z² = s² - c². Use the small components near a pole.
    if abs(z) > 0.8 and r > 0.8:
        gap, span = s - c, s + c
    else:
        gap, span = r - abs(z), r + abs(z)
    if z < 0 and gap <= 0:
        return 0.0
    if not s and r == 1:
        # Entire upper hemisphere. Its only boundary is the equator.
        k = (1 - a * a) * w
        return 0.5 + 0.5 * k / hypot(k, 2 * a)

    # Rotate around N so axis = (s, 0, z).
    if s:
        ux, uy = ux / s, uy / s
        x, y = vx * ux + vy * uy, vy * ux - vx * uy
    else:
        # Any azimuth is valid. Put the closest rim point at a panel end.
        x, y = hypot(vx, vy), 0.0

    def point(lx, ly, lz):
        # Near opposite grazing directions, recover the radial component
        # from the two unit lengths instead of subtracting numbers near 1.
        hx, hy = x + lx, y + ly
        if abs(lx - x) > 1:
            hx = ((w - lz) * (w + lz) + (y - ly) * hy) / (lx - x)
        elif abs(ly - y) > 1:
            hy = ((w - lz) * (w + lz) + (x - lx) * hx) / (ly - y)
        return hx, hy, a * (w + lz)

    # H(t) = E + U cos(t) + V sin(t), with Z premultiplied by a.
    dx, dz = -r * z, a * r * s
    height = c * z + r * s if z >= 0 else gap * (span / (r * s - c * z))
    top = point(c * s + dx, 0, height)
    horizon = 0.0
    arcs = []
    h = sqrt(0.5)
    if z > 0:
        start, end = point(c * s, r, c * z), point(c * s, -r, c * z)
        arcs.append((start, (h * top[0], h * start[1], h * top[2]), top))
        arcs.append((top, (h * top[0], h * end[1], h * top[2]), end))
    if gap <= 0:
        bottom = point(c * s - dx, 0, -gap * span / height)
        arcs.append((end, (h * bottom[0], h * end[1], h * bottom[2]), bottom))
        arcs.append((bottom, (h * bottom[0], h * start[1], h * bottom[2]), start))
    else:
        delta = gap if gap == span else sqrt(gap) * sqrt(span)
        cb, sb = c / s, delta / s
        horizon = _horizon(x, y, w, a, cb, sb)
        # Endpoints are the same horizon points for both integrals.
        first, last = point(cb, sb, 0), point(cb, -sb, 0)
        if z > 0:
            # Remaining sweep T - pi/2 at either end.
            ch = sqrt((1 + sb / r) / 2)
            sh = c * z / (2 * r * s * ch)
            qz = ch * a * w + sh * dz * (sb / r)
            qx = ch * first[0] + sh * dx * (sb / r)
            arcs.append((first, (qx, ch * start[1], qz), start))
            arcs.append((end, (qx, ch * end[1], qz), last))
        else:
            # Sweep T on each side of the highest point.
            ch = sqrt((1 - c * z / (r * s)) / 2)
            sh = sb / (2 * r * ch)
            qx, qz = ch * top[0], ch * top[2]
            arcs.append((first, (qx, ch * y + sh * r, qz), top))
            arcs.append((top, (qx, ch * y - sh * r, qz), last))

    flux = fsum([horizon] + [_panel(*arc, rule) for arc in arcs])
    return min(1.0, max(0.0, flux / tau))
