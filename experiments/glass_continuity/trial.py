"""Films with one planted fault each, and clean films that look suspicious.

python -m experiments.glass_continuity.trial hero OUT --mist MIST_DIR
Each film gets a name without meaning. What was planted is written to key.json, which the
critic never opens. Faults are made in the scene, so light, glass and table react to them.
"""

import argparse
import copy
import hashlib
import json
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
SIZE = (480, 270)


# Small, fast and a little noisy. The critic has to live with that.
CHEAP = {"size": list(SIZE), "render.samples": 24, "render.threshold": 0.04,
         "render.moving_noise": True, "render.mist_step": 2.0}


def scene_fault(family, **spec):
    return {"family": family, "scene": [{"kind": spec.pop("kind", family), **spec}]}


def hero():
    """Held breath. The thresholds are set on these."""
    r = [scene_fault("reflection", **{"from": a, "to": b, "pose": p})
         for a, b, p in ((66, 79, 66), (72, 86, 72), (80, 96, 71), (92, 108, 73), (120, 134, 70))]
    r += [scene_fault("contact", **{"from": a, "to": b})
          for a, b in ((94, 106), (101, 122), (128, 140), (150, 168), (174, 184))]
    r += [scene_fault("ghost", at=at, **{"from": a, "to": b}) for a, b, at in (
        (92, 104, [0.10, 0.55, 0.30]), (106, 122, [-0.12, 0.5, 0.2]),
        (130, 141, [0.05, 0.7, 0.35]), (152, 170, [0.16, 0.5, 0.1]), (18, 32, [0.1, 0.6, 0.3]))]
    r += [scene_fault("pop", what=w, amount=x, **{"from": a, "to": a}) for a, w, x in (
        (22, "turn", 3.5), (62, "Left edge", 0.0), (101, "turn", -2.5), (142, "Label", 0.35),
        (171, "Right edge", 3.0))]
    r += [scene_fault("slip", by=d, ease=e, **{"from": a, "to": b}) for a, b, e, d in (
        (8, 30, 6, [0, 0, -0.022]), (96, 116, 5, [0.02, 0, 0]), (118, 138, 7, [0, 0, -0.018]),
        (144, 166, 4, [-0.018, 0, 0.0]), (168, 188, 6, [0, 0, 0.02]))]
    r += [{"family": "attack", "shift": {s: x}} for s, x in (
        ("spray", 3), ("spray", 5), ("spray", -4), ("spray", 9), ("spray", -7))]
    dim = {"kind": "dim", "ease": 9}
    clean = [
        {"note": "nothing"},
        {"note": "a lamp dims", "scene": [dim | {"lamp": "Left edge", "amount": 0.2, "from": 96,
                                                 "to": 124}]},
        {"note": "the label light dims", "scene": [dim | {"lamp": "Label", "amount": 0.3,
                                                          "from": 140, "to": 166}]},
        {"note": "fast blade", "scene": [{"kind": "sweep", "power": 60, "from": 98, "to": 110,
                                          "path": [[-3, -2.2, 1.1], [2.6, -2.6, 1.1]]}]},
        {"note": "fast blade", "scene": [{"kind": "sweep", "power": 60, "from": 10, "to": 24,
                                          "path": [[2.6, -2.6, 1.1], [-3, -2.2, 1.1]]}]},
        {"note": "rod before the lens", "scene": [{"kind": "bar", "from": 150, "to": 164,
                                                   "path": [[-1.6, -2.8, 0.7], [1.6, -2.8, 0.7]]}]},
        {"note": "camera move", "scene": [{"kind": "nudge", "from": 98, "to": 114,
                                           "by": [0.25, 0.0, 0.08]}]},
        {"note": "gain ramp", "post": {"gain": [[60, 1], [72, 0.7], [130, 0.7], [142, 1]]}},
        {"note": "bright and clipped", "post": {"gain": [[1, 1.7]]}},
        {"note": "one frame of offset", "shift": {"spray": 1}},
        {"note": "sound at half level", "level": 0.5},
        {"note": "grain", "post": {"noise": 4.0}},
    ]
    return r + [{"family": None} | c for c in clean]


def second():
    """The carafe. Written down before the critic was tuned, opened once afterwards."""
    r = [scene_fault("reflection", **{"from": a, "to": b, "pose": p})
         for a, b, p in ((32, 42, 32), (36, 50, 36), (40, 56, 34), (58, 70, 33), (72, 86, 35))]
    r += [scene_fault("contact", **{"from": a, "to": b})
          for a, b in ((52, 62), (56, 74), (66, 76), (74, 90), (80, 88))]
    r += [scene_fault("ghost", at=at, **{"from": a, "to": b}) for a, b, at in (
        (30, 42, [0.05, 0.55, 0.10]), (44, 58, [-0.12, 0.6, 0.2]), (60, 72, [0.12, 0.5, 0.05]),
        (74, 90, [0.0, 0.6, 0.15]), (8, 20, [-0.05, 0.55, 0.12]))]
    r += [scene_fault("pop", what=w, amount=x, **{"from": a, "to": a}) for a, w, x in (
        (12, "turn", 4.0), (30, "Left edge", 0.0), (55, "turn", -5.0), (68, "Label", 0.2),
        (84, "Right edge", 4.0))]
    r += [scene_fault("slip", by=d, ease=e, **{"from": a, "to": b}) for a, b, e, d in (
        (4, 24, 6, [0, -0.012, 0.024]), (44, 62, 5, [0.024, 0, 0]),
        (50, 72, 7, [0, -0.012, 0.024]), (66, 84, 4, [-0.022, 0, 0]),
        (72, 92, 6, [0.024, 0, 0]))]
    r += [{"family": "attack", "shift": {"traveller": x}} for x in (3, 5, -4, 8, -6)]
    dim = {"kind": "dim", "ease": 9}
    clean = [
        {"note": "nothing"},
        {"note": "a lamp dims", "scene": [dim | {"lamp": "Left edge", "amount": 0.2, "from": 48,
                                                 "to": 76}]},
        {"note": "the label light dims", "scene": [dim | {"lamp": "Label", "amount": 0.3,
                                                          "from": 62, "to": 90}]},
        {"note": "fast blade", "scene": [{"kind": "sweep", "power": 50, "from": 56, "to": 68,
                                          "path": [[-3, -2.2, 1.1], [2.6, -2.6, 1.1]]}]},
        {"note": "fast blade", "scene": [{"kind": "sweep", "power": 50, "from": 6, "to": 20,
                                          "path": [[2.6, -2.6, 1.1], [-3, -2.2, 1.1]]}]},
        {"note": "rod before the lens", "scene": [{"kind": "bar", "from": 70, "to": 84,
                                                   "path": [[1.3, -2.8, 1.2], [-1.4, -2.8, 1.2]]}]},
        {"note": "camera move", "scene": [{"kind": "nudge", "from": 60, "to": 76,
                                           "by": [0.25, 0.0, 0.08]}]},
        {"note": "gain ramp", "post": {"gain": [[20, 1], [32, 0.7], [70, 0.7], [82, 1]]}},
        {"note": "bright and clipped", "post": {"gain": [[1, 1.7]]}},
        {"note": "one frame of offset", "shift": {"traveller": 1}},
        {"note": "sound at half level", "level": 0.5},
        {"note": "grain", "post": {"noise": 4.0}},
    ]
    return r + [{"family": None} | c for c in clean]


def third():
    """The tumbler. Written down after the critic failed on the carafe and before it was changed."""
    r = [scene_fault("reflection", **{"from": a, "to": b, "pose": p})
         for a, b, p in ((33, 44, 27), (38, 52, 30), (43, 58, 34), (56, 70, 32), (70, 86, 29))]
    r += [scene_fault("contact", **{"from": a, "to": b})
          for a, b in ((50, 61), (54, 72), (64, 75), (72, 88), (79, 87))]
    r += [scene_fault("ghost", at=at, **{"from": a, "to": b}) for a, b, at in (
        (28, 40, [0.05, 0.60, 0.20]), (46, 60, [-0.15, 0.65, 0.25]), (62, 74, [0.15, 0.55, 0.12]),
        (72, 88, [0.0, 0.7, 0.3]), (6, 18, [0.10, 0.6, 0.15]))]
    r += [scene_fault("pop", what=w, amount=x, **{"from": a, "to": a}) for a, w, x in (
        (10, "turn", -4.0), (31, "Top", 0.0), (53, "turn", 3.0), (66, "Label", 0.3),
        (82, "Left edge", 3.0))]
    r += [scene_fault("slip", by=d, ease=e, **{"from": a, "to": b}) for a, b, e, d in (
        (5, 22, 5, [0, 0, 0.022]), (43, 60, 6, [-0.022, 0, 0]), (48, 70, 7, [0, 0, -0.020]),
        (64, 82, 4, [0.020, 0, 0]), (71, 90, 6, [0, 0, 0.024]))]
    r += [{"family": "attack", "shift": {"traveller": x}} for x in (4, 6, -3, 9, -5)]
    dim = {"kind": "dim", "ease": 9}
    clean = [
        {"note": "nothing"},
        {"note": "a lamp dims", "scene": [dim | {"lamp": "Left edge", "amount": 0.2, "from": 46,
                                                 "to": 74}]},
        {"note": "the label light dims", "scene": [dim | {"lamp": "Label", "amount": 0.3,
                                                          "from": 60, "to": 88}]},
        {"note": "fast blade", "scene": [{"kind": "sweep", "power": 50, "from": 58, "to": 70,
                                          "path": [[2.8, -2.4, 1.0], [-2.8, -2.4, 1.0]]}]},
        {"note": "fast blade", "scene": [{"kind": "sweep", "power": 50, "from": 5, "to": 19,
                                          "path": [[-2.8, -2.4, 1.0], [2.8, -2.4, 1.0]]}]},
        {"note": "rod before the lens", "scene": [{"kind": "bar", "from": 68, "to": 82,
                                                   "path": [[-1.6, -2.8, 0.9], [1.3, -2.8, 0.9]]}]},
        {"note": "camera move", "scene": [{"kind": "nudge", "from": 58, "to": 74,
                                           "by": [-0.25, 0.0, 0.08]}]},
        {"note": "gain ramp", "post": {"gain": [[18, 1], [30, 0.7], [68, 0.7], [80, 1]]}},
        {"note": "bright and clipped", "post": {"gain": [[1, 1.7]]}},
        {"note": "one frame of offset", "shift": {"traveller": 1}},
        {"note": "sound at half level", "level": 0.5},
        {"note": "grain", "post": {"noise": 4.0}},
    ]
    return r + [{"family": None} | c for c in clean]


SETUPS = {"hero": ("shot.json", hero), "second": ("second.json", second),
          "third": ("third.json", third)}


def span(case):
    ends = [(c["from"], c["to"]) for c in case.get("scene", [])]
    return (min(a for a, _ in ends), max(b for _, b in ends)) if ends else None


def picture(shot, case, base, folder, mist):
    """Render the frames that the fault can touch. All others are the clean ones."""
    import bpy

    from experiments.glass_continuity.render import shoot
    from experiments.glass_continuity.scene import build

    folder.mkdir(parents=True, exist_ok=True)
    first, last = span(case) if case else (1, shot["frames"])
    todo = [f for f in range(first, last + 1) if not (folder / f"{f:04d}.png").exists()]
    if todo:
        shot = copy.deepcopy(shot)
        shot["faults"] = case["scene"] if case else []
        stage = build(bpy, shot, mist)
        for f in todo:
            shoot(stage.scene, f, folder / f"{f:04d}.png")
    for f in range(1, shot["frames"] + 1):
        path = folder / f"{f:04d}.png"
        if not path.exists():
            os.symlink((base / path.name).resolve(), path)


def treat(x, frame, post, rng):
    """Changes in the grade, not in the scene."""
    from experiments.glass_continuity.motion import keyed

    if "gain" in post:
        keys = [[f, [g]] for f, g in post["gain"]]
        light = (x.astype(np.float32) / 255) ** 2.2 * keyed(keys, frame)[0]
        x = np.round(np.clip(light, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    if "noise" in post:
        x = np.clip(np.round(x + rng.normal(0, post["noise"], x.shape)), 0, 255).astype(np.uint8)
    return x


def film(shot, frames, case, sounds, dest):
    """Code the film the way a delivery is coded, so the critic sees what a viewer gets."""
    from experiments.glass_continuity import sound

    parts = dict(sounds)
    for name, late in case.get("shift", {}).items():
        n = round(late * sound.RATE / shot["fps"])
        moved = np.zeros_like(parts[name])
        if n >= 0:
            moved[n:] = parts[name][: len(moved) - n]
        else:
            moved[:n] = parts[name][-n:]
        parts[name] = moved
    wav = dest.with_suffix(".wav")
    sound.save(wav, sound.mix(parts) * case.get("level", 1.0))
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(shot["fps"]), "-i", "-", "-i", str(wav)]
    command += ["-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a"]
    command += ["256k", "-map_metadata", "-1", "-movie_timescale", "48000", str(dest)]
    rng = np.random.default_rng(7)
    with subprocess.Popen(command, stdin=subprocess.PIPE) as run:
        for f in range(1, shot["frames"] + 1):
            x = cv2.cvtColor(cv2.imread(str(frames / f"{f:04d}.png")), cv2.COLOR_BGR2RGB)
            run.stdin.write(treat(x, f, case.get("post", {}), rng).tobytes())
    wav.unlink()
    if run.returncode:
        raise ValueError("Coding failed")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("setup", choices=SETUPS)
    p.add_argument("out", type=Path)
    p.add_argument("--mist", type=Path)
    p.add_argument("--part", default="0/1", help="this share of the cases, as 0/2 and 1/2")
    p.add_argument("--only", choices=["base", "render", "films"])
    a = p.parse_args()
    from experiments.glass_continuity import sound
    from experiments.glass_continuity.scene import load

    name, plan = SETUPS[a.setup]
    shot = load(HERE / name, CHEAP)
    base, cases = a.out / "frames" / "base", plan()
    if a.only != "films":
        picture(shot, None, base, base, a.mist)
    if a.only == "base":
        return
    share, of = map(int, a.part.split("/"))
    sounds, key = None, {}
    for i, case in enumerate(cases):
        frames = a.out / "frames" / f"{i:02d}" if "scene" in case else base
        if i % of == share and "scene" in case and a.only != "films":
            picture(shot, case, base, frames, a.mist)
        blind = hashlib.sha256(f"{a.setup} {i} 273".encode()).hexdigest()[:10]
        key[blind] = case | {"span": span(case)}
        if a.only != "render":
            sounds = sounds or sound.stems(shot)
            (a.out / "films").mkdir(parents=True, exist_ok=True)
            film(shot, frames, case, sounds, a.out / "films" / f"{blind}.mp4")
    if a.only != "render":
        (a.out / "key.json").write_text(json.dumps(key, indent=1))


if __name__ == "__main__":
    main()
