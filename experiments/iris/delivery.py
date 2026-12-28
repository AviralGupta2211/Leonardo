"""Iris display-referred delivery. Replay uses the same local FFmpeg build and CPU encoders."""

import ctypes
import hashlib
import json
import math
import os
import statistics
import struct
import subprocess
import sys
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

# AgX has already been applied. Map full RGB code values to limited YUV exactly once.
_SCALE = "scale=in_range=full:out_range=tv:out_color_matrix=bt709"
# Some libswscale builds use 255 << 8 as nominal white on this conversion path.
# Probe the installed converter first. Never apply this factor unconditionally.
_NORMALIZE = (
    "format=gbrp16le,lutrgb="
    + ":".join(f"{channel}='round(val*256/257)'" for channel in "rgb")
    + ","
)
_TAGS = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
_REVIEWS = ("Iris.mp4", "Review.mp4", "After Rain.mp4")
_AAC = {
    "default": "-b:a 256k",
    # Opt in for uncorrelated effects. Disable both joint coding tools.
    # Keep packet replay tied to an explicit caller decision at verification.
    "independent": "-b:a 384k -aac_ms 0 -aac_is 0",
}


def _outputs(review, aac):
    _require(review in _REVIEWS, "Unexpected review filename")
    _require(isinstance(aac, str) and aac in _AAC, "Unknown AAC profile")
    return review, "Master.mov"


def _settings(name, aac="default"):
    if name == "Master.mov":
        return "yuv444p10le", "-c:v prores_ks -profile:v 4444 -alpha_bits 0 -c:a pcm_s16le"
    _outputs(name, aac)
    video = "-c:v libx264 -crf 8 -x264-params annexb=0 -c:a aac"
    return "yuv420p", video + " " + _AAC[aac]


_CLOCK = [
    "-movie_timescale",
    "48000",
    "-video_track_timescale",
    "48000",
    "-movflags",
    "+faststart",
    "-use_editlist",
    "1",
]
_HASH = ["-f", "streamhash", "-format_version", "1", "-"]


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _file(path):
    _require(path.is_file() and not path.is_symlink(), f"Missing or linked file: {path.name}")


def _inputs(frames, mix, count, size):
    w, h = size
    _require(count > 0 and w > 0 and h > 0 and not (w % 2 or h % 2), "Invalid length or 4:2:0 size")
    header = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">IIBB", w, h, 16, 2)
    names = {f"{i:04d}.png" for i in range(1, count + 1)}
    _require({p.name for p in frames.glob("*.png")} == names, "Unexpected PNG sequence")
    for name in sorted(names):
        path = frames / name
        _file(path)
        with path.open("rb") as f:
            _require(f.read(len(header)) == header, f"Expected {w}x{h} RGB16 PNG: {name}")
    _file(mix)
    with wave.open(str(mix), "rb") as wav:
        _require(
            wav.getparams()[:4] == (2, 2, 48000, count * 2000), "Expected exact stereo PCM16 mix"
        )
        pcm = wav.readframes(count * 2000)
        _require(len(pcm) == count * 8000, "Truncated mix")
        return pcm


def _run(*args):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    if result.returncode or result.stderr:
        raise ValueError(f"{args[0]} failed: {result.stderr[-1200:].decode(errors='replace')}")
    return result.stdout


def _ff(*args):
    return _run("ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror", "-filter_threads", "2", *args)


def _input(path, kind):
    return ["-protocol_whitelist", "file", "-f", kind, "-threads", "2", "-i", path.absolute()]


def _images(frames):
    pattern = Path(str(frames.absolute()).replace("%", "%%")) / "%04d.png"
    return ["-framerate", "24", "-start_number", "1", *_input(pattern, "image2")]


def _ramp_error(fmt, conversion):
    """Decode the neutral strip as native Y codes, before any lossy encoding."""
    import numpy as np

    ramp = np.arange(16) * 4369
    rgb = np.broadcast_to(np.repeat(ramp, 16)[None, :, None], (32, 256, 3)).astype(">u2")
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-filter_threads",
        "2",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb48be",
        "-video_size",
        "256x32",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-vf",
    ]
    args += [f"{conversion},format={fmt}", "-f", "rawvideo", "-"]
    result = subprocess.run(args, input=rgb.tobytes(), capture_output=True, check=True, timeout=20)
    _require(not result.stderr, "Failed RGB probe")
    scale = 1 if fmt == "yuv420p" else 4
    samples = np.frombuffer(result.stdout, "u1" if scale == 1 else "<u2", count=256 * 32)
    y = samples.reshape(32, 16, 16).mean((0, 2)) / scale
    return float(np.abs(y - (16 + 219 * ramp / 65535)).max())


@lru_cache(maxsize=2)
def _calibrate(fmt):
    _require(fmt in ("yuv420p", "yuv444p10le"), "Unknown output format")
    for conversion in (_SCALE, _NORMALIZE + _SCALE):
        error = _ramp_error(fmt, conversion)
        if error <= (0.51 if fmt == "yuv420p" else 0.18):
            return conversion, error
    raise ValueError("RGB ramp failed. Check FFmpeg range conversion before delivery")


def _encode(frames, mix, movie, *, replay=False, aac="default"):
    # AVCC framing and fixed thread counts make ordered packet hashes comparable before/after mux.
    fmt, options = _settings(movie.name, aac)
    inputs = [*_images(frames), *_input(mix, "wav"), "-map", "0:v", "-map", "1:a"]
    settings = ["-fps_mode", "passthrough", "-threads:v", "4", "-flags:v", "+global_header"]
    target = _HASH if replay else [*_CLOCK, movie.absolute()]
    return _ff(
        *inputs,
        "-vf",
        f"{_calibrate(fmt)[0]},format={fmt},{_TAGS}",
        *settings,
        *options.split(),
        *target,
    )


def _box(f, name, end):
    """Find a direct child, leaving the cursor at its payload. Skip unrelated boxes by size."""
    while f.tell() + 8 <= end:
        start = f.tell()
        length, tag = struct.unpack(">I4s", f.read(8))
        if length == 1:
            length = int.from_bytes(f.read(8), "big")
        stop = start + length
        _require(f.tell() <= stop <= end, "Invalid movie box")
        _require(tag != b"mdat", "Missing faststart")
        if tag == name:
            return stop
        f.seek(stop)
    raise ValueError(f"Missing movie box {name!r}")


def _movie_header(movie, samples):
    # A one-sample shift of AAC priming can leave ffprobe's decoded timestamps unchanged.
    # Our short FFmpeg movies use version-zero headers and one unit-rate edit per track.
    with movie.open("rb") as f:
        end = _box(f, b"moov", movie.stat().st_size)
        header = _box(f, b"mvhd", end)
        data = f.read(20)
        _require(
            data[:1] == b"\0" and data[12:] == struct.pack(">II", 48000, samples),
            "Wrong movie timescale or duration",
        )
        f.seek(header)
        for kind in ("video", "audio"):
            track = _box(f, b"trak", end)
            edits = _box(f, b"edts", track)
            entry = _box(f, b"elst", edits)
            _require(entry - f.tell() == 20, "Expected one edit per track")
            version, number, duration, skip, rate = struct.unpack(">5I", f.read(20))
            _require((version, number, duration, rate) == (0, 1, samples, 65536), "Wrong edit span")
            if kind == "audio":
                _require(skip == (0 if movie.name == "Master.mov" else 1024), "Wrong audio priming")
            else:
                _require(skip % 2000 == 0, "Fractional video edit")
            f.seek(track)


def _probe(movie, count, size):
    samples = count * 2000
    _movie_header(movie, samples)
    fields = (
        "stream=codec_name,profile,pix_fmt,color_range,color_space,color_primaries,color_transfer,"
        "start_pts,duration_ts,time_base,sample_rate,channels,nb_frames,avg_frame_rate:"
        "frame=media_type,width,height,pts,duration,nb_samples"
    )
    command = ["ffprobe", "-v", "error", "-of", "json", "-show_entries", fields]
    info = json.loads(_run(*command, *_input(movie, "mov")))
    video, audio = info["streams"]
    for stream in (video, audio):
        clock = (stream["time_base"], stream["start_pts"], stream["duration_ts"])
        _require(clock == ("1/48000", 0, samples), "Wrong track start or presentation length")
    master = movie.name == "Master.mov"
    codecs = ("prores", "pcm_s16le") if master else ("h264", "aac")
    _require((video["codec_name"], audio["codec_name"]) == codecs, "Wrong codecs")
    # ProRes 4444 from a 10-bit encoder input commonly decodes to 12-bit without alpha.
    formats = ("yuv444p10le", "yuv444p12le") if master else ("yuv420p",)
    _require(
        video["pix_fmt"] in formats and (not master or video["profile"] == "4444"), "Wrong profile"
    )
    colour = ("color_space", "color_transfer", "color_primaries")
    _require(
        video.get("color_range") == "tv" and all(video.get(k) == "bt709" for k in colour),
        "Expected limited BT.709",
    )
    _require((audio["sample_rate"], audio["channels"]) == ("48000", 2), "Wrong sound format")
    _require(
        video["avg_frame_rate"] == "24/1" and int(video["nb_frames"]) == count, "Wrong video length"
    )
    picture = sound = 0
    for row in info["frames"]:
        if row["media_type"] == "video":
            picture += 1
            _require(
                (row["width"], row["height"]) == tuple(size)
                and row["duration"] == 2000
                and row["pts"] == (picture - 1) * 2000,
                f"Wrong size or PTS at frame {picture}",
            )
        else:
            _require(row["pts"] == sound and row["nb_samples"] > 0, f"Audio gap at sample {sound}")
            sound += row["nb_samples"]
    # Some decoders return the last AAC block padded beyond the edit list.
    _require(
        picture == count and samples <= sound <= samples + (0 if master else 1023),
        "Wrong decoded picture or sound length",
    )
    return video, audio, sound


def _quality(frames, movie, count):
    fmt, _ = _settings(movie.name)
    graph = (
        f"[1:v]{_calibrate(fmt)[0]},format={fmt},{_TAGS}[ref];[0:v]format={fmt}[out];"
        "[out][ref]psnr=stats_file=-:shortest=1"
    )
    inputs = [*_input(movie, "mov"), *_images(frames), "-filter_complex_threads", "2"]
    stats = _ff(*inputs, "-filter_complex", graph, "-an", "-f", "null", "-")
    rows = [dict(pair.split(":") for pair in line.split()) for line in stats.decode().splitlines()]
    _require([int(r["n"]) for r in rows] == list(range(1, count + 1)), "Incomplete PSNR comparison")
    scores = [float(r["psnr_y"]) for r in rows]
    for i, row in enumerate(rows, 1):
        _require(scores[i - 1] >= 32 and float(row["psnr_avg"]) >= 30, f"Low fidelity at frame {i}")

    def db(score):
        return score if math.isfinite(score) else "identical"

    return {
        "min_y_db": db(min(scores)),
        "median_y_db": db(statistics.median(scores)),
        "worst_frame": scores.index(min(scores)) + 1,
    }


def _sound(movie, pcm, decoded):
    data = _ff(*_input(movie, "mov"), "-map", "0:a", "-f", "s16le", "-")
    _require(len(data) == decoded * 4, "Inconsistent decoded sound length")
    data = data[: len(pcm)]
    if movie.name == "Master.mov":
        _require(data == pcm, "Master PCM differs from mix")
        return {"pcm_exact": True}

    import numpy as np

    # Only isolate attacks preceded by a quiet 10 ms. A continuous bed may have none.
    source, coded = (
        np.abs(np.frombuffer(x, "<i2").astype(np.int32)).reshape(-1, 2).max(1) for x in (pcm, data)
    )
    threshold = max(256, int(source.max()) // 4)
    peaks = np.flatnonzero(source >= threshold)
    offsets = {}
    for index in peaks[np.diff(peaks, prepend=-2401) > 2400]:
        at = int(index)
        if at < 480 or source[at - 480 : at - 96].max() >= threshold // 3:
            continue
        heard = np.flatnonzero(coded[at - 480 : at + 480] >= threshold // 2)
        _require(heard.size and abs(heard[0] - 480) <= 240, f"Missing or shifted AAC onset at {at}")
        offsets[str(at)] = int(heard[0]) - 480
    return {"onset_offsets_samples": offsets, "padding_samples": decoded - len(pcm) // 4}


def verify(
    frames: Path,
    mix: Path,
    destination: Path,
    *,
    count=360,
    size=(1920, 1080),
    review="Iris.mp4",
    aac="default",
) -> dict:
    """Read the sources and both exports anew, ignoring any delivery.json."""
    outputs = _outputs(review, aac)
    pcm = _inputs(frames, mix, count, size)
    _require(destination.is_dir() and not destination.is_symlink(), "Missing or linked delivery")
    present = {p.name for p in destination.iterdir() if p.suffix.lower() in (".mp4", ".mov")}
    _require(present == set(outputs), "Unexpected movie set")
    files = {}
    for name in outputs:
        movie = destination / name
        _file(movie)
        video, audio, decoded = _probe(movie, count, size)
        sound = _sound(movie, pcm, decoded)
        quality = _quality(frames, movie, count)
        conversion, ramp = _calibrate(_settings(name, aac)[0])
        color = {"neutral_max": ramp, "scaled_white": conversion != _SCALE}
        if size in ((1920, 1080), (320, 180)):
            from . import tile_color

            color["tiles"] = tile_color.compare(frames, movie, count)
            _require(color["tiles"]["passed"], f"{name} BT.709 levels outside tolerance")
        # A nearest-neighbour test cannot distinguish soft movement from a legitimate hold.
        # Hash a fresh encode in playback-source order, without producing a second movie.
        expected = _encode(frames, mix, movie, replay=True, aac=aac)
        actual = _ff(*_input(movie, "mov"), "-map", "0", "-c", "copy", *_HASH)
        _require(
            expected == actual and len(actual.splitlines()) == 2, f"{name} stream replay mismatch"
        )
        with movie.open("rb") as f:
            files[name] = {
                "sha256": hashlib.file_digest(f, "sha256").hexdigest(),
                "video": video["codec_name"],
                "profile": video["profile"],
                "pixel_format": video["pix_fmt"],
                "decoded_samples": decoded,
                "audio": audio["codec_name"],
                "psnr": quality,
                "conversion": color,
                "stream_replay": True,
                **sound,
            }
    return {
        "frames": count,
        "size": list(size),
        "fps": 24,
        "sample_rate": 48000,
        "samples_per_channel": count * 2000,
        "movie_timescale": 48000,
        "pts_step": 2000,
        "color": "limited BT.709",
        "pcm_sha256": hashlib.sha256(pcm).hexdigest(),
        "files": files,
        **({"aac_profile": aac} if aac != "default" else {}),
    }


def _publish(folder, destination):
    # A check followed by ordinary POSIX rename can replace a racing empty directory.
    if os.name == "nt":
        return folder.rename(destination)
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(folder), os.fsencode(destination)
    if sys.platform == "darwin":
        result = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    else:
        result = libc.renameat2(-100, src, -100, dst, 1)  # Linux AT_FDCWD, RENAME_NOREPLACE
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), destination)


def deliver(
    frames: Path,
    mix: Path,
    destination: Path,
    *,
    count=360,
    size=(1920, 1080),
    review="Iris.mp4",
    aac="default",
) -> dict:
    """Publish one checked directory beside the staging area. Never replace a previous take."""
    outputs = _outputs(review, aac)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    _require(
        not any(p.is_symlink() for p in destination.absolute().parents), "Linked output parent"
    )
    _require(
        not destination.resolve().is_relative_to(frames.resolve()), "Output inside source frames"
    )
    _inputs(frames, mix, count, size)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".iris-") as staging:
        folder = Path(staging) / "delivery"
        folder.mkdir()
        for name in outputs:
            _encode(frames, mix, folder / name, aac=aac)
        report = verify(frames, mix, folder, count=count, size=size, review=review, aac=aac)
        (folder / "delivery.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        _publish(folder, destination)
    return report
