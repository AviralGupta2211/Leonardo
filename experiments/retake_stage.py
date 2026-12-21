"""Blender 4.5 worker. Edit one Aster action or reopen, verify and run Window."""

import hashlib
import json
import os
import sys
from pathlib import Path

if __package__:
    from . import alloy_cycles, interval_stage, iris_model, iris_stage, window_cycles
    from .lathe_schema import f32, require
    from .window_plan import FRAMES
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import interval_stage
    import iris_model
    import iris_stage
    import window_cycles
    from lathe_schema import f32, require
    from window_plan import FRAMES


# Add watts to the original, already rounded Blender float values.
CUE = {47: 80, 48: 240, 49: 240, 50: 80}
PLAN = iris_model.plan("original")


def watts(frame, edited):
    (base,) = f32([iris_model.pose(PLAN, frame)["watts"]])
    return f32([base + CUE.get(frame, 0)])[0] if edited else base


def curve_for(scene):
    lamp = scene.objects["Key"].data
    anim = lamp.animation_data
    require(
        lamp.type == "AREA"
        and lamp.users == 1
        and not lamp.use_nodes
        and anim
        and not anim.drivers
        and not anim.nla_tracks
        and anim.action
        and anim.action_slot
        and len(anim.action.layers) == 1
        and len(anim.action.layers[0].strips) == 1,
        "Expected one unshared Key light with direct animation",
    )
    # Blender 4.5 may place the object transform and lamp data in distinct
    # slots of the same action. Only touch the lamp's assigned channel bag.
    bag = anim.action.layers[0].strips[0].channelbag(anim.action_slot)
    require(bag and len(bag.fcurves) == 1, "Expected only Key energy in the light slot")
    curve = bag.fcurves[0]
    require(
        curve.data_path == "energy"
        and curve.array_index == 0
        and not curve.mute
        and not curve.modifiers
        and not curve.sampled_points
        and [p.co.x for p in curve.keyframe_points] == list(FRAMES),
        "Expected one energy key at each exposure",
    )
    return curve


def edit(curve):
    for frame in CUE:
        curve.keyframe_points[frame - 1].co.y = watts(frame, True)
    curve.update()


def check_rows(rows, edited, before=None):
    require(len(rows) == len(FRAMES), "Incomplete exposure audit")
    for frame, row in zip(FRAMES, rows, strict=True):
        expected = watts(frame, edited)
        require(
            row["frame"] == frame
            and row["point"] == row["evaluated"] == row["pose"]["key"][3] == expected
            and len(row["rig_sha256"]) == 64,
            f"Unexpected Key at {frame}",
        )
        iris_stage.witness(frame, {**iris_model.pose(PLAN, frame), "watts": expected}, row["pose"])
        if before is not None:
            original = before[frame - 1]
            pose = original["pose"]
            require(
                row
                == {
                    **original,
                    "point": expected,
                    "evaluated": expected,
                    "pose": {**pose, "key": [*pose["key"][:3], expected]},
                },
                f"Changed rig at {frame}",
            )


def rig_hash(scene, graph):
    # Aster consists of rigid meshes with static finishes, five areas and one camera.
    state = {}
    for source in scene.objects:
        obj = source.evaluated_get(graph)
        row = [obj.type, obj.hide_render, [list(r) for r in obj.matrix_world]]
        if obj.type == "LIGHT":
            data = obj.data
            row.extend([list(data.color), data.shape, data.size, data.size_y])
            if source.name != "Key":
                row.append(data.energy)
        elif obj.type == "CAMERA":
            row.extend([obj.data.lens, obj.data.shift_x, obj.data.shift_y])
        state[source.name] = row
    return hashlib.sha256(json.dumps(state, sort_keys=True, allow_nan=False).encode()).hexdigest()


def inspect(bpy, request, edited):
    scene = bpy.context.scene
    require(
        bpy.app.version[:2] == (4, 5)
        and scene.name == interval_stage.STAGE
        and scene["interval_source"] == request["parent"]
        and scene["leo_source_hash"] == request["scene_sha256"]
        and json.loads(scene["iris_recipe"]) == PLAN
        and (scene.frame_start, scene.frame_end, scene.frame_step) == (1, 96, 1)
        and scene.render.frame_map_old == scene.render.frame_map_new
        and not scene.render.use_motion_blur
        and not scene.use_nodes
        and (scene.sequence_editor is None or not scene.sequence_editor.strips),
        "Unsupported scene or temporal processing",
    )
    curve = curve_for(scene)
    rows = []
    for frame in FRAMES:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        iris_stage.assembly(scene, PLAN, iris_model.pose(PLAN, frame))
        rows.append(
            {
                "frame": frame,
                "pose": interval_stage.state(scene),
                "point": curve.keyframe_points[frame - 1].co.y,
                "evaluated": scene.objects["Key"].evaluated_get(graph).data.energy,
                "rig_sha256": rig_hash(scene, graph),
            }
        )
    check_rows(rows, edited)
    scene.frame_set(1)
    return rows


def main(bpy, path, operation):
    request = json.loads(path.read_bytes())
    dest = path.parent
    project = Path(bpy.data.filepath)
    target = dest / "glint.blend"
    require(alloy_cycles.digest(project) == request["project"], "Changed input blend")
    version = bpy.app.version_string
    if operation == "edit":
        before = inspect(bpy, request, False)
        edit(curve_for(bpy.context.scene))
        require(not os.path.lexists(target), "Existing output blend")
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(target), compress=True, relative_remap=False
        )
        require("FINISHED" in result, "Could not save glint project")
        alloy_cycles.write(
            dest / "edit.json",
            {
                "source": request["project"],
                "project": alloy_cycles.digest(target),
                "blender": version,
                "before": before,
            },
        )
    else:
        require(operation == "reopen" and project == target, "Wrong reopen target")
        saved = json.loads((dest / "edit.json").read_bytes())
        require(
            saved["project"] == request["project"] and saved["blender"] == version,
            "Wrong glint project or Blender",
        )
        after = inspect(bpy, request, True)
        check_rows(after, True, saved["before"])
        alloy_cycles.write(
            dest / "reopen.json",
            {
                "project": request["project"],
                "blender": version,
                "after": after,
            },
        )
        window_cycles.render(bpy, request)


if __name__ == "__main__":
    import bpy

    job_file, action = sys.argv[sys.argv.index("--") + 1 :]
    main(bpy, Path(job_file), action)
