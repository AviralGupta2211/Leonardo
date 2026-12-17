"""Launch Blender as a separate process; never import bpy into host Python."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from ..evaluation import ArtifactError, inspect_render
from ..schemas import ScenePlan


class BlenderNotFoundError(RuntimeError):
    pass


def locate_blender(candidate: str | None = None) -> str:
    mac = "Applications/Blender.app/Contents/MacOS/Blender"
    choices = (
        [candidate]
        if candidate
        else [os.environ.get("BLENDER_BIN"), "blender", str(Path.home() / mac), "/" + mac]
    )
    for choice in choices:
        if not choice:
            continue
        found = shutil.which(choice)
        if found:
            return found
        path = Path(choice).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.resolve())
    raise BlenderNotFoundError(
        "Blender not found. Install Blender, set BLENDER_BIN, or pass --blender."
    )


def run_blender(
    plan: ScenePlan,
    output_dir: str | Path,
    *,
    blender: str | None = None,
    extra_args: Sequence[str] = (),
) -> dict:
    plan.validate()
    exe = locate_blender(blender)
    out = Path(output_dir).expanduser().resolve()
    try:
        out.mkdir(parents=True)
    except FileExistsError as exc:
        raise ValueError("Use a new output directory for each render.") from exc
    frames = out / "frames"
    frames.mkdir(exist_ok=True)
    spec = out / "scene-plan.json"
    plan.save(spec)
    blend = out / f"{plan.name}.blend"
    log = out / "blender.log"
    script = Path(__file__).with_name("build_scene.py").resolve()
    command = [
        exe,
        "--background",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        str(script),
        "--",
        "--spec",
        str(spec),
        "--out",
        str(out),
        "--blend",
        str(blend),
        *extra_args,
    ]
    start = time.perf_counter()

    def launch(argv):
        with log.open("a", encoding="utf-8") as handle:
            result = subprocess.run(argv, stdout=handle, stderr=subprocess.STDOUT, check=False)
        if result.returncode:
            tail = "\n".join(log.read_text(errors="replace").splitlines()[-30:])
            raise RuntimeError(f"Blender exited {result.returncode}:\n{tail}")

    def digest(path):
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()

    def record(path):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise ArtifactError(f"Missing or unreadable {path.name}") from exc
        if not isinstance(data, dict) or data.get("plan_sha256") != plan_hash:
            raise ArtifactError(f"Invalid {path.name} for this plan")
        return data

    plan_hash = digest(spec)
    launch(command)
    render_time = time.perf_counter() - start
    completion = record(out / "blender-completion.json")
    expected = max(2, round(plan.render.fps * plan.render.duration_seconds))
    if (
        completion.get("frame_start"),
        completion.get("frame_end"),
        completion.get("component_count"),
        completion.get("render_engine"),
    ) != (1, expected, len(plan.components), plan.render.engine):
        raise ArtifactError("Blender completion does not match plan")
    report = inspect_render(
        out, expected, size=(plan.render.width, plan.render.height), blend_name=blend.name
    )
    if not report.passed:
        raise ArtifactError(f"Output validation failed: {report}")
    verifier = script.with_name("verify_scene.py")
    launch(
        [
            exe,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            str(blend),
            "--python-exit-code",
            "1",
            "--python",
            str(verifier),
            "--",
            str(out),
        ]
    )
    verified = record(out / "reopened.json")
    verified.pop("world_centers")
    manifest = {
        "artifact_integrity": asdict(report),
        "reopened": verified,
        "host_python_platform": platform.platform(),
        "plan_sha256": plan_hash,
        "project_sha256": digest(blend),
        "builder_sha256": digest(script),
        "render_seconds": round(render_time, 3),
        "project": "Leonardo",
        "plan_name": plan.name,
        "plan_version": plan.plan_version,
        "brief": plan.brief,
        "blender_executable": exe,
        "command": command,
        "blend_file": str(blend),
        "scene_plan": str(spec),
        "frames_dir": str(frames),
        "log_file": str(log),
        "render": plan.to_dict()["render"],
    }
    manifest_path = out / "run-manifest.json"
    # Commit the verified result before starting the optional encode.
    manifest["elapsed_seconds"] = round(time.perf_counter() - start, 3)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        video = out / "preview.mp4"
        command = [
            ffmpeg,
            "-y",
            "-framerate",
            str(plan.render.fps),
            "-start_number",
            "1",
            "-i",
            str(frames / "frame_%04d.png"),
            "-crf",
            "16",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(video),
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, errors="replace", check=False
            )
        except OSError as exc:
            manifest["video_assembly_warning"] = str(exc)
        else:
            if result.returncode == 0 and video.is_file() and video.stat().st_size:
                manifest["video_file"] = str(video)
            else:
                manifest["video_assembly_warning"] = result.stderr[-2000:] or "No preview"
        manifest["elapsed_seconds"] = round(time.perf_counter() - start, 3)
        pending = manifest_path.with_suffix(".tmp")
        pending.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        pending.replace(manifest_path)
    return manifest
