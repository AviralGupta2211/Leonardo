"""Reopen an existing macro, delay a snap and render only its affected shutters."""

import argparse
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from time import monotonic

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.contact_film import bench, delay, stock
from experiments.contact_film.plate import digest, fresh, need, physical, write
from experiments.iris import delivery


def lane(owner, key, index=0):
    data = owner.animation_data
    layers = data.action.layers
    need(
        len(layers) == 1 and len(layers[0].strips) == 1 and not data.drivers, "animation structure"
    )
    curves = layers[0].strips[0].channelbag(data.action_slot).fcurves
    curve = curves.find(key, index=index)
    need(curve is not None and not curve.mute and not curve.modifiers, "actuator key")
    return curve


def curves(scene):
    import bpy

    glass = bpy.data.materials["Excited lacquer"].node_tree
    intensity = glass.nodes["Principled BSDF"].inputs["Emission Strength"]
    return [
        lane(scene.objects["Contact | commutator"], "rotation_euler", 2),
        lane(scene.objects["Pushrod | vertical travel"], "location", 2),
        lane(glass, intensity.path_from_id("default_value")),
    ]


def levels(curves, t):
    return [c.evaluate(t) for c in curves]


def grid():
    # Evaluate a second, finer grid as well as the actual shutter bounds.
    times = {k / 32 for k in range(32 * 27, 32 * 47 + 1)}
    times.update(f + d for f in range(1, 75) for d in (-0.21, -0.105, 0, 0.105, 0.21))
    return sorted(times)


def probes(original):
    return [(t, levels(original, t), levels(original, delay.source(t))) for t in grid()]


def remap(channel):
    start, end = delay.START, delay.END
    sample_times = [k / 16 for k in range(start * 16 + 1, end * 16)]
    values = [channel.evaluate(delay.source(t)) for t in sample_times]
    keys = channel.keyframe_points
    need({start, end} <= {p.co.x for p in keys}, "no guard keys")
    for p in keys:
        if p.co.x <= start or p.co.x >= end:
            left, right = p.handle_left.copy(), p.handle_right.copy()
            p.handle_left_type = p.handle_right_type = "FREE"
            p.handle_left = left
            p.handle_right = right
        if p.co.x == start:
            p.interpolation = "LINEAR"
    for i in reversed(range(len(keys))):
        if start < keys[i].co.x < end:
            keys.remove(keys[i], fast=True)
    for t, v in zip(sample_times, values, strict=True):
        keys.insert(t, v, options={"FAST"}).interpolation = "LINEAR"
    channel.update()


def validate(channels, samples):
    need(len(channels) == 3, "expected three actuators")
    need([t for t, _, _ in samples] == grid(), "incorrect movement interval")
    maximum = [0.0, 0.0, 0.0]
    affected = set()
    for t, prior, target in samples:
        need(len(prior) == len(target) == 3, "expected three actuators")
        need(all(map(math.isfinite, (*prior, *target))), "nonfinite reference")
        actual = levels(channels, t)
        if t <= delay.START or t >= delay.END:
            need(prior == actual, "changed external curve")
        for i, (a, b) in enumerate(zip(actual, target, strict=True)):
            need(math.isfinite(a), "nonfinite channel")
            maximum[i] = max(maximum[i], abs(a - b))
        if prior != actual and abs(t - round(t)) <= 0.210001:
            affected.add(round(t))
    need(maximum[0] < 0.0006 and maximum[1] < 0.00000020 and maximum[2] < 0.006, "changed motion")
    need(set(range(30, 44)) <= affected <= set(delay.EDIT), "incorrect movement interval")
    return {"tested": len(samples), "maximum": maximum, "changed": sorted(affected)}


def native_state(scene, doc):
    import bpy

    r = scene.render
    need(
        not bpy.data.texts and not bpy.data.libraries and len(scene.objects) == doc["objects"],
        "dependencies",
    )
    need(
        (
            r.fps,
            r.fps_base,
            scene.frame_start,
            scene.frame_end,
            r.resolution_x,
            r.resolution_y,
            r.resolution_percentage,
        )
        == (24, 1, 1, 74, doc["width"], doc["width"] * 9 // 16, 100),
        "camera clock",
    )
    need(
        scene.cycles.samples == doc["samples"]
        and scene.cycles.seed == 260
        and r.use_motion_blur
        and abs(r.motion_blur_shutter - 0.42) < 1e-6,
        "exposure",
    )


def build(parent, seal, dest):
    import bpy

    stock.target(dest, parent)
    scene, doc = bench.reopen(parent, seal)
    original = curves(scene)
    samples = probes(original)
    code = delay.authors()
    for curve in original:
        remap(curve)
    report = validate(original, samples)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".delay-") as tmp:
        stage = Path(tmp) / "Variant"
        stage.mkdir(mode=0o700)
        owner = stage / "Insert.blend"
        scene.frame_set(38)
        bpy.context.preferences.filepaths.save_version = 0
        need(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(owner), relative_remap=False, copy=True, compress=True
            )
            == {"FINISHED"},
            "save variant",
        )
        write(
            stage / "hesitation.json",
            {
                "parent": seal,
                "original": doc["project"],
                "project": digest(owner),
                "range": [delay.START, delay.END],
                "delay": 2,
                "code": code,
                "probe": report,
            },
        )
        identity = digest(stage / "hesitation.json")
        reopen(parent, seal, stage, identity)
        delivery._publish(stage, dest)
    print("REVISED", identity, json.dumps(report), flush=True)
    return identity


def reopen(parent, seal, dest, pin):
    import bpy

    scene, doc = bench.reopen(parent, seal)
    expected = probes(curves(scene))
    state = delay.receipt(dest, pin, seal, doc["project"])
    need(
        bpy.ops.wm.open_mainfile(
            filepath=str(dest / "Insert.blend"), load_ui=False, use_scripts=False
        )
        == {"FINISHED"},
        "open",
    )
    scene = bpy.context.scene
    native_state(scene, doc)
    need(validate(curves(scene), expected) == state["probe"], "different event")
    return scene, doc


def expose(parent, seal, dest, pin, device):
    import bpy

    from experiments.iris import scene as camera

    scene, doc = reopen(parent, seal, dest, pin)
    board = camera.device(scene, device)
    folder = dest / "Pictures"
    folder.mkdir(mode=0o700, exist_ok=True)
    physical(folder, folder=True)
    base = {"hardware": board, "width": doc["width"]}
    delay.inventory(dest, pin, base, partial=True)
    for frame in delay.EDIT:
        file = folder / f"{frame:04d}.png"
        stamp = file.with_suffix(".json")
        if os.path.lexists(file):
            continue
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".delta-") as tmp:
            pending = Path(tmp) / file.name
            scene.frame_set(frame)
            scene.render.filepath = str(pending)
            start = monotonic()
            need(bpy.ops.render.render(write_still=True) == {"FINISHED"}, "cancelled")
            log = {
                "input": pin,
                "hardware": board,
                "frame": frame,
                "seconds": round(monotonic() - start, 6),
                "image": digest(pending),
            }
            proof = pending.with_suffix(".json")
            write(proof, log)
            delivery._publish(pending, fresh(file))
            delivery._publish(proof, fresh(stamp))
            print("DELTA", json.dumps(log), flush=True)
    need(bench.ready(parent, seal) == doc, "base changed")
    delay.receipt(dest, pin, seal, doc["project"])
    print("RECEIPTS", json.dumps(delay.inventory(dest, pin, base)), flush=True)


def main(args):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("seal")
    p.add_argument("dest", type=Path)
    p.add_argument("--owner")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--device", choices=("metal", "cpu"), default="metal")
    a = p.parse_args(args)
    pin = stock.camera_owner(p, a)
    parent, dest = a.parent.absolute(), a.dest.absolute()
    if pin is None:
        pin = build(parent, a.seal, dest)
    if a.verify:
        reopen(parent, a.seal, dest, pin)
        print("VERIFIED", pin)
    else:
        expose(parent, a.seal, dest, pin, a.device)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
