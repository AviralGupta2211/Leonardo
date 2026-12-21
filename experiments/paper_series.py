"""Benchmark exact and series paper rendering in alternating, matched pairs."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

from PIL import Image

if __package__:
    from . import paper_scene, take_metrics
else:
    import paper_scene
    import take_metrics

_ARMS = ("exact", "series")
_PHASES = ("setup_s", "light_s", "paint_s", "write_s")
_FPS = 24


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _audit(scene):
    # Scene and layer names are free text. Publish only positional labels.
    layers = [{**layer, "id": f"layer_{i}"} for i, layer in enumerate(scene["layers"], 1)]
    return paper_scene.audit({**scene, "name": "paper", "layers": layers})


def _payload(scene, frames):
    return "".join(
        paper_scene.sample(scene, frame) + "\n" for frame in range(1, frames + 1)
    ).encode("ascii")


def _timed(command, stdin, stdout, stderr):
    """Wait on one PID. Child CPU and high-water RSS exclude the Python driver."""
    start = perf_counter()
    cpu = rss = None
    with subprocess.Popen(command, stdin=stdin, stdout=stdout, stderr=stderr) as child:
        if hasattr(os, "wait4"):
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            cpu = usage.ru_utime + usage.ru_stime
            if sys.platform in ("darwin", "linux"):
                rss = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        else:
            child.wait()
    wall = perf_counter() - start
    if child.returncode:
        stderr.seek(0)
        detail = stderr.read(1024).decode(errors="replace").strip()
        raise ValueError(f"{command[0]} exited {child.returncode}: {detail}")
    return {"wall_s": wall, "cpu_s": cpu, "peak_rss_bytes": rss}


def _summary(data, frames):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate renderer summary key")
        return result

    record = json.loads(data, object_pairs_hook=unique)
    if (
        not isinstance(record, dict)
        or record.keys() != {*_PHASES, "frames"}
        or type(record["frames"]) is not int
        or record["frames"] != frames
        or any(
            type(v) not in (int, float) or not math.isfinite(v) or v < 0
            for v in (record[k] for k in _PHASES)
        )
    ):
        raise ValueError("Invalid renderer summary or frame count")
    return record


def _probe(movie, size, frames, pixel_format):
    # -count_frames decodes the stream. Reject decoder errors even on exit 0.
    fields = "codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,nb_frames,nb_read_frames"
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            f"stream={fields}:format=format_name",
            "-of",
            "json",
            movie,
        ],
        capture_output=True,
        check=True,
    )
    if probe.stderr:
        raise ValueError("ffprobe reported decoding errors")
    metadata = json.loads(probe.stdout)
    expected = {
        "codec_type": "video",
        "codec_name": "h264",
        "width": size[0],
        "height": size[1],
        "pix_fmt": pixel_format,
        "avg_frame_rate": f"{_FPS}/1",
        "nb_frames": str(frames),
        "nb_read_frames": str(frames),
    }
    streams = metadata.get("streams", [])
    formats = metadata.get("format", {}).get("format_name", "").split(",")
    if (
        "mp4" not in formats
        or len(streams) != 1
        or any(streams[0].get(k) != v for k, v in expected.items())
    ):
        raise ValueError("Movie metadata or decoded frame count mismatch")
    return {k: streams[0][k] for k in expected}


def _encode(raw, movie, size, frames):
    width, height = size
    pixel_format = "yuv420p" if height % 2 == 0 else "yuv444p"
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{width}x{height}",
        "-framerate",
        str(_FPS),
        "-i",
        raw,
        "-c:v",
        "libx264",
        "-crf",
        "15",
        "-pix_fmt",
        pixel_format,
        "-movflags",
        "+faststart",
        movie,
    ]
    with tempfile.TemporaryFile() as err:
        timing = _timed(command, subprocess.DEVNULL, subprocess.DEVNULL, err)
        if err.tell():
            raise ValueError("FFmpeg reported encoding errors")
    return timing, _probe(movie, size, frames, pixel_format)


def _hash_frames(raw, stride, frames):
    with raw.open("rb") as stream:
        return [hashlib.sha256(stream.read(stride)).hexdigest() for _ in range(frames)]


def _run_pass(binary, samples, arm, folder, size, frames, baseline):
    start = perf_counter()
    width, height = size
    stride = width * height * 3
    raw, movie = folder / f"{arm}.rgb", folder / f"{arm}.mp4"
    command = [binary, arm, str(width), str(height)]
    samples.seek(0)
    with raw.open("wb") as output, tempfile.TemporaryFile() as err:
        render = _timed(command, samples, output, err)
        err.seek(0)
        phases = _summary(err.read(), frames)
    if raw.stat().st_size != frames * stride:
        raise ValueError(f"{arm}: incorrect RGB24 byte count")
    encode, video = _encode(raw, movie, size, frames)
    hashes = _hash_frames(raw, stride, frames)
    if baseline is not None and hashes != baseline:
        index = next(i for i, pair in enumerate(zip(hashes, baseline), 1) if pair[0] != pair[1])
        raise ValueError(f"{arm}: nondeterministic raw frame {index}")
    return {
        "arm": arm,
        "render": render,
        "phases": phases,
        "encode": encode,
        "render_plus_encode_s": render["wall_s"] + encode["wall_s"],
        "video": video,
        "pass_wall_s": perf_counter() - start,
    }, hashes


def _compare(folder, size, frames, hashes):
    stride = size[0] * size[1] * 3
    rows, previous = [], None
    still_frame = (frames + 1) // 2
    with (folder / "exact.rgb").open("rb") as exact, (folder / "series.rgb").open("rb") as series:
        for frame in range(1, frames + 1):
            images = []
            for arm, stream in zip(_ARMS, (exact, series), strict=True):
                pixels = stream.read(stride)
                if hashlib.sha256(pixels).hexdigest() != hashes[arm][frame - 1]:
                    raise ValueError(f"{arm}: raw frame {frame} changed before comparison")
                image = Image.frombytes("RGB", size, pixels)
                if frame == still_frame:
                    still = folder / f"{arm}.png"
                    image.save(still)
                    with Image.open(still, formats=["PNG"]) as check:
                        if check.size != size or check.mode != "RGB" or check.tobytes() != pixels:
                            raise ValueError(f"{arm}: still mismatch")
                images.append(image)
            row, previous = take_metrics._measure(frame, *images, previous)
            rows.append(row)
    return take_metrics._summary(rows, size), still_frame


def _medians(passes):
    result = {}
    for arm in _ARMS:
        records = [p for p in passes if p["arm"] == arm]
        result[arm] = {
            "render_process_s": median(p["render"]["wall_s"] for p in records),
            "encode_s": median(p["encode"]["wall_s"] for p in records),
            "render_plus_encode_s": median(p["render_plus_encode_s"] for p in records),
        }
    return result


def _benchmark(args):
    begin = perf_counter()
    size = (args.height * 16 // 9, args.height)
    binary, scene, out = args.binary.resolve(strict=True), args.scene, args.output.absolute()
    scene_hash, binary_hash = _sha(scene), _sha(binary)
    model = paper_scene.load_scene(scene)
    audit = _audit(model)
    payload = _payload(model, args.frames)
    out.mkdir(parents=True, exist_ok=False)
    passes, hashes, artifacts = [], {}, {}
    order = _ARMS if args.first == "exact" else _ARMS[::-1]
    preparation_s = perf_counter() - begin
    with tempfile.TemporaryDirectory(dir=out) as temp, tempfile.TemporaryFile() as samples:
        folder = Path(temp)
        samples.write(payload)
        for repeat in range(1, args.repeats + 1):
            for arm in order:
                record, hashes[arm] = _run_pass(
                    binary, samples, arm, folder, size, args.frames, hashes.get(arm)
                )
                passes.append({"repeat": repeat, **record})
            order = order[::-1]
        comparison_start = perf_counter()
        metrics, still_frame = _compare(folder, size, args.frames, hashes)
        comparison_s = perf_counter() - comparison_start
        if _sha(scene) != scene_hash or _sha(binary) != binary_hash:
            raise ValueError("Scene or binary changed during the benchmark")
        for arm in _ARMS:
            for ext in (
                ("png", "mp4", "rgb") if getattr(args, "save_raw", False) else ("png", "mp4")
            ):
                path = folder / f"{arm}.{ext}"
                artifacts[path.name] = {"sha256": _sha(path), "bytes": path.stat().st_size}
                path.rename(out / path.name)
    return {
        "scene_sha256": scene_hash,
        "preparation_s": preparation_s,
        "raw_comparison_and_stills_s": comparison_s,
        "benchmark_wall_s": perf_counter() - begin,
        "binary_sha256": binary_hash,
        "samples_sha256": hashlib.sha256(payload).hexdigest(),
        "size": list(size),
        "frames": args.frames,
        "repeats": args.repeats,
        "first": args.first,
        "fps": _FPS,
        "still_frame": still_frame,
        "passes": passes,
        "medians": _medians(passes),
        "raw_frame_sha256": hashes,
        "artifacts": artifacts,
        "audit": audit,
        "integrity": {
            "inputs_unchanged": True,
            "raw_bytes_per_pass": math.prod(size) * 3 * args.frames,
            "summaries_verified": True,
            "repeat_deterministic": True if args.repeats > 1 else None,
            "stills_match_raw": True,
            "movies_decoded_and_verified": len(passes),
            "consecutive_repeated_frames": {
                arm: [i for i in range(2, args.frames + 1) if seq[i - 1] == seq[i - 2]]
                for arm, seq in hashes.items()
            },
        },
        "metrics": metrics,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Requires FFmpeg with libx264 and ffprobe on PATH. Each repeat runs both
arms serially and reverses their order for the next pair. Each pass starts
fresh processes and writes temporary RGB24, then H.264 MP4 (24 fps, CRF 15,
yuv420p or yuv444p for odd heights). Allow space for two raw sequences.

report.json lists passes in execution order. Render wall includes process
startup, sampling input reads, raw writes and shutdown. Combined medians use
each pass's render + encode wall times. pass_wall_s also includes validation,
decoding and hashing. CPU seconds and peak RSS bytes are per child where
available. Final comparison and still export are outside these timings.

The geometric audit covers all 96 frames with one-based layer labels.
Ordered SHA-256 hashes cover every raw frame. Exact is the reference for
take_metrics, with transitions numbered by the later frame. Each arm keeps
its last movie and a middle PNG. Exit 0 means measurement completed, even
if quality thresholds fail. Exit 2 indicates invalid inputs, inconsistent
repeats or process/audit errors. Failed runs can leave the output directory.""",
    )
    parser.add_argument("binary", type=Path, help="renderer executable accepting ARM WIDTH HEIGHT")
    parser.add_argument("scene", type=Path, metavar="scene.json", help="paper_scene input file")
    parser.add_argument("output", type=Path, metavar="NEW_OUTPUT", help="must not already exist")
    parser.add_argument("--height", type=int, default=360, help="16:9 height, multiple of 9 (360)")
    parser.add_argument("--repeats", type=int, default=3, help="pairs (3), one skips repeat check")
    parser.add_argument("--first", choices=_ARMS, default="series", help="initial arm (series)")
    parser.add_argument("--save-raw", action="store_true", help="keep both final RGB24 files")
    parser.add_argument("--frames", type=int, default=96, help="timeline prefix length, 2–96 (96)")
    args = parser.parse_args(argv)
    if args.height <= 0 or args.height % 9:
        parser.error("height must be a positive multiple of 9")
    if args.repeats < 1 or not 2 <= args.frames <= 96:
        parser.error("expected positive repeats and 2 to 96 frames for temporal scoring")
    try:
        report = _benchmark(args)
        data = json.dumps(report, indent=2, allow_nan=False)
        with (args.output / "report.json").open("x", encoding="utf-8") as stream:
            stream.write(data + "\n")
    except (OSError, ValueError, OverflowError, subprocess.CalledProcessError) as exc:
        print(f"Benchmark failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
