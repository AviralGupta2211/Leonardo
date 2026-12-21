"""Choose a sample count to try from low-resolution, same-shot pilot pairs.

Ratios use the spatial limits in take_metrics. The 20% reserve and two-doubling
forecast horizon are synthetic heuristics, not calibrated failure probabilities.
Nothing here measures full-resolution, unseen-frame, luma or temporal quality.
"""

from itertools import combinations, pairwise
from math import log, sqrt
from statistics import median

from experiments.take_metrics import _LIMITS

_TARGET = 0.8
_HORIZON = 4
_BUDGETS = {
    "max_tile_mae": _LIMITS["max_tile_mae"],
    "min_block_ssim": 1 - _LIMITS["min_ssim"],
    "rgb_mae": _LIMITS["max_rgb_mae"],
    "ssim": 1 - _LIMITS["min_ssim"],
}


def _positive(n):
    return type(n) is int and n > 0


def _curves(rows):
    curves = {}
    for row in rows:
        if not isinstance(row, dict) or type(row.get("frame")) is not int:
            raise ValueError("Expected an integer frame identifier.")
        n = row.get("samples")
        if not _positive(n):
            raise ValueError("Pilot samples must be positive integers.")
        for metric, budget in _BUDGETS.items():
            value = row.get(metric)
            similarity = metric.endswith("ssim")
            if type(value) not in (int, float) or not (-1 if similarity else 0) <= value <= 1:
                raise ValueError(f"Missing or invalid {metric}.")
            ratio = (1 - value if similarity else value) / budget
            curve = curves.setdefault((row["frame"], metric), {})
            # Repeated seeds at one count cannot manufacture a trend.
            curve[n] = max(curve.get(n, 0.0), ratio)
    return {key: sorted(curves[key].items()) for key in sorted(curves)}


def _decay(a, b):
    n, x = a
    m, y = b
    if x <= y:
        return 0.0
    if not y:
        return 0.5
    return min(0.5, (log(x) - log(y)) / log(m / n))


def _forecast(points, samples):
    # A later spike vetoes an earlier lucky dip. Give earlier errors at most
    # inverse-square-root credit, even for SSIM or a zero final residual.
    last = points[-1][0]
    anchor = min(samples, last)
    risk = max(r * sqrt(min(n, anchor) / anchor) for n, r in points)
    if samples <= last:
        # Between controls, respect slower observed convergence as well.
        for a, b in pairwise(points):
            if a[0] < samples < b[0]:
                risk = max(risk, a[1] * (a[0] / samples) ** _decay(a, b))
                break
        return risk, None

    # Robust log-log power law, slowed further by a recent stall or reversal.
    rate = min(_decay(*points[-2:]), median(_decay(a, b) for a, b in combinations(points, 2)))
    return risk * (last / samples) ** rate, rate


def recommend(rows, options):
    """Return the cheapest supported next trial, or abstain with reasons.

    Supply at least two distinct sample counts per frame against a common
    higher-spp reference. Confidence describes pilot support only.
    """
    diagnostics = {"target_ratio": _TARGET, "candidates": []}
    result = {"samples": None, "confidence": "none", "reasons": [], "diagnostics": diagnostics}
    reasons = result["reasons"]
    options = list(options)
    if not options or not all(map(_positive, options)):
        reasons.append("Expected one or more positive integer sample options.")
        return result
    try:
        curves = _curves(rows)
    except ValueError as exc:
        reasons.append(str(exc))
        return result
    levels = min(map(len, curves.values()), default=0)
    if levels < 2:
        reasons.append("Need at least two distinct pilot sample counts per frame.")
        return result

    low = max(p[0][0] for p in curves.values())
    high = min(p[-1][0] for p in curves.values())
    if low > high * _HORIZON:
        reasons.append("Frame forecast ranges do not overlap.")
        return result
    diagnostics["supported_range"] = [low, high * _HORIZON]
    diagnostics["frames"] = len(curves) // len(_BUDGETS)
    diagnostics["min_levels_per_frame"] = levels
    sparse = diagnostics["frames"] == 1 or levels < 3
    noisy = any(b > a for p in curves.values() for (_, a), (_, b) in pairwise(p))
    if sparse:
        reasons.append("Limited coverage of frames or pilot sample counts.")
    if noisy:
        reasons.append("Non-monotonic pilot errors reduce confidence.")

    for n in sorted(set(options)):
        if not low <= n <= high * _HORIZON:
            continue
        estimates = []
        for (frame, metric), points in curves.items():
            risk, rate = _forecast(points, n)
            estimates.append({"frame": frame, "metric": metric, "ratio": risk, "decay": rate})
        worst = max(estimates, key=lambda item: item["ratio"])
        diagnostics["candidates"].append({"samples": n, "extrapolated": n > high, **worst})
        if worst["ratio"] <= _TARGET and result["samples"] is None:
            result["samples"] = n
            result["confidence"] = "low" if sparse or noisy or n > high else "moderate"
            if n > high:
                reasons.append("Extrapolating beyond pilot samples for at least one frame.")
            reasons.append("Smallest supported trial with 20% reserve across all pilot metrics.")

    if not diagnostics["candidates"]:
        reasons.append("All options fall outside the supported sample range.")
    elif result["samples"] is None:
        reasons.append("No option within the forecast range has enough reserve.")
    reasons.append("Pilot estimate only. Verify the full take independently.")
    return result
