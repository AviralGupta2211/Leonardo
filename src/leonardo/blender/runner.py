"""Launch Blender as a separate process; never import bpy into host Python."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path

from ..schemas import ScenePlan


class BlenderNotFoundError(RuntimeError):
    pass


def locate_blender(candidate: str | None = None) -> str:
    for choice in [candidate, os.environ.get("BLENDER_BIN"), "blender"]:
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
    out.mkdir(parents=True, exist_ok=True)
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
    with log.open("w", encoding="utf-8") as handle:
        result = subprocess.run(
            command,
            stdout=handle,
            stderr=subprocess.STDOUT,
            check=False,
            text=True,
        )
    elapsed = time.perf_counter() - start
    if result.returncode:
        tail = "\n".join(log.read_text(errors="replace").splitlines()[-40:])
        raise RuntimeError(f"Blender exited {result.returncode}:\n{tail}")
    manifest = {
        "project": "Leonardo",
        "plan_name": plan.name,
        "plan_version": plan.plan_version,
        "brief": plan.brief,
        "blender_executable": exe,
        "command": command,
        "elapsed_seconds": round(elapsed, 3),
        "blend_file": str(blend),
        "scene_plan": str(spec),
        "frames_dir": str(frames),
        "log_file": str(log),
        "render": plan.to_dict()["render"],
    }
    manifest_path = out / "run-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        video = out / "preview.mp4"
        command = [
            ffmpeg,
            "-y",
            "-framerate",
            str(plan.render.fps),
            "-i",
            str(frames / "frame_%04d.png"),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(video),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            manifest["video_file"] = str(video)
        else:
            manifest["video_assembly_warning"] = result.stderr[-2000:]
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
