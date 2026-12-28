"""Explore a longer physical exposure on the retimed shot. Keep both previous owners."""

import json
import os
import sys
import tempfile
from pathlib import Path


def author(bpy, root, signature, dest):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris import inspect_rig, ramp
    from experiments.iris.finish import require, sha

    require(
        root.parent == dest.parent and not os.path.lexists(dest) and not root.is_symlink(),
        "expected a fresh sibling",
    )
    require(sha(root / "Scene.blend") == signature, "wrong control")
    ref = root / "scene.json"
    source = json.loads(ref.read_bytes())
    require(
        source["planner"] == sha(Path(ramp.__file__))
        and source["sha256"] == signature == json.loads((root / "ramp.json").read_bytes())["scene"],
        "expected a verified ramp",
    )
    rig = {}
    scene, _ = inspect_rig.reopen(bpy, root, rig)
    render = scene.render
    require(
        render.use_motion_blur and abs(render.motion_blur_shutter - 0.42) < 1e-5,
        "wrong control exposure",
    )
    for frame, width in [(71, 0.42), (76, 0.88), (105, 0.88), (108, 0.42)]:
        render.motion_blur_shutter = width
        require(render.keyframe_insert("motion_blur_shutter", frame=frame), "cannot key shutter")
    scene.frame_set(89)
    bpy.context.preferences.filepaths.save_version = 0
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        trial = Path(scratch) / "Trial"
        trial.mkdir(mode=0o700)
        path = trial / "Scene.blend"
        require(
            "FINISHED"
            in bpy.ops.wm.save_as_mainfile(
                filepath=str(path), copy=True, relative_remap=False, check_existing=False
            ),
            "could not save exposure pilot",
        )
        data = dict(
            source,
            sha256=sha(path),
            shorter=signature,
            shutter=sha(Path(__file__)),
        )
        ramp.write(trial / "scene.json", data)
        new, _ = inspect_rig.reopen(bpy, trial, {})
        measured = []
        for frame in range(1, 361):
            new.frame_set(frame)
            value = new.render.motion_blur_shutter
            measured.append(value)
            require(0.41999 <= value <= 0.88001, "exposure overshoot")
            if frame <= 71 or frame >= 108:
                require(abs(value - 0.42) < 1e-5, "drift outside pull")
            elif 76 <= frame <= 105:
                require(abs(value - 0.88) < 1e-5, "wrong plateau")
        ramp.write(trial / "shutter.json", {"scene": data["sha256"], "widths": measured})
        require(sha(root / "Scene.blend") == signature and not os.path.lexists(dest), "drift")
        trial.rename(dest)
    print(data["sha256"])


if __name__ == "__main__":
    import bpy

    root, signature, dest = sys.argv[sys.argv.index("--") + 1 :]
    author(bpy, Path(root).absolute(), signature, Path(dest).absolute())
