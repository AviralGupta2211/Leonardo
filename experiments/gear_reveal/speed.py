"""Time four ways to render the frames that a hidden design change touches.

usual     the changed frames, whole, with Blender's own denoiser
marks     whole frames with fewer samples. The denoiser gets the tool marks and needs fewer
patch     the usual quality, but only where the change can be seen. Small previews of both
          projects find these places. A card in the lens's view stops all other camera rays.
          There the old frame stays, plus the faint change that the previews show
both      patches with fewer samples and the tool marks

All ways use every core. The order turns around after each round. The error is measured
against raw references with many samples, so a faster way cannot hide a worse picture.

python -m experiments.gear_reveal.speed APPROVED_DIR REVISED_DIR OUT --frames 62,78,96 \\
    --crop teeth:96:300:420

With --profile the first of the frames is timed with one thing left out at a time instead.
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
from experiments.gear_reveal.reference import SIZE, cut, error, pair, spots

ARMS = ("usual", "marks", "patch", "both")
PREVIEW = 4  # The previews are this many times smaller.
PLAIN = 5.0  # Above this many steps of 255 a change gets fresh pixels.
MARGIN = 32  # Full pixels rendered around such a change for the denoiser and the soft edge.
CARD = 0.7  # The card stands at this part of the distance to the sharp plane.


def _open(take, scale, samples=None, own=False):
    """Open a project. With own=True Blender denoises in its usual way."""
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene = bpy.context.scene
    scene.render.resolution_percentage = scale
    c = scene.cycles
    if samples:
        c.samples = samples
    if own:
        scene.use_nodes = False
        layer = scene.view_layers[0]
        while layer.aovs:
            layer.aovs.remove(layer.aovs[0])
        c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
        c.denoising_input_passes, c.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
    return bpy, scene


def _shoot(bpy, scene, frame, out):
    scene.frame_set(frame)
    scene.render.filepath = str((Path(out) / f"{frame:04d}.png").resolve())
    bpy.ops.render.render(write_still=True)


def whole(take, wanted, out, scale, samples, own):
    bpy, scene = _open(take, scale, samples, own)
    for frame in wanted:
        _shoot(bpy, scene, frame, out)


def preview(take, wanted, out, scale):
    """Small quick pictures. Equal random numbers keep them equal where little changed."""
    bpy, scene = _open(take, scale // PREVIEW, 16)
    scene.cycles.use_adaptive_sampling = False
    for frame in wanted:
        _shoot(bpy, scene, frame, out)


def profile(take, frame, out, scale):
    """Seconds for one whole frame, then with one thing left out at a time."""
    bpy, scene = _open(take, scale)
    c = scene.cycles
    full, bounces = c.samples, c.max_bounces
    ways = {
        "everything": (full, bounces, True),
        "without the denoiser": (full, bounces, False),
        "one sample": (1, bounces, False),
        "no second bounce": (full, 1, False),
    }
    seconds = {}
    _shoot(bpy, scene, frame, out)  # The first render also loads and compiles.
    for name, way in ways.items():
        c.samples, c.max_bounces, scene.use_nodes = way
        clock = perf_counter()
        _shoot(bpy, scene, frame, out)
        seconds[name] = round(perf_counter() - clock, 2)
    report = {"frame": frame, "scale": scale, "samples": full, "seconds": seconds}
    (out / "profile.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report))


def _card(bpy, scene):
    """A card that fills the view at distance 1. Only camera rays see it."""
    eye = scene.camera
    corners = [v / -v.z for v in eye.data.view_frame(scene=scene)]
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
    return card, image


def sharp(scene):
    """Distance from the lens to the plane in focus."""
    focus = scene.camera.data.dof.focus_object.matrix_world.translation
    return -(scene.camera.matrix_world.inverted() @ focus).z


def patches(take, wanted, out, masks, scale, samples, own):
    """Render the new project behind the card."""
    bpy, scene = _open(take, scale, samples, own)
    card, image = _card(bpy, scene)
    for frame in wanted:
        old = image.image
        image.image = bpy.data.images.load(str((masks / f"open-{frame:04d}.png").resolve()))
        image.image.colorspace_settings.name = "Non-Color"
        if old:
            bpy.data.images.remove(old)
        scene.frame_set(frame)
        card.scale = [CARD * sharp(scene)] * 3
        _shoot(bpy, scene, frame, out)


def lens_blur(take, wanted):
    """Blur radius of the card's edges in parts of the picture width, by frame."""
    _, scene = _open(take, 100)
    lens, out = scene.camera.data, {}
    f = lens.lens / 1000
    for frame in wanted:
        scene.frame_set(frame)
        far = sharp(scene)
        opening = f / lens.dof.aperture_fstop
        out[frame] = opening / 2 * f / far * (1 - CARD) / CARD / (lens.sensor_width / 1000)
    return out


def blur(x, reach):
    """Box mean over a square of 2 * reach + 1 pixels."""
    for axis in (0, 1):
        pad = [(reach + 1, reach) if i == axis else (0, 0) for i in range(x.ndim)]
        total = np.cumsum(np.pad(x, pad, "edge"), axis, dtype=np.float64)
        n = x.shape[axis]
        x = np.take(total, range(2 * reach + 1, 2 * reach + 1 + n), axis)
        x = ((x - np.take(total, range(n), axis)) / (2 * reach + 1)).astype(np.float32)
    return x


def find(before, after, folder, reach, step):
    """Where does the change need fresh pixels? Writes the open part of the card."""
    a, b = (picture(p) for p in (before, after))
    seen = blur(np.abs(a - b).max(-1), 1) > PLAIN
    margin = int(np.ceil(MARGIN / step))
    paste = grow(seen, margin // 2)
    opening = grow(seen, margin + int(np.ceil(reach * seen.shape[1])) + 1)
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray"]
    command += ["-s", f"{opening.shape[1]}x{opening.shape[0]}", "-i", "-"]
    data = (opening * 255).astype("u1").tobytes()
    subprocess.run([*command, str(folder / f"open-{after.name}")], input=data, check=True)
    return b - a, paste, float(opening.mean())


def enlarge(x, shape):
    """Repeat each small pixel, then smooth away the steps."""
    step = shape[0] / x.shape[0]
    rows, cols = (
        np.minimum((np.arange(n) / step).astype(int), m - 1) for n, m in zip(shape, x.shape)
    )
    return blur(x[rows][:, cols].astype(np.float32), max(1, round(step / 2)))


def write(path, x):
    """Save a 16-bit picture given in steps of 255."""
    height, width = x.shape[:2]
    data = np.round(np.clip(x, 0, 255) * 257).astype("<u2").tobytes()
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le"]
    command += ["-s", f"{width}x{height}", "-i", "-", str(path)]
    subprocess.run(command, input=data, check=True)


def _step(name, take, wanted, out, scale, *more):
    command = [sys.executable, "-m", "experiments.gear_reveal.speed", "--inside", name]
    command += [take, take, out, "--frames", ",".join(map(str, wanted)), "--scale", scale, *more]
    subprocess.run(list(map(str, command)), check=True, stdout=subprocess.DEVNULL)


def run(arm, before, after, wanted, out, scale, fewer):
    """Make the changed frames in one of four ways. Returns the seconds and the open share."""
    out.mkdir(parents=True)
    how = ("--fewer", fewer) if arm in ("marks", "both") else ("--own",)
    take = after / "take.blend"
    clock = perf_counter()
    if arm in ("usual", "marks"):
        _step("whole", take, wanted, out, scale, *how)
        return perf_counter() - clock, 1.0
    folders = {name: out / name for name in ("old", "new", "masks", "patches")}
    for folder in folders.values():
        folder.mkdir()
    for name, source in (("old", before / "take.blend"), ("new", take)):
        _step("preview", source, wanted, folders[name], scale)
    # The blur of the card follows from the lens alone, so it needs no measuring in the picture.
    reach = json.loads((out.parents[1] / "lens.json").read_text())
    found = {}
    for frame in wanted:
        name = f"{frame:04d}.png"
        pictures = (folders["old"] / name, folders["new"] / name)
        found[frame] = find(*pictures, folders["masks"], reach[str(frame)], PREVIEW)
    _step("patches", take, wanted, folders["patches"], scale, "--masks", folders["masks"], *how)
    for frame, (faint, paste, _) in found.items():
        name = f"{frame:04d}.png"
        old, new = picture(before / "frames" / name), picture(folders["patches"] / name)
        soft = enlarge(blur(paste.astype(np.float32), 1), old.shape[:2])[..., None]
        held = old + enlarge(faint, old.shape[:2])
        write(out / name, held + (new - held) * soft)
    seconds = perf_counter() - clock
    return seconds, float(np.mean([opening for *_, opening in found.values()]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frames", default="62,78,96")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--fewer", type=int, default=32, help="samples when the marks help")
    p.add_argument("--arms", default=",".join(ARMS))
    p.add_argument("--crop", type=spots, action="extend", default=[], metavar="NAME:FRAMES:X:Y")
    p.add_argument("--samples", type=int, default=512, help="samples of each reference")
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--profile", action="store_true", help="time the parts of one frame")
    p.add_argument("--masks", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--own", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--inside", choices=("whole", "preview", "patches"), help=argparse.SUPPRESS)
    a = p.parse_args()
    wanted, arms = [int(f) for f in a.frames.split(",")], a.arms.split(",")
    samples = None if a.own else a.fewer
    if a.inside == "whole":
        return whole(a.after, wanted, a.out, a.scale, samples, a.own)
    if a.inside == "preview":
        return preview(a.after, wanted, a.out, a.scale)
    if a.inside == "patches":
        return patches(a.after, wanted, a.out, a.masks, a.scale, samples, a.own)

    a.out.mkdir(parents=True, exist_ok=True)
    if a.profile:
        return profile(a.after / "take.blend", wanted[0], a.out, a.scale)
    before = a.before
    if a.scale != 100:
        # Trials at another size need old frames of that size.
        before = a.out / "before"
        if not before.exists():
            (before / "frames").mkdir(parents=True)
            shutil.copy(a.before / "take.blend", before)
            full = json.loads((a.before / "shot.json").read_text())["render"]["samples"]
            held = before / "take.blend"
            _step("whole", held, wanted, before / "frames", a.scale, "--fewer", full)
    (a.out / "lens.json").write_text(json.dumps(lens_blur(a.after / "take.blend", wanted)))
    rows = []
    for number in range(1, a.rounds + 1):
        for arm in arms if number % 2 else arms[::-1]:
            load = os.getloadavg()[0]
            out = a.out / f"round-{number}" / arm
            seconds, opening = run(arm, before, a.after, wanted, out, a.scale, a.fewer)
            rows.append({"round": number, "arm": arm, "seconds": round(seconds, 2)})
            rows[-1] |= {"open": round(opening, 3), "load_before": round(load, 2)}
            print(json.dumps(rows[-1]), flush=True)
    middle = {
        arm: float(np.median([r["seconds"] for r in rows if r["arm"] == arm])) for arm in arms
    }
    report = {
        "frames": wanted,
        "scale": a.scale,
        "fewer_samples": a.fewer,
        "cores": os.cpu_count(),
        "trials": rows,
        "median_seconds": middle,
        "times_faster": {arm: round(middle[arms[0]] / middle[arm], 3) for arm in arms},
        "error": [],
    }
    for crop in a.crop if a.scale == 100 else []:
        name, frame, x, y = crop
        one, two = pair(a.after / "take.blend", crop, a.out, a.samples)
        row = {"crop": name, "frame": frame, "at": [x, y], "size": SIZE}
        row["reference_noise"] = round(float(np.sqrt(np.mean((one - two) ** 2))) / 2, 3)
        for arm in arms:
            made = picture(a.out / "round-1" / arm / f"{frame:04d}.png")
            row[arm] = round(error(cut(made, crop), one, two), 3)
        report["error"].append(row)
    (a.out / "speed.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: report[k] for k in ("times_faster", "error")}, indent=1))


if __name__ == "__main__":
    main()
