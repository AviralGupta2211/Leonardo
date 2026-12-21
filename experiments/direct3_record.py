"""Replay Direct3 against the original Dispatch Cycles 8 deliveries.

    "$Y" -m experiments.direct3_record "$D/fresh" "$D/direct3" "$D/direct3.json"

Both MP4s are independently probed and decoded outside the delivery clocks.
Dispatch recorded PNGs but no per-frame pose vectors. Check Direct3 against
the authored Forge trajectory and compare the complete reopened Forge audits.
"""

import argparse
import math
from pathlib import Path

from PIL import ImageChops

from . import (
    direct3_run,
    dispatch_record,
    dispatch_run,
    forge_design,
    forge_stage,
    rapidbuild,
    studio_record,
    take_metrics,
    window_record,
    window_run,
)
from .alloy_cycles import digest, write
from .alloy_record import positive
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .stream_relay import FRAMES, SIZE

DISPATCH = Path(__file__).resolve().parents[1] / "evidence/50-dispatch/study.json"
DISPATCH_SHA = "3d23a3044963af4c855782987e054f8a75e127a99e0d05778ad232ab2e988b2a"


def controls(path=DISPATCH, expected=DISPATCH_SHA):
    data, sha = forge_design.read_hashed(path)
    require(sha == expected, "Changed Dispatch study")
    rows = [r for r in data["results"] if r["route"] == "cycles8"]
    require(
        len(rows) == 2 and {r["shot"] for r in rows} == {"original", "edit"},
        "Expected exactly one Dispatch control per shot",
    )
    return {r["shot"]: r for r in rows}


def check_poses(plan, writes):
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    driver = next(w for w in plan["wheels"] if w["id"] == "driver")
    for frame, row in zip(FRAMES, writes, strict=True):
        t = (frame - 1) / 95
        eye, _, key, energy = forge_stage.motion(t, width, "hero")
        angle = driver["phase"] + t * driver["omega"]
        pose = row["pose"]
        # As in Studio, allow float32 keyframe storage in Blender.
        require(
            row["frame"] == frame
            and math.dist(pose["eye"], eye) <= 1e-5
            and math.dist(pose["key"], (*key, energy)) <= 1e-5
            and abs(pose["angle"] - angle) <= 1e-5,
            f"Wrong hero pose at frame {frame}",
        )


def check_clock(clock, delivery, build, movie):
    dispatch_record.check_components(build["timing"], True)
    matches(delivery, {"stage_s": 0.0})
    phases = [delivery[k] for k in ("solve_s", "build_s", "render_archive_s", "readback_s")]
    worker = movie["worker"]
    positive(
        *phases,
        clock["driver_peak_rss_native"],
        clock["peak_rss_bytes"],
        worker["cpu_s"],
        worker["peak_rss_bytes"],
    )
    swap = (clock["swap_before"], clock["swap_after"])
    require(
        swap == (None, None) or all(isinstance(s, str) and s.strip() for s in swap),
        "Incomplete swap readings",
    )
    durations(phases, clock["wall_s"])
    durations([build["timing"]["wall_s"]], delivery["build_s"])
    durations([movie["wall_s"]], delivery["render_archive_s"])
    window_record.costs(movie)
    durations([worker["cpu_s"]], movie["children_cpu_s"])
    durations([movie["children_cpu_s"], movie["driver_cpu_s"]], clock["cpu_s"])
    require(worker["peak_rss_bytes"] <= clock["peak_rss_bytes"], "Invalid worker RSS")
    # Serial host work overlaps rendering, both inside the encode interval.
    durations([r[k] for r in movie["writes"] for k in ("read_s", "finish_s")], worker["wall_s"])


def check_build(root, shot, payload, delivery, control):
    design = root / "design"
    source = design / f"{shot}.json"
    report = design / f"{shot}-report.json"
    build, sha = forge_design.read_hashed(design / f"{shot}-receipt.json")
    matches(delivery, {"build_receipt": sha, "project": digest(source.with_suffix(".blend"))})
    plan = forge_design.read_plan(payload)
    if control:
        # The archived solver used different libm rounding. Its exact bytes
        # are pinned by the published build receipt. Recheck the train as well.
        payload = source.read_bytes()
        studio_record.check_train(plan, forge_design.read_plan(payload))
    studio_record.check_train(plan, read(report.with_suffix(".measured.json")))
    expected = rapidbuild._verify(source, report, payload, plan, delivery["project"], {})
    if control:
        # Clearance is recomputed and must pass. The historical last bits
        # of its floating point bounds are already bound by the receipt.
        expected.pop("clearance")
        matches(build["clearance"], {"passed": True})
    matches(build, {**expected, "preset": "hero", "triangles": None})
    require(not (root / f"export{shot}").exists(), "Unexpected export")
    audit = read(report)
    del audit["blend_sha256"], audit["plan_sha256"]
    return plan, build, audit


def check_take(root, shot, movie, plan, baseline):
    dest = root / "movie"
    job = direct3_run.make_job(root / "design", shot)
    direct3_run.check_take(dest, job, movie)
    request = read(dest / "job.json")
    scratch = Path(request.pop("scratch"))
    matches(request, {"dest": str(dest.resolve())})
    require(
        scratch.parent == dest.resolve()
        and scratch.name.startswith(".direct3-")
        and not scratch.exists()
        and not scratch.is_symlink(),
        "Unexpected scratch",
    )
    require(not any(p.suffix.lower() in (".png", ".tga") for p in dest.iterdir()), "Retained still")
    del request["dest"]
    matches({"job": request}, {"job": job})
    schedule, worker = read(dest / "plan.json"), read(dest / "worker.json")
    window_run.check_worker(job, schedule, worker, movie["worker"]["wall_s"])
    matches(movie, {k: v for k, v in worker.items() if k != "writes"})
    matches(movie, {"planned_fraction": 1.0, "size_runs": 1, "rect_runs": 1})
    matches(movie["settings"], {k: baseline[k] for k in ("blender", "devices")})
    for row, exposure in zip(movie["writes"], worker["writes"], strict=True):
        matches(row, {**exposure, "guard": {}, "duplicate_of": None, "sha256": None})
    check_poses(plan, movie["writes"])
    matches(movie["sink"], {"rgb_sha256": [r["rgb_sha256"] for r in movie["writes"]]})


def inspect(root, shot, frozen, baseline=None):
    control = baseline is None
    route = "cycles8" if control else "direct3"
    request, payload = dispatch_run.plan(shot)
    clock = read(root / "clock.json")
    delivery, sha = forge_design.read_hashed(root / "delivery.json")
    matches(clock, {"receipt": sha})
    matches(delivery, {"request": request, "shot": shot, "route": route})
    if control:
        matches(frozen, {**delivery, "clock": clock})
    else:
        matches(
            delivery,
            {
                **direct3_run.bindings(root, shot),
                "kernels": direct3_run.recipe(),
                "parent": delivery["project"],
            },
        )
        require("stage_receipt" not in delivery and not (root / "stage").exists(), "Derived stage")
    plan, build, audit = check_build(root, shot, payload, delivery, control)
    dest = root / "movie"
    movie, sha = forge_design.read_hashed(dest / "result.json")
    path = dest / "movie.mp4"
    require(path.is_file() and not path.is_symlink(), "Invalid movie")
    matches(delivery, {"movie_receipt": sha, "movie": digest(path)})
    sink = movie["sink"]
    hashes = sink["rgb_sha256"]
    require(len(hashes) == len(set(hashes)) == 96, "Repeated or missing frames")
    matches(
        sink,
        {
            "decoded_rgb_sha256": hashes,
            "movie_sha256": delivery["movie"],
            "movie_bytes": path.stat().st_size,
        },
    )
    if control:
        matches(frozen, {"rgb_sha256": hashes, "components": build["timing"]})
        matches(movie, {"shot": shot, "project": delivery["project"]})
        dispatch_record.check_time(clock, delivery, build, movie)
        dispatch_record.check_renderer(root, shot, route, movie, None, None, None)
        worker = movie["worker"]["worker"]
        evidence = {name: digest(dest / "frames" / f"{name}.json") for name in ("job", "worker")}
    else:
        check_take(root, shot, movie, plan, baseline)
        check_clock(clock, delivery, build, movie)
        worker = movie["worker"]
        evidence = {name: movie[f"{name}_sha256"] for name in ("job", "worker", "plan")}
    row = {
        **delivery,
        "clock": clock,
        "forge": build["timing"],
        "inventory": build["sha256"],
        "evidence": evidence,
        "worker": worker,
        "prep_s": movie["prep_s"],
        "movie_wall_s": movie["wall_s"],
        "rgb_sha256": hashes,
        "archive": {k: v for k, v in sink.items() if not k.endswith("rgb_sha256")},
    }
    return row, movie, audit


def recheck(root, row):
    shot = row["shot"]
    dest = root / "movie"
    require(read(root / "clock.json") == row["clock"], "Changed parent clock")
    matches(row["clock"], {"receipt": digest(root / "delivery.json")})
    matches(
        row,
        {
            "movie": digest(dest / "movie.mp4"),
            "movie_receipt": digest(dest / "result.json"),
            "build_receipt": digest(root / "design" / f"{shot}-receipt.json"),
        },
    )
    for name, sha in row["inventory"].items():
        require(digest(root / name) == sha, "Changed build product")
    if row["route"] == "cycles8":
        dest = dest / "frames"
    else:
        matches(row, {**direct3_run.bindings(root, shot), "kernels": direct3_run.recipe()})
    for name, sha in row["evidence"].items():
        require(digest(dest / f"{name}.json") == sha, f"Changed {name}")


def score(reference, candidate):
    previous, rows, identical, peak = None, [], [], 0
    for frame, (a, ref), (b, image) in zip(FRAMES, reference, candidate, strict=True):
        require(a["frame"] == b["frame"] == frame, "Wrong decoded order")
        if a["rgb_sha256"] == b["rgb_sha256"]:
            identical.append(frame)
        peak = max(peak, *(hi for _, hi in ImageChops.difference(ref, image).getextrema()))
        row, previous = take_metrics._measure(frame, ref, image, previous)
        rows.append(row)
    quality = take_metrics._summary(rows, SIZE)
    quality["failed_local_frames"] = sum(
        r["min_block_ssim"] < quality["thresholds"]["min_ssim"] for r in rows
    )
    return {"quality": quality, "pixel_identical_frames": identical, "max_rgb_code_error": peak}


def compare(fresh, root, shot, frozen):
    control, arm = fresh / f"cycles8-{shot}", root / f"direct3-{shot}"
    original, reference, audit = inspect(control, shot, frozen)
    row, movie, observed = inspect(arm, shot, frozen, reference["worker"])
    require(observed == audit, "Different Forge audits or measured geometry")
    require(original["project"] != row["project"], "Reused Dispatch project")
    require(not (control / "movie/movie.mp4").samefile(arm / "movie/movie.mp4"), "Shared MP4")
    # Dispatch's PNG readback was checked above. Join each decoded frame
    # directly to its own RGB witness without inventing Dispatch poses.
    reference["job"] = {"movie": True}
    reference["writes"] = [
        {"frame": f, "rgb_sha256": h} for f, h in zip(FRAMES, original["rgb_sha256"], strict=True)
    ]
    result = score(
        window_record.verified(control / "movie", reference),
        window_record.verified(arm / "movie", movie),
    )
    recheck(control, original)
    recheck(arm, row)
    elapsed = row["clock"]["wall_s"]
    before = original["clock"]["wall_s"]
    return {
        **row,
        **result,
        "control": original,
        "settings": movie["settings"],
        "job": movie["job"],
        "poses": [r["pose"] for r in movie["writes"]],
        "driver_cpu_s": movie["driver_cpu_s"],
        "children_cpu_s": movie["children_cpu_s"],
        "frame_totals_s": {
            key: sum(r[key] for r in movie["writes"]) for key in ("seconds", "read_s", "finish_s")
        },
        "speedup": before / elapsed,
        "saved_s": before - elapsed,
    }


def study(fresh, root, replication=None):
    frozen = controls() if replication is None else controls(Path(replication[0]), replication[1])
    shots = {s: compare(fresh, root, s, frozen[s]) for s in ("original", "edit")}
    seen = set()
    for pair in shots.values():
        for row in (pair["control"], pair):
            for sha in (
                row["project"],
                row["build_receipt"],
                row["movie_receipt"],
                row["clock"]["receipt"],
                row["evidence"]["job"],
                row["evidence"]["worker"],
            ):
                require(sha not in seen, "Reused delivery artifact")
                seen.add(sha)
    return {
        "scope": "Matched Forge hero development deliveries before creative review",
        "delivery_qualified": False,
        "dispatch_sha256": DISPATCH_SHA if replication is None else replication[1],
        **({"replication": True} if replication is not None else {}),
        "shots": shots,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("fresh", "root", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument(
        "--replication",
        nargs=2,
        metavar=("DISPATCH_STUDY", "SHA256"),
        help="Use a separately regenerated and pinned Dispatch comparison",
    )
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(args.output)
    result = study(args.fresh, args.root, args.replication)
    write(args.output, result)
    return int(any(not r["quality"]["passed"] for r in result["shots"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
