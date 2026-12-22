"""Reopen the actual Blender projects in a separate process. No saves over originals."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iv_edit import verify  # noqa: E402
from iv_timeline import make_timeline  # noqa: E402


def open_asset(path, revision):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    parts = {o["part_id"]: o for o in scene.objects if "part_id" in o}
    if len(parts) != 6 or scene["revision"] != revision:
        raise ValueError("Unexpected movement")
    primary = parts["iv.wheel.0"]
    spokes = sum(c.name.startswith("Taper rail") for c in primary.children)
    if spokes != (7 if revision else 5):
        raise ValueError("Wrong wheel revision")
    angles = []
    for f in range(96):
        scene.frame_set(f + 1)
        angles.append(float(primary.rotation_euler.z))
        if f == 0:
            phase = {k: float(o.rotation_euler.z) for k, o in parts.items()}
        for key, wheel in parts.items():
            if wheel == primary:
                continue
            residual = (wheel.rotation_euler.z - phase[key]) * wheel["teeth"] + (
                angles[-1] - angles[0]
            ) * primary["teeth"]
            if abs(residual) > 0.0002:
                raise ValueError("Unexpected angular ratio")
    if not all(a > b for a, b in zip(angles, angles[1:])):
        raise ValueError("Non-clockwise primary")
    return {"spokes": spokes, "parts": sorted(parts), "angles": angles, "camera": scene.camera.name}


def audit(root):
    folder = root / "reopen"
    folder.mkdir()
    before = open_asset(root / "dial.blend", 0)
    insert = open_asset(root / "insert.blend", 0)
    revised = open_asset(root / "alternate" / "dial.blend", 1)
    restored = open_asset(root / "dial.blend", 0)
    if not (
        before == restored
        and before["angles"] == insert["angles"]
        and before["parts"] == revised["parts"]
        and before["angles"] != revised["angles"]
    ):
        raise ValueError("Reopened revision mismatch")
    bpy.ops.wm.open_mainfile(filepath=str(root / "edit.blend"))
    for title, offset in (("Continuous", 0), ("Cut", 0), ("Cut +3", 3)):
        scene = bpy.data.scenes[title]
        bpy.context.window.scene = scene
        edit = make_timeline(
            cut_offset=offset, variant="continuous" if title == "Continuous" else "cut"
        )
        verify(scene, edit)
        bpy.ops.sound.mixdown(
            filepath=str(folder / (title + ".wav")),
            container="WAV",
            codec="PCM",
            format="S16",
            split_channels=False,
        )
        scene.render.image_settings.file_format = "PNG"
        for i in (0, 47, 48, 50, 51, 71, 72, 74, 75, 95):
            scene.frame_set(i + 1)
            scene.render.filepath = str(folder / f"{title}-{i}.png")
            bpy.ops.render.render(write_still=True, scene=title)
    # Now perform the trim on the original scene in memory. Confirm each
    # visible image from every strip and both trims, then undo and verify.
    scene = bpy.data.scenes["Cut"]
    strip = scene.sequence_editor.strips["Insert"]
    for delta in (3, 0):
        strip.frame_offset_start = 3 + delta
        strip.frame_offset_end = 3 - delta
        scene.timeline_markers["Insert"].frame = 49 + delta
        scene.timeline_markers["Return"].frame = 73 + delta
        verify(scene, make_timeline(cut_offset=delta))
    (folder / "assets.json").write_text(
        json.dumps(
            {
                "dial": before,
                "insert": insert,
                "revision": revised,
                "restored": restored == before,
                "trim_verified": True,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    audit(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
