"""Compare a new build with the pilot using reopened geometry, tracks and matched pixels."""

import argparse
import json
from pathlib import Path

from . import take_metrics
from .lumen_run import save, sha
from .lumen_score import _load, _read


def verify(root):
    a, b = (json.loads((root / f"{name}-reopen.json").read_text()) for name in ["mark1", "pilot3"])
    if any(a[k] != b[k] for k in a if k != "project"):
        raise ValueError("Non-reproducible geometry or motion")
    baseline = Path(__file__).resolve().parents[1] / "evidence/34-lumen/replica.json"
    original = json.loads(baseline.read_text())["pilot"]
    if any(a[key] != original[key] for key in ("mesh_sha256", "motion_sha256")):
        raise ValueError("Geometry or motion differs from the recorded Blender 4.5.18 pilot")
    folders = [root / "hd_grid", root / "pilot3-check"]
    ref, new = map(_load, folders)
    for name, record, meta in zip(["mark1", "pilot3"], [ref, new], [a, b], strict=True):
        if sha(root / f"{name}.blend") != meta["project"] or record["project"] != meta["project"]:
            raise ValueError("Unknown project")
        if record["frames"] != [1, 48, 96] or record["size"] != [1920, 1080]:
            raise ValueError("Different probe")
    for k in (
        "mode",
        "seed",
        "samples",
        "devices",
        "denoiser",
        "adaptive",
        "view",
        "blender",
        "bounces",
    ):
        if ref[k] != new[k]:
            raise ValueError("Changed settings")
    checks = []
    for left, right in zip(ref["writes"], new["writes"], strict=True):
        images = [
            _read(folder, row, (1920, 1080))
            for folder, row in zip(folders, [left, right], strict=True)
        ]
        metrics, _ = take_metrics._measure(left["frame"], *images, None)
        if metrics["min_block_ssim"] < 0.99:
            raise ValueError("Replica disagrees")
        checks.append(
            {
                "frame": left["frame"],
                "min_block_ssim": metrics["min_block_ssim"],
                "mae": metrics["rgb_mae"],
                "before": left["sha256"],
                "after": right["sha256"],
            }
        )
    return {"pilot": a, "replica": b, "probes": checks, "replica_render_s": new["wall_s"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    save(args.output, verify(args.root))
