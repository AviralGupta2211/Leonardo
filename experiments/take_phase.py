"""Learn a one-axis quarter-pixel interpolator on synthetic, pixel-integrated lines."""

import json
import math
import time

import numpy as np

from experiments.capsule import Capsule
from experiments.take_kernel import _program

_TAPS = np.arange(-2, 4)
_PHASE = np.arange(256) / 256
_FAMILIES = ("edge", "band", "glint", "texture")
_NOISE = (0.0, 0.0008, 0.002)
_DEV, _CHECK = 341027, 349183
_WINDOW = np.exp(-0.5 * (np.arange(-5, 6) / 1.5) ** 2)
_WINDOW /= _WINDOW.sum()
_LUMA = np.array([0.2126, 0.7152, 0.0722])


def address(offset):
    """Return dense base displacement and nearest phase, with a carry at 256."""
    if not -45 <= offset <= 45:
        raise ValueError("offset outside the capture margin")
    return divmod(math.floor(1024 * offset + 0.5), 256)


def _profiles(seed, repeats):
    """Every phase has the same number of independent windows in each stratum."""
    rng = np.random.default_rng(seed)
    shape = (256, len(_FAMILIES), len(_NOISE), repeats)
    n = math.prod(shape)

    def draw(lo, hi, width=1):
        return rng.uniform(lo, hi, (n, width))

    # Jitter inside the addressed bin so phase quantization counts against us.
    t = np.broadcast_to(_PHASE[:, None, None, None], shape).reshape(n, 1)
    t = t + draw(-0.5, 0.5) / 256
    # 46 distinct quarter samples cover eleven overlapping 6-tap neighborhoods.
    # The last eleven columns are continuous targets in output-pixel units.
    source = np.arange(-22, 24) / 4
    x = np.concatenate((np.broadcast_to(source, (n, 46)), np.arange(-5, 6) + t / 4), axis=1)
    d = x - draw(-1.25, 1.25)
    sigma = draw(0.14, 0.68) / draw(0.6, 1)
    half = draw(0.08, 1.1)
    spot = draw(0.05, 0.55)
    spread = np.hypot(sigma, spot)
    freq = draw(0.06, 0.86)

    # Unit box aperture after Gaussian optical blur. Integrate the blurred edge
    # using the primitive of the standard normal CDF, including its linear tail.
    grid = np.linspace(-9, 9, 18433)
    cdf = np.array([0.5 * math.erfc(-z / math.sqrt(2)) for z in grid])
    primitive = grid * cdf + np.exp(-0.5 * grid**2) / math.sqrt(2 * math.pi)

    def edge(z):
        def integral(u):
            return np.interp(u, grid, primitive) + np.maximum(u - 9, 0)

        return sigma * (integral((z + 0.5) / sigma) - integral((z - 0.5) / sigma))

    family = np.broadcast_to(np.arange(len(_FAMILIES))[None, :, None, None], shape).ravel()
    signal = np.empty_like(x)
    signal[family == 0] = edge(d)[family == 0]
    signal[family == 1] = (edge(d + half) - edge(d - half))[family == 1]
    mass = np.interp((d + 0.5) / spread, grid, cdf) - np.interp((d - 0.5) / spread, grid, cdf)
    signal[family == 2] = (math.sqrt(2 * math.pi) * spot * mass)[family == 2]
    mtf = np.sinc(freq) * np.exp(-2 * (np.pi * freq * sigma) ** 2)
    wave = 0.5 + 0.5 * mtf * np.cos(2 * np.pi * freq * x + draw(-np.pi, np.pi))
    signal[family == 3] = wave[family == 3]
    flip = (family < 2) & (rng.random(n) < 0.5)
    signal[flip] = 1 - signal[flip]

    # Tone-map per channel after integration. Only the sources get residual
    # noise. Neighboring pixels of a single exposure are four sites apart.
    base = 2 ** draw(-8, -2, 3)
    gain = 2 ** draw(-2, 2) * draw(0.25, 1, 3)
    gain[family == 2] *= 5
    light = base[:, None] + gain[:, None] * np.clip(signal, 0, 1)[..., None]
    rgb = (light / (light + draw(0.25, 1)[:, None])) ** draw(0.45, 1)[:, None]
    noise = np.broadcast_to(np.array(_NOISE)[None, None, :, None], shape).reshape(n, 1, 1)
    residual = 0.8 * rng.normal(size=(n, 54, 1)) + 0.6 * rng.normal(size=(n, 54, 3))
    residual = (residual[:, :-8] + 2 * residual[:, 4:-4] + residual[:, 8:]) / math.sqrt(6)
    rgb[:, :46] = (rgb[:, :46] + noise * residual).clip(0, 1)
    # Linear luma projection commutes with common, unclamped RGB weights.
    y = (rgb @ _LUMA).reshape(256, -1, 57)
    windows = np.lib.stride_tricks.sliding_window_view(y[..., :46], 6, axis=-1)
    return windows[:, :, ::4], y[..., 46:], t.reshape(256, -1)


def _controls(params):
    """Degree-five Bernstein rows. Reflect around t=1/2 for the other half."""
    a, c, d, e, f = params
    start = np.array([0, 0, 1, 0, 0, 0], dtype=float)
    # Odd derivative about the aligned site and zero derivative at support ends.
    b = -0.1 - 2 * a
    tangent = start + [a, b, 0, -b, -a, 0]
    inner = np.array([c, d, 0.0, 0.0, e, f])
    inner[3] = 0.4 - inner @ _TAPS
    inner[2] = 1 - inner.sum()
    left = np.array([start, tangent, inner])
    return np.concatenate((left, left[::-1, ::-1]))


def _validate(table):
    """Reject invalid worker output. No rescaling or DC repair."""
    if table.shape != (256, 6) or not np.isfinite(table).all():
        raise ArithmeticError("invalid phase table")
    if np.max(np.abs(table.sum(axis=1) - 1)) > 1e-14:
        raise ArithmeticError("DC error")
    if np.max(np.abs(table @ _TAPS - _PHASE)) > 1e-14:
        raise ArithmeticError("first moment error")
    if not np.array_equal(table[0], [0, 0, 1, 0, 0, 0]):
        raise ArithmeticError("aligned sample error")
    if np.max(np.abs(table[1:] - table[:0:-1, ::-1])) > 1e-14:
        raise ArithmeticError("reflection error")


def _evaluate(box, candidates):
    programs = [[_program(col) for col in _controls(p).T] for p in candidates]
    raw = box.run([expr for group in programs for expr in group], _PHASE[:129].tolist())
    half = np.asarray(raw).reshape(len(candidates), 6, 129).transpose(0, 2, 1)
    tables = np.concatenate((half, half[:, 127:0:-1, ::-1]), axis=1)
    for table in tables:
        _validate(table)
    return tables, programs


def _predict(table, data):
    src, _, t = data
    if table is None:
        # Exact linear uses the interval to the left for negative bin-zero jitter.
        center = src[..., 2]
        return (
            center
            + np.maximum(t, 0)[..., None] * (src[..., 3] - center)
            + np.maximum(-t, 0)[..., None] * (src[..., 1] - center)
        )
    return np.einsum("pt,pnwt->pnw", table, src)


def _ssim(prediction, target):
    """One Gaussian-weighted population SSIM per 11-pixel output window."""
    mx, my = prediction @ _WINDOW, target @ _WINDOW
    x = prediction - mx[..., None]
    y = target - my[..., None]
    lum = (2 * mx * my + 0.01**2) / (mx**2 + my**2 + 0.01**2)
    return lum * (2 * ((x * y) @ _WINDOW) + 0.03**2) / ((x * x + y * y) @ _WINDOW + 0.03**2)


def _loss(prediction, target):
    err = prediction - target
    return float(
        np.abs(err).mean()
        + 0.2 * np.sqrt(np.mean(err**2))
        + 0.25 * (1 - _ssim(prediction, target).mean())
    )


def _search(box, dev):
    """Bounded coordinate and joint perturbations, ranked on development only."""
    rng = np.random.default_rng(3405)
    steps = np.array([0.012, 0.025, 0.045, 0.035, 0.012])
    directions = np.vstack((np.eye(5), -np.eye(5)))
    best = None
    trace = []
    elapsed = 0.0
    for scale in (1, 0.65, 0.4, 0.25, 0.16, 0.1, 0.06, 0.035, 0.02, 0.01):
        if best is None:
            center = np.array([0.0, 0.0, -0.1, -0.05, 0.0])
        else:
            center = best[1]
        moves = np.vstack((directions, rng.normal(size=(20, 5))))
        candidates = center + scale * steps * moves
        if best is None:
            candidates = np.vstack((center, candidates))
        start = time.perf_counter()
        tables, programs = _evaluate(box, candidates)
        elapsed += time.perf_counter() - start
        accepted = 0
        for params, table, tokens in zip(candidates, tables, programs):
            if np.maximum(-table, 0).sum(1).max() > 0.18:
                continue
            accepted += 1
            loss = _loss(_predict(table, dev), dev[1])
            if best is None or loss < best[0]:
                best = (loss, params, table.copy(), tokens)
        trace.append({"proposed": len(candidates), "scored": accepted, "best": best[0]})
    return best, trace, elapsed


def _measure(prediction, target):
    err = prediction - target
    absolute = np.abs(err)
    ssim = _ssim(prediction, target)
    shape = (256, len(_FAMILIES), len(_NOISE), -1)
    mae = absolute.mean(-1).reshape(shape)
    similarity = ssim.reshape(shape)

    def strata(keys, axes):
        return {
            str(key): {"mae": float(a), "ssim": float(s)}
            for key, a, s in zip(keys, mae.mean(axes), similarity.mean(axes))
        }

    return {
        "mae": float(absolute.mean()),
        "ssim": float(ssim.mean()),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "p99": float(np.percentile(absolute, 99)),
        "by_profile": strata(_FAMILIES, (0, 2, 3)),
        "by_noise": strata(_NOISE, (0, 1, 3)),
    }


def learn():
    """Freeze the winner before constructing any independent check windows."""
    start = time.perf_counter()
    dev = _profiles(_DEV, 2)
    prepared = time.perf_counter()
    with Capsule() as box:
        ready = time.perf_counter()
        (loss, params, table, tokens), trace, elapsed = _search(box, dev)
        proof = box.proof
    table.setflags(write=False)
    frozen = time.perf_counter()
    check = _profiles(_CHECK, 6)
    linear = _predict(None, check)
    learned = _predict(table, check)
    target = check[1]
    baseline = _measure(linear, target)
    selected = _measure(learned, target)
    # Each window, including all overlapping neighborhoods, is one independent draw.
    mae_delta = (np.abs(linear - target) - np.abs(learned - target)).mean(-1)
    ssim_delta = _ssim(learned, target) - _ssim(linear, target)
    return {
        "weights": table.tolist(),
        "taps": _TAPS.tolist(),
        "phase_count": 256,
        "dense_spacing_px": 0.25,
        "phase_lookup": "base, phase = divmod(floor(1024 * offset + 0.5), 256)",
        "programs": tokens,
        "parameters": params.tolist(),
        "proof": proof,
        "dev_seed": _DEV,
        "held_out_seed": _CHECK,
        "dev_windows": dev[2].size,
        "held_out_windows": check[2].size,
        "dev_objective": loss,
        "search": trace,
        "held_out": {"linear": baseline, "selected": selected},
        "paired_window_se": {
            "mae_gain": float(mae_delta.std(ddof=1) / math.sqrt(mae_delta.size)),
            "ssim_gain": float(ssim_delta.std(ddof=1) / math.sqrt(ssim_delta.size)),
        },
        "mae_reduction": 1 - selected["mae"] / baseline["mae"],
        "ssim_gain": selected["ssim"] - baseline["ssim"],
        "max_dc_error": float(np.max(np.abs(table.sum(1) - 1))),
        "max_moment_error": float(np.max(np.abs(table @ _TAPS - _PHASE))),
        "max_negative_mass": float(np.maximum(-table, 0).sum(1).max()),
        "seconds": {
            "dev_data": prepared - start,
            "capsule_entry": ready - prepared,
            "candidate_batches": elapsed,
            "discovery": frozen - start,
            "total": time.perf_counter() - start,
        },
    }


if __name__ == "__main__":
    print(json.dumps(learn(), allow_nan=False))
