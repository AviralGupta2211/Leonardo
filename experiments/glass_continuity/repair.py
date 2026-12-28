"""Close the loop: take the critic's words, repair in several ways, and let it look again.

python -m experiments.glass_continuity.repair hero TRIAL_DIR OUT --mist MIST [--cases 1 6 11 ...]
The interval and the region come from the critic, never from the key. What a repair renders is the
scene without the planted cause. The key only says which project a film belongs to.
"""

import argparse
import copy
import json
import os
import shutil
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from experiments.glass_continuity import critic, sound, trial
from experiments.glass_continuity.scene import HERE, build, load

W, H = trial.SIZE


def patch(scene, frame, box, path):
    """Render one box of a frame. Pixels outside stay black."""
    import bpy

    r = scene.render
    x, y, w, h = box
    r.use_border, r.use_crop_to_border = True, False
    r.border_min_x, r.border_max_x = x / W, (x + w) / W
    r.border_min_y, r.border_max_y = 1 - (y + h) / H, 1 - y / H
    scene.frame_set(frame)
    r.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    r.use_border = False
    return cv2.imread(str(path), cv2.IMREAD_UNCHANGED)


def box_of(mask):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    x, y = xs.min(), ys.min()
    return [int(x), int(y), int(xs.max() - x + 1), int(ys.max() - y + 1)]


def between(a, b):
    """The picture halfway between two others, along their motion."""
    ga, gb = (cv2.cvtColor((x >> 8).astype(np.uint8), cv2.COLOR_BGR2GRAY) for x in (a, b))
    finder = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    ab, ba = finder.calc(ga, gb, None), finder.calc(gb, ga, None)
    half = [critic.warp(x.astype(np.float32), -0.5 * f) for x, f in ((a, ab), (b, ba))]
    return np.round((half[0] + half[1]) / 2).astype(np.uint16)


class Loop:
    def __init__(self, setup, folder, out, mist):
        name, plan = trial.SETUPS[setup]
        self.shot = load(HERE / name, {"size": [W, H], "render.samples": 24,
                                       "render.threshold": 0.04})
        self.cases, self.folder, self.out, self.mist = plan(), folder, out, mist
        self.key = json.loads((folder / "key.json").read_text())
        self.sounds = sound.stems(self.shot)
        out.mkdir(parents=True, exist_ok=True)

    def scene(self, case):
        import bpy

        shot = copy.deepcopy(self.shot)
        shot["faults"] = case.get("scene", []) if case else []
        build(bpy, shot, self.mist)
        path = self.out / f"{'faulty' if case else 'mended'}.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        return path

    def open(self, path):
        import bpy

        bpy.ops.wm.open_mainfile(filepath=str(path))
        return bpy.context.scene

    def judge(self, frames, case, name):
        film = self.out / f"{name}.mp4"
        trial.film(self.shot, frames, case, self.sounds, film)
        return critic.judge(film)["faults"]

    def run(self, number):
        case = self.cases[number]
        blind = next(k for i, k in enumerate(self.key) if i == number)
        said = critic.judge(self.folder / "films" / f"{blind}.mp4")["faults"]
        row = {"case": number, "planted": case["family"], "said": said, "ways": {}}
        if not said:
            return row
        fault = said[0]
        if fault["family"] == "attack":
            return self.sound_ways(row, case, fault, number)
        base = self.folder / "frames" / "base"
        faulty = self.folder / "frames" / f"{number:02d}"
        first = max(1, fault["frames"][0] - 1)
        last = min(self.shot["frames"], fault["frames"][1] + 1)
        span = range(first, last + 1)
        x, y, w, h = fault["region"]
        gx, gy = max(8, w // 6), max(8, h // 6)
        near = [max(0, x - gx), max(0, y - gy), 0, 0]
        near[2], near[3] = min(W, x + w + gx) - near[0], min(H, y + h + gy) - near[1]
        tmp = self.out / "x.png"

        # Two quick looks at each frame say where the cause reaches.
        start = perf_counter()
        looks = {}
        for which in (case, None):
            scene = self.open(self.scene(which))
            for f in span:
                looks.setdefault(f, []).append(self.quick(scene, f, tmp))
        maps = {f: cv2.dilate((np.abs(a - b).max(2) > 0).astype(np.uint8), np.ones((9, 9)))
                for f, (a, b) in looks.items()}
        look = perf_counter() - start
        scene = self.open(self.out / "mended.blend")
        ways = {"untouched": None, "critic's box": lambda f: near,
                "light map": lambda f: box_of(maps[f]), "whole frames": lambda f: [0, 0, W, H]}
        if fault["family"] == "pop":
            ways["from neighbours"] = "neighbours"
        for name, how in ways.items():
            tag = f"{number:02d}-{name.replace(' ', '-').replace(chr(39), '')}"
            place = self.out / tag
            shutil.rmtree(place, ignore_errors=True)
            shutil.copytree(faulty, place, symlinks=True)
            start, area = perf_counter(), 0.0
            for f in span if how else []:
                path = place / f"{f:04d}.png"
                old = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
                if how == "neighbours":
                    if f != fault["frames"][0]:
                        continue
                    ends = [cv2.imread(str(faulty / f"{g:04d}.png"), cv2.IMREAD_UNCHANGED)
                            for g in (f - 1, f + 1)]
                    new = between(*ends)
                else:
                    box = how(f)
                    if box is None:
                        continue
                    part = patch(scene, f, box, tmp)
                    bx, by, bw, bh = box
                    new = old.copy()
                    new[by : by + bh, bx : bx + bw] = part[by : by + bh, bx : bx + bw]
                    area += bw * bh / (W * H)
                os.unlink(path)
                cv2.imwrite(str(path), new)
            spent = perf_counter() - start + (look if name == "light map" else 0)
            row["ways"][name] = self.measure(place, base, faulty, case, span) | {
                "seconds": round(spent, 1), "frames": len(span) if how else 0,
                "share_rendered": round(area / len(span), 3),
                "critic_after": [f["family"] for f in self.judge(place, {}, tag)]}
        return row

    @staticmethod
    def quick(scene, frame, path):
        import bpy

        c = scene.cycles
        keep = c.samples, c.use_adaptive_sampling, c.use_denoising
        c.samples, c.use_adaptive_sampling, c.use_denoising = 2, False, False
        scene.frame_set(frame)
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        c.samples, c.use_adaptive_sampling, c.use_denoising = keep
        return cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(int)

    def measure(self, place, base, faulty, case, span):
        """Distance to the film that never had the fault, over all frames, in steps of 255."""
        worst, total, wrong = 0.0, [], 0
        a, b = trial.span(case)
        for f in range(min(a, span[0]), max(b, span[-1]) + 1):
            got, true = (cv2.imread(str(d / f"{f:04d}.png"), cv2.IMREAD_UNCHANGED).astype(float)
                         / 257 for d in (place, base))
            d = cv2.GaussianBlur(np.abs(got - true).max(2), (0, 0), 1.0)
            worst, wrong = max(worst, float(d.max())), wrong + int((d > 4).sum())
            total.append(float(d.mean()))
        return {"mean_error": round(float(np.mean(total)), 3), "worst_error": round(worst, 1),
                "pixels_off": wrong}

    def sound_ways(self, row, case, fault, number):
        """Move the one stem that is late, or move the whole mix."""
        frames = self.folder / "frames" / "base"
        late = fault["offset_frames"]
        stem = next(iter(case["shift"]))
        n = round(late * sound.RATE / self.shot["fps"])
        true = sound.mix(dict(self.sounds))
        for name in ("untouched", "one stem", "whole mix"):
            parts = dict(self.sounds)
            shift = dict(case["shift"])
            if name == "one stem":
                shift[stem] -= late
            edit = {"shift": shift}
            if name == "whole mix":
                edit = {"shift": {s: shift.get(s, 0) - late for s in parts}}
            for s, x in edit["shift"].items():
                k = round(x * sound.RATE / self.shot["fps"])
                moved = np.zeros_like(parts[s])
                if k >= 0:
                    moved[k:] = parts[s][: len(moved) - k]
                else:
                    moved[:k] = parts[s][-k:]
                parts[s] = moved
            error = sound.mix(parts) - true
            row["ways"][name] = {
                "sound_error_db": round(float(20 * np.log10(np.sqrt((error**2).mean()) + 1e-9)), 1),
                "moved_samples": 0 if name == "untouched" else -n,
                "critic_after": [f["family"] for f in self.judge(
                    frames, edit, f"{number:02d}-{name.replace(' ', '-')}")]}
        return row


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("setup", choices=trial.SETUPS)
    p.add_argument("trial", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--mist", type=Path)
    p.add_argument("--cases", type=int, nargs="+", required=True)
    a = p.parse_args()
    loop, rows = Loop(a.setup, a.trial, a.out.resolve(), a.mist), []
    for number in a.cases:
        rows.append(loop.run(number))
        print(json.dumps(rows[-1]), flush=True)
        (a.out / "repairs.json").write_text(json.dumps(rows, indent=1))
