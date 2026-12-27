"""Time four ways to render the frames that a hidden design change touches.

usual     the changed frames, whole, with Blender's own denoiser
marks     whole frames with fewer samples. The denoiser gets the tool marks and needs fewer
paths     the usual quality, but only where light paths meet the change, see paths.py
both      the same with fewer samples and the tool marks

All ways use every core. The order turns around after each round. The faster way with paths
must give the picture of the slow way beside it, which is measured in every pixel. Raw
references with many samples show how far each way is from the picture without noise.

python -m experiments.gear_reveal.speed APPROVED_DIR REVISED_DIR OUT --frames 62,78,96 \\
    --crop teeth:96:300:420

With --profile the first of the frames is timed with one thing left out at a time instead.
With --curve 16,24,32,48 each crop is rendered with that many samples, to see how many it takes.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from experiments.gear_reveal import paths
from experiments.gear_reveal.changes import picture
from experiments.gear_reveal.reference import SIZE, border, cut, error, pair, spots
from experiments.gear_reveal.render import frames

ARMS = ("usual", "marks", "paths", "both")


def whole(take, wanted, out, *how):
    bpy, scene = paths.open_take(take, *how)
    for frame in wanted:
        paths.shoot(bpy, scene, frame, out)


def profile(take, frame, out, scale):
    """Seconds for one whole frame, then with one thing left out at a time."""
    ways = {
        "everything": {},
        "without the denoiser": {"use_nodes": False},
        "no second bounce": {"use_nodes": False, "max_bounces": 1},
        "one sample": {"use_nodes": False, "samples": 1},
    }
    seconds = {}
    for name, way in ways.items():
        # Blender keeps the number of samples of its first render, so each way starts afresh.
        bpy, scene = paths.open_take(take, scale)
        for key, value in way.items():
            setattr(scene if key == "use_nodes" else scene.cycles, key, value)
        paths.shoot(bpy, scene, frame - 1, out)  # The first render also loads and compiles.
        clock = perf_counter()
        paths.shoot(bpy, scene, frame, out)
        seconds[name] = round(perf_counter() - clock, 2)
    report = {"frame": frame, "scale": scale, "samples": scene.cycles.samples, "seconds": seconds}
    (out / "profile.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report))


def curve(take, crops, out, counts, samples):
    """Error by number of samples, with Blender's own denoiser and with the tool marks."""
    rows = []
    for crop in crops:
        one, two = pair(take, crop, out, samples)
        for way in ("own", "marks"):
            for count in counts:
                bpy, scene = paths.open_take(take, 100, count, own=way == "own")
                border(scene, crop)
                clock = perf_counter()
                paths.shoot(bpy, scene, crop[1], out)
                seconds = round(perf_counter() - clock, 2)
                made = picture(out / f"{crop[1]:04d}.png")
                row = {"crop": crop[0], "frame": crop[1], "way": way, "samples": count}
                rows.append(row | {"error": round(error(made, one, two), 3), "seconds": seconds})
                print(json.dumps(rows[-1]), flush=True)
    (out / "curve.json").write_text(json.dumps(rows, indent=1) + "\n")


def _step(name, take, wanted, out, scale, *more):
    """Run one part in a process of its own. Returns its time, peak memory and files."""
    out.mkdir(parents=True)
    command = [sys.executable, "-m", "experiments.gear_reveal.speed", "--inside", name]
    command += [take, take, out, "--frames", ",".join(map(str, wanted)), "--scale", scale, *more]
    command, clock = list(map(str, command)), perf_counter()
    step = subprocess.Popen(command, stdout=subprocess.DEVNULL)
    _, status, used = os.wait4(step.pid, 0)
    seconds = perf_counter() - clock
    step.returncode = os.waitstatus_to_exitcode(status)
    if step.returncode:
        raise subprocess.CalledProcessError(step.returncode, command)
    files = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    return {
        "seconds": round(seconds, 2),
        "peak_memory_mb": round(used.ru_maxrss / 1024),
        "files_mb": round(files / 1e6, 1),
    }


def likeness(slow, fast, wanted):
    """How far the frames made with old light paths are from the whole ones, in every pixel."""
    rows = []
    for frame in wanted:
        name = f"{frame:04d}.png"
        apart = np.abs(picture(slow / name) - picture(fast / name)).max(-1)
        mask, row = fast / "masks" / name, {"frame": frame}
        new = picture(mask)[..., 0] > 128 if mask.exists() else np.zeros(apart.shape, bool)
        for part, pixels in (("kept", apart[~new]), ("rendered_again", apart[new])):
            row[part] = {
                "pixels": pixels.size,
                "largest": round(float(pixels.max(initial=0)), 2),
                "over_1": int((pixels > 1).sum()),
                "over_4": int((pixels > 4).sum()),
                "over_8": int((pixels > 8).sum()),
            }
        rows.append(row)
    return rows


def study(before, after, out, wanted, rounds, arms, scale, fewer):
    """Alternate the ways. Returns the trials, their middle times and the setup."""
    how = {name: ("--own",) if name in ("usual", "paths") else ("--fewer", fewer) for name in ARMS}
    setup = {}
    for arm in ("paths", "both"):
        folder = out / "notes" / arm
        if arm in arms and not folder.exists():
            setup[arm] = _step("notes", before / "take.blend", wanted, folder, scale, *how[arm])
            (folder / "setup.json").write_text(json.dumps(setup[arm]))
        elif arm in arms:
            setup[arm] = json.loads((folder / "setup.json").read_text())
    rows, take = [], after / "take.blend"
    for number in range(1, rounds + 1):
        for arm in arms if number % 2 else arms[::-1]:
            load, more = os.getloadavg()[0], how[arm]
            folder, name = out / f"round-{number}" / arm, "whole"
            if arm in setup:
                name, more = "revise", (*more, "--notes", out / "notes" / arm)
            row = _step(name, take, wanted, folder, scale, *more)
            rows.append({"round": number, "arm": arm, **row, "load_before": round(load, 2)})
            print(json.dumps(rows[-1]), flush=True)
    middle = {
        arm: float(np.median([r["seconds"] for r in rows if r["arm"] == arm])) for arm in arms
    }
    return {
        "frames": wanted,
        "scale": scale,
        "fewer_samples": fewer,
        "cores": os.cpu_count(),
        "setup": setup,
        "trials": rows,
        "median_seconds": middle,
        "times_faster": {arm: round(middle[arms[0]] / middle[arm], 3) for arm in arms},
    }


def errors(take, crops, out, arms, samples):
    """Distance of each way from raw references with many samples."""
    rows = []
    for crop in crops:
        name, frame, x, y = crop
        one, two = pair(take, crop, out, samples)
        row = {"crop": name, "frame": frame, "at": [x, y], "size": SIZE}
        row["reference_noise"] = round(float(np.sqrt(np.mean((one - two) ** 2))) / 2, 3)
        for arm in arms:
            made = picture(out / "round-1" / arm / f"{frame:04d}.png")
            row[arm] = round(error(cut(made, crop), one, two), 3)
        rows.append(row)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frames", type=frames, default=[62, 78, 96])
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--fewer", type=int, default=40, help="samples when the marks help")
    p.add_argument("--arms", default=",".join(ARMS))
    p.add_argument("--crop", type=spots, action="extend", default=[], metavar="NAME:FRAMES:X:Y")
    p.add_argument("--samples", type=int, default=512, help="samples of each reference")
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--profile", action="store_true", help="time the parts of one frame")
    p.add_argument("--curve", type=frames, help="sample counts to compare on the crops")
    p.add_argument("--notes", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--own", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--inside", choices=("whole", "notes", "revise"), help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.inside:
        how = (a.scale, None if a.own else a.fewer, a.own)
        if a.inside == "revise":
            paths.revise(a.after, a.frames, a.out, a.notes, *how)
        else:
            (whole if a.inside == "whole" else paths.notes)(a.after, a.frames, a.out, *how)
        return
    a.out.mkdir(parents=True, exist_ok=True)
    if a.profile:
        return profile(a.after / "take.blend", a.frames[0], a.out, a.scale)
    if a.curve:
        return curve(a.after / "take.blend", a.crop, a.out, a.curve, a.samples)
    arms = a.arms.split(",")
    report = study(a.before, a.after, a.out, a.frames, a.rounds, arms, a.scale, a.fewer)
    first = a.out / "round-1"
    report["same_picture"] = {
        fast: likeness(first / slow, first / fast, a.frames)
        for slow, fast in (("usual", "paths"), ("marks", "both"))
        if slow in arms and fast in arms
    }
    crops = a.crop if a.scale == 100 else []
    report["error"] = errors(a.after / "take.blend", crops, a.out, arms, a.samples)
    (a.out / "speed.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: report[k] for k in ("times_faster", "same_picture", "error")}, indent=1))


if __name__ == "__main__":
    main()
