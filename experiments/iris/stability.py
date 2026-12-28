"""Find temporal trouble at native size. Estimate motion without the frame being judged.

Use a known cut list. Each tile aligns the two outer pictures, then predicts the
middle one. A rejected match counts as unknown. Scores are review leads in luma
steps. Motion, illumination, repeating patterns and intentional flashes can fool them.
"""

import argparse
import itertools
import json
import math
import subprocess
import tempfile
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from . import delivery
from .finish import require, sha

MIN_TILE = 56
COLUMNS = 8


def match(before, after):
    """Use a wide search for the focus pull. Reject competing correlation peaks."""
    if np.array_equal(before, after):
        return 0, 0
    # Up to 38 pixels of motion per frame in the 1.5 index pull, over two intervals.
    radius = min(88, min(before.shape) // 2 - 26)
    if radius < 2:
        return None
    movements = []
    for center, field in ((before, after), (after, before)):
        patch = center[radius:-radius, radius:-radius]
        if cv2.meanStdDev(patch)[1][0, 0] < 1:
            return None
        response = cv2.matchTemplate(field, patch, cv2.TM_CCOEFF_NORMED)
        _, value, _, (x, y) = cv2.minMaxLoc(response)
        if not (value >= 0.85 and 0 < x < 2 * radius and 0 < y < 2 * radius):
            return None
        # Repeated knurling can match one or several ridges away from the true feature.
        response[max(0, y - 5) : y + 6, max(0, x - 5) : x + 6] = -1
        if cv2.minMaxLoc(response)[1] > value - 0.02:
            return None
        movements.append((x - radius, y - radius))
    (x, y), (u, v) = movements
    if abs(x + u) > 1 or abs(y + v) > 1:
        return None
    return round((x - u) / 2), round((y - v) / 2)


def residual(left, center, right):
    """Use every pixel for the uncompensated score, and only overlap for the prediction."""
    raw = (
        cv2.norm(center, cv2.addWeighted(left, 0.5, right, 0.5, 0, dtype=cv2.CV_32F), cv2.NORM_L1)
        / center.size
    )
    motion = match(left, right)
    row = {"raw": raw, "tracked": None, "motion": motion, "coverage": 0.0}
    if motion is None:
        return row
    dx, dy = motion
    w, h = center.shape[1], center.shape[0]
    if dx == dy == 0:
        l, r, c = left, right, center
    else:
        # Choose the same valid rectangle on the middle grid for both endpoints.
        sx, sy = (abs(dx) + 1) // 2, (abs(dy) + 1) // 2
        c = center[sy : h - sy, sx : w - sx]

        def sample(image, sign):
            return cv2.getRectSubPix(
                image, (c.shape[1], c.shape[0]), ((w - 1 + sign * dx) / 2, (h - 1 + sign * dy) / 2)
            )

        l, r = sample(left, -1), sample(right, 1)
    # Don't interpret weak texture, ambiguous phase or changing visibility as a clean patch.
    if cv2.norm(l, r, cv2.NORM_L1) / c.size > 5:
        return row
    prediction = cv2.addWeighted(l, 0.5, r, 0.5, 0, dtype=cv2.CV_32F)
    row.update(tracked=cv2.norm(c, prediction, cv2.NORM_L1) / c.size, coverage=c.size / center.size)
    return row


def curved_motion(left, middle, right):
    """Fit endpoint flow in both directions, invert to halfway, then test the withheld image."""
    h, w = left.shape
    # Use integer native coordinates for the prediction. Pixel intensities never enter the fit
    # from the withheld middle frame, even when its edges or illumination are badly wrong.
    size = (max(32, w // 3), max(32, h // 3))

    def reduce_image(image):
        return cv2.resize(image, size, interpolation=cv2.INTER_AREA)

    first, last = reduce_image(left), reduce_image(right)
    grid = np.indices(first.shape, dtype=np.float32)[::-1].transpose(1, 2, 0).copy()

    def halfway(a, b):
        solver = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        flow = solver.calc(a, b, None)
        sample = grid - flow * 0.5
        for _ in range(2):
            sample = grid - 0.5 * cv2.remap(
                flow, sample, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            )
        return sample - grid

    x, y = halfway(first, last), halfway(last, first)
    # Both outer pixels must predict the same displacement in opposite directions.
    # Invert and align without smoothing the measured middle image.
    scale = np.array((w / size[0], h / size[1]), np.float32)
    aligned = np.linalg.norm((x + y) * scale, axis=2) <= 1
    support = cv2.resize(aligned.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    native = np.indices((h, w), dtype=np.float32)[::-1].transpose(1, 2, 0)

    def warp(image, offset):
        location = native + cv2.resize(offset * scale, (w, h))
        return cv2.remap(
            image,
            location,
            None,
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=-1000,
        )

    a, b = warp(left.astype("f"), x), warp(right.astype("f"), y)
    support &= (a >= 0) & (b >= 0) & (cv2.blur(cv2.absdiff(a, b), (7, 7)) <= 5)
    return np.abs(middle - (a + b) * 0.5), support


def score(a, b, c):
    h, w = b.shape
    require(
        a.shape == b.shape == c.shape and min(h, w) >= 96 and w >= COLUMNS * MIN_TILE,
        "different frame shapes or too few pixels",
    )
    rows = max(2, round(h * COLUMNS / w))
    require(h // rows >= MIN_TILE, "too few rows")
    require(all(p.dtype == np.uint8 for p in (a, b, c)), "expected 8-bit luma")
    frames = [p.astype(np.float32) for p in (a, b, c)]
    alternate = None
    result = []
    for i in range(rows * COLUMNS):
        row, col = divmod(i, COLUMNS)
        block = np.s_[
            row * h // rows : (row + 1) * h // rows, col * w // COLUMNS : (col + 1) * w // COLUMNS
        ]
        note = residual(*(p[block] for p in frames))
        if note["tracked"] is None:
            if alternate is None:
                alternate = curved_motion(a, b, c)
            errors, valid = alternate
            mask = valid[block]
            part = cv2.countNonZero(mask) / mask.size
            if part >= 0.25:
                note.update(tracked=cv2.mean(errors[block], mask)[0], coverage=part, motion="flow")
        result.append(note)
    return result


def summary(observations):
    if not observations:
        return {"frames_tested": 0, "coverage": None, "raw": None, "tracked": None, "bursts": []}
    count = len(observations)
    columns = list(zip(*observations.values(), strict=True))
    result = {
        "frames_tested": count,
        "coverage": sum(v["coverage"] for col in columns for v in col) / (count * len(columns)),
    }

    result["flow_tiles"] = sum(v["motion"] == "flow" for col in columns for v in col)
    result["tile_frames"] = len(columns) * count

    def location(index):
        return {"row": index // COLUMNS + 1, "column": index % COLUMNS + 1}

    for key in ("raw", "tracked"):
        top = None
        for i, col in enumerate(columns):
            vals = [x[key] for x in col if x[key] is not None]
            if len(vals) < math.ceil(count / 4):
                continue
            average = sum(vals) / len(vals)
            if top is None or average > top["mean"]:
                top = {**location(i), "mean": average, "frames": len(vals)}
        result[key] = top
    peaks = [
        {**location(i), "frame": f, **v}
        for f, entries in observations.items()
        for i, v in enumerate(entries)
        if v["tracked"] is not None
    ]
    # Raw motion on an unmeasurable tile must survive aggregation as an explicit lead.
    uncertain = [
        {**location(i), "frame": f, "raw": v["raw"]}
        for f, entries in observations.items()
        for i, v in enumerate(entries)
        if v["tracked"] is None
    ]
    result["unknown_peaks"] = sorted(uncertain, key=lambda p: p["raw"], reverse=True)[:3]
    result["bursts"] = sorted(peaks, key=lambda p: p["tracked"], reverse=True)[:3]
    result["unknown_tiles"] = sum(all(v["tracked"] is None for v in col) for col in columns)
    return result


def scan(frames, starts):
    require(
        starts
        and starts[0] == 1
        and all(type(f) is int for f in starts)
        and all(b > a for a, b in itertools.pairwise(starts)),
        "bad shot starts",
    )
    breaks = set(starts)
    window = deque(maxlen=3)
    rows = []
    samples = {}
    count = 0
    for count, picture in enumerate(frames, 1):
        if count in breaks:
            if count != 1:
                rows.append(summary(samples))
            samples = {}
            window.clear()
        window.append(picture)
        if len(window) == 3:
            samples[count - 1] = score(*window)
    require(count >= starts[-1], "missing shot")
    rows.append(summary(samples))
    return {"frames": count, "starts": list(starts), "shots": rows}


def decode(movie, w, h):
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        *delivery._input(movie, "mov"),
        "-map",
        "0:v:0",
        "-an",
        "-filter_threads",
        "2",
        "-pix_fmt",
        "gray",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    ]
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors) as process,
    ):
        try:
            while True:
                data = process.stdout.read(w * h)
                if not data:
                    break
                require(len(data) == w * h, "short read")
                yield np.frombuffer(data, np.uint8).reshape(h, w)
            require(process.wait() == 0 and errors.tell() == 0, "failed to decode")
        finally:
            if process.poll() is None:
                process.kill()


def run(movie, starts):
    signature = sha(movie)
    fields = "stream=avg_frame_rate,width,height,nb_frames"
    probe = json.loads(
        delivery._run(
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-select_streams",
            "v",
            "-show_entries",
            fields,
            *delivery._input(movie, "mov"),
        )
    )
    (video,) = probe["streams"]
    w, h = video["width"], video["height"]
    require(
        (w, h) in ((1920, 804), (1920, 1080)) and video["avg_frame_rate"] == "24/1",
        "expected the production frame size and rate",
    )
    cv2.setNumThreads(1)
    stream = decode(movie, w, h)
    try:
        result = scan(stream, starts)
    finally:
        stream.close()
    require(
        result["frames"] == int(video["nb_frames"]) and sha(movie) == signature, "incomplete input"
    )
    return {"sha256": signature, "raster": [w, h], "columns": COLUMNS, **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--starts", nargs="+", type=int, required=True, help="one-based starts in order"
    )
    args = parser.parse_args()
    result = run(args.movie, args.starts)
    with args.report.open("x") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")
