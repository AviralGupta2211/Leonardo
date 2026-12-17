"""Build, reopen and independently measure the selected response in Blender."""

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

from .relaxation_check import audit_path

HERE = Path(__file__).resolve().parent


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def store(p, data):
    with p.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")


def inspect_frames(folder):
    from PIL import Image, ImageChops, ImageStat

    if len(list(folder.glob("frame_*.png"))) != 96:
        raise ValueError("Incomplete frame set")
    previous = None
    rows = []
    for n in range(1, 97):
        path = folder / f"frame_{n:04d}.png"
        with Image.open(path, formats=["PNG"]) as image:
            image.load()
            if image.size != (640, 360) or image.mode != "RGB":
                raise ValueError("Unexpected image")
            gray = image.convert("L")
            stats = ImageStat.Stat(gray)
            if stats.stddev[0] < 8 or not 10 < stats.mean[0] < 245:
                raise ValueError(f"Low information frame {n}")
            delta = (
                ImageStat.Stat(ImageChops.difference(previous, gray)).mean[0] if previous else None
            )
            if delta == 0 and not 29 <= n <= 36:
                raise ValueError(f"Unexpected duplicate {n}")
            rows.append({"frame": n, "sha256": sha(path), "mean": stats.mean[0], "change": delta})
            previous = gray
    return rows


def run(blender, dest, validation, asset, device, arm, mint=False):
    start = time.monotonic()
    dest = dest.resolve()
    dest.mkdir(parents=True)
    folder = dest / "scene"
    result = json.loads(validation.read_text())["results"][arm]
    depths = result["depths"]
    if not result["accepted"] or not audit_path(depths)["passed"]:
        raise ValueError("Require accepted recovery path")
    store(
        dest / "job.json",
        {
            "dest": str(folder),
            "asset": asset,
            "mint": mint,
            "resources": str(HERE.parent / "src/leonardo/studio/resources"),
            "depths": depths,
        },
    )
    store(dest / "check.json", {"depths": depths, "output": str(dest / "audit.json")})
    elapsed = {}

    def call(key, args, limit):
        t = time.monotonic()
        with (dest / (key + ".log")).open("xb") as log:
            try:
                subprocess.run(
                    args,
                    check=True,
                    timeout=limit,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            finally:
                elapsed[key] = time.monotonic() - t
                store(dest / (key + "-time.json"), elapsed[key])

    base = [
        str(blender.resolve()),
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
    ]
    call("build", [*base, "--python", str(HERE / "press.py"), "--", str(dest / "job.json")], 180)
    project = folder / "press.blend"
    call(
        "reopen",
        [
            *base,
            str(project),
            "--python",
            str(HERE / "press_audit.py"),
            "--",
            str(dest / "check.json"),
        ],
        180,
    )
    audit = json.loads((dest / "audit.json").read_text())
    if not audit["passed"] or len(audit["frames"]) != 96 or audit["blend_sha256"] != sha(project):
        raise ValueError(f"Geometry rejected: {audit['failures'][:3]}")
    call(
        "render",
        [*base, str(project), "--python", str(HERE / "press_frames.py"), "--", str(folder), device],
        3600,
    )
    tick = time.monotonic()
    rows = inspect_frames(folder)
    elapsed["inspect"] = time.monotonic() - tick
    movie = dest / "preview.mp4"
    call(
        "encode",
        [
            "ffmpeg",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            str(folder / "frame_%04d.png"),
            "-frames:v",
            "96",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-movflags",
            "+faststart",
            str(movie),
        ],
        180,
    )
    runtime = json.loads((folder / "runtime.json").read_text())
    manifest = json.loads((folder / "manifest.json").read_text())
    report = {
        "asset": asset,
        "arm": arm,
        "mint": mint,
        "runtime": runtime,
        "inputs": manifest.get("packed_resources", []),
        "frames": rows,
        "audit": {k: v for k, v in audit.items() if k != "frames"},
        "audit_sha256": sha(dest / "audit.json"),
        "movie_sha256": sha(movie),
        "cost_s": elapsed,
        "wall_s": time.monotonic() - start,
    }
    store(dest / "receipt.json", report)
    print(
        json.dumps(
            {"asset": asset, "runtime": runtime, "seconds": elapsed, "total": report["wall_s"]}
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("blender", type=Path)
    cli.add_argument("dest", type=Path)
    cli.add_argument("validation", type=Path)
    cli.add_argument("--asset", choices=("procedural", "hybrid"), required=True)
    cli.add_argument("--device", choices=("CPU", "METAL"), default="METAL")
    cli.add_argument("--arm", choices=("offline", "deepseek", "kimi", "both"), default="offline")
    cli.add_argument("--mint", action="store_true")
    run(**vars(cli.parse_args()))
