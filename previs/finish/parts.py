"""The film in short coded parts, so that an edit codes, checks and writes only what is near it.

    python previs/finish/polish.py plan.json --takes takes --out film --parts

polish.py codes a piece in one go. After a trim both neighbours are decoded, coded and checked in full, which is
nearly all of the time. Here each piece is cut into parts of at most 12 pictures on the clock of the film. Each
part is a file of its own that starts with a whole picture, under a name made from the names of its pictures.
The parts that are still right are laid end to end without being touched.

- **Nothing is decoded to learn what changed.** The hash of every picture of a take is kept under the hash of the
  file. With these and the plan, the name of every finished picture is known before any is made.
- **Parts do not depend on what was there before.** Where they begin follows from the plan alone. A film
  from an empty folder is the same file content as one after a hundred edits.
- **The delivered film is decoded once, in full.** Every picture, its place in time and the length of the sound are
  checked in the file that people get. Each new part is also decoded when it is made.

A part begins with a whole picture, so the film is a little larger than one from polish.py alone, and at
the usual quality its coded pictures are not the same ones. The pictures before coding are.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from threading import Lock
from time import perf_counter

import cv2
import media
import numpy as np
import polish
import reuse
import sound

LENGTH = 12  # pictures. Shorter parts make less again after an edit and more whole pictures in the file
# One thread count for every machine, because x264 codes a little differently with another.
CODEC = [*polish.CODEC, "-threads", "4"]


# ------------------------------------------------------------------------------------------------
# Takes
# ------------------------------------------------------------------------------------------------
@dataclass
class Take:
    """The pictures of a take and what each of them holds."""

    path: Path
    size: tuple[int, int]
    holds: list[str]
    store: reuse.Store | None = None  # for a list of kept pictures
    names: list[str] | None = None
    fps: float = 24.0
    checked: set[tuple[str, str]] = field(default_factory=set, init=False, repr=False)

    def read(self, numbers: list[int]) -> Iterator[np.ndarray]:
        """Some pictures, in order. Each is held against its hash, however it was found."""
        decoded = None if self.names else self._decode(numbers)
        for n in numbers:
            if self.names:
                one, _, _, seal = self.store.get_sealed(self.names[n])
            else:
                one, seal = next(decoded, None), None
            if one is None or reuse.digest_array(one) != self.holds[n]:
                raise media.ToolError(f"{self.path}: picture {n} is damaged or was replaced while polishing")
            if one.dtype != np.uint8 or one.shape != (*reversed(self.size), 3):
                raise media.ToolError(f"{self.path}: picture {n} does not match the declared size and RGB format")
            if seal:
                self.checked.add((seal, self.holds[n]))
            yield one

    def verify(self, n: int, kept: reuse.Store) -> None:
        """A valid stored array can still be the wrong picture for this list."""
        seal = self.store.seal(self.names[n])
        if seal is None:
            raise media.ToolError(f"{self.path}: picture {n} is missing or damaged")
        # A receipt binds the exact packed bytes (including their key) to a
        # successful decode, pixel comparison and format check in this tool version.
        key = kept.name("checked input", {"seal": seal, "holds": self.holds[n], "size": self.size})
        if kept.whole(key):
            return
        if (seal, self.holds[n]) not in self.checked:
            next(self.read([n]))
            if (seal, self.holds[n]) not in self.checked:
                raise media.ToolError(f"{self.path}: picture {n} changed during verification")
        kept.put(key, np.empty(0, np.uint8))

    def _decode(self, numbers: list[int]) -> Iterator[np.ndarray]:
        """Enter the file shortly before the first picture. If that shows other pictures, read it from the start."""
        first, wanted = numbers[0], dict.fromkeys(numbers)
        begin, frames = 0, None
        if first > 2 * LENGTH:
            frames = media.read_frames(self.path, start=(first - 0.5) / self.fps)
            one = next(frames, None)
            if one is not None and reuse.digest_array(one) == self.holds[first]:
                if first in wanted:
                    yield one
                begin = first + 1
            else:
                frames.close()
                frames = None
        frames = frames or media.read_frames(self.path)
        for n, one in enumerate(frames, begin):
            if n in wanted:
                yield one
            if n >= numbers[-1]:
                break
        frames.close()


def open_take(path: Path, fps: float, kept: reuse.Store) -> tuple[Take, str]:
    """A take and the hash of its file. The pictures are decoded and hashed once for each content of the file."""
    content = media.file_hash(path)
    if path.suffix == ".json":
        try:
            told = json.loads(path.read_text("utf-8"))
            if told["format"] != "previs-frames/1" or polish._rate(told["fps"]) != polish._rate(fps):
                raise ValueError
            names, holds = zip(*told["frames"], strict=True)
            size = told["size"]
            if (not isinstance(size, list) or len(size) != 2 or any(type(v) is not int or v <= 0 for v in size)
                    or not all(re.fullmatch("[0-9a-f]{64}", v) for row in (names, holds) for v in row)):
                raise ValueError
            store = reuse.Store(path.parent / told["store"], packed=True)
            return Take(path, tuple(size), list(holds), store, list(names), fps), content
        except (ValueError, KeyError, TypeError) as error:
            raise media.ToolError(f"{path} is not a list of pictures at {fps} fps") from error
    name = kept.name("pictures of a take", {"file": content, "fps": str(polish._rate(fps))})
    table, record, _ = kept.get(name)
    if table is None:
        count, hashes, size = polish._source_frames(path, fps), [], None
        for one in media.read_frames(path):
            hashes.append(reuse.digest_array(one))
            size = [one.shape[1], one.shape[0]]
        if len(hashes) != count:
            raise media.ToolError(f"{path} has {count} frames and {len(hashes)} could be decoded")
        record = {"size": size}
        table = np.frombuffer(bytes.fromhex("".join(hashes)), np.uint8)
        kept.put(name, table, record)
    raw = table.tobytes()
    return Take(path, tuple(record["size"]), [raw[k:k + 32].hex() for k in range(0, len(raw), 32)], fps=fps), content


# ------------------------------------------------------------------------------------------------
# Parts
# ------------------------------------------------------------------------------------------------
@dataclass
class Part:
    """A few pictures of one piece that are coded together."""

    piece: polish.Piece
    numbers: range  # within the piece
    rows: list[dict]
    names: list[str]
    key: str = ""

    @property
    def begin(self) -> int:
        return self.piece.start + self.numbers[0]


def cut(piece: polish.Piece) -> list[range]:
    """Where the parts of a piece lie. Every 12th picture of the film begins one, so a cut moves only its own."""
    ends = [piece.start, *range((piece.start // LENGTH + 1) * LENGTH, piece.start + piece.frames, LENGTH),
            piece.start + piece.frames]
    return [range(a - piece.start, b - piece.start) for a, b in pairwise(ends)]


class Room:
    """One run: the settings, the takes, the store and the folder of parts."""

    def __init__(self, plan: dict, pieces: list, takes: Path, out: Path, size: tuple, fps: float, crf: int) -> None:
        self.plan, self.pieces, self.takes, self.out = plan, pieces, takes, out
        self.size, self.fps, self.crf, self.rate = size, fps, crf, polish._rate(fps)
        self.kept, self.folder = reuse.Store(out / "kept", packed=True), out / "parts"
        self.titles, self.lock = {}, Lock()

    @cached_property
    def grain(self) -> polish.Grain:
        return polish.Grain(self.size)

    @property
    def codec(self) -> list[str]:
        scale = self.rate.numerator
        if self.rate.denominator == 1 and scale <= (2**31 - 1) // 1000:
            scale *= 1000
        return [*CODEC, "-r", str(self.rate), "-video_track_timescale", str(scale)]

    def open(self, jobs: int) -> list[Path]:
        paths = list(dict.fromkeys(p.take for p in self.pieces if p.take))
        # Check the images behind every list before indexing a movie can modify the output cache.
        lists = {name: open_take(self.takes / name, self.fps, self.kept)
                 for name in paths if Path(name).suffix == ".json"}
        images = [take.store.folder / key[:2] / key for take, _ in lists.values() for key in take.names]
        protect_inputs(self, images)
        with ThreadPoolExecutor(jobs) as pool:
            found = list(pool.map(lambda name: lists.get(name) or open_take(self.takes / name, self.fps, self.kept), paths))
        self.sources = {name: take for name, (take, _) in zip(paths, found, strict=True)}
        self.pins = {self.takes / name: pin for name, (_, pin) in zip(paths, found, strict=True)}
        return images

    def verify_sources(self, jobs: int) -> None:
        """Check the actual inputs even for kept parts, once per distinct requested picture."""
        required = {}
        for piece in self.pieces:
            take = self.sources.get(piece.take)
            if take and take.names:
                for n in range(piece.frames):
                    at = piece.source_frame(n)
                    required.setdefault((piece.take, take.names[at], take.holds[at]), (take, at))
        if required:
            with ThreadPoolExecutor(jobs) as pool:
                list(pool.map(lambda pair: pair[0].verify(pair[1], self.kept), required.values()))
        for source, pin in self.pins.items():
            if media.file_hash(source) != pin:
                raise media.ToolError(f"picture source changed while polishing: {source}")

    def _letters(self, piece: polish.Piece) -> list:
        """The words of a title and the content of the font that they are written in."""
        font = getattr(polish._font(piece, 20), "path", None)
        content = media.file_hash(font) if isinstance(font, str) else "Pillow's own"
        return [piece.title, piece.note, piece.weight, content, polish.Image.__version__]

    def plan_parts(self) -> list[Part]:
        """The name of every picture and of every part, without making or decoding any."""
        out = []
        for piece in self.pieces:
            jolts = polish.near(piece, self.plan.get("jolts", []), self.fps)
            take, letters = self.sources.get(piece.take), None if piece.take else self._letters(piece)
            if take:
                polish._check_span(piece, len(take.holds))
            for numbers in cut(piece):
                rows, names = [], []
                for n in numbers:
                    at = piece.start + n
                    parts = {"look": reuse.digest_json(asdict(piece.look)), "fade": polish.dimmed(piece, n),
                             "grain or rain": at if piece.look.grain or piece.look.rain else None,
                             "size": list(self.size)}
                    if take:
                        stand = polish.stands(piece, jolts, n, self.fps, take.size, self.size)
                        parts |= {"source picture": take.holds[piece.source_frame(n)], "source size": list(take.size),
                                  "camera": reuse.digest_array(stand)}
                    else:
                        parts |= {"title": letters, "second": n / self.fps}
                    rows.append({"at": at, "parts": parts})
                    names.append(self.kept.name("picture", parts))
                out.append(Part(piece, numbers, rows, names, self.kept.name("part", {
                    "pictures": names, "crf": self.crf, "codec": self.codec, "fps": str(self.rate)})))
        return out

    def seal(self, key: str, content: str, hashes: list[str]) -> dict:
        return {"part": key, "file": content, "pictures": hashes, "seal": reuse.digest_json([key, content, hashes])}

    def ready(self, part: Part) -> list[str] | None:
        """What a kept part shows, or None if it is not there or not as it was written."""
        pictures = self.verified(part.key)
        return pictures if pictures and len(pictures) == len(part.numbers) else None

    def verified(self, key: str) -> list[str] | None:
        """Both reuse and eviction require an intact part and its matching record."""
        file = self.folder / f"{key}.mp4"
        note = file.with_suffix(".json")
        try:
            if any(p.is_symlink() or not p.is_file() for p in (file, note)):
                return None
            told = json.loads(note.read_text("utf-8"))
            if (not isinstance(told["pictures"], list) or not told["pictures"]
                    or told != self.seal(key, told["file"], told["pictures"]) or media.file_hash(file) != told["file"]):
                return None
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return told["pictures"]

    def make(self, parts: list[Part]) -> list[list[str]]:
        """Parts of one piece that follow each other. The take is read once for all of them."""
        piece, wanted = parts[0].piece, []
        for part in parts:
            for n, name in zip(part.numbers, part.names, strict=True):
                if (self.kept.folder / name[:2] / name).is_file():
                    continue
                wanted.append(n)
        # Read ahead only what has to be made. A damaged entry is found later and read for itself.
        source = dict.fromkeys(wanted)
        frames = self._frames(piece, wanted)
        jolts = polish.near(piece, self.plan.get("jolts", []), self.fps)
        done = []
        for part in parts:
            pictures = []
            for n, name, row in zip(part.numbers, part.names, part.rows, strict=True):
                began = perf_counter()
                frame = next(frames) if n in source else None
                picture = None
                if n not in source:
                    picture, _, row["found"] = self.kept.get(name)
                row["did"] = "made" if picture is None else "kept"
                if picture is None:
                    if frame is None and piece.take:
                        frame = next(self._frames(piece, [n]))
                    picture = self._develop(piece, jolts, n, frame, row["parts"]["fade"])
                    self.kept.put(name, picture)
                row["seconds"] = perf_counter() - began
                pictures.append(picture)
            done.append(self._code(part, pictures))
        return done

    def _frames(self, piece: polish.Piece, numbers: list[int]) -> Iterator[np.ndarray | None]:
        if not piece.take or not numbers:
            yield from [None] * len(numbers)
            return
        take, last, frame = self.sources[piece.take], None, None
        source = [piece.source_frame(n) for n in numbers]
        frames = take.read(list(dict.fromkeys(source)))
        for n in source:  # a slowed shot shows a picture more than once
            if n != last:
                frame, last = next(frames, None), n
                if frame is None:
                    raise media.ToolError(f"{piece.take} ended before source frame {n}")
            yield frame

    def _develop(self, piece: polish.Piece, jolts: list, n: int, frame: np.ndarray | None, dim: float) -> np.ndarray:
        if piece.take:
            light = polish.look_through(frame, piece, jolts, n, self.fps, self.size)
        else:
            with self.lock:
                cache = self.titles.setdefault(piece.start, {})
                light = polish.title_light(piece, self.size, n, self.fps, cache)
        with self.lock:
            grain = self.grain
        return polish.develop(light, piece.look, grain, piece.start + n, dim)

    def _code(self, part: Part, pictures: list[np.ndarray]) -> list[str]:
        """Write the part, decode it, and publish the file before the note that vouches for it."""
        with TemporaryDirectory(dir=self.folder, prefix=".part-") as folder:
            file = Path(folder) / f"{part.key}.mp4"
            with media.Writer(file, *self.size, self.fps, crf=self.crf, extra=self.codec) as film:
                for one in pictures:
                    film.write(one)
            hashes, _ = check(file, len(pictures), self.size, self.rate)
            note = file.with_suffix(".json")
            note.write_text(json.dumps(self.seal(part.key, media.file_hash(file), hashes)), encoding="utf-8")
            (self.folder / note.name).unlink(missing_ok=True)
            file.replace(self.folder / file.name)
            note.replace(self.folder / note.name)
        return hashes


def check(path: Path, frames: int, size: tuple, rate: Fraction, samples: int | None = None) -> tuple[list[str], int]:
    """Decode a file strictly, once: every picture, its place in time, and the sound. Hashes and coded samples."""
    info = json.loads(media.run(["ffprobe", "-v", "error", "-show_entries",
                                 "stream=index,codec_type,codec_name,width,height,avg_frame_rate,pix_fmt,color_space",
                                 "-of", "json", str(path)]).stdout)["streams"]
    kinds = [s["codec_type"] for s in info]
    if kinds != (["video"] if samples is None else ["video", "audio"]):
        raise media.ToolError(f"{path} holds {kinds or 'nothing'}")
    video = info[0]
    if ((video["codec_name"], video["width"], video["height"], video["pix_fmt"], video.get("color_space"))
            != ("h264", *size, "yuv420p", "bt709") or Fraction(video["avg_frame_rate"]) != rate):
        raise media.ToolError(f"{path} must be {size} at {rate} fps")
    done = media.run([*media.FFMPEG[:-1], "-xerror", "-err_detect", "explode", "-copyts", "-i", str(path), "-map", "0:v",
                      *(["-map", "0:a"] if samples is not None else []), "-fps_mode", "passthrough", "-enc_time_base:v",
                      "demux", "-f", "framehash", "-"])
    if done.stderr.strip():
        raise media.ToolError(f"{path}: a picture or sound in it is damaged")
    lines = done.stdout.decode().splitlines()
    base = {r[4]: Fraction(r.split(": ")[1]) for r in lines if r.startswith("#tb ")}
    rows = [[c.strip() for c in r.split(",")] for r in lines if r[:1].isdigit()]
    shown, heard = ([r for r in rows if r[0] == k] for k in "01")
    if len(shown) != frames:
        raise media.ToolError(f"{path} shows {len(shown)} pictures, not {frames}")
    for n, row in enumerate(shown):
        if int(row[2]) * base["0"] != n / rate or int(row[3]) * base["0"] != 1 / rate:
            raise media.ToolError(f"{path}: picture {n} is not on its place in time")
    coded = sum(int(r[3]) for r in heard)
    if samples is not None and (not heard or not samples <= coded < samples + 2048):
        raise media.ToolError(f"{path} has {coded} samples of sound, not {samples}")
    due = 0
    for row in heard:
        if int(row[2]) * base["1"] * sound.RATE != due:
            raise media.ToolError(f"{path}: the sound is not on its place in time from sample {due} on")
        due += int(row[3])
    return [r[-1] for r in shown], coded


# ------------------------------------------------------------------------------------------------
# The film
# ------------------------------------------------------------------------------------------------
def runs(parts: list[Part], jobs: int) -> list[list[Part]]:
    """Neighbours in one piece go to one worker, in as many groups as there are workers, so a take is entered rarely."""
    groups = []
    for part in parts:
        if groups and groups[-1][-1].piece is part.piece and groups[-1][-1].numbers.stop == part.numbers.start:
            groups[-1].append(part)
        else:
            groups.append([part])
    share = max(1, -(-sum(len(p.numbers) for p in parts) // (jobs * 2)))
    out = []
    for group in groups:
        now, many = [], 0
        for part in group:
            now.append(part)
            many += len(part.numbers)
            if many >= share:
                out.append(now)
                now, many = [], 0
        out += [now] if now else []
    return out


def code_sound(track: np.ndarray, level: dict, folder: Path, kept: reuse.Store, rows: list) -> tuple[dict, Path, Path]:
    """The levelled mix as it is and coded. The loudness is measured in the coded one, as in splice.give_sound."""
    began, wav, coded = perf_counter(), folder / "sound.wav", folder / "sound.m4a"
    encoder = media.run(["ffmpeg", "-version"]).stdout
    parts = {"mix": reuse.digest_array(track), "level": level, "encoder": reuse.digest(encoder)}
    names = [kept.name(f"levelled {kind}", parts) for kind in ("wav", "m4a")]
    (one, record, found), (two, _, _) = (kept.get(name) for name in names)
    if one is None or two is None:
        spare = 0.2
        for _ in range(4):
            levelled, _, _ = sound.level(track, level["lufs"], level["peak_db"] - spare)
            media.run([*media.FFMPEG, "-f", "f32le", "-ar", str(sound.RATE), "-ac", "2", "-i", "-", "-c:a",
                       "pcm_s24le", str(wav)], data=levelled.astype("<f4").tobytes())
            media.run([*media.FFMPEG, "-i", str(wav), "-c:a", "aac", "-b:a", "256k", str(coded)])
            lufs, peak = sound.loudness(sound.read(coded))
            if peak <= level["peak_db"]:
                break
            spare += peak - level["peak_db"] + 0.1
        record = {"lufs": round(lufs, 1), "peak_db": round(max(peak, -120.0), 1)}
        for name, file in zip(names, (wav, coded), strict=True):
            kept.put(name, np.frombuffer(file.read_bytes(), np.uint8), record)
        did = "made"
    else:
        wav.write_bytes(one.tobytes())
        coded.write_bytes(two.tobytes())
        did = "kept"
    rows.append({"at": "the whole mix, levelled", "did": did, "parts": parts, "found": found,
                 "seconds": perf_counter() - began})
    return record, wav, coded


def join(files: list[Path], lengths: list[int], rate: Fraction, coded: Path | None, film: Path, scale: int) -> None:
    """Lay the parts end to end and the sound under them, in one go and without coding."""
    lines, at, start = [], 0, 0
    for file, frames in zip(files, lengths, strict=True):
        at += frames
        end = round(at * 1_000_000 / rate)
        quoted = str(file.resolve()).replace("'", "'\\''")
        lines.append(f"file '{quoted}'\nduration {end - start}us\n")
        start = end
    listing = film.with_name("parts.txt")
    listing.write_text("".join(lines), encoding="utf-8")
    step = scale / rate
    if step.denominator != 1:
        raise media.ToolError(f"the clock of the file cannot show {rate} fps")
    stamps = f"setts=pts=round(PTS/{step})*{step}:dts=N*{step}:duration={step}"
    media.run([*media.FFMPEG, "-f", "concat", "-safe", "0", "-i", str(listing), *(["-i", str(coded)] if coded else []),
               "-map", "0:v", *(["-map", "1:a"] if coded else []), "-c", "copy", "-bsf:v", stamps,
               "-video_track_timescale", str(scale), "-metadata", "comment=AI-generated video", "-movflags",
               "+faststart", str(film)])


def tidy(room: Room, parts: list[Part], limit: int) -> dict:
    """Keep the folder within its limit: the parts of older films go first, then their pictures and sounds, then the
    pictures of this film, those far from every cut before the others, because a trim reaches them last. The
    parts of this film always stay."""
    now = {p.key for p in parts}
    old = sorted((f for f in room.folder.glob("*.mp4") if re.fullmatch("[0-9a-f]{64}", f.stem)
                  and f.stem not in now and not f.is_symlink() and f.is_file()),
                 key=lambda f: f.stat().st_mtime_ns)
    mine = sum(f.stat().st_size for f in room.folder.iterdir() if f.is_file())
    gone, size = 0, room.kept.size()
    while old and mine + size > limit:
        file = old.pop(0)
        if room.verified(file.stem) is None:
            continue
        note = file.with_suffix(".json")
        mine -= file.stat().st_size + note.stat().st_size
        note.unlink()
        file.unlink()
        gone += 1
    ends = [p.start for p in room.pieces[1:]] or [0]
    worth = {name: -min(abs(part.piece.start + n - end) for end in ends) + (1 << 29)
             for part in parts for n, name in zip(part.numbers, part.names, strict=True)}
    return {"parts": gone, "entries": room.kept.trim(max(0, limit - mine), worth) if mine + size > limit else 0}


def protect_inputs(room: Room, sources: Iterable[Path]) -> None:
    """Keep even a valid part used as a source outside the output cache."""
    folders = room.folder, room.kept.folder
    if any(folder.is_symlink() for folder in folders) or any(p.is_symlink() for p in room.kept.folder.glob("??")):
        raise media.ToolError("output cache directories must not be symlinks")
    roots = tuple(folder.resolve() for folder in folders)
    # Path.resolve can preserve different spellings of the same directory on macOS.
    # Check physical parents too, at most once per directory in this batch.
    existing = [root for root in roots if root.exists()]
    checked = set()
    for source in sources:
        path = source.resolve()
        if any(path.is_relative_to(root) for root in roots):
            raise media.ToolError(f"{source} is in the output cache: choose a separate output folder")
        for parent in path.parents:
            if parent in checked:
                break
            if parent.exists() and any(parent.samefile(root) for root in existing):
                raise media.ToolError(f"{source} is in the output cache: choose a separate output folder")
            checked.add(parent)


def make(path: Path, takes: Path, out: Path, *, jobs: int = 4, wav: bool = False, limit: int = 2_000_000_000) -> dict:
    """Make the film. The report has the same form as that of polish.polish with `keep`."""
    began = perf_counter()
    plan, pieces, size, fps, crf = polish.settings(path, jobs)
    sources = polish._sources(path, plan, pieces, takes)
    polish.find_all(plan, pieces, path.parent, takes)
    room = Room(plan, pieces, takes, out, size, fps, crf)
    protect_inputs(room, sources)
    # A new silent film or opting out can retire a formerly requested WAV.
    targets = [out / name for name in ("film.mp4", "report.json", "reuse.json", "sound.wav")]
    polish._protect(sources, targets)
    threads = cv2.getNumThreads()
    cv2.setNumThreads(1)  # the work is shared out by picture
    try:
        images = room.open(jobs)
        if images:
            sources.extend(images)
            polish._protect(sources, targets)
        parts = room.plan_parts()
        polish._protect(sources, [room.folder / f"{key}{end}" for key in dict.fromkeys(p.key for p in parts)
                                  for end in (".mp4", ".json")])
        room.folder.mkdir(parents=True, exist_ok=True)
        return _make(room, parts, path, jobs, wav, limit, began)
    finally:
        cv2.setNumThreads(threads)


def _discard(folder: Path) -> None:
    """Cleanup cannot undo a committed delivery or mask an earlier failure."""
    try:
        shutil.rmtree(folder)
    except (OSError, KeyboardInterrupt) as error:
        with suppress(OSError, ValueError):
            print(f"polish: cleanup incomplete in {folder} ({type(error).__name__})", file=sys.stderr)


@contextmanager
def _workspace(out: Path) -> Iterator[Path]:
    scratch = Path(mkdtemp(dir=out, prefix=".polish-"))
    try:
        yield scratch
    finally:
        _discard(scratch)


def _previous_wav(out: Path) -> bool:
    """Only handle a WAV that still matches our previous publication."""
    wav = out / "sound.wav"
    if not wav.exists():
        return False
    try:
        previous = json.loads((out / "reuse.json").read_text("utf-8"))
        if previous["wav_sha256"] == media.file_hash(wav):
            return True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise media.ToolError(f"cannot verify previous {wav}: move it aside or use a separate output folder")


def _publish(scratch: Path, out: Path, names: list[str], *, retire: tuple[str, ...] = ()) -> None:
    """Replace whole files on one filesystem. Roll back the set if any rename fails."""
    targets = [*retire, *names]
    polish._protect([], [out / name for name in targets])
    if any((scratch / name).is_symlink() or not (scratch / name).is_file() for name in names):
        raise media.ToolError("the delivery is incomplete")
    # No copying over a live file or a linked backup, even on ENOSPC. Keep recovery
    # links outside the scratch tree so a second failure during rollback cannot erase them.
    previous = Path(mkdtemp(dir=out, prefix=".previous-"))
    keep = False
    try:
        for name in targets:
            if (out / name).exists():
                (previous / name).hardlink_to(out / name)
        attempted = []
        try:
            for name in targets:
                attempted.append(name)
                if name in retire:
                    (out / name).unlink()
                else:
                    (scratch / name).replace(out / name)
            # All requested files are installed. Only housekeeping remains.
        except BaseException:
            keep = True
            failed = []
            for name in reversed(attempted):
                try:
                    if name in retire and (out / name).exists():
                        continue
                    if name not in retire and (scratch / name).exists():  # this rename did not happen
                        continue
                    if (previous / name).exists():
                        (previous / name).replace(out / name)
                    else:
                        (out / name).unlink(missing_ok=True)
                except OSError:
                    failed.append(name)
            if failed:
                raise media.ToolError(f"could not restore {failed}. Check the previous files in {previous}") from None
            keep = False
            raise
    finally:
        if not keep:
            _discard(previous)


def _make(room: Room, parts: list[Part], path: Path, jobs: int, wav: bool, limit: int, began: float) -> dict:
    pieces, out, kept = room.pieces, room.out, room.kept
    heard = []
    with _workspace(out) as scratch:
        with ThreadPoolExecutor(jobs + 1) as pool:
            # The sound does not wait for the pictures.
            loud = pool.submit(_sound, room, path, scratch, heard)
            shown = list(pool.map(room.ready, parts))
            missing = [p for p, one in zip(parts, shown, strict=True) if one is None]
            fresh = {}
            groups = runs(missing, jobs)
            for group, hashes in zip(groups, pool.map(room.make, groups), strict=True):
                fresh |= {p.key: h for p, h in zip(group, hashes, strict=True)}
            report_sound = loud.result()
        expected = [h for p, one in zip(parts, shown, strict=True) for h in (one if one is not None else fresh[p.key])]
        film, coded = scratch / "film.mp4", scratch / "sound.m4a"
        coded = coded if coded.exists() else None
        scale = int(room.codec[-1])
        if scale % room.rate.numerator:
            scale = room.rate.numerator
        join([room.folder / f"{p.key}.mp4" for p in parts], [len(p.numbers) for p in parts], room.rate, coded, film, scale)
        frames = len(expected)
        samples = round(frames / room.fps * sound.RATE) if coded else None
        # This one decode vouches for the parts, their order, the clock and the sound in the file that is handed out.
        if check(film, frames, room.size, room.rate, samples)[0] != expected:
            raise media.ToolError("finished pictures differ from the selected parts")
        room.verify_sources(jobs)
        drawn = [{"seconds": 0, "did": "in kept pieces", **row} for p in parts for row in p.rows]
        gone = tidy(room, parts, limit)
        told = polish._reuse_report(out / "reuse.json", drawn, heard, kept)
        report = {"seconds": frames / room.fps, "pieces": len(pieces), "size": room.size, **report_sound, "reuse": {
            "pictures": reuse.summary(drawn), "sound": reuse.summary(heard),
            "picture_seconds": round(sum(r["seconds"] for r in drawn), 2),
            "parts": {"made": len(missing), "kept": len(parts) - len(missing)},
            "coded_again": sum(len(p.numbers) for p in missing),
            "store_bytes": told["bytes"], "part_bytes": sum(f.stat().st_size for f in room.folder.iterdir() if f.is_file()),
            "removed": gone, "not_kept_for_lack_of_room": kept.full, "run_seconds": round(perf_counter() - began, 2)}}
        previous_wav = _previous_wav(out)
        files = ["sound.wav"] if wav and coded else []
        if files:
            told["wav_sha256"] = media.file_hash(scratch / "sound.wav")
        (scratch / "reuse.json").write_text(json.dumps(told), encoding="utf-8")
        (scratch / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        _publish(scratch, out, [*files, "film.mp4", "reuse.json", "report.json"],
                 retire=("sound.wav",) if previous_wav and not files else ())
    return report


def _sound(room: Room, path: Path, scratch: Path, heard: list) -> dict:
    if not (room.plan.get("sound") or any(p.take and p.own is not None for p in room.pieces)):
        return {}
    track, notes = polish.mix(room.plan, room.pieces, path.parent, room.takes, room.kept, heard)
    record, _, _ = code_sound(track, {**polish.LOUDNESS, **room.plan.get("loudness", {})}, scratch, room.kept, heard)
    return {"layers": notes, "sound": record}
