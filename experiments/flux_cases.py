"""Open GGX cap-light stress cases and scalar error diagnostics.

Keep case order when comparing estimates with flux_reference.integrate(v, axis,
radius, rough). The worst index is zero-based in that same order.
"""

from math import asin, cos, fsum, isfinite, sin, sqrt, tau
from random import Random


def _direction(z, phi):
    r = sqrt(1 - z * z)
    return (r * cos(phi), r * sin(phi), z)


def _near_mirror(nv, phi, angle, bearing):
    """Move from the reflected view along a great circle, bearing zero uphill."""
    s = sqrt(1 - nv * nv)
    # Mirror, uphill and lateral components in the view's azimuth frame.
    x = -s * cos(angle) + nv * sin(angle) * cos(bearing)
    y = sin(angle) * sin(bearing)
    z = nv * cos(angle) + s * sin(angle) * cos(bearing)
    return (x * cos(phi) - y * sin(phi), x * sin(phi) + y * cos(phi), z)


def cases(group):
    """Return 30 cases per family, using fixed sweeps or seeded off-grid draws."""
    if group not in ("tune", "transfer"):
        raise ValueError("group must be 'tune' or 'transfer'")
    sweep = group == "tune"
    rng = Random(6901 if sweep else 6902)
    result = []

    def add(family, i, nv, phi, axis, radius, rough):
        result.append(
            {
                "id": f"{group}-{family}-{i:02d}",
                "v": _direction(nv, phi),
                "axis": axis,
                "radius": radius,
                "rough": rough,
            }
        )

    # Place the mirror inside, on and beyond the rim. Vary the bearing because
    # the reflected lobe becomes particularly narrow laterally at grazing.
    for family in ("glint", "grazing"):
        for i in range(30):
            row, col = divmod(i, 6)
            phi = rng.random() * tau
            if family == "glint":
                if sweep:
                    nv = (0.16, 0.35, 0.6, 0.88, 1.0)[row]
                    rough = (0.1, 0.12, 0.16)[(row + col) % 3]
                    radius = 0.004 * 2 ** ((row + col) % 5)
                else:
                    nv = rng.uniform(0.12, 1)
                    rough = rng.uniform(0.1, 0.19)
                    radius = 0.002 * 40 ** rng.random()
                bearing = rng.random() * tau
            else:
                if sweep:
                    nv = (0.001, 0.005, 0.02, 0.05, 0.1)[row]
                    rough = (0.1, 0.2, 0.35, 0.6, 1.0)[(row + col) % 5]
                    radius = (0.012, 0.08, 0.32, 0.72)[(row + col) % 4]
                else:
                    nv = 0.0005 * 300 ** rng.random()
                    rough = rng.uniform(0.1, 1)
                    radius = 0.008 * 100 ** rng.random()
                bearing = rng.uniform(-tau / 4, tau / 4)
            offset = (0, 0.5, 0.97, 1, 1.03, 1.8)[col] if sweep else rng.uniform(0.75, 1.25)
            axis = _near_mirror(nv, phi, offset * asin(radius), bearing)
            add(family, i, nv, phi, axis, radius, rough)

    # |axis.z| < R/d clips the cap. Include thin visible crescents and nearly
    # complete disks, with both aligned and oblique illumination.
    for i in range(30):
        row, col = divmod(i, 6)
        phi = rng.random() * tau
        if sweep:
            radius = (0.03, 0.12, 0.3, 0.65, 0.95)[row]
            fraction = (-0.99, -0.6, -0.1, 0, 0.5, 0.99)[col]
            nv = (0.01, 0.1, 0.3, 0.55, 0.9)[(row + col) % 5]
            delta = (0, 0.3, 1.4)[(row + col) % 3]
        else:
            radius = rng.uniform(0.01, 0.98)
            fraction = rng.uniform(-1, 1)
            nv = rng.uniform(0.02, 1) ** 2
            delta = rng.uniform(-1, 1) * asin(radius)
        axis = _direction(radius * fraction, phi + tau / 2 + delta)
        add("horizon", i, nv, phi, axis, radius, rng.uniform(0.1, 1))

    # Independent azimuths. Sweep view height and size, then bias transfer
    # towards higher views and larger emitters. Include fully hidden controls.
    for i in range(30):
        row, col = divmod(i, 6)
        phi = rng.random() * tau
        nv = (0.08, 0.3, 0.56, 0.8, 1.0)[row] if sweep else sqrt(rng.uniform(0.001, 1))
        radius = (0.02, 0.1, 0.25, 0.5, 0.8, 0.99)[col] if sweep else sqrt(rng.uniform(0.01, 0.98))
        nz = (-1.0, 1.0)[i] if i < 2 else rng.uniform(0, 1)
        axis = _direction(nz, rng.random() * tau)
        add("scatter", i, nv, phi, axis, radius, rng.uniform(0.1, 1))
    return result


def score(reference, estimated):
    """Summarize paired values. Relative errors are fractions, floored at
    0.01 in the denominator so near-dark cases use the absolute tolerance
    as their scale. Ties for worst absolute error select the first case.
    """
    if not reference or len(reference) != len(estimated):
        raise ValueError("expected nonempty lists of equal length")
    floor = 0.01
    absolute = []
    relative = []
    for ref, est in zip(reference, estimated):
        error = abs(est - ref)
        if not isfinite(error):
            raise ValueError("expected finite values and differences")
        absolute.append(error)
        relative.append(error / max(abs(ref), floor))

    n = len(absolute)
    worst = absolute.index(max(absolute))
    return {
        "n": n,
        "mae": fsum(absolute) / n,
        "rmse": sqrt(fsum(e * e for e in absolute) / n),
        "max_abs": absolute[worst],
        "count_abs_gt_0_01": sum(e > 0.01 for e in absolute),
        "relative_floor": floor,
        "mean_rel": fsum(relative) / n,
        "max_rel": max(relative),
        "worst": {
            "index": worst,
            "reference": reference[worst],
            "estimated": estimated[worst],
            "abs_error": absolute[worst],
            "rel_error": relative[worst],
        },
    }
