"""Replay both known Studio requests after timing. See studio_run for commands.

    python -m experiments.studio_record output/delivery/studio1 output/study.json

Default to all four routes. For a smaller paired study pass e.g. --routes native moving.
Every route needs its own complete build and movie for each request. Replay checks
recorded witnesses and decoded RGB, without launching Blender or reprojecting geometry.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path

from . import (
    alloy_control,
    dispatch_run,
    forge_design,
    forge_stage,
    interval_run,
    interval_stage,
    rapidbuild,
    studio_run,
    window_record,
    window_run,
)
from .alloy_record import positive
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require


def check_clock(clock, delivery, build, stage, movie):
    timing = build["timing"]
    parts = [timing[k] for k in ("stage_s", "audit_s", "inspect_s", "certify_s")]
    positive(*parts)
    require(timing["extract_s"] == 0, "Unexpected export time")
    durations([*parts, timing["extract_s"]], timing["wall_s"])
    phases = [
        delivery[k] for k in ("solve_s", "build_s", "stage_s", "render_archive_s", "readback_s")
    ]
    positive(*phases, clock["cpu_s"], clock["peak_rss_bytes"], clock["driver_peak_rss_native"])
    swap = (clock["swap_before"], clock["swap_after"])
    require(
        swap == (None, None) or all(isinstance(v, str) and v.strip() for v in swap),
        "Incomplete swap readings",
    )
    durations(phases, clock["wall_s"])
    durations([build["timing"]["wall_s"]], delivery["build_s"])
    for result, phase in ((stage, "stage_s"), (movie, "render_archive_s")):
        worker = result["worker"]
        positive(
            result["driver_cpu_s"], worker["cpu_s"], worker["peak_rss_bytes"], worker["wall_s"]
        )
        durations([worker["wall_s"]], result["wall_s"])
        durations([result["wall_s"]], delivery[phase])
    # Each still is processed serially by the host during the Blender worker
    # interval. Encoding overlaps that same interval. Never sum those clocks.
    durations(
        [r[k] for r in movie["writes"] for k in ("read_s", "finish_s")],
        movie["worker"]["wall_s"],
    )


def check_poses(plan, writes):
    """Also reject a common wrong trajectory across every independently saved file."""
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    driver = next(w for w in plan["wheels"] if w["id"] == "driver")
    for frame, row in zip(range(1, 97), writes, strict=True):
        pose = row["pose"]
        t = (frame - 1) / 95
        eye, _, _ = interval_stage.camera_pose(frame, width + 0.86)
        _, _, key, energy = forge_stage.motion(t, width, "hero")
        angle = driver["phase"] + t * driver["omega"]
        # Blender stores float32 keyframes. Cross-route comparisons below are exact.
        require(
            row["frame"] == frame
            and math.dist(eye, pose["eye"]) <= 1e-5
            and math.dist((*key, energy), pose["key"]) <= 1e-5
            and abs(pose["angle"] - angle) <= 1e-5,
            f"Unexpected Interval pose at frame {frame}",
        )


def check_build(root, shot, payload):
    design = root / "design"
    report = design / f"{shot}-report.json"
    source = alloy_control.inputs(design, shot)
    build = read(design / f"{shot}-receipt.json")
    plan = forge_design.read_plan(payload)
    # Recompute inspection and continuous clearance on the measured wheels.
    expected = rapidbuild._verify(
        design / f"{shot}.json", report, payload, plan, source["project"], {}
    )
    matches(build, {**expected, "preset": "hero", "triangles": None})
    require(not (root / f"export{shot}").exists(), "Unexpected export")

    stage, worker = interval_run._read_worker(root / "stage")
    matches(worker, {"job": {**source, "mode": "build"}})
    matches(stage, worker)
    require(
        worker["blender"].split()[0] == ".".join(map(str, build["blender"])),
        "Different Blender build",
    )
    # Compare the complete audit except for the validated per-save hash.
    # Its digest is the only other input to the stage that depends on that hash.
    audit = read(report)
    del audit["blend_sha256"]
    canonical = json.dumps(audit, allow_nan=False, sort_keys=True, separators=(",", ":"))
    normalized = {**worker, "job": dict(worker["job"])}
    del normalized["derived"], normalized["job"]["project"], normalized["job"]["audit_sha256"]
    identity = {
        "stage": normalized,
        "normalized_audit_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
    }
    return plan, build, stage, identity


def inspect(root, shot, route):
    request, payload = dispatch_run.plan(shot)
    args = studio_run.window_args(root, route, "blender")
    clock = read(root / "clock.json")
    delivery, sha = forge_design.read_hashed(root / "delivery.json")
    matches(clock, {"receipt": sha})
    matches(
        delivery,
        {"shot": shot, "route": route, "request": request, **studio_run.bindings(root, shot)},
    )
    plan, build, stage, identity = check_build(root, shot, payload)
    # audit calls window_run.checked, checks costs, and enforces the complete TGA job.
    movie, window = window_record.audit(args.stage, args.dest, shot, route, True)
    _, source = window_run.inputs(args.stage)
    matches(movie, {"job": window_run.make_job(source, args)})
    matches(movie["settings"], {"blender": stage["blender"]})
    matches(
        delivery,
        {
            "parent": stage["job"]["project"],
            "project": stage["derived"],
            "movie": movie["sink"]["movie_sha256"],
            "movie_receipt": window["receipt_sha256"],
        },
    )
    check_clock(clock, delivery, build, stage, movie)
    check_poses(plan, movie["writes"])
    identity.update(
        builders=delivery["builders"],
        settings=movie["settings"],
        frames=movie["job"]["frames"],
        poses=[r["pose"] for r in movie["writes"]],
    )
    row = {**delivery, "clock": clock, "forge": build["timing"], "stage": stage, "window": window}
    return movie, row, identity


def recheck(root, row):
    """Detect receipt or editable-project replacement during the offline decodes."""
    matches(row, studio_run.bindings(root, row["shot"]))
    matches(row["clock"], {"receipt": digest(root / "delivery.json")})
    require(read(root / "clock.json") == row["clock"], "Changed clock")
    matches(row["stage"]["job"], alloy_control.inputs(root / "design", row["shot"]))
    window_run.inputs(root / "stage")
    for name in ("job", "plan", "worker"):
        require(
            digest(root / "movie" / f"{name}.json") == row["window"][f"{name}_sha256"],
            "Changed Window evidence",
        )


def compare_shot(root, shot, routes):
    native = root / f"native-{shot}"
    control, reference, identity = inspect(native, shot, "native")
    rows = [reference]
    bounds = None
    for route in routes:
        if route == "native":
            continue
        dest = root / f"{route}-{shot}"
        movie, row, candidate = inspect(dest, shot, route)
        matches(candidate, identity)
        projected = read(dest / "movie/plan.json")["bounds"]
        if bounds is None:
            bounds = projected
        require(bounds == projected, "Different projected support")
        result = window_record.compare(
            window_record.verified(native / "movie", control),
            window_record.verified(dest / "movie", movie),
            True,
        )
        recheck(native, reference)
        recheck(dest, row)
        row.update(result)
        rows.append(row)
        print(shot, route, row["clock"]["wall_s"], result["quality"]["defects"], flush=True)
    return {"identity": identity, "bounds": bounds, "arms": rows}


def study(root, routes=studio_run.ROUTES):
    require(
        len(routes) == len(set(routes)) >= 2
        and "native" in routes
        and set(routes) <= set(studio_run.ROUTES),
        "Require native and distinct Studio candidates",
    )
    return {
        "scope": "Known mechanical request through verified Interval movie before external review",
        "delivery_qualified": False,
        "shots": {name: compare_shot(root, name, routes) for name in studio_run.SHOTS},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--routes", nargs="+", choices=studio_run.ROUTES, default=studio_run.ROUTES)
    args = parser.parse_args(argv)
    write(args.output, study(args.root, args.routes))


if __name__ == "__main__":
    main()
