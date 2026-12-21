"""Archive one complete card PNG take at 24 fps and verify every PTS and RGB byte.

Compare png_sha256 in order with cards_series.png_sha256 or the corresponding
arm of a full cards_metrics.png_sha256. No input receipt is required or read.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from time import perf_counter, process_time

from PIL import ImageFile

from . import paper_series
from . import take_metrics as take
from .cards_metrics import _identity, _sha

_FPS = 24
_SIZES = {height: (width, height) for width, height in take._SIZES.values()}
_FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
_BRAND_TAGS = {"major_brand", "minor_version", "compatible_brands"}


def _driver_peak_rss():
    if sys.platform not in ("darwin", "linux"):
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def _run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL):
    with tempfile.TemporaryFile() as err:
        timing = paper_series._timed(command, stdin, stdout, err)
        if err.tell():
            raise ValueError(f"{command[0]} reported errors")
    return timing


def _load(folder, size, raw, identities):
    png_hashes, rgb_hashes = [], []
    loading = hashing = 0.0
    for name in take._NAMES:
        path = folder / name
        start = perf_counter()
        pixels = take._read(path, size).tobytes()
        raw.write(pixels)
        loading += perf_counter() - start
        start = perf_counter()
        png_hashes.append(_sha(path, identities[name]))
        rgb_hashes.append(hashlib.sha256(pixels).hexdigest())
        hashing += perf_counter() - start
    raw.seek(0)
    return png_hashes, rgb_hashes, loading, hashing


def _encode(raw, movie, size):
    # Raw input isolates PNG loading and discards all PNG metadata. The leading
    # '+' forbids automatic pixel format conversions. Drop x264's SEI user data.
    command = [
        *_FFMPEG,
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{size[0]}x{size[1]}",
        "-framerate",
        str(_FPS),
        "-i",
        "pipe:0",
        "-map_metadata",
        "-1",
        "-map_metadata:s:v",
        "-1",
        "-map_chapters",
        "-1",
        "-c:v",
        "libx264rgb",
        "-crf",
        "0",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "+rgb24",
        "-fps_mode",
        "passthrough",
        "-fflags",
        "+bitexact",
        "-metadata:s:v",
        "encoder=",
        "-empty_hdlr_name",
        "1",
        "-bsf:v",
        "filter_units=remove_types=6",
        movie,
    ]
    return _run(command, stdin=raw)


def _stream_tags(tags):
    # Older MOV demuxers expose the zeroed vendor field and may synthesize
    # default handler or codec identifiers even for metadata-free raw input.
    defaults = {
        "language": {"und"},
        "vendor_id": {"[0][0][0][0]", "FFMP"},
        "handler_name": {"", "VideoHandler"},
    }
    for key, value in tags.items():
        if key == "encoder" and re.fullmatch(
            r"(?:Lavc(?:[0-9]+(?:\.[0-9]+){0,2})? )?libx264rgb", value
        ):
            continue
        if value not in defaults.get(key, ()):
            return False
    return True


def _validate_probe(data, size):
    expected = {
        "codec_type": "video",
        "codec_name": "h264",
        "width": size[0],
        "height": size[1],
        "pix_fmt": "gbrp",
        "color_range": "pc",
        "color_space": "gbr",
        "avg_frame_rate": f"{_FPS}/1",
        "r_frame_rate": f"{_FPS}/1",
        "nb_frames": str(take._COUNT),
        "nb_read_frames": str(take._COUNT),
        "start_pts": 0,
    }
    try:
        if len(data["streams"]) != 1:
            raise ValueError("Expected exactly one video stream")
        stream = data["streams"][0]
        container = data["format"]
        frames = data["frames"]
        if (
            "mp4" not in container["format_name"].split(",")
            or container.get("tags", {}).keys() - _BRAND_TAGS
            or not _stream_tags(stream.get("tags", {}))
            or any(type(stream[k]) is not type(v) or stream[k] != v for k, v in expected.items())
            or type(stream["duration_ts"]) is not int
            or len(frames) != take._COUNT
        ):
            mismatches = [k for k, v in expected.items() if stream.get(k) != v]
            raise ValueError(
                f"Unexpected MP4 stream or frame count ({mismatches}, "
                f"validated tags={_stream_tags(stream.get('tags', {}))}, frames={len(frames)})"
            )
        base = stream["time_base"]
        if not re.fullmatch(r"[1-9]\d*/[1-9]\d*", base):
            raise ValueError("Invalid time base")
        step = 1 / (Fraction(base) * _FPS)
        if step.denominator != 1 or stream["duration_ts"] != step * take._COUNT:
            raise ValueError("Invalid movie duration or time base")
        pts = []
        for index, frame in enumerate(frames):
            stamp = frame["pts"]
            duration = frame.get("duration", frame.get("pkt_duration"))
            if (
                type(stamp) is not int
                or type(duration) is not int
                or stamp != index * step
                or duration != step
            ):
                raise ValueError(f"Invalid PTS or duration at frame {index + 1}")
            pts.append(stamp)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed ffprobe report") from exc
    return {
        **expected,
        "time_base": base,
        "ticks_per_frame": int(step),
        "duration_ts": stream["duration_ts"],
        "pts": pts,
    }


def _probe(movie, size, *, threads=None):
    fields = (
        "format=format_name:format_tags:stream_tags:"
        "stream=codec_type,codec_name,width,height,pix_fmt,color_range,color_space,"
        "avg_frame_rate,r_frame_rate,nb_frames,nb_read_frames,start_pts,duration_ts,time_base:"
        "frame=pts,duration,pkt_duration"
    )
    command = [
        "ffprobe",
        "-v",
        "error",
        *([] if threads is None else ["-threads", str(threads)]),
        "-count_frames",
        "-show_frames",
        "-show_entries",
        fields,
        "-of",
        "json",
        movie,
    ]
    with tempfile.TemporaryFile() as report:
        timing = _run(command, stdout=report)
        report.seek(0)
        return _validate_probe(json.load(report), size), timing


def _decode(movie, decoded):
    command = [
        *_FFMPEG,
        "-i",
        movie,
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    return _run(command, stdout=decoded)


def _verify(raw, decoded, size, rgb_hashes):
    raw.seek(0)
    decoded.seek(0)
    length = size[0] * size[1] * 3
    verified = []
    for index, digest in enumerate(rgb_hashes, 1):
        pixels = decoded.read(length)
        actual = hashlib.sha256(pixels).hexdigest()
        if len(pixels) != length or pixels != raw.read(length) or actual != digest:
            raise ValueError(f"RGB24 mismatch at frame {index}")
        verified.append(actual)
    if raw.read(1) or decoded.read(1):
        raise ValueError("Extra RGB24 bytes")
    return verified


def encode(folder: Path, out: Path, *, height: int = 360, probe_threads=None) -> dict:
    """Use identical settings for any arm. Only a successful run issues a receipt."""
    start, cpu = perf_counter(), process_time()
    if height not in _SIZES or ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ValueError("Expected height 360, 720 or 1080 and strict Pillow decoding")
    size = _SIZES[height]
    take._timeline(folder)
    identities = {name: _identity(folder / name) for name in take._NAMES}
    out.mkdir()
    with (
        tempfile.TemporaryDirectory(dir=out) as work,
        tempfile.TemporaryFile(dir=work) as raw,
        tempfile.TemporaryFile(dir=work) as decoded,
    ):
        movie = Path(work).resolve() / "movie.mp4"
        png, rgb, loading, hashing = _load(folder, size, raw, identities)
        encode_time = _encode(raw, movie, size)
        identity = _identity(movie)
        probe, probe_time = (
            _probe(movie, size) if probe_threads is None else _probe(movie, size, threads=probe_threads)
        )
        decode_time = _decode(movie, decoded)
        tick = perf_counter()
        verified = _verify(raw, decoded, size, rgb)
        movie_hash = _sha(movie, identity)
        for name, digest in zip(take._NAMES, png, strict=True):
            if _sha(folder / name, identities[name]) != digest:
                raise ValueError(f"PNG changed: {name}")
        take._timeline(folder)
        if any(_identity(folder / name) != identities[name] for name in take._NAMES):
            raise ValueError("PNG sequence changed")
        if _identity(movie) != identity:
            raise ValueError("Movie changed")
        verify_time = perf_counter() - tick
        movie.rename(out / "movie.mp4")

    receipt = {
        "width": size[0],
        "height": size[1],
        "frames": list(range(1, take._COUNT + 1)),
        "fps": _FPS,
        "encoder": {"codec": "libx264rgb", "crf": 0, "preset": "ultrafast", "input": "rgb24"},
        "probe": probe,
        "png_sha256": png,
        "rgb24_sha256": rgb,
        "decoded_rgb24_sha256": verified,
        "movie_sha256": movie_hash,
        "movie_bytes": (out / "movie.mp4").stat().st_size,
        "timings": {
            "scope": "PNG folder to verified MP4, excludes rendering and receipt output",
            "wall_s": perf_counter() - start,
            "driver_cpu_s": process_time() - cpu,
            "driver_lifetime_peak_rss_bytes": _driver_peak_rss(),
            "png_verify_decode_and_raw_write_s": loading,
            "png_and_rgb24_sha256_s": hashing,
            "encode": encode_time,
            "probe": probe_time,
            "decode": decode_time,
            "verification_s": verify_time,
            "measurement": (
                "Child wall, CPU and peak RSS per process. Encode reads staged RGB24. "
                "Probe decodes for PTS. Decode writes temporary RGB24. Verification includes "
                "byte comparison, decoded frame hashes, movie hash and PNG stability rehash. "
                "Total wall includes setup, probe validation and temporary file cleanup."
            ),
        },
    }
    with (out / "receipt.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=Path, metavar="PNG_FOLDER")
    parser.add_argument("out", type=Path, metavar="FRESH_OUTPUT")
    parser.add_argument("--height", type=int, choices=_SIZES, default=360)
    args = parser.parse_args(argv)
    try:
        encode(args.folder, args.out, height=args.height)
    except (ValueError, OSError) as exc:
        print(f"Movie verification failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
