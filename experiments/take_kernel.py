"""Offline #32. Select a separable 2:1 sampling table using synthetic lines only."""

import json
import math
import time

import numpy as np

from experiments.capsule import Capsule

_OFFSETS = np.arange(-3, 5)
_PHASE = np.arange(256) / 256
_GROUPS = ("edges", "ramps", "textures", "highlights")
_DEV, _CHECK = 32071, 803209


def _profiles(seed, count, nodes):
    """Independent 1-D irradiance fields in source-pixel units. One row per phase."""
    rng = np.random.default_rng(seed)
    shape = (256, count, 1)

    def draw(lo, hi):
        return rng.uniform(lo, hi, shape)

    # Blur before either film. A projected edge has a wider transition on
    # an oblique scan line. A common normal CDF also integrates linear ramps.
    sigma = draw(0.12, 0.95)
    projected = sigma / draw(0.35, 1)
    center = draw(-2, 2)
    halfwidth = draw(0.08, 1.8)
    frequency = 2 * np.pi * draw(0.055, 0.72)
    phase = draw(-np.pi, np.pi)
    attenuation = np.exp(-0.5 * (sigma * frequency) ** 2)
    spot = draw(0.05, 0.65)
    spread = np.hypot(spot, sigma)
    amplitude = 2 ** draw(-3, 4)
    floor = 2 ** draw(-10, -1)
    sign = np.where(draw(0, 1) < 0.5, -1, 1)
    peak = 2 ** draw(1, 6)
    grid = np.linspace(-8, 8, 8193)
    cdf = np.array([0.5 * math.erfc(-x / math.sqrt(2)) for x in grid])
    primitive = grid * cdf + np.exp(-0.5 * grid**2) / np.sqrt(2 * np.pi)

    def integral(x):
        return np.interp(x, grid, primitive) + np.maximum(x - 8, 0)

    # Source and reference centers relative to the reference sample.
    coordinates = np.column_stack((_OFFSETS - _PHASE[:, None], np.zeros(256)))
    radius = np.array([1.5] * 8 + [3.0])
    t = (np.arange(nodes) + 0.5) * (2 / nodes) - 1
    w = (
        0.35875
        + 0.48829 * np.cos(np.pi * t)
        + 0.14128 * np.cos(2 * np.pi * t)
        + 0.01168 * np.cos(3 * np.pi * t)
    )
    lines = np.zeros((4, 256, count, 9))
    for q, weight in zip(t, w / w.sum()):
        x = (coordinates + radius * q)[:, None, :]
        d = x - center
        lines[0] += weight * np.interp(d / projected, grid, cdf)
        upper = integral((d + halfwidth) / projected)
        lower = integral((d - halfwidth) / projected)
        lines[1] += weight * (upper - lower) * projected / (2 * halfwidth)
        lines[2] += weight * (0.5 + 0.5 * attenuation * np.cos(frequency * x + phase))
        lines[3] += weight * spot / spread * np.exp(-0.5 * (d / spread) ** 2)
    lines[:2] = 0.5 + sign * (lines[:2] - 0.5)
    # Keep the large exposure stress cases, paired with moderate-contrast
    # examples, to avoid fitting exclusively to strongly saturated regions.
    stress = np.array(lines)
    stress[3] *= peak
    lines[3] *= draw(1, 3)
    stress = floor + amplitude * stress
    ordinary = draw(0.025, 0.12) + draw(0.16, 0.7) * lines
    light = np.maximum(0, np.concatenate((ordinary, stress), axis=2))

    # A family of scalar display proxies. Apply separately AFTER integration,
    # so the source reconstruction operates on already quantized samples.
    knee = np.tile(2 ** draw(-2, 0), (1, 2, 1))
    exponent = np.tile(draw(0.42, 0.92), (1, 2, 1))
    response = (light / (light + knee)) ** exponent
    codes = np.rint(255 * response).transpose(1, 0, 2, 3).reshape(256, -1, 9)
    return codes[..., :8], codes[..., 8]


def _program(values):
    """Compile Bernstein controls to a Horner token list. No evaluation here."""
    degree = len(values) - 1
    coeff = [float(math.comb(degree, k) * np.diff(values, n=k)[0]) for k in range(degree + 1)]
    tokens = [coeff[-1]]
    for a in reversed(coeff[:-1]):
        tokens.extend(["x", "*", a, "+"])
    return tokens


def _controls(degree, taps, params):
    """Symmetry, endpoint continuity and unit first moment by construction."""
    a, b, c, v, w = params[:5]
    u = 0.5 / degree - 2 * v - 3 * w
    zero = np.array([c, b, a, 1 - 2 * (a + b + c), a, b, c, 0.0])
    one = zero + [-w, -v, -u, 0, u, v, w, 0]
    left = [zero, one]
    if degree == 5:
        two = np.zeros(8)
        two[[0, 1, 2, 5, 6, 7]] = params[5:11]
        two[4] = 0.4 - two @ _OFFSETS
        two[3] = 1 - two.sum()
        left.append(two)
    if min(row.min() for row in left) < -1e-15:
        return None
    if taps == 6 and any(row[0] or row[7] for row in left):
        return None
    controls = np.maximum(np.array(left + [r[::-1] for r in reversed(left)]), 0)
    if len(params) == 12:
        # Permit C0 joins at whole pixels by mixing a degree-elevated tent.
        blend = params[-1]
        controls *= 1 - blend
        controls[:, 3] += blend * np.linspace(1.0, 0.0, degree + 1)
        controls[:, 4] += blend * np.linspace(0.0, 1.0, degree + 1)
    return controls


def _support(p, taps):
    # Keep genuine support at the nominal radius even for narrow seeds.
    # Before any tent blend reserve a small mass on both outer shoulders.
    p = p.copy()
    p[1] = max(p[1], 0.002)
    if taps == 8:
        p[2] = max(p[2], 0.0004)
    return p


def _seeds(degree, taps, blend):
    if degree == 5:
        for a in (0.10, 0.16):
            narrow = [a, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
            if blend:
                for t in (0.1, 0.3, 0.5, 0.7, 0.9, 0.975):
                    yield np.array(narrow + [t])
            else:
                yield np.array(narrow)
    # Binomial-like symmetric spreading of cardinal splines, including
    # the unmodified spline. Each spread value is mass per side.
    if degree == 3:
        base = np.array([[0, 1, 4, 1, 0], [0, 0, 4, 2, 0]]) / 6
    else:
        base = np.array([[1, 26, 66, 26, 1], [0, 16, 66, 36, 2], [0, 8, 60, 48, 4]]) / 120
    for h in (0, 0.015, 0.04, 0.07, 0.10, 0.14, 0.19, 0.25):
        if h and taps == 6 and degree == 5:
            continue
        rows = np.array([np.convolve(r, [h, 1 - 2 * h, h]) for r in base])
        params = [*rows[0, 4:7], *(rows[1, 5:7] - rows[0, 5:7])]
        if degree == 5:
            params.extend([*rows[2, :3], *rows[2, 5:], 0.0])
        yield np.array(params + ([0.6] if blend else []))


def _proposals(rng, parents, degree, taps, scale):
    """Perturb feasible controls including directions on the positivity boundary."""
    steps = np.array(
        [0.045, 0.009, 0.002, 0.006, 0.001, 0.001, 0.006, 0.035, 0.035, 0.006, 0.001, 0.24]
    )[: len(parents[0])]
    if taps == 6:
        steps[[2, 4]] = 0
        if degree == 5:
            steps[[5, 10]] = 0
    active = np.flatnonzero(steps)
    for i in range(32):
        p = parents[i % len(parents)].copy()
        if i < 2 * len(active):
            k = active[i // 2]
            p[k] += (1 if i % 2 else -1) * steps[k] * scale
        else:
            p += scale * steps * rng.normal(size=len(p))
        p = np.abs(p)
        p[3:5] = np.minimum(p[3:5], p[1:3])
        p[0] = max(p[0], 0.5 / degree - 2 * p[3] - 3 * p[4])
        if len(p) == 12:
            p[-1] = min(0.999, p[-1])
        yield p


def _evaluate(box, degree, taps, params):
    """Only the trusted worker executes expressions. Mirror the second half."""
    programs = []
    for p in params:
        controls = _controls(degree, taps, p)
        programs.extend([_program(column) for column in controls.T])
    start = time.perf_counter()
    raw = box.run(programs, _PHASE[:129].tolist())
    seconds = time.perf_counter() - start
    half = np.array(raw).reshape(-1, 8, 129).transpose(0, 2, 1)
    if not np.isfinite(half).all() or half.min() < -1e-13:
        raise ArithmeticError("invalid worker result")
    half = np.maximum(half, 0)
    half /= half.sum(axis=2, keepdims=True)
    tables = np.concatenate((half, half[:, 127:0:-1, ::-1]), axis=1)
    if not np.allclose(tables @ _OFFSETS, _PHASE, rtol=0, atol=1e-12):
        raise ArithmeticError("phase error")
    return tables, [programs[i : i + 8] for i in range(0, len(programs), 8)], seconds


def _errors(tables, profiles):
    src, target = profiles
    return np.einsum("nfi,fpi->nfp", tables, src) - target


def _objective(errors):
    axes = (1, 2)
    return np.abs(errors).mean(axes) + 0.25 * np.sqrt((errors**2).mean(axes))


def _search(box, dev):
    rng = np.random.default_rng(324)
    best = []
    report = {}
    time_worker = 0.0
    for degree, blend in ((3, False), (5, False), (5, True)):
        for taps in (6, 8):
            name = f"degree{degree}_{taps}tap" + ("_tent" if blend else "")
            ranked = []
            seen = set()
            batches = 0
            for scale in (None, 1.0, 0.65, 0.4, 0.25, 0.15, 0.09, 0.05, 0.025):
                if scale is None:
                    trial = _seeds(degree, taps, blend)
                else:
                    trial = _proposals(rng, [r[1] for r in ranked], degree, taps, scale)
                params = []
                for p in trial:
                    p = _support(p, taps)
                    if tuple(p) not in seen and _controls(degree, taps, p) is not None:
                        seen.add(tuple(p))
                        params.append(p)
                if not params:
                    continue
                tables, programs, elapsed = _evaluate(box, degree, taps, params)
                time_worker += elapsed
                scores = _objective(_errors(tables, dev))
                ranked.extend(zip(scores.tolist(), params, tables, programs))
                ranked.sort(key=lambda r: r[0])
                ranked = ranked[:4]
                batches += 1
            score, _, table, tokens = ranked[0]
            report[name] = {"dev": score, "candidates": len(seen), "batches": batches}
            best.append((score, name, table, tokens))
    return min(best, key=lambda r: r[0]), report, time_worker


def _baselines():
    """Fixed analytic comparators only. No expression interpreter."""
    d = np.abs(_OFFSETS - _PHASE[:, None])
    for name, kernel in (
        ("bilinear", np.maximum(0, 1 - d)),
        ("area_box", np.clip(1.5 - d, 0, 1)),
        ("lanczos2_2x", np.sinc(d / 2) * np.sinc(d / 4)),
        ("lanczos4", np.sinc(d) * np.sinc(d / 4)),
    ):
        yield name, kernel / kernel.sum(1, keepdims=True)


def _measure(table, profiles):
    errors = _errors(table[None], profiles)
    absolute = np.abs(errors)
    groups = absolute.reshape(256, 4, -1).mean((0, 2))
    return {
        "objective": float(_objective(errors)[0]),
        "mae": float(absolute.mean()),
        "rmse": float(np.sqrt((errors**2).mean())),
        "p99": float(np.percentile(absolute, 99)),
        "group_mae": dict(zip(_GROUPS, groups.tolist())),
        "regime_mae": dict(
            zip(("ordinary", "stress"), absolute.reshape(256, 4, 2, -1).mean((0, 1, 3)).tolist())
        ),
        "max_negative_mass": float(np.maximum(-table, 0).sum(1).max()),
    }


def learn():
    """Return a self-contained JSON-compatible report, including weights[256][8]."""
    started = time.perf_counter()
    dev = _profiles(_DEV, 10, 32)
    prepared = time.perf_counter()
    with Capsule() as box:
        ready = time.perf_counter()
        (score, name, table, tokens), families, worker = _search(box, dev)
        proof = box.proof
    frozen = time.perf_counter()
    check = _profiles(_CHECK, 16, 48)
    held = {key: _measure(t, check) for key, t in _baselines()}
    held["selected"] = _measure(table, check)
    gain = {
        key: 1 - held["selected"]["objective"] / result["objective"]
        for key, result in held.items()
        if key != "selected"
    }
    weights = table.tolist()
    return {
        "weights": weights,
        "selected": name,
        "programs": tokens,
        "dev_objective": score,
        "families": families,
        "held_out": held,
        "relative_gain": gain,
        "proof": proof,
        "dev_seed": _DEV,
        "held_out_seed": _CHECK,
        "seconds": {
            "dev_data": prepared - started,
            "capsule_entry": ready - prepared,
            "candidate_batches": worker,
            "discovery": frozen - started,
            "total": time.perf_counter() - started,
        },
    }


if __name__ == "__main__":
    print(json.dumps(learn(), allow_nan=False))
