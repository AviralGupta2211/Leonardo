import ast
import json
import os
from pathlib import Path

import pytest

from leonardo.blender.runner import run_blender
from leonardo.schemas import ComponentSpec, RenderSettings, ScenePlan


def test_blender_scripts_parse():
    for file in ("build_scene.py", "verify_scene.py"):
        ast.parse((Path("src/leonardo/blender") / file).read_text())


@pytest.mark.skipif(os.getenv("LEONARDO_RENDER_TEST") != "1", reason="requires Blender 4.5")
def test_render_rotated_parent_chain(tmp_path):
    plan = ScenePlan(
        "chain",
        "Rest poses are in world space",
        components=(
            ComponentSpec("child", "cube", "hinge", location=(1, 0, 2)),
            ComponentSpec("root", "empty", rotation=(0, 0, 1.1)),
            ComponentSpec("hinge", "sphere", "root", location=(0, 0, 2), rotation=(0.1, 0, 0)),
        ),
        render=RenderSettings(128, 96, 10, 0.2, 2),
    )
    output = tmp_path / "run"
    result = run_blender(plan, output)
    assert result["artifact_integrity"]["passed"]
    assert result["reopened"]["samples"] == 2
    actual = json.loads((output / "reopened.json").read_text())
    assert actual["world_centers"]["2"]["child"] == pytest.approx([1, 0, 2], abs=1e-5)
