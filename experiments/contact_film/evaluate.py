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


def impacts(spans, patches):
    """Detect blade deflections. Allow one unresolved image with evidence.

    Assign a blurred transition to the first exposure with over half the
    visible change. Keep the ambiguity and bracket, even if the sound fits.
    """
    need(len(spans) == len(patches) == 142, "incomplete live action")
    indices = [i for i, v in enumerate(spans) if v is not None]
    found = []
    for left, right in pairwise(indices):
        change = float(spans[right] - spans[left])
        if abs(change) < 8:
            continue
        need(right - left <= 2, "uncertain contact across gap")
        moment = right
        fraction = None
        a = patches[left].astype(float)
        d = patches[right].astype(float) - a
        need(np.mean(d * d) > 25**2, "unsupported displacement")
        if right - left == 2:
            v = patches[left + 1].astype(float) - a
            fraction = float(np.sum(v * d) / np.sum(d * d))
            need(0.15 < fraction < 0.85 and abs(fraction - 0.5) >= 0.04, "ambiguous blur")
            moment = left + 1 if fraction > 0.5 else right
        found.append(
            {
                "frame": moment + 1,
                "kind": "press" if change < 0 else "release",
                "edge_delta_px": change,
                "bracket": [left + 1, right + 1],
                "blur_fraction": fraction,
            }
        )
    need(
        [f["kind"] for f in found] == ["press", "release"] * 3, "unexpected contact count or order"
    )
    return found


def pictures(path, plan):
    spans, areas, angles = [], [], {}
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
                areas.append(image[545:621, 1060:1150, 1].copy())
            elif name == "Insert" and 26 <= frame <= 43:
                angles[frame] = phase(frame, image)
        need(not cap.read()[0], "extra images")
    finally:
        cap.release()
    events = impacts(spans, areas)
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
