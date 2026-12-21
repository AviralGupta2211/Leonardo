"""Offline diagnostic on three public development Lumen renders.

PYTHONPATH=src python -B -m experiments.lumen_advice FRAMES OUT [--models MODEL_PARENT]

FRAMES must contain frame_0001.png, frame_0048.png and frame_0096.png from
one shot. Use a fresh private OUT and deny networking. Only --models invokes the pinned
local Metal workers, sequentially under MODEL_PARENT/active-model.lock.
Share only receipt.json. Kimi sees paired crops, DeepSeek sees measurements
of those pixels. A stale crop simulates a held frame. This small same-shot
comparison tests injected differences. A pair alone cannot establish a freeze.
"""

import argparse
import json
import random
import subprocess
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageStat

from . import assembly_advice as advice
from . import motion_trial as trial

# Two clean and two damaged views per frame. Use different crops for every
# question, with no labels, frame numbers or filenames embedded in the image.
FAULTS = {1: ("shift", "inset"), 48: ("clipping", "shift"), 96: ("inset", "stale")}
SIDE = 224  # Two squares fit Kimi's pixel budget and 28-pixel merge grid.
THRESHOLD = 2.0
QUESTION = (
    "Compare the left and right crops of the same lens. Ignore tiny color rounding. "
    "Does one show damage (a shift, lost detail, clipped highlights or a different pose)? "
)


def load_frames(folder):
    images, hashes = {}, {}
    for frame in FAULTS:
        path = folder / f"frame_{frame:04d}.png"
        if path.is_symlink():
            raise ValueError("Use regular development frame files")
        with Image.open(path, formats=["PNG"]) as im:
            if im.is_animated or im.mode != "RGB" or min(im.size) < 64:
                raise ValueError(
                    "Expected single RGB composite PNGs of at least 64 pixels per side"
                )
            images[frame] = im.copy()
        hashes[path.name] = advice.deep.file_sha(path)
    if len({im.size for im in images.values()}) != 1:
        raise ValueError("Mismatched frame sizes")
    if len(set(hashes.values())) != len(images):
        raise ValueError("Repeated development frame")
    return images, hashes


def crops(images, frame, box, kind):
    """Shift using neighboring pixels from the full render, without padding or wrapping."""
    x, y, right, bottom = box
    reference = images[frame].crop(box).resize((SIDE, SIDE), Image.Resampling.LANCZOS)
    candidate = reference.copy()
    if kind == "shift":
        dx = (right - x) // 16 * (1 if frame == 1 else -1)
        candidate = (
            images[frame]
            .crop((x + dx, y, right + dx, bottom))
            .resize(reference.size, Image.Resampling.LANCZOS)
        )
    elif kind == "inset":
        inset = (70, 70, 154, 154)
        candidate.paste(reference.crop(inset).filter(ImageFilter.GaussianBlur(7)), inset)
    elif kind == "clipping":
        # Drive the brightest channel values to the white rail.
        peak = max(hi for _, hi in reference.getextrema())
        candidate = reference.point(lambda v: 255 if v >= 0.7 * peak else v)
    elif kind == "stale":
        candidate = images[48].crop(box).resize(reference.size, Image.Resampling.LANCZOS)
    elif kind != "clean":
        raise ValueError("Unknown perturbation")
    return reference, candidate


def measure(left, right):
    diff = ImageChops.difference(left, right)
    return {
        "luma": [round(ImageStat.Stat(im.convert("L")).mean[0], 3) for im in (left, right)],
        "mae": sum(ImageStat.Stat(diff).mean) / 3,
        "tile_peak": max(hi for _, hi in diff.reduce(8).getextrema()),
    }


def rounded(image):
    return image.point(lambda v: min(255, 4 * round(v / 4)))


def panel(images, dest):
    # Fixed before inference. Each half has three clean pairs and three A answers.
    rng = random.Random(266)
    w, h = images[1].size
    half = min(w, h) // 4
    plan = []
    for index, (frame, faults) in enumerate(FAULTS.items()):
        centers = [
            (w // 2 + x, h // 2 + y)
            for x in (-half // 2, half // 2)
            for y in (-half // 2, half // 2)
        ]
        rng.shuffle(centers)
        # Cross both answer mappings with both outcomes in each frame.
        for damaged in (False, True):
            for flip in (False, True):
                kind = faults[flip] if damaged else "clean"
                cx, cy = centers.pop()
                box = (cx - half, cy - half, cx + half, cy + half)
                swap = flip ^ (index == 1)
                plan.append((frame, box, kind, swap, "BA" if flip else "AB"))
    rng.shuffle(plan)
    rows, seen = {}, set()
    measurement_s = 0.0
    jobs = {"deepseek": [], "kimi": []}
    for i, (frame, box, kind, swap, order) in enumerate(plan):
        key = f"q{i:02d}"
        ref, candidate = crops(images, frame, box, kind)
        left, right = (candidate, ref) if swap else (ref, candidate)
        # Same benign rounding on the right in all pairs, including controls.
        right = rounded(right)
        if kind != "clean" and (left == ref if swap else right == rounded(ref)):
            raise ValueError("Ineffective perturbation")
        before = time.monotonic()
        metrics = measure(left, right)
        measurement_s += time.monotonic() - before
        sheet = Image.new("RGB", (2 * SIDE, SIDE))
        sheet.paste(left)
        sheet.paste(right, (SIDE, 0))
        path = dest / f"{key}.png"
        sheet.save(path)
        seen.add(advice.deep.file_sha(path))
        rows[key] = {
            "frame": frame,
            "box": list(box),
            "reference_right": swap,
            "kind": kind,
            "order": order,
            "truth": order[kind != "clean"],
            "metrics": metrics,
        }
        choices = ("clean match", "damaged")
        if order == "BA":
            choices = choices[::-1]
        prompt = QUESTION + f"A = {choices[0]}, B = {choices[1]}. Return one letter."
        stats = (
            f"8-bit pixels. Mean brightness left and right {metrics['luma']}. "
            f"Mean absolute RGB difference {metrics['mae']:.3f}. "
            f"Largest 8x8 mean absolute channel difference {metrics['tile_peak']}. "
        )
        req = {"id": key, "options": ["A", "B"]}
        jobs["deepseek"].append({**req, "prompt": stats + prompt})
        jobs["kimi"].append({**req, "prompt": prompt, "image": str(path.resolve())})
    if len(seen) != len(rows):
        raise ValueError("Duplicate crop pairs")
    return rows, jobs, measurement_s


def score(rows, votes, baseline):
    correct = {k for k, row in rows.items() if votes[k] == row["truth"]}
    base = {k for k, row in rows.items() if baseline[k] == row["truth"]}
    groups = defaultdict(set)
    for key, row in rows.items():
        groups[row["kind"]].add(key)
    clean = groups["clean"]
    return {
        "total": len(rows),
        "correct": len(correct),
        "false_alarms": len(clean - correct),
        "missed": len(rows.keys() - clean - correct),
        "fixes": len(correct - base),
        "regressions": len(base - correct),
        "by_kind": {
            kind: {"total": len(keys), "correct": len(keys & correct)}
            for kind, keys in groups.items()
        },
    }


def run(folder, dest, models=None):
    start = time.monotonic()
    started = trial.now()
    images, hashes = load_frames(folder)
    dest.mkdir(mode=0o700, parents=True)
    rows, jobs, measurement_s = panel(images, dest)
    workers = {}
    receipt = {
        "purpose": "development_lumen_crop_damage",
        "start_utc": started,
        "input_sha256": hashes,
        "code_sha256": {
            name: advice.deep.file_sha(Path(__file__).with_name(name + ".py"))
            for name in (
                "lumen_advice",
                "assembly_advice",
                "motion_trial",
                "motion_deepseek",
                "motion_kimi",
            )
        },
        "requests_sha256": {
            role: trial.digest([trial.signature(r) for r in batch]) for role, batch in jobs.items()
        },
        "workers": workers,
        "limit_s_per_worker": advice.LIMIT_S,
        "mae_threshold": THRESHOLD,
    }
    receipt["prepare_s"] = time.monotonic() - start - measurement_s
    before = time.monotonic()
    baseline = {k: r["order"][r["metrics"]["mae"] > THRESHOLD] for k, r in rows.items()}
    receipt["control_s"] = measurement_s + (time.monotonic() - before)
    arms = {"mae": baseline}
    if models is not None:
        # The assembly adapter returns beam offsets even for letter decisions.
        labels = {v: k for k, v in advice.ACTIONS.items() if k in ("A", "B")}
        for role, folder_name in (("deepseek", "DeepSeek"), ("kimi", "Kimi")):
            record = workers[role] = {}
            before = time.monotonic()
            # Both existing adapters allocate scratch through tempfile in this CLI.
            original = tempfile.tempdir
            try:
                tempfile.tempdir = str(dest.resolve())
                moves = advice.predict(
                    role, (models / folder_name).resolve(), jobs[role], record, dest
                )
                if moves.keys() != rows.keys():
                    raise ValueError("Incomplete decisions")
                arms[role] = {k: labels[v] for k, v in moves.items()}
            except (
                OSError,
                ValueError,
                RuntimeError,
                subprocess.SubprocessError,
                LookupError,
                TypeError,
                AttributeError,
            ) as exc:
                record["error"] = type(exc).__name__
                trial.write(dest / f"{role}.error.local.json", {"detail": str(exc)})
            finally:
                tempfile.tempdir = original
                record["wall_s"] = time.monotonic() - before
    receipt["scores"] = {role: score(rows, votes, baseline) for role, votes in arms.items()}
    audit = {"rows": rows, "answers": arms}
    trial.write(dest / "audit.local.json", audit)
    receipt["audit_sha256"] = trial.digest(audit)
    receipt["wall_s"] = time.monotonic() - start
    trial.write(dest / "receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("frames", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--models", type=Path, help="Parent of pinned DeepSeek and Kimi folders")
    args = parser.parse_args()
    start = time.monotonic()
    try:
        receipt = run(args.frames, args.dest, args.models)
    except (OSError, ValueError) as exc:
        # Even preparation failures can include private paths in their messages.
        print(json.dumps({"error": type(exc).__name__, "wall_s": time.monotonic() - start}))
        return 1
    print(json.dumps(receipt, indent=2))
    return int(any("error" in w for w in receipt["workers"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
