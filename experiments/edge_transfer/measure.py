"""Measure a whole sequence, including the frame where an edge is worst."""

import math

import numpy as np

from .crop import METHODS


def phase(index):
    """Subpixel edit clock shared by the development and independent controls."""
    fx = ((17 * index + 11) % 37) / 37
    fy = ((13 * index + 5) % 29) / 29
    return 9 + fx, 9 + fy


class Series:
    def __init__(self):
        self.den = 0
        self.dt_den = 0
        self.previous = None
        self.frames = 0
        self.totals = {}
        self.worst = {"peak": -1}
        self.excursion = self.drift = self.clamp = 0
        self.whole = None

    def add(self, f, result, truth, *, whole):
        if type(whole) is not bool or (self.whole is not None and whole != self.whole):
            raise ValueError("inconsistent conservation test")
        self.whole = whole
        source = result.astype("f8")
        delta = source - truth
        da = delta[:, :, 3]
        alpha = source[:, :, 3]
        coverage = float(np.sum(truth[:, :, 3], dtype="f8"))
        if not (coverage > 0 and np.isfinite(source).all() and np.isfinite(truth).all()):
            raise ValueError("expected finite signals and positive reference mass")
        self.frames += 1
        self.den += coverage
        self.excursion = max(self.excursion, float(-alpha.min()), float(alpha.max() - 1))
        if whole:
            self.drift = max(self.drift, abs(float(da.sum())) / coverage)

        def error(key, plane):
            self.totals[key] = self.totals.get(key, 0) + float(abs(plane).sum())

        error("alpha", da)
        error("black", delta[:, :, :3] / 3)
        error("white", (delta[:, :, :3] - da[:, :, None]) / 3)
        clipped = alpha.clip(0, 1)
        error("clipped", clipped - truth[:, :, 3])
        error("removed", clipped - alpha)
        if self.previous is not None:
            error("temporal", da - self.previous)
            self.dt_den += coverage
        self.previous = da
        y, x = map(int, np.unravel_index(np.argmax(abs(da)), da.shape))
        if abs(float(da[y, x])) > self.worst["peak"]:
            self.worst = {
                "peak": abs(float(da[y, x])),
                "frame": f,
                "xy": [x, y],
                "signed": float(da[y, x]),
            }
        self.clamp = max(
            self.clamp,
            float(abs(delta[:, :, :3]).max()),
            float(abs(delta[:, :, :3] - da[:, :, None]).max()),
        )

    def report(self):
        def compact(q):
            return float(f"{q:.9g}")

        if not self.frames:
            raise ValueError("empty trial")
        worst = self.worst.copy()
        for k in ("peak", "signed"):
            worst[k] = compact(worst[k])
        return {
            **{
                k: compact(v / (self.dt_den if k == "temporal" else self.den))
                for k, v in self.totals.items()
            },
            **worst,
            "frames": self.frames,
            "alpha_excursion": compact(self.excursion),
            "max_composite_error": compact(self.clamp),
            **({"mass_drift": compact(self.drift)} if self.whole else {}),
        }


def trial(engine, items, *, whole=True):
    scores = {key: Series() for key in METHODS}
    for f, img, ref, left, top in items:
        h, w = ref.shape[:2]
        if not (ref.dtype == np.float32 and ref.shape == (h, w, 4)):
            raise ValueError("expected reference RGBA")
        for method, score in scores.items():
            value = engine.crop(img, left, top, w, h, method)
            score.add(f, value, ref, whole=whole)
    return {k: s.report() for k, s in scores.items()}


def progress(results):
    """Apply the predeclared criteria to comparable optical silhouettes."""
    if not results:
        raise ValueError("need at least one resolved fixture")
    by_case = {}
    for name, scores in results.items():
        a, b = scores["sharp"], scores["continuous"]
        by_case[name] = {
            "coverage": a["alpha"] <= b["alpha"] * 0.5,
            "motion": a["temporal"] <= b["temporal"] * 0.5,
            "mass": a["mass_drift"] < 2e-6,
            "range": a["alpha_excursion"] <= 1e-6,
        }

    def aggregate(method):
        return math.fsum(q[method]["alpha"] for q in results.values()) / len(results)

    lower = all(aggregate("sharp") < aggregate(k) for k in ("cubic", "lanczos"))
    return {
        "each": by_case,
        "beats_signed_average": lower,
        "pass": lower and all(all(c.values()) for c in by_case.values()),
    }


def fixtures(engine, source, approved):
    def drawings(name):
        for f in range(24):
            x, y = phase(f)
            yield (f, source.frame(name, f, 192, 120), source.frame(name, f, 172, 100, x, y), x, y)

    rows = {name: trial(engine, drawings(name)) for name in source.CASES}
    return {"cases": rows, "resolved": progress({name: rows[name] for name in approved})}
