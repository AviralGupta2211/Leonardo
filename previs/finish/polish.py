"""The finishing pass: what a finishing house does with takes that are good on their own.

    python previs/finish/polish.py previs/films/signal-2/polish.json --takes takes --out film
    python previs/finish/polish.py polish.json --takes takes --out film --still 2.5,13.6

splice.py lays whole shots end to end and leaves them alone. This cuts a film out of pieces of takes
and makes them belong together: one size, one exposure, a camera that somebody holds and that shakes
when something heavy happens, light that spills in the lens, rain in front of it, grain over it all,
and a sound track in layers. A shot can be used twice, and a take can give two shots.

    {"format": "previs-polish/1", "size": [2352, 1008], "fps": 24,
     "look": {"bloom": 0.05, "grain": 0.016},
     "pieces": [
       {"take": "s1.mp4", "from": 0, "frames": 48, "view": [[1.04, 0.5, 0.5], [1.08, 0.5, 0.48]]},
       {"take": "s5.mp4", "from": 8, "frames": 60, "hand": 1, "ev": 0.2},
       {"title": "SIGNAL", "note": "AI-generated video", "frames": 60}],
     "jolts": [{"at": 13.5, "size": 8}],
     "sound": [{"file": "music.wav", "at": 0, "gain": [[0, -9], [16, -5]], "until": 32}]}

Everything is worked out in light, not in the numbers of the file, because that is where blur, glow
and exposure add up as they do in a lens. Every piece is a file of its own, made again only when
something in it changed, so trying another cut takes seconds.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, fields, replace
from multiprocessing import get_context
from pathlib import Path

import cv2
import media
import numpy as np
import sound
import splice
from PIL import Image, ImageDraw, ImageFont

VERSION = 2  # part of every piece's name: count it up when the picture comes out different
CODEC = ["-g", "48", "-sc_threshold", "0", "-x264-params", "open-gop=0", "-video_track_timescale", "24000"]
SPARE = 0.85  # how much light a white in the file is taken to have lost to the camera's limit
LUMA = np.float32([0.2126, 0.7152, 0.0722])
OCTAVES = ((0.35, 1.0), (0.8, 0.55), (1.7, 0.22), (3.6, 0.08))  # a calm hand: slow, with a little tremor
LOUDNESS = {"lufs": -14.0, "peak_db": -1.0}


@dataclass
class Look:
    """The lens and the film stock, the same for every piece unless the piece says otherwise."""

    ev: float = 0.0  # exposure in stops
    warm: float = 0.0  # towards amber above 0, towards blue below, about -1 to 1
    contrast: float = 1.0
    saturation: float = 1.0
    black: float = 0.0  # light taken off everywhere, so that a grey night gets a black again
    bloom: float = 0.05  # share of the light that the lens scatters over the picture
    halation: float = 0.10  # red edge that bright light burns into film
    vignette: float = 0.12  # stops lost in the corners, about
    soft: float = 0.35  # how far the corners lose their sharpness
    fringe: float = 0.5  # colour edges towards the corners, in thousandths of the picture
    grain: float = 0.016  # of full scale, strongest in the middle tones
    rain: float = 0.0  # streaks close to the lens, lit by what is behind them
    wind: float = 8.0  # degrees that the rain leans, positive to the right as it falls


@dataclass
class Piece:
    """A stretch of one take, or a title, and how the camera looks at it."""

    frames: int
    take: str = ""
    first: int = 0  # the frame of the take where the piece begins
    speed: float = 1.0  # 2 shows every second frame, for a take that moves too slowly
    view: list = field(default_factory=lambda: [[1.04, 0.5, 0.5]])  # zoom and centre, moving to the next
    hand: float = 0.0  # 1 is a camera on the shoulder, 0 a tripod
    rumble: float = 0.0  # 1 is a camera bolted to a running engine
    fade: list = field(default_factory=lambda: [0, 0])  # frames from black and to black
    look: Look = field(default_factory=Look)
    own: float | dict | None = None  # the take's own sound: its gain in dB, or all settings of a layer
    title: str = ""
    note: str = ""  # a small line under the title
    font: str = ""  # a font file for both, or whatever light sans serif is installed
    weight: int = 0  # for a font file that holds several weights
    start: int = 0  # the frame of the film where it begins: worked out, never given


# ------------------------------------------------------------------------------------------------
# The plan
# ------------------------------------------------------------------------------------------------
def read_plan(path: Path) -> tuple[dict, list[Piece]]:
    """The plan and its pieces. A mistyped setting is an error, or it would look as if it worked."""
    plan = json.loads(path.read_text(encoding="utf-8"))
    known = {"format", "film", "size", "fps", "look", "pieces", "jolts", "sound", "loudness", "crf", "note"}
    if plan.get("format") != "previs-polish/1":
        raise media.ToolError(f'{path} does not say "format": "previs-polish/1"')
    if set(plan) - known:
        raise media.ToolError(f"{path}: no such setting: {', '.join(sorted(set(plan) - known))}")
    looks = {f.name for f in fields(Look)}
    own = {f.name for f in fields(Piece)} - {"look", "start", "first"} | {"from"} | looks
    pieces, at = [], 0
    for n, given in enumerate(plan["pieces"], 1):
        if set(given) - own:
            raise media.ToolError(f"piece {n}: no such setting: {', '.join(sorted(set(given) - own))}")
        if bool(given.get("take")) == bool(given.get("title")):
            raise media.ToolError(f"piece {n} needs either a take or a title")
        base = {**plan.get("look", {}), **{k: given[k] for k in given if k in looks}}
        rest = {k: v for k, v in given.items() if k not in looks and k != "from"}
        if given.get("font"):
            rest["font"] = str(path.parent / given["font"])
        pieces.append(Piece(first=given.get("from", 0), look=Look(**base), start=at, **rest))
        at += given["frames"]
    return plan, pieces


def find_all(plan: dict, pieces: list[Piece], base: Path, takes: Path) -> None:
    """Say which files are missing before an hour of drawing, not after it."""
    wanted = [takes / p.take for p in pieces if p.take] + [Path(p.font) for p in pieces if p.font]
    for given in plan.get("sound", []):
        wanted += [base / given["file"]] if "file" in given else []
        wanted += [takes / given["take"]] if "take" in given else []
    missing = sorted({str(f) for f in wanted if not f.is_file()})
    if missing:
        raise media.ToolError(f"no such file: {', '.join(missing)}")


# ------------------------------------------------------------------------------------------------
# Light
# ------------------------------------------------------------------------------------------------
_CODE = np.linspace(0, 1, 65536)
_LIGHT = np.where(_CODE <= 0.04045, _CODE / 12.92, ((_CODE + 0.055) / 1.055) ** 2.4).astype(np.float32)
_ROOT = _CODE ** 2  # the way back is looked up by the root, which spends its steps on the darks
_BACK = np.where(_ROOT <= 0.0031308, _ROOT * 12.92, 1.055 * _ROOT ** (1 / 2.4) - 0.055).astype(np.float32)


def to_light(code: np.ndarray) -> np.ndarray:
    """File values from 0 to 1 as light."""
    return _LIGHT[(np.clip(code, 0, 1) * 65535 + 0.5).astype(np.uint16)]


def to_code(light: np.ndarray) -> np.ndarray:
    return _BACK[(cv2.sqrt(np.clip(light, 0, 1)) * 65535 + 0.5).astype(np.uint16)]


def luma(light: np.ndarray) -> np.ndarray:
    return cv2.transform(light, LUMA[None])


def open_up(light: np.ndarray) -> np.ndarray:
    """Give back what a camera clips: white becomes several times white, so it has something to spill."""
    y = np.minimum(luma(light), 1)
    return light * (1 / (1 - SPARE * y * y))[..., None]


def close_down(light: np.ndarray) -> np.ndarray:
    """The way back. A colour that is too bright for the file gives up colour, not its hue."""
    y = np.maximum(luma(light), 1e-6)
    scale = 2 / (1 + cv2.sqrt(1 + 4 * SPARE * y * y))  # written so that near black nothing is rounded away
    out = light * scale[..., None]
    top = out.max(2)
    over = top > 1
    if over.any():
        c, t = out[over], top[over][:, None]
        grey = np.minimum(c @ LUMA, 1)[:, None]
        pale = grey + (c - grey) * np.clip((1 - grey) / np.maximum(t - grey, 1e-4), 0, 1)
        out[over] = 0.55 * c / t + 0.45 * pale
    return out


# ------------------------------------------------------------------------------------------------
# The camera
# ------------------------------------------------------------------------------------------------
def wander(seed: int, time: np.ndarray | float, octaves: tuple = OCTAVES) -> np.ndarray:
    """A smooth random path about 1 in size, the same for the same seed."""
    rng = np.random.default_rng(seed)
    out = np.zeros_like(np.asarray(time, np.float64))
    for hz, size in octaves:
        for part in (0.83, 1.0, 1.21):  # three close pitches beat against each other and never repeat
            out = out + size / 3 * np.sin(2 * np.pi * (hz * part * np.asarray(time) + rng.random())) * 1.4
    return out


def shaken(piece: Piece, jolts: list[dict], second: float) -> np.ndarray:
    """How far the camera is off its mark at a moment: right, down (shares of the width), turned (degrees)."""
    off = np.zeros(3)
    if piece.hand:
        seed = 100 + piece.start  # every shot is held anew
        off += piece.hand * np.array([wander(seed, second) * 0.0030, wander(seed + 1, second) * 0.0026,
                                      wander(seed + 2, second) * 0.11])
    if piece.rumble:
        fast = ((9.0, 1.0), (14.0, 0.7), (19.0, 0.4))
        off += piece.rumble * np.array([wander(7, second, fast) * 0.0010, wander(8, second, fast) * 0.0016,
                                        wander(9, second, fast) * 0.05])
    for k, jolt in enumerate(jolts):
        late = second - jolt["at"]
        if late < 0:
            continue
        hz, dies = jolt.get("hz", 9.0), jolt.get("fade", 0.14)
        push = jolt["size"] / 1000 * np.exp(-late / dies)
        ring = 2 * np.pi * hz * late
        side = 1 if k % 2 else -1
        off += push * np.array([0.55 * side * np.sin(ring * 0.83), np.sin(ring), 14 * side * np.sin(ring * 0.71)])
    return off


def camera(piece: Piece, jolts: list[dict], n: float, fps: float, take: tuple, size: tuple) -> np.ndarray:
    """The matrix that puts frame `n` of a piece on the screen: from screen pixels to take pixels."""
    keys = np.float64(piece.view)
    where = 0.0 if len(keys) == 1 else (n / max(1, piece.frames - 1)) * (len(keys) - 1)
    a = min(int(where), len(keys) - 1)
    b, t = min(a + 1, len(keys) - 1), where - a
    zoom, u, v = keys[a] * (1 - t) + keys[b] * t
    (tw, th), (w, h) = take, size
    scale = min(tw / w, th / h) / zoom
    right, down, turn = shaken(piece, jolts, (piece.start + n) / fps)
    cos, sin = np.cos(np.radians(turn)) * scale, np.sin(np.radians(turn)) * scale
    # keep the frame inside the take, whatever the plan asks for
    half_w, half_h = (w * abs(cos) + h * abs(sin)) / 2, (h * abs(cos) + w * abs(sin)) / 2
    x = np.clip(u * tw + right * tw, min(half_w, tw / 2), max(tw - half_w, tw / 2))
    y = np.clip(v * th + down * tw, min(half_h, th / 2), max(th - half_h, th / 2))
    return np.float64([[cos, -sin, x - cos * w / 2 + sin * h / 2], [sin, cos, y - sin * w / 2 - cos * h / 2]])


def look_through(frame: np.ndarray, piece: Piece, jolts: list[dict], n: int, fps: float, size: tuple) -> np.ndarray:
    """One frame of the take through the moving camera, as light. A fast shake blurs, as in a shutter."""
    take = (frame.shape[1], frame.shape[0])
    ends = [camera(piece, jolts, n + d, fps, take, size)[:, 2] for d in (-0.25, 0.25)]
    many = int(np.clip(np.ceil(np.abs(ends[1] - ends[0]).max() / 2.5), 1, 9))
    code = frame.astype(np.float32) / 255
    out = 0
    for k in range(many):
        at = 0.0 if many == 1 else ((k + 0.5) / many - 0.5) * 0.5
        matrix = camera(piece, jolts, n + at, fps, take, size)
        planes = []
        for channel, side in zip(cv2.split(code), (1, 0, -1), strict=True):
            m = matrix
            if piece.look.fringe:  # red and blue are not quite the same size behind a lens
                grow = 1 + side * piece.look.fringe / 1000
                middle = matrix @ np.array([size[0] / 2, size[1] / 2, 1])
                m = np.hstack([matrix[:, :2] * grow, (middle + (matrix[:, 2] - middle) * grow)[:, None]])
            planes.append(cv2.warpAffine(channel, m, size, flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
                                         borderMode=cv2.BORDER_REFLECT_101))
        out = out + to_light(cv2.merge(planes)) / many
    return out


# ------------------------------------------------------------------------------------------------
# The laboratory
# ------------------------------------------------------------------------------------------------
def grade(light: np.ndarray, look: Look) -> np.ndarray:
    gain = 2.0 ** look.ev * np.float32([1 + 0.10 * look.warm, 1, 1 - 0.12 * look.warm])
    out = light * gain
    if look.black:
        out = np.maximum(out - look.black, 0) * (1 / (1 - look.black))
    if look.contrast != 1 or look.saturation != 1:
        y = np.maximum(luma(out), 1e-6)[..., None]
        out = np.maximum(y + (out - y) * look.saturation, 0)
        if look.contrast != 1:
            out = out * cv2.pow(np.minimum(y[..., 0] / 0.05, 60), look.contrast - 1)[..., None]
    return out


def glow(light: np.ndarray, look: Look) -> tuple[np.ndarray, np.ndarray]:
    """The picture with the light that the lens and the film scatter, and that scattered light itself."""
    h, w = light.shape[:2]
    small = cv2.resize(light, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    tiny = cv2.resize(small, (w // 16, h // 16), interpolation=cv2.INTER_AREA)
    near = cv2.GaussianBlur(small, (0, 0), w / 640)
    wide = cv2.GaussianBlur(tiny, (0, 0), w / 640)
    far = cv2.GaussianBlur(tiny, (0, 0), w / 160)
    up = {"dsize": (w, h), "interpolation": cv2.INTER_LINEAR}
    air = cv2.resize(0.45 * wide + 0.55 * far, (w // 4, h // 4), interpolation=cv2.INTER_CUBIC)
    spill = 0.45 * near + 0.55 * air
    out = light * (1 - look.bloom) + cv2.resize(np.maximum(spill, 0) * look.bloom, **up)
    if look.halation:
        burnt = np.maximum(luma(small) - 0.8, 0)
        ring = cv2.GaussianBlur(burnt, (0, 0), w / 900)
        out += cv2.resize(ring, **up)[..., None] * (look.halation * np.float32([1, 0.22, 0.04]))
    return out, np.maximum(air, 0)


def corners(light: np.ndarray, look: Look) -> np.ndarray:
    h, w = light.shape[:2]
    x, y = np.linspace(-1, 1, w, dtype=np.float32), np.linspace(-1, 1, h, dtype=np.float32)
    far = (x[None] ** 2 + (y[:, None] * h / w) ** 2) / (1 + (h / w) ** 2)  # 0 in the middle, 1 in the corners
    if look.soft:
        mask = (np.clip((far - 0.25) / 0.75, 0, 1) * look.soft)[..., None]
        light = light + (cv2.GaussianBlur(light, (0, 0), w / 1300) - light) * mask
    return light * (2.0 ** (-look.vignette * 2 * far * far))[..., None] if look.vignette else light


def rain(light: np.ndarray, lit: np.ndarray, look: Look, frame: int) -> np.ndarray:
    """Drops that fall close to the lens. They have no light of their own: they show what is behind them."""
    h, w = light.shape[:2]
    rng = np.random.default_rng(90210 + frame)
    sheet = np.zeros((h // 2, w // 2), np.float32)
    lean = np.tan(np.radians(look.wind))
    for _ in range(int(150 * look.rain)):
        near = rng.random() ** 2.2
        long = (0.05 + 0.22 * near) * h / 2
        x, y = rng.random() * w * 0.6 - w * 0.05, rng.random() * (h / 2 + long) - long
        lay = np.zeros(1, np.float32)
        lay[0] = (0.35 + 0.65 * rng.random()) * (1 - 0.6 * near)
        start, end = (int(x * 16), int(y * 16)), (int((x + lean * long) * 16), int((y + long) * 16))
        cv2.line(sheet, start, end, float(lay[0]), 1 + int(2.4 * near), cv2.LINE_AA, 4)
    sheet = cv2.GaussianBlur(sheet, (0, 0), 0.9)
    colour = cv2.resize(lit, (w, h), interpolation=cv2.INTER_LINEAR)
    streaks = cv2.resize(sheet, (w, h), interpolation=cv2.INTER_LINEAR)[..., None]
    return light + colour * (streaks * 0.55 * min(1, look.rain))


class Grain:
    """Film grain: a few sheets of noise, laid down somewhere else on every frame."""

    def __init__(self, size: tuple[int, int]) -> None:
        rng = np.random.default_rng(4242)
        self.size, self.sheets = size, []
        for _ in range(5):
            one = rng.standard_normal((size[1] + 97, size[0] + 97), np.float32)
            one = cv2.GaussianBlur(one, (0, 0), 0.62)
            tint = cv2.GaussianBlur(rng.standard_normal((size[1] + 97, size[0] + 97, 3), np.float32), (0, 0), 0.9)
            mixed = one[..., None] / one.std() + 0.35 * tint / tint.std()
            self.sheets.append(mixed.astype(np.float32))

    def lay(self, code: np.ndarray, amount: float, frame: int) -> np.ndarray:
        rng = np.random.default_rng(frame)
        x, y = rng.integers(0, 97, 2)
        sheet = self.sheets[int(rng.integers(len(self.sheets)))][y:y + self.size[1], x:x + self.size[0]]
        if rng.random() < 0.5:
            sheet = sheet[:, ::-1]
        y = np.clip(code @ LUMA, 0, 1)
        strong = (0.30 + 2.1 * np.sqrt(y) * (1 - y) ** 1.3) * amount
        return code + sheet * strong[..., None]


def develop(light: np.ndarray, look: Look, grain: Grain, frame: int, dim: float = 1.0) -> np.ndarray:
    """Light in front of the lens becomes a frame of the film, 8 bit."""
    light = grade(open_up(light), look)
    light, lit = glow(light, look)
    if look.rain:
        light = rain(light, lit, look, frame)
    code = to_code(close_down(corners(light, look)) * dim)
    if look.grain:
        code = grain.lay(code, look.grain, frame)
    return np.clip(code * 255 + 0.5, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------------------------------------
# The title
# ------------------------------------------------------------------------------------------------
def _font(piece: Piece, size: int) -> ImageFont.FreeTypeFont:
    if piece.font:
        font = ImageFont.truetype(piece.font, size)
        if piece.weight:
            font.set_variation_by_axes([piece.weight])
        return font
    for name in ("Metropolis:light", "Montserrat:light", "Inter:light", "DejaVu Sans"):
        found = media.run(["fc-match", "-f", "%{family}|%{file}", name]).stdout.decode().split("|")
        if name.split(":")[0].lower() in found[0].lower():
            return ImageFont.truetype(found[1], size)
    return ImageFont.load_default(size)


def _written(piece: Piece, text: str, size: tuple, tall: float, apart: float, y: float) -> np.ndarray:
    """Letters set apart from each other, centred, as a mask from 0 to 1."""
    w, h = size
    sheet = Image.new("L", (w * 2, h * 2))
    draw, font = ImageDraw.Draw(sheet), _font(piece, round(tall * h * 2 / 0.7))
    gap = apart * tall * h * 2
    wide = [draw.textlength(c, font=font) for c in text]
    x = w - (sum(wide) + gap * (len(text) - 1)) / 2
    for c, step in zip(text, wide, strict=True):
        draw.text((x, y * h * 2), c, 255, font=font, anchor="ls")
        x += step + gap
    return np.asarray(sheet.resize(size, Image.Resampling.LANCZOS), np.float32) / 255


def title_light(piece: Piece, size: tuple[int, int], n: int, fps: float, cache: dict) -> np.ndarray:
    """White letters on black, first found by the light of a red lamp that swings out in front of them."""
    if "title" not in cache:
        cache["title"] = _written(piece, piece.title, size, 0.085, 0.95, 0.535)
        cache["note"] = _written(piece, piece.note, size, 0.019, 0.35, 0.66) if piece.note else 0
    second = n / fps
    lamp = 0.5 + 0.30 * np.cos(2 * np.pi * 0.42 * second + 2.6) * np.exp(-second / 1.1)
    x = np.linspace(0, 1, size[0], dtype=np.float32)
    red = np.exp(-((x - lamp) / 0.13) ** 2)[None, :, None] * np.float32([1.0, 0.05, 0.03]) * 0.8
    rise = float(np.clip((second - 0.35) / 1.0, 0, 1)) ** 2
    lit = red * float(np.clip(second / 0.25, 0, 1)) * (1 - 0.75 * rise) + rise * np.float32([0.72, 0.70, 0.66])
    words = cache["title"][..., None] * lit
    return words + (np.asarray(cache["note"])[..., None] if piece.note else 0) * 0.16 * rise


# ------------------------------------------------------------------------------------------------
# The pieces
# ------------------------------------------------------------------------------------------------
def pictures(piece: Piece, jolts: list[dict], takes: Path, size: tuple, fps: float, only: set | None = None):
    """The finished frames of a piece, as (number in the piece, picture)."""
    grain, cache = Grain(size), {}
    wanted = [piece.first + round(n * piece.speed) for n in range(piece.frames)]
    frames, frame, at = None, None, -1
    if piece.take:
        clip = media.probe(takes / piece.take)
        if wanted[-1] >= clip.frames:
            raise media.ToolError(f"{piece.take} has {clip.frames} frames and the piece needs {wanted[-1] + 1}")
        frames = media.read_frames(takes / piece.take)
    for n in range(piece.frames):
        while frames and at < wanted[n]:
            frame, at = next(frames), at + 1
        if only is not None and n not in only:
            continue
        light = look_through(frame, piece, jolts, n, fps, size) if piece.take else \
            title_light(piece, size, n, fps, cache)
        rise, fall = piece.fade
        dim = min(1.0, (n + 1) / (rise + 1) if rise else 1.0, (piece.frames - n) / (fall + 1) if fall else 1.0)
        yield n, develop(light, piece.look, grain, piece.start + n, dim * dim * (3 - 2 * dim))


def near(piece: Piece, jolts: list[dict], fps: float) -> list[dict]:
    """The jolts that this piece can still feel."""
    first, last = piece.start / fps, (piece.start + piece.frames) / fps
    return [j for j in jolts if first - 1.2 < j["at"] < last]


def make_piece(piece: Piece, jolts: list[dict], takes: Path, out: Path, size: tuple, fps: float, crf: int) -> Path:
    cv2.setNumThreads(1)
    recipe = [VERSION, repr(replace(piece, own=None)), near(piece, jolts, fps), size, fps, crf,
              media.file_hash(takes / piece.take) if piece.take else ""]
    name = hashlib.sha256(json.dumps(recipe).encode()).hexdigest()[:12]
    target = out / "pieces" / f"{name}.mp4"
    if not target.is_file():
        part = target.with_suffix(".part.mp4")
        with media.Writer(part, *size, fps, crf=crf, extra=CODEC) as film:
            for _, picture in pictures(piece, near(piece, jolts, fps), takes, size, fps):
                film.write(picture)
        part.rename(target)
    return target


# ------------------------------------------------------------------------------------------------
# The sound
# ------------------------------------------------------------------------------------------------
def curve(points: float | list, times: np.ndarray) -> np.ndarray:
    """A setting over time: one number, or [[second, value], ...] with straight lines between."""
    if not isinstance(points, list):
        return np.full(len(times), float(points))
    at, value = np.float64(points).T
    return np.interp(times, at, value)


def shaped(part: np.ndarray, low: float = 0, high: float = 0) -> np.ndarray:
    """Take away what is deeper than `high` or higher than `low`, both in hertz, 12 dB an octave."""
    if not (low or high) or not len(part):
        return part
    size = 1 << int(np.ceil(np.log2(len(part) + sound.RATE // 4)))
    f = np.fft.rfftfreq(size, 1 / sound.RATE)
    keep = np.ones(len(f))
    if low:
        keep /= 1 + (f / low) ** 2
    if high:
        keep *= (f / high) ** 2 / (1 + (f / high) ** 2)
    return np.fft.irfft(np.fft.rfft(part, size, axis=0) * keep[:, None], size, axis=0)[:len(part)].astype(np.float32)


def valley(part: np.ndarray, amount: float, seconds: float, seed: int = 3) -> np.ndarray:
    """The echo of a wide dark valley: soft, late, without highs. Longer than what goes in."""
    n = round(seconds * sound.RATE)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / sound.RATE
    tail = rng.standard_normal((n, 2)) * (np.exp(-6.9 * t / seconds) * np.minimum(1, t / 0.03))[:, None]
    tail = shaped(tail.astype(np.float32), low=2600, high=140)
    tail /= np.sqrt((tail ** 2).sum(0))
    size = 1 << int(np.ceil(np.log2(len(part) + n)))
    wet = np.fft.irfft(np.fft.rfft(part, size, axis=0) * np.fft.rfft(tail, size, axis=0), size, axis=0)[:len(part) + n]
    out = np.zeros((len(part) + n, 2), np.float32)
    out[:len(part)] = part
    return out + (wet * amount).astype(np.float32)


LAYER = {"file", "take", "at", "from", "until", "gain", "fade", "low", "high", "pan", "echo", "echo_seconds",
         "speed", "note"}


def layer(given: dict, base: Path, takes: Path, samples: int) -> np.ndarray:
    """One sound of the film in its place, as long as the film: a file, or the sound of a take."""
    name = given.get("file") or given.get("take")
    if not name or set(given) - LAYER:
        raise media.ToolError(f"sound {name}: no such setting: {', '.join(sorted(set(given) - LAYER)) or 'no file'}")
    rate = sound.RATE
    raw = sound.read(base / name if given.get("file") else takes / name)
    if given.get("speed", 1) != 1:  # like a tape: slower is also deeper
        steps = np.arange(0, len(raw) - 1, given["speed"])
        raw = np.stack([np.interp(steps, np.arange(len(raw)), raw[:, c]) for c in (0, 1)], 1).astype(np.float32)
    at, skip = round(given.get("at", 0) * rate), round(given.get("from", 0) * rate)
    end = round(given["until"] * rate) if "until" in given else samples
    part = raw[skip:skip + max(0, min(end, samples) - at)].copy()
    if not len(part):
        raise media.ToolError(f"sound {name} at {given.get('at', 0)} s: nothing of it is in the film")
    part = shaped(part, given.get("low", 0), given.get("high", 0))
    times = np.arange(len(part)) / rate + at / rate
    part *= (10 ** (curve(given.get("gain", 0), times) / 20)).astype(np.float32)[:, None]
    side = curve(given.get("pan", 0), times)
    part *= np.stack([np.cos((side + 1) * np.pi / 4), np.sin((side + 1) * np.pi / 4)], 1).astype(np.float32) * 2 ** 0.5
    part = sound.fade(part, *given.get("fade", [0.01, 0.05]))
    if given.get("echo"):
        part = valley(part, given["echo"], given.get("echo_seconds", 2.2))
    out = np.zeros((samples, 2), np.float32)
    room = min(len(part), samples - at)
    out[at:at + room] = part[:room]
    return out


def own_sounds(pieces: list[Piece], fps: float) -> list[dict]:
    """The sound that came with each take, in time with its picture.

    `lead` lets it begin before the picture and `carry` lets it run on under the next one, in seconds.
    Sound that crosses a cut is what makes two shots one place.
    """
    layers = []
    for piece in pieces:
        if piece.own is None or not piece.take:
            continue
        given = dict(piece.own) if isinstance(piece.own, dict) else {"gain": piece.own}
        lead = min(given.pop("lead", 0), piece.start / fps, piece.first / fps)
        carry = given.pop("carry", 0)
        begin, end = piece.start / fps - max(lead, 0.02), (piece.start + piece.frames) / fps + max(carry, 0.02)
        skip = piece.first / fps - max(lead, 0.02)
        begin, skip = (begin, skip) if min(begin, skip) >= 0 else (begin + 0.02, skip + 0.02)
        layers.append({"take": piece.take, "at": begin, "from": skip, "until": end,
                       "fade": [max(lead, 0.04), max(carry, 0.04)], **given})
    return layers


def mix(plan: dict, pieces: list[Piece], base: Path, takes: Path) -> tuple[np.ndarray, list[dict]]:
    """All layers together, and how loud each of them is where it can be heard."""
    fps = float(plan.get("fps", 24))
    samples = round(sum(p.frames for p in pieces) / fps * sound.RATE)
    out, notes = np.zeros((samples, 2), np.float32), []
    for given in [*own_sounds(pieces, fps), *plan.get("sound", [])]:
        one = layer(given, base, takes, samples)
        loud = np.abs(one).max(1)
        notes.append({"sound": given.get("file") or given.get("take"), "at": given.get("at", 0),
                      "rms_db": round(sound.rms_db(one[loud > 1e-3]), 1),
                      "peak_db": round(float(20 * np.log10(loud.max() + 1e-6)), 1)})
        out += one
    return out, notes


# ------------------------------------------------------------------------------------------------
# The film
# ------------------------------------------------------------------------------------------------
def polish(path: Path, takes: Path, out: Path, *, jobs: int = 4, only: set[int] | None = None) -> dict:
    plan, pieces = read_plan(path)
    size, fps, crf = tuple(plan.get("size", [1920, 822])), float(plan.get("fps", 24)), int(plan.get("crf", 16))
    find_all(plan, pieces, path.parent, takes)
    (out / "pieces").mkdir(parents=True, exist_ok=True)
    chosen = [p for n, p in enumerate(pieces, 1) if not only or n in only]
    work = [(p, plan.get("jolts", []), takes, out, size, fps, crf) for p in chosen]
    # fresh processes: a copy of one in which OpenCV has already used its threads can hang for ever
    with ProcessPoolExecutor(jobs, mp_context=get_context("spawn")) as pool:
        files = [f.result() for f in [pool.submit(make_piece, *w) for w in work]]
    silent = out / "silent.mp4"
    splice.join(files, silent)
    report = {"seconds": sum(p.frames for p in chosen) / fps, "pieces": len(chosen), "size": size}
    film = out / "film.mp4"
    if plan.get("sound") and not only:
        track, notes = mix(plan, pieces, path.parent, takes)
        report["layers"] = notes
        level = {**LOUDNESS, **plan.get("loudness", {})}
        report["sound"] = splice.give_sound(track, silent, film, level, "AI-generated video")
    else:
        silent.replace(film)
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def stills(path: Path, takes: Path, out: Path, seconds: list[float], columns: int = 1) -> Path:
    """Single finished frames on one sheet: how to try a look without making the film."""
    plan, pieces = read_plan(path)
    find_all(plan, pieces, path.parent, takes)
    width = 1920 // columns
    size, fps = tuple(plan.get("size", [1920, 822])), float(plan.get("fps", 24))
    found = []
    for second in seconds:
        n = int(second * fps + 1e-6)
        piece = next(p for p in pieces if p.start <= n < p.start + p.frames)
        for _, picture in pictures(piece, near(piece, plan.get("jolts", []), fps), takes, size, fps, {n - piece.start}):
            found.append(cv2.resize(picture, (width, round(width * size[1] / size[0])), interpolation=cv2.INTER_AREA))
    out.mkdir(parents=True, exist_ok=True)
    rows = [np.hstack(found[k:k + columns]) for k in range(0, len(found) - len(found) % columns, columns)]
    Image.fromarray(np.vstack(rows)).save(out / "stills.jpg", quality=90)
    return out / "stills.jpg"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("plan", type=Path)
    parser.add_argument("--takes", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--only", help="piece numbers, such as 3,4: a silent film of just these")
    parser.add_argument("--still", help="seconds, such as 2.5,13.6: only these frames, as one picture")
    parser.add_argument("--columns", type=int, default=1, help="how many stills stand side by side")
    args = parser.parse_args(argv)
    try:
        if args.still:
            moments = [float(s) for s in args.still.split(",")]
            print(stills(args.plan, args.takes, args.out, moments, args.columns))
        else:
            only = {int(n) for n in args.only.split(",")} if args.only else None
            print(json.dumps(polish(args.plan, args.takes, args.out, jobs=args.jobs, only=only), indent=1))
    except media.ToolError as error:
        print(f"polish: {error}", file=sys.stderr)
        return media.EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())
