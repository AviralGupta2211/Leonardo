"""Screen travel of the visible ruby at the two cuts.

The dominant red patch is a possible fixation target. Its long axis describes
apparent foreshortening. Eye movements and rotor phase remain unknown. The
search uses the entire image without camera, mask or tracking data.

Coordinates and lengths are in a 1920 x 1080 display, measured right and down
from its top left corner. Pixel centres start at half a pixel. Angles increase
clockwise from horizontal, modulo 180 degrees. Motion is always in playback
order within one shot. Threshold sensitivity measures segmentation drift
only. It cannot bound the physical registration error.
"""

import math
from pathlib import Path

import cv2
import numpy as np

# Last live, first and last detail, first returning live, detail source length.
_EDITS = {
    "Before": (27, 5, 44, 28, 74),
    "After": (31, 1, 27, 59, 27),
    "Long": (27, 1, 74, 28, 74),
}
_PILOT = {1, 9, 14, 22, 27}


def _axial(angle):
    return (angle + 90) % 180 - 90


def _patch(red, threshold, core, opening):
    """Grow from strongly red pixels into the connected, fainter outline."""
    mask = (red >= threshold * 257).astype(np.uint8)
    if opening is not None:
        # Suppress narrow streaks of reflected colour in the enlarged shot.
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, opening)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    seeds = np.bincount(labels[red >= core * 257], minlength=count)
    seeds[0] = 0
    best = int(seeds.argmax())
    if seeds[best] < 4 or seeds[best] < 0.1 * stats[best, cv2.CC_STAT_AREA]:
        return {"flags": ["weak_or_missing_red"]}
    core_pixels = int(seeds[best])
    seeds[best] = 0
    runner_up = int(seeds.max()) / core_pixels
    if runner_up >= 0.5:
        return {"flags": ["competing_red_patches"]}

    height, width = red.shape
    x, y, w, h, area = map(int, stats[best])
    if x == 0 or y == 0 or x + w == width or y + h == height:
        return {"flags": ["clipped"]}
    region = (labels[y : y + h, x : x + w] == best).astype(np.uint8)
    # A highlight can punch a hole through the red. Assume a convex outline
    # but refuse to infer a whole jewel from a sparse arc or a line.
    hull = cv2.convexHull(cv2.findNonZero(region))
    cv2.fillConvexPoly(region, hull, 1)
    m = cv2.moments(region, binaryImage=True)
    mass = m["m00"]
    if area < 0.5 * mass or area < 12:
        return {"flags": ["insufficient_support"]}

    # A filled ellipse has principal variances equal to diameter² / 16.
    covariance = np.array([[m["mu20"], m["mu11"]], [m["mu11"], m["mu02"]]]) / mass
    values, vectors = np.linalg.eigh(covariance)
    minor, major = map(float, 4 * np.sqrt(values.clip(min=0)))
    if minor < 2:
        return {"flags": ["insufficient_support"]}
    flags = []
    if minor < 7:
        flags.append("thin_patch")
    angle = _axial(math.degrees(math.atan2(vectors[1, 1], vectors[0, 1])))
    if minor > 0.85 * major:
        flags.append("near_circular")
        angle = None

    scale = 1920 / width
    return {
        "center_px": [(x + 0.5 + m["m10"] / mass) * scale, (y + 0.5 + m["m01"] / mass) * scale],
        "major_px": major * scale,
        "minor_px": minor * scale,
        "axis_deg": angle,
        "core_pixels": core_pixels,
        "runner_up_fraction": runner_up,
        "flags": flags,
    }


def _observe(image, shot):
    # Unsigned saturating subtraction. Thresholds are expressed in 8-bit
    # display codes but the measurement keeps all 16 bits, including live.
    blue, green, red = cv2.split(image)
    excess = cv2.subtract(red, cv2.max(blue, green))
    if shot == "live":
        level, step, core = 70, 6, 95
        opening = None
    else:
        level, step, core = 95, 10, 115
        diameter = 2 * round(image.shape[0] / 180) + 1
        opening = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter))

    spot = _patch(excess, level, core, opening)
    if "center_px" not in spot:
        return spot
    # A fringe can join a component on one side before the other. Testing
    # only the endpoints misses a large temporary shift in that interval.
    trials = [
        _patch(excess, t, core, opening)
        for t in range(level - step, level + step + 1)
        if t != level
    ]
    if any("center_px" not in t for t in trials):
        spot["flags"].append("unstable_detection")
        return spot
    drift = max(math.dist(t["center_px"], spot["center_px"]) for t in trials)
    resize = max(abs(t["major_px"] - spot["major_px"]) for t in trials)
    spot.update(center_shift_px=drift, major_shift_px=resize)
    if drift > 0.1 * spot["major_px"] or resize > 0.2 * spot["major_px"]:
        spot["flags"].append("threshold_sensitive")
    if spot["axis_deg"] is not None:
        if any(t["axis_deg"] is None for t in trials):
            spot["flags"].append("unstable_axis")
        else:
            tilt = max(abs(_axial(t["axis_deg"] - spot["axis_deg"])) for t in trials)
            spot["axis_shift_deg"] = tilt
            if tilt > 5:
                spot["flags"].append("unstable_axis")
    return spot


def _motion(samples, pixel):
    """Two consecutive steps, with a conservative check for centre jitter."""
    if len(samples) != 3 or any("center_px" not in s for s in samples):
        return None
    centers = np.array([s["center_px"] for s in samples])
    steps = np.diff(centers, axis=0)
    velocity = steps.mean(axis=0)
    shifts = [s.get("center_shift_px") for s in samples]
    # One native pixel for sampling, plus the two endpoint perturbations.
    floor = None if None in shifts else (pixel + shifts[0] + shifts[2]) / 2
    speed = math.hypot(*velocity)
    return {
        "frames": [s["frame"] for s in samples],
        "steps_px": steps.tolist(),
        "velocity_px_per_frame": velocity.tolist(),
        "net_speed_px_per_frame": speed,
        "jitter_floor_px_per_frame": floor,
        "resolved": floor is not None and speed > floor,
    }


def _side(folder, shot, boundary, outgoing, sizes, pilot=False):
    first = boundary - 2 if outgoing else boundary
    frames = [boundary] if pilot else range(first, first + 3)
    samples = []
    for frame in frames:
        image = cv2.imread(str(folder / f"{frame:04d}.png"), cv2.IMREAD_UNCHANGED)
        if image is None or image.dtype != np.uint16 or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(f"{shot} frame {frame} must be a readable RGB16 PNG")
        height, width = image.shape[:2]
        size = [width, height]
        if width * 9 != height * 16 or sizes.setdefault(shot, size) != size:
            raise ValueError(f"{shot} requires a consistent 16:9 raster")
        if pilot and size != [640, 360]:
            raise ValueError("the sparse detail pilot must be 640 x 360")
        samples.append({"shot": shot, "frame": frame, **_observe(image, shot)})
    endpoint = samples[-1] if outgoing else samples[0]
    endpoint["motion"] = _motion(samples, 1920 / sizes[shot][0])
    if endpoint["motion"] is None:
        endpoint["flags"].append("no_adjacent_frames" if pilot else "unmeasured_motion")
    return endpoint


def _cut(start, end):
    result = {
        "from": start,
        "to": end,
        "delta_px": None,
        "jump_px": None,
        "jump_drift_px": None,
        "jump_diagonal_fraction": None,
        "axis_delta_deg": None,
        "detail_over_live_major": None,
    }
    if "center_px" not in start or "center_px" not in end:
        return result
    a, b = start["center_px"], end["center_px"]
    result["delta_px"] = [x2 - x1 for x1, x2 in zip(a, b, strict=True)]
    result["jump_px"] = math.dist(a, b)
    # By the triangle inequality the jump can change by at most this
    # amount under the tested independent threshold variations.
    if "center_shift_px" in start and "center_shift_px" in end:
        result["jump_drift_px"] = start["center_shift_px"] + end["center_shift_px"]
    result["jump_diagonal_fraction"] = result["jump_px"] / math.hypot(1920, 1080)
    if start["axis_deg"] is not None and end["axis_deg"] is not None:
        result["axis_delta_deg"] = _axial(end["axis_deg"] - start["axis_deg"])
    live, detail = (start, end) if start["shot"] == "live" else (end, start)
    result["detail_over_live_major"] = detail["major_px"] / live["major_px"]
    return result


def _inventory(folder):
    return {int(p.stem) for p in folder.glob("[0-9]" * 4 + ".png") if p.is_file()}


def measure(live: Path, detail: Path, version: str) -> dict:
    """Check source numbering and decode only the visible sides of both joins.

    Pass two trusted local directories of four-digit RGB16 PNGs. The sparse
    After pilot can measure endpoints only on the detail side. The size ratio
    always divides detail by live. The angle delta follows playback order.
    Motion is resolved when net speed exceeds the sampling and threshold
    jitter estimate. A missing or ambiguous target leaves derived comparisons
    null. No files are written.
    """
    if version not in _EDITS:
        raise ValueError("expected Before, After or Long")
    leave, first, last, resume, length = _EDITS[version]
    if _inventory(live) != set(range(1, 143)):
        raise ValueError("expected live frames 1 through 142")
    numbers = _inventory(detail)
    pilot = version == "After" and numbers == _PILOT
    if not pilot and numbers != set(range(1, length + 1)):
        raise ValueError(f"expected detail frames 1 through {length}")
    sizes = {}
    entry = _cut(
        _side(live, "live", leave, True, sizes),
        _side(detail, "detail", first, False, sizes, pilot),
    )
    exit_cut = _cut(
        _side(detail, "detail", last, True, sizes, pilot),
        _side(live, "live", resume, False, sizes),
    )
    return {
        "version": version,
        "pilot": pilot,
        "source_sizes": sizes,
        "display_size": [1920, 1080],
        "entry": entry,
        "exit": exit_cut,
    }
