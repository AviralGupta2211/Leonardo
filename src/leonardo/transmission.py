"""Synthesize compact spur trains for animation, with an optional idler."""

from copy import deepcopy
from fractions import Fraction
from math import isfinite, pi, tau

from leonardo.involute import profile

MODULE = 0.04


def options(goal):
    expected = {"ratio", "direction", "max_width", "max_height", "min_driver", "max_driver"}
    if type(goal) is not dict or set(goal) != expected:
        raise ValueError("expected exact goal fields")
    direction = goal["direction"]
    ratio = goal["ratio"]
    if (
        direction not in ("same", "opposite")
        or type(ratio) is not list
        or len(ratio) != 2
        or any(type(i) is not int or i < 1 or i > 10000 for i in ratio)
    ):
        raise ValueError("invalid rotation request")
    a, b = goal["min_driver"], goal["max_driver"]
    if type(a) is not int or type(b) is not int or not 18 <= a <= b <= 84:
        raise ValueError("unsupported driver counts")
    width, height = goal["max_width"], goal["max_height"]
    if any(type(x) not in (int, float) or not 0 < x <= 20 for x in (width, height)):
        raise ValueError("invalid envelope")
    pairs = []
    for first in range(a, b + 1):
        final = first * Fraction(*ratio)
        if final.denominator != 1 or not 18 <= final <= 84:
            continue
        for middle in range(18, 85) if direction == "same" else (None,):
            teeth = [first] + ([] if middle is None else [middle]) + [int(final)]
            w, h = MODULE * (sum(teeth) + 2), MODULE * (max(teeth) + 2)
            if w <= width + 1e-10 and h <= height + 1e-10:
                pairs.append(teeth)
    # Maximize area of pitch disks inside the envelope. Tie-break by driver count.
    return sorted(pairs, key=lambda ns: (sum(n * n for n in ns), ns), reverse=True)


def _mesh_angles(wheels, turns):
    phase, omega = 0.0, turns * tau
    for i, w in enumerate(wheels):
        if i:
            prev = wheels[i - 1]["teeth"]
            n = w["teeth"]
            # Tooth at angle zero on the left meets a valley at pi on the right.
            phase = (pi - pi / n - phase * prev / n) % tau
            omega = -omega * prev / n
        w.update(phase=phase, omega=omega)


def design(goal, *, turns=1.0):
    if type(turns) not in (float, int) or not 0 < turns <= 4 or not isfinite(turns):
        raise ValueError("unsupported stroke")
    allowed = options(goal)
    if not allowed:
        raise ValueError("no exact ratio in this family and envelope")
    teeth = allowed[0]
    ids = ["driver", "output"] if len(teeth) == 2 else ["driver", "idler", "output"]
    edge = -MODULE * sum(teeth) / 2
    wheels = []
    for name, count in zip(ids, teeth, strict=True):
        wheels.append(
            {
                "id": name,
                "teeth": count,
                "center": [edge + MODULE * count / 2, 0.0],
                "profile": profile(count, MODULE),
            }
        )
        edge += MODULE * count
    _mesh_angles(wheels, turns)
    return {"module": MODULE, "turns": turns, "wheels": wheels, "goal": deepcopy(goal)}


def inject(plan):
    fault = deepcopy(plan)
    last = fault["wheels"][-1]
    last["phase"] += pi / last["teeth"]
    return fault


def rephase(plan, inspect):
    """Use only the existing profiles and tooth counts. Never overwrite a source."""
    diagnosis = inspect(plan)
    if diagnosis["passed"] or "phase" not in diagnosis["failures"]:
        raise ValueError("no diagnosed phase defect")
    repaired = deepcopy(plan)
    _mesh_angles(repaired["wheels"], repaired["turns"])
    if not inspect(repaired)["passed"]:
        raise ValueError("phase repair does not resolve all issues")
    return repaired
