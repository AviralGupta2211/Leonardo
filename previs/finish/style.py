"""Read the style of film clips into numbers: cutting, colour, light, camera, framing, sound.

    python previs/finish/style.py one.mp4 two.mp4 --name "Night market" --out output/style

It writes style.json (every number, how sure it is and who can use it), style.md (one page of what
differs from ordinary footage), palette.png, and for each clip a sheet of its shots plus cuts.txt,
which a person should check, correct and hand back with --cuts.

It reads files on this machine only. It has no way to fetch a film, on purpose: whether a film may
be copied is a question for a person, not for a program.

Shots are counted, never frames or faces, because a hundred pictures of one shot say little more
than one. The rules and most limits come from research/06-measuring-style.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import cuts
import cv2
import detect
import media
import motion
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIDE = 640  # pictures are measured this many pixels along the longer side
SAMPLES = (3, 8)  # pictures taken from a shot: one a second, but at least and at most this many
LONGEST = 20.0  # seconds of a long shot that the camera is followed for, from its middle
HFOV = 54.4  # degrees, a 35 mm lens on full frame; only turns percent of the frame into degrees
SMALLEST_FACE = 60  # pixels of a 640 wide picture; the light on a smaller face reads badly
LUMA = np.array([0.2126, 0.7152, 0.0722])
MOVERS = {"person", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
          "giraffe", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat"}

FAMILIES = ("red", "orange", "yellow", "green", "teal", "blue", "purple", "pink")
EDGES = (10, 40, 90, 115, 165, 225, 285, 325)  # OKLab hue where each family begins, degrees

# Name of a shot size, and the least head height for it as a share of the picture height.
SIZES = (("extreme close-up", 1.0), ("close-up", 0.52), ("medium close-up", 0.36),
         ("medium", 0.24), ("medium wide", 0.14), ("full", 0.08), ("wide", 0.033),
         ("extreme wide", 0.0))
GROUPS = {"extreme close-up": "close", "close-up": "close", "medium close-up": "close",
          "medium": "medium", "medium wide": "medium", "full": "wide", "wide": "wide",
          "extreme wide": "wide"}

COLOURS = {
    "black": "#050506", "near-black": "#17181a", "charcoal": "#333639", "dark grey": "#55585b",
    "mid grey": "#808386", "light grey": "#b3b6b9", "off-white": "#e4e2dc", "white": "#fbfbfb",
    "midnight blue": "#101c33", "navy": "#1d2f57", "petrol blue": "#1b4756", "slate": "#53636f",
    "steel blue": "#4b7499", "blue": "#2659c4", "sky blue": "#7db4e2", "pale blue": "#c2d6e6",
    "dark teal": "#12393b", "teal": "#1f7d7c", "turquoise": "#3cbfb4", "pale teal": "#a9cfca",
    "dark green": "#1d3823", "forest green": "#2e5f38", "green": "#3f9a44", "olive": "#66672f",
    "moss green": "#7b8a3f", "sage": "#9dae8b", "lime": "#a9cf45", "yellow": "#f3d42f",
    "mustard": "#c2972c", "cream": "#f4e8c8", "sand": "#d2b88f", "beige": "#c9b9a2",
    "amber": "#f2a531", "orange": "#ec7a22", "tungsten orange": "#d68b4a", "peach": "#f1bd9a",
    "terracotta": "#b65d3b", "rust": "#8d3f20", "tan": "#b08a66", "brown": "#70482b",
    "dark brown": "#3b2618", "taupe": "#7d6f63", "red": "#cc2a28", "dark red": "#7c1b1c",
    "burgundy": "#4e1826", "coral": "#ef7a63", "dusty pink": "#c79295", "pink": "#ef9db5",
    "hot pink": "#e0447f", "magenta": "#b62a80", "purple": "#6f3c93", "deep purple": "#33204a",
    "lavender": "#b6a4d5", "pale peach": "#f3dccb", "pale pink": "#f2d3d8",
    "pale yellow": "#f4edb0", "pale green": "#cfe3c2", "grey-green": "#5d6e5a",
    "blue-grey": "#8d9bab", "dusty purple": "#7d7596", "dark olive": "#3a3b1e",
    "pale grey": "#d0d2d4", "light brown": "#936a4b", "khaki": "#857247", "ochre": "#8f6f17",
    "mauve": "#8f6672", "rose": "#a8546c", "plum": "#5a3a52", "denim blue": "#3b4a6b"}
GREYS = {"black", "near-black", "charcoal", "dark grey", "mid grey", "light grey", "pale grey",
         "off-white", "white"}

# Unit, ordinary range (10th to 90th percentile) and who can use the number. Only the ranges for
# shot length, activity and loudness rest on published figures. The others are starting values.
_ANY = (None, None)
FIELDS: dict[str, tuple[str, tuple | dict | None, str]] = {
    "cuts.mean": ("s", (2.0, 8.0), "edit"),
    "cuts.median": ("s", (1.3, 5.0), "edit"),
    "cuts.p10": ("s", (0.45, 1.8), "edit"),
    "cuts.p90": ("s", (3.4, 14.0), "edit"),
    "cuts.under_1s": ("share", (0.0, 0.3), "edit"),
    "cuts.over_5s": ("share", (0.05, 0.5), "edit"),
    "cuts.sigma_ln": ("", (0.6, 1.0), "edit"),
    "cuts.neighbour_corr": ("", (-0.1, 0.35), "edit"),
    "cuts.gradual": ("share", (0.0, 0.1), "edit"),
    "cuts.size_moves": ("cuts", None, "draft"),
    "colour.families": ("share of all colour", {
        "red": (0.0, 0.2), "orange": (0.15, 0.65), "yellow": (0.02, 0.2), "green": (0.01, 0.25),
        "teal": (0.0, 0.15), "blue": (0.03, 0.4), "purple": (0.0, 0.12), "pink": (0.0, 0.12)},
        "still words"),
    "colour.orange_no_faces": ("share of all colour", (0.12, 0.6), "still words"),
    "colour.neutral": ("share", (0.15, 0.6), "still"),
    "colour.palette": ("share", None, "still words"),
    "colour.chroma": ("OKLab", (0.04, 0.08), "still words edit"),
    "colour.split_b": ("OKLab b", (-0.02, 0.02), "still words edit"),
    "colour.hue_gap": ("degrees", (0, 150), "still"),
    "colour.black": ("code 0-255", (0, 30), "edit words"),
    "colour.white": ("code 0-255", (190, 255), "edit"),
    "colour.contrast": ("stops", (3.5, 8.5), "edit"),
    "light.face": ("stops", (0.25, 1.0), "draft still words"),
    "light.set_ratio": ("x:1", (1.3, 2.5), "draft still"),
    "light.left_share": ("share", (0.3, 0.7), "draft still words"),
    "light.azimuth": ("degrees", (25, 70), "draft still"),
    "light.background": ("stops", (-2.0, 1.0), "draft still words"),
    "light.picture_key": ("stops", (-5.0, -2.0), "draft still words"),
    "camera.locked": ("share", (0.2, 0.7), "draft words"),
    "camera.moving": ("share", (0.2, 0.6), "draft words"),
    "camera.handheld": ("share", (0.0, 0.4), "draft words"),
    "camera.speed": ("% of width per s", (3, 14), "draft words"),
    "camera.roll_rate": ("degrees per s", (0.1, 1.0), "draft words"),
    "camera.moves": ("shots, % of frame, % per s", None, "draft words"),
    "framing.face_height": ("share", {"p10": (0.05, 0.25), "p50": (0.12, 0.4),
                                      "p90": (0.25, 0.65)}, "draft"),
    "framing.sizes": ("share", {
        "extreme close-up": (0.0, 0.1), "close-up": (0.03, 0.35), "medium close-up": (0.05, 0.4),
        "medium": (0.05, 0.4), "medium wide": (0.03, 0.35), "full": (0.0, 0.25),
        "wide": (0.0, 0.25), "extreme wide": (0.0, 0.15)}, "draft"),
    "framing.thirds": ("share", (0.15, 0.5), "draft"),
    "framing.centred": ("share", (0.1, 0.5), "draft"),
    "framing.headroom": ("share", (0.02, 0.2), "draft"),
    "framing.symmetry": ("0 to 1", (0.1, 0.8), "draft"),
    "framing.empty": ("share", (0.1, 0.6), "draft"),
    "texture.shape": ("width over height", (1.7, 1.91), "edit"),
    "texture.grain": ("code 0-255", (0.5, 3.0), "edit"),
    "texture.grain_px": ("px", (0.4, 1.5), "edit"),
    "texture.sharpness": ("ratio", None, "edit"),
    "texture.focus": ("ratio", (0.3, 4.0), "edit"),
    "texture.vignette": ("stops", (-0.5, 0.5), "edit"),
    "texture.halation": ("OKLab a", (-0.01, 0.01), "edit"),
    "sound.loudness": ("LUFS", (-20, -12), "edit"),
    "sound.true_peak": ("dBTP", (-3, 0.5), "edit"),
    "sound.range": ("LU", (3, 15), "edit"),
    "sound.silence": ("share", (0.0, 0.15), "edit"),
    "motion.activity": ("1 - r", (0.015, 0.1), "draft"),
    "motion.subject_speed": ("% of width per s", (2, 25), "draft"),
}
NEVER = {
    "cuts.beat_R": "there is no beat tracker here that we would trust",
    "sound.speech": "it needs a speech detector this tool does not carry; ask a person",
    "sound.music": "no small model for it is good enough; ask a person",
    "framing.camera_height": "the horizon cannot be found reliably; ask a person"}


@dataclass
class Shot:
    """One shot, and what was measured in it. A number that could not be measured is absent."""

    clip: int
    first: int  # frame numbers at the clip's own rate, the last one not included
    last: int
    start: float
    end: float
    soft: bool  # it begins with a dissolve or a fade
    numbers: dict = field(default_factory=dict)
    colours: np.ndarray | None = None  # a few hundred OKLab pixels for the palette
    thumbs: list = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return self.end - self.start


@dataclass
class Reel:
    """One clip as a source of numbers."""

    clip: media.Clip
    shots: list[Shot]
    found: list[cuts.Cut]
    reviewed: bool  # the cut list came from a person
    shape: float  # width over height without black bars
    trust: str  # how far texture can be believed, from the bits spent on each pixel
    skip_colour: str  # why colour and light were left out, or empty
    sound: dict


# ------------------------------------------------------------------------------------------------
# Colour
# ------------------------------------------------------------------------------------------------
_CODE = np.arange(256) / 255
_LINEAR = np.where(_CODE <= 0.04045, _CODE / 12.92, ((_CODE + 0.055) / 1.055) ** 2.4)
_SCREEN = _CODE**2.4  # light from a screen, used for ratios of light
_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])


def oklab(rgb: np.ndarray) -> np.ndarray:
    """RGB uint8 to OKLab, where equal steps look about equally large. Any shape ending in 3."""
    return np.cbrt(_LINEAR[rgb] @ _M1.T) @ _M2.T


def to_hex(lab: np.ndarray) -> str:
    """The screen colour nearest to an OKLab one, as #rrggbb."""
    linear = np.clip((np.linalg.inv(_M2) @ lab) ** 3 @ np.linalg.inv(_M1).T, 0, 1)
    code = np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
    return "#" + "".join(f"{round(float(v) * 255):02x}" for v in code)


def _from_hex(text: str) -> np.ndarray:
    return np.array([int(text[k:k + 2], 16) for k in (1, 3, 5)], np.uint8)


_NAMED = oklab(np.array([_from_hex(code) for code in COLOURS.values()]))


def colour_name(lab: np.ndarray) -> str:
    """The plain name nearest to an OKLab colour. Models follow names far better than numbers."""
    away = (((np.asarray(lab) - _NAMED) * [1.0, 1.6, 1.6]) ** 2).sum(1)  # hue counts for more
    chroma = float(np.hypot(lab[1], lab[2]))
    for k, name in enumerate(COLOURS):  # a tint is not a grey, and a grey has no tint
        if (chroma > 0.03 and name in GREYS) or (chroma < 0.012 and name not in GREYS):
            away[k] = np.inf
    return list(COLOURS)[int(np.argmin(away))]


def families(lab: np.ndarray) -> np.ndarray:
    """How much of the colour lies in each hue family: the mean chroma, split eight ways."""
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
    index = (np.searchsorted(EDGES, hue, side="right") - 1) % len(FAMILIES)
    return np.bincount(index, chroma, len(FAMILIES)) / max(1, len(lab))


def _colour(pictures: list[np.ndarray], faces: list[list[detect.Found]]) -> tuple[dict, np.ndarray]:
    """Everything about colour and tone in one shot, and a few pixels for the palette."""
    rows, away = [], []
    for picture, found in zip(pictures, faces, strict=True):
        height, width = picture.shape[:2]
        scale = np.sqrt(320 * 180 / (width * height))
        size = max(2, round(width * scale)), max(2, round(height * scale))
        small = cv2.resize(picture, size, interpolation=cv2.INTER_AREA)
        y, x = np.mgrid[:size[1], :size[0]] + 0.5
        skin = np.zeros(small.shape[:2], bool)
        for face in found:  # the face with its ears and neck
            x0, y0, x1, y1 = face.box
            u = (x / size[0] - (x0 + x1) / 2) / ((x1 - x0) * 0.65)
            v = (y / size[1] - (y0 + y1) / 2 - 0.15 * (y1 - y0)) / ((y1 - y0) * 0.75)
            skin |= u * u + v * v < 1
        rows.append(small.reshape(-1, 3))
        away.append(~skin.ravel())
    rgb, away = np.concatenate(rows), np.concatenate(away)
    lab, luma, light = oklab(rgb), rgb @ LUMA, _SCREEN[rgb] @ LUMA
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    dark, bright = np.percentile(lab[:, 0], [100 / 3, 200 / 3])
    levels = np.percentile(light, [5, 50, 95, 99]) + 0.001
    numbers = {
        "families": families(lab), "families_no_faces": families(lab[away]),
        "neutral": float((chroma < 0.03).mean()), "chroma": float(chroma.mean()),
        "split_b": float(lab[lab[:, 0] >= bright, 2].mean() - lab[lab[:, 0] <= dark, 2].mean()),
        "black": float(np.percentile(luma, 1)), "white": float(np.percentile(luma, 99)),
        "contrast": float(np.log2(levels[2] / levels[0])),
        "picture_key": float(np.log2(levels[1] / levels[3]))}
    return numbers, lab[np.random.default_rng(0).integers(0, len(lab), 1500)]


def palette(shots: list[Shot], size: int = 5) -> list[dict]:
    """The main colours, weighted by time on screen, plus one small strong accent if there is one."""
    shots = [shot for shot in shots if shot.colours is not None]
    if not shots:
        return []
    draw = np.random.default_rng(0)
    weight = np.array([shot.seconds for shot in shots])
    share = draw.multinomial(20_000, weight / weight.sum())
    pixels = np.concatenate([shot.colours[draw.integers(0, len(shot.colours), n)]
                             for shot, n in zip(shots, share, strict=True)]).astype(np.float32)
    cv2.setRNGSeed(0)
    _, label, centre = cv2.kmeans(pixels, min(size, len(pixels)), None, (3, 50, 1e-4), 5,
                                  cv2.KMEANS_PP_CENTERS)
    groups = [[float((label == k).mean()), centre[k].astype(float)] for k in range(len(centre))]
    while len(groups) > 1:  # two centres that look the same are one colour
        gap, a, b = min((float(np.linalg.norm(groups[i][1] - groups[j][1])), i, j)
                        for i in range(len(groups)) for j in range(i))
        if gap > 0.05:
            break
        (one, first), (two, second) = groups[a], groups[b]
        groups[b] = [one + two, (one * first + two * second) / (one + two)]
        del groups[a]
    groups.sort(key=lambda group: -group[0])
    found = [{"name": colour_name(lab), "hex": to_hex(lab), "share": round(share, 3)}
             for share, lab in groups]
    centres = np.array([lab for _, lab in groups])
    far = np.min(np.linalg.norm(pixels[:, None] - centres[None], axis=2), 1) > 0.13
    strong = far & (np.hypot(pixels[:, 1], pixels[:, 2]) > 0.1)
    if strong.mean() >= 0.003:
        accent = pixels[strong]
        family = int(np.argmax(families(accent)))
        accent = accent[np.array([np.argmax(families(one[None])) == family for one in accent])]
        middle = np.median(accent, 0).astype(float)
        found.append({"name": colour_name(middle), "hex": to_hex(middle),
                      "share": round(len(accent) / len(pixels), 3), "accent": True})
    return found


# ------------------------------------------------------------------------------------------------
# Light on faces
# ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class FaceLight:
    """How a face is lit. Left and right are sides of the picture."""

    stops: float  # brighter half over darker half; positive when the left half is brighter
    azimuth: float  # degrees the main light stands off the lens, positive to the right
    ratio: float | None  # key plus fill over fill; None when the light is too near the lens
    background: float  # stops the wall beside the head is brighter than the face


def _egg(size: int = 48) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """A head as an egg seen from the front: u, v over the face, its slopes, and plain skin."""
    v, u = np.mgrid[-1:1:size * 1j, -1:1:size * 1j]
    slope = np.stack([u / 0.75, v, np.sqrt(np.clip(1 - u * u - v * v, 0, 1)) / 0.85], -1)
    slope /= np.linalg.norm(slope, axis=-1, keepdims=True)
    eyes = (abs(v + 0.28) < 0.2) & (abs(abs(u) - 0.38) < 0.28)
    mouth = (abs(v - 0.45) < 0.12) & (abs(u) < 0.36)
    return u, v, slope, (u * u + v * v < 0.85) & ~eyes & ~mouth & (v > -0.6)


_U, _V, _SLOPE, _SKIN = _egg()


def face_light(picture: np.ndarray, face: detect.Found) -> FaceLight | None:
    """Read the light on one face, or None when it is too small, turned away or burnt out.

    The face is laid flat with its eyes and mouth as guides. The stops are the plain ratio of its
    two halves. Direction and ratio come from the lit egg that looks most like it: one light from
    some angle plus an even fill. Skin is taken as one colour, so a beard or face paint misleads it.
    """
    height, width = picture.shape[:2]
    points = np.array(face.points) * [width, height]
    if len(points) != 5:
        return None
    eyes, mouth, nose = points[:2].mean(0), points[3:].mean(0), points[2]
    down = mouth - eyes
    span = float(np.linalg.norm(down))
    if span < 1 or span / 0.358 < SMALLEST_FACE * max(width, height) / SIDE:
        return None
    down /= span
    across = np.array([down[1], -down[0]])  # towards the right of the picture
    if abs((nose - eyes) @ across) > 0.15 * np.linalg.norm(points[1] - points[0]):
        return None  # turned to the side
    middle, half = eyes + 0.335 * span * down, 1.4 * span
    spot = (middle + (_U * half * 0.74)[..., None] * across + (_V * half)[..., None] * down)
    blur = max(0.3, half / len(_U))
    soft = cv2.GaussianBlur(picture, (0, 0), blur)
    flat = cv2.remap(soft, spot[..., 0].astype(np.float32), spot[..., 1].astype(np.float32),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    level = flat.max(-1)
    light, good = _SCREEN[flat] @ LUMA, (level < 250) & (level > 4)
    whole = good & (_U**2 + _V**2 < 0.92)
    left, right = light[whole & (_U < -0.1)], light[whole & (_U > 0.1)]
    skin = good & _SKIN
    if min(len(left), len(right)) < 100 or skin.sum() < 300:
        return None
    stops = float(np.log2((np.median(left) + 1e-4) / (np.median(right) + 1e-4)))
    azimuth, ratio = _lit_egg(_SLOPE[skin], light[skin])
    x0, y0, x1, y1 = np.array(face.box) * [width, height, width, height]
    beside = _beside(picture, (x0, y0, x1, y1))
    background = float(np.log2((beside + 0.001) / (np.median(light[whole]) + 0.001)))
    known = abs(azimuth) >= 25 or ratio < 1.15
    return FaceLight(stops, azimuth, ratio if known else None, background)


def _lit_egg(slope: np.ndarray, light: np.ndarray) -> tuple[float, float]:
    """Angle of the key light and (key + fill) / fill of the egg nearest to these brightnesses."""
    light = light / np.median(light)
    best = (np.inf, 0.0, 1.0)
    for azimuth in range(-90, 91, 10):
        for up in (0, 25, 45):
            a, e = np.radians(azimuth), np.radians(up)
            key = np.clip(slope @ [np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)], 0, None)
            basis, weight = np.stack([np.ones(len(key)), key], 1), np.ones(len(key))
            for _ in range(3):  # least absolute error, so moles and shine do not pull it
                part = np.linalg.lstsq(basis * weight[:, None], light * weight, rcond=None)[0]
                off = np.abs(light - basis @ part)
                weight = 1 / np.sqrt(np.maximum(off, 0.03))
            if part[1] > 0 and off.mean() < best[0] - 1e-6:
                best = (off.mean(), azimuth, (part[0] + part[1]) / max(part[0], 1e-3))
    return float(best[1]), float(min(best[2], 32.0))


def _beside(picture: np.ndarray, box: tuple) -> float:
    """Median light of what is left and right of a head and above it, down to the chin."""
    height, width = picture.shape[:2]
    x0, y0, x1, y1 = box
    y, x = np.mgrid[:height, :width]
    u, v = abs(x - (x0 + x1) / 2) / (x1 - x0) * 2, abs(y - (y0 + y1) / 2) / (y1 - y0) * 2
    ring = (np.maximum(u, v) < 1.9) & (np.maximum(u, v) > 1.35) & (y < y1)
    return float(np.median(_SCREEN[picture[ring]] @ LUMA)) if ring.any() else 0.0


# ------------------------------------------------------------------------------------------------
# Framing
# ------------------------------------------------------------------------------------------------
def size_name(head: float) -> str:
    """The name of a shot from the head's height as a share of the picture height."""
    return next(name for name, least in SIZES if head >= least)


def face_height(face: detect.Found, shape: tuple[int, ...]) -> float:
    """A face from hairline to chin as a share of the picture height, also when it is cut off."""
    y0, y1 = face.box[1], face.box[3]
    if (y0 > 0.005 and y1 < 0.995) or len(face.points) != 5:
        return y1 - y0
    points = np.array(face.points) * [shape[1] / shape[0], 1.0]
    span = float(np.linalg.norm(points[3:].mean(0) - points[:2].mean(0)))
    return max(y1 - y0, span / 0.358)  # eyes to mouth is 0.358 of a face, measured on two clips


def _framing(pictures: list[np.ndarray], faces: list[list[detect.Found]],
             things: list[list[detect.Found]]) -> dict:
    numbers = {}
    largest = [max(found, key=lambda one: one.box[3] - one.box[1]) for found in faces if found]
    shape = pictures[0].shape
    if largest:
        tall = [face_height(one, shape) for one in largest]
        numbers["face_height"] = float(np.median(tall))
        numbers["head"] = 1.16 * numbers["face_height"]
        numbers["x"] = float(np.median([(one.box[0] + one.box[2]) / 2 for one in largest]))
        numbers["headroom"] = float(np.median([one.box[1] - 0.16 * q for one, q in
                                               zip(largest, tall, strict=True)]))
    else:  # no face: a whole body in the picture tells the size too, 7.7 heads tall
        bodies = [max((one for one in found if one.name == "person"),
                      key=lambda one: one.box[3] - one.box[1], default=None) for found in things]
        whole = [one.box for one in bodies if one and one.box[1] > 0.01 and one.box[3] < 0.985
                 and (one.box[3] - one.box[1]) * shape[0] > 1.6 * (one.box[2] - one.box[0])
                 * shape[1]]
        if whole:
            numbers["head"] = 0.13 * float(np.median([box[3] - box[1] for box in whole]))
            numbers["x"] = float(np.median([(box[0] + box[2]) / 2 for box in whole]))
    mirror, empty = [], []
    for picture in pictures:
        grey = cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY)
        small = cv2.GaussianBlur(cv2.resize(grey, (64, 36), interpolation=cv2.INTER_AREA), (0, 0), 1)
        if small.std() > 2:
            mirror.append(float(cv2.matchTemplate(small, small[:, ::-1].copy(),
                                                  cv2.TM_CCOEFF_NORMED)[0, 0]))
        empty.append(float((_blocks(grey, 16).std((1, 2)) < 4).mean()))
    if mirror:
        numbers["symmetry"] = float(np.median(mirror))
    numbers["empty"] = float(np.median(empty))
    return numbers


def _blocks(grey: np.ndarray, side: int) -> np.ndarray:
    """A picture cut into squares, [n, side, side]."""
    rows, columns = grey.shape[0] // side, grey.shape[1] // side
    cut = grey[:rows * side, :columns * side].reshape(rows, side, columns, side)
    return cut.swapaxes(1, 2).reshape(-1, side, side).astype(np.float32)


# ------------------------------------------------------------------------------------------------
# Camera and movement
# ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class CameraRead:
    """What the camera did in one shot."""

    state: str  # "locked", "moving" or "handheld"
    speed: float  # percent of the picture width per second, of the largest part of the move
    roll_rate: float  # degrees per second, RMS
    moves: tuple[tuple[str, float], ...]  # up to two names with their size in percent of the frame


def still_share(one: np.ndarray, two: np.ndarray) -> float:
    """How much of the textured part of a picture has not moved at all between two frames.

    A camera that moves, moves everything. When a third of the picture stands perfectly still the
    camera does too, however much goes on in front of it.
    """
    a, b = (cv2.GaussianBlur(frame, (0, 0), 1).astype(np.float32) for frame in (one, two))
    both, change = (a + b) / 2, b - a
    x, y = cv2.Sobel(both, cv2.CV_32F, 1, 0) / 8, cv2.Sobel(both, cv2.CV_32F, 0, 1) / 8
    xx, yy, xy, xt, yt, tt = (_blocks(part, 16).mean((1, 2)) for part in
                              (x * x, y * y, x * y, x * change, y * change, change * change))
    solid = xx * yy - xy * xy
    texture = (xx + yy > 4) & (solid > 0.02 * (xx + yy) ** 2)
    if texture.mean() < 0.05:
        return 0.0
    shift = np.hypot(yy * xt - xy * yt, xx * yt - xy * xt)[texture] / solid[texture]
    same = tt[texture] < 2 + 0.05 * (xx + yy)[texture]
    return float((same & (shift < 0.12 * one.shape[1] / SIDE)).mean())


def camera_read(grey: np.ndarray, fps: float, masks: np.ndarray | None = None) -> CameraRead | None:
    """Tell a locked, moving or handheld camera, and name the move. None when nothing can be said.

    `grey` is one shot, [n, h, w]; `masks` is True on people and other things that move by
    themselves. What nobody masked, a turning bottle or a crowd, also looks like a moving camera.
    So every step is measured twice, over the whole picture and at its border only, and the
    reading that explains its points better is kept.
    """
    step = max(1, round(fps / 4))
    if len(grey) < 2 * step + 1:
        return None
    whole = motion.camera(grey, fps, HFOV, masks=masks, step=step)
    ends = [np.clip(np.round(whole.times * fps + side * step / 2).astype(int), 0, len(grey) - 1)
            for side in (-1, 1)]
    still = np.array([still_share(grey[a], grey[b]) > 0.3 for a, b in zip(*ends, strict=True)])
    if still.mean() > 0.9:
        return CameraRead("locked", 0.0, 0.0, ())
    height, width = grey.shape[1:]
    middle = np.zeros(grey.shape, bool)
    middle[:, round(0.2 * height):, round(0.2 * width):round(0.8 * width)] = True
    if masks is not None:
        middle |= masks
    border = motion.camera(grey, fps, HFOV, masks=middle, step=step)
    length = np.gradient(whole.times)
    first, second = _parts(whole, length), _parts(border, length)
    rocks = _rocking(first, second, still)
    better = second["left"] < first["left"]
    parts = {name: np.where(better, second[name], first[name]) for name in first}
    good = np.isfinite(parts["left"]) | still
    if good.mean() < 0.5:
        return None
    parts = {name: np.interp(whole.times, whole.times[good], np.where(still, 0, values)[good])
             for name, values in parts.items()}
    return _judge(parts, length, rocks, first)


def _parts(read: motion.Motion, length: np.ndarray) -> dict[str, np.ndarray]:
    """Pan, tilt and growth in percent of the frame per second, roll in degrees per second.

    `moved` and `left` are how far a point went in one step and how far off the fit it ended, in
    pixels of a 640 wide picture. Steps whose points went every way at once are taken out.
    """
    parts = {"pan": 100 / HFOV * read.pan, "tilt": 100 / HFOV * read.tilt,
             "grow": 100 * read.scale, "roll": read.roll, "left": read.spread}
    parts["moved"] = SIDE / 100 * length * (np.hypot(parts["pan"], parts["tilt"]) + 0.3 * np.abs(
        parts["grow"]) + 0.5 * np.abs(read.roll))
    good = parts["left"] < np.maximum(1.0, 0.4 * parts["moved"])
    return {name: np.where(good, values, np.inf if name == "left" else np.nan)
            for name, values in parts.items()}


def _rocking(first: dict, second: dict, still: np.ndarray) -> bool:
    """Whether the horizon rocks from step to step, which only a hand held camera does.

    Things at different depths can fool one reading into a roll that is not there, but not both
    readings into the same one. So only the part of the rocking that they share is counted.
    """
    one, two = (np.diff(np.where(still, 0.0, read["roll"])) for read in (first, second))
    both = np.isfinite(one) & np.isfinite(two)
    if both.sum() < 3 or not one[both].any() or not two[both].any():
        return False
    shared = float(np.mean(one[both] * two[both]))
    alike = shared / np.sqrt(np.mean(one[both] ** 2) * np.mean(two[both] ** 2))
    left = np.median(first["left"][np.isfinite(first["left"])])
    return bool(alike > 0.6 and np.sqrt(shared / 2) > 0.1 + 0.15 * left)


def _judge(parts: dict[str, np.ndarray], length: np.ndarray, rocks: bool, whole: dict) -> CameraRead:
    """Put a name to a whole shot's steps, by the rules of research notes 05 and 06."""
    names = ("pan", "tilt", "grow")
    path = {name: np.r_[0, np.cumsum(parts[name] * length)] for name in (*names, "roll")}
    speed = max(float(np.median(np.abs(parts[name]))) for name in names)
    rate = float(np.sqrt(np.mean(parts["roll"] ** 2)))
    if not rocks and speed < 0.5 and max(np.ptp(path[name]) for name in names) < 1.0:
        return CameraRead("locked", speed, rate, ())
    known = np.isfinite(whole["moved"])
    left, moved = ((np.median(whole[key][known]) if known.any() else 0.0) for key in ("left", "moved"))
    # A tracker is good to a fifth of a pixel. Leftovers beyond that come from depth.
    travels = None if moved < 5 and left < 0.35 else float(left - 0.2) / max(float(moved), 1.0)
    moves = _names({name: float(path[name][-1]) for name in path}, travels)
    if np.percentile(np.abs(parts["pan"]), 95) > 100:
        moves = [("whip pan", abs(float(path["pan"][-1]))), *moves]
    return CameraRead("handheld" if rocks else "moving", speed, rate, tuple(moves[:2]))


# Turning, travelling, or either, for a positive and a negative amount.
MOVES = {"pan": (("pan right", "pan left"), ("truck right", "truck left"),
                 ("pan or truck right", "pan or truck left")),
         "tilt": (("tilt up", "tilt down"), ("pedestal up", "pedestal down"),
                  ("tilt or pedestal up", "tilt or pedestal down")),
         "grow": (("zoom in", "zoom out"), ("push in", "pull out"),
                  ("push or zoom in", "pull or zoom out"))}


def _names(total: dict[str, float], travels: float | None) -> list[tuple[str, float]]:
    """Names of the parts of a move that reach 5 percent of the frame, the largest first.

    `travels` is the share of the movement that depth explains. A camera that turns or zooms
    leaves none, one that travels past things at different distances leaves some.
    """
    kind = 2 if travels is None or 0.02 < travels < 0.05 else int(travels >= 0.05)
    order = sorted(MOVES, key=lambda name: -abs(total[name]))
    moves = [(MOVES[name][kind][total[name] < 0], abs(total[name])) for name in order
             if abs(total[name]) >= 5]
    turn = total["roll"]
    if abs(turn) >= 3 and 0.5 * abs(turn) > max(abs(total["pan"]), abs(total["tilt"])):
        moves.insert(0, ("roll clockwise" if turn > 0 else "roll counterclockwise", abs(turn)))
    return moves


def _masks(count: int, shape: tuple[int, int], at: list[int],
           things: list[list[detect.Found]]) -> np.ndarray | None:
    """True where people, animals and vehicles are, 10 percent larger, in every frame of a shot.

    They are looked for in a few frames. In between, both neighbours' boxes count.
    """
    if not any(things):
        return None
    height, width = shape
    drawn = np.zeros((len(at), height, width), bool)
    for k, found in enumerate(things):
        for one in found:
            x0, y0, x1, y1 = one.box
            mx, my = 0.1 * (x1 - x0), 0.1 * (y1 - y0)
            drawn[k, max(0, int((y0 - my) * height)):int(np.ceil((y1 + my) * height)),
                  max(0, int((x0 - mx) * width)):int(np.ceil((x1 + mx) * width))] = True
    after = np.searchsorted(at, np.arange(count))
    return drawn[np.clip(after, 0, len(at) - 1)] | drawn[np.clip(after - 1, 0, len(at) - 1)]


def _movement(grey: np.ndarray, fps: float, at: list[int],
              things: list[list[detect.Found]]) -> dict:
    """How lively the picture is, and how fast the largest person or thing crosses it."""
    numbers, gap = {}, max(1, round(0.083 * fps))
    small = [cv2.resize(one, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA).ravel()
             .astype(np.float32) for one in grey[::max(1, gap)]]
    alike = [float(np.corrcoef(a, b)[0, 1]) for a, b in pairwise(small)
             if a.std() > 1 and b.std() > 1]
    if alike:
        numbers["activity"] = 1 - float(np.median(alike))
    flow, speeds = cv2.DISOpticalFlow_create(1), []
    for k, found in zip(at, things, strict=True):
        if not found or k + gap >= len(grey):
            continue
        a, b = (cv2.resize(grey[j], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
                for j in (k, k + gap))
        moved = flow.calc(a, b, None)
        height, width = a.shape
        inside = np.zeros(a.shape, bool)
        for one in found:
            x0, y0, x1, y1 = one.box
            inside[int(y0 * height):int(y1 * height) + 1, int(x0 * width):int(x1 * width) + 1] = True
        if inside.mean() > 0.85:
            continue  # nothing left to compare it with
        x0, y0, x1, y1 = max(found, key=lambda one: (one.box[2] - one.box[0])
                             * (one.box[3] - one.box[1])).box
        body = moved[int(y0 * height):int(y1 * height) + 1, int(x0 * width):int(x1 * width) + 1]
        off = np.median(body.reshape(-1, 2), 0) - np.median(moved[~inside], 0)
        speeds.append(100 * float(np.hypot(*off)) / width * fps / gap)
    if speeds:
        numbers["subject_speed"] = float(np.median(speeds))
    return numbers


# ------------------------------------------------------------------------------------------------
# Texture and bars, on full size pictures
# ------------------------------------------------------------------------------------------------
def grain(luma: np.ndarray) -> tuple[float, float | None] | None:
    """Strength (8-bit steps) and radius (pixels) of the grain, from the flattest fifth of a picture.

    The radius is None when neighbouring pixels are not alike, which means finer than can be told.
    """
    luma = luma.astype(np.float32)
    rest = _blocks(luma - cv2.GaussianBlur(luma, (0, 0), 2), 16)
    level = _blocks(luma, 16)
    usable = (level.mean((1, 2)) > 12) & (level.mean((1, 2)) < 243)
    if usable.sum() < 20:
        return None
    rest, busy = rest[usable], level[usable].std((1, 2))
    rest = rest[busy <= np.percentile(busy, 20)]
    strength = float(np.median(rest.std((1, 2))))
    alike = float(np.mean(rest[:, :, 1:] * rest[:, :, :-1]) / max(np.mean(rest**2), 1e-6))
    if alike < 0.1:
        return strength, None
    return strength, float(1.3 * np.sqrt(-1 / (4 * np.log(min(alike, 0.98)))))


def _halation(picture: np.ndarray) -> float | None:
    """How much redder the surroundings of burnt-out lights are than a little further away."""
    height = picture.shape[0]
    hot = (picture.max(-1) > 240).astype(np.uint8)
    if not 0.0005 < hot.mean() < 0.1:
        return None
    away = cv2.distanceTransform(1 - hot, cv2.DIST_L2, 5) / height
    red = oklab(picture)[..., 1]
    near, far = (away > 0.005) & (away < 0.02), (away > 0.04) & (away < 0.06)
    return float(red[near].mean() - red[far].mean()) if near.any() and far.any() else None


def _bars(luma: np.ndarray) -> tuple[float, float, float, float] | None:
    """Black at the top, bottom, left and right, as shares. None for a black picture."""
    out = []
    for lines in (np.percentile(luma, 98, 1), np.percentile(luma, 98, 0)):
        lit = np.flatnonzero(lines > 12)
        if not len(lit):
            return None
        out += [lit[0] / len(lines), 1 - (lit[-1] + 1) / len(lines)]
    return tuple(out)


def _crop(frame: np.ndarray, bars: tuple[float, float, float, float]) -> np.ndarray:
    height, width = frame.shape[:2]
    top, bottom, left, right = (share + 0.004 if share else 0.0 for share in bars)
    return frame[int(np.ceil(top * height)):height - int(np.ceil(bottom * height)),
                 int(np.ceil(left * width)):width - int(np.ceil(right * width))]


def _full_size(path: Path, shots: list[Shot]) -> tuple[float, float, float, float]:
    """Read one full size picture from up to 60 shots: texture into the shots, bars returned."""
    chosen = {(shots[k].first + shots[k].last) // 2: shots[k] for k in
              np.unique(np.linspace(0, len(shots) - 1, min(60, len(shots))).round().astype(int))}
    seen = []
    for number, frame in media.pick_frames(path, list(chosen)):
        luma = (frame @ LUMA).astype(np.float32)
        bars = _bars(luma)
        if bars is None:
            continue
        seen.append(bars)
        picture, numbers = _crop(frame, bars), chosen[number].numbers
        found = grain(_crop(luma, bars))
        if found:
            numbers["grain"] = found[0]
            numbers["grain_px"] = np.nan if found[1] is None else found[1]
        grey = cv2.resize(cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), None, fx=SIDE / max(luma.shape),
                          fy=SIDE / max(luma.shape), interpolation=cv2.INTER_AREA)
        if grey.std() > 2:
            numbers["sharpness"] = float(cv2.Laplacian(grey, cv2.CV_32F).var() / grey.var())
        glow = _halation(picture)
        if glow is not None:
            numbers["halation"] = glow
    if not seen:
        return 0.0, 0.0, 0.0, 0.0
    # A dark shot hides where the bars end, so believe the shots that show the most picture.
    usual = np.percentile(np.array(seen), 20, axis=0)
    return tuple(float(share) if share > 0.01 else 0.0 for share in usual)


def _edges_and_focus(picture: np.ndarray, faces: list[detect.Found]) -> dict:
    """Corners against the middle in stops, and how much sharper a face is than what is round it."""
    height, width = picture.shape[:2]
    light = _SCREEN[picture] @ LUMA
    y, x = height // 8, width // 8
    corners = np.concatenate([light[:y, :x], light[:y, -x:], light[-y:, :x], light[-y:, -x:]])
    middle = light[3 * y:5 * y, 3 * x:5 * x]
    numbers = {"vignette": float(np.log2((middle.mean() + 0.001) / (corners.mean() + 0.001)))}
    if faces:
        x0, y0, x1, y1 = np.array(max(faces, key=lambda one: one.box[3] - one.box[1]).box) * [
            width, height, width, height]
        if y1 - y0 >= SMALLEST_FACE:
            edges = cv2.Laplacian(cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), cv2.CV_32F) ** 2
            v, u = np.mgrid[:height, :width]
            out = np.maximum(abs(u - (x0 + x1) / 2) / (x1 - x0), abs(v - (y0 + y1) / 2) / (y1 - y0))
            ring = (out > 0.8) & (out < 1.4) & (v < y1)
            if ring.sum() > 500:
                numbers["focus"] = float(edges[out < 0.5].mean() / (edges[ring].mean() + 0.1))
    return numbers


# ------------------------------------------------------------------------------------------------
# Sound
# ------------------------------------------------------------------------------------------------
def sound_of(path: Path, clip: media.Clip) -> dict:
    """Loudness, range and peak as broadcasters measure them, and the share of silence."""
    if not clip.has_audio:
        return {}
    done = media.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path), "-vn", "-af",
                      "silencedetect=noise=-50dB:d=0.3,ebur128=peak=true", "-f", "null", "-"])
    text = done.stderr.decode("utf-8", "replace")
    summary, numbers = text[text.rfind("Summary:"):], {}
    for name, pattern in (("loudness", r"I:\s+(-?[\d.]+) LUFS"), ("range", r"LRA:\s+(-?[\d.]+) LU"),
                          ("true_peak", r"Peak:\s+(-?[\d.]+) dBFS")):
        found = re.search(pattern, summary)
        if found:
            numbers[name] = float(found.group(1))
    if numbers.get("loudness", 0) <= -69:  # the meter's floor: nothing but silence
        numbers = {}
    quiet = sum(float(one) for one in re.findall(r"silence_duration: ([\d.]+)", text))
    numbers["silence"] = min(1.0, quiet / clip.seconds) if clip.seconds else 0.0
    return numbers


# ------------------------------------------------------------------------------------------------
# Reading a clip
# ------------------------------------------------------------------------------------------------
def _shots(clip: int, sig: cuts.Signal, found: list[cuts.Cut]) -> list[Shot]:
    """The stretches between cuts, without black at the two ends of the clip."""
    lit = np.flatnonzero(~sig.black)
    if not len(lit):
        return []
    begin, end = int(lit[0]), int(lit[-1]) + 1
    marks = [(round(cut.at * sig.fps), cut.kind == "soft") for cut in found]
    marks = [(begin, False), *(mark for mark in marks if begin < mark[0] < end)]
    out = []
    for k, (first, soft) in enumerate(marks):
        last = marks[k + 1][0] if k + 1 < len(marks) else end
        if last > first:
            out.append(Shot(clip, first, last, first / sig.fps, last / sig.fps, soft))
    return out


def _inside(shots: list[Shot], k: int, fps: float) -> list[int]:
    """Frames of a shot to look at: spread evenly, and clear of a dissolve at either end."""
    shot = shots[k]
    count = shot.last - shot.first
    margin = min(round(0.35 * fps), count // 4)
    first = shot.first + (margin if shot.soft else 0)
    last = shot.last - (margin if k + 1 < len(shots) and shots[k + 1].soft else 0)
    many = int(np.clip(round(shot.seconds), *SAMPLES))
    return sorted({int(first + (last - first) * (j + 1) / (many + 1)) for j in range(many)})


def _why_not_colour(clip: media.Clip, shots: list[Shot]) -> str:
    """Colour in an HDR or ungraded file means something else than it does on screen."""
    if clip.colour.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        return "the file is HDR, so convert it to BT.709 first"
    rows = [shot.numbers for shot in shots if "black" in shot.numbers]
    if rows:
        black, white, chroma = (float(np.median([row[key] for row in rows]))
                                for key in ("black", "white", "chroma"))
        if black > 40 and white < 200 and chroma < 0.04:
            return "the picture looks ungraded (log): grey, flat and without black or white"
    return ""


def _trust(clip: media.Clip) -> str:
    """Whether grain and sharpness can have survived, from the bits spent on each pixel."""
    bits = clip.path.stat().st_size * 8 / max(clip.seconds, 0.04) - 128_000 * clip.has_audio
    each = bits / (clip.width * clip.height * max(clip.fps, 1))
    return "low" if each >= (0.2 if clip.codec in ("hevc", "av1", "vp9") else 0.25) else "none"


def _look(shot: Shot, pictures: list[np.ndarray], at: list[int], grey: np.ndarray,
          fps: float) -> None:
    """Measure one shot. `at` holds the place of each picture among the grey frames."""
    faces = [detect.faces(picture) for picture in pictures]
    things = [detect.objects(picture, names=MOVERS) for picture in pictures]
    numbers = shot.numbers
    colour, shot.colours = _colour(pictures, faces)
    numbers |= colour | _framing(pictures, faces, things)
    lit = []
    for picture, found in zip(pictures, faces, strict=True):
        if found:
            lit.append(face_light(picture, max(found, key=lambda one: one.box[3] - one.box[1])))
    lit = [one for one in lit if one]
    if lit:
        numbers["light"] = float(np.median([one.stops for one in lit]))
        numbers["azimuth"] = float(np.median([one.azimuth for one in lit]))
        numbers["background"] = float(np.median([one.background for one in lit]))
        ratios = [one.ratio for one in lit if one.ratio is not None]
        if ratios:
            numbers["set_ratio"] = float(np.median(ratios))
    edges = [_edges_and_focus(picture, found) for picture, found in zip(pictures, faces, strict=True)]
    for key in ("vignette", "focus"):
        values = [one[key] for one in edges if key in one]
        if values:
            numbers[key] = float(np.median(values))
    inside = [(place, found) for place, found in zip(at, things, strict=True)
              if 0 <= place < len(grey)]
    places, seen = [one[0] for one in inside], [one[1] for one in inside]
    numbers |= _movement(grey, fps, places, seen)
    masks = _masks(len(grey), grey.shape[1:], places, seen) if places else None
    read = camera_read(grey, fps, masks)
    if read:
        numbers |= {"camera": read.state, "speed": read.speed, "roll_rate": read.roll_rate,
                    "moves": read.moves}


def read_clip(number: int, path: Path, listed: list[cuts.Cut] | None = None) -> Reel:
    """Measure every shot of one clip. `listed` is a cut list a person has checked."""
    clip = media.probe(path)
    if not clip.fps or not clip.frames:
        raise media.ToolError(f"{path} has no moving picture")
    sig = cuts.signal(path)
    found = cuts.find(sig) if listed is None else listed
    shots = _shots(number, sig, found)
    if not shots:
        raise media.ToolError(f"{path} is black from start to end")
    bars, fps = _full_size(path, shots), sig.fps
    wanted = [_inside(shots, k, fps) for k in range(len(shots))]
    scale = SIDE / max(clip.width, clip.height)
    size = [max(2, 2 * round(side * min(scale, 1.0) / 2)) for side in (clip.width, clip.height)]
    k, pictures, grey, reach = 0, [], [], round(LONGEST * fps / 2)
    for n, frame in enumerate(media.read_frames(path, width=size[0], height=size[1], fps=clip.fps)):
        if k == len(shots):
            break
        shot = shots[k]
        if n < shot.first:
            continue
        if n in (shot.first, (shot.first + shot.last) // 2, shot.last - 1):
            shot.thumbs.append(cv2.resize(frame, None, fx=160 / size[0], fy=160 / size[0],
                                          interpolation=cv2.INTER_AREA))
        picture = _crop(frame, bars)
        if n in wanted[k]:
            pictures.append(picture.copy())
        middle = (shot.first + shot.last) // 2
        if abs(n - middle) <= reach:
            grey.append(cv2.cvtColor(np.ascontiguousarray(picture), cv2.COLOR_RGB2GRAY))
        if n == shot.last - 1:
            _look(shot, pictures, [one - max(shot.first, middle - reach) for one in wanted[k]],
                  np.array(grey), fps)
            k, pictures, grey = k + 1, [], []
    shots = [shot for shot in shots if shot.colours is not None]
    shape = (clip.width * (1 - bars[2] - bars[3])) / (clip.height * (1 - bars[0] - bars[1]))
    return Reel(clip, shots, found, listed is not None, shape, _trust(clip),
                _why_not_colour(clip, shots), sound_of(path, clip))


# ------------------------------------------------------------------------------------------------
# From shots to a style
# ------------------------------------------------------------------------------------------------
Stat = Callable[[np.ndarray], np.ndarray]  # works along the last axis and skips what is missing


def _mean(x: np.ndarray) -> np.ndarray:
    return np.nanmean(x, -1)


def _median(x: np.ndarray) -> np.ndarray:
    return np.nanmedian(x, -1)


def _at(percent: float) -> Stat:
    return lambda x: np.nanpercentile(x, percent, -1)


def _redrawn(clips: np.ndarray, times: int = 2000) -> np.ndarray:
    """Shot numbers for `times` made-up sets: clips drawn first, then shots in each. -1 pads."""
    draw = np.random.default_rng(0)
    groups = [np.flatnonzero(clips == one) for one in np.unique(clips)]
    out = np.full((times, len(groups) * max(map(len, groups))), -1)
    for row in out:
        picks = [draw.choice(groups[k], len(groups[k])) for k in draw.integers(0, len(groups),
                                                                               len(groups))]
        together = np.concatenate(picks)
        row[:len(together)] = together
    return out


def _interval(values: np.ndarray, stat: Stat, redrawn: np.ndarray) -> list[float] | None:
    """95 percent interval of a statistic, or None with fewer than three shots."""
    if np.isfinite(values).sum() < 3:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # a set may hold no measured shot at all
        many = stat(np.append(values, np.nan)[redrawn])
    low, high = np.nanpercentile(many, [2.5, 97.5])
    if set(np.unique(values[np.isfinite(values)])) <= {0.0, 1.0}:
        # Redrawing 13 of 13 always gives 13 of 13. The usual interval for a share knows better.
        n, share = np.isfinite(values).sum(), np.nanmean(values)
        middle, reach = share + 1.92 / n, 1.96 * np.sqrt(share * (1 - share) / n + 0.96 / n**2)
        low = min(low, (middle - reach) / (1 + 3.84 / n))
        high = max(high, (middle + reach) / (1 + 3.84 / n))
    return [float(low), float(high)]


def _confidence(count: int, clips: int, value: object, ci95: list | None, trust: str) -> str:
    levels = ("none", "low", "medium", "high")
    level = "low" if count < 20 or clips < 3 else "medium"
    if level == "medium" and count > 60 and isinstance(value, float) and ci95 and value and max(
            ci95[1] - value, value - ci95[0]) <= 0.25 * abs(value):
        level = "high"
    return min(level, trust, key=levels.index)


def _tidy(value: object) -> object:
    """Round for reading: three figures are more than these numbers deserve."""
    if isinstance(value, dict):
        return {key: _tidy(one) for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [_tidy(one) for one in value]
    if isinstance(value, (float, np.floating)):
        return float(f"{value:.3g}") if abs(value) < 1000 else round(float(value))
    return value


class _Book:
    """Collects the fields of a style and remembers why some are missing."""

    def __init__(self, shots: list[Shot]) -> None:
        self.shots, self.out, self.missing = shots, {}, dict(NEVER)
        self.clips = np.array([shot.clip for shot in shots])
        self.redrawn = _redrawn(self.clips)

    def row(self, key: str) -> np.ndarray:
        return np.array([float(shot.numbers.get(key, np.nan)) for shot in self.shots])

    def put(self, name: str, value: object, count: int, ci95: object = None, *,
            clips: int | None = None, trust: str = "high") -> None:
        unit, usual, goes_to = FIELDS[name]
        group, key = name.split(".")
        clips = len(set(self.clips.tolist())) if clips is None else clips
        self.out.setdefault(group, {})[key] = {
            "value": _tidy(value), "unit": unit, "n": int(count), "ci95": _tidy(ci95),
            "usual": _tidy(usual), "confidence": _confidence(count, clips, value, ci95, trust),
            "goes_to": goes_to.split()}

    def add(self, name: str, values: np.ndarray, stat: Stat = _median, *, trust: str = "high",
            why: str = "no shot allowed it") -> None:
        """One number over all shots, with its interval."""
        count = int(np.isfinite(values).sum())
        if not count:
            self.missing[name] = why
            return
        good = values[np.isfinite(values)]
        self.put(name, float(stat(good)), count, _interval(values, stat, self.redrawn), trust=trust)


def gather(name: str, reels: list[Reel], *, source: str = "", rights: str = "") -> dict:
    """Turn measured clips into the style, as FORMATS.md describes it."""
    shots = [shot for reel in reels for shot in reel.shots]
    book = _Book(shots)
    _put_cuts(book, reels)
    plain = [not reels[shot.clip].skip_colour for shot in shots]
    why = next((reel.skip_colour for reel in reels if reel.skip_colour), "no shot allowed it")
    _put_colour(book, np.array(plain), why)
    _put_light(book, np.array(plain), why)
    _put_camera(book)
    _put_framing(book)
    _put_texture(book, reels)
    _put_sound(book, reels)
    order = [{"clip": shot.clip + 1, "start": round(shot.start, 3), "seconds": round(shot.seconds, 3),
              "begins": "soft" if shot.soft else "hard",
              "size": size_name(shot.numbers["head"]) if "head" in shot.numbers else None,
              "camera": shot.numbers.get("camera"),
              "moves": [one[0] for one in shot.numbers.get("moves", ())]} for shot in shots]
    clips = [{"file": reel.clip.path.name, "seconds": round(reel.clip.seconds, 2),
              "width": reel.clip.width, "height": reel.clip.height, "fps": round(reel.clip.fps, 3),
              "source": source, "rights": rights, "shots": len(reel.shots),
              "cuts_checked_by_a_person": reel.reviewed} for reel in reels]
    return {"format": "previs-style/1", "name": name, "measured_on": datetime.now(UTC).date().isoformat(),
            "clips": clips, "shots": len(shots), **book.out, "not_measured": book.missing,
            "order": order}


def _put_cuts(book: _Book, reels: list[Reel]) -> None:
    seconds = np.array([shot.seconds for shot in book.shots])
    trust = "medium" if all(reel.reviewed for reel in reels) else "low"
    trust = "high" if trust == "medium" else "medium"
    for key, stat in (("mean", _mean), ("median", _median), ("p10", _at(10)), ("p90", _at(90))):
        book.add(f"cuts.{key}", seconds, stat, trust=trust)
    book.add("cuts.under_1s", (seconds < 1).astype(float), _mean, trust=trust)
    book.add("cuts.over_5s", (seconds > 5).astype(float), _mean, trust=trust)
    enough = "low" if len(seconds) >= 20 else "none"
    if len(seconds) >= 3:
        book.add("cuts.sigma_ln", np.log(seconds), lambda x: np.nanstd(x, -1), trust=enough)
    else:
        book.missing["cuts.sigma_ln"] = "it needs three shots"
    pairs = [(a, b) for a, b in zip(book.shots, book.shots[1:], strict=False) if a.clip == b.clip]
    if len(pairs) >= 8:
        logs = np.log([[a.seconds, b.seconds] for a, b in pairs]).T
        link = float(np.corrcoef(logs)[0, 1])
        reach = 1.96 / np.sqrt(len(pairs) - 3)
        ends = [float(np.tanh(np.arctanh(np.clip(link, -0.99, 0.99)) + s * reach)) for s in (-1, 1)]
        book.put("cuts.neighbour_corr", link, len(pairs), ends,
                 trust="low" if len(pairs) >= 60 else "none")
    else:
        book.missing["cuts.neighbour_corr"] = "it needs eight cuts"
    later = [shot for k, shot in enumerate(book.shots)
             if k and book.shots[k - 1].clip == shot.clip]
    soft = np.array([float(shot.soft) if shot in later else np.nan for shot in book.shots])
    book.add("cuts.gradual", soft, _mean, trust="medium", why="there is no cut")
    names = [(GROUPS[size_name(one.numbers["head"])] if "head" in one.numbers else None)
             for one in book.shots]
    count = Counter((a, b) for a, b, shot in zip(names, names[1:], book.shots[1:], strict=False)
                    if a and b and shot in later)
    if count:
        table = {a: {b: count[a, b] for b in ("close", "medium", "wide")}
                 for a in ("close", "medium", "wide")}
        total = sum(count.values())
        book.put("cuts.size_moves", table, total, trust="low" if total >= 60 else "none")
    else:
        book.missing["cuts.size_moves"] = "no two neighbouring shots show a person's size"


def _put_colour(book: _Book, plain: np.ndarray, why: str) -> None:
    shots = [shot for shot, good in zip(book.shots, plain, strict=True) if good]
    keys = ("neutral", "chroma", "split_b", "black", "white", "contrast")
    if not shots:
        for key in ("families", "orange_no_faces", "palette", "hue_gap", *keys):
            book.missing[f"colour.{key}"] = why
        return
    for key in keys:
        book.add(f"colour.{key}", np.where(plain, book.row(key), np.nan))
    for name, source in (("families", "families"), ("orange_no_faces", "families_no_faces")):
        table = np.array([shot.numbers[source] if good else np.full(len(FAMILIES), np.nan)
                          for shot, good in zip(book.shots, plain, strict=True)])
        padded = np.vstack([table, np.full(len(FAMILIES), np.nan)])[book.redrawn]
        many = np.nansum(padded, 1)
        many /= np.maximum(many.sum(1, keepdims=True), 1e-9)
        ends = np.percentile(many, [2.5, 97.5], axis=0) if len(shots) >= 3 else None
        share = np.nansum(table, 0) / max(np.nansum(table), 1e-9)
        if name == "families":
            book.put("colour.families", dict(zip(FAMILIES, share.tolist(), strict=True)), len(shots),
                     None if ends is None else dict(zip(FAMILIES, ends.T.tolist(), strict=True)))
        else:
            book.put("colour.orange_no_faces", float(share[1]), len(shots),
                     None if ends is None else ends[:, 1].tolist())
    found = palette(shots)
    book.put("colour.palette", found, len(shots))
    strong = []
    for one in found:
        lab = oklab(_from_hex(one["hex"]))
        if np.hypot(lab[1], lab[2]) >= 0.03 and not one.get("accent"):
            strong.append(float(np.degrees(np.arctan2(lab[2], lab[1]))))
    if len(strong) >= 2:
        gap = abs(strong[0] - strong[1]) % 360
        book.put("colour.hue_gap", float(min(gap, 360 - gap)), len(shots), trust="medium")
    else:
        book.missing["colour.hue_gap"] = "fewer than two of the main colours have a hue"


def _put_light(book: _Book, plain: np.ndarray, why: str) -> None:
    light = np.where(plain, book.row("light"), np.nan)
    why = "no face was large enough and turned to the camera" if plain.any() else why
    book.add("light.face", np.abs(light), trust="medium", why=why)
    sided = np.where(np.abs(light) >= 0.25, (light > 0).astype(float), np.nan)
    book.add("light.left_share", sided, _mean, trust="medium",
             why="no face has a brighter side" if np.isfinite(light).any() else why)
    for key in ("set_ratio", "azimuth", "background"):
        row = np.where(plain, book.row(key), np.nan)
        if key == "azimuth":  # an even light has no direction
            row = np.where(np.abs(light) >= 0.25, np.abs(row), np.nan)
        reason = why
        if np.isfinite(light).any():
            reason = ("the light stands too near the lens to tell" if key == "set_ratio"
                      else "no face has a brighter side")
        book.add(f"light.{key}", row, trust="low" if key == "set_ratio" else "medium", why=reason)
    book.add("light.picture_key", np.where(plain, book.row("picture_key"), np.nan), why=why)


def _put_camera(book: _Book) -> None:
    states = [shot.numbers.get("camera") for shot in book.shots]
    known = np.array([state is not None for state in states])
    why = "the shots are too short or give nothing to follow"
    for name in ("locked", "moving", "handheld"):
        book.add(f"camera.{name}", np.where(known, [float(state == name) for state in states],
                                            np.nan), _mean, trust="medium", why=why)
    moving = np.array([state == "moving" for state in states])
    book.add("camera.speed", np.where(moving, book.row("speed"), np.nan), trust="medium",
             why="no shot has a moving camera")
    shaky = np.array([state == "handheld" for state in states])
    book.add("camera.roll_rate", np.where(shaky, book.row("roll_rate"), np.nan), trust="medium",
             why="no shot is handheld")
    kinds: dict[str, list[tuple[float, float]]] = {}
    for shot in book.shots:
        for name, size in shot.numbers.get("moves", ()):
            kinds.setdefault(name, []).append((size, size / shot.seconds))
    table = {name: {"shots": len(rows), "percent": float(np.median([row[0] for row in rows])),
                    "per_second": float(np.median([row[1] for row in rows]))}
             for name, rows in sorted(kinds.items(), key=lambda one: -len(one[1]))}
    if known.any():
        book.put("camera.moves", table, int(known.sum()), trust="medium")
    else:
        book.missing["camera.moves"] = why


def _put_framing(book: _Book) -> None:
    faces, no_face = book.row("face_height"), "no face was found"
    if np.isfinite(faces).any():
        levels = {"p10": 10, "p50": 50, "p90": 90}
        good = faces[np.isfinite(faces)]
        ends = {key: _interval(faces, _at(p), book.redrawn) for key, p in levels.items()}
        book.put("framing.face_height", {key: float(np.percentile(good, p)) for key, p in
                                         levels.items()}, len(good), ends)
    else:
        book.missing["framing.face_height"] = no_face
    heads = book.row("head")
    if np.isfinite(heads).any():
        names = [size_name(one) if np.isfinite(one) else None for one in heads]
        value, ends = {}, {}
        for name, _ in SIZES:
            row = np.array([np.nan if one is None else float(one == name) for one in names])
            value[name] = float(np.nanmean(row))
            ends[name] = _interval(row, _mean, book.redrawn)
        book.put("framing.sizes", value, int(np.isfinite(heads).sum()), ends)
    else:
        book.missing["framing.sizes"] = "no face or whole person was found"
    x = book.row("x")
    third = np.minimum(abs(x - 1 / 3), abs(x - 2 / 3)) <= 0.05
    for name, row in (("thirds", third), ("centred", abs(x - 0.5) <= 0.05)):
        book.add(f"framing.{name}", np.where(np.isfinite(x), row.astype(float), np.nan), _mean,
                 why="no face or whole person was found")
    book.add("framing.headroom", book.row("headroom"), why=no_face)
    book.add("framing.symmetry", book.row("symmetry"))
    book.add("framing.empty", book.row("empty"))
    book.add("motion.activity", book.row("activity"))
    book.add("motion.subject_speed", book.row("subject_speed"), trust="low",
             why="no person, animal or vehicle was found")


def _put_texture(book: _Book, reels: list[Reel]) -> None:
    shapes = [reel.shape for reel in reels]
    book.put("texture.shape", float(np.median(shapes)), len(shapes), clips=len(shapes))
    trust = "none" if any(reel.trust == "none" for reel in reels) else "low"
    grain_row = book.row("grain")
    for key in ("grain", "grain_px", "sharpness", "halation"):
        book.add(f"texture.{key}", grain_row if key == "grain" else book.row(key), trust=trust,
                 why={"grain_px": "the grain is finer than a pixel or gone",
                      "halation": "no shot has small burnt-out lights"}.get(key, "no flat areas"))
    book.add("texture.focus", book.row("focus"), trust="low", why="no face was large enough")
    vignette = book.row("vignette")
    book.add("texture.vignette", vignette, _mean,
             trust="low" if np.isfinite(vignette).sum() >= 30 else "none")


def _put_sound(book: _Book, reels: list[Reel]) -> None:
    """Sound belongs to a clip, not to a shot, so here n counts clips."""
    for key in ("loudness", "true_peak", "range", "silence"):
        values = [reel.sound[key] for reel in reels if key in reel.sound]
        if not values:
            book.missing[f"sound.{key}"] = ("the clips have no sound" if not any(
                reel.clip.has_audio for reel in reels) else "the soundtrack is silent")
            continue
        short = any(reel.clip.seconds < 60 for reel in reels)
        trust = "none" if key == "range" and short else "high"
        book.put(f"sound.{key}", float(np.median(values)), len(values),
                 [min(values), max(values)] if len(values) >= 3 else None, trust=trust)


# ------------------------------------------------------------------------------------------------
# Using a style
# ------------------------------------------------------------------------------------------------
def load_style(path: str | Path) -> dict:
    """Read a style.json, or the one in a folder."""
    path = Path(path)
    path = path / "style.json" if path.is_dir() else path
    try:
        style = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        raise media.ToolError(f"no such file: {path}") from None
    except ValueError as error:
        raise media.ToolError(f"{path} is not JSON: {error}") from None
    if not isinstance(style, dict) or style.get("format") != "previs-style/1":
        raise media.ToolError(f"{path} is not a previs style")
    return style


def side(one: dict | None) -> int:
    """-1 when a field lies under its ordinary range, 1 when over it, 0 inside or unknown."""
    if not one or one["confidence"] == "none" or not isinstance(one["value"], (int, float)) \
            or not one["usual"]:
        return 0
    low, high = one["usual"]
    return -1 if one["value"] < low else int(one["value"] > high)


def beyond(one: dict | None) -> list[str]:
    """The keys of a table, such as the hue families, that lie over their ordinary range."""
    if not one or one["confidence"] == "none" or not isinstance(one["usual"], dict):
        return []
    return [key for key, value in one["value"].items() if value > one["usual"][key][1]]


def words(style: dict) -> list[str]:
    """Sentences for a prompt: only what differs from ordinary footage, and never a number.

    Video models ignore degrees, ratios and hex codes but follow plain words for the look of the
    light, named colours and one simple camera move.
    """
    def get(name: str) -> dict | None:
        group, key = name.split(".")
        one = style.get(group, {}).get(key)
        return one if one and "words" in one["goes_to"] else None

    return [*_light_words(get), *_colour_words(get), *_camera_words(get)]


def _light_words(get: Callable[[str], dict | None]) -> list[str]:
    said, face, left = [], get("light.face"), get("light.left_share")
    hand = {-1: "right", 1: "left"}.get(side(left), "")
    if side(face) < 0:
        said.append("Flat, even light on the faces, with no shadow side.")
    elif side(face) > 0:
        depth = ("half the face falls into shadow" if face["value"] > 2 else
                 "the face has a clear shadow side")
        said.append(f"Light comes from the {hand} of the picture and {depth}." if hand else
                    f"Light comes from one side and {depth}.")
    elif hand and face and face["value"] >= 0.5:
        said.append(f"Soft light from the {hand} of the picture, one side of the face slightly "
                    "darker.")
    behind = side(get("light.background"))
    if behind:
        said.append("People are backlit, the background brighter than their faces." if behind > 0
                    else "Behind the people the background falls off into darkness.")
    key = side(get("light.picture_key"))
    if key:
        said.append("Bright, high-key pictures with few shadows." if key > 0 else
                    "Dark, low-key pictures with small areas of light.")
    return said


def _colour_words(get: Callable[[str], dict | None]) -> list[str]:
    said, chroma = [], side(get("colour.chroma"))
    if chroma:
        said.append("Strong, rich colour." if chroma > 0 else "Muted colour.")
    main = get("colour.palette")
    if main and (beyond(get("colour.families")) or chroma > 0
                 or side(get("colour.orange_no_faces")) > 0):
        names = list(dict.fromkeys(one["name"] for one in main["value"] if not one.get("accent")))
        text = "The colours are " + ", ".join(names[:-1]) + (" and " if names[:-1] else "") + names[-1]
        accent = [one["name"] for one in main["value"] if one.get("accent")]
        said.append(text + (f", with a small accent of {accent[0]}." if accent and accent[0] not in
                            names else "."))
    split = side(get("colour.split_b"))
    if split:
        said.append("Warm highlights over cool shadows." if split > 0 else
                    "Cool highlights over warm shadows.")
    if side(get("colour.black")) > 0:
        said.append("Lifted, milky blacks.")
    return said


VERBS = {"push in": "pushes in", "push or zoom in": "pushes in", "zoom in": "zooms in",
         "pull out": "pulls out", "pull or zoom out": "pulls out", "zoom out": "zooms out",
         "pan left": "pans left", "pan right": "pans right", "truck left": "trucks left",
         "truck right": "trucks right", "pan or truck left": "moves sideways to the left",
         "pan or truck right": "moves sideways to the right", "tilt up": "tilts up",
         "tilt down": "tilts down", "pedestal up": "pedestals up",
         "pedestal down": "pedestals down", "tilt or pedestal up": "moves upwards",
         "tilt or pedestal down": "moves downwards", "roll clockwise": "rolls clockwise",
         "roll counterclockwise": "rolls counterclockwise",
         "whip pan": "whips round to the next view"}


def _camera_words(get: Callable[[str], dict | None]) -> list[str]:
    said = []
    if side(get("camera.locked")) > 0:
        said.append("The camera holds a static shot.")
    if side(get("camera.handheld")) > 0:
        rate = get("camera.roll_rate")
        strong = rate and rate["value"] > 1
        said.append("The camera is handheld and shakes " + ("strongly." if strong else "slightly."))
    moves = get("camera.moves")
    if side(get("camera.moving")) > 0 and moves and moves["value"]:
        name, move = next(iter(moves["value"].items()))
        size = (" with small amplitude" if move["percent"] < 25 else
                " with large amplitude" if move["percent"] > 70 else "")
        speed = (" at slow speed" if move["per_second"] < 6 else
                 " at fast speed" if move["per_second"] > 14 else "")
        said.append(f"The camera {VERBS[name]}{size}{speed}.")
    return said


# ------------------------------------------------------------------------------------------------
# Pages and pictures for people
# ------------------------------------------------------------------------------------------------
def _page(style: dict) -> str:
    """style.md: one page, what differs first."""
    def get(name: str) -> dict | None:
        group, key = name.split(".")
        return style.get(group, {}).get(key)

    def number(name: str, digits: int = 1) -> str:
        one = get(name)
        return "unknown" if one is None else f"{one['value']:.{digits}f}"

    def share(name: str) -> str:
        one = get(name)
        return "unknown" if one is None else f"{100 * one['value']:.0f}%"

    def sure(name: str) -> str:
        one = get(name)
        return (f" ({one['ci95'][0]:.1f} to {one['ci95'][1]:.1f})" if one and one["ci95"] else "")

    clips = style["clips"]
    source = (f"From {len(clips)} clip{'s' * (len(clips) != 1)}, {style['shots']} shots, measured "
              f"{style['measured_on']}. Numbers only. No clip left this machine.")
    legend = ("**Bold** marks what differs from ordinary footage. The rest is not style: leave it "
              "to taste.")
    lines = [f"# Style: {style['name']}", "", source, legend, ""]

    def line(text: str, *names: str) -> None:
        odd = any(side(get(name)) or beyond(get(name)) for name in names)
        lines.append(f"- **{text}**" if odd else f"- {text}")

    lines.append("## Edit")
    line(f"Shots: median {number('cuts.median')} s, mean {number('cuts.mean')}{sure('cuts.mean')} s. "
         f"{share('cuts.under_1s')} under one second, {share('cuts.over_5s')} over five.",
         "cuts.median", "cuts.mean", "cuts.under_1s", "cuts.over_5s")
    if get("cuts.gradual"):
        line(f"Soft cuts: {share('cuts.gradual')} of all cuts.", "cuts.gradual")
    if get("colour.black"):
        line(f"Black point {number('colour.black', 0)}, white point {number('colour.white', 0)}, "
             f"contrast {number('colour.contrast')} stops.", "colour.black", "colour.white",
             "colour.contrast")
    line(f"Picture shape {number('texture.shape', 2)}:1.", "texture.shape")
    if get("sound.loudness"):
        line(f"Sound {number('sound.loudness')} LUFS, peak {number('sound.true_peak')} dBTP, silent "
             f"for {share('sound.silence')} of the time.", "sound.loudness", "sound.true_peak",
             "sound.silence")
    grain_field = get("texture.grain")
    if grain_field and grain_field["confidence"] != "none":
        line(f"Grain {number('texture.grain')} steps of 255.", "texture.grain")
    else:
        lines.append("- Grain, sharpness and glow: the files are too compressed to tell.")

    lines += ["", "## 3D draft"]
    if get("camera.locked"):
        line(f"Camera: {share('camera.locked')} locked, {share('camera.moving')} moving, "
             f"{share('camera.handheld')} handheld.", "camera.locked", "camera.moving",
             "camera.handheld")
    if get("camera.speed"):
        speed = get("camera.speed")["value"]
        line(f"Moves run at {speed:.1f}% of the width per second: at 35 mm a pan of "
             f"{speed / 100 * 57.3 * 36 / 35:.1f} degrees per second, or "
             f"{speed / 100 * 3 * 36 / 35:.2f} m/s sideways at 3 m.", "camera.speed")
    moves = get("camera.moves")
    if moves and moves["value"]:
        lines.append("- Kinds of move: " + ", ".join(
            f"{name} ({row['shots']})" for name, row in moves["value"].items()) + ".")
    tall = get("framing.face_height")
    if tall:
        q, shape = tall["value"], get("texture.shape")["value"]
        away = 0.19 * 35 / (q["p50"] * 36 / shape)
        line(f"Face {100 * q['p50']:.0f}% of the picture height ({100 * q['p10']:.0f} to "
             f"{100 * q['p90']:.0f}): about {away:.1f} m away at 35 mm.", "framing.face_height")
    sizes = get("framing.sizes")
    if sizes:
        common = sorted(sizes["value"].items(), key=lambda one: -one[1])
        line("Sizes: " + ", ".join(f"{name} {100 * part:.0f}%" for name, part in common if part)
             + f". Centred {share('framing.centred')}, on a third {share('framing.thirds')}.",
             "framing.sizes", "framing.centred", "framing.thirds")
    if get("light.face"):
        left = get("light.left_share")
        hand = "" if left is None else f", from the left in {100 * left['value']:.0f}% of shots"
        ratio = get("light.set_ratio")
        text = f"Faces: one side {number('light.face')} stops brighter{hand}"
        if get("light.azimuth"):
            text += f", light {number('light.azimuth', 0)} degrees round"
        text += "" if ratio is None else f", about {ratio['value']:.1f}:1"
        line(f"{text}. Background {float(get('light.background')['value']):+.1f} stops against the "
             "face.", "light.face", "light.left_share", "light.azimuth", "light.set_ratio",
             "light.background")

    lines += ["", "## Still for light and colour"]
    main = get("colour.palette")
    if main:
        lines.append("- " + ", ".join(
            f"{one['name']} {one['hex']} {100 * one['share']:.0f}%" + " (accent)" *
            bool(one.get("accent")) for one in main["value"]) + ".")
        loud = beyond(get("colour.families"))
        if loud:
            lines.append("- **More " + " and ".join(loud) + " than usual.**")
        lines.append("- Attach palette.png and one lit frame of our own.")
    else:
        lines.append("- Colour was not measured.")

    lines += ["", "## Prompt words"]
    lines += [f"- {text}" for text in words(style)] or ["- Nothing here differs enough to say."]

    weak = [f"{group}.{key}" for group, rows in style.items() if group in {
        name.split(".")[0] for name in FIELDS} for key, one in rows.items()
        if one["confidence"] in ("none", "low")]
    total = sum(len(rows) for group, rows in style.items() if group in {
        name.split(".")[0] for name in FIELDS})
    lines += ["", "## Limits"]
    if len(weak) == total:
        lines.append(f"- Every number has low confidence: {style['shots']} shots from {len(clips)} "
                     f"clip{'s' * (len(clips) != 1)} are few. Trust starts at 20 shots and 3 clips.")
    elif weak:
        lines.append("- Low confidence: " + ", ".join(weak) + ".")
    lines.append("- Not measured: " + "; ".join(f"{name} ({why})" for name, why in
                                                style["not_measured"].items()) + ".")
    if not all(clip["cuts_checked_by_a_person"] for clip in clips):
        lines.append("- Nobody has checked the cuts yet. Look at the cut sheets, correct cuts.txt "
                     "and run again with --cuts.")
    lines.append("- Never name the source films, their people or makers in a prompt. Never rebuild "
                 "one of their shots.")
    return "\n".join([*lines, ""])


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size)


def _palette_picture(style: dict, shots: list[Shot], path: Path) -> None:
    """Swatches as wide as their share, their names below, then the colour of every shot in order."""
    main = style["colour"]["palette"]["value"] if "colour" in style and "palette" in style[
        "colour"] else []
    width, tall = 1200, 300
    sheet = Image.new("RGB", (width, tall + 150), "white")
    draw = ImageDraw.Draw(sheet)
    weights = np.maximum([one["share"] for one in main], 0.08) if main else np.ones(0)
    edges = np.r_[0, np.cumsum(weights / max(weights.sum(), 1e-9))] * width
    for one, x0, x1 in zip(main, edges[:-1], edges[1:], strict=True):
        draw.rectangle([round(x0), 0, round(x1) - 1, tall], fill=one["hex"])
        text = f"{one['name'].replace(' ', chr(10))}\n{one['hex']}\n{100 * one['share']:.0f}%"
        draw.multiline_text((round(x0) + 6, tall + 6), text, fill="black", font=_font(15), spacing=2)
    seconds = np.array([shot.seconds for shot in shots])
    edges = np.r_[0, np.cumsum(seconds / seconds.sum())] * width
    for shot, x0, x1 in zip(shots, edges[:-1], edges[1:], strict=True):
        draw.rectangle([round(x0), tall + 100, max(round(x0), round(x1) - 1), tall + 149],
                       fill=to_hex(shot.colours.mean(0)))
    sheet.save(path)


def _cut_sheet(reel: Reel, path: Path) -> None:
    """First, middle and last picture of every shot, to see at a glance what the cuts got wrong."""
    shots = reel.shots
    tall, wide = shots[0].thumbs[0].shape[:2]
    columns = 3 if len(shots) > 3 else 1
    cell = (wide * 3 + 16, tall + 26)
    rows = -(-len(shots) // columns)
    head = 58
    sheet = Image.new("RGB", (cell[0] * columns + 8, head + cell[1] * rows), "#202225")
    draw = ImageDraw.Draw(sheet)
    draw.text((8, 6), f"{reel.clip.path.name}: {len(shots)} shots. Each row of three is the first, "
              "middle and last picture of one shot.", fill="white", font=_font(16))
    draw.text((8, 30), "Three different places in one row: a cut is missing. Two rows that run on: a "
              "cut is too many. ~ marks a soft cut.", fill="#b8bcc2", font=_font(14))
    for k, shot in enumerate(shots):
        x, y = 8 + cell[0] * (k % columns), head + cell[1] * (k // columns)
        mark = "~" if shot.soft else ""
        draw.text((x, y), f"{k + 1}   {mark}{shot.start:.2f} s   {shot.seconds:.2f} s long",
                  fill="#ffd479", font=_font(14))
        for j, thumb in enumerate((shot.thumbs * 3)[:3] if len(shot.thumbs) < 3 else shot.thumbs):
            sheet.paste(Image.fromarray(thumb), (x + j * (wide + 2), y + 20))
    sheet.save(path, quality=88)


# ------------------------------------------------------------------------------------------------
# Cut lists
# ------------------------------------------------------------------------------------------------
def write_cuts(reels: list[Reel], path: Path) -> None:
    """One line per clip: its name, then the second of every cut. ~ marks a soft one."""
    lines = ["# One line per clip: its name, then the second of every cut. ~ marks a soft cut.",
             "# Correct it by hand and run style.py again with --cuts and this file."]
    lines += [" ".join([reel.clip.path.name, *("~" * (cut.kind == "soft") + f"{cut.at:.3f}"
                                              for cut in reel.found)]) for reel in reels]
    path.write_text("\n".join(lines) + "\n", "utf-8")


def read_cuts(path: str | Path) -> dict[str, list[cuts.Cut]]:
    """The cuts of every clip in a cut list, by file name."""
    try:
        text = Path(path).read_text("utf-8")
    except OSError as error:
        raise media.ToolError(f"cannot read the cut list {path}: {error.strerror}") from None
    out = {}
    for row, line in enumerate(text.splitlines(), 1):
        parts = line.replace(",", " ").split()
        if not parts or parts[0].startswith("#"):
            continue
        times = []
        while len(parts) > 1 and re.fullmatch(r"~?\d+(\.\d+)?", parts[-1]):
            times.append(parts.pop())
        name = " ".join(parts).rstrip(":")
        if re.fullmatch(r"~?\d+(\.\d+)?", name):
            raise media.ToolError(f"{path}, line {row}: a line starts with the name of its clip")
        found = [cuts.Cut(float(one.lstrip("~")), 0.0, "soft" if one[0] == "~" else "hard")
                 for one in reversed(times)]
        if any(a.at >= b.at for a, b in pairwise(found)):
            raise media.ToolError(f"{path}, line {row}: the seconds must rise from cut to cut")
        out[Path(name).name] = found
    return out


# ------------------------------------------------------------------------------------------------
# Command line
# ------------------------------------------------------------------------------------------------
def measure(paths: list[str | Path], out: str | Path, *, name: str = "", source: str = "",
            rights: str = "", cut_list: str | Path | None = None,
            say: Callable[[str], None] = lambda text: None) -> dict:
    """Measure clips, write every file into `out` and return the style."""
    for path in paths:
        if "://" in str(path):
            raise media.ToolError(f"{path} is a web address. This tool only reads files on this "
                                  "machine, so that a person decides what may be copied")
    listed = read_cuts(cut_list) if cut_list else {}
    unknown = sorted(set(listed) - {Path(path).name for path in paths})
    if unknown:
        raise media.ToolError(f"the cut list names a clip that was not given: {unknown[0]}")
    reels = []
    for number, path in enumerate(map(Path, paths)):
        say(f"{path.name}: reading")
        reels.append(read_clip(number, path, listed.get(path.name)))
        say(f"{path.name}: {len(reels[-1].shots)} shots")
    style = gather(name or Path(paths[0]).stem, reels, source=source, rights=rights)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "style.json").write_text(json.dumps(style, indent=1) + "\n", "utf-8")
    (out / "style.md").write_text(_page(style), "utf-8")
    _palette_picture(style, [shot for reel in reels for shot in reel.shots], out / "palette.png")
    write_cuts(reels, out / "cuts.txt")
    for number, reel in enumerate(reels, 1):
        _cut_sheet(reel, out / f"cuts-{number}.jpg")
    return style


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read the style of film clips into numbers.")
    parser.add_argument("clips", nargs="+", help="video files on this machine")
    parser.add_argument("--name", default="", help="what to call the style; never a film or a person")
    parser.add_argument("--out", required=True, help="folder for the results")
    parser.add_argument("--cuts", help="a corrected cut list: one line per clip, name and seconds")
    parser.add_argument("--source", default="", help="where the clips came from, stored with them")
    parser.add_argument("--rights", default="", help="their licence or permission, stored with them")
    options = parser.parse_args(argv)
    try:
        style = measure(options.clips, options.out, name=options.name, source=options.source,
                        rights=options.rights, cut_list=options.cuts,
                        say=lambda text: print(text, file=sys.stderr))
    except media.ToolError as error:
        print(f"style: {error}", file=sys.stderr)
        return media.EXIT_ERROR
    print(f"{style['shots']} shots measured. Read {Path(options.out) / 'style.md'}, then check the "
          "cut sheets next to it.")
    return media.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
