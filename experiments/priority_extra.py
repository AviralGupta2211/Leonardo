"""Development transfer check for the fixed 6/2 split. Only --capture runs Metal."""

import argparse
import math
import platform
import subprocess
from hashlib import sha256
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image, ImageChops

from . import (
    direct3_record,
    direct3_run,
    fusion_build,
    fusion_record,
    priority,
    priority_score,
    quota_record,
    relay_record,
    relay_run,
    rescue_metric,
    stream_relay,
    take_metrics,
)
from . import priority_shader as shader
from .forge_design import read_hashed
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require
from .priority import ORDER, SHOTS, SIZE

FRAMES = [19, 53, 82]
SPLIT = "6/2"
WORKER_SHA = "a276bd70282d7ec67116c5bcc96c403e26d71fd3ae6d448366ba718fd27bb8dc"
DIRECT = priority.HERE.parent / "evidence/66-direct/study.json"
DIRECT_SHA = "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"
FLOOR = take_metrics._LIMITS["min_ssim"]


def selected(folder, row):
    """Bind the receipt, movie and one-based presentation indices to a pinned study."""
    movie, pin = read_hashed(folder / "result.json")
    path = folder / "movie.mp4"
    matches(row, {"movie_receipt": pin, "movie": digest(path)})
    hashes = row["rgb_sha256"]
    require(len(hashes) == 96, "Wrong timeline")
    matches(
        movie["sink"],
        {"movie_sha256": row["movie"], "rgb_sha256": hashes, "decoded_rgb_sha256": hashes},
    )
    select = "+".join(f"eq(n,{f - 1})" for f in FRAMES)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-hwaccel",
            "none",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-vf",
            f"select='{select}'",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    stride = math.prod(SIZE) * 3
    require(len(raw) == stride * len(FRAMES), "Wrong decoded length")
    frames = {}
    for i, f in enumerate(FRAMES):
        rgb = raw[i * stride : (i + 1) * stride]
        require(sha256(rgb).hexdigest() == hashes[f - 1], "Changed RGB")
        frames[f] = rgb
    return movie, frames


def previews(root, shot, scene, dispatch):
    (row,) = (r for r in dispatch["results"] if r["route"] == "rapid" and r["shot"] == shot)
    folder = root / "delivery/fresh" / f"rapid-{shot}"
    movie, frames = selected(folder / "movie", row)
    export, pin = read_hashed(folder / f"export{shot}/scene.json")
    matches(movie["code"], {"scene.json": pin})
    matches(
        movie,
        {
            "shot": shot,
            "project": row["project"],
            "triangles": scene["triangles"],
            "frames": stream_relay.FRAMES,
            "size": list(SIZE),
            "samples": 2,
            "mode": 1,
            "seed": 37,
        },
    )
    matches(
        export,
        {
            "project": row["project"],
            **{k: scene[k] for k in ("frames", "objects", "triangles", "sky")},
        },
    )
    worker = movie["worker"]
    rows = worker["rows"]
    stream_relay.validate_worker(rows, worker["wall_s"])
    return frames, {
        "movie_sha256": row["movie"],
        "receipt_sha256": row["movie_receipt"],
        "archive_96_wall_s": row["clock"]["wall_s"],
        "archive_worker_setup_s": rows[0]["setup_s"],
        "selected_worker_s": sum(rows[f - 1]["wall_s"] for f in FRAMES),
        "selected_gpu_s": sum(rows[f - 1]["gpu_s"] for f in FRAMES),
    }


def settings(root, dest, shot, arm):
    args = priority.settings(root, dest, "beauty", shot, arm)
    args.frames = ",".join(map(str, FRAMES))
    return args


def plan(root, dest, detector):
    start = perf_counter()
    frozen = root / "delivery/fusion1/build"
    build = fusion_record.verify_build(
        frozen, root / "forge/hero", root / "alloy", fusion_build.OIDN
    )
    matches(
        build["sha256"],
        {"relay": WORKER_SHA},
    )
    identity = frozen / "kernels/fusion.metal"
    dispatch, pin = read_hashed(direct3_record.DISPATCH)
    require(pin == direct3_record.DISPATCH_SHA, "Changed Dispatch study")
    times = {"decode_verify_s": {}, "detect_and_rank_s": {}}
    poses, masks, inputs = {}, {}, {}
    with TemporaryDirectory(prefix="priority-extra-") as tmp:
        t = perf_counter()
        estimate = priority.compile_detector(detector, Path(tmp))
        times["compile_load_s"] = perf_counter() - t
        for shot in SHOTS:
            scene, code = relay_run.inputs(frozen, shot, root / "finish", identity)
            quota_record.aligned(settings(root, dest, shot, "uniform"), scene, code)
            t = perf_counter()
            frames, inputs[shot] = previews(root, shot, scene, dispatch)
            times["decode_verify_s"][shot] = perf_counter() - t
            for f, rgb in frames.items():
                key = f"{shot}-{f}"
                pose = scene["frames"][f - 1]
                t = perf_counter()
                masks[key] = priority.cold(estimate, rgb, SPLIT)
                times["detect_and_rank_s"][key] = perf_counter() - t
                poses[key] = {
                    "eye": pose["camera"][:3],
                    "key": pose["lights"][0][:4],
                    "rgb_sha256": sha256(rgb).hexdigest(),
                    "spp_sha256": {a: sha256(m).hexdigest() for a, m in masks[key].items()},
                }
    t = perf_counter()
    data = identity.read_bytes()
    matches(build["sha256"], {"fusion.metal": sha256(data).hexdigest()})
    programs = {"uniform": shader.program(data)}
    for arm in ("priority", "inverted"):
        planes = [(shader.pose_key(p["eye"]), masks[k][arm]) for k, p in poses.items()]
        programs[arm] = shader.program(data, planes)
    times["generate_all_shaders_s"] = perf_counter() - t
    manifest = {
        "build": build,
        "detector": priority.DETECTOR,
        "flags": priority.FLAGS,
        "arch": platform.machine(),
        "dispatch": pin,
        "previews": inputs,
        "poses": poses,
        "split": SPLIT,
        "order": [list(pair) for pair in ORDER],
        "shaders": {a: sha256(program).hexdigest() for a, program in programs.items()},
    }
    times["shared_plan_wall_s"] = perf_counter() - start
    return manifest, times, programs


def capture(root, dest, manifest, times, programs):
    start = perf_counter()
    dest.mkdir(parents=True)
    (dest / "beauty").mkdir()
    for arm, data in programs.items():
        with (dest / "beauty" / f"fusion-{arm}.metal").open("xb") as out:
            out.write(data)
    times["stage_files_s"] = perf_counter() - start
    write(dest / "plan.json", {"inputs": manifest, "planning": times})
    for shot, arm in ORDER:
        args = settings(root, dest, shot, arm)
        require(args.shader.read_bytes() == programs[arm], "Changed shader")
        relay_run.run(args)


def verify(root, dest, manifest):
    cases = {}
    for shot, arm in ORDER:
        args = settings(root, dest, shot, arm)
        scene, code = relay_run.inputs(args.root, shot, args.finish, args.shader)
        quota_record.aligned(args, scene, code)
        matches(
            code,
            {
                "relay": manifest["build"]["sha256"]["relay"],
                args.shader.name: manifest["shaders"][arm],
            },
        )
        receipt = read(args.dest / "result.json")
        matches(
            receipt,
            {
                "backend": "relay",
                "project": scene["project"],
                "code": code,
                "triangles": scene["triangles"],
                "frames": FRAMES,
                "size": list(SIZE),
                "mode": args.mode,
                "iterations": args.iterations,
                "seed": args.seed,
                "samples": args.samples,
            },
        )
        relay_record.check_times(receipt)
        paths = [args.dest / f"frame_{f:04d}.png" for f in FRAMES]
        require(set(args.dest.glob("*.png")) == set(paths), "Unexpected PNG inventory")
        for f, row in zip(FRAMES, receipt["writes"], strict=True):
            matches(row, {"frame": f})
        cases[shot, arm] = paths, receipt
    require(len({r["device"] for _, r in cases.values()}) == 1, "Mixed devices")
    return cases


def references(root, poses):
    study, pin = read_hashed(DIRECT)
    require(pin == DIRECT_SHA, "Changed Direct3 study")
    refs, hashes = {}, {}
    for shot in SHOTS:
        row = study["shots"][shot]
        folder = root / "delivery/direct3" / f"direct3-{shot}"
        direct3_record.recheck(folder, row)
        movie, frames = selected(folder / "movie", row)
        matches(movie["settings"], {"samples": 8, "size": list(SIZE)})
        direct3_run.check_take(folder / "movie", row["job"], movie)
        for f, rgb in frames.items():
            key = f"{shot}-{f}"
            pose = poses[key]
            matches(movie["writes"][f - 1]["pose"], {"eye": pose["eye"], "key": pose["key"]})
            refs[shot, f] = Image.frombytes("RGB", SIZE, rgb)
            hashes[key] = row["rgb_sha256"][f - 1]
    return refs, hashes


def measure(frame, image, ref):
    metrics, _ = take_metrics._measure(frame, ref, image, None)
    scores = rescue_metric.scores(ref, image)
    block = take_metrics._BLOCK
    expected = math.ceil(image.width / block) * math.ceil(image.height / block)
    require(
        len(scores) == expected and min(scores) == metrics["min_block_ssim"], "SSIM grid mismatch"
    )
    failed = {i for i, score in enumerate(scores) if score < FLOOR}
    error = ImageChops.difference(image, ref)
    metrics.update(
        blocks=len(scores),
        failures=len(failed),
        peak_rgb8=max(hi for _, hi in error.getextrema()),
        rgb_mse=sum((i % 256) ** 2 * n for i, n in enumerate(error.histogram()))
        / (image.width * image.height * 3 * 255**2),
    )
    return metrics, failed


def summarize(rows):
    probes = [p for row in rows for p in row["probes"]]
    return {
        **{
            k: sum(p[k] for p in probes)
            for k in ("blocks", "failures", "resolved", "introduced", "retained")
        },
        **{k: fmean(p[k] for p in probes) for k in ("rgb_mae", "rgb_mse", "ssim")},
        "min_block_ssim": min(p["min_block_ssim"] for p in probes),
        "max_tile_mae": max(p["max_tile_mae"] for p in probes),
        "peak_rgb8": max(p["peak_rgb8"] for p in probes),
        "beauty": {k: sum(row["beauty"][k] for row in rows) for k in rows[0]["beauty"]},
    }


def score(root, dest, manifest, planning):
    cases = verify(root, dest, manifest)
    refs, hashes = references(root, manifest["poses"])
    baseline, results, summary = {}, {}, {}
    for arm in shader.ARMS:
        rows = results[arm] = []
        for shot in SHOTS:
            paths, receipt = cases[shot, arm]
            probes = []
            for f, path, w in zip(FRAMES, paths, receipt["writes"], strict=True):
                image = quota_record.pinned(path, w["sha256"])
                probe, failed = measure(f, image, refs[shot, f])
                if arm == "uniform":
                    baseline[shot, f] = failed
                prior = baseline[shot, f]
                probe.update(
                    sha256=w["sha256"],
                    gpu_s=w["worker"]["gpu_s"],
                    introduced=len(failed - prior),
                    resolved=len(prior - failed),
                    retained=len(prior & failed),
                )
                probes.append(probe)
            rows.append(
                {
                    "shot": shot,
                    "beauty": priority_score.costs(receipt),
                    "probes": probes,
                    **{k: receipt[k] for k in ("device", "project", "triangles", "code")},
                }
            )
        item = summary[arm] = summarize(rows)
        item["delta_vs_uniform"] = {
            k: item[k] - summary["uniform"][k]
            for k in (
                "failures",
                "min_block_ssim",
                "rgb_mae",
                "rgb_mse",
                "max_tile_mae",
                "peak_rgb8",
            )
        }
        print(
            arm,
            "failures",
            item["failures"],
            "min SSIM",
            item["min_block_ssim"],
            "RGB MAE",
            item["rgb_mae"],
        )
    return {
        "scope": (
            "Development transfer within one sweep. Single Direct3 reference. "
            "No measured ray counts, temporal or speed claims."
        ),
        "inputs": manifest,
        "planning": planning,
        "direct3_study_sha256": DIRECT_SHA,
        "reference_sha256": hashes,
        "settings": {
            "frames": FRAMES,
            "size": list(SIZE),
            "reference_samples": 8,
            "seed": 37,
            "mode": 1,
            "guided_profile": 2,
            "ssim_floor": FLOOR,
            "mean_spp": 4,
            "spp_high_low_risk": {"uniform": [4, 4], "priority": [6, 2], "inverted": [2, 6]},
            "theoretical_primary_per_frame": 4 * math.prod(SIZE),
        },
        "summary": summary,
        "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--detector", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--capture", action="store_true")
    action.add_argument("--score", type=Path)
    opt = parser.parse_args(argv)
    root, dest = opt.root, opt.dest
    for path in (dest, opt.score):
        if path:
            for name in ("delivery", "forge", "alloy", "finish"):
                require(
                    not path.resolve().is_relative_to((root / name).resolve()), "Inside archive"
                )
    fresh = opt.score or dest
    require(not fresh.exists() and not fresh.is_symlink(), "Fresh output required")
    if opt.score:
        require(not opt.score.resolve().is_relative_to(dest.resolve()), "Inside capture")
    manifest, times, programs = plan(root, dest, opt.detector)
    if opt.check:
        references(root, manifest["poses"])
        print("CPU preflight OK. Six poses, three shaders, pinned Direct3 references.")
    elif opt.capture:
        capture(root, dest, manifest, times, programs)
    else:
        saved = read(dest / "plan.json")
        require(saved["inputs"] == manifest, "Changed plan")
        priority.check_costs(saved["planning"], manifest)
        write(opt.score, score(root, dest, manifest, saved["planning"]))


if __name__ == "__main__":
    main()
