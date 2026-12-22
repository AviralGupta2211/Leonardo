"""Six guided Fusion probes at four mean primary paths. Only --capture runs Metal."""

import argparse
import ctypes
import math
import platform
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import (
    direct3_record,
    fusion_build,
    fusion_record,
    kernel3_record,
    quota_record,
    relay_run,
    stream_relay,
)
from . import priority_shader as shader
from .forge_design import read_hashed
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require
from .quota_record import FRAMES, SIZE
from .witness_runs import SHOTS

DETECTOR = "b8a5dcf2b559abc587cb2fe083709ace5c66a0902a51a76e5c7725ffe80c0e2f"
HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "evidence/70-lumen4/study.json"
FLAGS = ["-std=c++17", "-O3", "-shared", "-fPIC"]
ORDER = [
    (shot, arm)
    for shot in SHOTS
    for arm in (shader.ARMS if shot == "original" else shader.ARMS[::-1])
]
STAGES = ("beauty", "counts")


def compile_detector(source, temp):
    source = source.resolve(strict=True)
    require(digest(source) == DETECTOR, "Changed detector")
    library = temp / "estimate.dylib"
    subprocess.run(
        ["clang++", *FLAGS, "-arch", platform.machine(), "-x", "c++", source, "-o", library],
        check=True,
    )
    require(digest(source) == DETECTOR, "Detector changed during build")
    estimate = ctypes.CDLL(str(library)).estimate
    estimate.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_float)]
    estimate.restype = None
    return estimate


def cold(estimate, rgb, split="10/2"):
    require(type(rgb) is bytes and len(rgb) == 3 * math.prod(SIZE), "Wrong preview size")
    risk = (ctypes.c_float * shader.COUNT)(*([math.nan] * shader.COUNT))
    estimate(rgb, None, risk)
    return shader.allocate(list(risk), split)


def previews(root, shot, scene):
    dispatch, pin = read_hashed(direct3_record.DISPATCH)
    require(pin == direct3_record.DISPATCH_SHA, "Changed Dispatch study")
    (row,) = (r for r in dispatch["results"] if r["route"] == "rapid" and r["shot"] == shot)
    folder = root / "delivery/fresh" / f"rapid-{shot}"
    movie, pin = read_hashed(folder / "movie/result.json")
    path = folder / "movie/movie.mp4"
    require(pin == row["movie_receipt"] and digest(path) == row["movie"], "Changed preview")
    fresh, export_sha = read_hashed(folder / f"export{shot}/scene.json")
    matches(movie["code"], {"scene.json": export_sha})
    matches(
        movie,
        {
            "shot": shot,
            "frames": stream_relay.FRAMES,
            "size": list(SIZE),
            "project": row["project"],
            "triangles": scene["triangles"],
            "samples": 2,
            "mode": 1,
            "seed": 37,
        },
    )
    matches(
        fresh,
        {
            "project": movie["project"],
            **{k: scene[k] for k in ("frames", "objects", "triangles", "sky")},
        },
    )
    matches(
        movie["sink"],
        {
            "movie_sha256": row["movie"],
            "rgb_sha256": row["rgb_sha256"],
            "decoded_rgb_sha256": row["rgb_sha256"],
        },
    )
    # Decode in software and emit only the selected presentation indices.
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
    require(len(raw) == len(FRAMES) * stride, "Wrong preview count")
    frames = {}
    for i, f in enumerate(FRAMES):
        rgb = raw[i * stride : (i + 1) * stride]
        require(sha256(rgb).hexdigest() == row["rgb_sha256"][f - 1], "Changed RGB")
        frames[f] = rgb
    worker = movie["worker"]
    stream_relay.validate_worker(worker["rows"], worker["wall_s"])
    return frames, {
        "movie_sha256": row["movie"],
        "receipt_sha256": pin,
        "archive_96_wall_s": row["clock"]["wall_s"],
        "archive_worker_setup_s": worker["rows"][0]["setup_s"],
        "selected_worker_s": sum(worker["rows"][f - 1]["wall_s"] for f in FRAMES),
        "selected_gpu_s": sum(worker["rows"][f - 1]["gpu_s"] for f in FRAMES),
    }


def settings(root, dest, stage, shot, arm):
    args = kernel3_record.settings(
        root / "forge/hero",
        root / "finish",
        root / "delivery/fusion1/build",
        dest / stage,
        "middle",
        shot,
        arm,
    )
    require((args.samples, args.mode, args.iterations, args.seed) == (4, 1, 2, 37), "Bad settings")
    if stage == "counts":
        args.iterations = 0
    return args


def plan(root, dest, detector, split="10/2"):
    start = perf_counter()
    base, frozen = root / "forge/hero", root / "delivery/fusion1/build"
    info = fusion_record.verify_build(frozen, base, root / "alloy", fusion_build.OIDN)
    require(
        info["sha256"]["relay"]
        == "a276bd70282d7ec67116c5bcc96c403e26d71fd3ae6d448366ba718fd27bb8dc",
        "Wrong Fusion worker",
    )
    identity = frozen / "kernels/fusion.metal"
    masks, poses, sources, inputs = {}, {}, {}, {}
    times = {"decode_verify_s": {}, "detect_and_rank_s": {}}
    for shot in SHOTS:
        scene, code = relay_run.inputs(frozen, shot, root / "finish", identity)
        quota_record.aligned(settings(root, dest, "beauty", shot, "uniform"), scene, code)
        t = perf_counter()
        frames, inputs[shot] = previews(root, shot, scene)
        times["decode_verify_s"][shot] = perf_counter() - t
        for f, rgb in frames.items():
            pose = scene["frames"][f - 1]
            key = f"{shot}-{f}"
            poses[key] = {
                "camera_x_bits": shader.pose_key(pose["camera"]),
                "light_xyzw": pose["lights"][0][:4],
                "rgb_sha256": sha256(rgb).hexdigest(),
            }
            sources[key] = rgb
    t = perf_counter()
    with TemporaryDirectory(prefix="priority-", dir=HERE) as tmp:
        estimate = compile_detector(detector, Path(tmp))
        times["compile_load_s"] = perf_counter() - t
        for key, rgb in sources.items():
            t = perf_counter()
            masks[key] = cold(estimate, rgb, split)
            times["detect_and_rank_s"][key] = perf_counter() - t
            poses[key]["spp_sha256"] = {a: sha256(v).hexdigest() for a, v in masks[key].items()}
    t = perf_counter()
    programs = {}
    data = identity.read_bytes()
    require(sha256(data).hexdigest() == info["sha256"]["fusion.metal"], "Changed identity")
    for arm in shader.ARMS:
        planes = (
            None
            if arm == "uniform"
            else [(p["camera_x_bits"], masks[key][arm]) for key, p in poses.items()]
        )
        for stage in STAGES:
            programs[stage, arm] = shader.program(data, planes, counts=stage == "counts")
    times["generate_all_shaders_s"] = perf_counter() - t
    manifest = {
        "build": info,
        "detector": DETECTOR,
        "arch": platform.machine(),
        "flags": FLAGS,
        "dispatch": direct3_record.DISPATCH_SHA,
        "previews": inputs,
        "poses": poses,
        "order_per_pass": [list(v) for v in ORDER],
        "shaders": {f"{s}-{a}": sha256(v).hexdigest() for (s, a), v in programs.items()},
    }
    if split != "10/2":
        manifest["split"] = split
    times["shared_plan_wall_s"] = perf_counter() - start
    return manifest, times, programs, masks


def capture(root, dest, manifest, times, programs):
    t = perf_counter()
    dest.mkdir(parents=True)
    for stage in STAGES:
        (dest / stage).mkdir()
        for arm in shader.ARMS:
            with (dest / stage / f"fusion-{arm}.metal").open("xb") as out:
                out.write(programs[stage, arm])
    times["stage_files_s"] = perf_counter() - t
    write(dest / "plan.json", {"inputs": manifest, "planning": times})
    for stage in STAGES:
        print(stage, "case wall_s gpu_s", flush=True)
        for shot, arm in ORDER:
            args = settings(root, dest, stage, shot, arm)
            require(args.shader.read_bytes() == programs[stage, arm], "Changed shader")
            relay_run.run(args)


def check_costs(planning, manifest):
    require(
        set(planning["detect_and_rank_s"]) == set(manifest["poses"])
        and set(planning["decode_verify_s"]) == set(SHOTS),
        "Missing planning charges",
    )
    parts = [
        planning["compile_load_s"],
        planning["generate_all_shaders_s"],
        *planning["detect_and_rank_s"].values(),
        *planning["decode_verify_s"].values(),
    ]
    wall = planning["shared_plan_wall_s"]
    require(
        all(
            type(t) in (int, float) and math.isfinite(t) and t > 0
            for t in [*parts, wall, planning["stage_files_s"]]
        )
        and sum(parts) <= wall,
        "Invalid planning charges",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="archived output root")
    parser.add_argument("dest", type=Path, help="capture directory")
    parser.add_argument("--detector", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--capture", action="store_true")
    action.add_argument("--score", type=Path, metavar="NEW.json")
    parser.add_argument("--split", choices=sorted(shader.SPLITS), default="10/2")
    opt = parser.parse_args(argv)
    root, dest = opt.root, opt.dest
    for path in (dest, opt.score):
        if path is None:
            continue
        for name in ("delivery", "forge", "alloy", "finish"):
            require(not path.resolve().is_relative_to((root / name).resolve()), "Inside archive")
    fresh = opt.score or dest
    require(not fresh.exists() and not fresh.is_symlink(), "Fresh output required")
    if opt.score:
        require(not opt.score.resolve().is_relative_to(dest.resolve()), "Inside capture")
    manifest, times, programs, masks = plan(root, dest, opt.detector, opt.split)
    if opt.check:
        _, hashes = quota_record.references(root / "forge/hero")
        require(hashes == read(PREVIOUS)["reference_sha256"], "Changed controls")
        print("CPU preflight OK. Six cold masks, six shader sources, paired controls.")
    elif opt.capture:
        capture(root, dest, manifest, times, programs)
    else:
        from .priority_score import score

        saved = read(dest / "plan.json")
        require(saved["inputs"] == manifest, "Changed plan")
        planning = saved["planning"]
        check_costs(planning, manifest)
        write(opt.score, score(root, dest, manifest, planning, masks))


if __name__ == "__main__":
    main()
