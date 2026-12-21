"""Independent ground-only check of a 96-frame paper scene and packed RGB24 render.

Assumes a validated paper scene, opaque parallel rectangles, ground z=0, a
downward facing uniform emitter, and pixel-centre sampling. No renderer imports.
Exit 0 for pass, 1 for fail or inconclusive, 2 for input/output errors.
"""

import argparse
import hashlib
import json
import math
import random
from collections import Counter
from itertools import pairwise
from pathlib import Path
from time import perf_counter

FRAMES = 96
TOLERANCE = 3  # +/-2 texture and one byte for rounding
MOVING_DIFFERENCE = 8  # More than twice the permitted per-pixel error
MIN_MOVING_SAMPLES = 24
MIN_MOVING_FRAMES = 6
GROUP_PERCENT = 99
FRAME_PERCENT = 95
KINDS = ("hard", "soft", "lit")
# Nodes and weights for five-point Gauss-Legendre integration on [-1, 1].
GAUSS = (
    (-0.906179845938664, 0.236926885056189),
    (-0.538469310105683, 0.478628670499366),
    (0.0, 0.568888888888889),
    (0.538469310105683, 0.478628670499366),
    (0.906179845938664, 0.236926885056189),
)


def pose(scene, frame):
    t = (frame - 1) / (FRAMES - 1)
    s = t * t * (3 - 2 * t)

    def interpolate(pair):
        a, b = pair
        return tuple((1 - s) * x + s * y for x, y in zip(a, b, strict=True))

    camera = interpolate(scene["camera"])
    light = interpolate(scene["light"])
    plates = [interpolate(layer["motion"]) for layer in scene["layers"]]
    return camera, light, plates


def decode(byte):
    c = byte / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def encode(c):
    c = min(1.0, max(0.0, c))
    return round(255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055))


def shade(albedo, energy, irradiance):
    scale = min(2.0, 0.34 + energy * irradiance / math.pi)
    return tuple(encode(c * scale) for c in albedo)


def ground_hit(i, j, width, height, camera, plates):
    """Intersect the camera ray with each plate, expanding its bounds by two pixels."""
    if not (2 <= i < width - 2 and 2 <= j < height - 2):
        return None
    cx, cy, cz = camera
    dx = (i + 0.5 - width / 2) * 0.8 / width
    dy = (j + 0.5 - height / 2) * 0.8 / width
    for x, y, z, w, h in plates:
        d = cz - z
        margin = 2 * d * 0.8 / width
        if abs(cx + dx * d - x) <= w / 2 + margin and abs(cy + dy * d - y) <= h / 2 + margin:
            return None
    return cx + dx * cz, cy + dy * cz


def probes(width, height, camera, light, plates, rng):
    """Stratified image grid first, then extra samples near projected shadows."""
    seen = set()
    for row in range(9):
        for col in range(16):
            i = rng.randrange(col * width // 16, (col + 1) * width // 16)
            j = rng.randrange(row * height // 9, (row + 1) * height // 9)
            seen.add((i, j))
            yield i, j, True

    cx, cy, cz = camera
    lx, ly, lz, lw, lh, _ = light
    pixels = width / (0.8 * cz)
    for x, y, z, w, h in plates:
        # Continue rays from the emitter centre through the plate to z=0.
        k = z / (lz - z)
        gx, gy = x + k * (x - lx), y + k * (y - ly)
        offsets = [(0, 0)]
        for sign in (-1, 1):
            for size, span, horizontal in ((w, lw, True), (h, lh, False)):
                edge = (1 + k) * size / 2
                core = max(0, edge - k * span / 2)
                for radius in (core * 0.8, edge):
                    delta = sign * radius
                    offsets.append((delta, 0) if horizontal else (0, delta))
        for ox, oy in offsets:
            i = math.floor(width / 2 + (gx + ox - cx) * pixels)
            j = math.floor(height / 2 + (gy + oy - cy) * pixels)
            if (i, j) not in seen:
                seen.add((i, j))
                yield i, j, False


def axis(lo, hi):
    # Tile in units of emitter height to resolve the smooth cosine kernel.
    n = max(1, math.ceil(hi - lo))
    half = (hi - lo) / (2 * n)
    return [
        ((lo + (2 * i + 1 + node) * half) ** 2, weight * half)
        for i in range(n)
        for node, weight in GAUSS
    ]


def integrate(left, right, top, bottom):
    """Integral of z²/r⁴ dA over an unoccluded rectangle, coordinates divided by z."""
    xs, ys = axis(left, right), axis(top, bottom)
    return sum(wx * wy / (1 + x2 + y2) ** 2 for x2, wx in xs for y2, wy in ys)


def direct(point, light, plates):
    """Return visible irradiance, class and full emitter bounds in ray slopes."""
    px, py = point
    x, y, z, w, h, _ = light
    left, right = (x - px - w / 2) / z, (x - px + w / 2) / z
    top, bottom = (y - py - h / 2) / z, (y - py + h / 2) / z
    bounds = left, right, top, bottom
    blocks = []
    cuts = {left, right}
    for x, y, z, w, h in plates:
        # A shadow ray with slope (u,v) hits (px+uz, py+vz) on this plate.
        a, b = max(left, (x - px - w / 2) / z), min(right, (x - px + w / 2) / z)
        c, d = max(top, (y - py - h / 2) / z), min(bottom, (y - py + h / 2) / z)
        if a < b and c < d:
            blocks.append((a, b, c, d))
            cuts.update((a, b))
    if not blocks:
        return integrate(*bounds), "lit", bounds

    # Split at every blocker edge. Within a strip the union of blocked y
    # intervals is constant, so quadrature never straddles a discontinuity.
    value = 0.0
    for lo, hi in pairwise(sorted(cuts)):
        cursor = top
        for c, d in sorted((c, d) for a, b, c, d in blocks if a < hi and b > lo):
            if cursor < c:
                value += integrate(lo, hi, cursor, c)
            cursor = max(cursor, d)
        if cursor < bottom:
            value += integrate(lo, hi, cursor, bottom)
    return value, "soft" if value else "hard", bounds


def frozen_direct(point, initial, live, kind, bounds):
    """Replay frame 1's ground-space visibility fraction under the current clear light."""
    _, light, plates = initial
    first, state, first_bounds = direct(point, light, plates)
    if state == "hard":
        return 0.0
    clear = live if kind == "lit" else integrate(*bounds)
    if state == "lit":
        return clear
    return clear * first / integrate(*first_bounds)


def error(a, b):
    return max(abs(x - y) for x, y in zip(a, b, strict=True))


class Scores:
    def __init__(self):
        self.errors = Counter()
        self.frames = set()

    def add(self, frame, difference):
        self.errors[difference] += 1
        self.frames.add(frame)

    def summary(self):
        n = self.errors.total()
        bad = sum(count for diff, count in self.errors.items() if diff > TOLERANCE)
        return {
            "samples": n,
            "frames": len(self.frames),
            "outside_tolerance": bad,
            "mean_max_rgb_error": sum(k * v for k, v in self.errors.items()) / n if n else None,
            "max_rgb_error": max(self.errors, default=None),
        }


def evaluate(scene, raw, width, height):
    albedo = tuple(map(decode, bytes.fromhex(scene["ground"][1:])))
    initial = pose(scene, 1)
    rng = random.Random(46)
    grid = Counter(dict.fromkeys(KINDS, 0))
    scores = {kind: Scores() for kind in (*KINDS, "moving")}
    control = Scores()
    bad_frames, empty_frames = [], []
    for frame in range(1, FRAMES + 1):
        data = raw.read(width * height * 3)
        if len(data) != width * height * 3:
            raise ValueError("incomplete RGB24 frame")
        camera, light, plates = pose(scene, frame)
        count = bad = 0
        for i, j, uniform in probes(width, height, camera, light, plates, rng):
            point = ground_hit(i, j, width, height, camera, plates)
            if point is None:
                continue
            value, kind, bounds = direct(point, light, plates)
            expected = shade(albedo, light[-1], value)
            offset = 3 * (j * width + i)
            diff = error(data[offset : offset + 3], expected)
            count += 1
            bad += diff > TOLERANCE
            scores[kind].add(frame, diff)
            if uniform:
                grid[kind] += 1
            frozen = frozen_direct(point, initial, value, kind, bounds)
            separation = error(shade(albedo, light[-1], frozen), expected)
            control.add(frame, separation)
            if separation >= MOVING_DIFFERENCE:
                scores["moving"].add(frame, diff)
        if not count:
            empty_frames.append(frame)
        elif (count - bad) * 100 < FRAME_PERCENT * count:
            bad_frames.append(frame)
    if raw.read(1):
        raise ValueError("extra RGB24 data")

    groups = {kind: score.summary() for kind, score in scores.items()}
    failed = [
        k
        for k, g in groups.items()
        if g["outside_tolerance"] * 100 > (100 - GROUP_PERCENT) * g["samples"]
    ]
    moving = groups["moving"]
    insufficient = []
    if empty_frames:
        insufficient.append("missing ground samples")
    if not groups["lit"]["samples"] or not (groups["hard"]["samples"] + groups["soft"]["samples"]):
        insufficient.append("need both illuminated and shadowed ground")
    # Every control pixel in the moving group is outside tolerance by construction.
    sensitive = moving["samples"] >= MIN_MOVING_SAMPLES and moving["frames"] >= MIN_MOVING_FRAMES
    if not sensitive:
        insufficient.append("insufficient separation from frozen shadows")
    status = "inconclusive" if insufficient else "pass"
    if failed or bad_frames:
        status = "fail"
    return {
        "status": status,
        "width": width,
        "height": height,
        "frames": FRAMES,
        "grid_counts": dict(grid),
        "groups": groups,
        "frozen_control": {
            "model": "frame 1 visibility at current ground point, current unblocked lighting",
            "detected": sensitive,
            **control.summary(),
        },
        "failed_groups": failed,
        "failed_frames": bad_frames,
        "empty_frames": empty_frames,
        "insufficient": insufficient,
        "criteria": {
            "max_rgb_error_bytes": TOLERANCE,
            "min_group_inlier_fraction": GROUP_PERCENT / 100,
            "min_frame_inlier_fraction": FRAME_PERCENT / 100,
            "moving_min_frozen_difference_bytes": MOVING_DIFFERENCE,
            "min_moving_samples": MIN_MOVING_SAMPLES,
            "min_moving_frames": MIN_MOVING_FRAMES,
        },
    }


def inspect(scene_path: Path, raw_path: Path, width: int, height: int):
    if width <= 0 or height <= 0 or width * 9 != height * 16:
        raise ValueError("expected positive 16:9 dimensions")
    if raw_path.stat().st_size != FRAMES * width * height * 3:
        raise ValueError("expected exactly 96 packed RGB24 frames")
    start = perf_counter()
    source = scene_path.read_bytes()
    scene = json.loads(source)
    # The scene loader owns schema validation. Bound the quadrature work even
    # when the CLI is handed a malformed emitter instead of a validated scene.
    for frame in (1, FRAMES):
        camera, light, plates = pose(scene, frame)
        _, _, z, w, h, energy = light
        if not (0 < w <= 4 * z and 0 < h <= 4 * z and energy >= 0):
            raise ValueError("invalid light size or energy")
        if not all(0 < plate[2] < min(camera[2], z) for plate in plates):
            raise ValueError("plate outside ground-camera or ground-light interval")
    with raw_path.open("rb") as raw:
        signature = hashlib.file_digest(raw, "sha256").hexdigest()
        raw.seek(0)
        result = evaluate(scene, raw, width, height)
    return {
        **result,
        "scene_sha256": hashlib.sha256(source).hexdigest(),
        "raw_sha256": signature,
        "witness_wall_s": perf_counter() - start,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("rawfile", type=Path)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.out.exists():
            parser.error("--out must be a fresh path")
        result = inspect(args.scene, args.rawfile, args.width, args.height)
        report = json.dumps(result, indent=2, allow_nan=False)
        with args.out.open("x", encoding="utf-8") as out:
            out.write(report + "\n")
    except (OSError, ValueError, LookupError, TypeError, ArithmeticError) as exc:
        parser.error(str(exc))
    return int(result["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
