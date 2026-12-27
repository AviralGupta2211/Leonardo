"""Check visible 1.5 alignment in the IRIS shot 02 macro, 1920x1080 RGB16.

The label layout identifies a graduation in this take. This is neither OCR nor
a measurement of optical focus. Offsets are signed whole pixels perpendicular
to the copper pointer, positive to screen right. No contact time is inferred.
"""

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .temporal import _read

FRAMES = range(65, 130)
RELEASE, SEAT = 71, 108
# A 0.18 mm graduation at the final 46–49 mm field width is about 7–8 px.
# Allow half a stroke for segmentation and parallax between the two radii.
TOLERANCE = 4


@dataclass
class Mark:
    center: np.ndarray
    width: int
    height: int
    area: int


def _pointer(bgr):
    """Return the visible top and a basis across and along the red inlay.

    Fit x against y because the foot starts below the crop.
    """
    b, g, r = cv2.split(bgr)
    mask = (r > 150) & (cv2.subtract(r, cv2.max(b, g)) > 55)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    candidates = []
    for i, (x, y, w, h, area) in enumerate(stats):
        # 0.51 x 5.75 mm at roughly 35–42 px/mm. Exclude the horizontal trim.
        if y < 540 or not (55 <= h <= 280 and 12 <= area / h <= 30):
            continue
        if h < 170 and y + h != 1080:
            continue
        # Ignore sloping end caps. A clipped bounding box would bias the angle.
        rows, cols = np.nonzero(labels[y + 8 : y + h - 8, x : x + w] == i)
        slope, intercept = np.polyfit(rows + 8, cols, 1)
        residual = cols - (slope * (rows + 8) + intercept)
        if abs(slope) <= 0.4 and np.percentile(abs(residual), 95) <= 0.6 * area / h:
            axis = np.array([[1, -slope], [slope, 1]]) / np.hypot(1, slope)
            candidates.append((np.array([x + intercept, y]), axis))
    if len(candidates) != 1:
        raise ValueError("Missing or ambiguous copper pointer")
    return candidates[0]


def _label(tick, marks, axis):
    """Look above a major tick for narrow 1, left-of-center dot and wider 5.

    Work in units of graduation height (1.82 mm). The inscription center is
    3.14 mm higher. The other decimal in view, 0.8, has a centered dot.
    """
    one = dot = five = False
    for mark in marks:
        x, y = axis @ (mark.center - tick.center) / tick.height
        w, h = mark.width, mark.height
        if -2.2 < y < -1.4 and h > tick.height:
            if -1.3 < x < -0.55 and w < 0.5 * h:
                one = True
            if 0.3 < x < 1 and 0.45 * h < w < h:
                five = True
        if -0.6 < x < -0.1 and -1.55 < y < -0.9 and 8 <= w <= 34 and 9 <= h <= 27:
            dot = True
    return one and dot and five


def measure(image):
    """Locate both marks independently of frame number and expected travel."""
    if image.shape != (1080, 1920, 3) or image.dtype != np.uint16:
        raise ValueError("Expected a full-resolution BGR16 image")
    bgr = cv2.convertScaleAbs(image, alpha=1 / 257)
    tip, axis = _pointer(bgr)
    # Bright enamel in green separates from the blue reflections and red index.
    mask = (bgr[:, :, 1] > 170).astype("uint8")
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    marks = [
        Mark(center, w, h, area)
        for (_, _, w, h, area), center in zip(stats, centers, strict=True)
        if area >= 80 and h <= 120 and w <= 90
    ]
    candidates = []
    for tick in marks:
        # Major ticks project to about 60–76 px, minor ticks about half as long.
        # Motion blur broadens the moving strokes, especially mid-pull.
        thickness = tick.area / tick.height
        if not (52 <= tick.height <= 86 and tick.width <= 38 and 4 <= thickness <= 21):
            continue
        offset, along = axis @ (tick.center - tip)
        if -155 < along < -45 and _label(tick, marks, axis):
            candidates.append(
                {
                    "tick_xy_px": np.rint(tick.center).astype(int).tolist(),
                    "pointer_tip_xy_px": np.rint(tip).astype(int).tolist(),
                    "axis_x_at_tick_y_px": round(tick.center[0] - offset / axis[0, 0]),
                    "offset_px": round(offset),
                }
            )
    if len(candidates) != 1:
        raise ValueError("Missing or ambiguous 1.5 graduation")
    return candidates[0]


def assess(offsets):
    """Check the initial hold, gross travel and every frame of the final hold."""
    if set(offsets) != set(FRAMES) or any(type(x) is not int for x in offsets.values()):
        raise ValueError("Expected one whole-pixel offset per frame")
    initial = [offsets[f] for f in FRAMES if f <= RELEASE]
    seated = [offsets[f] for f in FRAMES if f >= SEAT]
    travel = offsets[SEAT] - offsets[RELEASE]
    steps = [offsets[f + 1] - offsets[f] for f in range(RELEASE, SEAT)]
    worst = max(range(SEAT, FRAMES.stop), key=lambda f: abs(offsets[f]))
    # 39 degrees on a 39 mm ring subtends roughly 900 px at release. Allow
    # perspective, one pointer width of initial drift and twice mean speed
    # for the eased pull. These are coarse checks, not a timing oracle.
    checks = {
        "initial_hold": max(initial) - min(initial) <= 18,
        "travel": 700 <= travel <= 1100,
        "approach": min(steps) >= -TOLERANCE and max(steps) * len(steps) <= 2 * travel,
        "aligned": abs(offsets[worst]) <= TOLERANCE,
        "stable": max(seated) - min(seated) <= TOLERANCE,
    }
    return {
        "initial_range_px": [min(initial), max(initial)],
        "travel_px": travel,
        "seat_offset_px": offsets[SEAT],
        "step_range_px": [min(steps), max(steps)],
        "seated_range_px": [min(seated), max(seated)],
        "worst_seated_frame": worst,
        "tolerance_px": TOLERANCE,
        "checks": checks,
        "ok": all(checks.values()),
    }


def run(pictures: Path) -> dict:
    """Read 0065.png through 0129.png. Missing evidence fails the whole take."""
    observations, errors = {}, {}
    digest = hashlib.sha256()
    for frame in FRAMES:
        try:
            image = _read(pictures / f"{frame:04}.png")
        except (OSError, ValueError, cv2.error):
            errors[frame] = "Missing or invalid RGB16 picture"
            digest = None
            continue
        if digest is not None:
            digest.update(memoryview(image.astype("<u2", copy=False)))
        try:
            observations[frame] = measure(image)
        except ValueError as exc:
            errors[frame] = str(exc)
    result = None if errors else assess({f: v["offset_px"] for f, v in observations.items()})
    return {
        "cues": {"first": FRAMES.start, "release": RELEASE, "seat": SEAT, "last": FRAMES.stop - 1},
        "frames_bgr16_le_sha256": None if digest is None else digest.hexdigest(),
        "observations": observations,
        "errors": errors,
        "result": result,
        "ok": result is not None and result["ok"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    report = run(args.pictures)
    with args.report.open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(report["result"] or report["errors"]))
    if not report["ok"]:
        raise SystemExit("Focus check failed. Inspect the report.")


if __name__ == "__main__":
    main()
