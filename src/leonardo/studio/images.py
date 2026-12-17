"""Host-side checks on decoded display pixels. No renderer or scene data required.

All frame numbers are one-based. A transition belongs to its second frame.
These heuristics assume an opaque, continuous shot with no intentional cuts.
The PNG validator discards alpha. Display luma is Pillow's 8-bit L divided by
255. The checks cannot verify framing, scene content, physics or aesthetics.
"""

from collections.abc import Iterator
from itertools import accumulate
from math import ceil
from pathlib import Path
from statistics import fmean, median, median_low

from PIL import Image, ImageChops, ImageStat

from leonardo.evaluation import ArtifactError, verify_png


def _frames(folder: Path, count: int, size: tuple[int, int]) -> Iterator[bytes]:
    if type(count) is not int or not 2 <= count <= 240:
        raise ValueError("Expected 2 to 240 frames")
    if (
        not isinstance(size, tuple)
        or len(size) != 2
        or any(type(n) is not int or n < 1 for n in size)
    ):
        raise ValueError("Expected positive integer width and height")
    names = [f"frame_{i:04d}.png" for i in range(1, count + 1)]
    try:
        actual = {p.name for p in folder.iterdir() if p.suffix.lower() == ".png"}
    except OSError as exc:
        raise ArtifactError(f"Cannot read frame folder {folder}") from exc
    expected = set(names)
    if actual != expected:
        raise ArtifactError(
            f"Invalid timeline in {folder}, missing {sorted(expected - actual)}, "
            f"unexpected {sorted(actual - expected)}"
        )
    for name in names:
        path = folder / name
        try:
            if not path.is_file():
                raise ValueError("Expected a file")
            _, pixels = verify_png(path, size)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ArtifactError(f"Invalid frame {path}") from exc
        yield pixels


def _p95(histogram: list[int]) -> float:
    # Same nearest-rank display luma as leonardo.photometry, using the verified pixels.
    rank = ceil(sum(histogram) * 95 / 100)
    return next(i for i, n in enumerate(accumulate(histogram)) if n >= rank) / 255


def _mae(first: Image.Image, second: Image.Image) -> float:
    return fmean(ImageStat.Stat(ImageChops.difference(first, second)).mean) / 255


def observe(folder: Path, count: int, size: tuple[int, int], moving: bool = True) -> dict:
    """Inspect every frame. Invalid files or timelines raise ArtifactError.

    The median p95 is for exposure control. Check extremes on individual frames
    too, so a single bad frame cannot disappear in that median. Clipping uses
    luma codes <= 5 and >= 250, allowing more shadow than highlight. With
    moving=True any exact consecutive RGB repeat counts as a freeze, as does
    negligible change throughout the shot. Change and drift are thumbnail RGB
    MAE against the previous and first frames respectively. Noise can mask a
    stationary scene and a tiny moving subject can fall below the threshold.
    """
    if type(moving) is not bool:
        raise ValueError("Expected a boolean motion flag")
    levels, means, contrasts, blacks, whites = [], [], [], [], []
    changes, spikes, repeats = [], [], []
    previous = older = previous_pixels = first = None
    max_drift = 0.0
    for frame, pixels in enumerate(_frames(folder, count, size), 1):
        rgb = Image.frombytes("RGB", size, pixels)
        hist = rgb.convert("L").histogram()
        levels.append(_p95(hist))
        means.append(ImageStat.Stat(hist).mean[0] / 255)
        blacks.append(sum(hist[:6]) / sum(hist))
        whites.append(sum(hist[250:]) / sum(hist))

        contrasts.append(max(ImageStat.Stat(rgb).stddev) / 255)
        # Reduce sensitivity to pixel noise without losing colour-only changes.
        thumb = rgb.resize((min(192, rgb.width), min(108, rgb.height)), Image.Resampling.BOX)
        if pixels == previous_pixels:
            repeats.append(frame)
        if previous is None:
            first = thumb
        else:
            changes.append(_mae(previous, thumb))
            # Test against the start so gradual motion can accumulate over many frames.
            max_drift = max(max_drift, _mae(first, thumb))
        if older is not None:
            # A flash or one-frame jump has two large steps but similar neighbours.
            spikes.append(max(0.0, min(changes[-2:]) - _mae(older, thumb)))
        older, previous, previous_pixels = previous, thumb, pixels

    thresholds = {
        "min_contrast": 0.01,
        "min_p95": 0.24,
        "max_p95": 0.97,
        "min_mean_luma": 0.07,
        "max_mean_luma": 0.93,
        "max_black_clip": 0.50,
        "max_white_clip": 0.04,
        "min_drift": 0.0002,
        # A single large step must not set its own threshold in a three-frame shot.
        "max_change": min(0.18, max(0.04, 5 * median_low(changes))),
        "max_spike": 0.025,
    }
    peak = max(spikes, default=0.0)
    largest_step = changes.index(max(changes)) + 2
    # Prefer direct evidence at a frame over an adjacent transition. Keep the
    # worst frame per defect too, in case a shot has several independent faults.
    failures = {}
    if min(contrasts) < thresholds["min_contrast"]:
        failures["blank"] = contrasts.index(min(contrasts)) + 1
    if min(levels) < thresholds["min_p95"]:
        failures["dark"] = levels.index(min(levels)) + 1
    elif min(means) < thresholds["min_mean_luma"]:
        failures["dark"] = means.index(min(means)) + 1
    elif max(blacks) > thresholds["max_black_clip"]:
        failures["dark"] = blacks.index(max(blacks)) + 1
    if max(whites) > thresholds["max_white_clip"]:
        failures["bright"] = whites.index(max(whites)) + 1
    elif max(levels) > thresholds["max_p95"]:
        failures["bright"] = levels.index(max(levels)) + 1
    elif max(means) > thresholds["max_mean_luma"]:
        failures["bright"] = means.index(max(means)) + 1
    if peak > thresholds["max_spike"]:
        failures["temporal"] = spikes.index(peak) + 2
    elif max(changes) > thresholds["max_change"]:
        failures["temporal"] = largest_step
    if moving and repeats:
        failures["frozen"] = repeats[0]
    elif moving and max_drift < thresholds["min_drift"]:
        failures["frozen"] = changes.index(min(changes)) + 2
    return {
        "passed": not failures,
        "defects": list(failures),
        "frames": count,
        "worst_frame": next(iter(failures.values()), largest_step),
        "defect_frames": failures,
        "p95": median(levels),
        "min_p95": min(levels),
        "max_p95": max(levels),
        "mean_luma": fmean(means),
        "min_mean_luma": min(means),
        "max_mean_luma": max(means),
        "min_contrast": min(contrasts),
        "max_black_clip": max(blacks),
        "max_white_clip": max(whites),
        "moving": moving,
        "repeated_frames": repeats,
        "max_drift": max_drift,
        "median_change": median(changes),
        "max_change": max(changes),
        "max_spike": peak,
        "thresholds": thresholds,
        "visual_review_required": True,
    }


_BLOCK = 16
_SQUARE = [v * v for v in range(256)]


def _block_means(image: Image.Image) -> memoryview:
    # Pillow mode F stores native 32-bit floats. Keep fractional moments.
    return memoryview(image.reduce(_BLOCK).tobytes()).cast("f")


def _ssim(a: Image.Image, b: Image.Image, difference: Image.Image):
    """Mean luma SSIM over disjoint blocks, with population moments."""
    moments = zip(
        _block_means(a.convert("F")),
        _block_means(b.convert("F")),
        _block_means(a.point(_SQUARE, "F")),
        _block_means(b.point(_SQUARE, "F")),
        _block_means(difference.point(_SQUARE, "F")),
        strict=True,
    )
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    scores = []
    for x, y, xx, yy, dd in moments:
        variance = xx - x * x + yy - y * y
        # Var(X-Y) = Var(X) + Var(Y) - 2 Cov(X,Y).
        covariance2 = variance - dd + (x - y) ** 2
        luminance = (2 * x * y + c1) / (x * x + y * y + c1)
        scores.append(luminance * (covariance2 + c2) / (variance + c2))
    lowest = min(scores)
    k = scores.index(lowest)
    y, x = divmod(k, ceil(a.width / _BLOCK))
    return fmean(scores), lowest, [x * _BLOCK, y * _BLOCK]


def _peak_tile(error: Image.Image) -> tuple[float, list[int]]:
    """Peak absolute error averaged per channel in a tile, rounded to one code."""
    blocks = error.reduce(_BLOCK)
    data = blocks.tobytes()
    peak = max(data)
    row, col = divmod(data.index(peak) // 3, blocks.width)
    x, y = col * _BLOCK, row * _BLOCK
    return peak / 255, [x, y, min(x + _BLOCK, error.width), min(y + _BLOCK, error.height)]


# Apply each limit to the worst frame or transition. A long run of good
# frames should never excuse a single conspicuous local regression.
_LIMITS = {
    "max_luma_mae": 0.025,
    "max_rgb_mae": 0.035,
    "min_ssim": 0.92,
    "max_temporal_mae": 0.020,
    "max_tile_mae": 0.15,
}


def compare(reference: Path, candidate: Path, count: int, size: tuple[int, int]) -> dict:
    """Check technical agreement for matched frames, separately from observe().

    Both paths must use the same camera, timing and display transform. Even
    perfect agreement can reproduce a bad reference. Visual review is required.
    SSIM and tile MAE use disjoint 16x16 blocks including partial edge blocks.
    min_ssim is the lowest frame mean. min_block_ssim measures the lowest
    individual block across all frames. protocol_passed requires both.
    Tile coordinates are top-left pixel bounds with exclusive right and bottom.
    Temporal MAE is the absolute error of signed luma changes (range 0 to 2).
    """
    levels, reference_levels = [], []
    luma, rgb, structure, temporal = [], [], [], []
    block_floor = float("inf")
    peak_tile = -1.0
    previous = None
    pairs = zip(_frames(reference, count, size), _frames(candidate, count, size), strict=True)
    for frame, (ref, test) in enumerate(pairs, 1):
        first, second = Image.frombytes("RGB", size, ref), Image.frombytes("RGB", size, test)
        error = ImageChops.difference(first, second)
        rgb.append(fmean(ImageStat.Stat(error).mean) / 255)
        tile, bounds = _peak_tile(error)
        if tile > peak_tile:
            peak_tile, worst_tile, tile_frame = tile, bounds, frame

        a, b = first.convert("L"), second.convert("L")
        reference_levels.append(_p95(a.histogram()))
        levels.append(_p95(b.histogram()))
        diff = ImageChops.difference(a, b)
        luma.append(ImageStat.Stat(diff).mean[0] / 255)
        average, minimum, corner = _ssim(a, b, diff)
        structure.append(average)
        if minimum < block_floor:
            block_floor, block_frame, block_corner = minimum, frame, corner

        # Compare signed temporal differences, including reversals. Separate
        # positive and negative parts of (candidate - reference) to avoid
        # clipping to eight bits when the residual crosses zero.
        residual = ImageChops.subtract(b, a), ImageChops.subtract(a, b)
        if previous is not None:
            temporal.append(_mae(residual[0], previous[0]) + _mae(residual[1], previous[1]))
        previous = residual

    metrics = {
        "max_luma_mae": max(luma),
        "max_rgb_mae": max(rgb),
        "min_ssim": min(structure),
        "max_temporal_mae": max(temporal),
        "max_tile_mae": peak_tile,
    }
    worst_frames = {
        "max_luma_mae": luma.index(max(luma)) + 1,
        "max_rgb_mae": rgb.index(max(rgb)) + 1,
        "min_ssim": structure.index(min(structure)) + 1,
        "max_temporal_mae": temporal.index(max(temporal)) + 2,
        "max_tile_mae": tile_frame,
    }
    ratios = {
        name: (1 - value) / (1 - _LIMITS[name]) if name == "min_ssim" else value / _LIMITS[name]
        for name, value in metrics.items()
    }
    defects = [name for name, ratio in ratios.items() if ratio > 1]
    # A bad frame also affects the transition out of it. Prefer the location
    # of a failed spatial check when we have one, ranked by fraction of budget.
    spatial = [name for name in defects if name != "max_temporal_mae"]
    worst = max(spatial or ratios, key=ratios.get)
    return {
        "passed": not defects,
        "defects": defects,
        "frames": count,
        "p95": median(levels),
        "reference_p95": median(reference_levels),
        "mean_luma_mae": fmean(luma),
        "mean_rgb_mae": fmean(rgb),
        "mean_ssim": fmean(structure),
        "min_block_ssim": block_floor,
        "min_block_frame": block_frame,
        "min_block_xy": block_corner,
        "protocol_passed": not defects and block_floor >= _LIMITS["min_ssim"],
        "mean_temporal_mae": fmean(temporal),
        **metrics,
        "worst_frame": worst_frames[worst],
        "worst_frames": worst_frames,
        "worst_tile_xyxy": worst_tile,
        "thresholds": dict(_LIMITS),
        "visual_review_required": True,
    }
