"""Check paired camera paths, manifest hashes and all transfer frames independently."""

import argparse
import json
import math
import tempfile
import time
from pathlib import Path

from experiments import take_lattice, take_metrics
from experiments.take_run import read, sha


def verify(directory, mode):
    result = read(directory / "result.json")
    audit = read(directory / "audit.json")
    scene = directory / "scene"
    if not (
        result["mode"] == mode
        and result["status"] == "awaiting review"
        and audit["passed"]
        and result["audit"]["passed"]
        and result["timeline"]["passed"]
        and result["pixels"]["passed"]
        and result["project"] == audit["blend_sha256"] == sha(scene / "shot.blend")
        and result["movie"] == sha(scene / "preview.mp4")
        and result["renderer"]["samples"] == result["samples"]
        and result["sensor"]
        and audit["changed_render_objects"] == 0
        and audit["camera_states"] == 96
    ):
        raise ValueError("Invalid delivery")
    for f, (row, state) in enumerate(
        zip(result["timeline"]["rows"], audit["frames"], strict=True), 1
    ):
        if (
            row["frame"] != f
            or state["frame"] != f
            or row["sha256"] != sha(scene / f"frame_{f:04d}.png")
        ):
            raise ValueError("Timeline changed")
    if mode != "direct":
        if sha(directory / "capture.png") != result["capture"]:
            raise ValueError("Capture changed")
        if not 0 <= result["renderer"]["max_projection_error_px"] < 0.002:
            raise ValueError("Invalid projection")
    common = {
        k: result[k]
        for k in ("asset", "brief", "sensor", "plan", "facts", "samples", "exposure_ev")
    }
    common["settings"] = audit["settings"]
    common["frames"] = audit["frames"]
    common.update({k: result["renderer"][k] for k in ("blender", "adapter")})
    common["probes"] = [x["sha256"] for x in result["probes"]["rows"]]
    return common, result


def improves(score, base):
    return score["mean_luma_mae"] < base["mean_luma_mae"] and score["mean_ssim"] > base["mean_ssim"]


def paired(direct, bilinear, learned):
    start = time.perf_counter()
    a, _ = verify(direct, "direct")
    b, bres = verify(bilinear, "bilinear")
    c, cres = verify(learned, "learned")
    probes = [x.pop("probes") for x in (a, b, c)]
    different_probes = not (probes[0] == probes[1] == probes[2])
    if a != b or b != c or bres["renderer"] != cres["renderer"]:
        raise ValueError("Different scenes, camera paths or renderer settings")
    if not all(math.isfinite(v) for f in a["frames"] for v in f["camera"]):
        raise ValueError("Invalid optical path")
    reference = direct / "scene"
    score = take_metrics.compare(reference, learned / "scene")
    base = take_metrics.compare(reference, bilinear / "scene")
    shared = bres["capture"] == cres["capture"]
    if shared:
        control = base
    else:
        with tempfile.TemporaryDirectory() as new:
            take_lattice.develop(
                learned / "capture.png", Path(new), cres["renderer"]["offsets"], None
            )
            control = take_metrics.compare(reference, Path(new))
    return {
        "learned": score,
        "bilinear": base,
        "identical_capture": shared,
        "preview_png_difference": different_probes,
        "same_source_control": None if shared else control,
        "objective_transfer": improves(score, base) and improves(score, control),
        "pixel_match": score["passed"],
        "review_required": True,
        "verification_s": time.perf_counter() - start,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("direct", "bilinear", "learned"):
        p.add_argument(k, type=Path)
    args = p.parse_args()
    print(json.dumps(paired(args.direct, args.bilinear, args.learned), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
