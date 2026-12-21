"""Replay both known Studio requests after the separate read-only stage audit.

    export PYTHONPATH=src
    R=output/delivery/studio1
    python -m experiments.studio_audit "$R" "$R-audits" --blender "${BLENDER:-blender}"
    python -m experiments.studio_record "$R" "$R-reviewed.json" --audits "$R-audits"

Default to all four routes. For a smaller paired study pass e.g. --routes native moving.
Replay requires a separate audit per delivery. It checks all saved witnesses and
decoded RGB without launching Blender. Audit and comparison are outside the clock.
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
    gear_reopen,
    interval_run,
    interval_stage,
    rapidbuild,
    studio_reopen,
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
    # wait4 accounts for reaped descendants on the measurement Mac. The
    # Window RUSAGE_CHILDREN delta already includes Blender and ffmpeg.
    # The outer Python driver's own RSS is outside the timed child tree.
    durations([movie["worker"]["cpu_s"]], movie["children_cpu_s"])
    durations(
        [
            stage["worker"]["cpu_s"],
            stage["driver_cpu_s"],
            movie["children_cpu_s"],
            movie["driver_cpu_s"],
        ],
        clock["cpu_s"],
    )
    require(
        max(stage["worker"]["peak_rss_bytes"], movie["worker"]["peak_rss_bytes"])
        <= clock["peak_rss_bytes"],
        "Worker peak exceeds process tree peak",
    )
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


def check_train(plan, measured):
    """A different valid train can satisfy the same ratio and envelope."""
    matches(measured, {k: plan[k] for k in ("goal", "module", "turns")})
    require(len(plan["wheels"]) == len(measured["wheels"]), "Measured wheel count")
    for spec, wheel in zip(plan["wheels"], measured["wheels"], strict=True):
        name = spec["id"]
        matches(wheel, {"id": name, "teeth": spec["teeth"]})
        require(
            gear_reopen.pair(wheel["center"])
            and math.dist(wheel["center"], spec["center"]) <= gear_reopen.XYZ_TOL,
            f"Measured {name} center",
        )
        for key in ("phase", "omega"):
            require(
                gear_reopen.number(wheel[key])
                and abs(wheel[key] - spec[key]) <= gear_reopen.ANGLE_TOL,
                f"Measured {name} {key}",
            )
        # Forge measures the ordered lower working ring at the full profile.
        require(
            len(spec["profile"]) == len(wheel["profile"])
            and all(
                gear_reopen.pair(p) and math.dist(p, q) <= gear_reopen.XYZ_TOL
                for p, q in zip(wheel["profile"], spec["profile"], strict=True)
            ),
            f"Measured {name} tooth profile",
        )


def check_build(root, shot, payload):
    design = root / "design"
    report = design / f"{shot}-report.json"
    source = alloy_control.inputs(design, shot)
    build = read(design / f"{shot}-receipt.json")
    plan = forge_design.read_plan(payload)
    measured, sha = forge_design.read_hashed(report.with_suffix(".measured.json"))
    require(sha == source["measured_sha256"], "Changed measurement")
    check_train(plan, measured)
    # Recompute inspection and continuous clearance on the measured wheels.
    expected = rapidbuild._verify(
        design / f"{shot}.json", report, payload, plan, source["project"], {}
    )
    matches(build, {**expected, "preset": "hero", "triangles": None})
    require(expected["sha256"][f"design/{shot}-report.measured.json"] == sha, "Changed train")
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


def recheck(root, row, audits=None):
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
    if audits is not None:
        folder = audits / f"{row['route']}-{row['shot']}"
        require(
            digest(folder / "receipt.json") == row["offline_audit_receipt"]
            and digest(folder / "report.json") == row["offline_audit"]["report_sha256"],
            "Changed offline stage evidence",
        )


def check_independent(rows):
    """Allow identical scene measurements and pixels, never shared delivery artifacts."""
    seen = set()
    for row in rows:
        ids = {
            key: row[key]
            for key in ("parent", "project", "build_receipt", "stage_receipt", "movie_receipt")
        }
        ids["delivery"] = row["clock"]["receipt"]
        ids["forge_audit"] = row["stage"]["job"]["audit_sha256"]
        if "offline_audit" in row:
            ids["offline_audit_receipt"] = row["offline_audit_receipt"]
            ids["offline_report"] = row["offline_audit"]["report_sha256"]
        for section in ("stage", "window"):
            for key in ("job_sha256", "worker_sha256"):
                ids[f"{section}_{key}"] = row[section][key]
        for label, sha in ids.items():
            require(sha not in seen, f"Reused {label} in {row['route']}-{row['shot']}")
            seen.add(sha)


def check_matrix(world, label):
    require(
        len(world) == 4
        and all(len(row) == 4 and all(map(gear_reopen.number, row)) for row in world)
        and world[3] == [0, 0, 0, 1],
        f"Bad {label} world matrix",
    )


def check_aim(world, location, target, label):
    """Derive the full -Z tracking basis independently, including local Y roll."""
    check_matrix(world, label)
    back = [a - b for a, b in zip(location, target, strict=True)]
    x, y, z = [v / math.hypot(*back) for v in back]
    radius = math.hypot(x, y)
    right = (-y / radius, x / radius, 0)
    up = (-x * z / radius, -y * z / radius, radius)
    for col, direction in enumerate((right, up, (x, y, z), location)):
        actual = [row[col] for row in world[:3]]
        require(math.dist(actual, direction) <= 1e-5, f"Wrong {label} transform")
    return [row[3] for row in world[:3]]


def check_motion(plan, movie, frames, bounds):
    """Test every project against the authored trajectory before comparing peers."""
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    wheels = {w["id"]: w for w in plan["wheels"]}
    for f, frame, exposure in zip(range(1, 97), frames, movie["writes"], strict=True):
        matches(frame, {"frame": f, "rgb_sha256": exposure["rgb_sha256"]})
        require(exposure["frame"] == f, "Wrong rendered frame")
        t = (f - 1) / 95
        eye, target, shift = interval_stage.camera_pose(f, width + 0.86)
        _, _, key, power = forge_stage.motion(t, width, "hero")
        position = check_aim(frame["camera"], eye, target, f"camera at {f}")
        light = check_aim(frame["key"], key, (0, 0, 0.10), f"key at {f}")
        require(
            gear_reopen.pair(frame["shift"]) and math.dist(frame["shift"], [shift, 0]) <= 1e-6,
            f"Wrong camera shift at {f}",
        )
        require(abs(frame["energy"] - power) <= 1e-5, f"Wrong key energy at {f}")
        require(frame["wheels"].keys() == wheels.keys(), "Wrong stage wheel inventory")
        for name, spec in wheels.items():
            wheel = frame["wheels"][name]
            check_matrix(wheel["world"], name)
            require(gear_reopen.number(wheel["angle"]), "Invalid unwrapped wheel angle")
            gear_reopen.check_pose(spec, f, wheel["angle"], wheel["world"])
        require(
            exposure["pose"]
            == {
                "eye": position,
                "key": [*light, frame["energy"]],
                "angle": frame["wheels"]["driver"]["angle"],
            },
            f"Reopened pose differs from rendered pose at {f}",
        )
        if bounds is not None:
            require(frame["bound"] == bounds[f - 1], f"Different projected support at {f}")


def validate_audit(root, movie, row, report):
    binding = studio_reopen.binding(root, movie)
    matches(report, {"binding": binding})
    matches(
        binding,
        {
            "delivery": row["clock"]["receipt"],
            **{
                k: row[k]
                for k in (
                    "build_receipt",
                    "stage_receipt",
                    "movie_receipt",
                    "parent",
                    "project",
                    "movie",
                )
            },
        },
    )
    settings = movie["settings"]
    matches(
        report,
        {
            "stage": {
                "name": interval_stage.STAGE,
                "parent": row["parent"],
                "plan": movie["job"]["scene_sha256"],
                "preset": "hero",
                "sky": list(interval_stage.SKY),
                "engine": "CYCLES",
                "size": [1920, 1080, 100],
                "fps": [24, 1.0],
                "timeline": [1, 96, 1],
                **{
                    k: settings[k]
                    for k in ("blender", "camera", "view", "look", "bounces", "meshes")
                },
            }
        },
    )
    plan = read(root / "design" / (row["shot"] + ".json"))
    bounds = read(root / "movie/plan.json")["bounds"]
    check_motion(plan, movie, report["frames"], bounds)
    # Crop and pixel hashes vary by route. Every evaluated transform and
    # projected bound, including the independently projected native film, must agree.
    motion = [{k: v for k, v in frame.items() if k != "rgb_sha256"} for frame in report["frames"]]
    payload = json.dumps(motion, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def audit_folder(audits, shot, route):
    folder = audits / f"{route}-{shot}"
    require(
        all((folder / name).is_file() for name in ("receipt.json", "report.json")),
        f"Missing offline stage audit for {folder.name}. Run experiments.studio_audit first.",
    )
    return folder


def audited(root, shot, route, audits):
    folder = audit_folder(audits, shot, route)
    movie, row, identity = inspect(root, shot, route)
    receipt, receipt_sha = forge_design.read_hashed(folder / "receipt.json")
    report, sha = forge_design.read_hashed(folder / "report.json")
    matches(receipt, {"report_sha256": sha, "delivery": row["clock"]["receipt"]})
    positive(receipt["wall_s"], receipt["cpu_s"], receipt["peak_rss_bytes"])
    motion = validate_audit(root, movie, row, report)
    matches(receipt, {"motion_sha256": motion})
    identity["motion_sha256"] = motion
    row["offline_audit"] = receipt
    row["offline_audit_receipt"] = receipt_sha
    return movie, row, identity


def compare_shot(root, shot, routes, audits=None):
    if audits is None:
        audits = root.with_name(root.name + "-audits")
    native = root / f"native-{shot}"
    control, reference, identity = audited(native, shot, "native", audits)
    rows = [reference]
    bounds = None
    for route in routes:
        if route == "native":
            continue
        dest = root / f"{route}-{shot}"
        movie, row, candidate = audited(dest, shot, route, audits)
        check_independent([*rows, row])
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
        recheck(native, reference, audits)
        recheck(dest, row, audits)
        row.update(result)
        rows.append(row)
        print(shot, route, row["clock"]["wall_s"], result["quality"]["defects"], flush=True)
    return {"identity": identity, "bounds": bounds, "arms": rows}


def study(root, routes=studio_run.ROUTES, audits=None):
    require(
        len(routes) == len(set(routes)) >= 2
        and "native" in routes
        and set(routes) <= set(studio_run.ROUTES),
        "Require native and distinct Studio candidates",
    )
    if audits is None:
        audits = root.with_name(root.name + "-audits")
    for shot in studio_run.SHOTS:
        for route in routes:
            audit_folder(audits, shot, route)
    shots = {name: compare_shot(root, name, routes, audits) for name in studio_run.SHOTS}
    check_independent([row for shot in shots.values() for row in shot["arms"]])
    return {
        "scope": "Known mechanical request through verified Interval movie before external review",
        "delivery_qualified": False,
        "offline_audit": "Separate read-only Blender reopen after the delivery clock",
        "shots": shots,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--audits", type=Path, help="Offline reports (default ROOT-audits)")
    parser.add_argument("--routes", nargs="+", choices=studio_run.ROUTES, default=studio_run.ROUTES)
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(args.output)
    write(args.output, study(args.root, args.routes, args.audits))


if __name__ == "__main__":
    main()
