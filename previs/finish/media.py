"""Shared code for the finishing tools: reading and writing video, picture sheets, model weights.

ffmpeg and ffprobe do the decoding and encoding. Frames are NumPy arrays, `uint8`, RGB, top row
first. Times are seconds from the first frame, never frame numbers of another file.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Self

import numpy as np

EXIT_OK = 0  # everything measured is as it should be
EXIT_FAULT = 1  # the tool found a fault in the film
EXIT_ERROR = 2  # the tool could not do its job: a bad argument, a missing file or program

FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
# What every file we write says about its colour. Without the tags players guess, and guess apart.
BT709 = ["-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart"]


class ToolError(Exception):
    """A problem with the input or the machine, as opposed to a fault in the film."""


def run(command: list[str], *, data: bytes | None = None) -> subprocess.CompletedProcess:
    """Run a program to the end. A bad exit becomes a ToolError with the end of its message."""
    if shutil.which(command[0]) is None:
        raise ToolError(f"{command[0]} is not installed or not on PATH")
    done = subprocess.run(command, input=data, capture_output=True, check=False)
    if done.returncode:
        tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-4:]
        raise ToolError(f"{command[0]} failed: " + " | ".join(tail))
    return done


def frame_rate(fps: float | Fraction) -> Fraction:
    """Recover a timeline's rational rate from its JSON number, keeping literal 29.97 distinct."""
    if isinstance(fps, Fraction):
        return fps
    return Fraction(fps).limit_denominator(1_000_000)


def rescale_frames(frames: int, source: float | Fraction, target: float | Fraction) -> int:
    """Convert a nonnegative frame boundary as FFmpeg's fps filter does, rounding ties up."""
    return int(frames * frame_rate(target) / frame_rate(source) + Fraction(1, 2))


@dataclass(frozen=True)
class Clip:
    """What ffprobe says about a video file."""

    path: Path
    width: int
    height: int
    fps: float
    frames: int
    seconds: float
    has_audio: bool
    audio_rate: int
    codec: str
    colour: dict
    stream_rate: Fraction | None = None

    @property
    def rate(self) -> Fraction:
        """Keep ffprobe's exact ratio when available, including unusual source rates."""
        return self.stream_rate if self.stream_rate is not None else frame_rate(self.fps)

    def frames_at(self, fps: float) -> int:
        """The exclusive end of the whole take at the edit rate."""
        return rescale_frames(self.frames, self.rate, fps)

    def edit_range(self, first: int, last: int, fps: float) -> tuple[int, int]:
        """Limit the end to the file, then convert both boundaries independently."""
        return (rescale_frames(first, self.rate, fps),
                rescale_frames(min(last, self.frames), self.rate, fps))


def _regular_pts(path: Path, frames: int, ticks_per_frame: Fraction) -> bool:
    """Check an ambiguous stream in presentation order, independent of its decode delay."""
    if ticks_per_frame.denominator != 1:
        return False
    text = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                "packet=pts", "-of", "json", str(path)]).stdout
    pts = [p.get("pts") for p in json.loads(text).get("packets", [])]
    if len(pts) != frames or None in pts:
        return False
    pts.sort()
    return all(t - pts[0] == i * ticks_per_frame.numerator for i, t in enumerate(pts))


def probe(path: str | Path) -> Clip:
    """Read a video's size, rate and length. Frames are counted from packets, not from the header."""
    path = Path(path)
    if not path.is_file():
        raise ToolError(f"no such file: {path}")
    text = run(["ffprobe", "-v", "error", "-count_packets", "-show_streams", "-show_format",
                "-of", "json", str(path)]).stdout
    info = json.loads(text)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise ToolError(f"{path} has no picture")
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    average = video.get("avg_frame_rate")
    rate = Fraction(average) if average and average != "0/0" else Fraction(0)
    rate = rate or Fraction(video["r_frame_rate"])
    frames = int(video.get("nb_read_packets") or video.get("nb_frames") or 0)
    # Older joins can have a one-frame shot with less decode delay than its neighbours.
    # At the end this distorts the average. At the start even the duration can be short.
    # Only scan packet times for that narrow case, never guess a rate for uneven frames.
    ticks = video.get("duration_ts")
    nominal = video.get("r_frame_rate")
    if frames and ticks and video.get("time_base") and nominal and nominal != "0/0":
        declared = Fraction(nominal)
        if declared and declared != rate:
            period = 1 / (declared * Fraction(video["time_base"]))
            missing = frames - ticks / period
            if missing == 0 or (0 < missing <= video.get("has_b_frames", 0)
                                and _regular_pts(path, frames, period)):
                rate = declared
    seconds = float(frames / rate) if rate else float(info["format"].get("duration", 0))
    turned = any(abs(int(d.get("rotation", 0))) % 180 == 90 for d in video.get("side_data_list", []))
    size = (video["height"], video["width"]) if turned else (video["width"], video["height"])
    keys = ("color_range", "color_space", "color_primaries", "color_transfer")
    return Clip(path, size[0], size[1], float(rate), frames, seconds, audio is not None,
                int(audio["sample_rate"]) if audio else 0, video["codec_name"],
                {k: video.get(k, "unknown") for k in keys}, stream_rate=rate)


def read_frames(path: str | Path, *, width: int | None = None, height: int | None = None,
                start: float = 0.0, seconds: float | None = None,
                fps: float | Fraction | None = None,
                grey: bool = False) -> Iterator[np.ndarray]:
    """Yield decoded frames in order. Give a width or a height to shrink, an fps to resample."""
    clip = probe(path)
    if width and not height:
        height = max(2, round(width * clip.height / clip.width))
    elif height and not width:
        width = max(2, round(height * clip.width / clip.height))
    width, height = width or clip.width, height or clip.height
    filters = []
    if fps:
        filters.append(f"fps={clip.rate if fps == clip.fps else frame_rate(fps)}")
    if (width, height) != (clip.width, clip.height):
        filters.append(f"scale={width}:{height}:flags=area")
    command = FFMPEG[:-1] + (["-ss", f"{start:.6f}"] if start else []) + ["-i", str(path)]
    if seconds is not None:
        command += ["-t", f"{seconds:.6f}"]
    if filters:
        command += ["-vf", ",".join(filters)]
    # A seek between two source timestamps can make CFR synthesis repeat
    # the first returned picture. Keep each actual frame once when seeking.
    if start and not fps:
        command += ["-fps_mode", "passthrough"]
    # probe() sizes the buffer for v:0. Automatic selection can pick a larger default track.
    command += ["-map", "0:v:0", "-an", "-f", "rawvideo",
                "-pix_fmt", "gray" if grey else "rgb24", "-"]
    if shutil.which("ffmpeg") is None:
        raise ToolError("ffmpeg is not installed or not on PATH")
    shape = (height, width) if grey else (height, width, 3)
    size = int(np.prod(shape))
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          bufsize=size * 2) as proc:
        try:
            while True:
                raw = proc.stdout.read(size)
                if len(raw) < size:
                    break
                yield np.frombuffer(raw, np.uint8).reshape(shape)
        finally:
            proc.stdout.close()
            proc.kill()


def frame_at(path: str | Path, second: float, *, width: int | None = None) -> np.ndarray:
    """One frame, the one on screen at `second`."""
    clip = probe(path)
    index = min(max(int(second * clip.fps + 1e-6), 0), max(clip.frames - 1, 0))
    for frame in read_frames(path, width=width, start=max(0.0, (index - 0.25) / clip.fps),
                             seconds=2 / clip.fps):
        return frame.copy()
    raise ToolError(f"{path} has no frame at {second:.2f} s")


class Writer:
    """Send RGB frames to an H.264 file tagged as BT.709.

        with Writer("out.mp4", 1280, 720, 24) as out:
            out.write(frame)
    """

    def __init__(self, path: str | Path, width: int, height: int, fps: float, *, crf: int = 14,
                 audio: str | Path | None = None, extra: list[str] | None = None) -> None:
        self.path, self.shape = Path(path), (height, width, 3)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rate = frame_rate(fps)
        options = list(extra or ())
        # A fixed MP4 clock (e.g. polish's 24000) cannot express every edit rate.
        # Keep a requested clock only if each frame occupies a whole number of ticks.
        if "-video_track_timescale" in options:
            i = options.index("-video_track_timescale") + 1
            if int(options[i]) % rate.numerator:
                options[i] = str(rate.numerator)
        command = [*FFMPEG, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
                   "-r", str(rate), "-i", "-"]
        if audio:
            command += ["-i", str(audio), "-map", "0:v", "-map", "1:a?", "-c:a", "aac",
                        "-b:a", "256k", "-shortest"]
        command += ["-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264",
                    "-crf", str(crf), "-preset", "medium", *BT709, *options, str(self.path)]
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def write(self, frame: np.ndarray) -> None:
        if frame.shape != self.shape or frame.dtype != np.uint8:
            raise ToolError(f"expected {self.shape} uint8, got {frame.shape} {frame.dtype}")
        try:
            self.process.stdin.write(np.ascontiguousarray(frame).tobytes())
        except BrokenPipeError:
            self.close()

    def close(self) -> None:
        if self.process.stdin.closed:
            return
        self.process.stdin.close()
        message = self.process.stderr.read().decode("utf-8", "replace").strip()
        self.process.stderr.close()
        if self.process.wait():
            raise ToolError(f"ffmpeg could not write {self.path}: {message[-400:]}")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, kind, value, trace) -> None:
        self.close()


def audio_samples(path: str | Path, *, rate: int = 48000) -> np.ndarray:
    """The soundtrack as mono float32 in -1 to 1. Empty when the file has no sound."""
    if not probe(path).has_audio:
        return np.zeros(0, np.float32)
    raw = run([*FFMPEG[:-1], "-i", str(path), "-map", "0:a:0", "-af",
               "aresample=async=1:first_pts=0", "-ac", "1", "-ar", str(rate),
               "-f", "f32le", "-"]).stdout
    return np.frombuffer(raw, np.float32)


# ------------------------------------------------------------------------------------------------
# A draft folder, as described in FORMATS.md
# ------------------------------------------------------------------------------------------------
@dataclass
class Draft:
    """A rendered draft: its timeline, measurements, facts and passes. Pictures load when asked."""

    folder: Path
    timeline: dict
    spec: dict

    @classmethod
    def open(cls, folder: str | Path) -> Draft:
        folder = Path(folder)
        try:
            timeline = json.loads((folder / "timeline.json").read_text("utf-8"))
        except FileNotFoundError:
            raise ToolError(f"{folder} is not a draft folder: it has no timeline.json") from None
        path, drawn = folder / "spec.json", folder / "shots/drawn.json"
        spec = json.loads(path.read_text("utf-8")) if path.exists() else {}
        if drawn.exists():
            codes = json.loads(drawn.read_text("utf-8"))
            old = [str(shot["index"]) for shot in spec.get("shots", [])
                   if codes.get(str(shot["index"])) != shot.get("code")]
            if old:
                raise ToolError(f"shot {', '.join(old)} of the draft {folder} is not drawn yet, or "
                                "changed since it was drawn: run render with --shots "
                                f"{','.join(old)} first")
        return cls(folder, timeline, spec)

    @property
    def shots(self) -> list[dict]:
        return self.timeline["shots"]

    @property
    def fps(self) -> float:
        return self.timeline["fps"]

    @property
    def video(self) -> Path:
        return self.folder / "clean.mp4"

    def metrics(self, index: int) -> list[dict]:
        """The per-frame measurements of one shot, counted from 1."""
        path = self.folder / f"metrics-shot-{index:02d}.jsonl"
        return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]

    def passes(self) -> tuple[np.ndarray, np.ndarray, dict]:
        """Object numbers, depth in metres (inf where there is nothing) and {number: name}."""
        info = json.loads((self.folder / "passes/passes.json").read_text("utf-8"))
        shape = (info["frames"], info["height"], info["width"])
        with gzip.open(self.folder / "passes" / info["id"]["file"]) as file:
            ids = np.frombuffer(file.read(), np.uint8).reshape(shape)
        with gzip.open(self.folder / "passes" / info["depth"]["file"]) as file:
            raw = np.frombuffer(file.read(), "<u2").reshape(shape)
        depth = np.where(raw == info["depth"]["none"], np.inf, raw * info["depth"]["unit_m"])
        return ids, depth.astype(np.float32), {int(k): v for k, v in info["id"]["names"].items()}


# ------------------------------------------------------------------------------------------------
# Model weights
# ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Weights:
    """A model file fetched once, checked by hash and kept in the cache."""

    name: str
    url: str
    sha256: str
    licence: str

    @property
    def file(self) -> Path:
        root = os.environ.get("PREVIS_CACHE") or Path.home() / ".cache" / "previs"
        return Path(root) / self.name

    def path(self) -> Path:
        """Where the model is, after fetching it if need be."""
        target = self.file
        if target.exists() and file_hash(target) == self.sha256:
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")
        request = urllib.request.Request(self.url, headers={"User-Agent": "previs"})
        try:
            with urllib.request.urlopen(request, timeout=120) as reply, part.open("wb") as file:
                shutil.copyfileobj(reply, file)
        except OSError as error:
            raise ToolError(f"could not fetch {self.name} from {self.url}: {error}") from error
        found = file_hash(part)
        if found != self.sha256:
            part.unlink()
            raise ToolError(f"{self.name} has the wrong hash: {found}")
        part.rename(target)
        return target


def file_hash(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# MIT, OpenCV Zoo. Finds faces from about 10 to 300 pixels, with five landmarks.
YUNET = Weights(
    "face_detection_yunet_2023mar.onnx",
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", "MIT")


# ------------------------------------------------------------------------------------------------
# Single frames without jumping into the file
# ------------------------------------------------------------------------------------------------
def pick_frames(path: str | Path, numbers: list[int], *, width: int | None = None,
                height: int | None = None) -> Iterator[tuple[int, np.ndarray]]:
    """Yield (number, frame) for the wanted frames, in order, from one pass over the whole file.

    `frame_at` jumps to a time, which is quick for one frame, but some files show rubbish when they
    are entered in the middle. Frame n here is the one at n / fps seconds, also when the file has
    uneven frames.
    """
    clip, wanted = probe(path), sorted({int(n) for n in numbers if n >= 0})
    if not wanted:
        return
    if shutil.which("ffmpeg") is None:
        raise ToolError("ffmpeg is not installed or not on PATH")
    if width and not height:
        height = max(2, round(width * clip.height / clip.width))
    elif height and not width:
        width = max(2, round(height * clip.width / clip.height))
    width, height = width or clip.width, height or clip.height
    chosen = "+".join(f"eq(n,{n})" for n in wanted)
    filters = f"fps={clip.rate},select='{chosen}',scale={width}:{height}:flags=area"
    command = [*FFMPEG[:-1], "-i", str(path), "-map", "0:v:0", "-vf", filters,
               "-fps_mode", "passthrough", "-frames:v", str(len(wanted)), "-an",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    size = width * height * 3
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          bufsize=size) as proc:
        try:
            for number in wanted:
                raw = proc.stdout.read(size)
                if len(raw) < size:
                    return
                yield number, np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        finally:
            proc.stdout.close()
            proc.kill()
