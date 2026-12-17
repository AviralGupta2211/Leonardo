"""Backend protocol shared by graphics execution engines."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..schemas import ScenePlan


@dataclass(frozen=True)
class ExecutionResult:
    backend: str
    output_dir: Path
    artifacts: dict[str, str]
    elapsed_seconds: float
    metadata: dict[str, Any] = field(default_factory=dict)


class SceneBackend(Protocol):
    name: str

    def execute(self, plan: ScenePlan, output_dir: str | Path) -> ExecutionResult:
        ...
