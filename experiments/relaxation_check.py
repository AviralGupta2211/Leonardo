"""Frozen synthetic relaxation benchmark v1. Only calibration is for fitting."""

import math
from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from itertools import islice, pairwise
from numbers import Real

__all__ = ["audit", "audit_path", "calibration", "validation_x"]

# (weight in percent, dimensionless relaxation time)
_SPECTRUM = ((8, 0.16), (15, 0.36), (24, 0.8), (25, 1.6), (18, 3.2), (10, 6.4))
_CAL_X = tuple(i * i / 256 for i in range(33))
_VALID_X = (
    (0.0,)
    + tuple(
        left + (right - left) * offset / 10
        for left, right in pairwise(_CAL_X)
        for offset in (1, 3, 5, 7, 9)
    )
    + (4.0,)
)
_RELEASE_X = tuple(i / 15 for i in range(1, 61))
_PREFIX_TOL = 1e-6
_END_TOL = 0.006
_RMSE_LIMIT = 0.006
_MAX_LIMIT = 0.015


def _residual(x: float) -> float:
    return math.fsum(w * math.exp(-x / tau) for w, tau in _SPECTRUM) / 100


def calibration() -> tuple[list[float], list[float]]:
    """Return fresh lists of 33 public abscissas and normalized depths."""
    return list(_CAL_X), [_residual(x) for x in _CAL_X]


def validation_x() -> list[float]:
    """Return the ordered evaluation grid for the controller after selection."""
    return list(_VALID_X)


def _read(values: Iterable[float], count: int) -> list[float] | None:
    if isinstance(values, (str, bytes, bytearray, Mapping, AbstractSet)):
        return None
    try:
        items = list(islice(iter(values), count + 1))
        if len(items) != count or any(
            isinstance(v, bool) or not isinstance(v, Real) for v in items
        ):
            return None
        ys = [float(v) for v in items]
    except (TypeError, ValueError, OverflowError):
        return None
    return ys if all(0.0 <= y <= 1.0 for y in ys) else None


def _invalid(count: int) -> dict:
    # Outside the attainable error range, but still strict JSON numbers.
    return {
        "passed": False,
        "rmse": 2.0,
        "max_error": 2.0,
        "error": f"Expected {count} ordered finite real depths in [0, 1]",
    }


def _score(xs: tuple[float, ...], ys: list[float], previous: float | None = None) -> dict:
    errors = [abs(y - _residual(x)) for x, y in zip(xs, ys)]
    rmse = math.sqrt(math.fsum(e * e for e in errors) / len(errors))
    peak = max(errors)
    descent = ys if previous is None else [previous, *ys]
    descending = all(a > b for a, b in pairwise(descent))
    end_ok = errors[-1] <= _END_TOL
    return {
        "passed": descending and end_ok and rmse <= _RMSE_LIMIT and peak <= _MAX_LIMIT,
        "rmse": rmse,
        "max_error": peak,
        "strictly_descending": descending,
        "end_ok": end_ok,
    }


def audit(ys: Iterable[float]) -> dict:
    """Score depths in validation_x() order, including both endpoints."""
    values = _read(ys, len(_VALID_X))
    if values is None:
        return _invalid(len(_VALID_X))
    result = _score(_VALID_X, values)
    result["start_ok"] = abs(values[0] - 1.0) <= _PREFIX_TOL
    result["passed"] = result["passed"] and result["start_ok"]
    return result


def _smoothstep(u: float) -> float:
    return u * u * (3 - 2 * u)


_PREFIX = (0.0,) * 12 + tuple(_smoothstep(i / 16) for i in range(1, 17)) + (1.0,) * 8


def audit_path(depths: Iterable[float]) -> dict:
    """Independently check the 96-frame path. Error metrics cover release only."""
    values = _read(depths, 96)
    if values is None:
        return _invalid(96)
    result = _score(_RELEASE_X, values[36:], previous=values[35])
    prefix_error = max(abs(y - target) for y, target in zip(values, _PREFIX))
    result["prefix_max_error"] = prefix_error
    result["passed"] = result["passed"] and prefix_error <= _PREFIX_TOL
    return result
