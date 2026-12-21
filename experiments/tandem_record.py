"""Revalidate the Studio control set and score the fresh Tandem deliveries."""

import argparse
from pathlib import Path

from . import (
    dispatch_run,
    forge_design,
    prism_crop,
    studio_record,
    studio_reopen,
    studio_run,
    tandem_reopen,
    tandem_run,
    window_record,
    window_run,
)
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require


def inspect(root, shot):
    request, payload = dispatch_run.plan(shot)
    clock = read(root / "clock.json")
    delivery, sha = forge_design.read_hashed(root / "delivery.json")
    matches(clock, {"receipt": sha})
    matches(
        delivery,
        {
            "shot": shot,
            "request": request,
            "route": "tandem",
            "kernels": tandem_run.recipe(),
            **studio_run.bindings(root, shot),
        },
    )
    plan, build, stage, identity = studio_record.check_build(root, shot, payload)
    args = tandem_run.options(root, "blender")
    movie = prism_crop.checked(args.stage, args.dest, redecode=True)
    _, source = window_run.inputs(args.stage)
    matches(movie, {"job": prism_crop.make_job(source, args), "unique_rgb": 96})
    matches(movie["settings"], {"blender": stage["blender"]})
    matches(
        delivery,
        {
            "parent": stage["job"]["project"],
            "project": stage["derived"],
            "movie": movie["sink"]["movie_sha256"],
        },
    )
    window_record.costs(movie)
    studio_record.check_clock(clock, delivery, build, stage, movie)
    studio_record.check_poses(plan, movie["writes"])
    identity.update(
        builders=delivery["builders"],
        settings=movie["settings"],
        frames=movie["job"]["frames"],
        poses=[r["pose"] for r in movie["writes"]],
    )
    window = {k: v for k, v in movie.items() if k not in ("writes", "settings", "sink")}
    window["rgb_sha256"] = movie["sink"]["rgb_sha256"]
    window["archive"] = {k: v for k, v in movie["sink"].items() if not k.endswith("rgb_sha256")}
    window["rects"] = [r["rect"] for r in movie["writes"]]
    row = {**delivery, "clock": clock, "forge": build["timing"], "stage": stage, "window": window}
    return movie, row, identity


def exact_motion(original, candidate):
    # The two shots have different geometry planners. Compare the independently
    # reopened box witnesses and every scene transform before checking the hull.
    def motion(frames):
        return [{k: v for k, v in f.items() if k != "rgb_sha256"} for f in frames]

    require(
        len(original) == len(candidate) == 96 and motion(original) == motion(candidate),
        "Different evaluated poses or support",
    )


def check_report(arm, row, movie, folder, reference):
    report, sha = forge_design.read_hashed(folder / "report.json")
    support, receipt = forge_design.read_hashed(folder / "support.json")
    matches(
        support,
        {
            "geometry": movie["geometry"],
            "report": sha,
            "script": digest(Path(tandem_reopen.__file__)),
        },
    )
    # Each solve owns a different saved parent. All other stage fields must agree.
    expected_stage = {**reference["stage"], "parent": row["parent"]}
    matches(report, {"binding": studio_reopen.binding(arm, movie), "stage": expected_stage})
    matches(
        report["binding"],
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
    exact_motion(reference["frames"], report["frames"])
    plan = read(arm / "design" / (row["shot"] + ".json"))
    studio_record.check_motion(plan, movie, report["frames"], None)
    return {"support_sha256": receipt, "report_sha256": sha}


def compare(studio, root, shot, controls):
    native = studio / f"native-{shot}"
    arm = root / f"tandem-{shot}"
    audits = studio.with_name(studio.name + "-audits")
    folder = root.with_name(root.name + "-audits") / arm.name
    control, baseline, identity = studio_record.audited(native, shot, "native", audits)
    require(
        controls["arms"][0] == baseline and controls["identity"] == identity, "Changed controls"
    )
    raw = audits / native.name / "report.json"
    reference, sha = forge_design.read_hashed(raw)
    matches(baseline["offline_audit"], {"report_sha256": sha})
    movie, row, candidate = inspect(arm, shot)
    row["projection_audit"] = check_report(arm, row, movie, folder, reference)
    matches(candidate, {k: v for k, v in identity.items() if k != "motion_sha256"})
    studio_record.check_independent([*controls["arms"], row])
    row.update(
        window_record.compare(
            window_record.verified(native / "movie", control),
            window_record.verified(arm / "movie", movie),
            True,
        )
    )
    studio_record.recheck(arm, row)
    studio_record.recheck(native, baseline, audits)
    require(
        row["projection_audit"] == check_report(arm, row, movie, folder, reference), "Changed audit"
    )
    require(
        digest(arm / "movie/movie.mp4") == row["movie"]
        and digest(native / "movie/movie.mp4") == baseline["movie"],
        "Changed archive",
    )
    row["controls_s"] = {
        r["route"]: r["clock"]["wall_s"]
        for r in controls["arms"]
        if r["route"] == "native" or r["quality"]["passed"]
    }
    return row


def study(studio, root):
    controls = studio_record.study(studio)
    shots = {s: compare(studio, root, s, controls["shots"][s]) for s in studio_run.SHOTS}
    studio_record.check_independent(
        [*shots.values(), *(r for v in controls["shots"].values() for r in v["arms"])]
    )
    return {"scope": "Fresh two-shot development comparison before creative review", "shots": shots}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("studio", "root", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = study(args.studio, args.root)
    write(args.output, result)
    raise SystemExit(int(any(not r["quality"]["passed"] for r in result["shots"].values())))
