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
With --kept both finished films show how wrong the pixels with old light would be, frame by frame.
With --made the frames are really made with old light and compared with the finished whole ones.
"""

import argparse
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from experiments.gear_reveal import paths
from experiments.gear_reveal.changes import picture
from experiments.gear_reveal.reference import SIZE, border, cut, error, frame_names, pair, spots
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
        "no bounce": {"use_nodes": False, "max_bounces": 0},
        "one sample": {"use_nodes": False, "samples": 1},
    }
    seconds = {}
    for name, way in ways.items():
        bpy, scene = paths.open_take(take, scale, way.pop("samples", None))
        for key, value in way.items():
            setattr(scene if key == "use_nodes" else scene.cycles, key, value)
        # The first render also loads everything. A small one is enough for that.
        scene.render.resolution_percentage = 10
        paths.shoot(bpy, scene, frame - 1, out)
        scene.render.resolution_percentage = scale
        clock = perf_counter()
        paths.shoot(bpy, scene, frame, out)
        seconds[name] = round(perf_counter() - clock, 2)
    report = {"frame": frame, "scale": scale, "seconds": seconds}
    (out / "profile.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report))


def curve(take, crops, out, counts, samples):
    """Error by number of samples, with Blender's own denoiser and with the tool marks."""
    rows, names = [], frame_names(take)
    for crop in crops:
        one, two = pair(take, names[crop[1]], crop, out, samples)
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


def count(apart):
    """How many pixels are further off than so many steps of 255."""
    over = {f"over_{n}": int((apart > n).sum()) for n in (1, 4, 8)}
    return {"pixels": apart.size, "largest": round(float(apart.max(initial=0)), 2), **over}


def likeness(slow, fast, wanted):
    """How far the frames made with old light paths are from the whole ones, in every pixel.

    Between neighbouring frames, flicker is what this distance changes by.
    """
    rows, last = [], {}
    for frame in wanted:
        name = f"{frame:04d}.png"
        wrong = picture(slow / name) - picture(fast / name)
        apart, mask = np.abs(wrong).max(-1), fast / "masks" / name
        new = picture(mask)[..., 0] > 128 if mask.exists() else np.zeros(apart.shape, bool)
        row = {"frame": frame, "kept": count(apart[~new]), "rendered_again": count(apart[new])}
        if frame - 1 in last:
            row["flicker"] = count(np.abs(wrong - last[frame - 1]).max(-1))
        last = {frame: wrong}
        rows.append(row)
    return rows


def made(before, after, out, wanted, scale):
    """Make frames of the second take from the light of the first. The whole ones are at hand."""
    _step("notes", before / "take.blend", wanted, out / "notes", scale)
    _step("revise", after / "take.blend", wanted, out / "made", scale, "--notes", out / "notes")
    rows = likeness(after / "frames", out / "made", wanted)
    (out / "made.json").write_text(json.dumps(rows, indent=1) + "\n")
    print(json.dumps(rows, indent=1))


def largest_group(spots):
    """Size of the largest group of pixels that touch."""
    left, most = set(zip(*(i.tolist() for i in np.nonzero(spots)), strict=True)), 0
    while left:
        edge, size = [left.pop()], 0
        while edge:
            y, x = edge.pop()
            size += 1
            near = left & set(itertools.product((y - 1, y, y + 1), (x - 1, x, x + 1)))
            left -= near
            edge += near
        most = max(most, size)
    return most


def kept(before, after, out, wanted, scale):
    """What the way with old light would keep on each frame, and how wrong that is.

    Only the quick look for changes is rendered. The finished whole frames of both takes show
    the error. Neighbouring frames show whether it would flicker.
    """
    looks = [out / "pilot" / name for name in ("before", "after")]
    for take, look in zip((before, after), looks, strict=True):
        paths._pilot(take / "take.blend", wanted, look, scale)
    bpy, scene = paths.open_take(after / "take.blend", scale)
    shown, rows, last = paths.tones(bpy, scene, out / "tones.png"), [], {}
    for frame in wanted:
        pair = [paths.light(look / f"color-{frame:04d}.exr") for look in looks]
        new = paths.changed(*pair, shown)
        same = bool((new == paths.changed(*pair[::-1], shown)).all())
        one, two = (picture(d / "frames" / f"{frame:04d}.png") for d in (before, after))
        wrong = np.where(new[..., None], 0, one - two)
        apart = np.abs(wrong).max(-1)
        row = {"frame": frame, "rendered_again": round(float(new.mean()), 4)}
        row |= {"open": round(float(paths.openings(new).mean()), 4), "same_for_the_undo": same}
        row |= {"kept": count(apart[~new]), "largest_group_over_4": largest_group(apart > 4)}
        if frame - 1 in last:
            row["flicker"] = count(np.abs(wrong - last[frame - 1]).max(-1))
        last = {frame: wrong}
        rows.append(row)
        print(json.dumps(row), flush=True)
    (out / "kept.json").write_text(json.dumps(rows, indent=1) + "\n")


def study(before, after, out, wanted, rounds, arms, scale, fewer):
    """Alternate the ways. Returns the trials, their middle times and the setup."""
    less = ("--fewer", fewer) if fewer else ()
    how = {name: ("--own",) if name in ("usual", "paths") else less for name in ARMS}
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
    rows, names = [], frame_names(take)
    for crop in crops:
        name, frame, x, y = crop
        one, two = pair(take, names[frame], crop, out, samples)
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
    p.add_argument("--fewer", type=int, help="samples when the marks help, not all of them")
    p.add_argument("--arms", default=",".join(ARMS))
    p.add_argument("--crop", type=spots, action="extend", default=[], metavar="NAME:FRAMES:X:Y")
    p.add_argument("--samples", type=int, default=512, help="samples of each reference")
    p.add_argument("--scale", type=int, default=100)
    p.add_argument("--profile", action="store_true", help="time the parts of one frame")
    p.add_argument("--curve", type=frames, help="sample counts to compare on the crops")
    p.add_argument("--kept", action="store_true", help="check what old light would keep")
    p.add_argument("--made", action="store_true", help="compare frames made with old light")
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
    if a.kept:
        return kept(a.before, a.after, a.out, a.frames, a.scale)
    if a.made:
        return made(a.before, a.after, a.out, a.frames, a.scale)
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
