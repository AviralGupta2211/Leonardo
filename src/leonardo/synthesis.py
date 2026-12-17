"""Bounded symbolic synthesis of similarity transforms from point-light observations."""

from __future__ import annotations

import math
import operator
import random
from dataclasses import asdict, dataclass

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
BASE = ("one", "input", "distance", "height")
VECTORS = ("center", "light", "difference", "vertical")
MODES = ("stroke", "flux")


def _expression(code, registers):
    # Postfix notation. Every program is data, with no access to Python names.
    stack = []
    if not isinstance(code, str) or len(code) > 96:
        raise ValueError("invalid expression")
    for word in code.split():
        if word in registers:
            stack.append(registers[word])
        elif word == "sqrt" and stack:
            stack[-1] = math.sqrt(stack[-1])
        elif word in OPS and len(stack) >= 2:
            b, a = stack.pop(), stack.pop()
            stack.append(OPS[word](a, b))
        else:
            raise ValueError("invalid instruction")
        if not math.isfinite(stack[-1]):
            raise ValueError("nonfinite arithmetic")
    if len(stack) != 1:
        raise ValueError("invalid result stack")
    return stack[0]


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _offset(a, v, t):
    return tuple(x + t * y for x, y in zip(a, v, strict=True))


def _features(center, lamp, control):
    ray = _sub(center, lamp)
    distance = math.hypot(*ray)
    if not distance or len(ray) != 3 or not math.isfinite(distance):
        raise ValueError("expected distinct finite 3D positions")
    return dict(zip(BASE, (1.0, control, distance, abs(ray[2])), strict=True)), {
        "center": center,
        "light": lamp,
        "difference": ray,
        "vertical": (0, 0, 1),
    }


@dataclass(frozen=True)
class Program:
    mode: str
    vector: str
    translation: str
    scale: str

    def __post_init__(self):
        if self.mode not in MODES or self.vector not in VECTORS:
            raise ValueError("unknown transform")

    def __call__(self, center, lamp, control):
        reg, vectors = _features(center, lamp, control)
        if not math.isfinite(control) or (
            control <= -reg["distance"] if self.mode == "stroke" else control <= 0
        ):
            raise ValueError("control outside domain")
        t = _expression(self.translation, reg)
        moved = _offset(center, vectors[self.vector], t)
        scale = _expression(self.scale, dict(reg, t=t))
        if scale <= 0 or not all(map(math.isfinite, moved)):
            raise ValueError("invalid transform")
        return moved, scale


def _programs(rows, names):
    """Grow expressions by one leaf at a time, sharing equivalent register values."""
    seen = set()
    leaves = list(names) + [n + " sqrt" for n in names]
    frontier = leaves
    for depth in range(3):
        fresh = []
        for code in frontier:
            try:
                values = tuple(_expression(code, r) for r in rows)
            except (ValueError, ArithmeticError):
                continue
            if values in seen:
                continue
            seen.add(values)
            fresh.append(code)
            yield code, values
        if depth < 2:
            frontier = (
                f"{x} {y} {op}"
                for a in fresh
                for b in leaves
                for op in OPS
                for x, y in ([(a, b)] if op in "+*" else [(a, b), (b, a)])
            )


def _training(mode, seed):
    rng = random.Random(seed)
    for i in range(8):
        c = (rng.uniform(-2, 2), rng.uniform(-2, 2), rng.uniform(0.8, 1.6))
        lamp = (rng.uniform(-2, 2), rng.uniform(-2, 2), rng.uniform(4, 6))
        u = (i - 3.5) * 0.075
        if mode == "flux":
            u += 1
        yield c, lamp, u, *_features(c, lamp, u)


def _film_error(p, q, light):
    """Difference on a unit focal-length pinhole film."""
    a, b = _sub(p, light), _sub(q, light)
    if b[2] >= -1e-8:
        return math.inf
    return math.hypot(a[0] / a[2] - b[0] / b[2], a[1] / a[2] - b[1] / b[2])


def _center_error(row, v, t, mode):
    c, lamp, u, reg, vectors = row
    q = _offset(c, vectors[v], t)
    d = math.dist(q, lamp)
    if not d:
        return math.inf
    response = d - reg["distance"] if mode == "stroke" else (reg["distance"] / d) ** 2
    return max(abs(response - u), _film_error(c, q, lamp))


def _shape_error(row, q, scale):
    c, lamp = row[:2]
    if scale <= 0:
        return math.inf
    return max(
        _film_error(_offset(c, v, 1), _offset(q, v, scale), lamp)
        for v in ((0.21, 0, 0), (0, 0.16, 0.06), (-0.12, -0.1, -0.04))
    )


def _select(candidates):
    # Prefer short solutions inside the tolerance. Reject a merely best near miss.
    count = hits = 0
    best = miss = None
    for tag, code, error in candidates:
        count += 1
        if error < 1e-10:
            hits += 1
            score = (len(code.split()), code, tag)
            if best is None or score < best:
                best = score
        elif math.isfinite(error) and (miss is None or error < miss[0]):
            miss = (error, code, tag)
    if not hits:
        raise RuntimeError("no feasible expression in this grammar")
    return best[1], best[2], {"evaluated": count, "feasible": hits, "nearest_miss": miss}


def discover(mode, seed=419):
    """Fit the center response first, then learn the shape correction with t available."""
    if mode not in MODES:
        raise ValueError("unknown objective")
    rows = list(_training(mode, seed))
    features = [r[3] for r in rows]
    motion, vector, a = _select(
        (v, code, max(_center_error(r, v, t, mode) for r, t in zip(rows, values)))
        for code, values in _programs(features, BASE)
        for v in VECTORS
    )
    centers = []
    for c, _, _, reg, vectors in rows:
        reg["t"] = _expression(motion, reg)
        centers.append(_offset(c, vectors[vector], reg["t"]))
    scale, _, b = _select(
        ("scale", code, max(_shape_error(r, q, s) for r, q, s in zip(rows, centers, values)))
        for code, values in _programs(features, (*BASE, "t"))
    )
    program = Program(mode, vector, motion, scale)
    return program, {
        "seed": seed,
        "cases": len(rows),
        "motion": a,
        "shape": b,
        "program": asdict(program),
    }
