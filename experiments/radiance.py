"""Compare a full exposure edit against a retained scene-linear film sequence.

Consume a trusted, completed, moving tabletop Studio run. Source construction
is a prior sunk cost reported separately. Only capture includes cache writes.
"""

import argparse
import time
from pathlib import Path

from leonardo.blender.runner import locate_blender
from leonardo.studio.images import compare, observe
from leonardo.studio.runtime import Settings, cpu, launch, movie, read, sha, write

from .radiance_observe import verify
from .studio_evidence import collect, verify_movie

HERE = Path(__file__).resolve().parent


def ramp(count):
    """One stop of exposure change with zero velocity at the endpoints."""
    if type(count) is not int or count < 2:
        raise ValueError("Need at least two positions")
    return [t * t * (3 - 2 * t) - 0.5 for t in (n / (count - 1) for n in range(count))]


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


def stage(exe, source, path, original, cfg, source_id):
    start, process = time.perf_counter(), cpu()
    path.mkdir()
    name = path.name
    edit = [0.0] * cfg.frames if name == "capture" else ramp(cfg.frames)
    job = path.parent / (name + "-job.json")
    write(
        job,
        {
            "mode": name,
            "root": str(path),
            "cache": str(path.parent / "capture"),
            "device": cfg.device,
            "exposures": edit,
        },
    )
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
    worker = read(path / "worker.json")
    if (
        worker["source_sha256"] != source_id
        or worker["frames"] != cfg.frames
        or worker["width"] != cfg.width
        or worker["height"] != cfg.width * 9 // 16
        or worker["mode"] != name
        or worker["device"] != cfg.device
        or worker["samples"] != cfg.samples
        or worker["traced_frames"] != (0 if name == "replay" else cfg.frames)
    ):
        raise ValueError("Inconsistent job")
    shot = path / "shot.blend"
    identity = sha(shot)
    observed = inspect(exe, shot, path, "observed")
    verify(original, observed, edit)
    if sha(shot) != identity or sha(source) != source_id:
        raise ValueError("Edited shot or original changed")
    pixels = observe(path / "frames", cfg.frames, (cfg.width, cfg.width * 9 // 16))
    movie(path)
    encoded = verify_movie(path / "preview.mp4", cfg)
    frames = [sha(path / f"frames/frame_{i:04}.png") for i in range(1, cfg.frames + 1)]
    result = {
        "curve": edit,
        "worker": worker,
        "protected": True,
        "project": identity,
        "observer": sha(path / "observed.json"),
        "movie": encoded,
        "png_sha256": frames,
        "movie_sha256": sha(path / "preview.mp4"),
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


def experiment(root, out, *, reverse=False, blender=None):
    start, process = time.perf_counter(), cpu()
    out = out.resolve()
    out.mkdir(parents=True)
    stages = {}
    result = {
        "status": "error",
        "stages": stages,
        "matched_quality": "unverified",
        "human_edits_inside_loop": 0,
    }
    try:
        run = collect(root)["run"]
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
        exe = [locate_blender(blender), "--background", "--factory-startup", "--disable-autoexec"]
        source = (root / take["take"] / "shot.blend").resolve()
        source_id = sha(source)
        result.update(
            source=source_id, source_run_s=run["elapsed_s"], source_evidence=take["evidence"]
        )
        original = inspect(exe, source, out, "original")
        if any(original["exposures"]):
            raise ValueError("Source was already graded")
        result.update(setup_s=time.perf_counter() - start)
        order = ["capture", "replay", "full"] if reverse else ["capture", "full", "replay"]
        result["order"] = order
        for mode in order:
            print(mode, flush=True)
            result["active"] = mode
            stages[mode] = stage(exe, source, out / mode, original, cfg, source_id)
        result["active"] = "comparison"
        before = time.perf_counter()
        metrics = compare(
            out / "full/frames", out / "replay/frames", cfg.frames, (cfg.width, cfg.width * 9 // 16)
        )
        result.update(
            comparison=metrics,
            identical_png_files=sum(
                a == b
                for a, b in zip(
                    stages["full"]["png_sha256"], stages["replay"]["png_sha256"], strict=True
                )
            ),
            comparison_s=time.perf_counter() - before,
            source_preserved=sha(source) == source_id,
        )
        if not result["source_preserved"]:
            raise RuntimeError("Changed source")
        result.update(
            active=None, status="technical_pass" if qualify(stages, metrics) else "failed"
        )
    except Exception as exc:
        result["error"] = type(exc).__name__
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
