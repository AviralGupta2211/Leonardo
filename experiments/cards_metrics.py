"""Compare matched card PNGs offline. Only --frames full scores the take pixel limits."""

import argparse
import hashlib
import json
import re
import sys
from operator import itemgetter
from pathlib import Path
from statistics import fmean
from time import perf_counter, process_time

from PIL import ImageChops, ImageDraw, ImageFile, ImageFilter, ImageStat

from . import take_metrics as take

_SIZES = {height: (width, height) for width, height in take._SIZES.values()}
_SOBEL_THRESHOLD = 64


def _frames(selection):
    if selection == "full":
        return list(range(1, take._COUNT + 1))
    if not re.fullmatch(r"[0-9]+(?:,[0-9]+)*", selection):
        raise ValueError("Expected full or comma-separated frame numbers")
    frames = [int(token) for token in selection.split(",")]
    if len(set(frames)) != len(frames) or not all(1 <= n <= take._COUNT for n in frames):
        raise ValueError(f"Expected distinct frame numbers from 1 to {take._COUNT}")
    return sorted(frames)


def _edges(reference):
    # Offset zero gradient to 128. Saturation preserves the threshold decision
    # for either sign, so only two 8-bit convolutions are needed.
    luma = reference.convert("L")
    gx = (-1, 0, 1, -2, 0, 2, -1, 0, 1)
    gy = (-1, -2, -1, 0, 0, 0, 1, 2, 1)
    lut = [255 if abs(i - 128) >= _SOBEL_THRESHOLD else 0 for i in range(256)]
    x, y = (luma.filter(ImageFilter.Kernel((3, 3), k, scale=1, offset=128)) for k in (gx, gy))
    mask = ImageChops.lighter(x.point(lut), y.point(lut))
    # Pillow copies the input border without filtering.
    ImageDraw.Draw(mask).rectangle((0, 0, mask.width - 1, mask.height - 1), outline=0)
    return mask


def _diagnostic(reference, candidate):
    mask = _edges(reference)
    positive = ImageChops.subtract(candidate, reference)
    negative = ImageChops.subtract(reference, candidate)

    def region(selection):
        pos = ImageStat.Stat(positive, selection)
        neg = ImageStat.Stat(negative, selection)
        count = pos.count[0]
        mass = int(sum(pos.sum) + sum(neg.sum))
        signed = [p - n for p, n in zip(pos.sum, neg.sum, strict=True)]
        return signed, {
            "pixels": count,
            "abs_rgb_sum_codes": mass,
            "rgb_mae": mass / (count * 3 * 255) if count else None,
            "signed_rgb_mean_codes": [s / count for s in signed] if count else None,
        }

    edge_sum, edge = region(mask)
    interior_sum, interior = region(ImageChops.invert(mask))
    count = edge["pixels"] + interior["pixels"]
    mass = edge["abs_rgb_sum_codes"] + interior["abs_rgb_sum_codes"]
    return {
        "signed_rgb_mean_codes": [
            (e + i) / count for e, i in zip(edge_sum, interior_sum, strict=True)
        ],
        "edge": edge,
        "interior": interior,
        "edge_pixel_fraction": edge["pixels"] / count,
        "edge_error_fraction": edge["abs_rgb_sum_codes"] / mass if mass else None,
    }


def _sparse_summary(rows, size):
    # take._summary requires transitions and always emits a protocol decision.
    block = min(rows, key=itemgetter("min_block_ssim"))
    tile = max(rows, key=itemgetter("max_tile_mae"))
    result = {
        "frames": len(rows),
        "size": list(size),
        "frame_metrics": rows,
        "passed": None,
        "protocol_passed": None,
        "mean_temporal_mae": None,
        "max_temporal_mae": None,
        "min_block_ssim": block["min_block_ssim"],
        "min_block_frame": block["frame"],
        "min_block_xyxy": block["min_block_xyxy"],
        "min_block_xy": block["min_block_xyxy"][:2],
        "max_tile_mae": tile["max_tile_mae"],
        "worst_tile_channel": tile["worst_tile_channel"],
        "worst_tile_xyxy": tile["worst_tile_xyxy"],
        "worst_frames": {"min_block_ssim": block["frame"], "max_tile_mae": tile["frame"]},
        "visual_review_required": True,
    }
    for field, key, extreme in (
        ("luma_mae", "max_luma_mae", max),
        ("rgb_mae", "max_rgb_mae", max),
        ("ssim", "min_ssim", min),
    ):
        worst = extreme(rows, key=itemgetter(field))
        result[key] = worst[field]
        result["worst_frames"][key] = worst["frame"]
        result[f"mean_{field}"] = fmean(row[field] for row in rows)
    return result


def _identity(path):
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _sha(path, before):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if _identity(path) != before:
        raise take.InvalidTake(f"Frame changed during comparison: {path.name}")
    return digest


def compare(reference: Path, candidate: Path, *, height: int = 360, frames: str) -> dict:
    """Measure stable local directories. Lists select diagnostics in timeline order."""
    start, cpu = perf_counter(), process_time()
    numbers = _frames(frames)
    full = frames == "full"
    if height not in _SIZES:
        raise ValueError("Expected height 360, 720 or 1080")
    size = _SIZES[height]
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise take.InvalidTake("Pillow must have LOAD_TRUNCATED_IMAGES disabled")
    if full:
        take._timeline(reference)
        take._timeline(candidate)

    rows, previous = [], None
    hashes = {"reference": [], "candidate": []}
    decode = hashing = measurement = diagnostics = 0.0
    for frame in numbers:
        name = take._NAMES[frame - 1]
        ref, cand = reference / name, candidate / name
        tick = perf_counter()
        ref_id, cand_id = _identity(ref), _identity(cand)
        a, b = take._read(ref, size), take._read(cand, size)
        decode += perf_counter() - tick
        tick = perf_counter()
        hashes["reference"].append(_sha(ref, ref_id))
        hashes["candidate"].append(_sha(cand, cand_id))
        hashing += perf_counter() - tick
        tick = perf_counter()
        row, previous = take._measure(frame, a, b, previous if full else None)
        measurement += perf_counter() - tick
        tick = perf_counter()
        row["diagnostic"] = _diagnostic(a, b)
        diagnostics += perf_counter() - tick
        rows.append(row)

    result = take._summary(rows, size) if full else _sparse_summary(rows, size)
    result.update(
        scoring="full_pixel_limits" if full else "unscored_sparse",
        temporal_pairs=len(rows) - 1 if full else 0,
        frame_numbers=numbers,
        png_sha256=hashes,
        diagnostic_method={
            "scored": False,
            "signed_rgb_mean_codes": "candidate minus reference, 8-bit display RGB",
            "edge": "reference Pillow L, max(abs(Sobel X), abs(Sobel Y)) >= threshold",
            "sobel_threshold": _SOBEL_THRESHOLD,
            "interior": "all remaining pixels including the one-pixel image border",
            "edge_error_fraction": "edge share of total absolute RGB error, null for zero error",
        },
        mean_signed_rgb_codes=[
            fmean(row["diagnostic"]["signed_rgb_mean_codes"][i] for row in rows) for i in range(3)
        ],
        timings={
            "scope": "comparison only, excludes rendering and receipt output",
            "wall_s": perf_counter() - start,
            "cpu_s": process_time() - cpu,
            "verify_decode_s": decode,
            "png_sha256_s": hashing,
            "measure_s": measurement,
            "diagnostic_s": diagnostics,
        },
    )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        allow_abbrev=False,
        epilog="Exit 0 for a written receipt, including failed pixel limits. Exit 2 for errors.",
    )
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path, metavar="FRESH.json")
    parser.add_argument("--height", type=int, choices=_SIZES, default=360)
    parser.add_argument("--frames", required=True, help="full or a list such as 1,24,48,72,96")
    args = parser.parse_args(argv)
    try:
        if args.output.exists() or args.output.is_symlink():
            raise ValueError("Receipt already exists")
        result = compare(args.reference, args.candidate, height=args.height, frames=args.frames)
        data = json.dumps(result, indent=2, allow_nan=False)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(data + "\n")
    except (ValueError, OSError) as exc:
        print(f"Comparison failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
