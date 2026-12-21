"""Independent, ordered comparison. A sparse probe cannot earn a full-take pass."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from . import lumen_critic, take_metrics
from .lumen_run import save, sha


def _load(folder):
    receipt = json.loads((folder / "result.json").read_text())
    frames = receipt["frames"]
    if (
        not frames
        or frames != sorted(set(frames))
        or any(type(f) is not int or f < 1 or f > 96 for f in frames)
        or [row["frame"] for row in receipt["writes"]] != frames
    ):
        raise ValueError("Bad frame order")
    if set(folder.glob("frame_*.png")) != {folder / f"frame_{f:04d}.png" for f in frames}:
        raise ValueError("Bad frame set")
    return receipt


def _read(folder, record, size):
    path = folder / f"frame_{record['frame']:04d}.png"
    if sha(path) != record["sha256"]:
        raise ValueError("Changed frame")
    return take_metrics._read(path, size)


def compare(ref, test):
    start = perf_counter()
    a, b = _load(ref), _load(test)
    for key in ("project", "size", "frames", "devices", "blender", "bounces", "view", "denoiser"):
        if a[key] != b[key]:
            raise ValueError(f"Different {key}")
    history = previous = last = None
    rows, diagnostics = [], []
    size = tuple(a["size"])
    for left, right in zip(a["writes"], b["writes"], strict=True):
        f = left["frame"]
        pair = _read(ref, left, size), _read(test, right, size)
        if last != f - 1:
            history = previous = None
        row, history = take_metrics._measure(f, *pair, history)
        rows.append({**row, "samples": b["samples"]})
        diagnostics.append(lumen_critic.assess(*pair, right["rect"], previous))
        previous, last = pair, f
    flags = Counter(
        key for d in diagnostics for key, v in d.items() if key.startswith("suspect_") and v
    )
    summary = None
    if a["frames"] == list(range(1, 97)):
        summary = take_metrics._summary(rows, size)
        del summary["frame_metrics"]
    floor = min(r["min_block_ssim"] for r in rows)
    return {
        "reference_sha256": sha(ref / "result.json"),
        "candidate_sha256": sha(test / "result.json"),
        "full_take": summary,
        "min_block_ssim": floor,
        "max_rgb_mae": max(r["rgb_mae"] for r in rows),
        "peak_background": max(d["background_peak"] for d in diagnostics),
        "peak_seam": max(d["seam_segment_peak"] for d in diagnostics),
        "flags": dict(flags),
        "frames": rows,
        "diagnostics": diagnostics,
        "wall_s": perf_counter() - start,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ref", type=Path)
    p.add_argument("test", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    result = compare(a.ref, a.test)
    save(a.out, result)
    print(
        a.out.name,
        {k: result[k] for k in ("min_block_ssim", "max_rgb_mae", "peak_background", "flags")},
    )
