"""Time four ways to render the frames that a hidden design change touches.

plain     the changed frames, one after the other, each on all cores: the usual way
spread    the same frames, one process for each core. Every pixel stays the same
patch     small previews of both projects show where the change can be seen. A card in front
          of the lens stops all other camera rays, and the old frame fills those places
both      patches, one process for each core

python -m experiments.gear_reveal.speed APPROVED_DIR REVISED_DIR OUT --frames 58,66,78,96
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from experiments.gear_reveal.changes import grow, picture

ARMS = ("plain", "spread", "patch", "both")
PREVIEW = 4  # The previews are this many times smaller.
FAINT = 2.0  # A change below this many steps of 255 does not count.
MARGIN = 32  # Full pixels rendered around the change for the denoiser and the soft edge.


def _open(take, scale, threads):
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene = bpy.context.scene
    scene.render.resolution_percentage = scale
    if threads:
        scene.render.threads_mode, scene.render.threads = "FIXED", threads
    return bpy, scene


def preview(take, wanted, out, scale, threads):
    """Small quick pictures. Equal random numbers keep them equal where little changed."""
    bpy, scene = _open(take, scale // PREVIEW, threads)
    c = scene.cycles
    c.samples, c.use_adaptive_sampling = 16, False
    for frame in wanted:
        scene.frame_set(frame)
        scene.render.filepath = str((out / f"{frame:04d}.png").resolve())
        bpy.ops.render.render(write_still=True)


def _card(bpy, scene, at):
    """A card that fills the view. Only camera rays see it. Its picture says where it is open."""
    eye = scene.camera
    corners = [v * (at / -v.z) for v in eye.data.view_frame(scene=scene)]
    mesh = bpy.data.meshes.new("Card")
    mesh.from_pydata([tuple(v) for v in corners], [], [(0, 1, 2, 3)])
    layer = mesh.uv_layers.new()
    for loop, uv in zip(layer.data, ((1, 1), (1, 0), (0, 0), (0, 1))):
        loop.uv = uv
    card = bpy.data.objects.new("Card", mesh)
    scene.collection.objects.link(card)
    card.parent = eye
    card.visible_diffuse = card.visible_glossy = card.visible_shadow = False
    card.visible_transmission = card.visible_volume_scatter = False
    material = bpy.data.materials.new("Card")
    material.use_nodes = True
    nodes, link = material.node_tree.nodes, material.node_tree.links.new
    nodes.clear()
    mix, out = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeOutputMaterial")
    black, clear = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeBsdfTransparent")
    black.inputs[0].default_value = (0, 0, 0, 1)
    image = nodes.new("ShaderNodeTexImage")
    image.interpolation, image.extension = "Closest", "EXTEND"
    for a, b in ((image.outputs[0], mix.inputs[0]), (black.outputs[0], mix.inputs[1])):
        link(a, b)
    link(clear.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs[0])
    mesh.materials.append(material)
    return image


def patches(take, wanted, out, masks, scale, threads, at):
    """Render the new project behind the card."""
    bpy, scene = _open(take, scale, threads)
    image = _card(bpy, scene, at)
    for frame in wanted:
        old = image.image
        image.image = bpy.data.images.load(str((masks / f"open-{frame:04d}.png").resolve()))
        image.image.colorspace_settings.name = "Non-Color"
        if old:
            bpy.data.images.remove(old)
        scene.frame_set(frame)
        scene.render.filepath = str((out / f"{frame:04d}.png").resolve())
        bpy.ops.render.render(write_still=True)


def blur(x, reach):
    """Box mean over a square of 2 * reach + 1 pixels."""
    for axis in (0, 1):
        pad = [(reach + 1, reach) if i == axis else (0, 0) for i in range(2)]
        total = np.cumsum(np.pad(x, pad, "edge"), axis)
        n = x.shape[axis]
        x = np.take(total, range(2 * reach + 1, 2 * reach + 1 + n), axis)
        x = (x - np.take(total, range(n), axis)) / (2 * reach + 1)
    return x


def lens_blur(scene_file, wanted, at):
    """Largest blur radius of the card in parts of the picture width, over all frames."""
    _, scene = _open(scene_file, 100, 0)
    lens = scene.camera.data
    worst = 0.0
    for frame in wanted:
        scene.frame_set(frame)
        focus = lens.dof.focus_object.matrix_world.translation
        eye = scene.camera.matrix_world
        far = -(eye.inverted() @ focus).z
        f = lens.lens / 1000
        opening = f / lens.dof.aperture_fstop
        worst = max(worst, opening / 2 * f / far * abs(far - at) / at / (lens.sensor_width / 1000))
    return worst


def find(before, after, frame, folder, shape, reach):
    """Where can the change be seen? Writes the open part of the card, returns the paste mask."""
    a, b = (picture(d / f"{frame:04d}.png") for d in (before, after))
    seen = blur(np.abs(a - b).max(-1), 1) > FAINT
    height, width = shape
    step = height / seen.shape[0]
    rows = np.minimum((np.arange(height) / step).astype(int), seen.shape[0] - 1)
    cols = np.minimum((np.arange(width) / step).astype(int), seen.shape[1] - 1)
    small_margin = int(np.ceil(MARGIN / step))
    paste = grow(seen, small_margin // 2)
    opening = grow(seen, small_margin + int(np.ceil(reach * seen.shape[1])) + 2)
    subprocess.run(
        [
            *("ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray"),
            *("-s", f"{opening.shape[1]}x{opening.shape[0]}", "-i", "-"),
            str(folder / f"open-{frame:04d}.png"),
        ],
        input=(opening * 255).astype("u1").tobytes(),
        check=True,
    )
    soft = blur(paste[rows][:, cols].astype(np.float32), max(1, MARGIN // 4))
    return soft, float(opening.mean())


def write(path, x):
    """Save a 16-bit picture given in steps of 255."""
    height, width = x.shape[:2]
    data = np.round(np.clip(x, 0, 255) * 257).astype("<u2").tobytes()
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le"]
    command += ["-s", f"{width}x{height}", "-i", "-", str(path)]
    subprocess.run(command, input=data, check=True)


def _start(step, take, wanted, out, scale, threads, *more):
    command = [sys.executable, "-m", "experiments.gear_reveal.speed", "--inside", step]
    command += [take, take, out, "--frames", ",".join(map(str, wanted))]
    command += ["--scale", scale, "--threads", threads, *more]
    return subprocess.Popen(list(map(str, command)), stdout=subprocess.DEVNULL)


def _wait(jobs):
    codes = [job.wait() for job in jobs]
    if any(codes):
        raise ValueError("A render failed")


def run(arm, before, after, wanted, out, scale, at, reach):
    """Make the changed frames in one of four ways. Returns the seconds and the open share."""
    cores = os.cpu_count()
    share = min(cores, len(wanted)) if arm in ("spread", "both") else 1
    threads = 1 if share > 1 else cores
    groups = [wanted[i::share] for i in range(share)]
    out.mkdir(parents=True)
    clock = perf_counter()
    take = after / "take.blend"
    if arm in ("plain", "spread"):
        _wait([_start("render", take, g, out, scale, threads) for g in groups])
        return perf_counter() - clock, 1.0
    folders = {name: out / name for name in ("old", "new", "masks", "patches")}
    for folder in folders.values():
        folder.mkdir()
    for name, source in (("old", before / "take.blend"), ("new", take)):
        _wait([_start("preview", source, g, folders[name], scale, threads) for g in groups])
    shot = json.loads((after / "shot.json").read_text())
    shape = [round(v * scale / 100) for v in reversed(shot["size"])]
    found = {
        f: find(folders["old"], folders["new"], f, folders["masks"], shape, reach) for f in wanted
    }
    more = ("--masks", folders["masks"], "--at", at)
    _wait([_start("patches", take, g, folders["patches"], scale, threads, *more) for g in groups])
    for frame, (soft, _) in found.items():
        name = f"{frame:04d}.png"
        old, new = picture(before / "frames" / name), picture(folders["patches"] / name)
        write(out / name, old + (new - old) * soft[..., None])
    seconds = perf_counter() - clock
    return seconds, float(np.mean([opening for _, opening in found.values()]))


def differ(a, b):
    d = np.abs(a - b)
    return {
        "rmse": round(float(np.sqrt((d**2).mean())), 3),
        "p99.9": round(float(np.percentile(d, 99.9)), 2),
        "largest": round(float(d.max()), 1),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frames", default="58,66,78,96")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--at", type=float, default=0.5, help="distance of the card from the lens")
    p.add_argument("--threads", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--masks", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--inside", choices=("render", "preview", "patches"), help=argparse.SUPPRESS)
    a = p.parse_args()
    wanted = [int(f) for f in a.frames.split(",")]
    if a.inside == "preview":
        return preview(a.after, wanted, a.out, a.scale, a.threads)
    if a.inside == "patches":
        return patches(a.after, wanted, a.out, a.masks, a.scale, a.threads, a.at)
    if a.inside == "render":
        from experiments.gear_reveal.render import render

        def keep(frame, path, _):
            os.replace(path, a.out / f"{frame:04d}.png")

        return render(a.after, wanted, a.out, keep, a.scale, None, a.threads)

    a.out.mkdir(parents=True, exist_ok=True)
    before = a.before
    if a.scale != 100:
        # Trials at another size need old frames of that size.
        before = a.out / "before"
        if not before.exists():
            (before / "frames").mkdir(parents=True)
            shutil.copy(a.before / "take.blend", before)
            _wait([_start("render", before / "take.blend", wanted, before / "frames", a.scale, 0)])
    reach = lens_blur(a.after / "take.blend", wanted, a.at)
    rows = []
    for number in range(a.rounds):
        order = ARMS if number % 2 == 0 else ARMS[::-1]
        for arm in order:
            out = a.out / f"round-{number + 1}" / arm
            seconds, opening = run(arm, before, a.after, wanted, out, a.scale, a.at, reach)
            rows.append({"round": number + 1, "arm": arm, "seconds": round(seconds, 2)})
            rows[-1]["open"] = round(opening, 3)
            print(json.dumps(rows[-1]), flush=True)
    first = a.out / "round-1"
    quality = {
        arm: {
            f: differ(*(picture(first / name / f"{f:04d}.png") for name in ("plain", arm)))
            for f in wanted
        }
        for arm in ARMS[1:]
    }
    middle = {
        arm: float(np.median([r["seconds"] for r in rows if r["arm"] == arm])) for arm in ARMS
    }
    report = {
        "frames": wanted,
        "scale": a.scale,
        "cores": os.cpu_count(),
        "load_before": os.getloadavg()[0],
        "trials": rows,
        "median_seconds": middle,
        "times_faster": {arm: round(middle["plain"] / middle[arm], 3) for arm in ARMS},
        "against_plain": quality,
    }
    (a.out / "speed.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: report[k] for k in ("median_seconds", "times_faster")}, indent=1))


if __name__ == "__main__":
    main()
