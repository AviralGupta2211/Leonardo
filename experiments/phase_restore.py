"""Restore one visually selected rotation track on an isolated development copy."""

import json
import math
import os
import sys
import tempfile
from pathlib import Path


def restore(bpy, source, wheel, destination):
    if os.path.lexists(destination) or destination.suffix != ".blend":
        raise FileExistsError("expected new project")
    scene = bpy.context.scene
    plan = json.loads(source.read_text())
    matches = [v for v in plan["wheels"] if v["id"] == wheel]
    targets = [ob for ob in scene.objects if ob.get("leo_wheel") == wheel]
    if len(matches) != 1 or len(targets) != 1:
        raise ValueError("ambiguous selection")
    obj = targets[0]
    nominal = matches[0]
    if obj.get("teeth") != nominal["teeth"]:
        raise ValueError("wrong mechanism")
    curves = [
        c
        for c in obj.animation_data.action.fcurves
        if c.data_path == "rotation_euler" and c.array_index == 2
    ]
    if len(curves) != 1 or len(curves[0].keyframe_points) != 96:
        raise ValueError("missing rotation")
    for i, p in enumerate(curves[0].keyframe_points):
        if p.co[0] != i + 1 or p.interpolation != "LINEAR":
            raise ValueError("nonuniform track")
        p.co[1] = nominal["phase"] + nominal["omega"] * i / 95
    curves[0].update()
    for i in range(96):
        scene.frame_set(i + 1)
        if not math.isclose(
            obj.rotation_euler.z, nominal["phase"] + nominal["omega"] * i / 95, abs_tol=1.0e-5
        ):
            raise ValueError("unexpected rotation")
    scene.frame_set(1)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        stage = Path(work) / "scene.blend"
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
            filepath=str(stage), copy=True, relative_remap=False
        ):
            raise RuntimeError("save failed")
        os.link(stage, destination)


if __name__ == "__main__":
    import bpy

    nominal, key, dest = sys.argv[sys.argv.index("--") + 1 :]
    restore(bpy, Path(nominal), key, Path(dest).absolute())
