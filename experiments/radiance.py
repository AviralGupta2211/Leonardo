"""Compare a full exposure edit against a retained scene-linear film sequence.

Consume a trusted, completed, moving tabletop Studio run. Source construction
is a prior sunk cost reported separately. Only capture includes cache writes.
"""

import argparse
import math
import time
from pathlib import Path
from statistics import fmean

from PIL import Image, ImageStat

from leonardo.blender.runner import locate_blender
from leonardo.evaluation import verify_png
from leonardo.studio.images import compare, observe
from leonardo.studio.runtime import Settings, cpu, launch, movie, preserve, read, sha, write

from .radiance_observe import verify
from .studio_evidence import _same, collect, verify_movie

HERE = Path(__file__).resolve().parent
MODES = ("capture", "full", "replay")


def ramp(count):
    """One stop of exposure change with zero velocity at the endpoints."""
    if type(count) is not int or count < 2:
        raise ValueError("Need at least two positions")
    return [t * t * (3 - 2 * t) - 0.5 for t in (n / (count - 1) for n in range(count))]


def _source(root):
    evidence = collect(root)
    run = evidence["run"]
    plan = run["plan"]
    if (
        run["status"] != "technical_pass"
        or plan["family"] != "tabletop"
        or not plan["moving_light"]
        or plan["camera"] == "locked"
    ):
        raise ValueError("Expected a passing moving daylight tabletop source")
    take = next(t for t in run["takes"] if t["take"] == run["selected"])
    cfg = Settings(**take["settings"])
    if cfg.ev != 0 or cfg.reuse:
        raise ValueError("Only ungraded native sources are supported")
    source = root / take["take"] / "shot.blend"
    if sha(source) != take["project"]:
        raise ValueError("Source changed after collection")
    return evidence, take, cfg, source


def _check_worker(worker, name, cfg, source_id, edit):
    if (
        worker["source_sha256"] != source_id
        or worker["frames"] != cfg.frames
        or worker["width"] != cfg.width
        or worker["height"] != cfg.width * 9 // 16
        or worker["mode"] != name
        or worker["device"] != cfg.device
        or worker["samples"] != cfg.samples
        or worker["traced_frames"] != (0 if name == "replay" else cfg.frames)
        or len(worker["exposures"]) != cfg.frames
        or any(
            type(actual) not in (int, float) or not math.isclose(actual, ev, abs_tol=1e-6)
            for actual, ev in zip(worker["exposures"], edit, strict=True)
        )
    ):
        raise ValueError("Inconsistent job")


def inspect(exe, project, folder, label):
    output = folder / f"{label}.json"
    launch(
        [
            *exe,
            str(project),
            "--python-exit-code",
            "1",
            "--python",
            str(HERE / "radiance_observe.py"),
            "--",
            str(output),
        ],
        folder / f"{label}.log",
    )
    return read(output)


def stage(exe, source, path, original, cfg, source_id, *, curve=None, cache=None):
    start, process = time.perf_counter(), cpu()
    path.mkdir()
    name = path.name
    edit = (
        [0.0] * cfg.frames if name == "capture" else (ramp(cfg.frames) if curve is None else curve)
    )
    job = path.parent / (name + "-job.json")
    write(
        job,
        {
            "mode": name,
            "root": str(path),
            "cache": str(path.parent / "capture" if cache is None else cache),
            "device": cfg.device,
            "exposures": edit,
        },
    )
    job_id = sha(job)
    launch(
        [
            *exe,
            str(source),
            "--python-exit-code",
            "1",
            "--python",
            str(HERE / "radiance_worker.py"),
            "--",
            str(job),
        ],
        path.parent / (name + ".log"),
    )
    worker_id = sha(path / "worker.json")
    worker = read(path / "worker.json")
    _check_worker(worker, name, cfg, source_id, edit)
    shot = path / "shot.blend"
    identity = sha(shot)
    observed = inspect(exe, shot, path, "observed")
    observer_id = sha(path / "observed.json")
    verify(original, observed, edit)
    if sha(shot) != identity or sha(source) != source_id:
        raise ValueError("Edited shot or original changed")
    frames = [sha(path / f"frames/frame_{i:04}.png") for i in range(1, cfg.frames + 1)]
    pixels = observe(path / "frames", cfg.frames, (cfg.width, cfg.width * 9 // 16))
    movie(path)
    movie_id = sha(path / "preview.mp4")
    encoded = verify_movie(path / "preview.mp4", cfg)
    result = {
        "curve": edit,
        "worker": worker,
        "worker_sha256": worker_id,
        "job_sha256": job_id,
        "protected": True,
        "project": identity,
        "observer": observer_id,
        "movie": encoded,
        "png_sha256": frames,
        "movie_sha256": movie_id,
        "pixels": pixels,
        "cache_bytes": sum(f.stat().st_size for f in (path / "linear").glob("*.exr")),
        "wall_s": time.perf_counter() - start,
        "cpu_s": cpu() - process,
    }
    write(path / "stage.json", result)
    return result


def qualify(rows, metrics):
    a, b = rows["full"], rows["replay"]
    keys = (
        "source_sha256",
        "width",
        "height",
        "frames",
        "version",
        "device_name",
        "device",
        "view_transform",
        "look",
        "gamma",
        "display_device",
        "samples",
        "engine",
    )
    for row in rows.values():
        if any(row["worker"][k] != a["worker"][k] for k in keys):
            raise ValueError("Worker settings differ")
    return (
        a["curve"] == b["curve"] == ramp(a["worker"]["frames"])
        and all(row["pixels"]["passed"] and row["protected"] for row in rows.values())
        and metrics["protocol_passed"]
    )


def _mean_code(path, size):
    _, pixels = verify_png(path, size)
    return ImageStat.Stat(Image.frombytes("RGB", size, pixels).convert("L")).mean[0]


def _response(out, count, size):
    """Test each edit against the same capture frame, even when both edits agree."""
    deltas = {"full": [], "replay": []}
    curve = ramp(count)
    for i, ev in enumerate(curve, 1):
        if ev == 0:
            continue
        frame = f"frames/frame_{i:04}.png"
        base = _mean_code(out / "capture" / frame, size)
        for mode, rows in deltas.items():
            delta = (_mean_code(out / mode / frame, size) - base) / 255
            rows.append((i, delta, delta / ev))

    # One display code at the half-stop endpoints. Scale down towards zero
    # so small edits may produce fractional-code changes in the frame mean.
    floor = 1 / 255 / max(map(abs, curve))
    checks = {}
    for mode, rows in deltas.items():
        frame, _, slope = min(rows, key=lambda row: row[2])
        checks[mode] = {
            "passed": slope >= floor,
            "nonzero_frames": len(rows),
            "first_delta_luma": rows[0][1],
            "last_delta_luma": rows[-1][1],
            "mean_abs_delta_luma": fmean(abs(delta) for _, delta, _ in rows),
            "min_delta_luma_per_ev": slope,
            "required_delta_luma_per_ev": floor,
            "worst_frame": frame,
        }
    return checks


def _check_file(path, digest):
    if not path.stat().st_size or sha(path) != digest:
        raise ValueError(f"Changed artifact: {path.name}")


def _sequence(folder, suffix, count, hashes):
    names = [f"frame_{i:04}.{suffix}" for i in range(1, count + 1)]
    actual = {p.name for p in folder.glob("*") if p.suffix.lower() == "." + suffix}
    if actual != set(names) or not isinstance(hashes, list) or len(hashes) != count:
        raise ValueError(f"Unexpected {suffix} sequence")
    for name, digest in zip(names, hashes, strict=True):
        _check_file(folder / name, digest)
    return sum((folder / name).stat().st_size for name in names)


def _retained(root, out, result, evidence, cfg):
    """Check the retained bytes after the last pixel comparison."""
    rows = result["stages"]
    if set(rows) != set(MODES):
        raise ValueError("Incomplete stages")
    # Earlier summaries embedded the stage and worker records, but lacked
    # separate hashes for those JSON files and the source observation.
    seals = {"original_sha256", "stage_sha256", "exposure_response"}
    legacy = not (result.keys() & seals)
    if not legacy and not seals <= result.keys():
        raise ValueError("Incomplete integrity record")
    original_id = sha(out / "original.json")
    if not legacy and original_id != result["original_sha256"]:
        raise ValueError("Changed original observation")
    original = read(out / "original.json")
    if any(original["exposures"]) or original["exposure_keys"]:
        raise ValueError("Source was already graded")
    checks = {}
    for mode in MODES:
        path, row = out / mode, rows[mode]
        worker = row["worker"]
        edit = [0.0] * cfg.frames if mode == "capture" else ramp(cfg.frames)
        _check_worker(worker, mode, cfg, result["source"], edit)
        if (
            not _same(read(path / "stage.json"), row)
            or not _same(read(path / "worker.json"), worker)
            or not _same(row["curve"], edit)
            or row["protected"] is not True
        ):
            raise ValueError(f"Inconsistent {mode} records")
        stage_id = sha(path / "stage.json")
        job = out / f"{mode}-job.json"
        if legacy:
            if row.keys() & {"job_sha256", "worker_sha256"}:
                raise ValueError("Missing summary hashes")
            # A historical run may have moved. Never follow its job paths.
            if job.exists():
                saved = read(job)
                if (
                    saved["mode"] != mode
                    or saved["device"] != cfg.device
                    or not _same(saved["exposures"], edit)
                    or Path(saved["root"]).name != mode
                    or Path(saved["cache"]) != Path(saved["root"]).parent / "capture"
                ):
                    raise ValueError(f"Inconsistent {mode} job")
        else:
            if stage_id != result["stage_sha256"][mode]:
                raise ValueError(f"Changed {mode} stage")
            _check_file(path / "worker.json", row["worker_sha256"])
            _check_file(job, row["job_sha256"])
        _check_file(path / "shot.blend", row["project"])
        _check_file(path / "preview.mp4", row["movie_sha256"])
        _check_file(path / "observed.json", row["observer"])
        verify(original, read(path / "observed.json"), edit)
        _sequence(path / "frames", "png", cfg.frames, row["png_sha256"])
        count = cfg.frames if mode == "capture" else 0
        hashes = worker.get("linear_sha256", [])
        cache_bytes = _sequence(path / "linear", "exr", count, hashes)
        if cache_bytes != row["cache_bytes"]:
            raise ValueError("Inconsistent cache size")
        checks[mode] = {
            "stage_sha256": stage_id,
            "protected": True,
            "png_frames": cfg.frames,
            "exr_frames": count,
            "cache_bytes": cache_bytes,
        }
    _check_file(root / "report.json", evidence["report_sha256"])
    for take in evidence["run"]["takes"]:
        preserve(root / take["take"], take)
    return {
        "source_preserved": True,
        "source_report_sha256": evidence["report_sha256"],
        "original_sha256": original_id,
        "original_hash_recorded": not legacy,
        "stages": checks,
    }


def _comparison(out, cfg, rows):
    size = cfg.width, cfg.width * 9 // 16
    metrics = compare(out / "full/frames", out / "replay/frames", cfg.frames, size)
    return {
        "comparison": metrics,
        "identical_png_files": sum(
            a == b
            for a, b in zip(rows["full"]["png_sha256"], rows["replay"]["png_sha256"], strict=True)
        ),
        "exposure_response": _response(out, cfg.frames, size),
    }


def _passed(rows, comparison):
    return qualify(rows, comparison["comparison"]) and all(
        check["passed"] for check in comparison["exposure_response"].values()
    )


def recheck(root, out, result):
    """Audit a completed run on the host without altering the saved evidence.

    Legacy original observations are checked against all three hashed reopens.
    Their returned digest identifies the bytes available at audit time.
    """
    root, out = Path(root), Path(out)
    evidence, take, cfg, _ = _source(root)
    if (
        result["source"] != take["project"]
        or result["source_evidence"] != take["evidence"]
        or result["source_run_s"] != evidence["run"]["elapsed_s"]
        or result["source_preserved"] is not True
        or result["status"] != "technical_pass"
        or result["active"] is not None
        or result["order"] not in (list(MODES), ["capture", "replay", "full"])
        or result["human_edits_inside_loop"] != 0
        or "error" in result
        or "failed_stage" in result
    ):
        raise ValueError("Invalid source or incomplete experiment")
    rows = result["stages"]
    elapsed = [result["setup_s"], result["comparison_s"], *(r["wall_s"] for r in rows.values())]
    times = [*elapsed, result["total_s"], result["cpu_s"], *(r["cpu_s"] for r in rows.values())]
    if any(type(s) not in (int, float) or not math.isfinite(s) or s < 0 for s in times) or (
        math.fsum(elapsed) > result["total_s"]
    ):
        raise ValueError("Inconsistent elapsed time")
    size = cfg.width, cfg.width * 9 // 16
    pixels = {}
    for mode in MODES:
        path = out / mode
        pixels[mode] = observe(path / "frames", cfg.frames, size)
        if not _same(pixels[mode], rows[mode]["pixels"]):
            raise ValueError(f"Inconsistent {mode} pixel metrics")
        if not _same(verify_movie(path / "preview.mp4", cfg), rows[mode]["movie"]):
            raise ValueError(f"Inconsistent {mode} movie metadata")
    comparison = _comparison(out, cfg, rows)
    checks = _retained(root, out, result, evidence, cfg)
    for mode in MODES:
        checks["stages"][mode].update(pixels=pixels[mode], movie_verified=True)
    for key, value in comparison.items():
        if key == "exposure_response" and not checks["original_hash_recorded"]:
            continue
        if not _same(value, result[key]):
            raise ValueError(f"Inconsistent {key}")
    if not _passed(rows, comparison):
        raise ValueError("Failed independent qualification")
    return {"passed": True, "source": take["project"], **checks, **comparison}


def experiment(root, out, *, reverse=False, blender=None):
    start, process = time.perf_counter(), cpu()
    root, out = Path(root).resolve(), Path(out).resolve()
    out.mkdir(parents=True)
    stages = {}
    result = {
        "status": "error",
        "active": "setup",
        "stages": stages,
        "stage_sha256": {},
        "matched_quality": "unverified",
        "human_edits_inside_loop": 0,
    }
    before, before_cpu = start, process
    try:
        evidence, take, cfg, source = _source(root)
        source_id = take["project"]
        result.update(
            source=source_id,
            source_run_s=evidence["run"]["elapsed_s"],
            source_evidence=take["evidence"],
        )
        exe = [locate_blender(blender), "--background", "--factory-startup", "--disable-autoexec"]
        original = inspect(exe, source, out, "original")
        result["original_sha256"] = sha(out / "original.json")
        if any(original["exposures"]):
            raise ValueError("Source was already graded")
        result.update(setup_s=time.perf_counter() - start)
        order = ["capture", "replay", "full"] if reverse else ["capture", "full", "replay"]
        result["order"] = order
        for mode in order:
            print(mode, flush=True)
            result["active"] = mode
            before, before_cpu = time.perf_counter(), cpu()
            row = stage(exe, source, out / mode, original, cfg, source_id)
            result["stage_sha256"][mode] = sha(out / mode / "stage.json")
            stages[mode] = row
        result["active"] = "comparison"
        before, before_cpu = time.perf_counter(), cpu()
        result.update(_comparison(out, cfg, stages))
        result["source_preserved"] = sha(source) == source_id
        if not result["source_preserved"]:
            raise RuntimeError("Changed source")
        _retained(root, out, result, evidence, cfg)
        result.update(
            status="technical_pass" if _passed(stages, result) else "failed",
            active=None,
            comparison_s=time.perf_counter() - before,
        )
    except Exception as exc:
        result["error"] = type(exc).__name__
        result["failed_stage"] = {
            "name": result["active"],
            "wall_s": time.perf_counter() - before,
            "cpu_s": cpu() - before_cpu,
        }
        raise
    finally:
        result.update(total_s=time.perf_counter() - start, cpu_s=cpu() - process)
        write(out / "summary.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--blender")
    args = parser.parse_args()
    summary = experiment(args.source, args.out, reverse=args.reverse, blender=args.blender)
    print(summary["status"], summary["identical_png_files"])
    if summary["status"] != "technical_pass":
        raise SystemExit(3)
