"""Causal refresh proposals on the take_metrics grid. Only candidate images enter plan()."""

from dataclasses import dataclass
from math import ceil

from PIL import Image, ImageFilter

from . import rescue_metric, take_metrics
from .lathe_schema import require

BLOCK = take_metrics._BLOCK
FLOOR = take_metrics._LIMITS["min_ssim"]
# Fixed before scoring either layout. Half-open pixel coordinates, top left origin.
CROP = (384, 272)
PADDING = 32
MAX_CROPS = 4


@dataclass(frozen=True)
class Plan:
    masks: dict[str, bytes]
    decision: str
    crops: list[dict]
    alerts: bytes
    spatial: int
    temporal: int | None


def grid(size):
    return tuple(ceil(n / BLOCK) for n in size)


def area(size, mask):
    """Include clipped cells, in particular the last eight scanlines of 1080p."""
    cols, rows = grid(size)
    require(len(mask) == cols * rows, "Wrong mask size")
    pixels = mask.count(255) * BLOCK**2
    right, bottom = cols * BLOCK - size[0], rows * BLOCK - size[1]
    pixels -= right * BLOCK * mask[cols - 1 :: cols].count(255)
    pixels -= bottom * BLOCK * mask[-cols:].count(255)
    return pixels + (right * bottom if mask[-1] else 0)


def rectangle_plan(size, risk):
    """Rank disjoint grid windows by summed excess risk. Charge every padded submission."""
    width, height = size
    cols, _ = grid(size)
    scores = {}
    for i, value in enumerate(risk):
        if value <= 0:
            continue
        row, col = divmod(i, cols)
        x = col * BLOCK // CROP[0] * CROP[0]
        y = row * BLOCK // CROP[1] * CROP[1]
        scores[x, y] = scores.get((x, y), 0.0) + value
    mask = bytearray(len(risk))
    crops = []
    for x, y in sorted(scores, key=scores.get, reverse=True)[:MAX_CROPS]:
        u, v = min(x + CROP[0], width), min(y + CROP[1], height)
        submit = [
            max(0, x - PADDING),
            max(0, y - PADDING),
            min(width, u + PADDING),
            min(height, v + PADDING),
        ]
        crops.append({"copy": [x, y, u, v], "submit": submit})
        for j in range(y // BLOCK, ceil(v / BLOCK)):
            start = j * cols + x // BLOCK
            count = ceil((u - x) / BLOCK)
            mask[start : start + count] = bytes([255]) * count
    return bytes(mask), crops


def plan(candidate, previous=None):
    """Stress local structure with a blur and an unwarped one-frame lag.

    Disagreement measures sensitivity, not a probability of error. An unseen
    systematic bias can evade both probes. Never consult a replacement frame.
    """
    require(candidate.mode == "RGB", "Expected RGB candidate")
    luma = candidate.convert("L")
    spatial = rescue_metric.scores(luma, luma.filter(ImageFilter.BoxBlur(2)))
    temporal = None
    if previous is not None:
        require(previous.mode == "RGB", "Expected RGB history")
        temporal = rescue_metric.scores(luma, previous)
    # Lower similarity on either probe raises priority. Break ties in raster order.
    worst = spatial if temporal is None else list(map(min, spatial, temporal))
    risk = [max(0.0, FLOOR - score) for score in worst]
    order = sorted((i for i, value in enumerate(risk) if value), key=risk.__getitem__, reverse=True)
    n = len(risk)
    masks = {}
    for name, cap in (("focus", n // 8), ("expand", n // 2)):
        selected = bytearray(n)
        for i in order[: max(1, cap)]:
            selected[i] = 255
        masks[name] = bytes(selected)
    masks["rectangles"], crops = rectangle_plan(candidate.size, risk)
    alerts = bytes(255 if r else 0 for r in risk)
    if temporal is None:
        decision = "cold"
    elif masks["focus"] == alerts:
        decision = "focus"
    elif masks["expand"] == alerts:
        decision = "expand"
    else:
        decision = "overflow"
    masks["guarded"] = masks.get(decision, bytes([255]) * n)
    return Plan(
        masks,
        decision,
        crops,
        alerts,
        sum(s < FLOOR for s in spatial),
        None if temporal is None else sum(s < FLOOR for s in temporal),
    )


def composite(candidate, fresh, mask):
    require(candidate.size == fresh.size and candidate.mode == fresh.mode == "RGB", "Bad donor")
    cols, rows = grid(candidate.size)
    require(len(mask) == cols * rows and set(mask) <= {0, 255}, "Invalid binary mask")
    if 0 not in mask:
        return fresh
    if 255 not in mask:
        return candidate
    # Upscale to a padded grid before clipping. Direct resize shifts block boundaries.
    cells = Image.frombytes("L", (cols, rows), mask)
    full = cells.resize((cols * BLOCK, rows * BLOCK), Image.Resampling.NEAREST)
    return Image.composite(fresh, candidate, full.crop((0, 0, *candidate.size)))
