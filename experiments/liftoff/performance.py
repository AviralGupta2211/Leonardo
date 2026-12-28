"""A separate Blender take with locked feet and a measured launch.

Applies only to a trusted, packed original from after_rain.shoot. Never edit
the source. Preserve the exact animation outside the intervention, including
the external Bézier handles. No script has to run on reopening.
"""

import argparse
import itertools
import math
import sys
import tempfile
from pathlib import Path

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.liftoff import joint, path


def need(ok, what):
    if not ok:
        raise ValueError(what)


def channels(obj, name, n):
    data = obj.animation_data
    # A camera and its object can share one action, but different slots.
    # The legacy fcurves collection exposes only the first slot.
    layers = data.action.layers
    need(len(layers) == 1 and len(layers[0].strips) == 1, "layered animation")
    curves = layers[0].strips[0].channelbag(data.action_slot).fcurves
    result = [curves.find(name, index=k) for k in range(n)]
    need(all(c is not None and not c.modifiers and not c.mute for c in result), name)
    return result


def values(curves, f):
    return tuple(c.evaluate(f) for c in curves)


def span(start, end, rate):
    return [x / rate for x in range(start * rate, end * rate + 1)]


def overwrite(curves, times, rows):
    """The bracketing keys must already exist. Keep exterior segments untouched."""
    a, b = times[0], times[-1]
    probes = [
        t
        for frame in range(1, 241)
        for t in (frame - 0.21, frame, frame + 0.21)
        if t <= a or t >= b
    ]
    need(len(rows) == len(times) and len(rows[0]) == len(curves), "wrong channel count")
    need(
        path.BEGIN <= a < b <= path.END and all(y > x for x, y in itertools.pairwise(times)),
        "key range",
    )
    for j, c in enumerate(curves):
        original = values_at(c, probes)
        points = c.keyframe_points
        keys = {p.co.x: p.co.y for p in points}
        need(a in keys and b in keys, "expected bracketing keys")
        for p in points:
            if p.co.x <= a or p.co.x >= b:
                left, right = p.handle_left.copy(), p.handle_right.copy()
                p.handle_left_type = p.handle_right_type = "FREE"
                p.handle_left = left
                p.handle_right = right
            if p.co.x == a:
                p.interpolation = "LINEAR"
        for i in reversed(range(len(points))):
            if a < points[i].co.x < b:
                points.remove(points[i], fast=True)
        for t, row in zip(times[1:-1], rows[1:-1], strict=True):
            points.insert(t, row[j], options={"FAST"}).interpolation = "LINEAR"
        c.update()
        need(values_at(c, probes) == original, f"changed exterior at {c.data_path}[{j}]")


def values_at(curve, times):
    return [curve.evaluate(t) for t in times]


def body(root):
    from mathutils import Euler

    loc = channels(root, "location", 3)
    angles = channels(root, "rotation_euler", 3)
    need(root.rotation_mode == "XYZ", "pose convention")
    times = span(173, 199, 16)
    places, rotations = [], []
    for t in times:
        delta, orientation = path.action(t)
        places.append(tuple(x + y * 0.001 for x, y in zip(values(loc, t), delta, strict=True)))
        rotations.append(
            tuple(x + math.radians(y) for x, y in zip(values(angles, t), orientation, strict=True))
        )
    overwrite(loc, times, places)
    overwrite(angles, times, rotations)

    def transform(t):
        where = np.asarray(values(loc, t)) * 1000
        matrix = np.asarray(Euler(values(angles, t)).to_matrix(), dtype=np.float32)
        return where, matrix

    return transform


def legs(scene, root, transform):
    from mathutils import Matrix, Quaternion

    for name in ("Mid.L", "Mid.R", "Hind.L", "Hind.R"):
        parts = [scene.objects[name + " • " + x] for x in ("Femur", "Tibia", "Tarsus")]
        nodes = [*parts, scene.objects["Sole   /   " + name]]
        need(all(o.parent == p for o, p in zip(nodes, [root, *parts], strict=True)), "joint chain")
        joints = np.cumsum([np.asarray(o.location) * 1000 for o in nodes], axis=0)
        tracks = [channels(o, "rotation_quaternion", 4) for o in parts]
        end = 190 + 2 * name.startswith("Hind") + name.endswith("L")
        times = span(168, 189, 32) + span(189, end, 8)[1:]
        rows = [[], [], []]
        for t in times:
            # Dissipate the rate of knee extension briefly after lift-off.
            # A sudden stop at release would jerk the tarsus upwards.
            u = max(0, t - path.RELEASE)
            target = min(t, path.RELEASE) - 0.48 * math.expm1(-u / 0.48)
            matrices = joint.pinned(joints, *transform(target))
            for rot, curves, out in zip(matrices, tracks, rows, strict=True):
                q = Matrix(rot.tolist()).to_quaternion()
                authored = Quaternion(values(curves, t)).normalized()
                q.make_compatible(authored)
                new = q.slerp(authored, path.follow(t, name))
                out.append(tuple(new))
        for curves, series in zip(tracks, rows, strict=True):
            overwrite(curves, times, series)


def clarity(scene, root, camera, transform):
    from mathutils import Euler, Quaternion, Vector

    loc = channels(camera, "location", 3)
    q = channels(camera, "rotation_quaternion", 4)
    focus = channels(camera.data, "dof.focus_distance", 1)
    aperture = channels(camera.data, "dof.aperture_fstop", 1)
    basis = channels(root.parent, "rotation_euler", 3)
    origin = channels(root.parent, "location", 3)
    times = span(174, 201, 4)
    targets, stops = [], []
    for t in times:
        w, _ = path.optics(t)
        p, r = transform(t)
        aim = Vector(p + r @ np.array([0, 4.8, 0.55])) * 0.001
        world = Vector(values(origin, t)) + Euler(values(basis, t)).to_matrix() @ aim
        axis = Quaternion(values(q, t)).normalized() @ Vector((0, 0, 1))
        target = (Vector(values(loc, t)) - world).dot(axis)
        targets.append(((1 - w) * values(focus, t)[0] + w * target,))
        stops.append(((1 - w) * values(aperture, t)[0] + w * 7.4,))
    overwrite(focus, times, targets)
    overwrite(aperture, times, stops)
    need(scene.animation_data is None or scene.animation_data.action is None, "animated render")
    for t in range(176, 201):
        scene.render.motion_blur_shutter = path.optics(t)[1]
        need(scene.keyframe_insert("render.motion_blur_shutter", frame=t), "shutter animation")
    for p in channels(scene, "render.motion_blur_shutter", 1)[0].keyframe_points:
        p.interpolation = "LINEAR"


def flag(scene):
    """Key an existing light. No change to the animal or its material."""
    lamp = scene.objects["Rift   /   leave the shadow"].data
    curve = channels(lamp, "energy", 1)
    times = span(191, 200, 8)
    base = [values(curve, t)[0] for t in times]
    need(all(abs(v - 8.7) < 1e-5 for v in base), "different light cue")
    overwrite(
        curve, times, [(v * path.transmittance(t),) for v, t in zip(base, times, strict=True)]
    )


def author():
    from experiments.after_rain.records import digest

    return {
        x: digest(Path(__file__).resolve().with_name(x + ".py"))
        for x in ("performance", "path", "joint")
    }


def make(original, pin, destination, mode, *, pilot=False):
    import bpy

    from experiments.after_rain import records, shoot
    from experiments.iris.delivery import _publish

    need(mode in path.MODES and type(pilot) is bool, "unknown direction")
    records.fresh(destination)
    records.physical(original, "directory")
    need(not any(p.samefile(original) for p in destination.absolute().parents), "outside source")
    scene, cameras, source = shoot.reopen(original, pin)
    spec = dict(source)
    need("take" not in spec and scene.frame_current == 145, "use the original shoot")
    code = author()
    root = scene.objects["Thorax   /   departure"]
    transform = body(root)
    legs(scene, root, transform)
    if mode in ("clarity", "flag"):
        clarity(scene, root, cameras[169], transform)
    if mode == "flag":
        flag(scene)
    scene.frame_set(145)
    spec["take"] = {
        "author": code,
        "parent": pin,
        "mode": mode,
        "pilot": pilot,
        "interval": [path.BEGIN, path.END],
    }
    if pilot:
        scene.render.resolution_x = 640
        scene.render.resolution_y = 360
        scene.cycles.samples = 32
        spec.update(width=640, samples=32)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".launch-") as tmp:
        stage = Path(tmp) / "Variant"
        stage.mkdir(mode=0o700)
        owner = stage / "Scene.blend"
        need(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(owner), compress=True, copy=True, relative_remap=False
            )
            == {"FINISHED"},
            "save failed",
        )
        spec["scene"] = records.digest(owner)
        records.write(stage / "scene.json", spec)
        seal = records.digest(stage / "scene.json")
        scene, _, _ = shoot.reopen(stage, seal)
        for f in range(1, 241):
            scene.frame_set(f)
            if mode == "flag" and 191 <= f <= 200:
                watts = scene.objects["Rift   /   leave the shadow"].data.energy
                need(abs(watts - 8.7 * path.transmittance(f)) < 1e-5, "flag replay")
            expected = path.optics(f)[1] if mode in ("clarity", "flag") else 0.42
            need(abs(scene.render.motion_blur_shutter - expected) < 1e-6, "shutter replay")
        need(
            records.metadata(original, pin) == source and code == author(),
            "owner changed during work",
        )
        _publish(stage, destination)
    print("TAKE", seal, spec["scene"], flush=True)


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("pin")
    p.add_argument("destination", type=Path)
    p.add_argument("mode", choices=path.MODES)
    p.add_argument("--pilot", action="store_true")
    cfg = p.parse_args(argv)
    make(cfg.original.absolute(), cfg.pin, cfg.destination.absolute(), cfg.mode, pilot=cfg.pilot)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
