"""Score two runs against one pose file and keep spatial and temporal evidence separate."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from . import take_metrics
from .halo_run import digest, write


def compare(a, b):
    t = perf_counter()
    ra, rb = [json.loads((d / "result.json").read_text()) for d in (a, b)]
    for key in ("scene_sha256", "frames", "size"):
        if ra[key] != rb[key]:
            raise ValueError(f"Different {key}")
    size = tuple(ra["size"])
    frames = ra["frames"]
    if size not in take_metrics._SIZES.values() or not frames or frames != sorted(set(frames)):
        raise ValueError("Unrecognized size or frame order")
    expected = {f"frame_{f:04d}.png" for f in frames}
    for folder, r in ((a, ra), (b, rb)):
        if [row["frame"] for row in r["writes"]] != frames:
            raise ValueError("Unmatched receipt")
        if {f.name for f in folder.glob("*.png")} != expected:
            raise ValueError("Unexpected frames")
    rows = []
    previous = None
    last = 0
    for left, right in zip(ra["writes"], rb["writes"], strict=True):
        f = left["frame"]
        pair = []
        for folder, record in ((a, left), (b, right)):
            p = folder / f"frame_{f:04d}.png"
            if digest(p) != record["sha256"]:
                raise ValueError("Changed frame")
            pair.append(take_metrics._read(p, size))
        row, previous = take_metrics._measure(f, *pair, previous if f == last + 1 else None)
        last = f
        rows.append(row)
    summary = None
    if frames == list(range(1, 97)):
        summary = take_metrics._summary(rows, size)
        del summary["frame_metrics"]
    return {
        "reference": digest(a / "result.json"),
        "candidate": digest(b / "result.json"),
        "min_block_ssim": min(r["min_block_ssim"] for r in rows),
        "max_rgb_mae": max(r["rgb_mae"] for r in rows),
        "min_ssim": min(r["ssim"] for r in rows),
        "max_tile_mae": max(r["max_tile_mae"] for r in rows),
        "summary": summary,
        "rows": rows,
        "wall_s": perf_counter() - t,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "candidate", "dest"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    result = compare(a.reference, a.candidate)
    write(a.dest, result)
    print(
        a.dest.name,
        {
            key: round(result[key], 6)
            for key in ("min_block_ssim", "max_rgb_mae", "min_ssim", "max_tile_mae")
        },
    )
