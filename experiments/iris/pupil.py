"""Read the visible iris motion from the final edit. This detector is specific to this shot."""

import argparse
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np

from .temporal import _read

FRAMES = range(139, 196)
INTERVALS = {"close": (142, 168), "open": (177, 192)}


def measure(image):
    """Estimate apparent radius in pixels, without the frame number or any motion data."""
    if image.shape != (1080, 1920, 3) or image.dtype != np.uint16:
        raise ValueError("Expected a full-resolution BGR16 image")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32) / 257
    theta = (2 * np.pi / 360) * np.arange(360)[:, None]
    radii = np.arange(100, 540)
    x, y = 959.5 + radii * np.cos(theta), 539.5 + radii * np.sin(theta)
    polar = cv2.remap(gray, x.astype("f"), y.astype("f"), cv2.INTER_LINEAR)
    # The aperture is dark. Cap contrast so a few powerful glints cannot choose the rim.
    gradient = polar[:, 8:] - polar[:, :-8]
    weight = np.clip(gradient / 15, 0, 1) * np.clip(2 - polar[:, :-8] / 40, 0, 1)
    center = radii[4:-4]
    response = cv2.blur(weight, (25, 1)).mean(axis=0)
    peak = center[np.argmax(np.where((center >= 125) & (center <= 505), response, -1))]
    near = np.abs(center - peak) <= 31
    signal = weight[:, near]
    usable = signal.max(axis=1) > 0.25
    values = center[near][signal[usable].argmax(axis=1)]
    if len(values) < 180:
        raise ValueError("Insufficient visible boundary")
    return {"radius_px": float(np.median(values)), "rays": len(values)}


def projected(frame, lag):
    """Brief in millimetres, with separate timing for the dolly and the mechanism."""
    t = (frame - 133) / 71
    width = 77 - 32 * math.sin(math.pi * t)
    event = frame - lag
    phase = (event - 142) / 26 if event <= 177 else (192 - event) / 15
    phase = min(max(0, phase), 1)
    radius = 16 - 11.75 * phase**2 * (3 - 2 * phase)
    return 1920 * radius / width


def clock(measured, first, last):
    frames = range(first, last + 1)
    y = np.array([measured[f] for f in frames])
    scores = []
    for lag in range(-3, 4):
        x = np.array([projected(f, lag) for f in frames])
        gain = float(np.dot(x, y) / np.dot(x, x))
        rms = float(np.sqrt(np.mean(np.square(x * gain - y))))
        scores.append((rms, lag))
    (best, shift), (second, _) = sorted(scores)[:2]
    return {
        "lag": shift,
        "rms_px": best,
        "runner_up_px": second,
        "ok": shift == 0 and best < second and best <= 0.75 * second,
    }


def assess(measured):
    if set(measured) != set(FRAMES) or any(
        not math.isfinite(r) or r <= 0 for r in measured.values()
    ):
        raise ValueError("Expected one finite radius per frame")
    # This independent amplitude check uses the nominal projection, with no fitted gain.
    errors = {f: abs(measured[f] / projected(f, 0) - 1) for f in FRAMES}
    clocks = {name: clock(measured, *span) for name, span in INTERVALS.items()}
    worst = max(errors, key=errors.get)
    return {
        "events": clocks,
        "worst_frame": worst,
        "max_relative": errors[worst],
        "ok": errors[worst] <= 0.05 and all(c["ok"] for c in clocks.values()),
    }


def controls(y):
    # Shift actual observations, including the camera's motion. Do not change the reference.
    output = {}
    for label, offset in (("early", 1), ("late", -1)):
        trial = {f: y.get(f + offset, y[f]) for f in FRAMES}
        output[label] = assess(trial)
    output["freeze"] = assess({f: y[182] if 182 <= f <= 188 else y[f] for f in FRAMES})
    return output


def run(pictures):
    cv2.setNumThreads(1)
    observations = {}
    digest = hashlib.sha256()
    for frame in FRAMES:
        source = pictures / f"{frame:04}.png"
        image = _read(source)
        try:
            observations[frame] = measure(image)
        except ValueError as exc:
            raise ValueError(f"Frame {frame}: {exc}") from exc
        digest.update(image.astype("<u2", copy=False).tobytes())
    y = {f: v["radius_px"] for f, v in observations.items()}
    result = assess(y)
    trials = controls(y)
    return {
        "frames_bgr16_le_sha256": digest.hexdigest(),
        "result": result,
        "controls": trials,
        "observations": observations,
        "ok": result["ok"] and not any(c["ok"] for c in trials.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    row = run(args.pictures)
    with args.report.open("x") as stream:
        json.dump(row, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(row["result"]))
    if not row["ok"]:
        raise SystemExit("The visible iris or its controls failed. Inspect the report.")


if __name__ == "__main__":
    main()
