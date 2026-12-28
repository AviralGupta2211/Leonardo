"""Four stationary IRIS frames only. No motion, perceptual quality or speed evaluation."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from statistics import median

import cv2
import numpy as np

from . import focus_check, shutter_check
from .finish import require, sha
from .temporal import _read

FRAMES = (78, 86, 93, 103)
ROLES = ("short", "prediction", "reference")
CROP = np.s_[160:256, 416:1184]


def observe(image):
    levels = shutter_check.bands(image)
    require(np.isfinite(list(levels.values())).all(), "invalid amplitudes")
    try:
        offset = focus_check.measure(image)["offset_px"]
    except ValueError:
        offset = None
    return {"offset_px": offset, **levels}


def compare(frame, short, prediction, reference):
    before, after, target = map(observe, (short, prediction, reference))

    def total_error(image):
        return int(cv2.absdiff(image[CROP], reference[CROP]).sum())

    # Divide integer totals directly for the ratio to avoid rounding twice at 0.60.
    baseline, error = total_error(short), total_error(prediction)
    scale = reference[CROP].size * 257
    before["mae_255"] = baseline / scale
    after["mae_255"] = error / scale

    def band_ratio(key):
        # Keep shutter_check's control floor for both frequency bands.
        return after[key] / before[key] if before[key] > 1 else None

    offset = before["offset_px"]
    return {
        "frame": frame,
        "short": before,
        "prediction": after,
        "reference": target,
        "offset_match": offset is not None and offset == after["offset_px"],
        "rows_300_exact": np.array_equal(short[300:], prediction[300:]),
        "improved": error < baseline,
        "mae_ratio": error / baseline if baseline else None,
        "fine_ratio": band_ratio("fine"),
        "broad_ratio": band_ratio("broad"),
    }


def score(rows):
    require(tuple(row["frame"] for row in rows) == FRAMES, "incomplete frame set")

    def middle(key):
        values = [row[key] for row in rows]
        if None in values:
            return None
        # Average the reported decimal ratios. The midpoint of 0.4 and 0.8 is 0.60.
        return float(median(Decimal(str(value)) for value in values))

    mae, fine, broad = map(middle, ("mae_ratio", "fine_ratio", "broad_ratio"))
    checks = {
        "offsets_match": all(row["offset_match"] for row in rows),
        "rows_300_exact": all(row["rows_300_exact"] for row in rows),
        "all_improved": all(row["improved"] for row in rows),
        "mae": mae is not None and mae <= 0.60,
        "fine": fine is not None and fine <= 0.60,
        "broad": broad is not None and broad >= 0.75,
    }
    return {
        "scope": __doc__,
        "frames": rows,
        "summary": {
            "median_mae_ratio": mae,
            "median_fine_ratio": fine,
            "median_broad_ratio": broad,
            "checks": checks,
        },
        "met_target": all(checks.values()),
    }


def unlinked(path):
    require(not any(p.is_symlink() for p in (path, *path.parents)), "linked path")


def run(short, prediction, reference):
    roots = (short, prediction, reference)
    for root in roots:
        unlinked(root)
    rows = []
    for frame in FRAMES:
        paths = [root / f"{frame:04}.png" for root in roots]
        hashes = [sha(path) for path in paths]
        row = compare(frame, *map(_read, paths))
        for role, digest in zip(ROLES, hashes, strict=True):
            row[role]["sha256"] = digest
        rows.append(row)
    return score(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (*ROLES, "report"):
        parser.add_argument(name, type=Path, metavar=name.upper())
    args = parser.parse_args(argv)
    unlinked(args.report)
    report = run(args.short, args.prediction, args.reference)
    with args.report.open("x") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)
        stream.write("\n")
    print("Stationary diagnostic met target", report["met_target"])


if __name__ == "__main__":
    main()
