"""Separate the reflection from the blade light. This is art direction in Cycles."""

import json
import os
import sys
import tempfile
from pathlib import Path

FILL = "Strip   /   body"


def groups(scene):
    meshes = {obj.name for obj in scene.objects if obj.type == "MESH"}
    glass = {name for name in meshes if name.partition(".")[0] == "Crown"}
    if len(glass) != 3 or len(meshes) <= 3:
        raise ValueError("expected three crowns and solid receivers")
    return glass, meshes - glass


def split(bpy, scene, source):
    glass, solid = groups(scene)
    strip = scene.objects[source]
    duplicate = strip.copy()
    duplicate.name = FILL
    scene.collection.objects.link(duplicate)
    # Retain the original dolly path and shared power. Only the second object's
    # Y offset is removed. Its Action must be independent before editing curves.
    anim = duplicate.animation_data
    anim.action = anim.action.copy()
    curves = anim.action.fcurves
    offset = curves.find("delta_location", index=1)
    if offset is None:
        raise ValueError("missing offset")
    curves.remove(offset)
    duplicate.delta_location.y = 0.0
    for obj, members in ((strip, glass), (duplicate, solid)):
        receivers = bpy.data.collections.new("Receivers of " + obj.name)
        for name in sorted(members):
            receivers.objects.link(scene.objects[name])
        obj.light_linking.receiver_collection = receivers


def author(bpy, shifted, pin, dest):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris import flag, inspect_rig, ramp
    from experiments.iris.finish import require, sha

    require(
        shifted.parent == dest.parent
        and shifted == shifted.resolve()
        and not os.path.lexists(dest),
        "expected physical siblings and a new output",
    )
    path = shifted / "Scene.blend"
    require(sha(path) == pin, "wrong source")
    info = json.loads((shifted / "scene.json").read_bytes())
    require(info["light"] == sha(Path(flag.__file__)), "wrong shift method")
    scene, _ = inspect_rig.reopen(bpy, shifted, {})
    before = flag.sample(scene)
    split(bpy, scene, flag.LAMP)
    scene.frame_set(168)
    bpy.context.preferences.filepaths.save_version = 0
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        job = Path(temp) / "Trial"
        job.mkdir(mode=0o700)
        file = job / "Scene.blend"
        require(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(file), copy=True, relative_remap=False, check_existing=False
            )
            == {"FINISHED"},
            "cannot save linked copy",
        )
        identity = sha(file)
        data = dict(
            info,
            sha256=identity,
            objects=info["objects"] + 1,
            linked=sha(Path(__file__)),
            offset=pin,
        )
        ramp.write(job / "scene.json", data)
        new, _ = inspect_rig.reopen(bpy, job, {})
        require(before == flag.sample(new), "motion drift")
        a, b = new.objects[flag.LAMP], new.objects[FILL]
        for f in range(1, 361):
            new.frame_set(f)
            for lamp, names in zip((a, b), groups(new), strict=True):
                receivers = lamp.light_linking.receiver_collection
                require(
                    receivers and {item.name for item in receivers.objects} == names,
                    "receiver membership drift",
                )
            delta = a.matrix_world.translation - b.matrix_world.translation
            require(
                a.data == b.data
                and tuple(a.rotation_quaternion) == tuple(b.rotation_quaternion)
                and delta.x == delta.z == 0
                and abs(delta.y - flag.lift(f)) <= 1e-6,
                "strip drift",
            )
        require(sha(path) == pin and not os.path.lexists(dest), "changed source or destination")
        job.rename(dest)
    print(identity)


if __name__ == "__main__":
    import bpy

    src, pin, dest = sys.argv[sys.argv.index("--") + 1 :]
    author(bpy, Path(src).absolute(), pin, Path(dest).absolute())
