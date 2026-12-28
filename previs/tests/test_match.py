"""The film checker, tested on a small stage where the truth is known.

The stage is a hall and a street seen through a pinhole camera. It is drawn twice: in flat colours
as a draft folder in the format of FORMATS.md, and with textures, other colours, grain and coding
as a "generated film", in which faults can be planted one at a time. A guard is drawn as a person,
whom the detector knows. A robot is a box, which only the colour finder can follow.

    python previs/tests/test_match.py --seeds 1 2 3    # plant every fault in three films each
    python previs/tests/test_match.py --clean 10       # false alarms on ten films without one
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from fnmatch import fnmatch
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))

import match
import media
import splice

FPS = 24
SIZE = (640, 272)
SKY = (150, 180, 215)
TILE = 5.0  # metres covered by one texture tile


# ------------------------------------------------------------------------------------------------
# The stage
# ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Box:
    """One thing on the stage: a wall, a crate or a subject. A room is a box seen from inside."""

    name: str  # empty for scenery
    low: tuple
    high: tuple
    colour: tuple
    path: Callable | None = None  # how far it has moved, in metres, at a share of the shot
    inside: bool = False


@dataclass(frozen=True)
class Shot:
    id: str
    seconds: float
    camera: Callable  # (share of the shot, size of the move) -> a camera as in the metrics
    scene: tuple
    cast: tuple


def camera(pos: tuple, yaw: float = 0, pitch: float = 0, roll: float = 0,
           hfov: float = 54.4) -> dict:
    """A camera as in the metrics, looking along -Z, turned right by yaw and up by pitch."""
    y, p = np.radians([yaw, pitch])
    ahead = np.array([np.sin(y) * np.cos(p), np.sin(p), -np.cos(y) * np.cos(p)])
    return {"pos": [float(v) for v in pos], "target": [float(v) for v in np.add(pos, ahead * 5)],
            "focal_mm": float(18 / np.tan(np.radians(hfov) / 2)), "roll": float(roll),
            "hfov": float(hfov)}


def axes(cam: dict) -> tuple:
    pos = np.array(cam["pos"], np.float32)
    f = np.array(cam["target"]) - pos
    f = f / np.linalg.norm(f)
    r = np.cross(f, [0, 1, 0])
    r = r / np.linalg.norm(r)
    u = np.cross(r, f)
    a = np.radians(cam["roll"])
    r, u = r * np.cos(a) + u * np.sin(a), u * np.cos(a) - r * np.sin(a)
    return pos, r, u, f, float(np.tan(np.radians(cam["hfov"]) / 2))


def place(box: Box, share: float) -> tuple:
    shift = np.array(box.path(share) if box.path else (0, 0, 0), np.float32)
    return np.array(box.low, np.float32) + shift, np.array(box.high, np.float32) + shift, shift


def outline(cam: dict, box: Box, share: float, aspect: float) -> tuple | None:
    """The box's outline on the picture as fractions, and its depth. None when behind the camera."""
    pos, r, u, f, half = axes(cam)
    low, high, _ = place(box, share)
    p = np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1])
                  for z in (low[2], high[2])]) - pos
    z = p @ f
    if z.min() < 0.05:
        return None
    x, y = (p @ r) / z / half / 2 + 0.5, 0.5 - (p @ u) / z / half / aspect / 2
    return (x.min(), y.min(), x.max(), y.max()), float((low + high) @ f / 2 - pos @ f)


def cast(cam: dict, boxes: tuple, share: float, width: int, height: int) -> tuple:
    """Which box each pixel sees (one past the last is sky), how far, on which face, and rays."""
    pos, r, u, f, half = axes(cam)
    x = ((np.arange(width, dtype=np.float32) + 0.5) / width * 2 - 1) * half
    y = (1 - (np.arange(height, dtype=np.float32) + 0.5) / height * 2) * half * height / width
    ray = np.stack([f[k] + x * r[k] + y[:, None] * u[k] for k in range(3)]).astype(np.float32)
    inverse = 1 / np.where(np.abs(ray) < 1e-6, np.float32(1e-6), ray)
    index = np.full((height, width), len(boxes), np.int16)
    far = np.full((height, width), np.inf, np.float32)
    face = np.zeros((height, width), np.int8)
    for number, box in enumerate(boxes):
        low, high, _ = place(box, share)
        rows, cols = slice(0, height), slice(0, width)
        if not box.inside and (seen := outline(cam, box, share, height / width)):
            (a, b, c, d), _ = seen
            cols = slice(*np.clip([int(a * width) - 1, int(c * width) + 2], 0, width))
            rows = slice(*np.clip([int(b * height) - 1, int(d * height) + 2], 0, height))
            if cols.start >= cols.stop or rows.start >= rows.stop:
                continue
        part = inverse[:, rows, cols]
        one = (low - pos)[:, None, None] * part
        two = (high - pos)[:, None, None] * part
        near, away = np.minimum(one, two), np.maximum(one, two)
        if box.inside:
            t, side = np.minimum(np.minimum(away[0], away[1]), away[2]), away
            hit = t > 0.02
        else:
            t, side = np.maximum(np.maximum(near[0], near[1]), near[2]), near
            hit = (t > 0.02) & (t < np.minimum(np.minimum(away[0], away[1]), away[2]))
        hit &= t < far[rows, cols]
        which = np.where(side[0] == t, 0, np.where(side[1] == t, 1, 2))
        index[rows, cols][hit] = number
        far[rows, cols][hit] = t[hit]
        face[rows, cols][hit] = which[hit]
    return index, far, face, ray, pos, half


def leaves(rng: np.random.Generator, size: int = 1024) -> np.ndarray:
    """A tile of overlapping shapes of every size, which has the edges and flats of real pictures."""
    tile = np.zeros((size, size, 3), np.float32)
    for r in 6 * (1 - rng.random(5000) * (1 - (6 / 160) ** 2)) ** -0.5:
        shade = np.full(3, rng.normal(0, 1)) + rng.normal(0, 0.35, 3)
        at, turn = rng.random(2) * size, rng.random() * np.pi
        long, short = r, r * rng.uniform(0.3, 1)
        if rng.random() < 0.5:
            angle = np.linspace(0, 2 * np.pi, 14)
            shape = np.stack([np.cos(angle) * long, np.sin(angle) * short], 1)
        else:
            shape = np.array([[-long, -short], [long, -short], [long, short], [-long, short]])
        turned = shape @ np.array([[np.cos(turn), np.sin(turn)], [-np.sin(turn), np.cos(turn)]])
        for dx in (-size, 0, size):
            for dy in (-size, 0, size):
                moved = turned + at + (dx, dy)
                if (moved.max(0) > 0).all() and (moved.min(0) < size).all():
                    cv2.fillPoly(tile, [np.round(moved * 16).astype(np.int32)], shade.tolist(),
                                 cv2.LINE_8, 4)
    return tile + rng.normal(0, 0.12, tile.shape).astype(np.float32)


def person(rng: np.random.Generator, high: int = 600) -> np.ndarray:
    """A standing figure from simple shapes, RGBA. The detector takes it for a person."""
    wide, unit = round(high * 0.3), high / 600
    rgb = np.zeros((high, wide, 3), np.float32)
    solid = np.zeros((high, wide), np.uint8)
    skin = np.array([205, 150, 120]) * rng.uniform(0.6, 1.1)
    shirt, trousers = rng.uniform(40, 190, 3), rng.uniform(25, 90, 3)
    hair = np.array([50, 32, 22]) * rng.uniform(0.6, 2.5)

    def shape(points: list, colour: np.ndarray) -> None:
        spots = np.round([[wide / 2 + x * unit, y * unit] for x, y in points]).astype(np.int32)
        cv2.fillPoly(rgb, [spots], np.asarray(colour, float).tolist(), cv2.LINE_AA)
        cv2.fillPoly(solid, [spots], 255, cv2.LINE_AA)

    def oval(x: float, y: float, rx: float, ry: float, colour: np.ndarray) -> None:
        turn = np.linspace(0, 2 * np.pi, 40)
        shape([(x + rx * np.cos(a), y + ry * np.sin(a)) for a in turn], colour)

    for side in (-1, 1):
        shape([(side * x, y) for x, y in ((46, 300), (4, 300), (8, 570), (40, 570))], trousers)
        oval(side * 28, 582, 28, 16, (30, 25, 25))
        shape([(side * x, y) for x, y in ((58, 112), (82, 130), (88, 300), (66, 300), (52, 170))],
              shirt * 0.85)
        oval(side * 77, 315, 13, 18, skin)
    shape([(-58, 108), (58, 108), (52, 200), (50, 315), (-50, 315), (-52, 200)], shirt)
    oval(0, 110, 58, 16, shirt)
    shape([(-15, 80), (15, 80), (17, 115), (-17, 115)], skin * 0.85)
    oval(0, 48, 36, 44, hair)
    oval(0, 56, 30, 38, skin)
    for side in (-12, 12):
        oval(side, 50, 5, 3, (250, 250, 250))
        oval(side, 50, 3, 3, (30, 20, 20))
        oval(side, 42, 8, 2, hair)
    oval(0, 76, 10, 3, (150, 60, 60))
    oval(0, 62, 3, 6, skin * 0.85)
    light = 1 - 0.35 * np.linspace(-1, 1, wide, dtype=np.float32)
    folds = cv2.resize(rng.normal(0, 0.1, (24, 10)).astype(np.float32), (wide, high),
                       interpolation=cv2.INTER_CUBIC)
    return np.dstack([rgb * (light * (1 + folds))[..., None], solid.astype(np.float32)])


def paste(picture: np.ndarray, sprite: np.ndarray, box: tuple) -> None:
    """Lay a figure over a picture so that it fills `box`, given in fractions."""
    height, width = picture.shape[:2]
    x0, y0, x1, y1 = np.array(box) * [width, height, width, height]
    size = max(2, round(x1 - x0)), max(2, round(y1 - y0))
    small = cv2.resize(sprite, size, interpolation=cv2.INTER_AREA)
    left, top = int(np.floor(x0)), int(np.floor(y0))
    slide = np.float32([[1, 0, x0 - left], [0, 1, y0 - top]])
    small = cv2.warpAffine(small, slide, (size[0] + 1, size[1] + 1))
    rows = slice(max(0, top), min(height, top + size[1] + 1))
    cols = slice(max(0, left), min(width, left + size[0] + 1))
    if rows.start >= rows.stop or cols.start >= cols.stop:
        return
    part = small[rows.start - top:rows.stop - top, cols.start - left:cols.stop - left]
    cover = part[..., 3:] / 255
    picture[rows, cols] = picture[rows, cols] * (1 - cover) + part[..., :3] * cover


def flat(cam: dict, boxes: tuple, share: float, width: int, height: int) -> tuple:
    """The draft's look: one plain colour for each side of a box. Also which box is where."""
    index, _, face, *_ = cast(cam, boxes, share, width, height)
    colour = np.array([b.colour for b in boxes] + [SKY], np.float32)[index]
    shade = (1 - 0.12 * face)[..., None]
    return np.clip(colour * shade, 0, 255).astype(np.uint8), index


class Paint:
    """A photographic look for the stage: textures, tints, exposure. A new one for each seed."""

    def __init__(self, seed: int, contrast: float = 0.2) -> None:
        rng = np.random.default_rng([seed, 7])
        self.levels = [leaves(rng)]
        for _ in range(6):
            self.levels.append(cv2.resize(self.levels[-1], None, fx=0.5, fy=0.5,
                                          interpolation=cv2.INTER_AREA))
        self.offset = (rng.random((64, 2)) * TILE).astype(np.float32)
        self.tint = (rng.uniform(0.5, 1.3, (64, 1)) * rng.uniform(0.85, 1.15, (64, 3)))
        self.tint = self.tint.astype(np.float32)
        self.contrast = contrast
        self.figures = {name: person(rng) for name in ("guard", "stranger")}
        self.last: tuple = (None, None)

    def picture(self, cam: dict, boxes: tuple, share: float, width: int, height: int) -> np.ndarray:
        """One film frame as float RGB, before light, grain and coding."""
        same = json.dumps(cam), boxes, tuple(b.path(share) for b in boxes if b.path), width, height
        if self.last[0] != same:  # a locked shot of a still stage is drawn once
            self.last = same, self._draw(cam, boxes, share, width, height)
        return self.last[1].copy()

    def _draw(self, cam: dict, boxes: tuple, share: float, width: int, height: int) -> np.ndarray:
        index, far, face, ray, pos, half = cast(cam, boxes, share, width, height)
        sky = index == len(boxes)
        far[sky] = 0
        moved = [b.path(share) if b.path else (0, 0, 0) for b in boxes] + [(0, 0, 0)]
        shift = np.array(moved, np.float32)[index] if any(b.path for b in boxes) else None
        hit = [cv2.add(cv2.multiply(ray[k], far), float(pos[k])) for k in range(3)]
        if shift is not None:
            hit = [one - shift[..., k] for k, one in enumerate(hit)]
        spot, size = self.offset[index], self.levels[0].shape[0]
        u = np.where(face == 0, hit[2], hit[0])
        v = np.where(face == 1, hit[2], hit[1])
        u, v = ((a + b) * np.float32(size / TILE) for a, b in ((u, spot[..., 0]), (v, spot[..., 1])))
        # Far walls take a smaller copy of the tile, blended with the next size up or down.
        level = np.log2(np.maximum(far * np.float32(2 * half / width * size / TILE), 1)) + 0.4
        level = np.minimum(level, np.float32(5.99))
        detail = np.zeros((height, width, 3), np.float32)
        for number in range(int(level.min()), min(int(level.max()) + 2, len(self.levels))):
            weight = np.maximum(0, 1 - np.abs(level - number))
            small = np.float32(1 / 2 ** number)
            part = cv2.remap(self.levels[number], u * small, v * small, cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_WRAP)
            cv2.accumulate(cv2.multiply(part, cv2.merge([weight] * 3)), detail)
        named = np.array([bool(b.name) for b in boxes])[:, None]
        tint = np.where(named, 1 + (self.tint[:len(boxes)] - 1) * 0.25, self.tint[:len(boxes)])
        paints = np.array([b.colour for b in boxes], np.float32) * tint
        # One row for each side of each box, so that a pixel is a single look-up.
        paints = np.stack([paints * (1 - 0.12 * side) for side in range(3)], 1).reshape(-1, 3)
        paints = np.concatenate([paints, [[0, 0, 0]] * 3]).astype(np.float32)
        light = cv2.min(cv2.max(detail, -2.5), 2.5)
        out = cv2.multiply(paints[index.astype(np.int32) * 3 + face], 1 + self.contrast * light)
        if sky.any():
            fall = np.linspace(0.75, 1.15, height, dtype=np.float32)[:, None, None]
            out = np.where(sky[..., None], np.array(SKY, np.float32) * fall, out)
        return out


# ------------------------------------------------------------------------------------------------
# The story: a pan with two subjects, a push, a locked shot with an entrance
# ------------------------------------------------------------------------------------------------
def _street() -> tuple:
    out, rng = [Box("", (-60, -0.2, -80), (60, 0, 20), (95, 95, 100))], np.random.default_rng(5)
    for side in (-1, 1):
        z = 9.0
        while z > -50:
            wide, high, x = rng.uniform(5, 9), rng.uniform(5, 12), side * rng.uniform(5, 7)
            shade = tuple(rng.uniform(80, 180) * rng.uniform(0.85, 1.15, 3))
            out.append(Box("", (min(x, x + side * 8), 0, z - wide),
                           (max(x, x + side * 8), high, z - 0.3), shade))
            z -= wide
    return (*out, Box("", (-20, 0, -58), (20, 14, -52), (120, 120, 130)))


def body(name: str, x: float, z: float, height: float, width: float, colour: tuple,
         path: Callable | None = None) -> Box:
    return Box(name, (x - width / 2, 0, z - 0.2), (x + width / 2, height, z + 0.2), colour, path)


HALL = (Box("", (-6, 0, -9), (6, 4.2, 7), (170, 160, 150), inside=True),
        Box("", (-4.6, 0, -6), (-3.4, 1.2, -5), (120, 95, 70)),
        Box("", (3.6, 0, -8), (5, 2.4, -7), (95, 110, 80)),
        Box("", (-1, 2.2, -9), (1.2, 3.6, -8.9), (110, 120, 150)))
STREET = _street()
GUARD, ROBOT = (214, 140, 40), (60, 110, 190)
STORY = (
    Shot("hall", 3.0, lambda s, a=1.0: camera((0, 1.6, 3.5), yaw=a * (12 * s - 6), pitch=-3), HALL,
         (body("guard", -1.5, -2.0, 1.8, 0.55, GUARD, lambda s: (0.7 * s, 0, 0)),
          body("robot", 1.6, -2.4, 1.3, 0.8, ROBOT))),
    Shot("street", 3.5, lambda s, a=1.0: camera((0.2, 1.6, 6 - 3 * a * s)), STREET,
         (body("guard", 0.6, -3.0, 1.8, 0.55, GUARD),)),
    Shot("door", 3.0, lambda s, a=1.0: camera((2.5, 1.5, 3.5), yaw=-22, pitch=-3), HALL,
         (body("robot", 1.0, -2.2, 1.3, 0.8, ROBOT),
          body("guard", -6.5, -2.6, 1.8, 0.55, GUARD, lambda s: (5.6 * s, 0, 0)))),
)
MOVES = ({"name": "pan right", "percent": 22.0}, {"name": "push in", "percent": 40.5}, None)
KINDS = {"guard": "person", "stranger": "person"}  # drawn as people; every other subject is a box
HEAD = (0.3, 4 / 600, 0.7, 94 / 600)  # of the drawn person, as fractions of its box


def draft(folder: Path, size: tuple = SIZE, story: tuple = STORY, kinds: dict = KINDS) -> Path:
    """Write the story as a draft folder: flat pictures, timeline, metrics, facts and passes."""
    (folder / "passes").mkdir(parents=True, exist_ok=True)
    width, height = size
    names = sorted({box.name for shot in story for box in shot.cast})
    shots, facts, ids, depth, start = [], [], [], [], 0
    with media.Writer(folder / "clean.mp4", width, height, FPS) as film:
        for number, shot in enumerate(story, 1):
            count = round(shot.seconds * FPS)
            boxes, lines = shot.scene + shot.cast, []
            for local in range(count):
                share = local / (count - 1)
                cam = shot.camera(share)
                picture, index = flat(cam, boxes, share, width, height)
                film.write(picture)
                objects = {}
                for k, box in enumerate(boxes):
                    seen = index == k
                    if not box.name or not seen.any():
                        continue
                    x, y = np.flatnonzero(seen.any(0)), np.flatnonzero(seen.any(1))
                    full, away = outline(cam, box, share, height / width)
                    low, high, _ = place(box, share)
                    objects[box.name] = {
                        "area": float(seen.mean()), "full": [float(v) for v in full],
                        "box": [x[0] / width, y[0] / height, (x[-1] + 1) / width,
                                (y[-1] + 1) / height],
                        "depth": away, "facing": 0.0,
                        "pos": [float((low[0] + high[0]) / 2), 0.0, float((low[2] + high[2]) / 2)]}
                    if kinds.get(box.name) == "person":
                        wide, high = full[2] - full[0], full[3] - full[1]
                        objects[box.name]["head"] = [
                            float(full[k % 2] + HEAD[k] * (high if k % 2 else wide))
                            for k in range(4)]
                lines.append({"frame": start + local, "shot": number, "local": local,
                              "story": (start + local) / FPS, "cam": cam, "objects": objects})
                small, far, *_ = cast(cam, boxes, share, width // 2, height // 2)
                table = [names.index(b.name) + 1 if b.name else 0 for b in boxes] + [0]
                ids.append(np.array(table, np.uint8)[small])
                far = np.where(np.isfinite(far), np.minimum(far * 100, 65534), 65535)
                depth.append(far.astype("<u2"))
            (folder / f"metrics-shot-{number:02d}.jsonl").write_text(
                "".join(json.dumps(line, default=float) + "\n" for line in lines))
            shots.append({"index": number, "id": shot.id, "name": shot.id, "start": start,
                          "end": start + count - 1, "frames": count, "start_seconds": start / FPS,
                          "seconds": count / FPS, "lens_mm": 35.0, "story_start": start / FPS,
                          "speed": 1.0, "note": "", "main": shot.cast[0].name})
            facts.append(_facts(number, shot, lines, start))
            start += count
    raw = {"id.u8.gz": np.stack(ids), "depth.u16.gz": np.stack(depth)}
    for name, stack in raw.items():
        with gzip.open(folder / "passes" / name, "wb", compresslevel=1) as file:
            file.write(stack.tobytes())
    info = {"width": width // 2, "height": height // 2, "frames": start, "fps": FPS,
            "id": {"file": "id.u8.gz", "names": {str(k): n for k, n in enumerate(names, 1)}},
            "depth": {"file": "depth.u16.gz", "unit_m": 0.01, "none": 65535}}
    (folder / "passes/passes.json").write_text(json.dumps(info))
    (folder / "timeline.json").write_text(json.dumps(
        {"format": "previs-timeline/1", "name": "stage", "fps": FPS, "width": width,
         "height": height, "frames": start, "seconds": start / FPS, "shots": shots,
         "cuts": [shot["start"] for shot in shots[1:]]}))
    colours = {box.name: "#" + bytes(box.colour).hex() for shot in story for box in shot.cast}
    (folder / "spec.json").write_text(json.dumps(
        {"format": "previs-spec/1", "film": "stage", "fps": FPS, "width": width, "height": height,
         "cast": {name: {"label": f"the {name}", "class": kinds.get(name, name),
                         "colour": colours[name]} for name in names}, "shots": facts}))
    return folder


def _facts(number: int, shot: Shot, lines: list[dict], start: int) -> dict:
    """The shot's entry in spec.json."""
    subjects = []
    for box in shot.cast:
        seen = [line["objects"][box.name]["box"] for line in lines if box.name in line["objects"]]
        ends = [seen[0], seen[-1]]
        subjects.append({"name": box.name, "main": box is shot.cast[0], "size": ["full", "full"],
                         "x": [(b[0] + b[2]) / 2 for b in ends],
                         "y": [(b[1] + b[3]) / 2 for b in ends],
                         "height": [b[3] - b[1] for b in ends], "facing": [0, 0],
                         "travel": (ends[1][0] + ends[1][2] - ends[0][0] - ends[0][2]) / 2,
                         "seen": len(seen) / len(lines)})
    move = MOVES[number - 1] if number <= len(MOVES) else None
    return {"index": number, "id": shot.id, "start": start / FPS,
            "end": (start + len(lines)) / FPS, "seconds": len(lines) / FPS, "lens_mm": [35, 35],
            "hfov": [54.4, 54.4],
            "camera": {"height": [1.6, 1.6], "pitch": [0, 0], "distance": [6, 6],
                       "moves": [move] if move else [], "steadiness": "locked"},
            "subjects": subjects, "counts": {}, "speech": [], "events": []}


# ------------------------------------------------------------------------------------------------
# Generated films of it, with or without a planted fault
# ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Fault:
    """One thing done wrong. `shot` counts from 1; every edit is optional."""

    name: str
    shot: int = 0
    lengths: Callable | None = None  # list of seconds per shot -> the same, changed
    camera: Callable | None = None  # (shot, share, size of move) -> camera
    cast: Callable | None = None  # tuple of subjects -> the same, changed
    frames: Callable | None = None  # (frames of that shot, fps) -> frames
    show: Callable | None = None  # list of shots -> which shot each part of the film shows


@dataclass
class Truth:
    """What the film really holds: the first frame of each part and every subject's outline."""

    path: Path
    starts: list
    boxes: list  # one dict per frame: name -> outline as fractions
    fps: float


_kept: dict = {}  # rendered shots, since most faults touch one shot of three


def film(path: Path, seed: int, *faults: Fault, size: tuple = SIZE, fps: float = FPS,
         story: tuple = STORY, kinds: dict = KINDS, loose: float = 1.0, crf: int = 23) -> Truth:
    """Draw the story as a generated film would show it, with at most one fault in each shot.

    `loose` scales how far a film without a fault strays from its draft: cuts by up to 0.1 s, the
    camera's move by up to 15 percent, subjects by about 2 percent of the frame and 5 of height.
    """
    rng = np.random.default_rng([seed, 1])
    (width, height), contrast = size, rng.uniform(0.14, 0.24)
    if ("paint", seed) not in _kept:
        _kept["paint", seed] = Paint(seed, contrast)
    paint = _kept["paint", seed]
    slips = np.r_[0, rng.uniform(-0.1, 0.1, len(story) - 1) * loose, 0]
    sizes = 1 + rng.uniform(-0.15, 0.15, len(story)) * loose
    gain, grain = 1 + rng.uniform(-0.12, 0.1), rng.uniform(1.5, 3.5)
    stray = {(k, box.name): (rng.normal(0, 0.015, 2) * loose, 1 + rng.uniform(-0.05, 0.05) * loose)
             for k, shot in enumerate(story) for box in shot.cast}
    lengths = [shot.seconds + slips[k + 1] - slips[k] for k, shot in enumerate(story)]
    parts = list(story)
    for fault in faults:
        lengths = fault.lengths(lengths) if fault.lengths else lengths
        parts = fault.show(parts) if fault.show else parts
    edges = np.round(np.cumsum([0, *lengths]) * fps).astype(int)
    out, boxes = [], []
    for k, shot in enumerate(parts):
        count = int(edges[k + 1] - edges[k])
        mine = next((f for f in faults if f.shot == k + 1), Fault("none"))
        origin = story.index(shot) if shot in story else k
        redrawn = mine.camera or mine.cast
        key = (seed, size, fps, shot.id, k, count, loose, *kinds)
        if key in _kept and not redrawn:
            frames, seen = _kept[key]
        else:
            subjects = tuple(_stray(shot, box, *stray[origin, box.name], height / width)
                             for box in shot.cast if (origin, box.name) in stray)
            subjects = mine.cast(shot, subjects) if mine.cast else subjects
            people = [b for b in subjects if kinds.get(b.name) == "person"]
            solid = shot.scene + tuple(b for b in subjects if b not in people)
            noise, frames, seen = np.random.default_rng([seed, k]), [], []
            for i in range(count):
                share = i / max(1, count - 1)
                cam = (mine.camera(shot, share, sizes[origin]) if mine.camera else
                       shot.camera(share, sizes[origin]))
                picture = paint.picture(cam, solid, share, width, height)
                seen.append({b.name: found[0] for b in subjects
                             if (found := outline(cam, b, share, height / width))})
                for box in people:
                    if box.name in seen[-1]:
                        paste(picture, paint.figures[box.name], seen[-1][box.name])
                specks = noise.standard_normal((height, width), np.float32) * np.float32(grain)
                frames.append(np.clip(picture * gain + specks[..., None], 0, 255).astype(np.uint8))
            if not redrawn:
                _kept[key] = frames, seen
        out += mine.frames(list(frames), fps) if mine.frames else frames
        boxes += seen
    with media.Writer(path, width, height, fps, crf=crf, extra=["-preset", "veryfast"]) as writer:
        for frame in out:
            writer.write(frame)
    return Truth(path, [int(e) for e in edges[:-1]], boxes, fps)


def _stray(shot: Shot, box: Box, shift: np.ndarray, grow: float, aspect: float) -> Box:
    """Move a subject by a share of the frame, seen from the middle of the shot, and resize it."""
    cam = shot.camera(0.5)
    found = outline(cam, box, 0.5, aspect)
    _, r, u, _, half = axes(cam)
    away = found[1] if found else 5.0
    push = (r * shift[0] * 2 * half + u * -shift[1] * 0.3 * 2 * half * aspect) * away
    low, high = np.array(box.low), np.array(box.high)
    middle = np.array([(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2])
    size = np.array([grow, grow, 1.0])
    return replace(box, low=tuple(middle + (low - middle) * size + push),
                   high=tuple(middle + (high - middle) * size + push))


# ------------------------------------------------------------------------------------------------
# Faults, planted one at a time
# ------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Plant:
    """A kind of fault, and which checks in which shots have to notice it."""

    name: str
    make: Callable  # seed -> Fault
    shots: tuple  # numbers of the shots it can be seen in
    checks: tuple  # check names that count as noticing it, with * for any text


def _slide(cut: int, by: float) -> Callable:
    """Move one cut later. The shots on either side are played slower and faster to fit."""
    def edit(lengths: list) -> list:
        return [s + by * ((k == cut - 1) - (k == cut)) for k, s in enumerate(lengths)]
    return edit


def _shifted(shot: Shot, name: str, by: float, seed: int) -> Callable:
    """Put a subject somewhere else, to a side where it stays in the picture."""
    aspect = SIZE[1] / SIZE[0]

    def fits(sign: int) -> bool:
        box = next(b for b in shot.cast if b.name == name)
        moved = _stray(shot, box, np.array([sign * by, 0]), 1.0, aspect)
        ends = [outline(shot.camera(s), moved, s, aspect)[0] for s in (0, 0.5, 1)]
        return all(b[0] > 0.01 and b[2] < 0.99 for b in ends)
    sign = next((s for s in ((1, -1) if seed % 2 else (-1, 1)) if fits(s)), 1)
    return lambda shot, boxes: tuple(
        _stray(shot, b, np.array([sign * by, 0]), 1.0, aspect) if b.name == name else b
        for b in boxes)


def _grown(name: str, by: float) -> Callable:
    return lambda shot, boxes: tuple(
        _stray(shot, b, np.zeros(2), by, SIZE[1] / SIZE[0]) if b.name == name else b for b in boxes)


def _without(name: str) -> Callable:
    return lambda shot, boxes: tuple(b for b in boxes if b.name != name)


def _pumped(by: float, seed: int) -> Callable:
    """Light that swells and sinks at 12, 6 or 3 times a second."""
    rate = (12, 6, 3)[seed % 3]

    def edit(frames: list, fps: float) -> list:
        wave = [1 if (i * 2 * rate / fps) % 2 < 1 else -1 for i in range(len(frames))]
        return [np.clip(f * (1 + by * w), 0, 255).astype(np.uint8)
                for f, w in zip(frames, wave, strict=True)]
    return edit


def _put(at: int, change: Callable, count: int = 1) -> Callable:
    """Replace frames from `at` on by a changed copy of the one at `at`."""
    def edit(frames: list, fps: float) -> list:
        frames[at:at + count] = [change(frames[at])] * count
        return frames
    return edit


def _unfinished(frames: list, fps: float) -> list:
    """The flat draft itself with a little grain, as when a model hands its input back."""
    rng, shot = np.random.default_rng(3), STORY[2]
    height, width = frames[0].shape[:2]
    out = []
    for i in range(len(frames)):
        share = i / (len(frames) - 1)
        picture, _ = flat(shot.camera(share), shot.scene + shot.cast, share, width, height)
        noise = rng.normal(0, 1.5, picture.shape[:2])[..., None]
        out.append(np.clip(picture + noise, 0, 255).astype(np.uint8))
    return out


HALL_SHOT, STREET_SHOT, DOOR_SHOT = STORY
CORNER = replace(STREET_SHOT, id="corner", camera=lambda s, a=1.0: camera(
    (-3.2, 2.6, 3.0), yaw=24, pitch=-8))
SIDE = "subject.*.centre", "subject.*.there", "subjects.order"
PLANTS = (
    Plant("Cut 0.4 s late", lambda seed: Fault("late 0.4", lengths=_slide(1, 0.4)), (2,),
          ("cut.in",)),
    Plant("Cut 1 s late", lambda seed: Fault("late 1", lengths=_slide(1, 1.0)), (2,), ("cut.in",)),
    Plant("Shot 2 left out", lambda seed: Fault(
        "dropped", lengths=lambda s: [s[0] + s[1], s[2]], show=lambda s: [s[0], s[2]]), (2, 3),
        ("cut.in",)),
    Plant("Extra cut inside shot 2", lambda seed: Fault(
        "extra", lengths=lambda s: [s[0], s[1] / 2, s[1] / 2, s[2]],
        show=lambda s: [s[0], s[1], CORNER, s[2]]), (2,), ("cut.extra",)),
    Plant("Shot 1 mirrored (a pan, two subjects)", lambda seed: Fault(
        "mirror 1", 1, frames=lambda frames, fps: [f[:, ::-1] for f in frames]), (1,),
        (*SIDE, "camera.pan")),
    Plant("Shot 3 mirrored (locked, two subjects)", lambda seed: Fault(
        "mirror 3", 3, frames=lambda frames, fps: [f[:, ::-1] for f in frames]), (3,), SIDE),
    Plant("Person 10 % of the frame off", lambda seed: Fault(
        "guard 10", 1, cast=_shifted(HALL_SHOT, "guard", 0.1, seed)), (1,),
        ("subject.guard.centre",)),
    Plant("Person 20 % off", lambda seed: Fault(
        "guard 20", 1, cast=_shifted(HALL_SHOT, "guard", 0.2, seed)), (1,),
        ("subject.guard.centre",)),
    Plant("Robot 10 % off", lambda seed: Fault(
        "robot 10", 3, cast=_shifted(DOOR_SHOT, "robot", 0.1, seed)), (3,),
        ("subject.robot.centre",)),
    Plant("Robot 20 % off", lambda seed: Fault(
        "robot 20", 3, cast=_shifted(DOOR_SHOT, "robot", 0.2, seed)), (3,),
        ("subject.robot.centre",)),
    Plant("Person 1.6 times too large", lambda seed: Fault(
        "guard 1.6", 1, cast=_grown("guard", 1.6)), (1,), ("subject.guard.*", "count.person")),
    Plant("Robot 1.6 times too large", lambda seed: Fault(
        "robot 1.6", 3, cast=_grown("robot", 1.6)), (3,), ("subject.robot.height",)),
    Plant("Person missing", lambda seed: Fault("no guard", 1, cast=_without("guard")), (1,),
          ("subject.guard.there", "count.person")),
    Plant("Robot missing", lambda seed: Fault("no robot", 1, cast=_without("robot")), (1,),
          ("subject.robot.there",)),
    Plant("One person too many", lambda seed: Fault("stranger", 1, cast=lambda shot, boxes: (
        *boxes, body("stranger", 0.2, -4.5, 1.75, 0.53, GUARD))), (1,), ("count.person",)),
    Plant("Person comes in 1.2 s late", lambda seed: Fault("late guard", 3, cast=lambda shot, boxes:
          tuple(replace(b, path=lambda s: (5.6 * s - 2.24, 0, 0)) if b.name == "guard" else b
                for b in boxes)), (3,), ("subject.guard.enters",)),
    Plant("Pan the other way", lambda seed: Fault(
        "back", 1, camera=lambda shot, s, a: shot.camera(1 - s, a)), (1,), ("camera.pan",)),
    Plant("Camera still instead of a push", lambda seed: Fault(
        "still", 2, camera=lambda shot, s, a: shot.camera(0, a)), (2,), ("camera.scale",)),
    Plant("Locked shot drifts 3 % a second", lambda seed: Fault(
        "drift", 3, camera=lambda shot, s, a: camera(
            (2.5, 1.5, 3.5), yaw=-22 + (4.9 * s if seed % 2 else -4.9 * s), pitch=-3)), (3,),
        ("camera.held",)),
    Plant("5 frozen frames", lambda seed: Fault("freeze", 1, frames=_put(
        30, lambda frame: frame, 6)), (1,), ("picture.repeats",)),
    Plant("Light pumps 2 % either way", lambda seed: Fault(
        "pump 2", 2, frames=_pumped(0.02, seed)), (2,), ("picture.pumping",)),
    Plant("Light pumps 1 % either way", lambda seed: Fault(
        "pump 1", 2, frames=_pumped(0.01, seed)), (2,), ("picture.pumping",)),
    Plant("One black frame", lambda seed: Fault("black", 1, frames=_put(
        25, lambda frame: frame * 0)), (1,), ("picture.black",)),
    Plant("One frame of another picture", lambda seed: Fault("stray", 1, frames=_put(
        25, lambda frame: np.roll(frame[::-1], frame.shape[1] // 2, 1))), (1,),
        ("picture.flash",)),
    Plant("Shot 3 is still the flat draft", lambda seed: Fault(
        "flat", 3, frames=_unfinished), (3,), ("look.flat",)),
    Plant("Whole film 3 % slow", lambda seed: Fault(
        "slow", lengths=lambda s: [v * 1.03 for v in s]), (), ("clock",)),
)


def noticed(report: dict, plant: Plant) -> tuple[str, str]:
    """How a report took a planted fault: fail, warn, look or missed, and what it said about it.

    "look" is a check that was not measured but shows numbers, so a person has to judge them.
    """
    if plant.checks == ("clock",):
        right = abs(report["clock"]["stretch"] - 1.03) < 0.01 and report["clock"]["offset_s"] == 0
        return ("warn", report["notes"][0]) if right else ("missed", str(report["clock"]))
    mine = [c for s in report["shots"] if s["index"] in plant.shots for c in s["checks"]
            if any(fnmatch(c["name"], name) for name in plant.checks)]
    hits = [c for c in mine if c["result"] in ("fail", "warn")]
    if not hits:
        asked = [c["say"] for c in mine if c["result"] == "not measured" and c["film"] is not None]
        return ("look", asked[0]) if asked else ("missed", "")
    best = min(hits, key=lambda c: c["result"])  # "fail" sorts before "warn"
    return best["result"], best["say"]


def alarms(report: dict) -> list[str]:
    """Every complaint about a film, as text."""
    found = [f"clock {report['clock']}"] if report["clock"] != {"stretch": 1.0, "offset_s": 0.0} \
        else []
    return found + [f"shot {s['index']} {c['name']} {c['result']} ({c['trust']}): {c['say']}"
                    for s in report["shots"] for c in s["checks"] if c["result"] in ("fail", "warn")]


@contextmanager
def searching(shots: tuple) -> Iterator[None]:
    """Look for subjects in these shots only. Shots are judged apart, and this saves minutes."""
    whole = match.subjects
    match.subjects = lambda span, *rest: (whole(span, *rest) if span.shot.index in shots else
                                          ([], [], [0.0]))
    try:
        yield
    finally:
        match.subjects = whole


CLEAN = ((24, SIZE), (25, SIZE), (30, SIZE), (24, (960, 408)))  # rates and sizes, taken in turn


def study(seeds: list[int], plants: tuple, folder: Path, done: set) -> Iterator[dict]:
    """Plant faults in films and check each film. Yields one record for each."""
    plan = draft(folder / "draft")
    for seed in seeds:
        for plant in plants:
            if (plant.name, seed) in done:
                continue
            path = film(folder / "film.mp4", seed, plant.make(seed)).path
            about = any(name.startswith(("subject", "count", "camera")) for name in plant.checks)
            with searching(plant.shots if about else ()):
                result, said = noticed(match.match(plan, path), plant)
            yield {"fault": plant.name, "seed": seed, "result": result, "said": said}
        _kept.clear()


def unharmed(seeds: list[int], folder: Path, done: set) -> Iterator[dict]:
    """Check films without a fault, at several frame rates and sizes. Yields one record for each."""
    plan = draft(folder / "draft")
    for number, seed in enumerate(seeds):
        if ("clean", seed) in done:
            continue
        fps, size = CLEAN[number % len(CLEAN)]
        path = film(folder / "film.mp4", seed, fps=fps, size=size).path
        report = match.match(plan, path)
        count = sum(c["result"] in ("pass", "warn", "fail")
                    for s in report["shots"] for c in s["checks"])
        yield {"fault": "clean", "seed": seed, "fps": fps, "width": size[0], "checks": count,
               "result": report["verdict"], "said": alarms(report)}
        _kept.clear()


def table(rows: list[dict]) -> str:
    """What was caught, as a table for the docs page."""
    out = ["| Planted fault | Films | Failed the shot | Warned | Asked for a look | Missed |",
           "|---|---|---|---|---|---|"]
    for name in dict.fromkeys(r["fault"] for r in rows if r["fault"] != "clean"):
        mine = [r["result"] for r in rows if r["fault"] == name]
        out.append(f"| {name} | {len(mine)} | " + " | ".join(
            str(mine.count(kind)) for kind in ("fail", "warn", "look", "missed")) + " |")
    clean = [r for r in rows if r["fault"] == "clean"]
    if clean:
        words = [w for r in clean for w in r["said"]]
        out.append(f"\n{len(clean)} films without a fault: {sum(r['checks'] for r in clean)} checks, "
                   f"{sum(' fail ' in w for w in words)} false fails, "
                   f"{sum(' warn ' in w for w in words)} false warnings.")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------
# The short version for pytest: one film without a fault, and the faults that matter most
# ------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def plan(tmp_path_factory) -> Path:
    if not (media.YUNET.file.exists() and match.detect.YOLOX.file.exists()):
        pytest.skip("the detectors are not in the cache")
    return draft(tmp_path_factory.mktemp("stage") / "draft")


def face(turn: float, tilt: float = 0) -> match.detect.Found:
    """A face in the middle of a 21:9 frame: eyes one apart, the nose in front of them and below."""
    side, lean = np.radians([turn, tilt])
    seen = np.array([[-np.cos(side) / 2, 0], [np.cos(side) / 2, 0], [match.NOSE * np.sin(side), 0.5]])
    seen = seen @ [[np.cos(lean), np.sin(lean)], [-np.sin(lean), np.cos(lean)]] * 0.1 + 0.5
    return match.detect.Found("face", (0.4, 0.4, 0.6, 0.6), 0.9, tuple(map(tuple, seen / [21 / 9, 1])))


@pytest.mark.parametrize("tilt", [-20, 0, 20])
@pytest.mark.parametrize("turn", [-50, -20, 0, 35])
def test_the_turn_of_a_head_is_read_from_its_nose(turn, tilt):
    assert match.head_turn(face(turn, tilt), 21 / 9) == pytest.approx(turn, abs=0.1)


@pytest.mark.parametrize(("turns", "said"), [
    ([40, 25, 38, 22, 60, None], []),  # a profile reads as less of a turn than it is, or as no face
    ([40, 25, 38, 2, -14, None], ["The rider turns to the camera. The draft shows a profile."])])
def test_somebody_drafted_in_profile_does_not_look_at_the_camera(monkeypatch, turns, said):
    one = {"box": (0.3, 0.2, 0.7, 1), "head": (0.4, 0.4, 0.6, 0.6), "facing": 79}
    shot = SimpleNamespace(cast={"rider": {"label": "the rider", "class": "person"}}, seen=lambda *_: one)
    sight = match.Sighting("rider", [one["box"]] * 6, [one["box"]] * 6, "high", "detector")
    stills = [np.full((9, 21, 3), k, np.uint8) for k in range(6)]
    monkeypatch.setattr(match.detect, "faces", lambda still: [
        face(turn) for turn in [turns[still[0, 0, 0]]] if turn is not None])
    checks = match.looking(shot, stills, [sight], [k / 5 for k in range(6)], list(range(6)))
    assert [c.say for c in checks if c.result != "pass"] == said


def test_somebody_is_measured_once_all_of_them_is_in_the_frame():
    # A rider comes in from the left: an arm at 0.1 of the shot, all of him from 0.2 on. In the film he
    # is a tenth of a second behind, so that the arm is there and the leg is not.
    drafted = {0.1: (-0.2, 0.17, 0.13, 0.98), 0.2: (0.1, 0.1, 0.4, 0.98), 0.5: (0.2, 0.1, 0.5, 0.98)}
    shot = SimpleNamespace(cast={"rider": {"label": "the rider", "class": "person"}}, seen=lambda _, share: {
        "full": drafted[share], "box": (max(0, drafted[share][0]), *drafted[share][1:])})
    boxes = [tuple(shot.seen("", share)["box"]) for share in drafted]
    sight = match.Sighting("rider", boxes, [(0, 0.15, 0.12, 0.69), *boxes[1:]], "high", "detector")
    said = [c.say for c in match.placed(shot, sight, list(drafted), [0.5, 1, 2.5]) if c.result != "pass"]
    assert said == []
    # Somebody who is never wholly in the frame is measured by what there is.
    drafted.update({0.2: drafted[0.1], 0.5: drafted[0.1]})
    half = replace(sight, draft=boxes[:1] * 3, film=[(0, 0.15, 0.12, 0.69)] * 3)
    assert any("too small" in c.say for c in match.placed(shot, half, list(drafted), [0.5, 1, 2.5]))


def test_a_film_without_a_fault_has_no_complaints(plan, tmp_path):
    report = match.match(plan, film(tmp_path / "film.mp4", 7).path)
    assert alarms(report) == [] and report["verdict"] == "pass"
    names = {c["name"] for c in report["shots"][0]["checks"] if c["result"] == "pass"}
    assert {"camera.path", "camera.pan", "count.person", "subject.guard.centre"} <= names


@pytest.mark.parametrize("name", [
    "Cut 1 s late", "Shot 3 mirrored (locked, two subjects)", "Person missing", "Pan the other way",
    "5 frozen frames", "Shot 3 is still the flat draft"])
def test_a_planted_fault_fails_its_shot(plan, tmp_path, name):
    plant = next(p for p in PLANTS if p.name == name)
    path = film(tmp_path / "film.mp4", 7, plant.make(7)).path
    with searching(plant.shots):
        assert noticed(match.match(plan, path), plant)[0] == "fail"


@pytest.mark.parametrize(("name", "result"), [
    ("Person missing", "look"), ("Person 20 % off", "fail"), ("Shot 3 is still the flat draft", "fail")])
def test_in_a_drawn_film_nobody_is_missed_by_a_detector_alone(plan, tmp_path, name, result):
    drawn = Path(shutil.copytree(plan, tmp_path / "draft"))
    spec = json.loads((drawn / "spec.json").read_text())
    (drawn / "spec.json").write_text(json.dumps({**spec, "drawn": True}))
    plant = next(p for p in PLANTS if p.name == name)
    path = film(tmp_path / "film.mp4", 7, plant.make(7)).path
    with searching(plant.shots):
        found = noticed(match.match(drawn, path), plant)
    assert found[0] == result, found


def test_a_drawing_may_wear_the_colours_of_its_draft():
    plan = np.full((180, 320, 3), 110, np.uint8)
    plan[60:, 100:220] = 224, 116, 28  # somebody in orange, in front of grey scenery
    drawing = plan.copy()
    drawing[(plan == 110).all(-1)] = 60, 120, 80  # painted green, and flat as drawings are
    assert match.flat_share(drawing, plan) > 0.2, "a live-action film must not look like this"
    assert match.flat_share(drawing, plan, drawn=True) == 0
    assert match.flat_share(plan, plan, drawn=True) > 0.5, "the draft itself is still found"


@pytest.mark.parametrize(("name", "verdict"), [("", "pass"), ("Person 20 % off", "fail")])
def test_a_key_picture_is_checked_before_any_film(plan, tmp_path, name, verdict):
    faults = [p.make(7) for p in PLANTS if p.name == name]
    path = film(tmp_path / "film.mp4", 7, *faults).path
    middle = list(media.read_frames(path))[36]
    cv2.imwrite(str(tmp_path / "key.png"), middle[..., ::-1])
    report = match.match_key(plan, tmp_path / "key.png", 1)
    assert report["verdict"] == verdict, report["why"]


def test_takes_that_are_ranked_shot_by_shot_grow_into_one_edit(tmp_path):
    path = tmp_path / "edit.json"

    def lines(*shots: int, take: str) -> dict:
        return {"format": "previs-edit/1", "film": "one", "label": "made",
                "shots": [{"shot": n, "take": take} for n in shots]}
    path.write_text(json.dumps({**lines(1, 2, 9, take="old.mp4"), "label": "by hand"}))
    whole = match._together(path, lines(2, 3, take="new.mp4"), "shot", {1, 2, 3})
    assert [(s["shot"], s["take"]) for s in whole["shots"]] == [
        (1, "old.mp4"), (2, "new.mp4"), (3, "new.mp4")], "shot 9 is no longer in the film"
    assert whole["label"] == "by hand"
    other = {**lines(3, take="new.mp4"), "film": "two"}
    assert match._together(path, other, "shot", {1, 2, 3}) == other, "another film starts afresh"


def test_the_better_take_wins_and_the_edit_can_be_joined(plan, tmp_path):
    missing = next(p for p in PLANTS if p.name == "Person missing")
    film(tmp_path / "bad.mp4", 7, missing.make(7))
    film(tmp_path / "good.mp4", 7)
    with searching((1,)):
        found = match.compare_takes(plan, [tmp_path / "bad.mp4", tmp_path / "good.mp4"],
                                    out=tmp_path / "out")
    assert Path(found["shots"][0]["use"]).name == "good.mp4"
    _, shots = splice.read_edit(tmp_path / "out/edit.json", tmp_path, media.Draft.open(plan))
    assert [s.index for s in shots] == [1, 2, 3] and shots[0].take == tmp_path / "good.mp4"


def main() -> None:
    parser = argparse.ArgumentParser(description="Plant faults in films and count what is caught.")
    parser.add_argument("--seeds", type=int, nargs="*", default=[1])
    parser.add_argument("--clean", type=int, default=0, help="check this many films without faults")
    parser.add_argument("--only", default="", help="only faults with this text in their name")
    parser.add_argument("--log", type=Path, help="add each result here, skip those it already has "
                        "and count all of them")
    parser.add_argument("--minutes", type=float, default=np.inf, help="stop after this long")
    options = parser.parse_args()
    begun, rows = time.monotonic(), []
    if options.log and options.log.exists():
        rows = [json.loads(line) for line in options.log.read_text().splitlines()]
    done = {(row["fault"], row["seed"]) for row in rows}
    with tempfile.TemporaryDirectory() as folder:
        chosen = tuple(p for p in PLANTS if options.only.lower() in p.name.lower())
        for row in (unharmed([100 + k for k in range(options.clean)], Path(folder), done)
                    if options.clean else study(options.seeds, chosen, Path(folder), done)):
            rows.append(row)
            print(f"{row['seed']:3d}  {row['fault']:42s} {row['result']:7s} {row['said']}", flush=True)
            if options.log:
                with options.log.open("a") as file:
                    file.write(json.dumps(row) + "\n")
            if time.monotonic() - begun > options.minutes * 60:
                break
    print("\n" + table(rows))


if __name__ == "__main__":
    main()
