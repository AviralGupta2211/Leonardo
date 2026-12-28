"""Freeze film centres and a shutter grid. Never fit on the second set of instants."""

import numpy as np

from . import audit, sparse

CENTRES = np.arange(1, 25, dtype=np.float64)
OPEN = 0.21
FOCAL_EDIT = 1.025
PERIOD = 3200


def need(value, reason):
    if not value:
        raise ValueError(reason)


def grid():
    # 1/32-frame mesh plus the actual exposure boundaries. Integer ticks avoid
    # a near-duplicate centre at the junction of shutter and gap intervals.
    c = np.arange(1, 25) * PERIOD
    ticks = round(OPEN * PERIOD)
    dense = np.arange(PERIOD - 600, 24 * PERIOD + 601, PERIOD // 32)
    train = np.unique(np.concatenate((dense, c - ticks, c + ticks)))
    # None of these instants are available when choosing a key.
    train = train.astype(np.float64) / PERIOD
    mix = np.random.default_rng(256).uniform(0.05, 0.95, len(train) - 1)
    return train, train[:-1] + mix * np.diff(train)


def inside_exposure(time):
    return np.abs(time - np.rint(time)) <= OPEN + 1e-12


def fixed(times, rate):
    """Keep the two guards around the shot for each uniform cadence."""
    need(type(rate) is int and rate in (1, 2, 4, 8, 16, 32), "uniform rate")
    ticks = np.rint(times * PERIOD).astype(np.int64)
    keys = np.flatnonzero(ticks % (PERIOD // rate) == 0).tolist()
    return sorted({0, len(times) - 1, *keys})


def optical_guards(times, poses, lenses):
    """Select extra camera anchors before fitting the surface.

    Projection alone can hide a displaced virtual camera. Refine camera and
    focal channels separately as a prerequisite. Rerun the vertex fit with
    these anchors in place because cutting a span can change its peak error.
    """
    required = fixed(times, 1)
    while True:
        p, l = at(times[required], (poses[required], lenses[required]), times)
        delta = p - poses
        ratio = np.maximum.reduce(
            [
                np.linalg.norm(delta[:, :3, 3], axis=1) / 25e-6,
                np.max(np.abs(delta[:, :3, :3]), axis=(1, 2)) / 0.0002,
                abs(l - lenses) / 0.015,
            ]
        )
        need(np.isfinite(ratio).all(), "camera residual")
        split = int(np.argmax(ratio))
        if ratio[split] <= 1:
            return required
        need(split not in required, "unrepresentable camera")
        required.append(split)
        required.sort()


def rigid_trial(batch):
    """Remove float32 rotation roundoff only while choosing the training keys.

    The source arrays, the actual export and all independent comparisons retain
    Blender's raw basis. Do not treat real scale changes or reflection as noise.
    """
    points, pose, lens = batch
    u, singular, v = np.linalg.svd(pose[:, :3, :3].astype(np.float64))
    basis = u @ v
    need(
        np.all(np.linalg.det(basis) > 0)
        and np.max(abs(singular - 1)) <= 8 * np.finfo(np.float32).eps,
        "nonrigid lens motion",
    )
    clean = pose.astype(np.float64, copy=True)
    clean[:, :3, :3] = basis
    return points, clean, lens


def selection(times, batch, *, optics=True):
    anchors = optical_guards(times, *batch[1:]) if optics else fixed(times, 1)
    return sparse.select(times, *batch, required=anchors, tolerance=0.35)


def take(batch, indices):
    return tuple(x[indices] for x in batch)


def direction(batch, edit):
    need(type(edit) is bool, "edit")
    if edit:
        return batch[0], batch[1], batch[2].astype(np.float64) * FOCAL_EDIT
    return batch


def at(times, values, target):
    """Predict linear USD interpolation. Endpoint holds simulate a bare 24-key export."""
    i = np.clip(np.searchsorted(times, target), 1, len(times) - 1)
    w = np.clip((target - times[i - 1]) / (times[i] - times[i - 1]), 0.0, 1.0)

    def lerp(data):
        result = np.empty((len(i), *data.shape[1:]), dtype=data.dtype)
        for n, j in enumerate(i):
            a, b = data[j - 1], data[j]
            result[n] = (1 - w[n]) * a + w[n] * b
        return result

    return tuple(lerp(a) for a in values)


def score(times, source, seen):
    """Include all vertices, off-screen points and the gap between exposures."""
    live = inside_exposure(times)
    report = audit.measure(times, source, seen)
    if not live.all():
        lit = audit.measure(times[live], take(source, live), take(seen, live))
        report["shutter_pixel"] = lit["pixel"]
        report["shutter_worst"] = lit["worst"]
    return report


def passes(row):
    # Camera units, translations and basis are tested independently of framing.
    return bool(
        row["in_view"] > 0
        and row["pixel"] <= 1.0
        and row["world_um"] <= 65
        and row["lens_mm"] <= 0.03
        and row["camera_m"] <= 0.00005
        and row["basis"] <= 0.0005
    )


def controls(times, train, keys, test, truth, previous):
    """Fixed cadence controls are interpolation tests rather than native import results."""
    directions = {
        "only_centres": np.searchsorted(times, CENTRES).tolist(),
        **{str(rate): fixed(times, rate) for rate in (1, 2, 4, 8, 16, 32)},
        "original_fit": previous,
        "adaptive": keys,
    }
    rows = {}
    for name, index in directions.items():
        predicted = at(times[index], take(train, index), test)
        result = score(test, truth, predicted)
        rows[name] = {"keys": len(index), "pass": passes(result), **result}
        del predicted
    return rows
