"""Render a hidden design change again only where it changes the light.

Blender gives each pixel the same random numbers every time. A light path that never meets
the changed wheel therefore comes out the same to the last bit, and in the difference of two
quick renders only real changes are left. Two samples in every pixel are enough to see where
the picture changes. These places are rendered again in full, with the very samples of a
whole new frame. The lens sees them through two stencils that stop other camera rays. One
stands in the plane of focus, where its edges are sharp. The other lies on the wheels and
works for what is nearer. The denoiser then gets one whole picture of old and new pixels.

python -m experiments.gear_reveal.paths notes APPROVED.blend NOTES --frames 62,78
python -m experiments.gear_reveal.paths revise REVISED.blend OUT --notes NOTES --frames 62,78
"""

import argparse
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import numpy as np

from experiments.gear_reveal.changes import grow, picture
from experiments.gear_reveal.render import frames, go_to, hold
from experiments.gear_reveal.store import Mismatch, sha256

PILOT = 2  # Samples in every pixel that look for a change.
# A pixel is rendered again when a square around it changes by more than so many steps of 255.
LIMITS = {3: 8, 5: 4, 9: 2, 17: 1}
REACH = 11  # Pixels around such a place that also get fresh samples.
CELL = 2  # The stencils are made of squares this many pixels wide.
FACES = 0.1525  # One of them lies just above the faces of the wheels.
WHOLE = 0.9  # With more than this part open the whole frame is rendered.
KINDS = ("color", "tint", "normal")


def open_take(take, scale=100, samples=None, own=False):
    """Open a project. With own=True Blender denoises in its usual way."""
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(take).resolve()), use_scripts=False)
    scene = bpy.context.scene
    scene.render.resolution_percentage = scale
    c = scene.cycles
    if samples:
        hold(scene, samples)
    if own:
        scene.use_nodes = False
        layer = scene.view_layers[0]
        while layer.aovs:
            layer.aovs.remove(layer.aovs[0])
        c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
        c.denoising_input_passes, c.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
    return bpy, scene


def shoot(bpy, scene, frame, out):
    go_to(scene, frame)
    scene.render.filepath = str((Path(out) / f"{frame:04d}.png").resolve())
    bpy.ops.render.render(write_still=True)


def _keep(scene, out, own=False, kinds=KINDS):
    """Also write what the denoiser gets: the raw light and its two guides."""
    names = ("Image", "Surface color", "Surface normal")
    if own:
        names = ("Noisy Image", "Denoising Albedo", "Denoising Normal")
        scene.view_layers[0].cycles.denoising_store_passes = scene.use_nodes = True
    nodes, link = scene.node_tree.nodes, scene.node_tree.links.new
    layers = next(n for n in nodes if n.bl_idname == "CompositorNodeRLayers")
    if own:
        nodes.remove(next(n for n in nodes if n.bl_idname == "CompositorNodeDenoise"))
        last = next(n for n in nodes if n.bl_idname == "CompositorNodeComposite")
        link(layers.outputs["Image"], last.inputs[0])
    files = nodes.new("CompositorNodeOutputFile")
    files.base_path = str(Path(out).resolve())
    files.format.file_format, files.format.color_depth = "OPEN_EXR", "16"
    files.file_slots.clear()
    for kind, name in zip(KINDS, names, strict=True):
        if kind in kinds:
            files.file_slots.new(kind + "-")
            link(layers.outputs[name], files.inputs[kind + "-"])


def _no_denoiser(scene, own):
    """Render the raw light alone. The guides stay on offer."""
    nodes = scene.node_tree.nodes
    for node in list(nodes):
        if node.bl_idname in ("CompositorNodeDenoise", "CompositorNodeComposite"):
            nodes.remove(node)
    if own:
        layers = next(n for n in nodes if n.bl_idname == "CompositorNodeRLayers")
        files = next(n for n in nodes if n.bl_idname == "CompositorNodeOutputFile")
        scene.cycles.use_denoising = False
        if "color-" in files.inputs:
            scene.node_tree.links.new(layers.outputs["Image"], files.inputs["color-"])


def _pilot(take, wanted, out, scale):
    """A few samples in every pixel. Both projects must use the same settings here."""
    bpy, scene = open_take(take, scale, PILOT)
    scene.cycles.use_adaptive_sampling = False
    layer = scene.view_layers[0]
    while layer.aovs:
        layer.aovs.remove(layer.aovs[0])
    _keep(scene, out, kinds=KINDS[:1])
    _no_denoiser(scene, False)
    for frame in wanted:
        scene.frame_set(frame)
        bpy.ops.render.render()


def notes(take, wanted, out, scale=100, samples=None, own=False):
    """Render whole frames of the approved take and keep what a later change can use."""
    bpy, scene = open_take(take, scale, samples, own)
    _keep(scene, out / "raw", own)
    for frame in wanted:
        shoot(bpy, scene, frame, out)
    _pilot(take, wanted, out / "pilot", scale)
    files = {str(p.relative_to(out)): sha256(p) for p in sorted(out.rglob("*.*"))}
    record = {"project": sha256(take), "how": [scale, samples, own], "files": files}
    (out / "notes.json").write_text(json.dumps(record, indent=1) + "\n")


def trusted(held, wanted, how):
    """Refuse notes with other settings, and files that changed since they were made."""
    record = json.loads((held / "notes.json").read_text())
    if record["how"] != how:
        raise Mismatch("The notes were made with other settings")
    for frame in wanted:
        kinds = (f"raw/{kind}-{frame:04d}.exr" for kind in KINDS)
        for name in (f"{frame:04d}.png", f"pilot/color-{frame:04d}.exr", *kinds):
            if record["files"].get(name) != sha256(held / name):
                raise Mismatch(f"{name} is not the one that the notes name")


def light(path):
    """Read one of the raw pictures."""
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream=width,height"]
    size = subprocess.run(
        [*probe, "-of", "csv=p=0", str(path)], check=True, capture_output=True, text=True
    ).stdout
    width, height = map(int, size.strip().split(",")[:2])
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo"]
    data = subprocess.run(
        [*command, "-pix_fmt", "gbrpf32le", "-"], check=True, capture_output=True
    ).stdout
    return np.frombuffer(data, "<f4").reshape(3, height, width)


def tones(bpy, scene, out):
    """How the film shows light: stops, and what comes out in steps of 255."""
    stops = np.linspace(-12, 8, 1024, dtype=np.float32)
    pixels = np.ones((stops.size, 4), np.float32)
    pixels[:, :3] = np.exp2(stops)[:, None]
    image = bpy.data.images.new("Tones", stops.size, 1, float_buffer=True)
    image.pixels.foreach_set(pixels.ravel())
    image.save_render(str(Path(out).resolve()), scene=scene)
    return stops, picture(out)[0, :, 1]


def mean(x, side):
    """Average over a square around each pixel, for pictures one after the other."""
    half = side // 2
    for axis in (1, 2):
        pad = [(half + 1, half) if i == axis else (0, 0) for i in range(3)]
        total = np.cumsum(np.pad(x, pad, "edge"), axis, dtype=np.float64)
        x = (
            total.take(range(side, total.shape[axis]), axis)
            - total.take(range(total.shape[axis] - side), axis)
        ) / side
    return x.astype(np.float32)


def changed(before, after, shown):
    """Pixels where the film would show a change, and their neighbours. The undo finds the same.

    When this leaves too little to keep, it is every pixel.
    """
    level = np.maximum(mean(before, 9), mean(after, 9))
    dark = 2.0 ** shown[0][0]

    def show(light):
        return np.interp(np.log2(np.maximum(light, dark)), *shown)

    now, gain = show(level), after - before

    def seen(side):
        step = mean(gain, side)
        ways = (np.abs(show(level + s) - now).max(0) for s in (step, -step))
        return np.logical_or(*(way > LIMITS[side] for way in ways))

    with ThreadPoolExecutor() as pool:
        found = grow(np.logical_or.reduce(list(pool.map(seen, LIMITS))), REACH)
    return np.ones_like(found) if openings(found).mean() > WHOLE else found


def nearness(scene):
    """One over the distance to the faces of the wheels: a plane a * x + b * y + c in the view."""
    m = scene.camera.matrix_world
    drop = FACES - m.translation.z
    return m[2][0] / drop, m[2][1] / drop, -m[2][2] / drop


def sharp(scene):
    """Distance from the lens to the plane in focus."""
    focus = scene.camera.data.dof.focus_object.matrix_world.translation
    return -(scene.camera.matrix_world.inverted() @ focus).z


def lens_blur(scene):
    """How far the lens blurs the edges of the stencil on the wheels, in parts of the width.

    The radius is the size of a plane p * u + q * v + r, with u and v from 0 to 1 across the
    picture, from the left and from the top.
    """
    lens, far, (a, b, c) = scene.camera.data, sharp(scene), nearness(scene)
    most = lens.lens / 1000 / lens.dof.aperture_fstop / 2 * lens.lens / far / lens.sensor_width
    wide = lens.sensor_width / lens.lens
    high = wide * scene.render.resolution_y / scene.render.resolution_x
    a, b, c = a * wide, -b * high, c - a * wide / 2 + b * high / 2
    return most * far * a, most * far * b, most * (far * c - 1)


def openings(needed, blur=(0, 0, 0)):
    """The squares of a stencil that every camera ray of the needed pixels passes through."""
    height, width = needed.shape
    rows, cols = -(-height // CELL), -(-width // CELL)
    whole = np.zeros((rows * CELL, cols * CELL), bool)
    whole[:height, :width] = needed
    squares = whole.reshape(rows, CELL, cols, CELL).any((1, 3))
    v, u = (np.indices(squares.shape) + 0.5) * CELL
    radius = np.abs(blur[0] * u / width + blur[1] * v / height + blur[2]) * width
    # The pixel's own filter needs two pixels more. One more square is there to spare.
    steps = np.ceil((radius + 2) / CELL).astype(int) + 1
    out = np.zeros_like(squares)
    for n in np.unique(steps[squares]):
        out |= grow(squares & (steps == n), n)
    return out


def bars(closed):
    """Runs of closed squares in each row: (row, first, last + 1)."""
    edge = np.diff(np.pad(closed.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    rows, first = np.nonzero(edge == 1)
    _, last = np.nonzero(edge == -1)
    return list(zip(rows.tolist(), first.tolist(), last.tolist(), strict=True))


def _stencil(bpy, scene):
    """A black mesh before the lens, still empty. Only camera rays will meet it."""
    mesh = bpy.data.meshes.new("Stencil")
    obj = bpy.data.objects.new("Stencil", mesh)
    scene.collection.objects.link(obj)
    obj.parent = scene.camera
    obj.visible_diffuse = obj.visible_glossy = obj.visible_shadow = False
    obj.visible_transmission = obj.visible_volume_scatter = False
    material = bpy.data.materials.new("Stencil")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    black, out = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeOutputMaterial")
    black.inputs["Strength"].default_value = 0
    material.node_tree.links.new(black.outputs[0], out.inputs[0])
    mesh.materials.append(material)
    return mesh


def _close(scene, mesh, closed, size, slope):
    """Shape a stencil for one frame. Bars at the border reach a little beyond it.

    One over its distance is a * x + b * y + c in the view, with a, b and c from the slope.
    """
    x, y = zip(*((v.x / -v.z, v.y / -v.z) for v in scene.camera.data.view_frame(scene=scene)))
    left, right, low, high = min(x), max(x), min(y), max(y)
    (rows, cols), (width, height), (a, b, c), spots = closed.shape, size, slope, []
    for row, first, last in bars(closed):
        top, bottom = row * CELL / height, (row + 1) * CELL / height
        start, stop = first * CELL / width, last * CELL / width
        top, start = top - 0.1 * (row == 0), start - 0.1 * (first == 0)
        bottom, stop = bottom + 0.1 * (row == rows - 1), stop + 0.1 * (last == cols)
        for u, v in ((start, top), (stop, top), (stop, bottom), (start, bottom)):
            x, y = left + (right - left) * u, high - (high - low) * v
            far = 1 / max(a * x + b * y + c, 0.02)
            spots.append((x * far, y * far, -far))
    mesh.clear_geometry()
    mesh.from_pydata(spots, [], [tuple(range(i, i + 4)) for i in range(0, len(spots), 4)])
    mesh.update()


def _write_mask(path, mask):
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray"]
    command += ["-s", f"{mask.shape[1]}x{mask.shape[0]}", "-i", "-", str(path)]
    subprocess.run(command, input=(mask * 255).astype("u1").tobytes(), check=True)


def _join(take, wanted, held, fresh, masks, out, scale):
    """Take needed pixels from the new light and all others from the old. Then denoise."""
    bpy, scene = open_take(take, scale)
    scene.use_nodes = True
    nodes, link = scene.node_tree.nodes, scene.node_tree.links.new
    nodes.clear()
    clean = nodes.new("CompositorNodeDenoise")
    clean.prefilter, clean.use_hdr = "ACCURATE", True
    link(clean.outputs[0], nodes.new("CompositorNodeComposite").inputs[0])
    mask, files = nodes.new("CompositorNodeImage"), {}
    for kind, socket in zip(KINDS, ("Image", "Albedo", "Normal"), strict=True):
        mix = nodes.new("CompositorNodeMixRGB")
        link(mask.outputs[0], mix.inputs[0])
        for i, folder in ((1, held), (2, fresh)):
            node = nodes.new("CompositorNodeImage")
            link(node.outputs[0], mix.inputs[i])
            files[node] = Path(folder) / kind
        link(mix.outputs[0], clean.inputs[socket])
    for frame in wanted:
        paths = {node: f"{path}-{frame:04d}.exr" for node, path in files.items()}
        paths[mask] = masks / f"{frame:04d}.png"
        for node, path in paths.items():
            last, node.image = node.image, bpy.data.images.load(str(Path(path).resolve()))
            if last:
                bpy.data.images.remove(last)
        mask.image.colorspace_settings.name = "Non-Color"
        shoot(bpy, scene, frame, out)


def revise(take, wanted, out, held, scale=100, samples=None, own=False):
    """Make revised frames from the notes of the approved ones. Returns the open parts."""
    out, held, share, clock = Path(out), Path(held), {}, [perf_counter()]
    trusted(held, wanted, [scale, samples, own])
    for name in ("pilot", "masks", "raw"):
        (out / name).mkdir(parents=True, exist_ok=True)

    _pilot(take, wanted, out / "pilot", scale)
    clock.append(perf_counter())
    bpy, scene = open_take(take, scale, samples, own)
    shown, needed = tones(bpy, scene, out / "tones.png"), {}
    for frame in wanted:
        pair = (light(d / "pilot" / f"color-{frame:04d}.exr") for d in (held, out))
        needed[frame] = changed(*pair, shown)
    clock.append(perf_counter())

    _keep(scene, out / "raw", own)
    _no_denoiser(scene, own)
    (focal, lying), touched = (_stencil(bpy, scene) for _ in range(2)), []
    for frame, mask in needed.items():
        share[frame] = {"needed": float(mask.mean()), "open": 0.0}
        if not mask.any():
            shutil.copy(held / f"{frame:04d}.png", out / f"{frame:04d}.png")
            continue
        go_to(scene, frame)
        opened = [openings(mask), openings(mask, lens_blur(scene))]
        share[frame] = {"needed": float(mask.mean()), "open": float(opened[0].mean())}
        for mesh, squares, slope in zip(
            (focal, lying), opened, ((0, 0, 1 / sharp(scene)), nearness(scene)), strict=True
        ):
            _close(scene, mesh, ~squares, mask.shape[::-1], slope)
        _write_mask(out / "masks" / f"{frame:04d}.png", mask)
        bpy.ops.render.render()
        touched.append(frame)
    clock.append(perf_counter())
    if touched:
        _join(take, touched, held / "raw", out / "raw", out / "masks", out, scale)
    clock.append(perf_counter())
    steps = ("look for the change", "compare", "render", "denoise")
    seconds = {n: round(b - a, 2) for n, a, b in zip(steps, clock, clock[1:])}
    report = {"frames": share, "seconds": seconds}
    (out / "paths.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("notes", "revise"))
    p.add_argument("take", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--notes", type=Path)
    p.add_argument("--frames", type=frames, required=True)
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--samples", type=int)
    p.add_argument("--own", action="store_true", help="use Blender's own guides")
    a = p.parse_args()
    how = (a.scale, a.samples, a.own)
    if a.step == "notes":
        notes(a.take, a.frames, a.out, *how)
    else:
        print(json.dumps(revise(a.take, a.frames, a.out, a.notes, *how)))
