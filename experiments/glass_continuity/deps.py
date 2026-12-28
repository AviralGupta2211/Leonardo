"""Which pixels does an edit reach? Two cheap answers, tested against full renders.

python -m experiments.glass_continuity.deps OUT.json --boards DIR
  beacon   only the edited part shines, so every mirror and lens that shows it lights up
  twins    a few samples of the old and the new scene with the same random numbers. Where no
           path meets the edit, both are the same to the last bit
Both are guesses. When a guess covers most of the picture, the whole frame is rendered.
"""

import argparse
import copy
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

FULL = 0.60  # Beyond this share, tiles save nothing worth the risk.


def _parts(scene, name):
    return [o for o in scene.objects if o.type == "MESH" and
            (o.name.startswith(name) or (o.parent and o.parent.name == name))]


def cap_moved(scene, frame):
    scene.objects["Cap"].animation_data_clear()
    scene.objects["Cap"].location = (-0.60, -0.42, 0.0)
    return "Cap"


def cap_late(scene, frame):
    """The part is one frame behind while it crosses the glass."""
    cap = scene.objects["Cap"]
    scene.frame_set(frame - 1)
    at, turn = cap.location.copy(), cap.rotation_euler.copy()
    cap.animation_data_clear()
    scene.frame_set(frame)
    cap.location, cap.rotation_euler = at, turn
    return "Cap"


def tube_gone(scene, frame):
    """Seen only through glass and liquid, half of it behind the label."""
    scene.objects["Dip tube"].hide_render = True
    return "Dip tube"


def outside(scene, frame):
    """A white card beside the frame. The lens never sees it, the glass and metal do."""
    import bpy

    bpy.ops.mesh.primitive_plane_add(size=0.7, location=(1.75, -1.2, 0.5),
                                     rotation=(np.pi / 2, 0, 0.9))
    card = bpy.context.object
    card.name = "Outside"
    m = bpy.data.materials.new("Outside")
    m.use_nodes = True
    card.data.materials.append(m)
    return "Outside"


def label_moved(scene, frame):
    label = scene.objects["Label"]
    label.location.z -= 0.02
    return "Label"


def lamps_down(scene, frame):
    """All lamps reach everything. The right answer is to give up and render it all."""
    for lamp in [o for o in scene.objects if o.type == "LIGHT"]:
        lamp.data.animation_data_clear()
        lamp.data.energy *= 0.6
    back = scene.objects.get("Wall")
    if back:
        back.location.y += 0.3
    return "Lamps"


EDITS = {"cap moved": (cap_moved, 104), "moving cap late": (cap_late, 68),
         "tube gone": (tube_gone, 104), "card outside the frame": (outside, 104),
         "label moved": (label_moved, 104), "all lamps and wall": (lamps_down, 104)}


def picture(scene, samples, path):
    import bpy

    scene.cycles.samples, scene.cycles.use_adaptive_sampling = samples, False
    scene.cycles.use_denoising = False
    scene.render.filepath = str(path)
    start = perf_counter()
    bpy.ops.render.render(write_still=True)
    return (cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(np.float32) / 257,
            perf_counter() - start)


def beacon(scene, name):
    import bpy

    glow = bpy.data.materials.new("Beacon")
    glow.use_nodes = True
    n = glow.node_tree
    n.nodes.clear()
    lamp, out = n.nodes.new("ShaderNodeEmission"), n.nodes.new("ShaderNodeOutputMaterial")
    lamp.inputs[1].default_value = 4.0
    n.links.new(lamp.outputs[0], out.inputs[0])
    for lamp in [o for o in scene.objects if o.type == "LIGHT"]:
        lamp.data.animation_data_clear()
        lamp.data.energy = 0
    for wall in ("Wall", "Card"):
        if wall in scene.objects:
            scene.objects[wall].hide_render = True
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0
    for part in _parts(scene, name):
        part.hide_render = False
        for i in range(len(part.data.materials)):
            part.data.materials[i] = glow


def grown(mask, by=5):
    return cv2.dilate(mask.astype(np.uint8), np.ones((by, by))) > 0


def score(guess, truth):
    hit = (guess & truth).sum()
    return {"share": round(float(guess.mean()), 3),
            "found": round(float(hit / max(truth.sum(), 1)), 4),
            "missed_pixels": int((truth & ~guess).sum())}


def study(shot, boards, only=None):
    import bpy

    from experiments.glass_continuity.scene import build

    boards.mkdir(parents=True, exist_ok=True)
    rows = []
    for title, (edit, frame) in EDITS.items():
        if only and title not in only:
            continue
        tag, seen = title.replace(" ", "-"), {}
        stage = build(bpy, copy.deepcopy(shot))
        scene = stage.scene
        scene.frame_set(frame)
        small_a, t1 = picture(scene, 2, boards / "x.png")
        full_a, _ = picture(scene, 96, boards / f"{tag}-old.png")
        name = edit(scene, frame)
        small_b, t2 = picture(scene, 2, boards / "x.png")
        full_b, _ = picture(scene, 96, boards / f"{tag}-new.png")
        truth = cv2.GaussianBlur(np.abs(full_b - full_a).max(2), (0, 0), 1.0) > 2.0
        seen["twins"] = grown(np.abs(small_b - small_a).max(2) > 0)
        # The silhouette: what the lens sees of the part itself, before and after.
        if name != "Lamps":
            beacon(scene, name)
            light, t3 = picture(scene, 8, boards / "x.png")
            seen["beacon"] = grown(light.max(2) > 1.0)
            seen["both"] = seen["twins"] | seen["beacon"]
            for part in scene.objects:
                if part.type == "MESH" and part not in _parts(scene, name):
                    part.is_holdout = True
            direct, _ = picture(scene, 4, boards / "x.png")
            sil = grown(direct.max(2) > 1.0)
            seen["silhouette"] = sil
        row = {"edit": title, "frame": frame, "changed": round(float(truth.mean()), 3),
               "seconds_twins": round(t1 + t2, 1)}
        for how, guess in seen.items():
            row[how] = score(guess, truth)
        row["verdict"] = "whole frame" if row["twins"]["share"] > FULL else "tiles"
        rows.append(row)
        view = full_b.copy()
        view[~seen["twins"]] *= 0.35
        board = np.hstack([full_b, np.repeat(truth[..., None] * 255.0, 3, 2), view])
        cv2.imwrite(str(boards / f"{tag}.jpg"), np.clip(board, 0, 255).astype(np.uint8))
        print(json.dumps(row), flush=True)
    (boards / "x.png").unlink(missing_ok=True)
    return rows


if __name__ == "__main__":
    from experiments.glass_continuity.scene import HERE, load

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--boards", type=Path, required=True)
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    found = study(load(HERE / "shot.json", {"size": [480, 270]}), a.boards, a.only)
    a.out.write_text(json.dumps(found, indent=1))
