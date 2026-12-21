"""Independent CPU checks for diskLobe. Run directly for a JSON error report."""

import json
from functools import cache
from itertools import product
from math import acos, asin, cos, degrees, fsum, hypot, pi, radians, sin, sqrt


def disk_lobe(r2, d2, a2):
    """Shader algebra in binary64. Arguments are squared radius, offset and width."""
    if r2 < 0 or d2 < 0 or a2 <= 0:
        raise ValueError("Expected nonnegative squared distances and positive width")
    u = r2 - d2 - a2
    v = 4 * r2 * a2
    t = sqrt(u * u + v)
    return 0.5 * v / (t * (t - u)) if u < 0 else 0.5 * (1 + u / t)


@cache
def _rule(order):
    """Gauss-Legendre nodes and weights on [0,1] via the Legendre recurrence."""
    if order < 2:
        raise ValueError("Need at least two nodes")
    nodes = []
    for i in range(order):
        x = cos(pi * (i + 0.75) / (order + 0.5))
        for _ in range(16):
            prev, p = 1.0, x
            for k in range(2, order + 1):
                prev, p = p, ((2 * k - 1) * x * p - (k - 1) * prev) / k
            derivative = order * (prev - x * p) / (1 - x * x)
            if abs(p / derivative) < 2e-16:
                break
            x -= p / derivative
        else:
            raise ArithmeticError("Legendre root did not converge")
        nodes.append(((1 + x) / 2, 1 / ((1 - x * x) * derivative**2)))
    return nodes


def planar_reference(r, d, a, order=24):
    """Integrate along rays from the kernel peak. Inputs here are lengths."""
    if min(r, d) < 0 or a <= 0:
        raise ValueError("Invalid disk or width")
    if r == 0:
        return 0.0
    gap = (d - r) * (d + r)
    a2 = a * a

    def mass(angle):
        # Angle measured from the transverse direction toward the disk center.
        if d > r:
            # sin(ray azimuth) = (r/d) cos(angle) removes the tangent singularity.
            half = r * sin(angle)
            mid = hypot(sqrt(gap), half)
            near, far = gap / (mid + half), mid + half
            # Difference of radial CDFs times the azimuth Jacobian half/mid.
            return 4 * half**2 * a2 / ((a2 + near**2) * (a2 + far**2))
        # Pair opposite rays through the origin, which is inside or on the disk.
        mid = d * sin(angle)
        far = hypot(sqrt(-gap), mid) + mid
        near = -gap / far
        return far**2 / (a2 + far**2) + near**2 / (a2 + near**2)

    # Resolve the narrow angular transition at a nearly tangent rim.
    end = pi / 2
    start = 0.0
    stop = min(end, max(a, sqrt(abs(gap))) / max(r, d))
    parts = []
    while start < end:
        width = stop - start
        parts.append(width * fsum(w * mass(start + x * width) for x, w in _rule(order)))
        start, stop = stop, min(end, 2 * stop)
    return fsum(parts) / pi


PLANAR_CASES = tuple(
    product(
        (1e-9, 0.02, 0.75),  # radius
        (0, 0.5, 0.999999, 1, 1.000001, 1.5, 10),  # offset / radius
        (1e-6, 0.02, 1, 10),  # width / radius
    )
)


def planar_summary():
    absolute = relative = refinement = 0.0
    for r, ratio, width in PLANAR_CASES:
        d, a = ratio * r, width * r
        reference = planar_reference(r, d, a)
        refined = planar_reference(r, d, a, order=48)
        error = abs(disk_lobe(r * r, d * d, a * a) - reference)
        absolute = max(absolute, error)
        relative = max(relative, error / reference)
        refinement = max(refinement, abs(reference - refined) / reference)
    return {
        "cases": len(PLANAR_CASES),
        "max_absolute_error": absolute,
        "max_relative_error": relative,
        "max_relative_reference_change_24_to_48": refinement,
    }


def _g1(mu, alpha):
    return 2 * mu / (mu + hypot(mu, alpha * sqrt(max(0, 1 - mu * mu))))


def sphere_reference(view, tilt, azimuth, r, rough, order=48):
    """Unit radiance and Fresnel. Angles in degrees from the normal.

    View points toward -x, so mirror has azimuth zero. Return GGX with and
    without separable Smith masking, and expected shader horizon acceptance.
    """
    if not (0 <= view < 90 and 0 <= tilt <= 180 and 0 < r <= 0.99999 and rough > 0):
        raise ValueError("Outside the exterior-light comparison domain")
    v, t, z = map(radians, (view, tilt, azimuth))
    nv, sv, nt, st = cos(v), sin(v), cos(t), sin(t)
    cz, sz = cos(z), sin(z)
    alpha = rough**2
    factor = alpha**2 / (4 * pi * nv)
    beta = asin(r)
    if nt <= -r:
        return 0.0, 0.0, 0.0
    # Split at the first ring tangent to the horizon. Cluster nodes there.
    split = min(beta, abs(pi / 2 - t))
    rule = _rule(order)
    smith, bare, accepted = [], [], []
    for x, w in rule:
        for theta, jac in (
            (split * (1 - x * x), 2 * split * x),
            (split + (beta - split) * x * x, 2 * (beta - split) * x),
        ):
            if not jac:
                continue
            c, s = cos(theta), sin(theta)
            # Local phi=0 points up the meridian toward the surface normal.
            limit = pi if st == 0 else acos(max(-1, min(1, -nt * c / (st * s))))
            if limit == 0:
                continue
            ring = w * jac * s * 2 * limit
            accepted.append(ring * c / (pi * r * r))
            for y, weight in rule:
                # Fold symmetric rings so a coplanar peak falls at a node cluster.
                if z == 0:
                    phi = y * y * limit
                    weight *= 2 * y
                else:
                    phi = (2 * y - 1) * limit
                nl = nt * c + st * s * cos(phi)
                radial = st * c - nt * s * cos(phi)
                side = s * sin(phi)
                hx = radial * cz - side * sz - sv
                hy = radial * sz + side * cz
                hz = nl + nv
                # Unnormalized H = L + V. Avoid subtracting nearly equal cosines.
                xy = hx * hx + hy * hy
                ratio = (xy + hz * hz) / (xy + (alpha * hz) ** 2)
                term = ring * weight * factor * ratio**2
                bare.append(term)
                smith.append(term * _g1(nl, alpha))
    return fsum(smith) * _g1(nv, alpha), fsum(bare), fsum(accepted)


# view, light tilt, light azimuth (degrees), radius/distance, perceptual roughness
CASES = {
    "tiny": (0, 0, 0, 1e-6, 0.1),
    "narrow": (0, 0, 0, 0.03, 0.1),
    "rim": (0, 30, 0, 0.5, 0.1),
    "wide cap": (0, 0, 0, 0.8, 0.5),
    "off axis": (0, 55, 0, 0.25, 0.5),
    "rough": (0, 0, 0, 0.8, 1.0),
    "oblique": (60, 60, 0, 0.05, 0.3),
    "grazing": (85, 85, 0, 0.01, 0.3),
    "along": (80, 75, 0, 0.02, 0.3),
    "across": (80, 80, degrees(2 * asin(sin(radians(2.5)) / sin(radians(80)))), 0.02, 0.3),
    "above": (85, 86, 0, 0.12, 0.5),
    "horizon": (85, 90, 0, 0.12, 0.5),
    "below": (85, 94, 0, 0.12, 0.5),
}


def compare(case, order=48):
    view, tilt, azimuth, r, rough = case
    v, t, z = map(radians, (view, tilt, azimuth))
    d2 = 4 * (sin((v - t) / 2) ** 2 + sin(v) * sin(t) * sin(z / 2) ** 2)
    planar = disk_lobe(r * r, d2, 4 * rough**4)
    ggx, bare, visibility = sphere_reference(view, tilt, azimuth, r, rough, order)
    estimate = planar * visibility
    return {
        "inputs": case,
        "planar": planar,
        "acceptance": visibility,
        "estimate": estimate,
        "ggx_unmasked": bare,
        "ggx": ggx,
        "error": estimate - ggx,
        "relative_error": (estimate - ggx) / ggx if ggx else None,
    }


if __name__ == "__main__":
    report = {
        "planar": planar_summary(),
        "sphere_inputs": ["view_deg", "tilt_deg", "azimuth_deg", "radius_over_distance", "rough"],
        "sphere": {name: compare(case) for name, case in CASES.items()},
    }
    print(json.dumps(report, indent=2, allow_nan=False))
