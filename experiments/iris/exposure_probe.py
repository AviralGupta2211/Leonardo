"""Trace reference exposures from the trusted retimed project. Diagnostic output only."""

import json
import sys
from pathlib import Path


def probe(bpy, root, signature, dest):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris import inspect_rig, ramp
    from experiments.iris.finish import require, sha

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import scene as shoot

    require(
        root.parent.samefile(dest.parent) and not root.is_symlink() and not dest.is_symlink(),
        "expected sibling directories",
    )
    require(sha(root / "Scene.blend") == signature, "wrong scene")
    plan = json.loads((root / "scene.json").read_bytes())
    require(plan["planner"] == sha(Path(ramp.__file__)), "expected retimed owner")
    scene, _ = inspect_rig.reopen(bpy, root, {})
    render = scene.render
    require(render.use_motion_blur and abs(render.motion_blur_shutter - 0.42) < 1e-5, "width")
    scene.camera = next(m.camera for m in scene.timeline_markers if m.frame == 61)
    scene.timeline_markers.clear()
    render.motion_blur_shutter = 0.84
    hardware = shoot.device(scene, "metal")
    dest.mkdir(mode=0o700)
    folder = dest / "Pictures"
    folder.mkdir()
    records = {}
    for f in (78, 86, 93, 103):
        scene.frame_set(f)
        require(abs(render.motion_blur_shutter - 0.84) < 1e-5, "incorrect shutter")
        path = folder / f"{f:04}.png"
        render.filepath = str(path)
        require(bpy.ops.render.render(write_still=True) == {"FINISHED"}, "exposure failed")
        records[str(f)] = sha(path)
    require(sha(root / "Scene.blend") == signature, "changed source")
    ramp.write(
        dest / "proof.json",
        {"original": signature, "device": hardware, "width_frames": 0.84, "frames": records},
    )


if __name__ == "__main__":
    import bpy

    src, identity, dest = sys.argv[sys.argv.index("--") + 1 :]
    probe(bpy, Path(src).absolute(), identity, Path(dest).absolute())
