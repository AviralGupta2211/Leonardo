"""Compare saved Forge hero and fill renders. Share only NEWDEST/blind/.

python -m experiments.forge_light ROOT NEWDEST --seed NUMBER
"""

import argparse
import hashlib
import math
import os
import random
from bisect import bisect_right
from io import BytesIO
from itertools import accumulate
from pathlib import Path

from PIL import Image

from . import alloy_control, alloy_panels
from .alloy_cycles import digest, write
from .forge_design import LAST, SHOTS, read_hashed, validate_export
from .forge_stage import light_balance
from .lathe_schema import require, vec

PRESETS = ("hero", "fill")
FRAMES = (1, 48, 96)


def check_build(folder, shot, preset):
    """Bind the render's project and audit to the exported geometry and timeline."""
    design = folder / "design"
    export = folder / f"export{shot}"
    source = alloy_control.inputs(design, shot)
    plan, plan_hash = read_hashed(design / f"{shot}.json")
    require(
        plan_hash == source["scene_sha256"] and plan["goal"]["direction"] == SHOTS[shot],
        f"{folder}: wrong {shot} plan",
    )
    scene, scene_hash = read_hashed(export / "scene.json")
    count = validate_export(scene, export / "tri.bin", source["project"], plan, preset)
    receipt, receipt_hash = read_hashed(design / f"{shot}-receipt.json")
    hashes = {
        f"design/{shot}.json": plan_hash,
        f"design/{shot}.blend": source["project"],
        f"design/{shot}-report.json": source["audit_sha256"],
        f"design/{shot}-report.measured.json": source["measured_sha256"],
        f"export{shot}/scene.json": scene_hash,
        f"export{shot}/tri.bin": scene["triangles"],
    }
    require(
        receipt["shot"] == shot
        and receipt["preset"] == preset
        and receipt["frames_checked"] == LAST
        and receipt["triangles"] == count
        and receipt["geometry"]["passed"] is True
        and receipt["clearance"]["passed"] is True
        and receipt["sha256"] == hashes,
        f"{folder}: inconsistent {shot} receipt",
    )
    return source, scene, {**hashes, f"design/{shot}-receipt.json": receipt_hash}


def match(shot, hero, fill):
    """Allow only project identity, sky and the specified lamp power changes."""
    require(hero["project"] != fill["project"], f"{shot}: expected distinct builds")
    require(
        hero["objects"] == fill["objects"] and hero["triangles"] == fill["triangles"],
        f"{shot}: geometry differs",
    )
    _, scale, silk = light_balance("fill")
    for scene in (hero, fill):
        require(
            set(scene) == {"objects", "triangles", "frames", "project", "sky"},
            f"{shot}: unexpected export fields",
        )
    for a, b in zip(hero["frames"], fill["frames"], strict=True):
        where = f"{shot} frame {a['frame']}"
        require(
            a.keys() == b.keys() == {"frame", "camera", "transforms", "lights"},
            f"{where}: unexpected frame fields",
        )
        vec(a["camera"], 16)
        require(a["camera"] == b["camera"], f"{where}: camera differs")
        for transform in a["transforms"]:
            vec(transform, 12)
        require(a["transforms"] == b["transforms"], f"{where}: transforms differ")
        # alloy_extract packs energy at index 3. Stage order is Key, Kicker, Gold return, Silk.
        for left, right, factor in zip(
            a["lights"], b["lights"], (scale, scale, scale, silk), strict=True
        ):
            vec(left, 16)
            vec(right, 16)
            require(
                left[:3] == right[:3]
                and left[4:] == right[4:]
                and left[3] > 0
                and math.isclose(right[3], left[3] * factor, rel_tol=1e-6),
                f"{where}: unexpected light change",
            )


def check_render(folder, source):
    """Replay the read-only Cycles checks, including PNG hashes for frame 48."""
    hd = folder / f"hd{source['shot']}"
    result, result_hash = read_hashed(hd / "result.json")
    job, job_hash = read_hashed(hd / "job.json")
    job.pop("dest")  # Recorded absolute path need not survive relocation.
    expected = {
        **source,
        "backend": "cycles",
        "size": list(alloy_panels.SIZE),
        "frames": list(FRAMES),
        "samples": 64,
        "seed": result["seed"],
        "adaptive": result["adaptive"],
        "denoise": True,
    }
    require(
        job == expected
        and all(type(f) is int for f in job["frames"])
        and type(job["seed"]) is int
        and 0 <= job["seed"] <= 2147483647
        and 0 <= job["adaptive"] <= 1,
        f"{hd}: wrong Cycles job",
    )
    verified = alloy_control.verify(hd, job, result["worker"])
    result.pop("wall_s")
    result.pop("driver_cpu_s")
    require(result == verified, f"{hd}: result differs from verified worker output")
    writes = result.pop("writes")
    result.pop("worker")
    settings = {k: v for k, v in result.items() if k not in ("project", "audit_sha256")}
    hashes = {
        f"{hd.name}/result.json": result_hash,
        f"{hd.name}/job.json": job_hash,
        f"{hd.name}/worker.json": digest(hd / "worker.json"),
    }
    return settings, writes, hashes


def shot_sources(root, shot):
    scenes, settings, sources, builds = {}, {}, {}, {}
    for preset in PRESETS:
        folder = root / preset
        source, scenes[preset], hashes = check_build(folder, shot, preset)
        settings[preset], writes, render_hashes = check_render(folder, source)
        builds[preset] = {**hashes, **render_hashes}
        for frame, row in zip(FRAMES, writes, strict=True):
            sources[preset, frame] = {
                "method": preset,
                "path": f"{preset}/hd{shot}/frame_{frame:04d}.png",
                "sha256": row["sha256"],
                "result_sha256": render_hashes[f"hd{shot}/result.json"],
            }
    match(shot, scenes["hero"], scenes["fill"])
    require(settings["hero"] == settings["fill"], f"{shot}: settings or source digests differ")
    return sources, builds


def measure(root, source):
    data = (root / source["path"]).read_bytes()
    require(hashlib.sha256(data).hexdigest() == source["sha256"], f"Changed {source['path']}")
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        hist = image.convert("L").histogram()
    cumulative = list(accumulate(hist))
    n = cumulative[-1]
    middle = [bisect_right(cumulative, i) for i in ((n - 1) // 2, n // 2)]
    return {
        "dark_share_lt_20": sum(hist[:20]) / n,
        "highlight_share_gt_244": sum(hist[245:]) / n,
        "median_luma": sum(middle) / 2,
    }


def compare(root, dest, seed):
    if os.path.lexists(dest):
        raise FileExistsError(dest)
    root = root.resolve(strict=True)
    require(not dest.resolve().is_relative_to(root), "Destination must be outside the source tree")
    rng = random.Random(seed)
    trials, measurements = [], []
    builds = {}
    for shot in SHOTS:
        sources, builds[shot] = shot_sources(root, shot)
        for (_, frame), item in sources.items():
            measurements.append({"shot": shot, "frame": frame, **item, **measure(root, item)})
        order = list(PRESETS)
        rng.shuffle(order)
        for frame in (1, 96):
            trials.append((shot, frame, [sources[preset, frame] for preset in order]))
            order.reverse()
    rng.shuffle(trials)
    w, h = alloy_panels.SIZE
    crop = (w // 4, h // 4, 3 * w // 4, 3 * h // 4)
    answers, images = {}, {}
    for index, (shot, frame, sides) in enumerate(trials, 1):
        name = f"{index:02d}.png"
        images[name] = alloy_panels.panel(root, sides, crop)
        answers[name] = {
            "shot": shot,
            "frame": frame,
            "left": sides[0],
            "right": sides[1],
            "sha256": hashlib.sha256(images[name]).hexdigest(),
        }

    # No destination is created until all twelve inputs and four panels have decoded.
    dest.mkdir(parents=True)
    blind = dest / "blind"
    blind.mkdir()
    for name, data in images.items():
        (blind / name).write_bytes(data)
    (blind / "SHA256SUMS").write_text(
        "".join(f"{row['sha256']}  {name}\n" for name, row in answers.items())
    )
    metrics = dest / "metrics.json"
    write(
        metrics,
        {
            "luma": "Full displayed RGB8 frame, Pillow convert('L'), range 0..255",
            "size": alloy_panels.SIZE,
            "frames": measurements,
        },
    )
    key = dest / "key.json"
    write(
        key,
        {
            "seed": seed,
            "crop_xyxy": crop,
            "panels": answers,
            "source_sha256": builds,
            "metrics_sha256": digest(metrics),
        },
    )
    (dest / "key.sha256").write_text(f"{digest(key)}  key.json\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Parent of hero/ and fill/")
    parser.add_argument("dest", type=Path, help="New directory outside ROOT")
    parser.add_argument("--seed", type=int, required=True, help="Private presentation seed")
    args = parser.parse_args(argv)
    compare(args.root, args.dest, args.seed)


if __name__ == "__main__":
    main()
