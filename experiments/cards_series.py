"""Render a solid paper scene through the analytic backend to lossless RGB PNG."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

from experiments import paper_scene, paper_series
from experiments.cards_blender import prepare


def render(scene, binary, out, height, probe):
    start = perf_counter()
    source = scene.read_bytes()
    data, _ = prepare(source.decode("utf8"))
    audit = paper_series._audit(data)
    frames = [1, 48, 96] if probe else list(range(1, 97))
    payload = "".join(paper_scene.sample(data, f) + "\n" for f in frames).encode("ascii")
    out.mkdir()
    width = height * 16 // 9
    raw = out / "linear-display.rgb"
    signature = paper_series._sha(binary)
    with tempfile.TemporaryFile() as inp, raw.open("xb") as stream, tempfile.TemporaryFile() as err:
        inp.write(payload)
        inp.seek(0)
        prep = perf_counter() - start
        proc = paper_series._timed([binary, "series", str(width), str(height)], inp, stream, err)
        err.seek(0)
        phases = paper_series._summary(err.read(), len(frames))
    if raw.stat().st_size != width * height * 3 * len(frames):
        raise ValueError("wrong RGB byte count")
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-framerate",
        "24",
        "-i",
        raw,
        "-map_metadata",
        "-1",
        "-c:v",
        "png",
        "-compression_level",
        "1",
        out / "frame_%04d.png",
    ]
    with tempfile.TemporaryFile() as err:
        encode = paper_series._timed(cmd, subprocess.DEVNULL, subprocess.DEVNULL, err)
    if probe:
        for i in (2, 3):
            (out / f"frame_{i:04d}.png").rename(out / f"frame_{frames[i - 1]:04d}.png")
    duration = perf_counter() - start
    names = [f"frame_{i:04d}.png" for i in frames]
    if {p.name for p in out.glob("*.png")} != set(names):
        raise ValueError("wrong output timeline")
    ordered = [paper_series._sha(out / f) for f in names]
    if source != scene.read_bytes() or signature != paper_series._sha(binary):
        raise ValueError("input changed")
    info = {
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "executable_sha256": signature,
        "raw_sha256": paper_series._sha(raw),
        "height": height,
        "width": width,
        "frames": frames,
        "preparation_s": prep,
        "render": proc,
        "phases": phases,
        "encode_png": encode,
        "scene_to_last_png_s": duration,
        "png_sha256": ordered,
        "minimum_visible_fraction": min(
            (min(layer["visible_fraction"]) for layer in audit["layers"]), default=None
        ),
        "wall_s_with_hashes": perf_counter() - start,
    }
    with (out / "receipt.json").open("x") as f:
        json.dump(info, f, allow_nan=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--height", type=int, choices=(360, 720, 1080), default=360)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    render(args.scene, args.binary.resolve(), args.out, args.height, args.probe)
