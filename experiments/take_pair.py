"""Check paired camera paths, manifest hashes and all transfer frames independently."""

import argparse
import json
import math
import tempfile
import time
from pathlib import Path

from experiments import take_lattice, take_metrics
from experiments.take_record import verify_evidence
from experiments.take_run import read, sha


def verify(directory, mode):
    receipt = read(directory.parent / (directory.name + ".json"))
    if type(receipt["exit"]) is not int or receipt["exit"] != 0:
        raise ValueError("Unsuccessful attempt")
    result = read(directory / "result.json")
    audit = read(directory / "audit.json")
    scene = directory / "scene"
    if not (
        result["mode"] == mode
        and result["status"] == "awaiting review"
        and audit["passed"]
        and result["audit"]["passed"]
        and result["audit"]["frames"] == 96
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
    verify_evidence(directory, result)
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


def measure_path(common, offsets):
    """Independent check of the 96 evaluated poses and ray-lattice readouts."""
    path = common["facts"]["optical_path"]
    if not (
        len(path) in (1, 2)
        and path[0] == common["sensor"]
        and len(offsets) == len(common["frames"]) == 96
    ):
        raise ValueError("Missing camera path")
    spans = {"right": (90, 0), "left": (-90, 0), "down": (0, -58), "up": (0, 58)}
    steps = [spans[d] for d in path]
    if len(steps) == 2 and bool(steps[0][0]) == bool(steps[1][0]):
        raise ValueError("Nonperpendicular shift")
    origin = common["frames"][0]["camera"]
    peak = 0.0
    for i, (record, pair) in enumerate(zip(common["frames"], offsets, strict=True)):
        state = record["camera"]
        if (
            len(pair) != 2
            or len(state) != 6
            or state[:4] != origin[:4]
            or not all(math.isfinite(f) for f in (*state, *pair))
        ):
            raise ValueError("Changed pupil or lens")
        for axis in (0, 1):
            goal = 0
            for j, step in enumerate(steps):
                u = min(1.0, max(0.0, i * len(path) / 95 - j))
                goal += step[axis] * (3 * u**2 - 2 * u**3)
            observed = (state[4 + axis] - origin[4 + axis]) * 640
            delta = (pair[axis] - offsets[0][axis]) * (1 if axis == 0 else -1)
            peak = max(peak, abs(observed - goal), abs(delta - goal))
    if peak > 0.002:
        raise ValueError("Observed field differs from requested motion")
    return peak


def aperture_controls(reference, learned, cres, common, score):
    from experiments import take_adaptive, take_aperture
    from experiments.take_run import APERTURE, FILTER

    source = learned / "capture.png"
    meta = read(learned / "scene/gate.json")
    if meta != cres["renderer"] or cres["aperture_sha256"] != sha(APERTURE):
        raise ValueError("Reconstruction recipe or metadata changed")
    offsets = meta["offsets"]
    residual = measure_path(common, offsets)
    config = read(APERTURE)
    with tempfile.TemporaryDirectory() as tmp:
        take_aperture.develop(source, Path(tmp), offsets, config)
        for n in range(1, 97):
            name = f"frame_{n:04d}.png"
            if sha(Path(tmp) / name) != sha(learned / "scene" / name):
                raise ValueError("Failed candidate replay")
    with tempfile.TemporaryDirectory() as tmp:
        take_aperture.develop(source, Path(tmp), offsets, config, control=True)
        no_learning = take_metrics.compare(reference, Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        take_adaptive.develop(source, Path(tmp), offsets, read(FILTER)["weights"])
        prior = take_metrics.compare(reference, Path(tmp))
    return {
        "aperture": score,
        "aperture_sha256": sha(APERTURE),
        "max_displacement_error_px": residual,
        "replayed_frames": 96,
        "prior_adaptive_same_plate": prior,
        "linear_aperture_same_plate": no_learning,
        "incremental_kernel_gain": improves(score, no_learning),
        "improved_over_prior": improves(score, prior),
    }


def paired(direct, bilinear, learned, *, adaptive=False, aperture=False):
    start = time.perf_counter()
    a, _ = verify(direct, "direct")
    b, bres = verify(bilinear, "bilinear")
    if adaptive and aperture:
        raise ValueError("Ambiguous reconstruction")
    c, cres = verify(learned, "aperture" if aperture else ("adaptive" if adaptive else "learned"))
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
    if adaptive:
        with tempfile.TemporaryDirectory() as new:
            from experiments.take_run import FILTER

            take_lattice.develop(
                learned / "capture.png",
                Path(new),
                cres["renderer"]["offsets"],
                read(FILTER)["weights"],
            )
            prior = take_metrics.compare(reference, Path(new))
        with tempfile.TemporaryDirectory() as new:
            from experiments import take_adaptive

            table = [[0, 0, 0, 1 - i / 256, i / 256, 0, 0, 0] for i in range(256)]
            take_adaptive.develop(
                learned / "capture.png", Path(new), cres["renderer"]["offsets"], table
            )
            no_learning = take_metrics.compare(reference, Path(new))
        with tempfile.TemporaryDirectory() as new:
            from experiments import take_consensus

            offsets = cres["renderer"]["offsets"]
            axis = 0 if cres["sensor"] in ("left", "right") else 1
            take_consensus.develop(
                None,
                Path(new),
                {"axis": axis, "phase_count": 4, "offsets": offsets},
                learned / "capture.png",
                plate_only=True,
            )
            diagnostic = take_metrics.compare(reference, Path(new))
    return {
        **(
            {
                "adaptive": score,
                "diagnostic_plate_only": diagnostic,
                "prior_same_plate": prior,
                "diffused_linear_same_plate": no_learning,
                "incremental_kernel_gain": improves(score, no_learning),
                "improved_over_prior": improves(score, prior),
            }
            if adaptive
            else (
                aperture_controls(reference, learned, cres, c, score)
                if aperture
                else {"learned": score}
            )
        ),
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
    p.add_argument(
        "--adaptive",
        action="store_true",
        help="Third directory uses adaptive reconstruction",
    )
    p.add_argument(
        "--aperture", action="store_true", help="Third directory uses fitted compact aperture"
    )
    args = p.parse_args()
    print(
        json.dumps(
            paired(
                args.direct,
                args.bilinear,
                args.learned,
                adaptive=args.adaptive,
                aperture=args.aperture,
            ),
            allow_nan=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
