"""Public seven-frame input for the motion comparison.

Camera keys are absolute pixels. Aligned offsets locate frame 1's background
in each image, so a point at (u, v) appears at (u + dx, v + dy). Both use
positive right/down. Registration assumes a textured, translating background
visible around a central subject, with at least half the width and height in
common. Repeated patterns, parallax and moving borders can give ambiguous fits.
"""

import json
import time
from functools import partial
from heapq import nsmallest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from leonardo import continuity

WIDTH, HEIGHT = 384, 216
COUNT = 7
LABEL = 24


def _track(folder):
    frames = json.loads((folder / "track.json").read_text(encoding="utf-8"))
    if not isinstance(frames, list) or len(frames) != COUNT:
        raise ValueError("Expected seven track rows")
    for number, row in enumerate(frames, 1):
        if not isinstance(row, dict) or row.keys() != {"frame", "bbox", "camera"}:
            raise ValueError(f"Invalid track row {number}")
        box, camera = row["bbox"], row["camera"]
        if (
            type(row["frame"]) is not int
            or row["frame"] != number
            or not isinstance(box, list)
            or len(box) != 4
            or not all(type(v) in (int, float) for v in box)
            or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)
            or not isinstance(camera, list)
            or len(camera) != 2
            or not all(type(v) is int for v in camera)
        ):
            raise ValueError(f"Invalid track values at frame {number}")
    return frames


def _baseline(folder, frames, images, scratch):
    """Try the largest peak on each of up to six passes. Translation stands in for
    a rerender, so newly exposed image borders cannot be reconstructed.
    """
    rows = [row.copy() for row in frames]
    suspected, confirmed, repairs = set(), set(), {}
    source = folder
    for _ in range(6):
        peaks = continuity.inspect_motion(source, rows)
        suspected.update(p["frame"] for p in peaks)
        confirmed.update(p["frame"] for p in peaks if p["confirmed"])
        if not peaks:
            break
        # As in improve.evaluate_frames, the largest projection drives the proposal.
        peak = max(peaks, key=lambda p: abs(p["projected_shift"]))
        number = peak["frame"]
        if not peak["confirmed"] or not 1 < number < COUNT:
            break
        i = number - 1
        x, y = rows[i]["camera"]
        predicted = (rows[i - 1]["camera"][0] + rows[i + 1]["camera"][0]) / 2
        # Blender shift_x has the opposite sign to public image displacement.
        # Use repair.propose's unrounded movement for both gates.
        movement = (x - predicted) / WIDTH
        if abs(movement - peak["projected_shift"]) > 0.02 or abs(movement) > 0.25:
            break
        target = round(predicted)
        repairs[str(number)] = [target, y]
        rows[i]["camera"] = [target, y]
        left, top, right, bottom = rows[i]["bbox"]
        dx = (target - x) / WIDTH
        rows[i]["bbox"] = [left + dx, top, right + dx, bottom]

        # Reinspect consistent pixels and projections without editing public inputs.
        if source == folder:
            source = scratch
            for n, image in enumerate(images, 1):
                if n != number:
                    image.save(source / f"frame_{n:04d}.png", compress_level=0)
        shifted = Image.new("RGBA", (WIDTH, HEIGHT))
        shifted.paste(images[i], (target - frames[i]["camera"][0], 0))
        shifted.save(source / f"frame_{number:04d}.png", compress_level=0)
    return {"frames": sorted(confirmed), "repair": repairs}, sorted(suspected)


def _error(first, other, rim, offset):
    """Mean absolute luminance error clipped at 24 to limit foreground influence."""
    w, h = first.size
    x, y = offset
    src = (max(0, -x), max(0, -y), w - max(0, x), h - max(0, y))
    dst = (max(0, x), max(0, y), w - max(0, -x), h - max(0, -y))
    mask = ImageChops.darker(rim.crop(src), rim.crop(dst))
    hist = ImageChops.difference(first.crop(src), other.crop(dst)).histogram(mask)
    error = 24 - sum((24 - d) * n for d, n in enumerate(hist[:24])) / sum(hist)
    return error, x * x + y * y, x, y


def _rim(w, h):
    rim = Image.new("L", (w, h), 255)
    rim.paste(0, (w // 5, h // 10, w - w // 5, h - h // 10))
    return rim


def _register(first, other):
    """Match signed background detail at quarter size, then refine at full size."""
    if first.tobytes() == other.tobytes():
        return [0, 0]
    w, h = WIDTH // 4, HEIGHT // 4

    def pack(bits):
        # Pad each row so a horizontal bit shift cannot wrap into a neighboring row.
        padded = Image.new("1", (2 * w, h))
        padded.paste(bits)
        return int.from_bytes(padded.tobytes(), "big")

    mask = pack(_rim(w, h).convert("1"))

    def detail(image):
        residual = ImageChops.subtract(image, image.filter(ImageFilter.BoxBlur(5)), 1, 128)
        small = residual.resize((w, h), Image.Resampling.BILINEAR)
        light = pack(small.point(lambda v: 255 if v >= 130 else 0, "1"))
        dark = pack(small.point(lambda v: 255 if v <= 126 else 0, "1"))
        return light & mask, dark & mask

    light, dark = detail(first)
    target_light, target_dark = detail(other)

    def score(offset):
        x, y = offset
        shift = 2 * w * y + x
        a, b, valid = (v >> shift if shift >= 0 else v << -shift for v in (light, dark, mask))
        same = (a & target_light).bit_count() + (b & target_dark).bit_count()
        opposite = (a & target_dark).bit_count() + (b & target_light).bit_count()
        support = ((a | b) & mask).bit_count() + ((target_light | target_dark) & valid).bit_count()
        # Discount tiny overlaps with only a few coincident features.
        return (opposite - same) / (support + 24), x * x + y * y

    offsets = product(range(-w // 2, w // 2 + 1), range(-h // 2, h // 2 + 1))
    candidates = {(0, 0)}
    for x, y in nsmallest(4, offsets, key=score):
        for u, v in product(range(-2, 3), repeat=2):
            dx, dy = 4 * x + u, 4 * y + v
            if abs(dx) <= WIDTH // 2 and abs(dy) <= HEIGHT // 2:
                candidates.add((dx, dy))
    return list(min(candidates, key=partial(_error, first, other, _rim(WIDTH, HEIGHT))))


def observe(folder: Path, sheet: Path, timing=None) -> dict:
    """Read track.json and seven named PNGs. Write only numbered frames to the sheet.

    suspected is the sorted union of 1-based projection peaks across all passes.
    Only pixel-confirmed peaks enter baseline.frames. Of those, baseline.repair
    reports absolute [x, y] replacements supported by the legacy camera check.
    Horizontal midpoints round to the nearest pixel (ties to even). Y is unchanged.
    """
    frames = _track(folder)
    images = []
    for n in range(1, COUNT + 1):
        with Image.open(folder / f"frame_{n:04d}.png", formats=["PNG"]) as image:
            if image.size != (WIDTH, HEIGHT):
                raise ValueError(f"Expected a {WIDTH}x{HEIGHT} image at frame {n}")
            images.append(image.convert("RGBA"))

    sheet.parent.mkdir(parents=True, exist_ok=True)
    begin = time.monotonic()
    with TemporaryDirectory(dir=sheet.parent) as scratch:
        baseline, suspected = _baseline(folder, frames, images, Path(scratch))
    registered = time.monotonic()
    gray = [im.convert("L") for im in images]
    aligned = [[0, 0]] + [_register(gray[0], im) for im in gray[1:]]

    if timing is not None:
        timing["legacy_s"] += registered - begin
        timing["registration_s"] += time.monotonic() - registered
    pitch = HEIGHT + LABEL
    grid = Image.new("RGBA", (2 * WIDTH, 4 * pitch), "white")
    draw = ImageDraw.Draw(grid)
    font = ImageFont.load_default(size=16)
    for i, image in enumerate(images):
        x, y = i % 2 * WIDTH, i // 2 * pitch
        draw.text((x + WIDTH // 2, y + LABEL // 2), str(i + 1), "black", font=font, anchor="mm")
        grid.paste(image, (x, y + LABEL))
    grid.save(sheet, format="PNG")
    return {
        "baseline": baseline,
        "suspected": suspected,
        "camera": [r["camera"] for r in frames],
        "aligned": aligned,
    }
