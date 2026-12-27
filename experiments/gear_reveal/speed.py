"""Time four ways to render the frames that a hidden design change touches.

usual     the changed frames, whole, with Blender's own denoiser
marks     whole frames with fewer samples. The denoiser gets the tool marks and needs fewer
patch     the usual quality, but only where the change can be seen. Small previews of both
          projects find these places. A card in the lens's view stops all other camera rays,
          and there the old frame stays
both      patches with fewer samples and the tool marks

All ways use every core. The order turns around after each round. The error is measured
against raw references with many samples, so a faster way cannot hide a worse picture.

python -m experiments.gear_reveal.speed APPROVED_DIR REVISED_DIR OUT --frames 62,78,96 \\
    --crop teeth:96:300:420

With --profile the first of the frames is timed with one thing left out at a time instead.
With --curve 16,24,32,48 each crop is rendered with that many samples, to see how many it takes.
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
from experiments.gear_reveal.reference import SIZE, border, cut, error, pair, spots
from experiments.gear_reveal.render import frames

ARMS = ("usual", "marks", "patch", "both")
PREVIEW = 4  # The previews are this many times smaller.
PLAIN = 2.0  # Above this many steps of 255 a change gets fresh pixels.
MARGIN = 8  # Full pixels rendered around such a change for the soft edge.
FACES = 0.1525  # The card lies just above the faces of the wheels.
WHOLE = 0.9  # With more than this part open the whole frame is rendered.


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


def curve(take, crops, out, counts, samples):
    """Error by number of samples, with Blender's own denoiser and with the tool marks."""
    rows = []
    for crop in crops:
        one, two = pair(take, crop, out, samples)
        for way in ("own", "marks"):
            for count in counts:
                bpy, scene = _open(take, 100, count, own=way == "own")
                border(scene, crop)
                clock = perf_counter()
                _shoot(bpy, scene, crop[1], out)
                seconds = round(perf_counter() - clock, 2)
                made = picture(out / f"{crop[1]:04d}.png")
                row = {"crop": crop[0], "frame": crop[1], "way": way, "samples": count}
                rows.append(row | {"error": round(error(made, one, two), 3), "seconds": seconds})
                print(json.dumps(rows[-1]), flush=True)
    (out / "curve.json").write_text(json.dumps(rows, indent=1) + "\n")


def _card(bpy, scene, cells=32):
    """A card that fills the view. Only camera rays see it.

    It shows the old frame, so the denoiser meets a whole picture and no black edge.
    """
    corners = [v / -v.z for v in scene.camera.data.view_frame(scene=scene)]
    (left, low), (right, high) = ((f(v[i] for v in corners) for i in (0, 1)) for f in (min, max))
    places = [(x / cells, y / cells) for y in range(cells + 1) for x in range(cells + 1)]
    rays = [(left + (right - left) * u, low + (high - low) * v) for u, v in places]
    first = [y * (cells + 1) + x for y in range(cells) for x in range(cells)]
    mesh = bpy.data.meshes.new("Card")
    mesh.from_pydata(
        [(x, y, -1) for x, y in rays], [], [(n, n + 1, n + cells + 2, n + cells + 1) for n in first]
    )
    layer = mesh.uv_layers.new()
    for loop, spot in zip(mesh.loops, layer.data, strict=True):
        spot.uv = places[loop.vertex_index]
    card = bpy.data.objects.new("Card", mesh)
    scene.collection.objects.link(card)
    card.parent = scene.camera
    card.visible_diffuse = card.visible_glossy = card.visible_shadow = False
    card.visible_transmission = card.visible_volume_scatter = False
    material = bpy.data.materials.new("Card")
    material.use_nodes = True
    nodes, link = material.node_tree.nodes, material.node_tree.links.new
    nodes.clear()
    mix, out = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeOutputMaterial")
    glow, clear = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeBsdfTransparent")
    opening, old = nodes.new("ShaderNodeTexImage"), nodes.new("ShaderNodeTexImage")
    opening.interpolation, opening.extension = "Closest", "EXTEND"
    old.extension = "EXTEND"
    link(opening.outputs[0], mix.inputs[0])
    link(old.outputs[0], glow.inputs[0])
    link(glow.outputs[0], mix.inputs[1])
    link(clear.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs[0])
    mesh.materials.append(material)
    return mesh, rays, opening, old


def nearness(scene):
    """One over the distance to the faces of the wheels: a plane a * x + b * y + c in the view."""
    m = scene.camera.matrix_world
    drop = FACES - m.translation.z
    return m[2][0] / drop, m[2][1] / drop, -m[2][2] / drop


def _show(bpy, node, path, space):
    """Put another picture into a texture and forget the last one."""
    last = node.image
    node.image = bpy.data.images.load(str(Path(path).resolve()))
    node.image.colorspace_settings.name = space
    if last:
        bpy.data.images.remove(last)


def sharp(scene):
    """Distance from the lens to the plane in focus."""
    focus = scene.camera.data.dof.focus_object.matrix_world.translation
    return -(scene.camera.matrix_world.inverted() @ focus).z


def patches(take, wanted, out, masks, before, scale, samples, own):
    """Render the new project behind the card."""
    bpy, scene = _open(take, scale, samples, own)
    mesh, rays, opening, old = _card(bpy, scene)
    for frame in wanted:
        _show(bpy, opening, masks / f"open-{frame:04d}.png", "Non-Color")
        # Close enough to the light in the scene. These pixels only guide the denoiser.
        _show(bpy, old, before / f"{frame:04d}.png", "AgX Base sRGB")
        scene.frame_set(frame)
        a, b, c = nearness(scene)
        for vertex, (x, y) in zip(mesh.vertices, rays):
            far = 1 / max(a * x + b * y + c, 0.02)
            vertex.co = (x * far, y * far, -far)
        mesh.update()
        _shoot(bpy, scene, frame, out)


def lens_blur(take, wanted):
    """How far the lens blurs the edges on the card, by frame.

    In parts of the picture width the radius is the size of a plane p * u + q * v + r, with u
    and v from 0 to 1 across the picture, from the left and from the top.
    """
    _, scene = _open(take, 100)
    lens, out = scene.camera.data, {}
    for frame in wanted:
        scene.frame_set(frame)
        far, (a, b, c) = sharp(scene), nearness(scene)
        opening = lens.lens / 1000 / lens.dof.aperture_fstop
        most = opening / 2 * lens.lens / far / lens.sensor_width
        wide = lens.sensor_width / lens.lens
        high = wide * scene.render.resolution_y / scene.render.resolution_x
        a, b, c = a * wide, -b * high, c - a * wide / 2 + b * high / 2
        out[frame] = [most * far * a, most * far * b, most * (far * c - 1)]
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
    paste, needed = grow(seen, margin // 2), grow(seen, margin)
    height, width = seen.shape
    v, u = (np.indices(seen.shape) + 0.5) / np.array([height, width])[:, None, None]
    spread = np.ceil(np.abs(reach[0] * u + reach[1] * v + reach[2]) * width).astype(int)
    opening = np.zeros_like(seen)
    for n in np.unique(spread[needed]):
        opening |= grow(needed & (spread == n), n + 1)
    if opening.mean() > WHOLE:
        paste[:] = opening[:] = True
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray"]
    command += ["-s", f"{opening.shape[1]}x{opening.shape[0]}", "-i", "-"]
    data = (opening * 255).astype("u1").tobytes()
    subprocess.run([*command, str(folder / f"open-{after.name}")], input=data, check=True)
    return paste, float(opening.mean())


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
    """Run one part in a process of its own. Returns its peak memory in MB."""
    command = [sys.executable, "-m", "experiments.gear_reveal.speed", "--inside", name]
    command += [take, take, out, "--frames", ",".join(map(str, wanted)), "--scale", scale, *more]
    command = list(map(str, command))
    step = subprocess.Popen(command, stdout=subprocess.DEVNULL)
    _, status, used = os.wait4(step.pid, 0)
    step.returncode = os.waitstatus_to_exitcode(status)
    if step.returncode:
        raise subprocess.CalledProcessError(step.returncode, command)
    return used.ru_maxrss / 1024


def run(arm, before, after, wanted, out, scale, fewer):
    """Make the changed frames in one of four ways. Returns what it took."""
    out.mkdir(parents=True)
    how = ("--fewer", fewer) if arm in ("marks", "both") else ("--own",)
    take, opening = after / "take.blend", [1.0]
    clock = perf_counter()
    if arm in ("usual", "marks"):
        peaks = [_step("whole", take, wanted, out, scale, *how)]
    else:
        peaks, opening = _patched(before, take, wanted, out, scale, how)
    seconds = perf_counter() - clock
    files = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    return {
        "seconds": round(seconds, 2),
        "open": round(float(np.mean(opening)), 3),
        "peak_memory_mb": round(max(peaks)),
        "files_mb": round(files / 1e6, 1),
    }


def _patched(before, take, wanted, out, scale, how):
    folders = {name: out / name for name in ("old", "new", "masks", "patches")}
    for folder in folders.values():
        folder.mkdir()
    peaks = [
        _step("preview", source, wanted, folders[name], scale)
        for name, source in (("old", before / "take.blend"), ("new", take))
    ]
    # The blur of the card follows from the lens alone, so it needs no measuring in the picture.
    reach = json.loads((out.parents[1] / "lens.json").read_text())
    found = {}
    for frame in wanted:
        name = f"{frame:04d}.png"
        pictures = (folders["old"] / name, folders["new"] / name)
        found[frame] = find(*pictures, folders["masks"], reach[str(frame)], PREVIEW)
    more = ("--masks", folders["masks"], "--old", before / "frames", *how)
    touched = [frame for frame, (paste, _) in found.items() if paste.any()]
    if touched:
        peaks.append(_step("patches", take, touched, folders["patches"], scale, *more))
    for frame, (paste, _) in found.items():
        name = f"{frame:04d}.png"
        if frame not in touched:
            shutil.copy(before / "frames" / name, out / name)
            continue
        old, new = picture(before / "frames" / name), picture(folders["patches"] / name)
        soft = enlarge(blur(paste.astype(np.float32), 1), old.shape[:2])[..., None]
        write(out / name, old + (new - old) * soft)
    return peaks, [opening for *_, opening in found.values()]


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
    p.add_argument("--curve", type=frames, help="sample counts to compare on the crops")
    p.add_argument("--masks", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--old", type=Path, help=argparse.SUPPRESS)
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
        return patches(a.after, wanted, a.out, a.masks, a.old, a.scale, samples, a.own)

    a.out.mkdir(parents=True, exist_ok=True)
    if a.profile:
        return profile(a.after / "take.blend", wanted[0], a.out, a.scale)
    if a.curve:
        return curve(a.after / "take.blend", a.crop, a.out, a.curve, a.samples)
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
            row = run(arm, before, a.after, wanted, out, a.scale, a.fewer)
            rows.append({"round": number, "arm": arm, **row, "load_before": round(load, 2)})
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
