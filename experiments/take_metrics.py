"""Compare two complete 96-frame RGB PNG takes against the study limits."""

import argparse
import json
import sys
from itertools import accumulate
from math import ceil
from operator import itemgetter
from pathlib import Path
from statistics import fmean, median
from struct import error as StructError
from time import perf_counter, process_time

from PIL import Image, ImageChops, ImageFile

_SIZE = (640, 360)
_SIZES = {f"{w}x{h}": (w, h) for w, h in (_SIZE, (1280, 720), (1920, 1080))}
_COUNT = 96
_NAMES = tuple(f"frame_{i:04d}.png" for i in range(1, _COUNT + 1))
_BLOCK = 16
_SQUARES = [i * i for i in range(256)]
_IEND = bytes.fromhex("0000000049454e44ae426082")
_LIMITS = {
    "max_luma_mae": 0.025,
    "max_rgb_mae": 0.035,
    "max_tile_mae": 0.15,
    "max_temporal_mae": 0.020,
    "min_ssim": 0.92,  # Same floor for frame means and each individual block.
}


class InvalidTake(ValueError):
    """The inputs cannot be scored as a complete pair."""


def _timeline(folder):
    try:
        actual = {p.name for p in folder.iterdir() if p.suffix.lower() == ".png"}
    except OSError as exc:
        raise InvalidTake(f"Cannot list {folder}: {exc}") from exc
    missing = sorted(set(_NAMES) - actual)
    extra = sorted(actual.difference(_NAMES))
    if missing or extra:
        raise InvalidTake(f"Invalid timeline in {folder}: missing {missing}, unexpected {extra}")


def _read(path, size):
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("expected a regular frame file")
        with path.open("rb") as stream:
            # Pillow can silently downsample 16-bit RGB. Check the IHDR fields too.
            header = stream.read(26)
            if header[12:16] != b"IHDR" or header[24:26] != b"\x08\x02":
                raise ValueError("expected an 8-bit RGB PNG")
            # verify checks chunk CRCs. Decode separately on the same open file.
            with Image.open(stream, formats=["PNG"]) as png:
                if png.size != size:
                    raise ValueError(f"expected {size}, got {png.size}")
                if png.mode != "RGB" or "transparency" in png.info or png.is_animated:
                    raise ValueError("expected a single opaque RGB frame")
                png.verify()
            # Pillow stops at the first IEND header. Require its exact bytes,
            # including CRC, at EOF even if another end chunk was appended.
            end = stream.tell()
            stream.seek(-12, 2)
            if stream.read() != _IEND or end not in (stream.tell() - 4, stream.tell()):
                raise ValueError("invalid PNG end chunk")
            with Image.open(stream, formats=["PNG"]) as png:
                png.load()
                return png.copy()
    except (OSError, ValueError, SyntaxError, StructError, Image.DecompressionBombError) as exc:
        raise InvalidTake(f"Invalid frame {path}: {exc}") from exc


def _sum_codes(image):
    # RGB histograms concatenate three sets of 256 bins.
    return sum((index % 256) * count for index, count in enumerate(image.histogram()))


def _p95(luma):
    histogram = luma.histogram()
    rank = ceil(sum(histogram) * 95 / 100)
    return next(i for i, total in enumerate(accumulate(histogram)) if total >= rank) / 255


def _box(index, size):
    width, height = size
    row, column = divmod(index, ceil(width / _BLOCK))
    x, y = column * _BLOCK, row * _BLOCK
    return [x, y, min(x + _BLOCK, width), min(y + _BLOCK, height)]


def _means(image):
    # Each 16x16 or 16x8 sum of squared codes fits exactly in float32.
    # The divisor is a power of two. Promote to Python floats for the ratios.
    return memoryview(image.reduce(_BLOCK).tobytes()).cast("f")


def _structure(a, b, absolute):
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    moments = zip(
        _means(a.convert("F")),
        _means(b.convert("F")),
        _means(a.point(_SQUARES, "F")),
        _means(b.point(_SQUARES, "F")),
        _means(absolute.point(_SQUARES, "F")),
        strict=True,
    )
    scores = []
    for x, y, xx, yy, dd in moments:
        # 2 cov(A,B) = var(A) + var(B) - var(A-B), with population moments.
        variance = (xx - x * x) + (yy - y * y)
        residual_variance = dd - (x - y) ** 2
        luminance = (2 * x * y + c1) / (x * x + y * y + c1)
        scores.append(luminance * ((variance - residual_variance + c2) / (variance + c2)))
    floor = min(scores)
    return fmean(scores), floor, _box(scores.index(floor), a.size)


def _measure(frame, reference, candidate, previous):
    pixels = reference.width * reference.height
    error = ImageChops.difference(reference, candidate)
    # The study rounds mean absolute error per tile and channel.
    tiles = error.reduce(_BLOCK).tobytes()
    peak = max(tiles)
    tile, channel = divmod(tiles.index(peak), 3)

    a, b = reference.convert("L"), candidate.convert("L")
    absolute = ImageChops.difference(a, b)
    mean, floor, box = _structure(a, b, absolute)
    # Store the positive and negative halves of the signed residual. Their
    # absolute changes add to |(B-A)[t] - (B-A)[t-1]| even across zero.
    residual = (ImageChops.subtract(b, a), ImageChops.subtract(a, b))
    temporal = None
    if previous is not None:
        delta = sum(_sum_codes(ImageChops.difference(u, v)) for u, v in zip(residual, previous))
        temporal = delta / (pixels * 255)
    return {
        "frame": frame,
        "luma_mae": _sum_codes(absolute) / (pixels * 255),
        "rgb_mae": _sum_codes(error) / (pixels * 3 * 255),
        "max_tile_mae": peak / 255,
        "worst_tile_xyxy": _box(tile, reference.size),
        "worst_tile_channel": "RGB"[channel],
        "ssim": mean,
        "min_block_ssim": floor,
        "min_block_xyxy": box,
        "temporal_mae": temporal,
        "reference_p95": _p95(a),
        "p95": _p95(b),
    }, residual


def _summary(rows, size):
    worst, metrics, ratios = {}, {}, {}
    for key, field, extreme in (
        ("max_luma_mae", "luma_mae", max),
        ("max_rgb_mae", "rgb_mae", max),
        ("max_tile_mae", "max_tile_mae", max),
        ("max_temporal_mae", "temporal_mae", max),
        ("min_ssim", "ssim", min),
        ("min_block_ssim", "min_block_ssim", min),
    ):
        eligible = rows[1:] if field == "temporal_mae" else rows
        worst[key] = extreme(eligible, key=itemgetter(field))
        value = metrics[key] = worst[key][field]
        if extreme is min:
            ratios[key] = (1 - value) / (1 - _LIMITS["min_ssim"])
        else:
            ratios[key] = value / _LIMITS[key]
    tile, block = worst["max_tile_mae"], worst["min_block_ssim"]
    defects = [key for key, ratio in ratios.items() if ratio > 1]
    spatial = [k for k in defects if k != "max_temporal_mae"]
    primary = max(spatial or defects or ratios, key=ratios.get)
    return {
        "passed": not defects,
        "protocol_passed": not defects,
        "defects": defects,
        "thresholds": dict(_LIMITS),
        "frames": len(rows),
        "size": list(size),
        **metrics,
        "mean_luma_mae": fmean(r["luma_mae"] for r in rows),
        "mean_rgb_mae": fmean(r["rgb_mae"] for r in rows),
        "mean_ssim": fmean(r["ssim"] for r in rows),
        "mean_temporal_mae": fmean(r["temporal_mae"] for r in rows[1:]),
        "p95": median(r["p95"] for r in rows),
        "reference_p95": median(r["reference_p95"] for r in rows),
        "worst_frame": worst[primary]["frame"],
        "worst_frames": {key: row["frame"] for key, row in worst.items()},
        "worst_tile_xyxy": tile["worst_tile_xyxy"],
        "worst_tile_channel": tile["worst_tile_channel"],
        "min_block_frame": block["frame"],
        "min_block_xy": block["min_block_xyxy"][:2],
        "min_block_xyxy": block["min_block_xyxy"],
        "frame_metrics": rows,
        "visual_review_required": True,
    }


def compare(reference: Path, candidate: Path, *, size: tuple[int, int] = _SIZE) -> dict:
    """Score the complete pair or raise InvalidTake on a malformed input.

    Both takes must match the requested (width, height), defaulting to 640x360.
    Frame numbers start at one. Transitions belong to the later frame.
    No score is a substitute for independent motion and visual review.
    """
    start, cpu = perf_counter(), process_time()
    if (
        not isinstance(size, tuple)
        or len(size) != 2
        or any(type(n) is not int for n in size)
        or size not in _SIZES.values()
    ):
        raise InvalidTake(f"Expected a (width, height) tuple for one of {', '.join(_SIZES)}")
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise InvalidTake("Pillow must have LOAD_TRUNCATED_IMAGES disabled")
    _timeline(reference)
    _timeline(candidate)
    rows = []
    previous = None
    decode = 0.0
    for frame, name in enumerate(_NAMES, 1):
        tick = perf_counter()
        a, b = _read(reference / name, size), _read(candidate / name, size)
        decode += perf_counter() - tick
        row, previous = _measure(frame, a, b, previous)
        rows.append(row)
    result = _summary(rows, size)
    result["timings"] = {
        "wall_s": perf_counter() - start,
        "cpu_s": process_time() - cpu,
        "verify_decode_s": decode,
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="JSON to stdout. Exit 0 for pass, 1 for metric failure, 2 for invalid input.",
        allow_abbrev=False,
    )
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument(
        "--size",
        choices=_SIZES,
        default="640x360",
        help="Required frame size (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    try:
        result = compare(args.reference, args.candidate, size=_SIZES[args.size])
    except InvalidTake as exc:
        print(json.dumps({"passed": False, "error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, allow_nan=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
