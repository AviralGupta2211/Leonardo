"""Supplementary read-only audit of the evaluated Aster journal origins."""

import json
import math
import sys
from pathlib import Path

if __package__:
    from . import iris_model, iris_stage
    from .alloy_cycles import digest, write
    from .lathe_schema import require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import iris_model
    import iris_stage
    from alloy_cycles import digest, write
    from lathe_schema import require


def origin(journal, number):
    # The mesh already includes the pitch radius. Its transform pivots at zero.
    require(
        math.hypot(*journal.location) < 1e-5
        and math.hypot(*journal.matrix_local.translation) < 1e-5,
        f"Displaced journal {number}",
    )


def audit(bpy, shot, dest):
    scene = bpy.context.scene
    path = Path(bpy.data.filepath)
    before = digest(path)
    recipe = iris_model.plan(shot)
    require(json.loads(scene["iris_recipe"]) == recipe, "Wrong recipe")
    for frame in range(1, 97):
        scene.frame_set(frame)
        iris_stage.assembly(scene, recipe, iris_model.pose(recipe, frame))
        graph = bpy.context.evaluated_depsgraph_get()
        for i in range(1, recipe["blades"] + 1):
            origin(scene.objects[f"Journal {i:02}"].evaluated_get(graph), i)
    require(before == digest(path) and not dest.exists(), "Changed project or existing output")
    write(dest, {"shot": shot, "project": before, "poses": 96, "checks": 96 * recipe["blades"]})


if __name__ == "__main__":
    import bpy

    shot, dest = sys.argv[sys.argv.index("--") + 1 :]
    audit(bpy, shot, Path(dest))
