"""An unaccepted speculative take can inform a new edit but is never published."""

from dataclasses import replace

import pytest

from leonardo import improve
from leonardo.benchmarks import challenge
from leonardo.learning.repair_memory import RepairMemory
from leonardo.repair import CONTRACT, Reading


@pytest.mark.parametrize(
    "limit,final,selected,status",
    [(1, 0.69, "0", "unresolved"), (2, 0.69, "2", "passed"), (2, 0.86, "0", "unresolved")],
)
def test_residual_only_promotes_verified_replacements(
    tmp_path, monkeypatch, limit, final, selected, status
):
    memory = tmp_path / "skills.sqlite3"
    db = RepairMemory(memory)
    for name, parameter in (("framing", 0.095), ("exposure", 0.19)):
        db.record(
            skill=name,
            parameter=parameter,
            evidence="train",
            seconds=1.0,
            context=f"{CONTRACT}/BLENDER_EEVEE_NEXT/AgX",
            accepted=True,
        )
    first = Reading(0.0, 0.0, 0.0, True, -0.01, 0.89, 0.91, 0.05, 1, 1)
    near = replace(first, margin=0.1, height=0.74, p95=0.802, white=0.004)

    def take(plan, root, i, exe):
        value = (first, near, replace(near, p95=final))[i]
        return value, {
            "id": str(i),
            "plan": str(i),
            "cost": {"render_process_s": 1.0, "observer_s": 1.0, "frames": 24, "pixel_samples": 42},
            "defects": value.defects(),
        }

    monkeypatch.setattr(improve, "take", take)
    monkeypatch.setattr(improve, "locate_blender", lambda _: "dummy")
    monkeypatch.setattr(improve, "validate_take", lambda *_: None)
    report = improve.improve(
        challenge("reverse", 640, 24, 8), tmp_path / "result", memory=memory, limit=limit
    )
    assert report["selected"] == selected and report["status"] == status
    assert len(report["takes"]) == limit + 1
    assert len(db.history()) == 2
