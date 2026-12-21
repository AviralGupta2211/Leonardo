"""Offline replay of the Aster glint, with all 96 frames and 95 transitions."""

import argparse
from contextlib import closing
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageChops

from . import retake_run as run
from . import take_metrics
from .alloy_cycles import digest, write
from .lathe_record import read
from .lathe_schema import require
from .retake_stage import CUE, FRAMES
from .stream_relay import SIZE


def checked(root, output, mode):
    folder = output / mode
    _, binding, prior = run.inputs(root, mode)
    receipt = folder / "result.json"
    sha = digest(receipt)
    data = read(receipt)
    require(
        binding == data["binding"] and data["files"] == run.artifacts(folder),
        "Changed inputs or retake artifacts",
    )
    worker = run.verify(folder, binding, prior, data)
    run.check_clock(data)
    require(not (folder / "movie.mp4").is_symlink(), "Expected a regular movie")
    if prior is not None:
        require(
            read(folder / "plan.json") == read(root / f"film-{mode}" / "plan.json"),
            "Different projection or windows",
        )
    rows = worker["writes"]
    report = {
        k: data[k]
        for k in (
            "binding",
            "files",
            "edit",
            "worker",
            "wall_s",
            "prep_s",
            "assembly_wall_s",
            "driver_cpu_s",
            "children_cpu_s",
            "peak_driver_rss_bytes",
        )
    }
    report.update(
        receipt_sha256=sha,
        movie_sha256=data["sink"]["movie_sha256"],
        movie_bytes=data["sink"]["movie_bytes"],
        encode_s=data["sink"]["encode_s"],
        verify_s=data["sink"]["verify_s"],
        rendered=[r["frame"] for r in rows],
        render_write_s=sum(r["seconds"] for r in rows),
        plan_s=worker["plan_s"],
        rects=[r["rect"] for r in rows],
        rgb_sha256=data["rgb_sha256"],
    )
    return data, prior, worker["settings"], report


def compare(control, previous, candidate, native, size=SIZE):
    """Do byte comparisons on decoded streams, including both sides of the splice."""
    errors, residual, identical, replay, baseline = [], None, [], [], []
    cue_changes, peak = [], 0
    for frame, ref, old, new in zip(FRAMES, control, previous, candidate, strict=True):
        if old == new:
            replay.append(frame)
        require((old != new) == (frame in CUE), f"Wrong reuse or stale cue at {frame}")
        if ref == new:
            identical.append(frame)
        if native:
            if ref == old:
                baseline.append(frame)
            require(frame not in CUE or ref != old, f"Unchanged control cue at {frame}")
        a = Image.frombytes("RGB", size, ref)
        b = Image.frombytes("RGB", size, new)
        if frame in CUE:
            before = Image.frombytes("RGB", size, old)
            cue_changes.append(
                {
                    "frame": frame,
                    "rgb_mae_from_original": take_metrics._sum_codes(
                        ImageChops.difference(b, before)
                    )
                    / (size[0] * size[1] * 3 * 255),
                }
            )
        row, residual = take_metrics._measure(frame, a, b, residual)
        errors.append(row)
        peak = max(peak, *(hi for _, hi in ImageChops.difference(a, b).getextrema()))
    result = {
        "exact_replay_from_own_original": replay,
        "exact_match_to_edited_native": identical,
        "cue_changes": cue_changes,
        "max_rgb_code_error": peak,
        "quality": take_metrics._summary(errors, size),
    }
    if native:
        result["full_control_exact_match_to_original_native"] = baseline
    return result


def record(root, output):
    start = perf_counter()
    full, _, settings, control = checked(root, output, "full")
    before = read(output / "full" / "edit.json")["before"]
    after = read(output / "full" / "reopen.json")["after"]
    reports = {"full": control}
    for mode in run.MODES[1:]:
        folder = output / mode
        data, prior, actual, report = checked(root, output, mode)
        require(
            settings == actual
            and read(folder / "edit.json")["before"] == before
            and read(folder / "reopen.json")["after"] == after,
            "Different settings, rig, or glint",
        )
        with (
            closing(run.decoded(output / "full", full["sink"])) as ref,
            closing(run.decoded(root / f"film-{mode}", prior["sink"])) as old,
            closing(run.decoded(folder, data["sink"])) as new,
        ):
            report.update(compare(ref, old, new, mode == "native"))
        report["full_over_partial_wall"] = (
            control["wall_s"] / data["wall_s"] if report["quality"]["passed"] else None
        )
        reports[mode] = report
        print(mode, report["wall_s"], report["quality"]["defects"], flush=True)
    for mode, report in reports.items():
        folder = output / mode
        require(
            digest(folder / "result.json") == report["receipt_sha256"]
            and run.artifacts(folder) == report["files"]
            and digest(folder / "movie.mp4") == report["movie_sha256"]
            and run.inputs(root, mode)[1] == report["binding"],
            "Changed replay inputs",
        )
    return {
        "experiment": "Aster original, four-frame Key energy revision only",
        "settings": settings,
        "before_watts": [r["evaluated"] for r in before],
        "after_watts": [r["evaluated"] for r in after],
        "arms": reports,
        "offline_wall_s": perf_counter() - start,
        "visual_review_required": True,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Immutable Aster original directory")
    parser.add_argument("output", type=Path, help="Directory containing full/native/fixed/interval")
    parser.add_argument("report", type=Path, help="New JSON file")
    args = parser.parse_args(argv)
    require(not args.report.resolve().is_relative_to(args.root.resolve()), "Keep original intact")
    if args.report.exists():
        raise FileExistsError(args.report)
    result = record(args.root, args.output)
    write(args.report, result)
    return int(any(not result["arms"][m]["quality"]["passed"] for m in run.MODES[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
