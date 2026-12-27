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

In a previs-polish/2 plan the camera belongs to the shot, not to the piece, and a trim leaves it alone: see
camera.py, and recut.py for the trims.

Everything is worked out in light, not in the numbers of the file, because that is where blur, glow
and exposure add up as they do in a lens. Every piece is a file of its own, made again only when
something in it changed, so trying another cut takes seconds. With --reuse the single pictures and
sound layers are kept too, and a moved cut makes only the pictures it changes: see reuse.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field, fields, replace
from fractions import Fraction
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import camera as shots
import cv2
import media
import numpy as np
import reuse
import sound
import splice
from PIL import Image, ImageDraw, ImageFont

VERSION = 3  # Near-black correction and exact presentation order invalidate prior cache keys.
CODEC = ["-g", "48", "-bf", "0", "-sc_threshold", "0", "-x264-params", "open-gop=0"]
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
    own: float | dict | None = None  # the take's sound, as a gain in dB or layer settings
    title: str = ""
    note: str = ""  # a small line under the title
    font: str = ""  # a font file for both, or whatever light sans serif is installed
    weight: int = 0  # for a font file that holds several weights
    start: int = 0  # the frame of the film where it begins: worked out, never given
    shot: str = field(default="", repr=False)  # previs-polish/2: the name of its camera
    camera: shots.Camera | None = field(default=None, repr=False)  # and the camera itself

    def __post_init__(self):
        if type(self.frames) is not int or self.frames < 1:
            raise media.ToolError("a piece needs a positive whole number of frames")
        if type(self.first) is not int or self.first < 0:
            raise media.ToolError('"from" must be a nonnegative frame number')
        _check_speed(self.speed)

    def source_frame(self, n: int) -> int:
        """Speed steps through frames of a take already at the film's rate."""
        try:
            if self.camera:
                return self.camera.picture(self.first, self.speed, n)
            return self.first + round(n * self.speed)
        except OverflowError as error:
            raise media.ToolError("speed takes the piece past the end of the take") from error


# ------------------------------------------------------------------------------------------------
# The plan
# ------------------------------------------------------------------------------------------------
def _check_speed(speed) -> None:
    if type(speed) not in (int, float) or not 0 < speed < math.inf:
        raise media.ToolError("speed must be a finite positive number")


def _rate(fps) -> Fraction:
    try:
        rate = Fraction(str(fps)).limit_denominator(1_000_000)
    except (ValueError, ZeroDivisionError) as error:
        raise media.ToolError("fps must be a finite positive rate") from error
    if rate <= 0 or rate.numerator > 2**31 - 1:
        raise media.ToolError("fps must be a finite positive rate")
    return rate


def read_plan(path: Path) -> tuple[dict, list[Piece]]:
    """The plan and its pieces. A mistyped setting is an error, or it would look as if it worked."""
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise media.ToolError(f"could not read the plan {path}: {error}") from error
    known = {"format", "film", "size", "fps", "look", "pieces", "jolts", "sound", "loudness", "crf", "note"}
    if not isinstance(plan, dict) or plan.get("format") not in ("previs-polish/1", "previs-polish/2"):
        raise media.ToolError(f'{path} does not say "format": "previs-polish/2" or "previs-polish/1"')
    named = plan["format"] == "previs-polish/2"
    known |= {"cameras"} if named else set()
    if set(plan) - known:
        raise media.ToolError(f"{path}: no such setting: {', '.join(sorted(set(plan) - known))}")
    if not isinstance(plan.get("pieces"), list) or not plan["pieces"]:
        raise media.ToolError("the plan needs at least one piece")
    _rate(plan.get("fps", 24))
    size = plan.get("size", [1920, 822])
    if not isinstance(size, list) or len(size) != 2 or any(
        type(n) is not int or n < 16 for n in size
    ):
        raise media.ToolError("size needs a width and height of at least 16 for the lens")
    looks = {f.name for f in fields(Look)}
    if not isinstance(plan.get("look", {}), dict) or set(plan.get("look", {})) - looks:
        raise media.ToolError("invalid look settings")
    own = {f.name for f in fields(Piece)} - {"look", "start", "first", "shot", "camera"} | {"from"} | looks
    cameras, films = shots.read_cameras(plan) if named else {}, {}
    if named:
        own = own - {"view", "hand", "rumble"} | {"camera"}
        shots.check_jolts(plan.get("jolts", []), cameras)
    pieces, at = [], 0
    for n, given in enumerate(plan["pieces"], 1):
        if not isinstance(given, dict) or "frames" not in given:
            raise media.ToolError(f"piece {n} needs a frame count")
        if set(given) - own:
            raise media.ToolError(f"piece {n}: no such setting: {', '.join(sorted(set(given) - own))}")
        if (not all(isinstance(given.get(k, ""), str) for k in ("take", "title"))
                or bool(given.get("take")) == bool(given.get("title"))):
            raise media.ToolError(f"piece {n} needs either a take or a title")
        base = {**plan.get("look", {}), **{k: given[k] for k in given if k in looks}}
        rest = {k: v for k, v in given.items() if k not in looks and k != "from"}
        if given.get("font"):
            if not isinstance(given["font"], str):
                raise media.ToolError(f"piece {n} needs a font filename")
            rest["font"] = str(path.parent / given["font"])
        if named:
            name = rest.pop("camera", None)
            if given.get("title"):
                if name is not None:
                    raise media.ToolError(f"piece {n}: a title has no camera")
            elif not isinstance(name, str) or name not in cameras:
                raise media.ToolError(f'piece {n} needs "camera", the name of one of the cameras')
            elif films.setdefault(name, given["take"]) != given["take"]:
                raise media.ToolError(f'piece {n}: camera "{name}" belongs to {films[name]}. '
                                      "Another take needs a camera of its own")
            else:
                rest |= {"shot": name, "camera": cameras[name]}
        pieces.append(Piece(first=given.get("from", 0), look=Look(**base), start=at, **rest))
        at += given["frames"]
    if named:
        _sound_spans(pieces)  # refuse a broken continuation before recut writes the plan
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


def shaken(piece: Piece, jolts: list[dict], second: float, held: float | None = None) -> np.ndarray:
    """How far the camera is off its mark at a moment: right, down (shares of the width), turned (degrees).

    `second` is on the clock of the film. A camera of its own holds its hand on its own clock, `held`.
    """
    mine = piece.camera or piece
    off = np.zeros(3)
    if mine.hand:
        # In a plan without cameras every piece is held anew.
        seed, when = (100 + piece.start, second) if piece.camera is None else (mine.seed, held)
        off += mine.hand * np.array([wander(seed, when) * 0.0030, wander(seed + 1, when) * 0.0026,
                                     wander(seed + 2, when) * 0.11])
    if mine.rumble:
        fast = ((9.0, 1.0), (14.0, 0.7), (19.0, 0.4))
        off += mine.rumble * np.array([wander(7, second, fast) * 0.0010, wander(8, second, fast) * 0.0016,
                                       wander(9, second, fast) * 0.05])
    for k, jolt in enumerate(jolts):
        late = second - jolt["at"]
        if late < 0:
            continue
        hz, dies = jolt.get("hz", 9.0), jolt.get("fade", 0.14)
        push = jolt["size"] / 1000 * np.exp(-late / dies)
        ring = 2 * np.pi * hz * late
        side = (1 if k % 2 else -1) if piece.camera is None else jolt["side"]
        off += push * np.array([0.55 * side * np.sin(ring * 0.83), np.sin(ring), 14 * side * np.sin(ring * 0.71)])
    return off


def camera(piece: Piece, jolts: list[dict], n: float, fps: float, take: tuple, size: tuple,
           lag: float = 0.0) -> np.ndarray:
    """The matrix that puts frame `n` of a piece on the screen: from screen pixels to take pixels.

    `lag` is a moment while the shutter is open, in frames from its middle.
    """
    if piece.camera is None:
        n = n + lag
        keys = np.float64(piece.view)
        where = 0.0 if len(keys) == 1 else (n / max(1, piece.frames - 1)) * (len(keys) - 1)
        a = min(int(where), len(keys) - 1)
        b, t = min(a + 1, len(keys) - 1), where - a
        zoom, u, v = keys[a] * (1 - t) + keys[b] * t
        off = shaken(piece, jolts, (piece.start + n) / fps)
    else:
        mine = piece.camera
        tau, pace = mine.at(piece.first, piece.speed, n)
        zoom, u, v = mine.look(tau, lag * pace, n, piece.frames)
        # Whole frames are added up before the fraction, and in one order. Otherwise the last bit of
        # the sum would depend on where the piece starts, and with it the picture.
        film = piece.start + n
        off = shaken(piece, [j for j in jolts if shots.felt(j, film, fps)],
                     (mine.count + (film - mine.count + lag)) / fps, (mine.count + (tau + lag * pace)) / fps)
    (tw, th), (w, h) = take, size
    scale = min(tw / w, th / h) / zoom
    right, down, turn = off
    cos, sin = np.cos(np.radians(turn)) * scale, np.sin(np.radians(turn)) * scale
    # keep the frame inside the take, whatever the plan asks for
    half_w, half_h = (w * abs(cos) + h * abs(sin)) / 2, (h * abs(cos) + w * abs(sin)) / 2
    x = np.clip(u * tw + right * tw, min(half_w, tw / 2), max(tw - half_w, tw / 2))
    y = np.clip(v * th + down * tw, min(half_h, th / 2), max(th - half_h, th / 2))
    return np.float64([[cos, -sin, x - cos * w / 2 + sin * h / 2], [sin, cos, y - sin * w / 2 - cos * h / 2]])


def stands(piece: Piece, jolts: list[dict], n: int, fps: float, take: tuple, size: tuple) -> np.ndarray:
    """Where the camera stands while the shutter is open for frame `n`: one matrix, or several to blur."""
    ends = [camera(piece, jolts, n, fps, take, size, d)[:, 2] for d in (-0.25, 0.25)]
    many = int(np.clip(np.ceil(np.abs(ends[1] - ends[0]).max() / 2.5), 1, 9))
    when = [0.0 if many == 1 else ((k + 0.5) / many - 0.5) * 0.5 for k in range(many)]
    return np.stack([camera(piece, jolts, n, fps, take, size, at) for at in when])


def look_through(frame: np.ndarray, piece: Piece, jolts: list[dict], n: int, fps: float, size: tuple) -> np.ndarray:
    """One frame of the take through the moving camera, as light. A fast shake blurs, as in a shutter."""
    matrices = stands(piece, jolts, n, fps, (frame.shape[1], frame.shape[0]), size)
    code = frame.astype(np.float32) / 255
    out = 0
    for matrix in matrices:
        planes = []
        for channel, side in zip(cv2.split(code), (1, 0, -1), strict=True):
            m = matrix
            if piece.look.fringe:  # red and blue are not quite the same size behind a lens
                grow = 1 + side * piece.look.fringe / 1000
                middle = matrix @ np.array([size[0] / 2, size[1] / 2, 1])
                m = np.hstack([matrix[:, :2] * grow, (middle + (matrix[:, 2] - middle) * grow)[:, None]])
            planes.append(cv2.warpAffine(channel, m, size, flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
                                         borderMode=cv2.BORDER_REFLECT_101))
        out = out + to_light(cv2.merge(planes)) / len(matrices)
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


def _written(piece: Piece, text: str, size: tuple, tall: float, apart: float,
             y: float) -> np.ndarray:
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
def _source_frames(path: Path, fps: float, *, exact=False) -> int:
    """One picture stream on the film's clock. A speed cue is not a rate conversion."""
    if not path.is_file():
        raise media.ToolError(f"no such take: {path}")
    info = json.loads(media.run([
        "ffprobe", "-v", "error", "-select_streams", "v",
        "-show_entries", "stream=avg_frame_rate,time_base:packet=pts,dts,duration", "-of", "json", str(path),
    ]).stdout)
    if len(info["streams"]) != 1:
        raise media.ToolError(f"{path} needs exactly one video stream")
    stream = info["streams"][0]
    rate = _rate(fps)
    try:
        actual = Fraction(stream["avg_frame_rate"])
        ticks = 1 / (rate * Fraction(stream["time_base"]))
        pts = [int(p["pts"]) for p in info["packets"]]
        if exact:
            # Our internal writer disables B frames. Validate decode order as recorded.
            if any(int(p["dts"]) != pts[i] or int(p["duration"]) != ticks
                   for i, p in enumerate(info["packets"])):
                raise media.ToolError(f"uneven frame times in {path}: invalid decode clock")
        else:
            pts.sort()
    except (KeyError, ValueError, ZeroDivisionError) as error:
        raise media.ToolError(f"could not read the frame times of {path}") from error
    # A container may round a timestamp to either adjacent tick. Sorting presentation
    # times here allows ordinary B frames in the source without accepting gaps or repeats.
    if actual != rate or not pts:
        raise media.ToolError(f"conform {path} to a constant {rate} fps before polishing")
    for i, t in enumerate(pts):
        error = abs((t - pts[0]) * ticks.denominator - i * ticks.numerator)
        # An internal piece and its mux have an exact zero-based presentation grid.
        if exact and t * ticks.denominator != i * ticks.numerator:
            raise media.ToolError(f"uneven frame times in {path} at frame {i}")
        if (i and t == pts[i - 1]) or error >= ticks.denominator:
            raise media.ToolError(f"uneven frame times in {path}: conform to {rate} fps")
    return len(pts)


def _check_span(piece: Piece, count: int) -> None:
    last = piece.source_frame(piece.frames - 1)
    if last >= count:
        raise media.ToolError(f"{piece.take} has {count} frames and the piece needs {last + 1}")


def dimmed(piece: Piece, n: int) -> float:
    """How much of its light a frame has while the piece fades in or out."""
    rise, fall = piece.fade
    dim = min(1.0, (n + 1) / (rise + 1) if rise else 1.0, (piece.frames - n) / (fall + 1) if fall else 1.0)
    return dim * dim * (3 - 2 * dim)


def pictures(piece: Piece, jolts: list[dict], takes: Path, size: tuple, fps: float, only: set | None = None,
             kept: reuse.Store | None = None, rows: list | None = None):
    """The finished frames of a piece, as (number in the piece, picture).

    With `kept`, a picture that was finished before is taken from there. `rows` gets a line on each.
    """
    if only is not None and (not only or any(
        type(n) is not int or not 0 <= n < piece.frames for n in only
    )):
        raise media.ToolError("choose frames inside the piece")
    frames, frame, at = None, None, -1
    if piece.take:
        _check_span(piece, _source_frames(takes / piece.take, fps))
        frames = media.read_frames(takes / piece.take)
    grain, cache = None, {}
    for n in range(piece.frames) if only is None else sorted(only):
        wanted = piece.source_frame(n)
        while frames is not None and at < wanted:
            frame, at = next(frames, None), at + 1
            if frame is None:
                raise media.ToolError(f"{piece.take} ended before source frame {wanted}")
        dim, film_frame = dimmed(piece, n), piece.start + n
        name, row, began = "", {"at": film_frame, "did": "made"}, perf_counter()
        # A title may be written in whatever font is installed, so titles are always made.
        if kept and piece.take:
            # Everything that look_through and develop are given below. The number of the frame
            # places grain and rain and does nothing else.
            matrices = stands(piece, jolts, n, fps, (frame.shape[1], frame.shape[0]), size)
            random = film_frame if piece.look.grain or piece.look.rain else None
            row["parts"] = {"source picture": reuse.digest_array(frame), "camera": reuse.digest_array(matrices),
                            "look": reuse.digest_json(asdict(piece.look)), "grain or rain": random,
                            "fade": dim, "size": list(size)}
            name = kept.name("picture", row["parts"])
            picture, _, row["found"] = kept.get(name)
            if picture is not None:
                rows.append({**row, "did": "kept", "seconds": perf_counter() - began})
                yield n, picture
                continue
        grain = grain or Grain(size)
        light = look_through(frame, piece, jolts, n, fps, size) if piece.take else \
            title_light(piece, size, n, fps, cache)
        picture = develop(light, piece.look, grain, film_frame, dim)
        if name:
            kept.put(name, picture)
        if rows is not None:
            rows.append({**row, "seconds": perf_counter() - began})
        yield n, picture


def near(piece: Piece, jolts: list[dict], fps: float) -> list[dict]:
    """The jolts that this piece can still feel."""
    if not piece.take:
        return []  # a title has no camera, and a source jolt has no film-time "at"
    if piece.camera:
        return shots.jolts_of(piece, jolts, fps)
    first, last = piece.start / fps, (piece.start + piece.frames) / fps
    return [j for j in jolts if first - 1.2 < j["at"] < last]


def _picture_source(piece: Piece, takes: Path) -> Path | None:
    if piece.take:
        return takes / piece.take
    return Path(piece.font) if piece.font else None


def _target(piece, jolts, out, size, fps, crf, source_hash):
    picture = replace(piece, own=None)
    recipe = [VERSION, repr(picture), near(piece, jolts, fps), size, fps, crf, source_hash]
    recipe += [repr(piece.camera)] if piece.camera else []
    key = hashlib.sha256(json.dumps(recipe).encode()).hexdigest()
    return out / "pieces" / f"{key}.mp4"


def _stamp(path: Path) -> bytes:
    # Bind the encoded bytes to the full source-and-recipe key, even if a different
    # piece of the same length and size is copied here together with its checksum.
    return f"{media.file_hash(path)}  {path.name}\n".encode("ascii")


def _check_video(path: Path, frames: int, size: tuple, fps: float, *, audio=False) -> list[bytes]:
    clip = media.probe(path)
    if (
        clip.frames != frames or (clip.width, clip.height) != size or clip.fps != fps
        or clip.codec != "h264" or clip.has_audio != audio
    ):
        raise media.ToolError(f"{path} must be {frames} frames at {size} and {fps} fps, {audio=}")
    if _source_frames(path, fps, exact=True) != frames:
        raise media.ToolError(f"wrong presentation count in {path}")
    # Packet counts include damaged pictures. Decode strictly without rate conversion,
    # so neither error concealment nor a duplicated frame can fill a hole in the cut.
    result = media.run([
        *media.FFMPEG[:-1], "-xerror", "-err_detect", "explode", "-i", str(path),
        "-map", "0:v", "-fps_mode", "passthrough", "-f", "framehash", "-",
    ])
    hashes = [line.rpartition(b",")[2].strip() for line in result.stdout.splitlines()
              if line[:1].isdigit()]
    if result.stderr.strip() or len(hashes) != frames:
        raise media.ToolError(f"could not decode {frames} clean pictures from {path}")
    return hashes


def make_piece(piece: Piece, jolts: list[dict], takes: Path, out: Path, size: tuple,
               fps: float, crf: int, source_hash: str | None = None) -> Path:
    return _prepare_piece(piece, jolts, takes, out, size, fps, crf, source_hash, takes)[0]


def _prepare_piece(piece, jolts, takes, out, size, fps, crf, source_hash, base, keep=False):
    """The file of a piece, its checksum, its decoded pictures and what was done for each of them."""
    cv2.setNumThreads(1)
    rate = _rate(fps)
    source = _picture_source(piece, takes)
    if source_hash is None:
        source_hash = media.file_hash(source) if source else ""
    target = _target(piece, jolts, out, size, fps, crf, source_hash)
    stamp = target.with_suffix(".sha256")
    inputs = [source] if source else []
    if isinstance(piece.own, dict):
        inputs.extend(_audio_sources(piece.own, base, takes))
    _protect(inputs, [target, stamp])
    kept, rows, told = reuse.Store(out / "kept") if keep else None, [], target.with_suffix(".rows.json")
    if target.is_file() and stamp.is_file():
        try:
            pin = stamp.read_bytes()
            if pin == _stamp(target):
                hashes = _check_video(target, piece.frames, size, float(rate))
                if keep:
                    rows = [{**row, "at": piece.start + n, "did": "in kept pieces", "seconds": 0}
                            for n, row in enumerate(_rows(told, piece.frames))]
                return target, pin, hashes, rows
        except (OSError, media.ToolError, ValueError, ZeroDivisionError):
            pass  # A damaged internal cache entry can be rebuilt from its source.

    # Keep exact fractional rates through the encoder and the MP4 track clock.
    scale = rate.numerator
    if rate.denominator == 1 and scale <= (2**31 - 1) // 1000:
        scale *= 1000
    codec = [*CODEC, "-r", str(rate), "-video_track_timescale", str(scale)]
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".piece-") as folder:
        part = Path(folder) / target.name
        with media.Writer(part, *size, float(rate), crf=crf, extra=codec) as film:
            for _, picture in pictures(piece, near(piece, jolts, fps), takes, size, fps, None, kept, rows):
                film.write(picture)
        hashes = _check_video(part, piece.frames, size, float(rate))
        if source and media.file_hash(source) != source_hash:
            raise media.ToolError(f"picture source changed while polishing: {source}")
        seal = Path(folder) / stamp.name
        pin = _stamp(part)
        seal.write_bytes(pin)
        # Publish only completed files. An interruption between replaces leaves a
        # missing or mismatched checksum, which is a cache miss on the next run.
        part.replace(target)
        seal.replace(stamp)
        if keep:
            notes = Path(folder) / told.name
            notes.write_text(json.dumps([{"parts": r["parts"]} if "parts" in r else {} for r in rows]))
            notes.replace(told)
    return target, pin, hashes, rows


def _rows(path: Path, frames: int) -> list[dict]:
    """What the pictures of a kept piece were made from. Only for the report, so it may be missing."""
    try:
        rows = json.loads(path.read_text("utf-8"))
        if len(rows) == frames and all(isinstance(r, dict) for r in rows):
            return rows
    except (OSError, ValueError, TypeError):
        pass
    return [{}] * frames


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


def _check_layer_source(given: dict) -> None:
    _check_speed(given.get("speed", 1))
    offset = given.get("from", 0)
    if type(offset) not in (int, float) or not 0 <= offset < math.inf:
        raise media.ToolError('sound "from" must be a finite nonnegative time')


def _take_audio(path: Path) -> np.ndarray:
    # load() observes the video clock but supplies silence for missing streams.
    # A requested layer must actually exist. Keep audio-only takes usable as well.
    info = json.loads(media.run([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,start_time",
        "-of", "json", str(path),
    ]).stdout)
    streams = info["streams"]
    if not any(s["codec_type"] == "audio" for s in streams):
        raise media.ToolError(f"no audio stream in {path}")
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    if video is None:
        return sound.read(path)
    if any(float(s.get("start_time", 0)) < float(video.get("start_time", 0)) for s in streams):
        raise media.ToolError(f"conform {path} so the picture starts first")
    return sound.load(path)


def layer(given: dict, base: Path, takes: Path, samples: int) -> np.ndarray:
    """One sound of the film in its place, as long as the film: a file, or the sound of a take."""
    name = given.get("file") or given.get("take")
    if not name or set(given) - LAYER:
        raise media.ToolError(f"sound {name}: no such setting: {', '.join(sorted(set(given) - LAYER)) or 'no file'}")
    _check_layer_source(given)
    rate = sound.RATE
    # Take offsets follow the picture clock, including silence before the audio starts.
    raw = sound.read(base / name) if given.get("file") else _take_audio(takes / name)
    at, skip = round(given.get("at", 0) * rate), given.get("from", 0) * rate
    end = round(given["until"] * rate) if "until" in given else samples
    count = max(0, min(end, samples) - at)
    speed = given.get("speed", 1)
    if speed == 1:
        first = round(skip)
        part = raw[first:first + count].copy()
    else:
        # Keep the fractional in-point until interpolation. Rounding on the sped-up
        # clock first can miss the source sample that starts the picture.
        steps = (skip + np.arange(count, dtype=np.float64)) * speed
        steps = steps[steps <= len(raw) - 1]
        positions = np.arange(len(raw))
        part = np.stack([np.interp(steps, positions, c) for c in raw.T], 1).astype(np.float32)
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


def _sound_spans(pieces: list[Piece]) -> list[Piece]:
    """Join only explicit continuations before calculating lead, carry and fades."""
    spans = []
    for piece in pieces:
        if not isinstance(piece.own, dict) or "continue" not in piece.own:
            spans.append(piece)
            continue
        previous = spans[-1] if spans else None
        if (len(piece.own) != 1 or piece.own["continue"] is not True or not piece.camera
                or not previous or previous.own is None or previous.take != piece.take
                or previous.speed != piece.speed
                or previous.first + previous.frames * Fraction(str(piece.speed)) != piece.first):
            raise media.ToolError("a sound continuation needs consecutive pieces of one take at the same speed")
        spans[-1] = replace(previous, frames=previous.frames + piece.frames)
    return spans


def own_sounds(pieces: list[Piece], fps: float) -> list[dict]:
    """The sound that came with each take, in time with its picture.

    `lead` starts it before the picture and `carry` extends it under the next one, in seconds.
    Sound that crosses a cut is what makes two shots one place.
    """
    layers = []
    for piece in _sound_spans(pieces):
        if piece.own is None or not piece.take:
            continue
        given = dict(piece.own) if isinstance(piece.own, dict) else {"gain": piece.own}
        # The layer's offset is in playback seconds. Convert the take's in-point to
        # that clock, then subtract the same lead from both the film and layer times.
        speed = given.setdefault("speed", piece.speed)
        _check_speed(speed)
        in_point = piece.first / fps / speed
        lead = min(given.pop("lead", 0), piece.start / fps, in_point)
        carry = given.pop("carry", 0)
        pre = max(lead, 0.02) if min(piece.start / fps, in_point) >= 0.02 else 0.0
        begin, skip = piece.start / fps - pre, in_point - pre
        end = (piece.start + piece.frames) / fps + max(carry, 0.02)
        layers.append({"take": piece.take, "at": begin, "from": skip, "until": end,
                       "fade": [max(lead, 0.04), max(carry, 0.04)], **given})
    return layers


def _kept_layer(given: dict, base: Path, takes: Path, samples: int, kept: reuse.Store, rows: list) -> np.ndarray:
    """A layer from the store, or made and put there. Only the part that is not silence is kept."""
    source = next(_audio_sources(given, base, takes), None)
    if source is None:
        return layer(given, base, takes, samples)
    began, content = perf_counter(), media.file_hash(source)
    parts = {"source file": content, "settings": {k: v for k, v in given.items() if k != "note"},
             "length of the film": samples}
    name = kept.name("sound", parts)
    part, record, found = kept.get(name)
    row = {"at": f"{len(rows) + 1} {given.get('file') or given.get('take')}", "parts": parts, "found": found}
    if part is not None:
        out = np.zeros((samples, 2), np.float32)
        out[record["first"]:record["first"] + len(part)] = part
        rows.append({**row, "did": "kept", "seconds": perf_counter() - began})
        return out
    out = layer(given, base, takes, samples)
    # The file is read again by name. If it was replaced in between, this sound has the wrong name.
    if media.file_hash(source) != content:
        raise media.ToolError(f"sound source changed while polishing: {source}")
    heard = np.flatnonzero(out.any(1))
    first, last = (int(heard[0]), int(heard[-1]) + 1) if len(heard) else (0, 0)
    kept.put(name, out[first:last], {"first": first})
    rows.append({**row, "did": "made", "seconds": perf_counter() - began})
    return out


def _give_kept_sound(track, silent, film, level, text, kept, rows):
    """Levelling measures the coded film several times over. The same mix needs that only once."""
    began = perf_counter()
    encoder = media.run(["ffmpeg", "-version"]).stdout.decode("utf-8", "replace")
    parts = {"mix": reuse.digest_array(track), "level": level, "encoder": reuse.digest(encoder.encode())}
    name, wav = kept.name("levelled", parts), film.with_name("sound.wav")
    data, record, found = kept.get(name)
    if data is None:
        record = splice.give_sound(track, silent, film, level, text)
        kept.put(name, np.frombuffer(wav.read_bytes(), np.uint8), record)
    else:
        wav.write_bytes(data.tobytes())
        splice.lay_sound(silent, wav, film, text)
    rows.append({"at": "the whole mix, levelled", "did": "made" if data is None else "kept", "parts": parts,
                 "found": found, "seconds": perf_counter() - began})
    return record


def mix(plan: dict, pieces: list[Piece], base: Path, takes: Path, kept: reuse.Store | None = None,
        rows: list | None = None) -> tuple[np.ndarray, list[dict]]:
    """All layers together, and how loud each of them is where it can be heard."""
    fps = float(_rate(plan.get("fps", 24)))
    samples = round(sum(p.frames for p in pieces) / fps * sound.RATE)
    out, notes = np.zeros((samples, 2), np.float32), []
    for given in [*own_sounds(pieces, fps), *plan.get("sound", [])]:
        one = _kept_layer(given, base, takes, samples, kept, rows) if kept else layer(given, base, takes, samples)
        loud = np.abs(one).max(1)
        notes.append({"sound": given.get("file") or given.get("take"), "at": given.get("at", 0),
                      "rms_db": round(sound.rms_db(one[loud > 1e-3]), 1),
                      "peak_db": round(float(20 * np.log10(loud.max() + 1e-6)), 1)})
        out += one
    return out, notes


# ------------------------------------------------------------------------------------------------
# The film
# ------------------------------------------------------------------------------------------------
def _audio_sources(layer, base, takes):
    for key, folder in (("file", base), ("take", takes)):
        if layer.get(key):
            if not isinstance(layer[key], str):
                raise media.ToolError(f"sound {key} must be a filename")
            yield folder / layer[key]


def _sources(path, plan, pieces, takes):
    """Protect even the takes and sound layers left out of a preview."""
    sources = [path, *(takes / p.take for p in pieces if p.take)]
    sources.extend(Path(p.font) for p in pieces if p.font)
    if not isinstance(plan.get("sound", []), list):
        raise media.ToolError("sound must be a list of layers")
    own = own_sounds(pieces, float(_rate(plan.get("fps", 24))))
    for layer in [*own, *plan.get("sound", [])]:
        if not isinstance(layer, dict):
            raise media.ToolError("expected a sound layer")
        _check_layer_source(layer)
        sources.extend(_audio_sources(layer, path.parent, takes))
    return sources


def _protect(sources: list[Path], targets: list[Path]) -> None:
    """Check names, symlinked parents and existing hard links before opening outputs."""
    names, files = set(), set()
    for writing, paths in ((False, sources), (True, targets)):
        for path in paths:
            try:
                name = path.resolve()
                info = path.stat() if path.exists() else None
            except (OSError, RuntimeError) as error:
                raise media.ToolError(f"cannot check {path}: {error}") from error
            inode = (info.st_dev, info.st_ino) if info else None
            if writing and (
                path.is_symlink() or name in names or inode in files
                or (info and not path.is_file())
            ):
                raise media.ToolError(f"unsafe output {path}: choose a separate output folder")
            names.add(name)
            if inode:
                files.add(inode)


def _reuse_report(path: Path, pictures: list[dict], sounds: list[dict], kept: reuse.Store) -> dict:
    """What was made and why, picture by picture, compared with the film made before in this folder."""
    try:
        last = json.loads(path.read_text("utf-8"))
        before = last["pictures"], last["sound"]
        for rows, now in zip(before, (pictures, sounds), strict=True):
            reuse.explain(now, rows)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        for now in (pictures, sounds):
            reuse.explain(now, [])
    for row in (*pictures, *sounds):
        row.pop("found", None)
        row["seconds"] = round(row["seconds"], 4)
    return {"pictures": pictures, "sound": sounds, "bytes": kept.size()}


def settings(path: Path, jobs: int, only: set[int] | None = None) -> tuple[dict, list[Piece], tuple, float, int]:
    """The plan, its pieces, and the size, rate and quality of the film, or what is wrong with them."""
    plan, pieces = read_plan(path)
    if only is not None and (not only or any(
        type(n) is not int or not 1 <= n <= len(pieces) for n in only
    )):
        raise media.ToolError(f"choose one or more piece numbers from 1 to {len(pieces)}")
    if type(jobs) is not int or jobs < 1:
        raise media.ToolError("jobs must be a positive integer")
    size, fps = tuple(plan.get("size", [1920, 822])), float(_rate(plan.get("fps", 24)))
    if any(n % 2 for n in size):
        raise media.ToolError("the film needs an even width and height for 4:2:0 video")
    try:
        crf = int(plan.get("crf", 16))
    except (TypeError, ValueError, OverflowError) as error:
        raise media.ToolError("invalid crf") from error
    return plan, pieces, size, fps, crf


def polish(path: Path, takes: Path, out: Path, *, jobs: int = 4, only: set[int] | None = None,
           keep: bool = False, wav: bool = False) -> dict:
    """Make the film. `keep` keeps single pictures and sounds as well, `wav` the sound before coding."""
    plan, pieces, size, fps, crf = settings(path, jobs, only)
    chosen = [p for n, p in enumerate(pieces, 1) if only is None or n in only]
    sources = _sources(path, plan, pieces, takes)
    if only is None:
        find_all(plan, pieces, path.parent, takes)
    targets = [out / name for name in ("film.mp4", "report.json")]
    targets += [out / "reuse.json"] if keep else []
    targets += [out / "sound.wav"] if wav else []
    for name in ("pieces", "kept"):
        if (out / name).is_symlink():
            raise media.ToolError(f"{name} must be a real output directory")
    jolts = plan.get("jolts", [])
    work, checked, counts = [], {}, {}
    for piece in chosen:
        pin = ""
        source = _picture_source(piece, takes)
        if source:
            if not source.is_file():
                raise media.ToolError(f"no such picture source: {source}")
            if source not in checked:
                checked[source] = media.file_hash(source)
            pin = checked[source]
            if piece.take:
                if source not in counts:
                    counts[source] = _source_frames(source, fps)
                _check_span(piece, counts[source])
        target = _target(piece, jolts, out, size, fps, crf, pin)
        targets.extend((target, target.with_suffix(".sha256")))
        work.append((piece, jolts, takes, out, size, fps, crf, pin, path.parent, keep))
    _protect(sources, targets)
    (out / "pieces").mkdir(parents=True, exist_ok=True)
    # Forking a process after OpenCV has started worker threads can deadlock.
    with ProcessPoolExecutor(jobs, mp_context=get_context("spawn")) as pool:
        ready = [f.result() for f in [pool.submit(_prepare_piece, *w) for w in work]]
    # A cache hit can also race replacement of a take after the parent checked its key.
    for source, pin in checked.items():
        if media.file_hash(source) != pin:
            raise media.ToolError(f"picture source changed while polishing: {source}")
    report = {"seconds": sum(p.frames for p in chosen) / fps, "pieces": len(chosen), "size": size}
    # join and give_sound also write silent.txt and sound.wav beside their arguments.
    # Keep all of those scratch names private, including on failure or concurrent runs.
    with TemporaryDirectory(dir=out, prefix=".polish-") as directory:
        scratch = Path(directory)
        silent, film = scratch / "silent.mp4", scratch / "film.mp4"
        files, expected = [], []
        drawn, heard, kept = [], [], reuse.Store(out / "kept") if keep else None
        for target, pin, hashes, rows in ready:
            drawn.extend(rows)
            stamp = target.with_suffix(".sha256")
            if (target.is_symlink() or stamp.is_symlink() or not stamp.is_file()
                    or not target.is_file() or stamp.read_bytes() != pin or _stamp(target) != pin):
                raise media.ToolError(f"cached piece changed before joining: {target}")
            files.append(target)
            expected.extend(hashes)
        splice.join(files, silent)
        has_own = any(p.take and p.own is not None for p in pieces)
        if only is None and (plan.get("sound") or has_own):
            track, notes = mix(plan, pieces, path.parent, takes, kept, heard)
            report["layers"] = notes
            level = {**LOUDNESS, **plan.get("loudness", {})}
            text = "AI-generated video"
            report["sound"] = _give_kept_sound(track, silent, film, level, text, kept, heard) if keep else \
                splice.give_sound(track, silent, film, level, text)
        else:
            film = silent
        # A cache file may change even during stream copy. Check the final mux against
        # the workers' decoded pictures in edit order before replacing either output.
        if _check_video(film, len(expected), size, fps, audio=film != silent) != expected:
            raise media.ToolError("finished pictures differ from the selected pieces")
        if keep:
            told = _reuse_report(out / "reuse.json", drawn, heard, kept)
            report["reuse"] = {"pictures": reuse.summary(drawn), "sound": reuse.summary(heard),
                               "picture_seconds": round(sum(r["seconds"] for r in drawn), 2),
                               "store_bytes": told["bytes"]}
            (scratch / "reuse.json").write_text(json.dumps(told), encoding="utf-8")
            (scratch / "reuse.json").replace(out / "reuse.json")
        if wav and (scratch / "sound.wav").exists():
            (scratch / "sound.wav").replace(out / "sound.wav")
        record = scratch / "report.json"
        record.write_text(json.dumps(report, indent=1), encoding="utf-8")
        film.replace(out / "film.mp4")
        record.replace(out / "report.json")
    return report


def stills(path: Path, takes: Path, out: Path, seconds: list[float], columns: int = 1) -> Path:
    """Single finished frames on one sheet: how to try a look without making the film."""
    plan, pieces = read_plan(path)
    if type(columns) is not int or not 1 <= columns <= 1920:
        raise media.ToolError("columns must be a whole number from 1 to 1920")
    if not seconds:
        raise media.ToolError("choose at least one still")
    target = out / "stills.jpg"
    _protect(_sources(path, plan, pieces, takes), [target])
    size, fps = tuple(plan.get("size", [1920, 822])), float(_rate(plan.get("fps", 24)))
    total = sum(piece.frames for piece in pieces)
    slots = {}
    for slot, second in enumerate(seconds):
        if type(second) not in (int, float) or not 0 <= second < total / fps:
            raise media.ToolError(f"choose a still from 0 to before {total / fps:g} seconds")
        # Compare against the frame start times themselves, including at exact cuts.
        n = bisect_right(range(total), second, key=lambda i: i / fps) - 1
        slots.setdefault(n, []).append(slot)

    find_all(plan, pieces, path.parent, takes)
    width = 1920 // columns
    height = max(1, round(width * size[1] / size[0]))
    rows = (len(seconds) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * width, rows * height))
    for piece in pieces:
        want = {n - piece.start for n in slots if piece.start <= n < piece.start + piece.frames}
        if not want:
            continue
        jolts = near(piece, plan.get("jolts", []), fps)
        for n, picture in pictures(piece, jolts, takes, size, fps, want):
            small = cv2.resize(picture, (width, height), interpolation=cv2.INTER_AREA)
            tile = Image.fromarray(small)
            for slot in slots[piece.start + n]:
                row, column = divmod(slot, columns)
                sheet.paste(tile, (column * width, row * height))
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out, prefix=".stills-") as directory:
        part = Path(directory) / target.name
        sheet.save(part, quality=90)
        part.replace(target)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("plan", type=Path)
    parser.add_argument("--takes", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--only", help="silent preview of pieces such as 3,4. Use a separate "
                        "--out directory to avoid replacing film.mp4 and report.json")
    parser.add_argument("--reuse", action="store_true", help="keep every finished picture and sound layer "
                        "in OUT/kept and make only what an edit changes. OUT/reuse.json says what and why")
    parser.add_argument("--parts", action="store_true", help="as --reuse, and code the film in short parts of its "
                        "own, so that an edit codes and checks only what is near it: see parts.py")
    parser.add_argument("--keep-mb", type=int, default=2000, help="with --parts, how much OUT may hold for the next "
                        "edit, in megabytes")
    parser.add_argument("--wav", action="store_true", help="also write the finished sound before coding")
    parser.add_argument("--still", help="seconds, such as 2.5,13.6: only these frames, as one picture")
    parser.add_argument("--columns", type=int, default=1, help="how many stills stand side by side")
    args = parser.parse_args(argv)
    try:
        if args.still is not None:
            try:
                moments = [float(s) for s in args.still.split(",")]
            except ValueError as error:
                raise media.ToolError("--still needs comma-separated seconds") from error
            print(stills(args.plan, args.takes, args.out, moments, args.columns))
        else:
            try:
                only = {int(n) for n in args.only.split(",")} if args.only is not None else None
            except ValueError as error:
                raise media.ToolError("--only needs comma-separated piece numbers") from error
            if args.parts:
                if only is not None or args.keep_mb < 0:
                    raise media.ToolError("--parts makes the whole film and needs --keep-mb from 0")
                import parts  # it builds on this file

                result = parts.make(args.plan, args.takes, args.out, jobs=args.jobs, wav=args.wav,
                                    limit=args.keep_mb * 1_000_000)
            else:
                result = polish(args.plan, args.takes, args.out, jobs=args.jobs, only=only,
                                keep=args.reuse, wav=args.wav)
            print(json.dumps(result, indent=1))
    except (media.ToolError, OSError) as error:
        print(f"polish: {error}", file=sys.stderr)
        return media.EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())
