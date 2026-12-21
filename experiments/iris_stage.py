"""Blender process for constructing Aster or auditing its reopened project."""

import json
import math
import sys
from pathlib import Path

if __package__:
    from . import alloy_cycles, interval_stage, iris_model
    from .lathe_schema import require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import interval_stage
    import iris_model
    from lathe_schema import require


def witness(frame, pose, actual):
    for field, values in (
        ("eye", pose["eye"]),
        ("key", (*pose["key"], pose["watts"])),
        ("angle", [pose["driver"]]),
    ):
        observed = [actual[field]] if field == "angle" else actual[field]
        require(
            all(
                math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-5)
                for a, b in zip(observed, values, strict=True)
            ),
            f"Iris {field} at frame {frame}",
        )


def assembly(scene, plan, pose):
    body = scene.objects["Bayonet"]
    count = plan["blades"]
    require(math.isclose(body.rotation_euler.z, pose["body"], abs_tol=1e-5), "Bayonet pose")
    require(sum(o.name.startswith("Leaf ") for o in scene.objects) == count, "Wrong leaf count")
    for i in range(count):
        theta = math.tau * i / count
        blade = scene.objects[f"Leaf {i + 1:02}"]
        journal = scene.objects[f"Journal {i + 1:02}"]
        pivot = (*iris_model.polar(plan["pitch_radius"], theta), 0)
        require(
            blade.parent == body == journal.parent
            and blade.type == journal.type == "MESH"
            and not blade.hide_render
            and not journal.hide_render
            and math.dist(blade.location, pivot) < 1e-5
            and math.isclose(journal.rotation_euler.z, theta, abs_tol=1e-5)
            and math.isclose(blade.rotation_euler.z, theta + math.pi - pose["swing"], abs_tol=1e-5),
            f"Iris pivot or swing {i + 1}",
        )


def audit(bpy, job, plan):
    scene = bpy.context.scene
    require(
        scene.name == interval_stage.STAGE
        and scene["interval_source"] == job["project"]
        and scene["leo_source_hash"] == job["scene_sha256"]
        and json.loads(scene["iris_recipe"]) == plan
        and (scene.frame_start, scene.frame_end, scene.render.fps) == (1, 96, 24),
        "Unexpected iris project",
    )
    counts = {"meshes": 0, "vertices": 0, "polygons": 0, "lights": 0}
    for obj in scene.objects:
        if obj.type == "MESH":
            counts["meshes"] += 1
            counts["vertices"] += len(obj.data.vertices)
            counts["polygons"] += len(obj.data.polygons)
        if obj.type == "LIGHT":
            counts["lights"] += 1
    require(all(counts.values()), "Incomplete iris inventory")
    for i in range(1, 97):
        scene.frame_set(i)
        pose = iris_model.pose(plan, i)
        witness(i, pose, interval_stage.state(scene))
        assembly(scene, plan, pose)
        require(math.isclose(pose["rise"], scene.camera.data.shift_y, abs_tol=1e-5), "Wrong rise")
        require(math.isclose(pose["shift"], scene.camera.data.shift_x, abs_tol=1e-5), "Wrong lens")
    return counts


def main(bpy, path, action):
    request = json.loads(path.read_bytes())
    dest = Path(request.pop("dest"))
    project = dest / "interval.blend"
    recipe = dest / "recipe.json"
    plan = json.loads(recipe.read_bytes())
    require(
        request["scene_sha256"] == alloy_cycles.digest(recipe)
        and plan == iris_model.plan(request["shot"]),
        "Unexpected iris input",
    )
    if action == "build":
        scene = iris_model.build(bpy, plan)
        scene["interval_source"] = request["project"]
        scene["leo_source_hash"] = request["scene_sha256"]
        scene["iris_recipe"] = recipe.read_text()
        scene.frame_set(1)
        require(not project.exists(), "Existing file")
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(project), compress=True, relative_remap=False
        )
        require("FINISHED" in result, "Could not save Aster")
    else:
        require(action == "reopen" and Path(bpy.data.filepath) == project, "Wrong saved file")
    counts = audit(bpy, request, plan)
    alloy_cycles.write(
        dest / ("worker.json" if action == "build" else "reopen.json"),
        {
            "job": request,
            "derived": alloy_cycles.digest(project),
            "blender": bpy.app.version_string,
            "inventory": counts,
            "poses_checked": 96,
        },
    )


if __name__ == "__main__":
    import bpy

    job_path, operation = sys.argv[sys.argv.index("--") + 1 :]
    main(bpy, Path(job_path), operation)
