"""Change the path of one real strip light in an isolated copy of shot three."""

import json
import os
import sys
import tempfile
from pathlib import Path

LAMP = "Strip   /   clock"
DISTANCE = 0.078  # metres, world +Y
CHECKS = (160, 168, 176)
AFFECTED = range(149, 188)  # includes the two boundary exposures with motion blur


def lift(time):
    t = min(max(0, min(time - 149, 187 - time) / 11), 1)
    return DISTANCE * t**3 * (10 - 15 * t + 6 * t**2)


def sample(scene):
    """Observe the lamp transform, lens, blades and shutter at every picture center."""
    lamp = scene.objects[LAMP]
    cam = next(m.camera for m in scene.timeline_markers if m.frame == 133)
    rows = []
    for f in range(1, 361):
        scene.frame_set(f)
        rows.append(
            (
                tuple(lamp.matrix_world.translation),
                tuple(lamp.rotation_quaternion),
                lamp.data.energy,
                tuple(item for row in cam.matrix_world for item in row),
                cam.data.lens,
                scene.render.motion_blur_shutter,
                tuple(obj.rotation_euler.z for obj in scene.objects if obj.type == "MESH"),
            )
        )
    return rows


def author(bpy, root, signature, dest):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris import inspect_rig, ramp
    from experiments.iris.finish import require, sha

    require(
        root.parent == dest.parent
        and not os.path.lexists(dest)
        and not root.is_symlink()
        and root.resolve() == root,
        "use fresh physical siblings",
    )
    original = root / "Scene.blend"
    require(sha(original) == signature, "wrong owner")
    scene, _ = inspect_rig.reopen(bpy, root, {})
    info = json.loads((root / "scene.json").read_bytes())
    lamp = scene.objects[LAMP]
    require(lamp.type == "LIGHT" and lamp.parent is None, "expected an independent strip")
    require(lamp.data.type == "AREA" and lamp.data.shape == "RECTANGLE", "unexpected light")
    before = sample(scene)
    for i in range(148 * 4, 188 * 4 + 1):
        lamp.delta_location.y = lift(i / 4)
        require(
            lamp.keyframe_insert("delta_location", index=1, frame=i / 4),
            "unable to add lamp offset",
        )
    scene.frame_set(168)
    bpy.context.preferences.filepaths.save_version = 0
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        trial = Path(scratch) / "Trial"
        trial.mkdir(mode=0o700)
        path = trial / "Scene.blend"
        require(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(path), copy=True, relative_remap=False, check_existing=False
            )
            == {"FINISHED"},
            "save failed",
        )
        data = dict(info, sha256=sha(path), prior=signature, light=sha(Path(__file__)))
        ramp.write(trial / "scene.json", data)
        check, _ = inspect_rig.reopen(bpy, trial, {})
        after = sample(check)
        for frame, (a, b) in enumerate(zip(before, after, strict=True), 1):
            require(a[1:] == b[1:], "changed rotation, light power, optics or geometry")
            x, y, z = (u - v for u, v in zip(b[0], a[0], strict=True))
            require(x == z == 0 and abs(y - lift(frame)) < 1e-6, "wrong light path")
        require(sha(original) == signature and not os.path.lexists(dest), "drift")
        trial.rename(dest)
    print(data["sha256"])


if __name__ == "__main__":
    import bpy

    src, signature, dest = sys.argv[sys.argv.index("--") + 1 :]
    author(bpy, Path(src).absolute(), signature, Path(dest).absolute())
