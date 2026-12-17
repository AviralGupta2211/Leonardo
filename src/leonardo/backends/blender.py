"""Blender implementation of the backend contract."""
from pathlib import Path

from ..blender.runner import run_blender
from ..schemas import ScenePlan
from .base import ExecutionResult


class BlenderBackend:
    name = "blender"

    def __init__(self, executable: str | None = None, extra_args=()):
        self.executable = executable
        self.extra_args = tuple(extra_args)

    def execute(self, plan: ScenePlan, output_dir: str | Path) -> ExecutionResult:
        manifest = run_blender(
            plan,
            output_dir,
            blender=self.executable,
            extra_args=self.extra_args,
        )
        root = Path(output_dir).expanduser().resolve()
        artifacts = {
            k: str(v)
            for k, v in manifest.items()
            if isinstance(v, (str, Path))
            and (k.endswith("_file") or k in {"scene_plan", "frames_dir", "log_file"})
        }
        return ExecutionResult(
            self.name,
            root,
            artifacts,
            float(manifest["elapsed_seconds"]),
            manifest,
        )
