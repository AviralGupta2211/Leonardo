"""Rank frames for later inspection without a direct render. Diagnostic only."""

import argparse
import json
import math
import time
from pathlib import Path

from experiments.take_pair import _control, measure_path, verify
from experiments.take_run import APERTURE, read, sha


def prioritize(rows):
    """Return the five largest local disagreements. Break ties chronologically."""
    if len(rows) != 96 or any(
        type(row["frame"]) is not int
        or row["frame"] != i
        or type(row["min_block_ssim"]) not in (float, int)
        or not math.isfinite(row["min_block_ssim"])
        or not -1 <= row["min_block_ssim"] <= 1
        for i, row in enumerate(rows, 1)
    ):
        raise ValueError("Expected one finite SSIM score per frame in order")
    ordered = sorted(rows, key=lambda r: r["min_block_ssim"])
    return [r["frame"] for r in ordered[:5]]


def measure(folder):
    start = time.perf_counter()
    common, receipt = verify(folder, "aperture")
    meta = read(folder / "scene/gate.json")
    if receipt["aperture_sha256"] != sha(APERTURE) or meta != receipt["renderer"]:
        raise ValueError("Unexpected aperture filter")
    measure_path(common, meta["offsets"])
    # The two reconstructions see exactly the same capture and camera path.
    result = _control(folder / "scene", folder / "capture.png", meta["offsets"])
    rows = [
        {key: row[key] for key in ("frame", "min_block_ssim", "min_block_xyxy")}
        for row in result["frame_metrics"]
    ]
    return {
        "capture": receipt["capture"],
        "movie": receipt["movie"],
        "inspect": prioritize(rows),
        "rows": rows,
        "wall_s": time.perf_counter() - start,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    print(json.dumps(measure(parser.parse_args().candidate), indent=2, allow_nan=False))
