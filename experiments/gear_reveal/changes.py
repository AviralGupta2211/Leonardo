"""Show what a revision changed, and why the untouched arm may look different.

For each frame it maps the pixels that moved by more than two steps of 255. Then it renders
two helpers from the saved project. The first tells which part each pixel shows. In the
second only the changed wheel gives light, so the arm is bright where it mirrors the wheel.

python -m experiments.gear_reveal.changes APPROVED_DIR REVISED_DIR OUT --frames 58,62,78
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from experiments.gear_reveal.render import frames as numbers
from experiments.gear_reveal.render import hold

STEP = 2.0


def _glow(bpy, name, color):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    emit, out = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeOutputMaterial")
    emit.inputs["Color"].default_value = (*color, 1)
    material.node_tree.links.new(emit.outputs[0], out.inputs[0])
    return material


def _paint(obj, material):
    for i in range(len(obj.data.materials)):
        obj.data.materials[i] = material


def helpers(take, out, wanted):
    """Render the part map and the light that the wheel alone gives. Runs inside Blender."""
    import bpy

    for kind in ("parts", "wheel-light"):
        bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
        scene = bpy.context.scene
        red, green, blue, white = (
            _glow(bpy, name, color)
            for name, color in (
                ("arm", (1, 0, 0)),
                ("wheel", (0, 1, 0)),
                ("rest", (0, 0, 1)),
                ("lamp", (1, 1, 1)),
            )
        )
        for obj in scene.objects:
            if obj.type == "LIGHT":
                obj.animation_data_clear()
                obj.hide_render = True
            if obj.type != "MESH":
                continue
            wheel = obj.get("leo_wheel") == "output"
            if kind == "parts":
                arm = obj.name.startswith("Arm |") and obj.name != "Arm | Column"
                _paint(obj, green if wheel else red if arm else blue)
            elif wheel:
                _paint(obj, white)
        scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0
        c = scene.cycles
        scene.use_nodes = c.use_adaptive_sampling = False
        hold(scene, 64 if kind == "parts" else 32)
        if kind == "parts":
            c.max_bounces = 0
        scene.view_settings.view_transform, scene.view_settings.look = "Raw", "None"
        for frame in wanted:
            scene.frame_set(frame)
            scene.render.filepath = str((Path(out) / f"{kind}-{frame:04d}.png").resolve())
            bpy.ops.render.render(write_still=True)


def picture(path):
    size = subprocess.run(
        [
            *("ffprobe", "-v", "error", "-show_entries", "stream=width,height"),
            *("-of", "csv=p=0", str(path)),
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    width, height = map(int, size.split(",")[:2])
    data = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(data, "<u2").reshape(height, width, 3).astype(np.float32) / 257


def save(path, x):
    height, width = x.shape[:2]
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24"),
            *("-s", f"{width}x{height}", "-i", "-", str(path)),
        ],
        input=np.clip(np.round(x), 0, 255).astype("u1").tobytes(),
        check=True,
    )


def grow(mask, reach):
    """Widen a mask. The denoiser spreads a change by a few pixels."""
    for _ in (0, 1):  # Along the columns, then along the rows.
        near = mask.copy()
        for k in range(1, reach + 1):
            near[k:] |= mask[:-k]
            near[:-k] |= mask[k:]
        mask = near.T
    return mask


def compare(before, after, folder, wanted):
    rows = []
    for frame in wanted:
        a, b = (picture(d / "frames" / f"{frame:04d}.png") for d in (before, after))
        parts = picture(folder / f"parts-{frame:04d}.png") / 255
        light = picture(folder / f"wheel-light-{frame:04d}.png").max(-1) / 255
        delta = np.abs(a - b).max(-1)
        moved = delta > STEP
        arm = parts[..., 0] > 0.999
        lit = grow(light > 0.002, 12)
        on_arm = moved & arm
        rows.append(
            {
                "frame": frame,
                "changed": float(moved.mean()),
                "largest_change": float(delta.max()),
                "arm_share": float(arm.mean()),
                "arm_pixels_changed": float(on_arm.sum() / max(arm.sum(), 1)),
                "largest_change_on_arm": float(delta[arm].max()) if arm.any() else 0.0,
                "changed_arm_pixels_that_see_the_wheel": float(
                    (on_arm & lit).sum() / max(on_arm.sum(), 1)
                ),
            }
        )
        grey = b.mean(-1, keepdims=True).repeat(3, -1) * 0.35
        heat = np.clip(delta / 60, 0, 1)[..., None]
        shown = grey * (1 - heat) + heat * np.array([255, 150, 40])
        shown[on_arm] = shown[on_arm] * 0.4 + np.array([60, 170, 255]) * 0.6
        save(folder / f"change-{frame:04d}.png", np.concatenate([a, b, shown], 1))
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frames", default="58,60,62,70,78,96")
    p.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.inside:
        helpers(a.after / "take.blend", a.out, numbers(a.frames))
    else:
        command = [sys.executable, "-m", "experiments.gear_reveal.changes", "--inside"]
        command += [str(a.before), str(a.after), str(a.out), "--frames", a.frames]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        result = compare(a.before, a.after, a.out, numbers(a.frames))
        (a.out / "changes.json").write_text(json.dumps(result, indent=1) + "\n")
        print(json.dumps(result, indent=1))
