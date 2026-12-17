"""Independent numerical replay of the two public aperture searches. JSON to stdout."""

import json
from itertools import product
from pathlib import Path

import numpy as np
from PIL import Image

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
PLATE = EVIDENCE / "21-atelier/plate"
RECEIPTS = EVIDENCE / "22-foundry"
FRAMES = (1, 24, 48, 72, 96)
SHAPES = [
    [power, width - power, shoulder]
    for power, width, shoulder in product((2, 5, 8, 11, 13), range(8, 19, 2), (0, 32, 96))
    if width >= power
]
TAPS = np.arange(-3, 5)
PHASE = np.arange(256) / 256
SCORE_ATOL = 5e-6
WEIGHT_ATOL = 1e-12


def require(ok, what):
    if not ok:
        raise ValueError(what)


def max_abs(values):
    return float(np.max(np.abs(values)))


def balanced(power, linear, quadratic):
    """Interpolate the analytic response, then solve a scalar root per phase."""
    t = np.arange(256) / 255
    response = (1 - t) ** power / (1 + linear * t + quadratic * t**2)
    distance = TAPS - PHASE[:, None]
    index = distance**2 * (255 / 16)
    left = np.minimum(index.astype(int), 254)
    prior = (left + 1 - index) * response[left] + (index - left) * response[left + 1]

    # The unnormalised first moment is increasing in the exponential tilt.
    def tilt(slope):
        return prior * np.exp(distance * slope)

    def moment(mass):
        return (mass * distance).sum(1, keepdims=True)

    low, high = -1.0, 1.0
    require(np.all(moment(tilt(low)) < 0) and np.all(moment(tilt(high)) > 0), "tilt bracket")
    for _ in range(52):
        mid = (low + high) / 2
        negative = moment(tilt(mid)) < 0
        low = np.where(negative, mid, low)
        high = np.where(negative, high, mid)
    mass = tilt((low + high) / 2)
    return mass / mass.sum(1, keepdims=True)


def invariants(w):
    require(w.shape == (256, 8) and np.isfinite(w).all() and w.min() >= 0, "invalid weights")
    require(w[0, 7] == 0, "phase zero support")
    errors = {
        "mass": max_abs(w.sum(1) - 1),
        "centroid": max_abs(w @ TAPS - PHASE),
        "mirror": max_abs(w[1:] - np.flip(w[1:])),
        "join": max_abs(w[0, :7] - w[0, 6::-1]),
    }
    for name, value in errors.items():
        require(value <= WEIGHT_ATOL, f"weight {name}")
    return errors


def axis(offset):
    # Align the two pixel-centre midpoints, then quantize the whole coordinate.
    return np.divmod(np.rint((128.5 + 2 * np.asarray(offset)) * 256).astype(int), 256)


def check_centres(w, offsets):
    # Cover every phase, both ends of the allowed travel, and the public gate.
    steps = np.arange(-58 * 512, 58 * 512 + 1) / 512
    values = np.concatenate((steps, offsets.ravel(), -offsets.ravel()))
    starts, phases = axis(values)
    mirror, reverse = axis(-values)
    require(np.all(starts >= 3) and np.all(starts + 4 <= 257), "sample support")
    locations = starts + w[phases] @ TAPS
    reflected = mirror + w[reverse] @ TAPS
    symmetry = max_abs(locations + reflected - 257)
    require(symmetry <= WEIGHT_ATOL, "reflection about plate midpoint")
    drift = 0.0
    for source, target in ((1536, 640), (976, 360)):
        midpoint = locations + (target - 1)
        drift = max(drift, max_abs(midpoint - ((source - 1) / 2 + 2 * values)))
        require(drift <= 1 / 512 + WEIGHT_ATOL, "sampling centre")
    # Test the actual tile contractions with affine probes and a non-affine
    # signal. A 42-wide reflection exchanges phases p and 256-p for p > 0.
    row, col = np.indices((42, 42), dtype=float)
    probes = np.stack((col, row, np.sin(col * row)), axis=-1)
    phases = np.array([np.arange(256), (73 * np.arange(256)) % 256])
    batch = np.broadcast_to(probes, (256, *probes.shape))
    integrated = integrate(batch, w, phases)
    expected = 5 + 2 * np.arange(16) + phases[..., None] / 256
    affine = max(
        max_abs(integrated[:, 1:-1, 1:-1, 0] - expected[0, :, None, :]),
        max_abs(integrated[:, 1:-1, 1:-1, 1] - expected[1, :, :, None]),
    )
    flipped = integrate(batch[1:, ::-1, ::-1], w, 256 - phases[:, 1:])
    mirror_error = max_abs(integrated[1:] - flipped[:, ::-1, ::-1])
    require(max(affine, mirror_error) <= WEIGHT_ATOL, "tile geometry")
    cast = w.astype(np.float32).astype(float)
    cast_error = max(max_abs(cast.sum(1) - 1), max_abs(cast @ TAPS - PHASE))
    require(cast_error <= np.finfo(np.float32).eps, "float32 tap moments")
    return {
        "max_centre_error_px": drift,
        "max_reflection_error_px": symmetry,
        "max_ramp_error_px": affine,
        "max_tile_mirror_error": mirror_error,
        "max_cast_moment_error": cast_error,
    }


def pixels(path, size):
    with Image.open(path, formats=["PNG"]) as image:
        require(image.mode == "RGB" and image.size == size, "plate data layout")
        return np.array(image)


def rank_blocks(plate, target, x, y):
    """Rank interior blocks using integer bilinear interpolation and half-up rounding."""
    j, p = x
    i, q = y
    cells = plate[i + 32 : i + 672, j + 32 : j + 1248].reshape(320, 2, 608, 2, 3)
    horizontal = np.array([256 - p, p])
    vertical = np.array([256 - q, q])
    totals = np.einsum("iajbc,a,b->ijc", cells, vertical, horizontal)
    difference = np.abs((totals + 32768) // 65536 - target[16:336, 16:624])
    errors = difference.reshape(20, 16, 38, 16, 3).sum((1, 3, 4))
    return np.argsort(errors, axis=None, kind="stable")[::-1]


def training(offsets):
    plate = pixels(PLATE / "scene/capture.png", (1536, 976))
    rng = np.random.Generator(np.random.PCG64(42305))
    patches, targets, phases = [], [], []
    for number in FRAMES:
        target = pixels(PLATE / f"direct/frame_{number:04d}.png", (640, 360))
        x, y = map(axis, offsets[number - 1])
        rank = rank_blocks(plate, target, x, y)
        chosen = [*rank[:10], *rng.choice(rank[10:], 10, replace=False)]
        for block in chosen:
            row, col = np.divmod(block, 38)
            top, left = 16 * (row + 1), 16 * (col + 1)
            # One output neighbour (two source pixels) plus three left taps.
            i, j = y[0] + 2 * top - 5, x[0] + 2 * left - 5
            patches.append(plate[i : i + 42, j : j + 42])
            targets.append(target[top : top + 16, left : left + 16])
            phases.append((x[1], y[1]))
    return np.array(patches, float), np.array(targets, float), np.array(phases).T


def stressed(patches):
    rng = np.random.Generator(np.random.PCG64(8515))
    white, smooth = rng.normal(size=(2, *patches.shape[:3]))
    for axis_id in (1, 2):
        wrapped = np.take(smooth, np.arange(-1, 43), axis=axis_id, mode="wrap")
        windows = np.lib.stride_tricks.sliding_window_view(wrapped, 3, axis=axis_id)
        smooth = windows.sum(-1) / np.sqrt(3)
    noise = (1.5 * white + 1.3 * smooth) * np.sqrt(patches.sum(-1) / 330)
    return np.clip(patches + noise[..., None], 0, 255)


def integrate(light, w, phases):
    # Horizontal first. Each contraction transposes the two spatial axes.
    for phase in phases:
        spans = np.lib.stride_tricks.sliding_window_view(light, 8, axis=2)
        light = np.einsum("nijkm,nm->njik", spans[:, :, ::2], w[phase])
    return light


def flux(display, scale=16):
    centre = display[:, 1:-1, 1:-1]

    def edge(neighbour):
        step = neighbour - centre
        return step * scale**2 / (scale**2 + step**2)

    horizontal = edge(display[:, 1:-1, :-2]) + edge(display[:, 1:-1, 2:])
    vertical = edge(display[:, :-2, 1:-1]) + edge(display[:, 2:, 1:-1])
    return centre, horizontal, vertical


def brightness(rgb):
    gray = rgb @ [0.299, 0.587, 0.114]
    return gray, gray - gray.mean((1, 2), keepdims=True)


def scorer(reference):
    gray, u = brightness(reference)
    floor = u.shape[1] * u.shape[2] * 7.65**2

    def evaluate(candidate):
        other, v = brightness(candidate)
        ratio = ((u - v) ** 2).sum((1, 2)) / ((u * u + v * v).sum((1, 2)) + floor)
        worst = np.partition(ratio, -10)[-10:]
        mae = np.abs(candidate - reference).mean() + np.abs(other - gray).mean()
        return float(mae + 60 * ratio.mean() + 22 * worst.mean())

    return evaluate


def search(patches, phases, tables, score):
    trials = []
    for bend in (0.66, 0.83, 0.92, 0.96, 0.98):
        light = 255 * patches / (255 - bend * patches)
        for index, w in enumerate(tables):
            raw = integrate(light, w, phases)
            base, dx, dy = flux(255 * raw / (255 + bend * raw))
            change = dx + dy
            for step in range(4):
                rate = step / 16
                trials.append((score(base + rate * change), index, bend, rate))
    return trials


def receipt(name):
    return json.loads((RECEIPTS / f"{name}.json").read_text())


def compare(name, record, trials, tables):
    require(record["schema"] == "aperture-1", f"{name} schema")
    require(record.get("robust", False) is (name == "robust"), f"{name} type")
    require(record["shapes"] == SHAPES, f"{name} shape grid")
    require(record.get("scale", 16) == 16 and record.get("transverse") is None, f"{name} flux")
    saved = record["trials"]
    require(len(saved) == len(trials) == 1500, f"{name} trial count")
    errors = []
    for i, (actual, expected) in enumerate(zip(trials, saved, strict=True)):
        require(actual[1:] == tuple(expected[1:]), f"{name} trial {i} parameters")
        delta = abs(actual[0] - expected[0])
        require(delta <= SCORE_ATOL, f"{name} trial {i} score error {delta:.3g}")
        errors.append(delta)

    best, runner_up = sorted(trials)[:2]
    objective, index, bend, rate = best
    margin = runner_up[0] - objective
    require(margin > 2 * SCORE_ATOL, f"{name} ambiguous winner")
    stated = [record[key] for key in ("objective", "selection", "bend", "rate")]
    require(stated == min(saved) and stated[1:] == list(best[1:]), f"{name} selection")
    power, linear, quadratic = SHAPES[index]
    # Match the recorded program as data only. It never supplies the response.
    tokens = record["program"]
    divisor = [quadratic, "x", "*", linear, "+", "x", "*", 1, "+", "/"]
    require(tokens[-len(divisor) :] == divisor, f"{name} denominator")
    numerator = tokens[: -len(divisor)]
    require(numerator[:3] == [1, "x", "-"] and len(numerator) == 4 * power - 1, f"{name} power")
    for pos in range(3, len(numerator), 4):
        require(numerator[pos : pos + 4] == [1, "x", "-", "*"], f"{name} factor")
    saved_weights = np.asarray(record["weights"], float)
    checks = invariants(saved_weights)
    difference = max_abs(tables[index] - saved_weights)
    require(difference <= WEIGHT_ATOL, f"{name} selected table")
    return {
        "trials": len(trials),
        "selection": index,
        "shape": SHAPES[index],
        "bend": bend,
        "rate": rate,
        "objective": objective,
        "stored_objective": stated[0],
        "runner_up_gap": margin,
        "max_score_error": max(errors),
        "max_weight_error": difference,
        "weight_errors": checks,
    }


def verify():
    offsets = np.array(json.loads((PLATE / "scene/gate.json").read_text())["offsets"], float)
    require(offsets.shape == (96, 2) and max_abs(offsets) <= 58, "gate offsets")
    tables = [balanced(*shape) for shape in SHAPES]
    for w in tables:
        invariants(w)
    patches, targets, phases = training(offsets)
    score = scorer(targets)
    clean = search(patches, phases, tables, score)
    robust = search(stressed(patches), phases, tables, score)

    # Only now consult the archived results.
    original, noise, final = map(receipt, ("aperture", "robust", "directional"))
    result = {
        "schema": "aperture-replay-1",
        "plate": "evidence/21-atelier/plate",
        "score_atol": SCORE_ATOL,
        "weight_atol": WEIGHT_ATOL,
        "aperture": compare("aperture", original, clean, tables),
        "robust": compare("robust", noise, robust, tables),
    }
    require(final == {**noise, "scale": 20, "transverse": 0.0625}, "directional override")
    along, across = final["rate"], final["transverse"]
    require(0 <= along <= 0.24 and 0 <= across <= 0.25, "directional rates")
    require(2 * (along + across) <= 1 and 0 < final["scale"] <= 255, "diffusion stability")
    w = np.asarray(final["weights"], float)
    invariants(w)
    result["sampling"] = check_centres(w, offsets)
    result["directional"] = {
        "basis": "robust",
        "manual_override": {"scale": final["scale"], "transverse": final["transverse"]},
        "objective_applies_to": "robust search only",
    }
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2, allow_nan=False))
    except (OSError, KeyError, TypeError, IndexError, json.JSONDecodeError):
        raise SystemExit("Replay blocked by missing or malformed public inputs") from None
    except ValueError as error:
        raise SystemExit(f"Replay blocked by {error}") from None
