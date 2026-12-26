"""Shared code for the film review tools.

Every tool in this folder turns a rendered film into something an agent can read: numbers as JSON
and pictures as PNG. ffmpeg and ffprobe do all the decoding. Pillow is imported only when a picture
is drawn or pixels are compared, so `--help` and the ffprobe checks need the standard library alone.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

EXIT_OK = 0  # everything that was measured is as it should be
EXIT_FAIL = 1  # the film has a fault the tool looks for
EXIT_ERROR = 2  # the tool could not do its job: bad arguments, missing file or program

FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error"]
MODES = ("final", "preview", "guide")


class ToolError(Exception):
    """A problem with the inputs or the machine, as opposed to a fault in the film."""


# ---------------------------------------------------------------------------------------------
# Programs
# ---------------------------------------------------------------------------------------------
def need(*programs: str) -> None:
    for program in programs:
        if shutil.which(program) is None:
            raise ToolError(f"{program} is not installed or not on PATH")


def run(cmd: list[str], *, ok_codes: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    """Run a program to the end and return its output as bytes. A bad exit is a ToolError."""
    need(cmd[0])
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    if proc.returncode not in ok_codes:
        tail = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-4:]
        raise ToolError(f"{cmd[0]} failed with code {proc.returncode}: " + " | ".join(tail))
    return proc


@functools.lru_cache(maxsize=1)
def ffmpeg_version() -> tuple[int, int]:
    text = run(["ffmpeg", "-version"]).stdout.decode("utf-8", "replace")
    found = re.match(r"ffmpeg version n?(\d+)\.(\d+)", text)
    return (int(found[1]), int(found[2])) if found else (99, 0)


def passthrough_args() -> list[str]:
    """Options that stop ffmpeg duplicating or dropping frames to fake a constant rate."""
    return ["-fps_mode", "passthrough"] if ffmpeg_version() >= (5, 1) else ["-vsync", "0"]


_PROBED: dict[tuple, dict] = {}


def ffprobe_json(path: Path | str, *extra: str) -> dict:
    """ffprobe's description of a file. Asked once per file state; do not change the result."""
    path = Path(path)
    if not path.is_file():
        raise ToolError(f"no such file: {path}")
    stat = path.stat()
    key = (str(path.resolve()), extra, stat.st_mtime_ns, stat.st_size)
    if key not in _PROBED:
        if len(_PROBED) > 256:
            _PROBED.clear()
        cmd = ["ffprobe", "-v", "error", *extra, "-show_format", "-show_streams", "-of", "json"]
        _PROBED[key] = json.loads(run([*cmd, str(path)]).stdout)
    return _PROBED[key]


def ratio(text: str | None) -> float | None:
    """'24000/1001' -> 23.976...; None when ffprobe gives 0/0 or nothing."""
    try:
        value = Fraction(text or "")
    except (ValueError, ZeroDivisionError):
        return None
    return float(value) if value else None


def number(value, kind=float):
    try:
        return kind(value)
    except (TypeError, ValueError):
        return None


@dataclass
class VideoInfo:
    path: Path
    width: int
    height: int
    fps: float
    frames: int | None  # as the container states it; count_frames() decodes to be sure
    duration: float | None
    has_audio: bool


def video_info(path: Path | str) -> VideoInfo:
    data = ffprobe_json(path)
    video = next((s for s in data["streams"] if s.get("codec_type") == "video"), None)
    if video is None:
        raise ToolError(f"{path} has no video stream")
    fps = ratio(video.get("avg_frame_rate")) or ratio(video.get("r_frame_rate")) or 24.0
    duration = number(video.get("duration")) or number(data.get("format", {}).get("duration"))
    return VideoInfo(
        path=Path(path),
        width=int(video["width"]),
        height=int(video["height"]),
        fps=fps,
        frames=number(video.get("nb_frames"), int),
        duration=duration,
        has_audio=any(s.get("codec_type") == "audio" for s in data["streams"]),
    )


# ---------------------------------------------------------------------------------------------
# The timeline a film run writes (films/kit/film.h, Film::write_timeline)
# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Shot:
    index: int  # from 1, as in the shot list
    name: str
    start: int  # film frame of the shot's first frame
    frames: int
    note: str = ""

    @property
    def end(self) -> int:
        """The shot's last frame, inclusive."""
        return self.start + self.frames - 1


@dataclass
class Timeline:
    path: Path | None
    name: str
    fps: float
    width: int
    height: int
    frames: int
    shots: list[Shot]
    cuts: list[int]  # film frames on which a new shot begins
    problems: list[str] = field(default_factory=list)  # where the file disagrees with itself
    mode: str = ""  # absent or blank in older and standalone timelines
    delivery: dict | None = None

    def shot_at(self, frame: int) -> Shot | None:
        for shot in self.shots:
            if shot.start <= frame <= shot.end:
                return shot
        return None

    def seconds(self, frame: float) -> float:
        return float(frame / snap_fps(self.fps))


def snap_fps(fps: float) -> Fraction:
    """The exact rate the kit's encoder uses for a nominal one (23.976 is 24000/1001)."""
    for nominal, exact in ((23.976, (24000, 1001)), (29.97, (30000, 1001)), (59.94, (60000, 1001))):
        if abs(fps - nominal) < 0.01:
            return Fraction(*exact)
    return Fraction(fps).limit_denominator(1000)


def load_timeline(path: Path | str) -> Timeline:
    path = Path(path)
    try:
        data = json.loads(path.read_text())
    except OSError as exc:
        raise ToolError(f"cannot read the timeline {path}: {exc.strerror}") from exc
    except json.JSONDecodeError as exc:
        raise ToolError(f"{path} is not valid JSON: {exc}") from exc
    try:
        shots = []
        for i, item in enumerate(data["shots"]):
            start = int(item["start"])
            count = int(item["frames"]) if "frames" in item else int(item["end"]) - start + 1
            index = int(item.get("index", i + 1))
            name = str(item.get("name", f"shot {index}"))
            shots.append(Shot(index, name, start, count, str(item.get("note", ""))))
        timeline = Timeline(
            path=path,
            name=str(data.get("name", path.parent.name)),
            fps=float(data["fps"]),
            width=int(data.get("width", 0)),
            height=int(data.get("height", 0)),
            frames=int(data.get("frames", sum(s.frames for s in shots))),
            shots=shots,
            cuts=[int(c) for c in data.get("cuts", [s.start for s in shots[1:]])],
            mode=data.get("mode", ""),
            delivery=data.get("delivery"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError(f"{path} is not a film timeline: bad or missing {exc}") from exc
    if not shots:
        raise ToolError(f"{path} lists no shots")
    if timeline.mode not in ("", *MODES):
        raise ToolError(f"{path} has an unknown render mode {timeline.mode!r}")
    if "delivery" in data and (
        not isinstance(timeline.delivery, dict)
        or not isinstance(timeline.delivery.get("complete"), bool)
    ):
        raise ToolError(f"{path} has an invalid delivery record")
    expected = 0
    for shot in shots:
        if shot.start != expected:
            timeline.problems.append(
                f"shot {shot.index} starts on frame {shot.start} but the shots before it end on "
                f"{expected - 1}"
            )
        expected = shot.start + shot.frames
    if expected != timeline.frames:
        timeline.problems.append(
            f"the shots add up to {expected} frames but the timeline says {timeline.frames}"
        )
    if timeline.cuts != [s.start for s in shots[1:]]:
        timeline.problems.append("the cuts list does not match the frames the shots start on")
    return timeline


def find_timeline(video: Path | str, given: Path | str | None = None) -> Timeline | None:
    """The timeline named on the command line, or timeline.json next to the video, or none."""
    if given:
        return load_timeline(given)
    beside = Path(video).parent / "timeline.json"
    return load_timeline(beside) if beside.is_file() else None


def safe_name(name: str) -> str:
    """The file-name form of a film or shot name, as film.h makes it."""
    # Film::safe replaces each non-ASCII byte of the UTF-8 string separately.
    return re.sub(rb"[^a-zA-Z0-9_-]", b"-", name.encode()).decode("ascii") or "x"


@dataclass
class Output:
    """What one film run left in its output folder."""

    folder: Path
    mode: str
    timeline: Timeline
    film: Path | None
    shots: dict[int, Path]  # whole-shot files by shot number
    metrics: dict[int, Path]  # metrics-shot-NN.jsonl by shot number
    wav: Path | None


def find_output(folder: Path | str, mode: str | None = None) -> Output:
    """Discover a render. Use open_output when consuming files during publication."""
    with open_output(folder, mode) as output:
        return output


@contextmanager
def open_output(folder: Path | str, mode: str | None = None) -> Iterator[Output]:
    """Keep the verified render stable until the caller has finished reading it."""
    with locked_folder(folder, mode) as directory:
        yield _read_output(directory, mode)


@contextmanager
def locked_folder(folder: Path | str, mode: str | None = None) -> Iterator[Path]:
    """Resolve the mode directory and share the film driver's publication lock."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ToolError(f"{folder} is not a folder")
    if mode is not None:
        if mode not in MODES:
            raise ToolError(f"unknown render mode {mode!r}")
        if (folder / mode / "timeline.json").is_file():
            folder = folder / mode
        elif folder.absolute().name != mode or not (folder / "timeline.json").is_file():
            raise ToolError(f"no timeline.json for --mode {mode} in {folder}")
    elif not (folder / "timeline.json").is_file():
        found = [m for m in MODES if (folder / m / "timeline.json").is_file()]
        if len(found) != 1:
            what = f"holds {', '.join(found)}; pick one with --mode" if found else "has none"
            raise ToolError(f"expected timeline.json in {folder}, which {what}")
        folder = folder / found[0]
    with ExitStack() as resources:
        if sys.platform == "darwin" or sys.platform.startswith("linux"):
            import fcntl

            try:
                fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
                resources.callback(os.close, fd)
                fcntl.flock(fd, fcntl.LOCK_SH)
            except OSError as exc:
                raise ToolError(f"cannot lock render in {folder}: {exc.strerror}") from exc
        yield folder


def _verify_file(path: Path, expected: str) -> None:
    """Match film_detail::fingerprint without loading a movie into memory."""
    size = crc = 0
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                crc = zlib.crc32(chunk, crc)
    except OSError as exc:
        raise ToolError(f"cannot verify delivery file {path}: {exc.strerror}") from exc
    if not size or expected != f"{size}-{crc:08x}":
        raise ToolError(f"{path.name} has changed since the film was joined")


def _read_output(folder: Path, mode: str | None) -> Output:
    timeline = load_timeline(folder / "timeline.json")
    name = folder.absolute().name
    render_mode = name if name in MODES else timeline.mode
    if timeline.mode and timeline.mode != render_mode:
        raise ToolError(f"timeline mode {timeline.mode!r} conflicts with --mode {render_mode}")
    shots, metrics = {}, {}
    for path in sorted(folder.glob("shot-*.mp4")):
        found = re.fullmatch(r"shot-(\d+)-(.+)\.mp4", path.name)
        partial = re.fullmatch(r"shot-\d+-f\d{5}-\d{5}\.mp4", path.name)
        if found and not partial and not path.name.endswith(".part.mp4"):
            shots[int(found[1])] = path
    for path in sorted(folder.glob("metrics-shot-*.jsonl")):
        found = re.fullmatch(r"metrics-shot-(\d+)\.jsonl", path.name)
        if found:
            metrics[int(found[1])] = path
    film = folder / f"{safe_name(timeline.name)}-{render_mode}.mp4"
    wav = folder / f"{safe_name(timeline.name)}.wav"
    delivery = timeline.delivery
    if not film.is_file():
        film = None
    if delivery is not None:
        if not delivery["complete"]:
            # The old master may still be on disk for recovery.
            film = wav = None
        elif film is not None:
            records = delivery.get("shots")
            if (
                not isinstance(records, list)
                or len(records) != len(timeline.shots)
                or not isinstance(delivery.get("audio"), bool)
            ):
                raise ToolError("invalid joined film delivery record")
            _verify_file(film, delivery.get("video"))
            shots, metrics = {}, {}
            for shot, record in zip(timeline.shots, records, strict=True):
                if not isinstance(record, dict):
                    raise ToolError(f"invalid delivery record for shot {shot.index}")
                i = shot.index
                shots[i] = folder / f"shot-{i:02d}-{safe_name(shot.name)}.mp4"
                metrics[i] = folder / f"metrics-shot-{i:02d}.jsonl"
                _verify_file(shots[i], record.get("video"))
                _verify_file(metrics[i], record.get("metrics"))
            if not delivery["audio"]:
                wav = None  # An earlier scored render may have left a WAV here.
            elif "wav" in delivery:
                _verify_file(wav, delivery["wav"])
            elif not wav.is_file():
                # The first stamped deliveries recorded only whether they had a score.
                raise ToolError(f"missing soundtrack {wav.name} for scored delivery")
    elif film is None and mode is None:
        # Legacy exports can have custom names, but a mode suffix still identifies
        # which render the movie belongs to.
        excluded = ("-silent.mp4", ".part.mp4")
        if render_mode:
            excluded += tuple(f"-{m}.mp4" for m in MODES if m != render_mode)
        joined = [
            p
            for p in sorted(folder.glob("*.mp4"))
            if p.is_file() and not re.match(r"shot-\d+-", p.name)
            and not p.name.lower().endswith(excluded)
        ]
        film = joined[0] if len(joined) == 1 else None
    return Output(
        folder, render_mode, timeline, film, shots, metrics, wav if wav and wav.is_file() else None
    )


# ---------------------------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------------------------
def frame_ranges(frames: list[int]) -> list[tuple[int, int]]:
    """Sorted frame numbers as inclusive runs: [3, 4, 5, 9] -> [(3, 5), (9, 9)]."""
    runs: list[tuple[int, int]] = []
    for frame in sorted(set(frames)):
        if runs and frame == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], frame)
        else:
            runs.append((frame, frame))
    return runs


def read_frames(path, *, size=None, frames=None, flags="bicubic", info=None):
    """Yield (frame number, RGB bytes) for every frame of a video, or only for the listed ones.

    Frames are numbered from 0 in display order, the way timeline.json counts them. `size` scales
    the picture inside ffmpeg; use flags="neighbor" to keep single source pixels, "area" to average.
    """
    info = info or video_info(path)
    width, height = size or (info.width, info.height)
    filters = []
    wanted = None
    if frames is not None:
        wanted = sorted({int(f) for f in frames if int(f) >= 0})
        if not wanted:
            return
        terms = [f"between(n,{a},{b})" for a, b in frame_ranges(wanted)]
        filters.append("select='" + "+".join(terms) + "'")
    if size:
        filters.append(f"scale={width}:{height}:flags={flags}")
    filters.append("format=rgb24")
    cmd = [*FFMPEG, "-i", str(path), "-map", "0:v:0", "-vf", ",".join(filters)]
    cmd += [*passthrough_args(), "-f", "rawvideo", "-"]
    need("ffmpeg")
    size_bytes = width * height * 3
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=errors)
        try:
            count = 0
            while True:
                raw = proc.stdout.read(size_bytes)
                if len(raw) < size_bytes:
                    break
                if wanted is not None and count >= len(wanted):
                    break
                yield (wanted[count] if wanted is not None else count), raw
                count += 1
            proc.stdout.close()
            if proc.wait() != 0:
                errors.seek(0)
                tail = errors.read().decode("utf-8", "replace").strip().splitlines()[-3:]
                raise ToolError(f"ffmpeg could not decode {path}: " + " | ".join(tail))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


_HASHED: dict[tuple, list[str]] = {}


def frame_hashes(path: Path | str) -> list[str]:
    """One MD5 per decoded frame, in display order. Equal lists mean equal pictures."""
    path = Path(path)
    if not path.is_file():
        raise ToolError(f"no such file: {path}")
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    if key not in _HASHED:
        if len(_HASHED) > 64:
            _HASHED.clear()
        cmd = [*FFMPEG, "-i", str(path), "-map", "0:v:0", *passthrough_args(), "-f", "framemd5"]
        lines = run([*cmd, "-"]).stdout.decode("ascii", "replace").splitlines()
        _HASHED[key] = [ln.rsplit(",", 1)[1].strip() for ln in lines
                        if ln and not ln.startswith("#")]
    return list(_HASHED[key])


# ---------------------------------------------------------------------------------------------
# Small numeric helpers (kept free of numpy so the tools run on a bare install)
# ---------------------------------------------------------------------------------------------
def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else 0.5 * (ordered[mid - 1] + ordered[mid])


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def runs_of(flags: list[bool]) -> list[tuple[int, int]]:
    """Inclusive (first, last) index of every run of true values."""
    out, start = [], None
    for i, flag in enumerate(flags):
        if flag and start is None:
            start = i
        if not flag and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(flags) - 1))
    return out


# ---------------------------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------------------------
def text_table(headers: list[str], rows: list[list]) -> str:
    cells = [[str(c) for c in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) for i, h in enumerate(headers)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    lines.append("  ".join("-" * w for w in widths))
    lines += ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in cells]
    return "\n".join(lines)


def md_table(headers: list[str], rows: list[list]) -> str:
    def clean(value) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(clean(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def describe_frame(frame: int, timeline: Timeline | None, fps: float) -> dict:
    """Where a film frame sits: its time, and its shot when a timeline is known."""
    out = {"frame": frame, "seconds": round(float(frame / snap_fps(fps)), 4)}
    shot = timeline.shot_at(frame) if timeline else None
    if shot:
        out.update(shot=shot.index, shot_name=shot.name, local=frame - shot.start)
    return out


def where(frame: int, timeline: Timeline | None, fps: float) -> str:
    place = describe_frame(frame, timeline, fps)
    text = f"frame {frame} ({place['seconds']:.3f} s"
    if "shot" in place:
        text += f", shot {place['shot']:02d} {place['shot_name']}, its frame {place['local']}"
    return text + ")"


def add_report_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", metavar="FILE",
                        help="write the full report as JSON to FILE; '-' prints it in place of "
                             "the text report")


def finish(report: dict, text: str, args: argparse.Namespace) -> int:
    """Print a tool's report, write the JSON if asked, and turn `ok` into the exit code."""
    target = getattr(args, "json", None)
    if target == "-":
        print(json.dumps(report, indent=2))
    else:
        print(text)
        if target:
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_text(json.dumps(report, indent=2) + "\n")
    return EXIT_OK if report.get("ok", True) else EXIT_FAIL


def verdict_lines(report: dict) -> str:
    lines = [f"FAIL  {p}" for p in report.get("problems", [])]
    lines += [f"warn  {w}" for w in report.get("warnings", [])]
    lines.append("result: " + ("ok" if report.get("ok", True) else "FAILED"))
    return "\n".join(lines)


def cli(main):
    """Wrap a tool's main(argv) so that a ToolError becomes exit code 2 with one clear line."""

    @functools.wraps(main)
    def wrapped(argv=None) -> int:
        try:
            return main(argv)
        except ToolError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ERROR

    return wrapped


# ---------------------------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------------------------
PAPER = (17, 17, 17)
PANEL = (25, 25, 25)
INK = (239, 239, 239)
INK_2 = (156, 156, 156)
GRID = (48, 48, 48)
AXIS = (71, 71, 71)
BLUE = (51, 140, 237)
ORANGE = (231, 102, 36)
AQUA = (0, 168, 136)
WARNING = (251, 179, 21)
CRITICAL = (220, 60, 61)


def pil() -> SimpleNamespace:
    """Pillow's modules, imported on first use."""
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat
    except ImportError as exc:
        raise ToolError(
            "this step works on pictures and needs Pillow (pip install Pillow)"
        ) from exc
    return SimpleNamespace(Image=Image, ImageChops=ImageChops, ImageDraw=ImageDraw,
                           ImageFilter=ImageFilter, ImageFont=ImageFont, ImageStat=ImageStat)


@functools.lru_cache(maxsize=32)
def font(size: int):
    image_font = pil().ImageFont
    try:
        return image_font.load_default(size=size)
    except (TypeError, OSError):
        return image_font.load_default()


def text_width(text: str, face) -> float:
    return face.getlength(text)


def fit_text(text: str, face, max_width: float) -> str:
    """The text, cut short with three dots if it is wider than max_width."""
    if text_width(text, face) <= max_width:
        return text
    while len(text) > 1 and text_width(text + "...", face) > max_width:
        text = text[:-1]
    return text.rstrip() + "..."


def frame_image(raw: bytes, width: int, height: int):
    return pil().Image.frombytes("RGB", (width, height), raw)


def luma_image(image):
    """Rec.709 luma of a display-encoded RGB picture, the measure film.h calls luma."""
    return image.convert("L", (0.2126, 0.7152, 0.0722, 0))


@dataclass
class Cell:
    """One picture on a contact sheet with the lines of its label."""

    image: object  # a PIL image of any size; it is fitted into the cell
    lines: list[str]
    info: dict = field(default_factory=dict)  # copied into the sheet's JSON beside the cell's box
    edge: tuple | None = None  # colour of an outline round the picture, to mark it


SHEET_MARGIN, SHEET_GAP, SHEET_SPLIT = 16, 12, 30


def cell_size(width: int, cols: int, aspect, split: bool = False) -> tuple[int, int]:
    """Pixel size of one picture on a sheet of the given width."""
    room = width - 2 * SHEET_MARGIN - SHEET_GAP * (cols - 1) - (SHEET_SPLIT if split else 0)
    cell_w = max(8, room // cols)
    return cell_w, max(1, round(cell_w * aspect[1] / aspect[0]))


def draw_sheets(rows, *, title, note="", cols, aspect, width=1600, max_height=1200,
                row_titles=None, split_after=None):
    """Lay rows of cells out as pages no taller than max_height.

    Each cell is a label band with its picture beneath, so text never sits on a picture or on
    another label. Returns [(image, layout)], where layout lists every cell's box in pixels.
    """
    modules = pil()
    margin, gap, split_gap = SHEET_MARGIN, SHEET_GAP, SHEET_SPLIT if split_after is not None else 0
    cell_w, cell_h = cell_size(width, cols, aspect, split_after is not None)
    wide = cell_w >= 300
    faces = [font(22 if wide else 18), font(18 if wide else 15)]
    title_face, note_face, row_face = font(26), font(18), font(20)
    line_h = [f.size + 7 for f in faces]
    lines_max = max((len(c.lines) for row in rows for c in row), default=1)
    band_h = 6 + sum(line_h[min(i, 1)] for i in range(lines_max))
    header_h = margin + 36 + (26 if note else 0) + 8
    row_title_h = 32 if row_titles else 0
    row_h = row_title_h + band_h + cell_h + gap
    per_page = max(1, (max_height - header_h - margin + gap) // row_h)
    pages = []
    page_count = (len(rows) + per_page - 1) // per_page
    for page_no in range(page_count):
        chunk = rows[page_no * per_page:(page_no + 1) * per_page]
        height = header_h + len(chunk) * row_h - gap + margin
        sheet = modules.Image.new("RGB", (width, height), PAPER)
        draw = modules.ImageDraw.Draw(sheet)
        suffix = f"   ·   sheet {page_no + 1} of {page_count}" if page_count > 1 else ""
        head = fit_text(title, title_face, width - 2 * margin - text_width(suffix, title_face))
        draw.text((margin, margin), head + suffix, font=title_face, fill=INK)
        if note:
            draw.text((margin, margin + 36), fit_text(note, note_face, width - 2 * margin),
                      font=note_face, fill=INK_2)
        placed = []
        for r, row in enumerate(chunk):
            top = header_h + r * row_h
            if row_titles:
                text = fit_text(row_titles[page_no * per_page + r], row_face, width - 2 * margin)
                draw.text((margin, top + 2), text, font=row_face, fill=WARNING)
            band_top = top + row_title_h
            pic_top = band_top + band_h
            for c, cell in enumerate(row):
                x = margin + c * (cell_w + gap)
                if split_after is not None and c > split_after:
                    x += split_gap
                y = band_top + 3
                for i, line in enumerate(cell.lines):
                    face = faces[min(i, 1)]
                    draw.text((x, y), fit_text(line, face, cell_w), font=face,
                              fill=INK if i == 0 else INK_2)
                    y += line_h[min(i, 1)]
                draw.rectangle([x, pic_top, x + cell_w - 1, pic_top + cell_h - 1], fill=PANEL)
                picture = cell.image
                scale = min(cell_w / picture.width, cell_h / picture.height)
                new = (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
                if new != picture.size:
                    method = modules.Image.LANCZOS if scale < 1 else modules.Image.NEAREST
                    picture = picture.resize(new, method)
                px, py = x + (cell_w - new[0]) // 2, pic_top + (cell_h - new[1]) // 2
                sheet.paste(picture, (px, py))
                if cell.edge:
                    draw.rectangle([px, py, px + new[0] - 1, py + new[1] - 1], outline=cell.edge,
                                   width=3)
                placed.append({**cell.info, "box": [px, py, new[0], new[1]],
                               "label_box": [x, band_top, cell_w, band_h]})
            if split_after is not None and len(row) > split_after + 1:
                bar_x = margin + (split_after + 1) * (cell_w + gap) - gap + (split_gap + gap) // 2
                draw.rectangle([bar_x - 3, pic_top, bar_x + 2, pic_top + cell_h - 1], fill=WARNING)
        pages.append((sheet, {"width": width, "height": height, "cells": placed}))
    return pages


def save_sheets(pages, out: Path | str) -> list[dict]:
    """Write pages as out.png, or out-01.png, out-02.png... when there is more than one."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stem = out.with_suffix("")
    saved = []
    for i, (image, layout) in enumerate(pages):
        path = out.with_suffix(".png") if len(pages) == 1 else Path(f"{stem}-{i + 1:02d}.png")
        image.save(path, compress_level=3)
        saved.append({"file": str(path), **layout})
    return saved


def nice_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    """Round tick values that cover lo..hi, about `count` of them."""
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / max(1, count)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = min((m * magnitude for m in (1, 2, 2.5, 5, 10)), key=lambda v: abs(math.log(v / raw)))
    ticks = []
    value = math.ceil(lo / step - 1e-9) * step
    while value <= hi + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def tick_text(value: float) -> str:
    return f"{value:g}"


def plot_panels(out, *, title, note="", panels, x_max, x_label, cuts=(), shot_names=(),
                width=1600, panel_height=300):
    """Draw stacked line charts that share one x axis and save them as a PNG.

    Each panel is a dict: title, points [(x, y)], color, and optionally lo, hi (y range), marks
    [(x, y, text)] for points worth a label, and image (a picture stretched over the plot area,
    with yticks [(fraction from bottom, text)]). One measure per panel: nothing shares a y axis.
    `cuts` are x positions of shot changes; `shot_names` [(x, text)] label the shots along the top.
    The result names the file and gives each panel's plot area as [x, y, width, height] in pixels.
    """
    modules = pil()
    s = 2  # drawn at twice the size and scaled down, so lines and type come out smooth
    left, right, top, gap, bottom = 96 * s, 28 * s, 104 * s, 62 * s, 58 * s
    panel_h = panel_height * s
    full_w = width * s
    full_h = top + len(panels) * panel_h + (len(panels) - 1) * gap + bottom
    plot_w = full_w - left - right
    image = modules.Image.new("RGB", (full_w, full_h), PANEL)
    draw = modules.ImageDraw.Draw(image)
    face, small, big = font(16 * s), font(14 * s), font(22 * s)
    draw.text((left, 14 * s), fit_text(title, big, plot_w), font=big, fill=INK)
    if note:
        draw.text((left, 48 * s), fit_text(note, small, plot_w), font=small, fill=INK_2)
    x_max = max(x_max, 1e-9)

    def x_at(x: float) -> float:
        return left + plot_w * min(1.0, max(0.0, x / x_max))

    x_ticks = nice_ticks(0, x_max, 10)
    boxes = []
    for p, panel in enumerate(panels):
        y0 = top + p * (panel_h + gap)
        y1 = y0 + panel_h
        boxes.append([left // s, y0 // s, plot_w // s, panel_h // s])
        draw.text((left, y0 - 26 * s), panel["title"], font=face, fill=INK)
        picture = panel.get("image")
        if picture is not None:
            image.paste(picture.convert("RGB").resize((plot_w, panel_h), modules.Image.LANCZOS),
                        (left, y0))
            for fraction, text in panel.get("yticks", []):
                y = y1 - fraction * panel_h
                draw.text((left - 10 * s, y), text, font=small, fill=INK_2, anchor="rm")
        points = [(x, y) for x, y in panel.get("points", []) if y is not None]
        lo, hi = panel.get("lo"), panel.get("hi")
        if picture is None:
            values = [y for _, y in points] or [0.0]
            lo = min(values) if lo is None else lo
            hi = max(values) if hi is None else hi
            if hi - lo < 1e-9:
                lo, hi = lo - 0.5, hi + 0.5
            pad = 0.08 * (hi - lo)
            lo = lo - pad if panel.get("lo") is None else lo
            hi = hi + pad if panel.get("hi") is None else hi
            for value in nice_ticks(lo, hi, 5):
                y = y1 - (value - lo) / (hi - lo) * panel_h
                draw.line([(left, y), (left + plot_w, y)], fill=GRID, width=s)
                draw.text((left - 10 * s, y), tick_text(value), font=small, fill=INK_2, anchor="rm")
        for x in cuts:
            draw.line([(x_at(x), y0), (x_at(x), y1)], fill=AXIS if picture is None else INK,
                      width=s)
        draw.line([(left, y1), (left + plot_w, y1)], fill=AXIS, width=s)
        for value in x_ticks:
            draw.line([(x_at(value), y1), (x_at(value), y1 + 5 * s)], fill=AXIS, width=s)
            draw.text((x_at(value), y1 + 8 * s), tick_text(value), font=small, fill=INK_2,
                      anchor="ma")
        if picture is None and points:

            def y_at(y: float, lo=lo, hi=hi, y1=y1) -> float:
                return y1 - (min(hi, max(lo, y)) - lo) / (hi - lo) * panel_h

            line = [(x_at(x), y_at(y)) for x, y in points]
            if len(line) > 1:
                draw.line(line, fill=panel.get("color", BLUE), width=2 * s, joint="curve")
            last_right = -1e9
            for x, y, text in panel.get("marks", []):
                cx, cy = x_at(x), y_at(y)
                draw.ellipse([cx - 5 * s, cy - 5 * s, cx + 5 * s, cy + 5 * s], fill=CRITICAL,
                             outline=PANEL, width=s)
                text_w = text_width(text, small)
                tx = min(max(cx - text_w / 2, left), left + plot_w - text_w)
                if tx > last_right + 8 * s:
                    ty = cy - 26 * s if cy - 26 * s > y0 else cy + 10 * s
                    draw.text((tx, ty), text, font=small, fill=INK)
                    last_right = tx + text_w
        if p == 0:
            last_right = -1e9
            for x, text in shot_names:
                tx = x_at(x) + 4 * s
                if tx > last_right + 10 * s and tx + text_width(text, small) < left + plot_w:
                    draw.text((tx, y0 + 4 * s), text, font=small, fill=INK_2)
                    last_right = tx + text_width(text, small)
    draw.text((left + plot_w / 2, full_h - 30 * s), x_label, font=face, fill=INK_2, anchor="ma")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.resize((width, full_h // s), modules.Image.LANCZOS).save(out, compress_level=3)
    return {"file": str(out), "width": width, "height": full_h // s, "x_max": x_max,
            "panels": boxes}
