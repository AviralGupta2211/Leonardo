"""Make one blind phase challenge copy of an authored gear project."""

import json
import math
import os
import sys
import tempfile
from pathlib import Path

CASES = {
    "a": ("repair", "driver", 0.0),
    "b": ("variation", "output", -0.317),
    "c": ("edit", "driver", 0.462),
    "d": ("repair", "idler", -0.389),
}

FRAMES = range(1, 97)
# Blender stores F-curve coordinates and Euler angles as single-precision floats.
ANGLE_TOL = 1e-5


def _wheels(scene):
    specs = json.loads(scene["leo_source"])["wheels"]
    objects = [obj for obj in scene.objects if "leo_wheel" in obj]
    wheels = {obj["leo_wheel"]: obj for obj in objects}
    ids = {spec["id"] for spec in specs}
    if (
        len(objects) != len(specs)
        or len(ids) != len(specs)
        or wheels.keys() != ids
        or ids not in ({"driver", "output"}, {"driver", "idler", "output"})
    ):
        raise ValueError("wheel inventory does not match authored train")
    for spec in specs:
        obj = wheels[spec["id"]]
        if obj["teeth"] != spec["teeth"] or obj["teeth"] <= 0:
            raise ValueError("unexpected tooth count")
    return specs, wheels


def _motion(obj, spec):
    action = obj.animation_data.action
    curves = [c for c in action.fcurves if c.data_path == "rotation_euler" and c.array_index == 2]
    if len(curves) != 1:
        raise ValueError("expected one Z Euler channel per wheel")
    curve = curves[0]
    points = curve.keyframe_points
    if len(points) != len(FRAMES):
        raise ValueError("expected 96 wheel keys")
    values = []
    for frame, point in zip(FRAMES, points, strict=True):
        time, angle = point.co
        expected = spec["phase"] + spec["omega"] * (frame - 1) / 95
        if (
            time != frame
            or point.interpolation != "LINEAR"
            or not math.isclose(angle, expected, rel_tol=0, abs_tol=ANGLE_TOL)
        ):
            raise ValueError("unexpected authored wheel motion")
        values.append(angle)
    return curve, values


def _other_channels(actions, target):
    # Include camera and light actions, including the light data's energy curve.
    return [
        (
            action.name,
            curve.data_path,
            curve.array_index,
            tuple(
                (tuple(k.co), tuple(k.handle_left), tuple(k.handle_right), k.interpolation)
                for k in curve.keyframe_points
            ),
        )
        for action in actions
        for curve in action.fcurves
        if curve != target
    ]


def displace(scene, actions, wheel_id, pitches):
    """Translate existing keys, leaving the authored source and hash intact."""
    if (scene.frame_start, scene.frame_end) != (1, 96):
        raise ValueError("unexpected frame range")
    source = scene["leo_source"], scene["leo_source_hash"]
    specs, wheels = _wheels(scene)
    if wheel_id not in wheels:
        raise ValueError("missing requested wheel")
    motions = {s["id"]: _motion(wheels[s["id"]], s) for s in specs}
    target, _ = motions[wheel_id]
    delta = math.tau * pitches / wheels[wheel_id]["teeth"]
    before = _other_channels(actions, target)
    if delta:
        for point in target.keyframe_points:
            point.co[1] += delta
        target.update()

    # Verify evaluated Euler angles, including the two ends and every interior frame.
    original_frame = scene.frame_current
    try:
        for frame in FRAMES:
            scene.frame_set(frame)
            for name, obj in wheels.items():
                expected = motions[name][1][frame - 1] + (delta if name == wheel_id else 0)
                if not math.isclose(obj.rotation_euler.z, expected, rel_tol=0, abs_tol=ANGLE_TOL):
                    raise ValueError("unexpected evaluated wheel phase")
    finally:
        scene.frame_set(original_frame)
    if source != (scene["leo_source"], scene["leo_source_hash"]) or _wheels(scene)[1] != wheels:
        raise ValueError("authored source or wheel inventory changed")
    if _other_channels(actions, target) != before:
        raise ValueError("unrelated animation changed")


def build(bpy, key, dest):
    project, wheel_id, pitches = CASES[key]
    if Path(bpy.data.filepath).name != f"{project}.blend":
        raise ValueError("expected the original project for this case")
    dest = Path(dest).absolute()
    if dest.suffix != ".blend" or os.path.lexists(dest):
        raise ValueError("expected a new .blend path")
    displace(bpy.context.scene, bpy.data.actions, wheel_id, pitches)
    # Publish only a completed copy. link() also refuses a concurrent creator.
    with tempfile.TemporaryDirectory(dir=dest.parent) as directory:
        temp = Path(directory) / "copy.blend"
        result = bpy.ops.wm.save_as_mainfile(filepath=str(temp), copy=True, relative_remap=False)
        if "FINISHED" not in result:
            raise RuntimeError("save failed")
        os.link(temp, dest)


if __name__ == "__main__":
    import bpy

    case, destination = sys.argv[sys.argv.index("--") + 1 :]
    build(bpy, case, destination)
