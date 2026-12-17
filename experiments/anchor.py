"""Compare two selected Studio takes against five native Cycles stills.

    python -m experiments.anchor REF_RUN CANDIDATE_RUN OUT --device METAL --samples 64

Run serially. OUT/anchor.json records separate verification, Blender and comparison
costs. CPU includes waited children. The sparse transitions skip intervening frames
and cannot establish full-sequence quality or a speedup.
"""

import argparse
import json
import math
import shutil
import sys
import time
from dataclasses import asdict, replace
from itertools import pairwise
from pathlib import Path

FRAMES = (1, 25, 49, 73, 96)


def _name(frame):
    return f"frame_{frame:04d}.png"


def _render(bpy, out, job):
    """Blender interpreter only. Keep the saved rig, keys and color processing."""
    scene = bpy.context.scene
    render, cycles = scene.render, scene.cycles
    if (
        Path(bpy.data.filepath).resolve() != out / "shot.blend"
        or bpy.app.version_string != job["version"]
        or scene.get("plan_sha256") != job["plan_sha256"]
        or (scene.frame_start, scene.frame_end, scene.frame_step) != (1, job["count"], 1)
        or render.fps / render.fps_base != 24
        or render.engine != "CYCLES"
        or cycles.samples != job["original_samples"]
        or cycles.device != ("GPU" if job["device"] == "METAL" else "CPU")
        or scene.use_nodes  # Studio has no compositor file outputs.
    ):
        raise ValueError("Loaded project disagrees with the selected Studio take")

    device = "CPU"
    if job["device"] == "METAL":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        for entry in prefs.devices:
            entry.use = entry.type == "METAL"
        device = ", ".join(entry.name for entry in prefs.devices if entry.use)
    if not device or device != job["device_name"]:
        raise ValueError("Requested render device unavailable or different from Studio")

    cycles.samples = job["samples"]
    bpy.context.view_layer.samples = 0  # Use the scene sample count.
    start, process = time.perf_counter(), time.process_time()
    rendered = []
    for frame in FRAMES:
        scene.frame_set(frame)
        if (
            scene.frame_current != frame
            or [render.resolution_x, render.resolution_y] != job["size"]
            or render.resolution_percentage != 100
            or render.use_border
            or (render.image_settings.file_format, render.image_settings.color_mode)
            != ("PNG", "RGB")
            or not math.isclose(scene.view_settings.exposure, job["ev"], abs_tol=1e-5)
            or cycles.samples != job["samples"]
            or cycles.use_adaptive_sampling
            or cycles.time_limit
        ):
            raise ValueError(f"Unexpected render settings at frame {frame}")
        path = out / "frames" / _name(frame)
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        render.filepath = str(path)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"} or not path.is_file():
            raise RuntimeError(f"Could not render frame {frame}")
        rendered.append(scene.frame_current)
    return {
        "frames": rendered,
        "samples": cycles.samples,
        "size": [render.resolution_x, render.resolution_y],
        "device_name": device,
        "version": bpy.app.version_string,
        "render_s": time.perf_counter() - start,
        "render_cpu_s": time.process_time() - process,
    }


def _same(a, b):
    # Reject JSON booleans masquerading as numeric settings.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(
        b, sort_keys=True, allow_nan=False
    )


def _take(folder, item, plan):
    from experiments.studio_evidence import _verify_geometry
    from leonardo.evaluation import inspect_render
    from leonardo.studio.runtime import Settings, preserve, read
    from leonardo.studio.sensor import validate_reuse

    cfg = Settings(**item["settings"])
    cfg.check()
    # Studio runs predating sensor reuse have no reuse field.
    settings = item["settings"]
    if (
        not _same({"reuse": False, **settings}, asdict(cfg))
        or not _same(read(folder / "settings.json"), settings)
        or type(cfg.ev) is bool
        or type(cfg.framing) is bool
        or cfg.frames < FRAMES[-1]
    ):
        raise ValueError("Incomplete settings or timeline shorter than 96 frames")

    manifest = read(folder / "checksums.json")
    names = {_name(n) for n in range(1, cfg.frames + 1)}
    expected = {
        "plan.json",
        "settings.json",
        "shot.blend",
        "render.json",
        "geometry.json",
        "pixels.json",
        "preview.mp4",
        *(f"frames/{name}" for name in names),
    }
    if cfg.reuse:
        validate_reuse(plan)
        expected.add("plate.png")
    if (
        set(manifest) != expected
        or folder.is_symlink()
        or (folder / "frames").is_symlink()
        or any((folder / name).is_symlink() for name in [*expected, "checksums.json"])
        or names != {p.name for p in (folder / "frames").iterdir() if p.suffix.lower() == ".png"}
    ):
        raise ValueError("Unexpected Studio manifest or timeline")
    preserve(folder, item)
    render = read(folder / "render.json")
    geometry = read(folder / "geometry.json")
    if (
        geometry.get("passed") is not True
        or not _same(geometry.get("render_samples"), cfg.samples)
        or not _same(read(folder / "plan.json"), plan)
        or not _same(render, item["render"])
        or item["project"] != manifest["shot.blend"]
        or render["plan_sha256"] != manifest["plan.json"]
        or render["engine"] != "CYCLES"
        or not _same(render["samples"], cfg.samples)
        or not all(isinstance(render[k], str) and render[k].strip() for k in ("device", "version"))
        or (render["device"] == "CPU") != (cfg.device == "CPU")
        or not isinstance(render["assets"], dict)
        or bool(render["assets"]) != (cfg.assets == "hybrid")
        or (render.get("sensor") is not None) != cfg.reuse
        or not inspect_render(
            folder, cfg.frames, size=(cfg.width, cfg.width * 9 // 16), blend_name="shot.blend"
        ).passed
    ):
        raise ValueError("Studio artifacts disagree with the reported take")
    try:
        _verify_geometry(geometry, plan, render, cfg, plan.get("count"))
    except (TypeError, KeyError, IndexError) as err:
        raise ValueError("Invalid reopened geometry") from err
    return cfg, manifest


def _source(root):
    from leonardo.studio.language import validate
    from leonardo.studio.runtime import read, sha

    path = root / "report.json"
    digest = sha(path)
    report = read(path)
    plan = validate(report["plan"])
    takes = report["takes"]
    if (
        "error" in report
        or not 1 <= len(takes) <= 5
        or {p.name for p in root.glob("take-*")} != {f"take-{i:02}" for i in range(len(takes))}
    ):
        raise ValueError("Incomplete Studio run")
    selected = None
    for i, item in enumerate(takes):
        defects = set(item["defects"])
        passed = not defects
        accepted = selected is None or defects < set(selected["defects"])
        if (
            item["take"] != f"take-{i:02}"
            or item["accepted"] is not accepted
            or item["technical_pass"] is not passed
            or (i and (takes[i - 1]["technical_pass"] or not takes[i - 1]["accepted"]))
        ):
            raise ValueError("Invalid take history")
        cfg, manifest = _take(root / item["take"], item, plan)
        if item["accepted"]:
            selected = item
            settings, hashes = cfg, manifest
    if (
        not selected
        or report["selected"] != selected["take"]
        or report["status"] != ("technical_pass" if selected["technical_pass"] else "unresolved")
    ):
        raise ValueError("Invalid Studio selection or status")
    return {
        "report_sha256": digest,
        "status": report["status"],
        "selected": selected["take"],
        "settings": asdict(settings),
        "render": selected["render"],
        "manifest_sha256": selected["evidence"],
        "manifest": hashes,
    }, report


def _copy(source, target, expected):
    from leonardo.studio.runtime import sha

    with source.open("rb") as src, target.open("xb") as dest:
        shutil.copyfileobj(src, dest)
    if sha(target) != expected:
        raise ValueError(f"Copy checksum mismatch for {source.name}")


def _metrics(reference, original, size):
    from leonardo.studio.images import compare

    result = compare(reference, original, len(FRAMES), size)
    worst = result.pop("worst_frames")
    end = worst.pop("max_temporal_mae")
    temporal = {
        "transitions": [list(pair) for pair in pairwise(FRAMES)],
        "worst_transition": list(FRAMES[end - 2 : end]),
        "mean_temporal_mae": result.pop("mean_temporal_mae"),
        "max_temporal_mae": result.pop("max_temporal_mae"),
        "threshold": result["thresholds"].pop("max_temporal_mae"),
    }
    temporal["passed"] = "max_temporal_mae" not in result["defects"]
    result["defects"] = [k for k in result["defects"] if k != "max_temporal_mae"]
    result["passed"] = not result["defects"]
    # compare's overall worst frame can be a transition, even when all checks pass.
    overall = FRAMES[result.pop("worst_frame") - 1]
    result["worst_frames"] = {key: FRAMES[n - 1] for key, n in worst.items()}
    return {"still": result, "sparse_temporal": temporal, "worst_frame": overall}


def _prepare(roots, device, samples):
    from leonardo.studio.runtime import Settings

    Settings(samples=samples, device=device).check()
    sources, reports = {}, {}
    for label, root in roots.items():
        sources[label], reports[label] = _source(root)
    first, second = sources.values()
    cfg = Settings(**first["settings"])
    other = Settings(**second["settings"])
    render = first["render"]
    if (
        not _same(reports["reference"]["plan"], reports["candidate"]["plan"])
        or cfg != replace(other, samples=cfg.samples, reuse=cfg.reuse)
        or device != cfg.device
        or any(render[k] != second["render"][k] for k in ("engine", "version", "device", "assets"))
    ):
        raise ValueError("Incompatible plans, settings, devices or resources")

    size = (cfg.width, cfg.width * 9 // 16)
    job = {
        "frames": list(FRAMES),
        "size": list(size),
        "count": cfg.frames,
        "ev": cfg.ev,
        "plan_sha256": render["plan_sha256"],
        "version": render["version"],
        "device": device,
        "device_name": render["device"],
        "original_samples": cfg.samples,
        "samples": samples,
    }
    return sources, reports, job


def _compare(out, roots, sources, size):
    from leonardo.studio.runtime import sha

    scratch = out / "scratch"
    folders = {"anchor": out, **{k: p / sources[k]["selected"] for k, p in roots.items()}}
    scratch.mkdir()
    for label in folders:
        (scratch / label).mkdir()
    evidence = []
    for index, frame in enumerate(FRAMES, 1):
        hashes = {}
        for label, folder in folders.items():
            name = f"frames/{_name(frame)}"
            path = folder / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("Expected a regular frame")
            hashes[label] = sha(path) if label == "anchor" else sources[label]["manifest"][name]
            _copy(path, scratch / label / _name(index), hashes[label])
        evidence.append({"frame": frame, "scratch_frame": index, "sha256": hashes})
    comparisons = {k: _metrics(scratch / "anchor", scratch / k, size) for k in roots}
    return comparisons, evidence


def _verify(out, roots, sources, reports, evidence):
    from leonardo.studio.runtime import preserve, sha

    scratch = out / "scratch"
    for row in evidence:
        for label, digest in row["sha256"].items():
            if sha(scratch / label / _name(row["scratch_frame"])) != digest:
                raise ValueError("Comparison copy changed during evaluation")
        if sha(out / "frames" / _name(row["frame"])) != row["sha256"]["anchor"]:
            raise ValueError("Anchor frame changed during evaluation")
    for label, root in roots.items():
        if sha(root / "report.json") != sources[label]["report_sha256"]:
            raise ValueError("Studio report changed during comparison")
        for item in reports[label]["takes"]:
            preserve(root / item["take"], item)


def anchor(ref_run, candidate_run, out, *, device="CPU", samples=64):
    from leonardo.blender.runner import locate_blender
    from leonardo.studio.runtime import cpu, launch, read, sha, write

    start, process = time.perf_counter(), cpu()
    roots = {
        "reference": Path(ref_run).expanduser().resolve(),
        "candidate": Path(candidate_run).expanduser().resolve(),
    }
    out = Path(out).expanduser()
    if out.is_symlink() or out.exists():
        raise ValueError("Use a fresh output outside both Studio runs")
    out = out.resolve()
    # Check filesystem identity too, including case aliases on macOS.
    if roots["reference"].samefile(roots["candidate"]) or any(
        parent.is_dir() and parent.samefile(root)
        for parent in out.parents
        for root in roots.values()
    ):
        raise ValueError("Use distinct Studio runs and a fresh output outside both")
    sources, reports, job = _prepare(roots, device, samples)
    first = sources["reference"]
    exe = locate_blender()
    out.mkdir(parents=True)
    (out / "frames").mkdir()
    project = out / "shot.blend"
    project_hash = first["manifest"]["shot.blend"]
    _copy(roots["reference"] / first["selected"] / project.name, project, project_hash)
    write(out / "job.json", job)
    before, before_cpu = time.perf_counter(), cpu()
    setup_s, setup_cpu_s = before - start, before_cpu - process
    launch(
        [
            exe,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            str(project),
            "--python-exit-code",
            "1",
            "--python",
            str(Path(__file__).resolve()),
            "--",
            str(out),
        ],
        out / "blender.log",
    )
    elapsed, used = time.perf_counter() - before, cpu() - before_cpu
    check, check_cpu = time.perf_counter(), cpu()
    actual = read(out / "render.json")
    if (
        any(
            not _same(actual[k], job[k])
            for k in ("frames", "size", "samples", "version", "device_name")
        )
        or sha(project) != project_hash
        or {p.name for p in (out / "frames").iterdir()} != {_name(n) for n in FRAMES}
    ):
        raise ValueError("Unexpected anchor render")

    comparisons, evidence = _compare(out, roots, sources, tuple(job["size"]))
    comparison_s, comparison_cpu_s = time.perf_counter() - check, cpu() - check_cpu
    verify, verify_cpu = time.perf_counter(), cpu()
    _verify(out, roots, sources, reports, evidence)
    result = {
        **job,
        "project_sha256": project_hash,
        "sources": sources,
        "render": actual,
        "evidence": evidence,
        "comparisons": comparisons,
        "matched_quality": "inconclusive",
        "scope": "Five matched stills. Sparse temporal errors span skipped frames.",
        "setup_s": setup_s,
        "setup_cpu_s": setup_cpu_s,
        "blender_s": elapsed,
        "blender_cpu_s": used,
        "comparison_s": comparison_s,
        "comparison_cpu_s": comparison_cpu_s,
        "verification_s": time.perf_counter() - verify,
        "verification_cpu_s": cpu() - verify_cpu,
        "cpu_scope": "Host and waited children, user plus system. No model inference.",
        "model_s": 0.0,
        "model_cpu_s": 0.0,
        "total_s": time.perf_counter() - start,
        "cpu_s": cpu() - process,
    }
    write(out / "anchor.json", result)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ref_run", type=Path)
    p.add_argument("candidate_run", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--device", choices=("CPU", "METAL"), default="CPU")
    p.add_argument("--samples", type=int, default=64)
    args = p.parse_args(argv)
    try:
        result = anchor(**vars(args))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        p.error(str(exc))
    print(json.dumps(result["comparisons"], indent=2, allow_nan=False))


if __name__ == "__main__":
    if "--python" in sys.argv and "--" in sys.argv:
        import bpy

        destination = Path(sys.argv[sys.argv.index("--") + 1])
        request = json.loads((destination / "job.json").read_text())
        record = _render(bpy, destination, request)
        with (destination / "render.json").open("x") as stream:
            json.dump(record, stream, indent=2, allow_nan=False)
    else:
        main()
