"""Versioned, JSON-serializable contracts between planning and graphics backends."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RenderSettings:
    width: int = 960
    height: int = 540
    fps: int = 24
    duration_seconds: float = 4.0
    samples: int = 24
    engine: str = "BLENDER_EEVEE_NEXT"

    def validate(self) -> None:
        if self.engine not in {"CYCLES", "BLENDER_EEVEE_NEXT"}:
            raise ValueError("Unsupported render engine.")
        if not 64 <= self.width <= 8192 or not 64 <= self.height <= 8192:
            raise ValueError("Render dimensions must be between 64 and 8192.")
        if not 1 <= self.fps <= 120:
            raise ValueError("FPS must be between 1 and 120.")
        if not 0.1 <= self.duration_seconds <= 120:
            raise ValueError("Duration must be between 0.1 and 120 seconds.")
        if not 1 <= self.samples <= 4096:
            raise ValueError("Samples must be between 1 and 4096.")


@dataclass(frozen=True)
class ComponentSpec:
    name: str
    kind: str
    parent: str | None = None
    dimensions: tuple[float, float, float] = (1.0, 1.0, 1.0)
    location: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    material: str = "titanium"
    bevel: float = 0.04
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("Component name cannot be empty.")
        if self.kind not in {"cube", "cylinder", "sphere", "torus", "empty"}:
            raise ValueError(f"Unsupported component kind: {self.kind}")
        if self.kind != "empty" and any(v <= 0 for v in self.dimensions):
            raise ValueError(f"Component dimensions must be positive: {self.name}")
        if self.bevel < 0:
            raise ValueError(f"Bevel cannot be negative: {self.name}")


@dataclass(frozen=True)
class ScenePlan:
    name: str
    brief: str
    style: str = "cinematic industrial realism"
    components: tuple[ComponentSpec, ...] = ()
    render: RenderSettings = field(default_factory=RenderSettings)
    camera_location: tuple[float, float, float] = (8.5, -13.0, 7.0)
    camera_target: tuple[float, float, float] = (0.0, 0.0, 2.4)
    seed: int = 41
    plan_version: str = "1"
    lens_mm: float = 55.0
    exposure_ev: float = 0.0
    studio_sweep: bool = False
    # Optional sensor offsets sampled at integer frames, in sensor widths.
    shift_x: tuple[float, ...] = ()

    def validate(self) -> None:
        if not self.name.strip() or not self.brief.strip():
            raise ValueError("Scene name and brief are required.")
        if Path(self.name).name != self.name or self.name in (".", ".."):
            raise ValueError("Scene name must be a filename, not a path.")
        if not math.isfinite(self.lens_mm) or not 10 <= self.lens_mm <= 200:
            raise ValueError("Expected a 10 to 200 mm lens.")
        if not math.isfinite(self.exposure_ev) or abs(self.exposure_ev) > 8:
            raise ValueError("Exposure must be within eight stops.")
        if not isinstance(self.studio_sweep, bool):
            raise TypeError("studio_sweep must be a boolean")
        self.render.validate()
        if self.shift_x:
            frames = max(2, round(self.render.duration_seconds * self.render.fps))
            if len(self.shift_x) != frames or not all(
                math.isfinite(x) and abs(x) <= 0.25 for x in self.shift_x
            ):
                raise ValueError("Provide one horizontal shift per frame, up to a quarter width")
        names = [c.name for c in self.components]
        if len(names) != len(set(names)):
            raise ValueError("Component names must be unique.")
        known = set(names)
        parents = {}
        for c in self.components:
            c.validate()
            if c.parent is not None and c.parent not in known:
                raise ValueError(f"Component '{c.name}' references unknown parent '{c.parent}'.")
            parents[c.name] = c.parent
        for name in parents:
            seen = set()
            current = name
            while current is not None:
                if current in seen:
                    raise ValueError(f"Component hierarchy contains a parent cycle at '{current}'.")
                seen.add(current)
                current = parents.get(current)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: str | Path) -> Path:
        self.validate()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), indent=2),
            encoding="utf-8",
        )
        return target

    @classmethod
    def load(cls, path: str | Path) -> ScenePlan:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        raw["render"] = RenderSettings(**raw.get("render", {}))
        raw["shift_x"] = tuple(raw.get("shift_x", ()))
        raw["components"] = tuple(
            ComponentSpec(
                **{
                    **c,
                    "dimensions": tuple(c.get("dimensions", (1, 1, 1))),
                    "location": tuple(c.get("location", (0, 0, 0))),
                    "rotation": tuple(c.get("rotation", (0, 0, 0))),
                }
            )
            for c in raw.get("components", [])
        )
        raw["camera_location"] = tuple(raw.get("camera_location", (8.5, -13, 7)))
        raw["camera_target"] = tuple(raw.get("camera_target", (0, 0, 2.4)))
        plan = cls(**raw)
        plan.validate()
        return plan
