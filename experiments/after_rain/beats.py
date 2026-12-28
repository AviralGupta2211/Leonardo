"""Measure audiovisual cues on both private deliveries, independently of their authors.

For this film only. The targets precede any second operator note. Report a
deliberate departure as a change in intent before deciding if it needs a repair.
The published clocks, geometry and independent viewing remain separate checks.
"""

import argparse
import json
import math
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from experiments.iris import delivery, finish

from . import production, records
from .records import digest, need

N = 480_000
STEP = 2000
STEMS = ("canopy", "drops", "pass", "reveal", "pushes", "recovery")


def sound(root):
    def read(path):
        x = finish.pcm(records.physical(path))
        need(x.shape == (N, 2), "stereo clock")
        return x.astype("f8")

    folder = root / "Audio"
    mix = read(folder / "Mix.wav")
    stems = {k: read(folder / "Stems" / f"{k}.wav") for k in STEMS}
    need(np.array_equal(mix, sum(stems.values())), "mix differs from sum of prints")
    return mix, stems


def decode(path):
    data = delivery._ff(*delivery._input(path, "mov"), "-map", "0:a:0", "-f", "s16le", "-")
    need(len(data) % 4 == 0 and N <= len(data) // 4 < N + 1024, "audio sample count")
    return np.frombuffer(data, "<i2").reshape(-1, 2)[:N].astype("f8")


def alignment(x, y):
    """24 separate windows per channel. Search both ways up to a whole picture."""
    need(x.shape == y.shape == (N, 2), "stereo alignment shape")
    a = x.astype("f8").reshape(24, -1, 2)[:, STEP:-STEP]
    b = y.astype("f8").reshape(24, -1, 2)
    length = 1 << (a.shape[1] + b.shape[1] - 2).bit_length()
    fft = np.fft.rfft
    cross = fft(b, length, axis=1) * fft(a[:, ::-1], length, axis=1)
    values = np.fft.irfft(cross, length, axis=1)[:, a.shape[1] - 1 : b.shape[1]]
    c = np.pad(np.cumsum(b * b, axis=1), ((0, 0), (1, 0), (0, 0)))
    scale = (a * a).sum(axis=1, keepdims=True) * (c[:, a.shape[1] :] - c[:, : -a.shape[1]])
    scores = values / np.sqrt(np.maximum(scale, 1))
    # A silent reference contains no timing information. Never let argmax
    # turn an empty search into a fictitious whole-picture shift.
    active = np.any(a != 0, axis=1)
    missing = int((active & (scale.max(axis=1) == 0)).sum())
    worst = np.where(active, scores.max(axis=1), np.inf)
    i, chan = np.unravel_index(worst.argmin(), (24, 2))
    peaks = scores.argmax(axis=1) - STEP
    # Resolve exact ties in favour of an identical, zero-shift window.
    centre = b[:, STEP:-STEP]
    aligned = np.all(a == centre, axis=1)
    silent_changes = int((~active & ~aligned).sum())
    lags = np.where(active & ~aligned & (scale.max(axis=1) > 0), peaks, 0)
    energy = float((x.astype("f8") ** 2).sum())
    error = float(((y.astype("f8") - x) ** 2).sum())
    snr = 10 * math.log10(energy / error) if error and energy else None
    return {
        "max_lag_samples": int(abs(lags).max()),
        "min_peak_correlation": float(worst.min()) if active.any() else None,
        "measured_windows": int(active.sum()) - missing,
        "silent_reference_windows": int((~active).sum()),
        "unexpected_sound_windows": silent_changes,
        "missing_windows": missing,
        "worst_block_first_picture": int(i) * 10 + 1 if active.any() else None,
        "channel": "LR"[chan] if active.any() else None,
        "snr_db": snr,
        "exact_pcm": bool(not error),
    }


def power(signal):
    """Balance is positive on the right, negative on the left."""
    left, right = (signal.astype("f8").reshape(-1, STEP, 2) ** 2).sum(axis=1).T
    return left + right, (right - left) / np.maximum(1, right + left)


def _attack(signal, a, b, *, residual=None):
    energy, balance = power(signal)
    i = a - 1 + int(energy[a - 1 : b].argmax())
    if energy[i] <= 0:
        return {"peak": None, "pan": None}
    if residual is not None:
        energy, balance = power(signal + residual)
        i = a - 1 + int(energy[a - 1 : b].argmax())
        if energy[i] <= 0:
            return {"peak": None, "pan": None}
    return {"peak": i + 1, "pan": float(balance[i])}


def events(mix, stems, coded):
    # Measure the heard mix directly. Residual estimates of individual stems
    # also contain the codec error of the whole track.
    error = coded - mix
    brush = stems["pass"] + error
    _, direct = power(coded)
    _, isolated = power(brush)
    return {
        "pass": _attack(stems["pass"], 76, 90, residual=error),
        "full_pass": _attack(coded, 76, 90),
        "full_pan_81_85": direct[[80, 84]].tolist(),
        "residual_pan_81_85": isolated[[80, 84]].tolist(),
        "opening": _attack(stems["reveal"], 112, 148, residual=error),
        "wing": [
            _attack(stems["pushes"], a, b, residual=error)
            for a, b in ((182, 194), (200, 212), (219, 230))
        ],
        "drop": _attack(stems["drops"], 231, 240, residual=error),
    }


def brush(red):
    """Look for the passing dark silhouette against warmer scales."""
    before = np.asarray(red[78], dtype="f8")
    behind = np.minimum(before, red[87])
    x = (np.arange(behind.shape[1]) + 0.5) / behind.shape[1]
    strength, centres = [], []
    for f in range(80, 87):
        delta = np.maximum(0, behind - red[f] - 26)
        strength.append(float(delta.mean()))
        centres.append(float((x * delta).sum() / delta.sum()) if strength[-1] >= 0.1 else None)
    return {
        "peak": 80 + int(np.argmax(strength)),
        "red_loss": max(strength),
        "direction_81_84": centres[1:5],
    }


def colour(bgr):
    b, g, r = cv2.split(bgr.astype("int16"))
    wing = (b - r > 55) & (b - g > 12) & (b > 84)
    count = int(wing.sum())
    h, w = wing.shape
    return {
        "coverage": count / wing.size,
        "x": float(wing.sum(axis=0) @ ((np.arange(w) + 0.5) / w) / count) if count else None,
        "y": float(wing.sum(axis=1) @ ((np.arange(h) + 0.5) / h) / count) if count else None,
    }


def leaving(rows):
    """Image-space blue wing signatures for this lighting, lens and shot only.

    The first downstroke hides the dorsal side. It sweeps back into view on
    the right, then the last blue patch departs across the upper left edge.
    A centroid describes the visible colour, not the animal's centre.
    """
    start, raised = rows[174], rows[184]
    dip = min(range(186, 190), key=lambda f: rows[f]["coverage"])
    return_arc = max(range(190, 194), key=lambda f: rows[f]["coverage"])
    top = max(range(196, 200), key=lambda f: rows[f]["coverage"])
    a, b = rows[return_arc], rows[top]
    return {
        "raised": bool(
            min(start["coverage"], raised["coverage"]) > 0.02 and start["y"] - raised["y"] > 0.12
        ),
        "downstroke": bool(
            rows[dip]["coverage"] < 0.002
            and a["coverage"] > 0.004
            and a["x"] > 0.49
            and a["y"] > 0.4
        ),
        "upper_exit": bool(
            b["coverage"] > 0.005
            and b["x"] < 0.41
            and b["y"] < 0.22
            and max(rows[f]["coverage"] for f in (202, 203, 204)) < 0.002
        ),
        "dip": dip,
        "return": return_arc,
        "last_crest": top,
        "samples": rows,
    }


def sparkle(bgr, box, centre):
    """Locate the achromatic glint near a separately projected drop.

    Brightness inside the projected neighborhood above a local annulus.
    This does not track the centre of mass or validate refraction.
    """
    k = bgr.shape[1] / 1920
    x, y = np.array(centre) * k
    r = min(box[2] - box[0], box[3] - box[1]) * k / 2
    need(r > 0, "empty bead")
    x0, y0 = max(0, int(x - 2.2 * r)), max(0, int(y - 2.2 * r))
    cut = bgr[y0 : int(y + 2.2 * r) + 1, x0 : int(x + 2.2 * r) + 1]
    grey = cut.min(axis=2).astype(float)
    yy, xx = np.indices(grey.shape)
    xx, yy = xx + x0 + 0.5, yy + y0 + 0.5
    radius = np.hypot(xx - x, yy - y) / r
    rim = grey[(radius > 1.35) & (radius < 2)]
    need(len(rim) > 0 and (radius <= 1.3).any(), "missing drop area")
    floor = np.median(rim)
    weight = np.maximum(0, grey - floor - 22) * (radius <= 1.3)
    n = weight.sum()
    return {
        "peak_above_local": float(grey[radius <= 1.3].max() - floor),
        "x": float((weight * xx).sum() / n / k) if n else None,
        "y": float((weight * yy).sum() / n / k) if n else None,
        "samples": int((weight > 0).sum()),
    }


def picture(movie, size, rows):
    cover = {int(r["frame"]): r for r in rows if r["frame"] % 1 == 0}
    reader = cv2.VideoCapture(str(movie), cv2.CAP_FFMPEG)
    red, blue, drop, stroke = {}, {}, {}, {}
    try:
        need(reader.isOpened(), "decoder")
        for f in range(1, 241):
            ok, im = reader.read()
            need(ok and im.shape == (size[1], size[0], 3), "wrong picture count or size")
            if 78 <= f <= 87:
                red[f] = im[:, :, 2].copy()
            if f == 65 or 105 <= f <= 164:
                blue[f] = colour(im)["coverage"]
            if 174 <= f <= 204:
                stroke[f] = colour(im)
            if 218 <= f <= 231:
                d = cover[f]
                drop[str(f)] = sparkle(im, d["box_px"], d["centre_px"])
        need(not reader.read()[0], "extra pictures")
    finally:
        reader.release()
    return {
        "pass": brush(red),
        "departure": leaving(stroke),
        "underside_blue": blue[65],
        "first_blue_tenth": next((f for f in range(105, 165) if blue[f] > 0.10), None),
        "fully_open_min": min(blue[f] for f in range(140, 165)),
        "drop": drop,
    }


def judge(pic, sound, sync, *, master):
    blade = pic["pass"]
    path = blade["direction_81_84"]
    first = pic["first_blue_tenth"]
    marks = [v["y"] for k, v in pic["drop"].items() if int(k) >= 226 and v["y"] is not None]
    wings = sound["wing"]
    departure = pic["departure"]

    def near(event, goal, margin):
        return event["peak"] is not None and abs(event["peak"] - goal) <= margin

    return {
        "clock": sync["max_lag_samples"] <= 2
        and sync["min_peak_correlation"] is not None
        and sync["min_peak_correlation"] >= 0.9
        and not sync.get("missing_windows")
        and not sync.get("unexpected_sound_windows"),
        "pcm_if_master": (not master or sync["exact_pcm"]),
        "visible_leaf": (
            blade["red_loss"] > 1.0
            and abs(blade["peak"] - 83) <= 1
            and all(x is not None for x in path)
            and path[0] - path[-1] > 0.15
        ),
        "brush_timing": all(near(sound[k], blade["peak"], 2) for k in ("pass", "full_pass")),
        "brush_stereo": all(
            sound[k][0] > 0.04 and sound[k][1] < -0.04
            for k in ("full_pan_81_85", "residual_pan_81_85")
        ),
        "unfold": (
            pic["underside_blue"] < 0.01
            and first is not None
            and 119 <= first <= 131
            and pic["fully_open_min"] > 0.14
        ),
        "opening_sound": near(sound["opening"], 132, 3),
        "visible_departure": all(departure[k] for k in ("raised", "downstroke", "upper_exit"))
        and near(wings[0], departure["dip"], 4),
        "flight_timing": all(near(w, f, 3) for w, f in zip(wings, (186, 205, 224), strict=True)),
        "receding_left": all(w["pan"] is not None and w["pan"] < -0.15 for w in wings[1:]),
        "visible_fall": len(marks) >= 5
        and marks[-1] - marks[0] > 70
        and all(x < y for x, y in pairwise(marks)),
        "offscreen_right": near(sound["drop"], 235, 2) and sound["drop"]["pan"] > 0,
    }


def study(root, name, size, rows):
    path = records.physical(root / "Delivery" / name)
    mix, stems = sound(root)
    actual = decode(path)
    sync = alignment(mix, actual)
    ear = events(mix, stems, actual)
    visual = picture(path, size, rows)
    tests = judge(visual, ear, sync, master=name == production.MASTER)
    return {
        "checks": tests,
        "pass": all(tests.values()),
        "clock": sync,
        "sound": ear,
        "picture": visual,
    }


def run(root, seal, geometry):
    doc = production.opened(root, seal)
    checks = json.loads(records.physical(geometry).read_bytes())
    need(
        checks["scene_sha256"] == doc["files"]["Scene.blend"]
        and checks["witness_sha256"] == digest(records.HERE / "droptest.py")
        and checks["headline"]["pass"],
        "need the passing water report for this scene",
    )
    cv2.setNumThreads(1)
    movies = {
        name: study(root, name, doc["delivery"]["size"], checks["frames"])
        for name in (production.WATCH, production.MASTER)
    }
    production.opened(root, seal)
    return {
        "release": seal,
        "water": digest(geometry),
        "films": movies,
        "pass": all(row["pass"] for row in movies.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("seal")
    parser.add_argument("water_report", type=Path)
    args = parser.parse_args()
    result = run(args.root, args.seal, args.water_report)
    print(json.dumps(result, indent=2, allow_nan=False, sort_keys=True))
    raise SystemExit(0 if result["pass"] else 1)
