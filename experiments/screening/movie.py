"""Inspect a fixed local screening copy without changing its bytes."""

import hashlib
import json
import re
import stat
import subprocess
from fractions import Fraction
from pathlib import Path

from . import headers

_INPUT = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov"]
_VERSION = r"(?:[0-9]+\.[0-9]+\.[0-9]+)?"
_FORMAT = {
    "major_brand": r"isom|iso[2-9]|mp4[12]",
    "minor_version": r"0|512",
    "compatible_brands": r"(?:isom|iso[2-9]|avc1|mp4[12])+",
    "encoder": "Lavf" + _VERSION,
}
_TRACK = {"language": "und", "vendor_id": r"(?:\[0\]){4}"}
_VIDEO = {
    **_TRACK,
    "handler_name": "VideoHandler",
    "encoder": "Lavc" + _VERSION + r"(?: libx264| h264_videotoolbox)?",
}
_AUDIO = {**_TRACK, "handler_name": "SoundHandler", "encoder": "Lavc" + _VERSION + r"(?: aac)?"}


def _check_tags(section, allowed):
    for name, value in section.get("tags", {}).items():
        if name not in allowed or not re.fullmatch(allowed[name], value):
            raise ValueError("Unexpected screening metadata.")


def _run(*command):
    try:
        result = subprocess.run(
            command, check=False, stdin=subprocess.DEVNULL, capture_output=True, timeout=300
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Movie verification timed out.") from None
    # Both tools can report damaged packets on stderr and still exit successfully.
    if result.returncode or result.stderr:
        raise ValueError("Could not verify the movie.")
    return result.stdout


def _video_frames(video, packets):
    width, height = video["width"], video["height"]
    if (
        video["codec_name"] != "h264"
        or video["codec_tag_string"] != "avc1"
        or video["pix_fmt"] != "yuv420p"
        or video.get("sample_aspect_ratio", "1:1") != "1:1"
        or video.get("side_data_list")
        or not 0 < width <= 3840
        or not 0 < height <= 2160
        or width % 2
        or height % 2
    ):
        raise ValueError("Expected square-pixel, untransformed H.264 yuv420p up to 3840×2160.")

    frames = len(packets)
    tick = Fraction(video["time_base"]) * 24
    if (
        not 2 <= frames <= 1440
        or video["start_pts"] != 0
        or video["avg_frame_rate"] != "24/1"
        or video["duration_ts"] * tick != frames
        or video["nb_frames"] != str(frames)
    ):
        raise ValueError("Expected 2 to 1440 frames at 24 fps starting at zero.")
    # B frames put packets in decode order. Compare exact presentation ticks.
    for i, packet in enumerate(sorted(packets, key=lambda p: p["pts"])):
        if packet["pts"] * tick != i or packet["duration"] * tick != 1:
            raise ValueError("Irregular video timestamps.")
    return frames


def _check_audio(audio, packets, samples):
    if (
        audio["codec_name"] != "aac"
        or audio["codec_tag_string"] != "mp4a"
        or audio["channels"] != 2
        or audio["channel_layout"] != "stereo"
        or audio["sample_rate"] != "48000"
        or audio["time_base"] != "1/48000"
        or audio["start_pts"] != 0
        or audio["duration_ts"] != samples
    ):
        raise ValueError("Expected matching stereo 48 kHz AAC starting at zero.")

    # Only a fully skipped priming packet may precede zero. FFprobe can
    # signal the same tail trim in duration, discard_padding or both.
    pts = -1024 if packets and packets[0]["pts"] < 0 else 0
    for packet in packets:
        side = packet.get("side_data_list", [])
        skip = sum(item.get("skip_samples", 0) for item in side)
        padding = sum(item.get("discard_padding", 0) for item in side)
        count = min(1024, samples - pts)
        trim = 1024 - count
        if (
            packet["pts"] != pts
            or packet["dts"] != pts
            or skip != max(0, -pts)
            or count <= 0
            or (packet["duration"], padding) not in ((count, 0), (1024, trim), (count, trim))
        ):
            raise ValueError("Irregular AAC timestamps or padding.")
        pts += count
    if pts != samples:
        raise ValueError("Incomplete AAC timeline.")


def _timeline(probe):
    container = probe["format"]
    streams = {s["codec_type"]: s for s in probe["streams"]}
    if len(probe["streams"]) != 2 or set(streams) != {"video", "audio"} or probe["chapters"]:
        raise ValueError("Expected one video track, one audio track and no chapters.")
    if "major_brand" not in container["tags"]:
        raise ValueError("Expected a branded MP4.")
    video, audio = streams["video"], streams["audio"]
    _check_tags(container, _FORMAT)
    _check_tags(video, _VIDEO)
    _check_tags(audio, _AUDIO)
    packets = probe["packets"]
    frames = _video_frames(video, [p for p in packets if p["codec_type"] == "video"])
    samples = frames * 2000
    _check_audio(audio, [p for p in packets if p["codec_type"] == "audio"], samples)
    return frames, video["width"], video["height"], samples


def _decode(source, frames, samples):
    # framecrc emits one row per decoded frame. Wrapping video avoids copying
    # full-resolution pixels through the pipe. We only use timing and counts.
    report = _run(
        "ffmpeg",
        *_INPUT,
        "-xerror",
        "-err_detect",
        "explode",
        "-i",
        source,
        "-map",
        "0:v",
        "-map",
        "0:a",
        "-fps_mode",
        "passthrough",
        "-c:v",
        "wrapped_avframe",
        "-c:a",
        "pcm_s16le",
        "-f",
        "framecrc",
        "-",
    )
    pictures = pcm = 0
    for line in report.splitlines():
        if line.startswith(b"#"):
            continue
        track, _, pts, duration = map(int, line.split(b",", 4)[:4])
        if track == 0 and pts == pictures:
            pictures += 1
        elif track == 1 and pts == pcm and 0 < duration <= 1024:
            pcm += duration
        else:
            raise ValueError("Discontinuous decoded movie.")

    # Older decoders return the entire last AAC block, including end padding.
    padded = (samples + 1023) // 1024 * 1024
    if pictures != frames or pcm not in (samples, padded):
        raise ValueError("Incomplete movie decode.")


def inspect(path: Path) -> dict:
    """Validate and hash a screening MP4. Samples count presentation time per channel."""
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular movie file.")
    source = path.absolute()
    info = _run(
        "ffprobe",
        *_INPUT,
        "-export_all",
        "1",
        "-export_xmp",
        "1",
        "-show_entries",
        "format:stream:chapter=id:packet=codec_type,pts,dts,duration:"
        "packet_side_data=skip_samples,discard_padding",
        "-of",
        "json",
        "-i",
        source,
    )
    try:
        probe = json.loads(info)
        frames, width, height, samples = _timeline(probe)
        headers.check(source, probe, frames)
    except (KeyError, TypeError, AttributeError, ZeroDivisionError):
        raise ValueError("Incomplete movie metadata.") from None

    _decode(source, frames, samples)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "frames": frames,
        "width": width,
        "height": height,
        "fps": 24,
        "sample_rate": 48000,
        "samples": samples,
        "sha256": digest,
    }
