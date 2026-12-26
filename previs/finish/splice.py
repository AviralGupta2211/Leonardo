"""Join the chosen takes into one film: exact frames, one colour standard, sound, a label, a proof.

    python previs/finish/splice.py previs/films/signal/edit.json --takes takes \\
        --draft previs/output/signal --out film

Each shot is cut from its take, converted and written once to a file of its own. The film is those
files laid end to end without touching them again, so putting in a new take for shot 3 cannot change
shot 4. Run it again after such a change and the report says which shots are still the same, picture
for picture.

The edit names, for each shot, the take and the frame of the take where the shot begins:

    {"format": "previs-edit/1", "film": "signal",
     "shots": [{"shot": 1, "take": "s1-a.mp4"}, {"shot": 2, "take": "p1-a.mp4", "from_frame": 140}],
     "sound": [{"make": "wind", "gain_db": -30, "fade": [1, 2]}],
     "label": "AI-generated video"}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

import cuts
import media
import numpy as np
import sound
from PIL import Image, ImageDraw, ImageFont, features

# A one-picture shot has no reorder delay. With B frames its neighbours can have two
# frames of delay, leaving holes or overlapping decode times at a stream-copy join.
CODEC = ["-c:v", "libx264", "-preset", "slow", "-crf", "14", "-g", "48", "-sc_threshold", "0",
         "-bf", "0", "-x264-params", "open-gop=0"]
LOUDNESS = {"lufs": -14.0, "peak_db": -1.0}
LEAST_TEXT = 0.04  # of the frame's height: the size a label can be read at on a phone
STEP = 3.0  # dB: a bigger jump in level at a cut is worth a listen
OLD_MATRIX = {"smpte170m", "bt470bg", "smpte240m"}
# What an edit can say. It is written by hand, and a mistyped setting would look as if it worked.
SETTINGS = {
    "the edit": {"format": str, "film": str, "fps": float, "width": int, "height": int, "shots": list,
                 "sound": list, "fade_out": float, "label": object, "loudness": dict, "note": str},
    "a shot": {"shot": int, "take": str, "from_frame": int, "frames": int, "gain_db": float,
               "carry": float, "mirror": bool, "note": str},
    "a sound": {"file": str, "make": str, "seed": int, "at": float, "seconds": float,
                "gain_db": float, "fade": list, "note": str},
    "the label": {"text": str, "at": str, "size": float, "font": str, "picture": str},
    "the loudness": {"lufs": float, "peak_db": float},
}
KINDS = {str: "text", int: "a whole number", float: "a number", bool: "true or false", list: "a list",
         dict: "settings in braces"}
CORNERS = ("bottom left", "bottom right", "top left", "top right")


@dataclass
class Shot:
    """One line of the edit, checked against the take it points at."""

    index: int
    take: Path
    first: int  # frame of the take where the shot begins
    frames: int
    gain_db: float = 0.0
    carry: float = 0.0  # seconds its sound runs on under the next shot
    mirror: bool | None = None  # may its last sound be played backwards, to last that long?


# ------------------------------------------------------------------------------------------------
# The edit
# ------------------------------------------------------------------------------------------------
def _settings(kind: str, given: object) -> None:
    if not isinstance(given, dict):
        raise media.ToolError(f"{kind} must be settings in braces, not {json.dumps(given)}")
    for name, value in given.items():
        want = SETTINGS[kind].get(name)
        if want is None:
            raise media.ToolError(f'{kind} has no setting "{name}": it takes '
                                  f"{', '.join(SETTINGS[kind])}")
        fits = isinstance(value, (int, float) if want is float else want)
        if not fits or (isinstance(value, bool) and want in (int, float)):
            raise media.ToolError(f'"{name}" of {kind} must be {KINDS[want]}, not '
                                  f"{json.dumps(value)}")


def look_through(edit: dict, base: Path) -> None:
    """Find the mistakes of a file written by hand before an hour of work rests on it."""
    _settings("the edit", edit)
    _settings("the loudness", edit.get("loudness", {}))
    if edit.get("label") and not isinstance(edit["label"], str):
        _settings("the label", edit["label"])
        if not edit["label"].get("text") and not edit["label"].get("picture"):
            raise media.ToolError('the label needs "text" or "picture"')
        if edit["label"].get("at", CORNERS[0]) not in CORNERS:
            raise media.ToolError(f'"at" of the label is one of {", ".join(CORNERS)}')
    if not re.fullmatch(r"[\w-]+", str(edit.get("film") or "")):
        raise media.ToolError('the edit needs "film", a name without spaces for the finished file')
    if not edit.get("shots"):
        raise media.ToolError('the edit has no "shots"')
    for line in edit["shots"]:
        _settings("a shot", line)
        if "shot" not in line or not line.get("take"):
            raise media.ToolError('every line of "shots" needs "shot", a number, and "take", a '
                                  f"file: {json.dumps(line)}")
    for bed in edit.get("sound", []):
        _settings("a sound", bed)
        if bed.get("make") != "wind" and not bed.get("file"):
            raise media.ToolError('each line of "sound" needs a file, or "make": "wind"')
        if bed.get("file") and not (base / bed["file"]).is_file():
            raise media.ToolError(f"no such sound: {base / bed['file']}")


def read_edit(path: Path, takes: Path, draft: media.Draft | None) -> tuple[dict, list[Shot]]:
    """The edit and its shots. Lengths come from the draft unless the edit gives them."""
    try:
        edit = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise media.ToolError(f"could not read the edit {path}: {error}") from error
    if not isinstance(edit, dict) or edit.get("format") != "previs-edit/1":
        raise media.ToolError(f"{path} is not a previs-edit/1 file")
    look_through(edit, path.parent)
    fps = edit.setdefault("fps", draft.fps if draft else 24)
    drawn = {s["index"]: media.rescale_frames(s["frames"], draft.fps, fps)
             for s in draft.shots} if draft else {}
    # Nobody hears wind that runs backwards, and everybody a voice.
    silent = {s["index"]: not s.get("speech") for s in draft.spec.get("shots", [])} if draft else {}
    edit.setdefault("width", draft.timeline["width"] if draft else 1680)
    edit.setdefault("height", draft.timeline["height"] if draft else 720)
    shape = edit["width"] / edit["height"]
    if draft and abs(draft.timeline["width"] / draft.timeline["height"] / shape - 1) > 0.01:
        raise media.ToolError(f"the film is to be {edit['width']}x{edit['height']}, another shape "
                              f"than its draft, {draft.timeline['width']}x"
                              f"{draft.timeline['height']}")
    shots = []
    for line in edit["shots"]:
        number, take = line["shot"], takes / line["take"]
        frames, first = line.get("frames", drawn.get(number)), line.get("from_frame", 0)
        if frames is None or frames <= 0:
            raise media.ToolError(f"shot {number} has no length: give its frames, or the draft")
        clip = media.probe(take)
        have = clip.frames_at(fps)
        if first < 0 or first + frames > have:
            raise media.ToolError(f"shot {number} needs frames {first} to {first + frames - 1} of "
                                  f"{take.name}, which has {have}")
        if abs(clip.width / clip.height / shape - 1) > 0.01:
            raise media.ToolError(f"{take.name} is {clip.width}x{clip.height}, another shape than "
                                  f"the film's {edit['width']}x{edit['height']}")
        shots.append(Shot(number, take, first, frames, line.get("gain_db", 0.0),
                          line.get("carry", 0.0), line.get("mirror", silent.get(number))))
    order = [s.index for s in shots]
    missing = sorted(set(drawn) - set(order))
    if missing:
        raise media.ToolError(f"no take is chosen for shot {', '.join(map(str, missing))}")
    if order != sorted(set(order)):
        raise media.ToolError("the shots must stand in the order of the draft, each of them once, "
                              f"not as {', '.join(map(str, order))}")
    return edit, shots


def label_picture(label: dict, width: int, height: int) -> Image.Image:
    """The label on its dark plate, the size of the whole frame and clear everywhere else."""
    text, size = label["text"], round(label.get("size", LEAST_TEXT) * height)
    if size < LEAST_TEXT * height - 1:
        raise media.ToolError(f"the label must be at least {LEAST_TEXT:.0%} of the frame's height")
    if any(0x0590 <= ord(c) < 0x1100 for c in text) and not (label.get("font") and
                                                            features.check("raqm")):
        raise media.ToolError("this label's script needs shaping: give a font that has it and a "
                              "Pillow with raqm, or draw it yourself and give it as label.picture")
    font = ImageFont.truetype(label["font"], size) if label.get("font") else \
        ImageFont.load_default(size)
    sheet = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(sheet)
    pad, edge = round(size * 0.4), round(height * 0.045)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    wide, tall = right - left + 2 * pad, bottom - top + 2 * pad
    where = label.get("at", "bottom left")
    x = width - edge - wide if "right" in where else edge
    y = edge if "top" in where else height - edge - tall
    draw.rounded_rectangle([x, y, x + wide, y + tall], pad // 2, fill=(0, 0, 0, 150))
    draw.text((x + pad - left, y + pad - top), text, font=font, fill=(255, 255, 255, 235))
    return sheet


def find_label(edit: dict, base: Path, out: Path) -> Path | None:
    """The label as a picture file the size of the frame, or None when the edit has none."""
    label = edit.get("label")
    if not label:
        return None
    label = {"text": label} if isinstance(label, str) else label
    if label.get("picture"):
        path, size = base / label["picture"], (edit["width"], edit["height"])
        try:
            with Image.open(path) as picture:
                have = picture.size
        except OSError as error:
            raise media.ToolError(f"could not read the label {path}: {error}") from error
        if have != size:
            raise media.ToolError(f"{path.name} is {have[0]}x{have[1]}. A label picture is as large "
                                  f"as the whole frame, {size[0]}x{size[1]}, and clear where the "
                                  "film shows")
        return path
    path = out / "label.png"
    label_picture(label, edit["width"], edit["height"]).save(path)
    return path


# ------------------------------------------------------------------------------------------------
# The picture
# ------------------------------------------------------------------------------------------------
def _timescale(rate: Fraction) -> int:
    """MP4 ticks per second, with an integral frame period even at 30000/1001."""
    return 24000 if 24000 % rate.numerator == 0 else rate.numerator


def conform(shot: Shot, edit: dict, label: Path | None, folder: Path) -> Path:
    """The shot's own file: exact frames, BT.709, the film's size, the label burned in.

    The name holds a hash of everything that went into it, so a file is made once and kept.
    """
    clip = media.probe(shot.take)
    old = "bt601" if clip.colour["color_space"] in OLD_MATRIX or (
        clip.colour["color_space"] == "unknown" and clip.height < 720) else "bt709"
    size = f"{edit['width']}:{edit['height']}"
    rate = media.frame_rate(edit["fps"])
    codec = [*CODEC, "-fps_mode", "passthrough", "-enc_time_base", str(1 / rate),
             "-video_track_timescale", str(_timescale(rate))]
    picture = (f"fps={rate},trim=start_frame={shot.first}:"
               f"end_frame={shot.first + shot.frames},settb={1 / rate},setpts=N,"
               f"scale={size}:flags=lanczos+accurate_rnd:in_color_matrix={old}:"
               "out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p")
    recipe = json.dumps([media.file_hash(shot.take), picture, codec,
                         media.file_hash(label) if label else None])
    path = folder / f"shot-{shot.index:02d}-{hashlib.sha256(recipe.encode()).hexdigest()[:10]}.mp4"
    if path.exists():
        return path
    inputs = ["-i", str(shot.take)] + (["-i", str(label)] if label else [])
    chain = f"[0:v:0]{picture}[v]" + (";[v][1:v:0]overlay=format=yuv420[out]" if label else "")
    # Never open an existing scratch file for writing. It could also be a take.
    with TemporaryDirectory(dir=folder) as stage:
        part = Path(stage) / "shot.mp4"
        media.run([*media.FFMPEG, *inputs, "-filter_complex", chain, "-map",
                   "[out]" if label else "[v]", "-an", *codec, *media.BT709, str(part)])
        got = media.probe(part)
        if got.frames != shot.frames:
            raise media.ToolError(f"shot {shot.index} came out {got.frames} frames long, "
                                  f"not {shot.frames}")
        if got.rate != rate:
            raise media.ToolError(f"shot {shot.index} came out at {got.rate} fps, not {rate}")
        part.rename(path)
    return path


@dataclass(frozen=True)
class _JoinFormat:
    ticks: int
    step: int
    width: int
    height: int
    pixels: str


def _check_legacy_clock(path: Path, rate: Fraction) -> None:
    # A one-frame NTSC piece on the old 24 kHz clock looks perfectly regular at
    # 8000/267 fps. The progressive H.264 header retains the original two ticks per frame.
    trace = media.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info",
                       "-i", str(path), "-map", "0:v:0", "-c:v", "copy", "-frames:v", "1",
                       "-bsf:v", "trace_headers", "-f", "null", "-"]).stderr
    fields = dict(re.findall(rb"\b(num_units_in_tick|time_scale)\s+[01]+\s*=\s*(\d+)", trace))
    units = int(fields.get(b"num_units_in_tick", 0))
    if not units or int(fields.get(b"time_scale", 0)) != 2 * units * rate:
        raise media.ToolError(f"{path.name}: cannot verify H.264 clock, render into a fresh folder")


def _join_part(path: Path) -> tuple[_JoinFormat, int, int]:
    """Only a single, independently decodable H.264 picture track on an exact clock."""
    data = json.loads(media.run([
        "ffprobe", "-v", "error", "-of", "json", "-show_entries",
        ("stream=codec_name,width,height,pix_fmt,time_base,duration_ts,has_b_frames:"
         "packet=pts,flags"), str(path),
    ]).stdout)
    streams, packets = data.get("streams", []), data.get("packets", [])
    if (len(streams) != 1 or streams[0].get("codec_name") != "h264" or not packets
            or "K" not in packets[0].get("flags", "")):
        raise media.ToolError(f"{path.name}: need a single H.264 track starting at a keyframe")
    stream = streams[0]
    if not stream.get("pix_fmt") or not stream.get("width") or not stream.get("height"):
        raise media.ToolError(f"{path.name}: incomplete H.264 picture description")
    base = Fraction(stream["time_base"])
    count = len(packets)
    step, remainder = divmod(stream.get("duration_ts", 0), count)
    if (base.numerator != 1 or step <= 0 or remainder
            or sorted(p.get("pts", -1) for p in packets) != list(range(0, count * step, step))):
        raise media.ToolError(f"{path.name}: inexact picture clock, render into a fresh folder")
    if stream["has_b_frames"] and base.denominator == 24000:
        _check_legacy_clock(path, Fraction(base.denominator, step))
    layout = _JoinFormat(base.denominator, step, stream["width"], stream["height"],
                         stream["pix_fmt"])
    return layout, count, stream["has_b_frames"]


def _check_join(path: Path, layout: _JoinFormat, count: int) -> None:
    # A decoder can conceal a damaged slice and still emit every expected timestamp.
    decoded = media.run([*media.FFMPEG[:-1], "-xerror", "-err_detect", "explode", "-i", str(path),
                         "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "null", "-"])
    data = json.loads(media.run([
        "ffprobe", "-v", "error", "-of", "json", "-show_entries",
        "stream=time_base,duration_ts:frame=pts", str(path),
    ]).stdout)
    streams = data.get("streams", [])
    duration = count * layout.step
    times = [p.get("pts") for p in data.get("frames", [])]
    if (len(streams) != 1 or streams[0].get("time_base") != f"1/{layout.ticks}"
            or streams[0].get("duration_ts") != duration
            or times != list(range(0, duration, layout.step))):
        raise media.ToolError("joined picture timestamps do not match the edit clock")
    # FFmpeg 8 stops at a damaged picture. FFmpeg 6 only mentions it and still reports success.
    if decoded.stderr.strip():
        raise media.ToolError(f"{path.name}: a picture in it is damaged")


def join(files: list[Path], path: Path) -> None:
    """Stream-copy conformed shots or polished pieces without changing presentation order."""
    if not files:
        raise media.ToolError("no picture files to join")
    parts = {f: _join_part(f) for f in dict.fromkeys(files)}
    layout = parts[files[0]][0]
    ticks, step = layout.ticks, layout.step
    lines = []
    count = delay = start = 0
    for file in files:
        fmt, frames, reorder = parts[file]
        if fmt != layout:
            raise media.ToolError(f"{file.name}: incompatible picture format or frame clock")
        if path.exists() and file.samefile(path):
            raise media.ToolError(f"{file.name}: cannot join onto an input piece")
        count += frames
        delay = max(delay, reorder)
        # ffconcat uses microseconds. Round cumulative boundaries, never each duration.
        end = round(Fraction(count * step * 1_000_000, ticks))
        quoted = str(file.resolve()).replace("'", "'\\''")
        lines.append(f"file '{quoted}'\nduration {end - start}us\n")
        start = end

    # Snap presentation times back to the frame grid. Packet number counts decode order
    # only, with enough lead for the most reordered piece, even across one-frame cuts.
    stamps = f"setts=pts=round(PTS/{step})*{step}:dts=(N-{delay})*{step}:duration={step}"
    with TemporaryDirectory(dir=path.parent) as folder:
        listing, movie = Path(folder) / "parts.txt", Path(folder) / "picture.mp4"
        listing.write_text("".join(lines), "utf-8")
        media.run([*media.FFMPEG, "-f", "concat", "-safe", "0", "-i", str(listing),
                   "-map", "0:v:0", "-c", "copy", "-bsf:v", stamps,
                   "-video_track_timescale", str(ticks), "-movflags", "+faststart", str(movie)])
        _check_join(movie, layout, count)
        movie.replace(path)


def frame_hashes(path: Path) -> list[str]:
    """One hash for each decoded picture."""
    text = media.run([*media.FFMPEG[:-1], "-i", str(path), "-map", "0:v:0", "-f", "framehash",
                      "-hash", "md5", "-"]).stdout.decode()
    return [line.rpartition(",")[2].strip() for line in text.splitlines() if line[:1].isdigit()]


# ------------------------------------------------------------------------------------------------
# The sound
# ------------------------------------------------------------------------------------------------
def soundtrack(edit: dict, shots: list[Shot], base: Path) -> tuple[np.ndarray, dict, list[str]]:
    """The sound of all shots and beds together, what was measured in it, and notes."""
    per_frame = sound.RATE / media.frame_rate(edit["fps"])
    # A rounded frame count can extend the last picture by up to half an edit frame.
    rounding = ceil(per_frame / 2)
    takes: dict[Path, np.ndarray] = {}
    pieces, quiet, notes = [], [], []
    for shot in shots:
        if shot.take not in takes:
            takes[shot.take] = sound.load(shot.take)
        start, end = (round(n * per_frame) for n in (shot.first, shot.first + shot.frames))
        samples, body, mirror = takes[shot.take], end - start, shot.mirror is not False
        one = sound.piece(samples, start, body, shot.carry, mirror, rounding=rounding)
        real = max(0.0, (len(takes[shot.take]) - end) / sound.RATE)
        if one.missing:
            note = f"shot {shot.index} is missing {one.missing} audio samples. The gap is silent."
            if shot is not shots[-1] and shot.carry:
                note += " No sound was carried forward from this shot."
            notes.append(note)
        elif shot is not shots[-1] and shot.carry > max(real, sound.CROSS / 2) + 0.05:
            short = shot.carry - real
            if shot.mirror is False:
                notes.append(f"shot {shot.index} runs on for {one.carry / sound.RATE:.1f} s, not "
                             f"{shot.carry:g} s, because its take ends. If no voice can be heard in "
                             f'the last {short:.1f} s of it, "mirror": true plays them backwards')
            elif shot.mirror is None:
                notes.append(f"shot {shot.index} runs on for {short:.1f} s longer than its take, "
                             "whose end is then played backwards: listen for a voice in it")
        one.sound *= 10 ** (shot.gain_db / 20)
        pieces.append(one)
        quiet.append(round(sound.rms_db(one.sound[one.head:one.head + one.body]), 1))
    film = sound.lay(pieces)
    at = [int(x) for x in np.cumsum([p.body for p in pieces])[:-1]]
    bare = sound.steps(film, at)
    for bed in edit.get("sound", []):
        start = round(bed.get("at", 0) * sound.RATE)
        room = min(len(film) - start, round(bed.get("seconds", 1e9) * sound.RATE))
        if room <= 0:
            continue
        layer = sound.load_bed(base / bed["file"], room) if bed.get("file") else \
            sound.wind(room, bed.get("seed", 1))
        film[start:start + room] += sound.fade(layer, *bed.get("fade", [0.02, 0.02])) \
            * 10 ** (bed.get("gain_db", 0) / 20)
    ends = sound.steps(film, at)
    film = sound.fade(film, 0.02, edit.get("fade_out", 0.05))
    return film, {"shot_rms_db": quiet, "steps_db": {"takes": bare, "with_beds": ends}}, notes


def lay_sound(silent: Path, wav: Path, film: Path, text: str) -> None:
    """Put a finished sound file under a silent film."""
    media.run([*media.FFMPEG, "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-metadata", f"comment={text}",
               "-movflags", "+faststart", str(film)])


def give_sound(track: np.ndarray, silent: Path, film: Path, want: dict, text: str) -> dict:
    """Write the film with its sound, and say how loud the finished file is.

    Coding changes the wave a little, so its peaks come out higher than they went in. They are
    measured in the file that people get, and the sound goes in lower until they fit.
    """
    wav, spare = film.with_name("sound.wav"), 0.2
    for _ in range(4):
        levelled, _, _ = sound.level(track, want["lufs"], want["peak_db"] - spare)
        media.run([*media.FFMPEG, "-f", "f32le", "-ar", str(sound.RATE), "-ac", "2", "-i", "-",
                   "-c:a", "pcm_s24le", str(wav)], data=levelled.astype("<f4").tobytes())
        lay_sound(silent, wav, film, text)
        lufs, peak = sound.loudness(sound.load(film))
        if peak <= want["peak_db"]:
            break
        spare += peak - want["peak_db"] + 0.1
    return {"lufs": round(lufs, 1), "peak_db": round(max(peak, -120.0), 1)}


# ------------------------------------------------------------------------------------------------
# The film
# ------------------------------------------------------------------------------------------------
def look_again(film: Path, shots: list[Shot], fps: float) -> list[str]:
    """Faults that show only in the joined film: a cut that belongs to the take, inside a shot."""
    planned = np.cumsum([s.frames for s in shots])
    found = []
    for cut in cuts.find(film, min_shot=2 / fps):
        frame = round(cut.at * fps)
        if frame in planned:
            continue
        k = int(np.searchsorted(planned, frame, side="right"))
        inside = frame - (int(planned[k - 1]) if k else 0)
        found.append(f"shot {shots[k].index} seems to have a cut inside it, {inside} frames in "
                     f"({cut.kind}): look at {shots[k].take.name} around frame "
                     f"{shots[k].first + inside}")
    return found


def beside(draft: Path, film: Path, out: Path, width: int, height: int) -> None:
    """The draft above the film, playing together, with the film's sound."""
    size = f"scale={width}:{height},setsar=1"
    media.run([*media.FFMPEG, "-i", str(draft), "-i", str(film), "-filter_complex",
               f"[0:v]{size}[a];[1:v]{size}[b];[a][b]vstack[v]",
               "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
               "-c:a", "copy", *media.BT709, str(out)])


def _check_paths(edit_path: Path, edit: dict, shots: list[Shot], out: Path,
                 draft: media.Draft | None) -> None:
    """Reject aliases before writing even the first label, shot or soundtrack."""
    base = edit_path.parent
    inputs = [edit_path, *(shot.take for shot in shots)]
    inputs.extend(base / bed["file"] for bed in edit.get("sound", []) if bed.get("file"))
    outputs = [out / name for name in ("picture.mp4", "sound.wav", "film.json",
                                       f"{edit['film']}.mp4")]
    label = edit.get("label")
    if isinstance(label, dict) and label.get("picture"):
        inputs.append(base / label["picture"])
    elif label:
        outputs.append(out / "label.png")
        if isinstance(label, dict) and label.get("font"):
            inputs.append(Path(label["font"]))
    if draft:
        inputs.extend([draft.video, draft.folder / "timeline.json", draft.folder / "spec.json",
                       draft.folder / "shots/drawn.json"])
        outputs.append(out / f"{edit['film']}-beside-draft.mp4")
    for target in outputs:
        for source in inputs:
            if target.resolve() == source.resolve() or (
                    target.exists() and source.exists() and target.samefile(source)):
                raise media.ToolError(f"{target.name} would overwrite an input or another output")
        inputs.append(target)


def splice(edit_path: Path, takes: Path, out: Path, draft: media.Draft | None = None,
           say=print) -> dict:
    """Make the film and its report. Everything is written into `out`."""
    edit, shots = read_edit(edit_path, takes, draft)
    _check_paths(edit_path, edit, shots, out, draft)
    folder = out / "shots"
    folder.mkdir(parents=True, exist_ok=True)
    label = find_label(edit, edit_path.parent, out)
    files = []
    for shot in shots:
        files.append(conform(shot, edit, label, folder))
        say(f"shot {shot.index}: {shot.frames} frames of {shot.take.name} from {shot.first}")
    silent = out / "picture.mp4"
    join(files, silent)

    whole, at, lines = frame_hashes(silent), 0, []
    old = out / "film.json"
    before = {s["shot"]: s["pictures"] for s in json.loads(old.read_text("utf-8"))["shots"]} \
        if old.exists() else {}
    for shot, file in zip(shots, files, strict=True):
        own = frame_hashes(file)
        if whole[at:at + shot.frames] != own:
            raise media.ToolError(f"shot {shot.index} changed when it was joined")
        pictures = hashlib.md5("".join(own).encode()).hexdigest()
        lines.append({"shot": shot.index, "start": at, "frames": shot.frames,
                      "take": shot.take.name, "from_frame": shot.first, "gain_db": shot.gain_db,
                      "carry": shot.carry,
                      "take_sha256": media.file_hash(shot.take), "pictures": pictures,
                      "same_as_before": before.get(shot.index) == pictures if before else None})
        at += shot.frames
    if len(whole) != at:
        raise media.ToolError(f"the joined film has {len(whole)} frames, not {at}")

    track, heard, notes = soundtrack(edit, shots, edit_path.parent)
    film, want = out / f"{edit['film']}.mp4", {**LOUDNESS, **edit.get("loudness", {})}
    text = edit["label"] if isinstance(edit.get("label"), str) else (edit.get("label") or {}).get(
        "text", "")
    heard = {**give_sound(track, silent, film, want, text), **heard}

    notes += look_again(silent, shots, edit["fps"])
    for shot, step in zip(shots[1:], heard["steps_db"]["with_beds"], strict=True):
        if abs(step) > STEP:
            notes.append(f"the sound {'jumps up' if step > 0 else 'drops'} by {abs(step):.0f} dB "
                         f"at the cut into shot {shot.index}: change a gain_db"
                         + (", or carry the shot before it on" if step < 0 else ""))
    if abs(heard["lufs"] - want["lufs"]) > 0.5:
        notes.append(f"the film is {heard['lufs']} LUFS loud: its peaks leave no room for more")
    if heard["peak_db"] > want["peak_db"]:
        notes.append(f"the peaks of the finished file reach {heard['peak_db']} dBTP")
    if not label:
        notes.append("the film carries no label saying that it was made with AI")
    report = {"format": "previs-film/1", "film": film.name, "frames": at, "fps": edit["fps"],
              "seconds": round(at / edit["fps"], 3), "sha256": media.file_hash(film),
              "label": text, "sound": heard, "shots": lines, "notes": notes}
    old.write_text(json.dumps(report, indent=1) + "\n", "utf-8")
    if draft:
        beside(draft.video, film, out / f"{edit['film']}-beside-draft.mp4", edit["width"],
               edit["height"])
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Join the chosen takes into one film.")
    parser.add_argument("edit", type=Path, help="edit.json: which take each shot comes from")
    parser.add_argument("--takes", type=Path, help="folder of the takes (default: the edit's own)")
    parser.add_argument("--draft", type=Path, help="draft folder: gives the lengths and is shown "
                        "above the film in a second video")
    parser.add_argument("--out", type=Path, required=True, help="folder for the film")
    options = parser.parse_args(argv)
    try:
        report = splice(options.edit, options.takes or options.edit.parent, options.out,
                        media.Draft.open(options.draft) if options.draft else None,
                        say=lambda text: print(text, file=sys.stderr))
    except media.ToolError as error:
        print(f"splice: {error}", file=sys.stderr)
        return media.EXIT_ERROR
    same = [str(s["shot"]) for s in report["shots"] if s["same_as_before"]]
    if same:
        print(f"the same as before, picture for picture: shot {', '.join(same)}")
    for note in report["notes"]:
        print(f"note  {note}")
    print(f"{options.out / report['film']}: {report['frames']} frames, {report['seconds']} s, "
          f"{report['sound']['lufs']} LUFS, peak {report['sound']['peak_db']} dBTP")
    return media.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
