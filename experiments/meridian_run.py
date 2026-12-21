"""Run one isolated development render. Use a fresh directory for each measurement."""

import argparse
import itertools
import json
import resource
import statistics
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path

from experiments.meridian import SIZES, N


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def frame_digest(folder, stamps):
    combined = sha256()
    for i, _ in stamps:
        combined.update(bytes.fromhex(digest(folder / f"frame_{i:04d}.png")))
    return combined.hexdigest()


def summarize(meta, wall):
    frames = [1, 48, N] if meta["probe"] else list(range(1, N + 1))
    if [i for i, _ in meta["times"]] != frames:
        raise ValueError("Incomplete frame receipts")
    t = [stamp for _, stamp in meta["times"]]
    gaps = [b - a for a, b in itertools.pairwise(t)]
    if not 0 < t[0] < t[-1] <= wall or not min(gaps) > 0:
        raise ValueError("Invalid write times")
    return {
        "first_write_in_blender_s": t[0],
        "median_interval_s": statistics.median(gaps),
        "max_interval_s": max(gaps),
        "frame_count": len(frames),
        "process_wall_s": wall,
        "outside_write_interval_s": wall - (t[-1] - t[0]),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--blender", default="blender")
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--height", type=int, choices=SIZES, default=360)
    p.add_argument("--probe", action="store_true")
    p.add_argument("--gpu-denoise", action="store_true")
    args = p.parse_args()
    project, dest = args.project.resolve(), args.output.resolve()
    if not project.is_file() or dest.exists() or args.samples < 1 or args.seed < 0:
        p.error("Use an existing project, new destination and valid samples/seed")
    script = Path(__file__).with_name("meridian.py").resolve()
    cmd = [
        args.blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(project),
        "--python-exit-code",
        "1",
        "--python",
        str(script),
        "--",
        str(dest),
        "--samples",
        str(args.samples),
        "--seed",
        str(args.seed),
        "--height",
        str(args.height),
    ]
    if args.probe:
        cmd.append("--probe")
    if args.gpu_denoise:
        cmd.append("--gpu-denoise")
    project_hash = digest(project)
    with dest.with_name(dest.name + ".log").open("x") as log:
        start = time.perf_counter()
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
        elapsed = time.perf_counter() - start
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    meta = json.loads((dest / "render.json").read_text())
    if meta["gpu_denoise_requested"] != args.gpu_denoise:
        raise ValueError("Denoising device request mismatch")
    if (meta["samples"], meta["seed"], meta["height"], meta["probe"]) != (
        args.samples,
        args.seed,
        args.height,
        args.probe,
    ):
        raise ValueError("Render settings do not match")
    if digest(project) != project_hash:
        raise ValueError("Project changed during render")
    receipt = summarize(meta, elapsed)
    receipt.update(
        project_sha256=project_hash,
        frames_digest=frame_digest(dest, meta["times"]),
        peak_rss_bytes=used.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        cpu_s=used.ru_utime + used.ru_stime,
        frame_bytes=sum((dest / f"frame_{i:04d}.png").stat().st_size for i, _ in meta["times"]),
        **{key: value for key, value in meta.items() if key != "times"},
    )
    encoded = json.dumps(receipt, indent=2, allow_nan=False)
    (dest / "receipt.json").write_text(encoded + "\n")
    print(encoded, flush=True)


if __name__ == "__main__":
    main()
