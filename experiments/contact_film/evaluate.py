"""Read the actions from both delivered movies before checking their sound.

Use only after screen.verify has checked the original movie clocks, sample
rates and overall decode. This is a shot-specific test, not a general tracker.
It estimates an exposure, not the instant of an electrical contact.
"""

import argparse
import json
from itertools import pairwise
from math import cos, radians, sin
from pathlib import Path

import cv2
import numpy as np

from experiments.iris import delivery

from . import cut, observe, screen, sync
from .plate import need


def ramp(f, a, b):
    u = min(1, max(0, (f - a) / (b - a)))
    return u * u * (3 - 2 * u)


def phase(frame, im):
    # Only camera path and pin track geometry, never actuator or cut curves.
    x = (frame - 1) / 73
    pan = ramp(frame, -22, 94)
    a, h, b = [radians(v) for v in (-24 + 52 * pan, 24 + 38 * ramp(frame, -11, 65), -13 + 16 * x)]
    d = (16 - 6.6 * ramp(frame, -10, 35) + 5.7 * ramp(frame, 40, 85)) * 68 / 36
    look = np.array([-1 + 1.91 * pan, 0.14, 0.76])
    right = np.array([cos(a), sin(a), 0.0])
    up = np.array([-sin(a) * sin(h), cos(a) * sin(h), cos(h)])
    z = np.cross(right, up)
    t = np.arange(3600) * (np.pi / 1800)
    # Pin positions. Sample near the centre of a 0.344 mm pin setting.
    points = np.stack([3.236 * np.cos(t), 3.236 * np.sin(t), np.full(len(t), 0.98)], axis=1)
    w = points - look
    pixels = 1920 * 68 / 36 / (d - w @ z)
    xx = 960 + (w @ (right * cos(b) + up * sin(b))) * pixels
    yy = 540 - (w @ (up * cos(b) - right * sin(b))) * pixels
    use = (xx >= 0) & (xx < 1919) & (yy >= 0) & (yy < 1079)
    c = cv2.remap(im, xx[None].astype("f"), yy[None].astype("f"), cv2.INTER_LINEAR)[0].astype(float)
    # Seek the repeated desaturated steel pins on warmer metal.
    score = (np.clip(170 - c[:, 2], 0, 90) + np.clip(88 - (c[:, 2] - c[:, 0]) * 1.5, 0, 90)) * use
    s = score.reshape(9, 400).sum(axis=0)
    # Smooth circularly at about half the head radius.
    smooth = cv2.GaussianBlur(np.tile(s, 3)[None], (81, 1), 13)[0, 400:800]
    i = smooth.argmax()
    return float((i / 10 - np.degrees(0.563) + 20) % 40 - 20), float(
        (smooth.max() - np.median(smooth)) / 9
    )


def snap(positions, direction):
    """Infer the first full stroke from the positions of nine pin heads.

    Unwrap only the short approach and rebound. The hardware repeats every
    40 degrees. The observation model assumes less than half that travel
    between adjacent exposures. Test the approach and overshoot too.
    """
    need(list(positions) == list(range(26, 44)), "partial pin trace")
    value = np.array(list(positions.values()), dtype=float)
    need(
        value.shape == (18, 2) and np.isfinite(value).all() and value[:, 1].min() > 20,
        "weak pin trace",
    )
    angle = np.unwrap(value[:, 0], period=40)
    travel = (angle - np.median(angle[:4])) * direction
    need(max(abs(travel[:4])) <= 1 and max(abs(np.diff(travel))) < 9, "pin jump")
    # 23.6 degree throw from preload to full travel. Allow 0.7 degree
    # measurement error but require a following overshoot and a return.
    crossings = np.flatnonzero(travel >= 22.9)
    need(len(crossings) >= 3, "missing arrival")
    i = int(crossings[0])
    need(4 <= i <= len(travel) - 4 and (np.diff(travel[3 : i + 1]) >= -0.6).all(), "approach")
    need(
        22.9 <= travel[i] < 24.5
        and travel[i + 1] > travel[i] + 0.6
        and travel[i + 3] < travel[i + 1] - 0.6,
        "rebound",
    )
    return {
        "frame": 26 + i,
        "degree_travel": travel.tolist(),
        "weakest_contrast": float(value[:, 1].min()),
    }


def _tone_error(source, target):
    """Minimum mean square error of any stationary 8-bit tone mapping.

    Fit one output per observed code, including clipped and quantized values.
    A moving edge must split pixels that used to have the same intensity.
    This deliberately conservative test can decline a low-texture patch.
    """
    keys = source.ravel().astype(np.uint8)
    counts = np.bincount(keys, minlength=256)
    means = np.bincount(keys, weights=target.ravel(), minlength=256) / np.maximum(counts, 1)
    return np.mean((target.ravel() - means[keys]) ** 2)


def _require_motion(a, b):
    # Clipping destroys information in one direction. Check both directions.
    for x, y in ((a, b), (b, a)):
        need(_tone_error(x, y) > max(8**2, 0.1 * np.var(y)), "stationary blade")


def pad_gap(green):
    """Track the upper jaw vertically, then look between the two dark pads.

    This fixed crop is specific to the documented HD switch. Three strips
    must show the same narrow bright opening. A lost landmark is not closure.
    """
    jaw = green[518:565, 1110:1190].mean(axis=1)
    fall = jaw[:-10] - jaw[10:]
    if fall.max() < 30:
        return None
    y = 523 + int(fall.argmax())
    rows = green[y : y + 48, 1142:1160].reshape(16, 3, 3, 6).mean(axis=(1, 3))
    centre = rows[7:12]
    peak = centre.max(axis=0)
    contrast = peak - np.maximum(rows[2:6].min(axis=0), rows[12:].min(axis=0))
    if contrast.min() >= 36 and np.ptp(centre.argmax(axis=0)) <= 1:
        state = "open"
    elif contrast.max() <= 15 and np.median(peak) < 80:
        state = "closed"
    else:
        return None
    return {"state": state, "jaw": y, "contrast": contrast.tolist(), "profile": rows[2:].tolist()}


def _moving_slot(closed, opened):
    """An exposure change cannot turn a weak highlight into evidence of travel."""
    # These strips have already been registered to each exposure's upper jaw.
    # Fit independent, non-negative gains plus arbitrary offsets in each one.
    x, y = (np.asarray(s["profile"]) for s in (closed, opened))
    x, y = x - x.mean(axis=0), y - y.mean(axis=0)
    scale = np.maximum(0, (x * y).sum(axis=0)) / np.maximum(1e-12, (x**2).sum(axis=0))
    residual = np.mean((y - x * scale) ** 2, axis=0)
    need(np.all(residual > np.maximum(6**2, 0.36 * (y**2).mean(axis=0))), "stationary pin gap")


def _blend(a, middle, b, fraction):
    """Require a spatial mixture, rejecting an affine exposure change alone."""
    need(0.15 < fraction < 0.85 and abs(fraction - 0.5) >= 0.04, "ambiguous blur")
    half = a.shape[1] // 2
    need(half > 0, "empty strip")
    for cols in (slice(0, half), slice(half, None)):
        first, now, last = (v[:, cols].astype(float) for v in (a, middle, b))
        delta = last - first
        error = np.mean((now - first - fraction * delta) ** 2)
        need(error <= 0.15**2 * np.mean(delta**2), "inconsistent blur residual")
        for endpoint in (first, last):
            # If changing contrast and brightness at a stationary edge explains
            # this strip about as well, we cannot reliably time the movement.
            x, y = endpoint - endpoint.mean(), now - now.mean()
            fit = x * (np.sum(x * y) / max(1.0, np.sum(x**2)))
            need(np.mean((y - fit) ** 2) > max(25, 4 * error), "stationary edge")


def check_displacement(a, b, start, stop, change):
    """Demand two spatial changes even when the span resolves on every frame."""
    expected = ("closed", "open") if change > 0 else ("open", "closed")
    for pad, state in zip((start, stop), expected, strict=True):
        if pad is not None:
            need(pad["state"] == state, "pin gap contradicts blade")
    need(a.shape == b.shape and a.ndim == 2 and min(a.shape) >= 2, "blade strips")
    a, b = a.astype(float), b.astype(float)
    need(np.mean((b - a) ** 2) > 25**2, "unsupported blade displacement")
    half = a.shape[1] // 2
    for cols in (slice(None, half), slice(half, None)):
        _require_motion(a[:, cols], b[:, cols])
        x, y = (v[:, cols] - v[:, cols].mean() for v in (a, b))
        vx, vy = np.mean(x**2), np.mean(y**2)
        need(min(vx, vy) > 10**2, "flat blade")
        # Residual variance after fitting gain and offset, in both directions.
        unexplained = 1 - np.mean(x * y) ** 2 / (vx * vy)
        need(unexplained > 0.10 and min(vx, vy) * unexplained > 8**2, "stationary blade")


def mixed_contact(a, middle, b, states, change):
    """Date one missing blade observation or fail with its ambiguity intact.

    Return whether the middle exposure already shows the new state,
    plus the supporting fit or registered surfaces. Reject contradictions.
    """
    need(len(states) == 3, "gap bracket")
    if any(s and s["state"] == "open" for s in states):
        initial, final = ("closed", "open") if change > 0 else ("open", "closed")
        need(all(states), "missing pin gap")
        need((states[0]["state"], states[2]["state"]) == (initial, final), "pin gap")
        for closed in (s for s in states if s["state"] == "closed"):
            for opened in (s for s in states if s["state"] == "open"):
                _moving_slot(closed, opened)
        pads = [{k: v for k, v in s.items() if k != "profile"} for s in states]
        return states[1]["state"] == final, None, pads
    need(not any(states), "partial pad trace")
    delta = b.astype(float) - a
    need(np.mean(delta**2) > 25**2, "unsupported displacement")
    fraction = float(np.sum((middle.astype(float) - a) * delta) / np.sum(delta**2))
    _blend(a, middle, b, fraction)
    return fraction > 0.5, fraction, None


def impacts(spans, patches, gaps=None):
    """Detect blade deflections. Allow one unresolved image with evidence.

    Keep the bracket and supporting movement evidence independent of sound.
    """
    need(len(spans) == len(patches) == 142, "incomplete live action")
    if gaps is None:
        gaps = [None] * len(spans)
    need(len(gaps) == len(spans), "missing gap observation")
    indices = [i for i, v in enumerate(spans) if v is not None]
    # After the short edit's end the finger can obscure the blade. Keep that
    # suffix in missing_spans. Do not infer any additional contact in it.
    need(indices and indices[0] == 0 and spans[128] is not None, "missing action endpoints")
    found = []
    for left, right in pairwise(indices):
        need(right - left <= 3, "long gap in blade trace")
        change = float(spans[right] - spans[left])
        if abs(change) < 8:
            continue
        need(right - left <= 2, "uncertain contact across gap")
        moment = right
        fraction, pads = None, None
        a = patches[left]
        check_displacement(a, patches[right], gaps[left], gaps[right], change)
        if right - left == 2:
            arrived, fraction, pads = mixed_contact(
                a, patches[left + 1], patches[right], gaps[left : right + 1], change
            )
            moment = left + 1 if arrived else right
        found.append(
            {
                "frame": moment + 1,
                "kind": "press" if change < 0 else "release",
                "edge_delta_px": change,
                "bracket": [left + 1, right + 1],
                "blur_fraction": fraction,
                "pads": pads,
            }
        )
    need(
        [f["kind"] for f in found] == ["press", "release"] * 3, "unexpected contact count or order"
    )
    return found


def pictures(path, plan):
    spans, areas, angles, gaps = [], [], {}, []
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        need(cap.isOpened() and abs(cap.get(cv2.CAP_PROP_FPS) - 24) < 1e-8, "decoder")
        for name, frame in plan["timeline"]:
            ok, image = cap.read()
            need(
                ok and image.shape == (1080, 1920, 3) and image.dtype == np.uint8,
                "missing native image",
            )
            if name == "Live":
                need(frame == len(spans) + 1, "photographed order")
                spans.append(observe._contact_span(image[:, :, ::-1]))
                gaps.append(pad_gap(image[:, :, 1]))
                areas.append(image[545:621, 1060:1150, 1].copy())
            elif name == "Insert" and 26 <= frame <= 43:
                angles[frame] = phase(frame, image)
        need(not cap.read()[0], "extra images")
    finally:
        cap.release()
    events = impacts(spans, areas, gaps)
    simple = [[v["frame"], v["kind"]] for v in events]
    need(simple == plan["live_cues"], "decoded action mismatch")
    detail = None
    if plan["macro"] is not None:
        detail = snap(angles, plan["studio"]["turn"])
        placement = {
            group: i for i, (name, group) in enumerate(plan["timeline"], 1) if name == "Live"
        }
        cues = [[plan["macro"] + detail["frame"] - 1, "press"]] + [
            [placement[f], k] for f, k in simple[1:]
        ]
    else:
        cues = simple
    need(cues == plan["cues"], "decoded close-up timing")
    return {
        "live": events,
        "missing_spans": [i for i, v in enumerate(spans, 1) if v is None],
        "studio": detail,
        "cues": cues,
    }


def audio(path, count):
    raw = delivery._ff(*delivery._input(path, "mov"), "-map", "0:a:0", "-f", "s16le", "-")
    need(len(raw) % 4 == 0 and count <= len(raw) // 4 < count + 1024, "unpadded length")
    return np.frombuffer(raw, "<i2").reshape(-1, 2)[:count], len(raw) // 4 - count


def check(root, pin):
    state, receipt = screen.opened(root, pin)
    samples = len(state["timeline"]) * 2000
    ref = cut.pcm(root / "Audio" / "Mix.wav", samples).reshape(-1, 2)
    reports = {}
    for file in (screen.MASTER, screen.WATCH):
        path = root / "Delivery" / file
        visual = pictures(path, state)
        decoded, pad = audio(path, samples)
        if file == screen.MASTER:
            need(pad == 0 and np.array_equal(ref, decoded), "master changed")
        sound = sync.check(ref, decoded, visual["cues"])
        reports[file] = {"picture": visual, "sound": sound, "trailing_samples": pad}
    need(screen.opened(root, pin) == (state, receipt), "changed release")
    return {"pass": all(v["sound"]["pass"] for v in reports.values()), "files": reports}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("film", type=Path)
    p.add_argument("seal")
    args = p.parse_args()
    report = check(args.film.absolute(), args.seal)
    print(json.dumps(report, allow_nan=False))
    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
