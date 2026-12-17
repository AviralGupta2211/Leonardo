"""A bounded feedback controller. Only validated, versioned scalar edits can be learned."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import time
from dataclasses import asdict, replace
from pathlib import Path

from PIL import Image

from .blender.runner import locate_blender, run_blender
from .continuity import THRESHOLD, inspect_motion
from .evaluation import ArtifactError, verify_png
from .horizon import seam
from .learning.repair_memory import RepairMemory
from .photometry import measure_frames
from .repair import (
    CATEGORIES,
    CONTRACT,
    EDGE,
    GAP,
    LUMA,
    MAX_SEAM,
    MAX_WHITE,
    MIN_HEIGHT,
    bundle,
    calibration,
    decision,
    propose,
    summarize,
)
from .schemas import ScenePlan


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write(path, record):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def cpu():
    import os

    times = os.times()
    return times.user + times.system + times.children_user + times.children_system


def observe(path, manifest):
    """Re-evaluate the saved project and its PNGs without passing the plan."""
    project = Path(manifest["blend_file"])
    measure = Path(__file__).with_name("blender") / "measure.py"
    geometry = path / "geometry.json"
    start = time.perf_counter()
    with (path / "observer.log").open("x") as log:
        result = subprocess.run(
            [
                manifest["blender_executable"],
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                str(project),
                "--python-exit-code",
                "1",
                "--python",
                str(measure),
                "--",
                str(geometry),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=240,
            check=False,
        )
    if result.returncode or not geometry.is_file():
        raise RuntimeError(f"Geometry observer failed. See {path / 'observer.log'}")
    data = json.loads(geometry.read_text())
    rows = data["frames"]
    count = manifest["artifact_integrity"]["frame_count"]
    stats, photos, peaks = evaluate_frames(path / "frames", rows, count)
    write(path / "photometry.json", photos)
    write(path / "motion.json", peaks)
    return stats, data, time.perf_counter() - start


def evaluate_frames(folder, rows, count):
    """Backend-neutral observer for numbered RGB(A) PNGs and measured frame records."""
    folder = Path(folder)
    expected = [f"frame_{i:04d}.png" for i in range(1, count + 1)]
    if count < 2 or [r.get("frame") for r in rows] != list(range(1, count + 1)):
        raise ArtifactError("Incomplete geometry evidence")
    if sorted(p.name for p in folder.glob("frame_*.png")) != sorted(expected):
        raise ArtifactError("Incomplete image sequence")
    size = previous = None
    frozen = 0
    for name, row in zip(expected, rows, strict=True):
        try:
            size, pixels = verify_png(folder / name, size)
        except (SyntaxError, ValueError, OSError, Image.DecompressionBombError) as exc:
            raise ArtifactError(f"Invalid image {name}") from exc
        if previous != pixels:
            origin = row["bbox"]
        elif not frozen and any(
            abs(a - b) * extent > 1
            for a, b, extent in zip(origin, row["bbox"], size * 2, strict=True)
        ):
            frozen = row["frame"]
        previous = pixels
    photos = measure_frames(folder, {r["frame"]: r["bbox"] for r in rows})
    for photo in photos:
        photo["seam"] = seam(folder / f"frame_{photo['frame']:04d}.png")
    peaks = inspect_motion(folder, rows)
    stats = replace(summarize(rows, photos), frozen_at=frozen)
    if peaks:
        peak = max(peaks, key=lambda p: abs(p["projected_shift"]))
        stats = replace(
            stats,
            jump=peak["projected_shift"],
            jump_frame=peak["frame"],
            jump_confirmed=peak["confirmed"],
        )
    return stats, photos, peaks


def take(plan, root, index, exe):
    start = time.perf_counter()
    t_cpu = cpu()
    path = root / f"take-{index:02d}"
    manifest = run_blender(plan, path, blender=exe)
    stats, geo, inspection = observe(path, manifest)
    count = len(geo["frames"])
    files = [
        path / "scene-plan.json",
        Path(manifest["blend_file"]),
        path / "geometry.json",
        path / "photometry.json",
        path / "motion.json",
        *sorted((path / "frames").glob("frame_*.png")),
    ]
    if manifest.get("video_file"):
        files.append(Path(manifest["video_file"]))
    sums = {str(file.relative_to(path)): digest(file) for file in files}
    write(path / "checksums.json", sums)
    record = {
        "id": path.name,
        "plan": manifest["plan_sha256"],
        "project": manifest["project_sha256"],
        "hashes": digest(path / "checksums.json"),
        "blender": geo["version"],
        "engine": plan.render.engine,
        "lens_mm": geo["lens_mm"],
        "exposure_ev": manifest["reopened"]["exposure_ev"],
        "measurements": asdict(stats),
        "defects": stats.defects(),
        "cost": {
            "wall_s": round(time.perf_counter() - start, 4),
            "cpu_s": round(cpu() - t_cpu, 4),
            "render_process_s": manifest["render_seconds"],
            "observer_s": round(inspection, 4),
            "frames": count,
            "pixel_samples": count * plan.render.width * plan.render.height * plan.render.samples,
        },
    }
    return stats, record


def validate_take(root, record):
    folder = root / record["id"]
    path = folder / "checksums.json"
    if digest(path) != record["hashes"] or any(
        digest(folder / name) != expected for name, expected in json.loads(path.read_text()).items()
    ):
        raise RuntimeError(f"Take mutated: {folder.name}")


def improve(
    plan: ScenePlan,
    output: Path,
    *,
    memory: Path | None = None,
    limit: int = 6,
    blender: str | None = None,
    use_memory: bool = True,
    learn: bool = True,
    batch: bool = True,
    refine: bool = True,
):
    """Keep each candidate, compare with the incumbent, and promote on final validation."""
    started = time.perf_counter()
    t_cpu = cpu()
    plan.validate()
    if not 0 <= limit <= 12:
        raise ValueError("Choose a repair limit from 0 to 12")
    if not {"torso", "foot_L", "foot_R", "visor"} <= {p.name for p in plan.components}:
        raise ValueError("This observer requires the First Light robot")
    root = Path(output).expanduser().resolve()
    if root.exists():
        raise ValueError("Choose a new output directory")
    exe = locate_blender(blender)
    root.mkdir(parents=True)
    # A cold run must never write into the training ledger.
    db = RepairMemory(memory if memory and use_memory else root / "repair.sqlite3")
    if not use_memory:
        learn = False

    def attempt(candidate, index):
        try:
            return take(candidate, root, index, exe)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            report.update(
                status="error",
                failure={
                    "index": index,
                    "kind": type(exc).__name__,
                    "code": getattr(exc, "code", "execution"),
                },
                totals={
                    "elapsed_s": round(time.perf_counter() - started, 4),
                    "cpu_s": round(cpu() - t_cpu, 4),
                },
            )
            write(root / "report.json", report)
            for prior_take in report["takes"]:
                validate_take(root, prior_take)
            raise

    report = {
        "categories": CATEGORIES,
        "contract": CONTRACT,
        "takes": [],
        "selected": None,
        "status": "starting",
    }
    context = f"{CONTRACT}/{plan.render.engine}/AgX"
    start_read, base = attempt(plan, 0)
    report = {
        "contract": context,
        "render": asdict(plan.render),
        "limits": {
            "world_gap": GAP,
            "min_margin": EDGE,
            "min_height": MIN_HEIGHT,
            "median_p95": LUMA,
            "max_white_fraction": MAX_WHITE,
            "seam_trigger": MAX_SEAM,
            "abrupt_horizontal_motion": THRESHOLD,
            "edits": limit,
        },
        "takes": [base],
        "selected": base["id"],
        "memory_enabled": use_memory,
        "learning_enabled": learn,
        "audit_version": 3,
        "categories": CATEGORIES,
        "combined_edits_enabled": batch,
        "status": "in_progress",
        "human_edits_inside_loop": 0,
    }
    current = plan
    read = start_read
    incumbent = base
    write(root / "report.json", report)
    print(base["id"], base["defects"], flush=True)
    attempts = {}
    sweep_retries = set()
    learned = []
    spent = 0
    if limit and use_memory and batch:
        joint, edits = bundle(plan, read, lambda skill: db.recall(skill, context))
        if edits:
            new, row = attempt(joint, 1)
            spent = 1
            # No partial acceptance or skill attribution from coupled edits.
            passed = not new.defects()
            row.update(
                parent=base["id"],
                proposal={
                    "skill": "batch",
                    "source": "memory",
                    "edits": [asdict(a) for a in edits],
                },
                accepted=passed,
                reason="all checks passed" if passed else "batch outside tolerance",
            )
            report["takes"].append(row)
            if refine and not passed and spent < limit and new.defects() == ["exposure"]:
                # A rejected candidate is never the incumbent. Use its measured
                # residual to propose one complete replacement, then recheck it.
                prior = db.recall("exposure", context)
                correction = propose(joint, new, "exposure", prior)
                if correction and abs(correction.change) <= 1.0:
                    refined = correction.apply(joint)
                    revised, trial = attempt(refined, 2)
                    spent = 2
                    passed = not revised.defects()
                    trial.update(
                        parent=row["id"],
                        incumbent=base["id"],
                        proposal=asdict(correction),
                        accepted=passed,
                        reason="verified residual correction" if passed else "retry separately",
                    )
                    report["takes"].append(trial)
                    if passed:
                        new, row, joint = revised, trial, refined
            if passed:
                read, incumbent, current = new, row, joint
                report["selected"] = row["id"]
            write(root / "report.json", report)
    for i in range(1 + spent, limit + 1):
        if not read.defects():
            break
        skill = read.defects()[0]
        key = (incumbent["plan"], skill)
        retry = attempts.get(key, 0)
        if retry >= 2:
            report["reason"] = "Backtracking did not resolve the conflict"
            break
        compound = batch and key in sweep_retries
        prior = db.recall(skill, context) if use_memory and (not retry or compound) else None
        action = propose(current, read, skill, prior, 1.0 if compound else 0.5**retry)
        if action is None and prior is not None:
            action = propose(current, read, skill)
        if action is None:
            report["reason"] = f"No safe {skill} adjustment in the allowed controls"
            break
        candidate = action.apply(current)
        if compound:
            candidate = replace(candidate, studio_sweep=True)
        new, row = attempt(candidate, i)
        if compound:
            row["companion_edit"] = "studio_sweep"
        accepted, reason = decision(read, new, action)
        row.update(
            parent=incumbent["id"], proposal=asdict(action), accepted=accepted, reason=reason
        )
        report["takes"].append(row)
        coefficient = calibration(read, new, action)
        converged = (
            accepted and not compound and skill not in new.defects() and math.isfinite(coefficient)
        )
        # Keep the empirical response as a hypothesis. The only reusable
        # coefficient is the exact parameter that drove a successful full step.
        row["observed_response"] = coefficient
        learned.append((row, action.parameter, converged and (retry == 0)))
        if accepted:
            current, read, incumbent = candidate, new, row
            report["selected"] = row["id"]
        else:
            attempts[key] = retry + 1
            if reason == "new horizon defect" and not current.studio_sweep:
                sweep_retries.add(key)
        write(root / "report.json", report)
        print(row["id"], skill, action.source, accepted, row["defects"], flush=True)
    for row in report["takes"]:
        validate_take(root, row)
    success = not read.defects()
    if not success and "reason" not in report:
        report["reason"] = "Edit budget exhausted"
    for row, coefficient, converged in learned:
        skill = row["proposal"]["skill"]
        promoted = success and converged and coefficient > 0 and learn
        if not learn:
            continue
        db.record(
            skill=skill,
            context=context,
            parameter=coefficient,
            accepted=promoted,
            evidence=row["hashes"],
            seconds=row["cost"]["wall_s"],
        )
        row["skill_evidence"] = {"promoted": promoted, "coefficient": coefficient}
    report.update(
        status="passed" if success else "unresolved",
        preserved=True,
        baseline_defects=start_read.defects(),
        remaining=read.defects(),
        totals={
            "elapsed_s": round(time.perf_counter() - started, 4),
            "cpu_s": round(cpu() - t_cpu, 4),
            **{
                key: round(sum(t["cost"][key] for t in report["takes"]), 4)
                for key in ("render_process_s", "observer_s", "frames", "pixel_samples")
            },
        },
    )
    write(root / "report.json", report)
    return report
