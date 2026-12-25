"""How the camera moved, read from pictures, and the same reading taken from a draft.

Corners are followed for a few frames, and one simple move is fitted to all of them: turn right,
turn up, roll, grow. Four numbers survive a complete change of content, so a flat draft and a
photographic film can be compared.

A picture cannot tell a sideways step from a turn: both slide the scene across the frame. So never
hold a film's reading against the draft's true camera angles. `expected` moves points through the
draft's own depth and camera and fits them the same way, which puts both on one ruler.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import cv2
import numpy as np

GRID = (12, 7)  # cells across and down
PER_CELL = 4  # points taken from each cell, so that a busy corner cannot outvote the rest
WIDTH = 640  # pixel limits below are for a picture this wide and scale with it
TEXTURE = 1e-4  # corner strength of plain noise three grey levels deep; weaker corners are not used
MAX_RETURN = 1.0  # pixels: a point followed back to its first frame must land this close
FEWEST = 12  # points needed for a fit
SURVIVE = 0.3  # share of points that must last a step; fewer means a cut or a broken picture
FAR = 1e5  # metres, standing in for sky
EDGE = 5  # pixels of a depth pass, about 1.5 percent of the frame


@dataclass(frozen=True)
class Motion:
    """The camera's move in each step of a shot. A step that could not be measured holds NaN."""

    times: np.ndarray  # seconds, the middle of each measured step
    pan: np.ndarray  # degrees per second, positive when the camera turns right
    tilt: np.ndarray  # degrees per second, positive when it turns up
    roll: np.ndarray  # degrees per second, positive tips the horizon clockwise on screen
    scale: np.ndarray  # growth of the picture per second as a fraction, positive when pushing in
    kept: np.ndarray  # share of tracked points that agreed with the fit, 0 to 1
    spread: np.ndarray  # leftover motion per step, pixels of a 640 wide frame (parallax, warping)


@dataclass(frozen=True)
class Total:
    """A whole shot's move. Percentages are of the frame's width, also for the tilt."""

    pan: float  # percent of the frame's width, positive to the right
    tilt: float  # percent of the frame's width, positive upwards
    roll: float  # degrees, positive tips the horizon clockwise
    scale: float  # percent of size, 100 times the natural logarithm of the growth
    seconds: float  # time covered by the steps
    measured: float  # share of the steps that could be measured


@dataclass(frozen=True)
class Tracks:
    """Points followed through one step, as fractions of the frame."""

    first: int  # frame the points start in
    last: int  # frame they end in
    start: np.ndarray  # [n, 2] where they were
    end: np.ndarray  # [n, 2] where they went
    survived: float  # share of the chosen corners that could be followed
    index: np.ndarray | None = None  # [n] which of the points given to `carry` these are
    away: np.ndarray | None = None  # [n] metres from the camera, when a draft knows them


# ------------------------------------------------------------------------------------------------
# From pictures
# ------------------------------------------------------------------------------------------------
def steps(count: int, step: int) -> list[tuple[int, int]]:
    """Split `count` frames into steps of about `step` frames that touch and cover all of them."""
    if count < 2:
        return []
    edges = np.linspace(0, count - 1, max(1, round((count - 1) / step)) + 1).round().astype(int)
    return [(int(a), int(b)) for a, b in pairwise(edges) if b > a]


def even(grey: np.ndarray) -> np.ndarray:
    """Keep local detail and drop local brightness, so a change of light is not a change of scene."""
    picture = grey.astype(np.float32)
    mean = cv2.GaussianBlur(picture, (0, 0), 12)
    spread = np.sqrt(cv2.GaussianBlur((picture - mean) ** 2, (0, 0), 12)) + 4
    return np.clip(128 + 40 * (picture - mean) / spread, 0, 255).astype(np.uint8)


def corners(grey: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """The strongest few corners in each cell of a grid, as pixel positions [n, 2]."""
    height, width = grey.shape
    strength = cv2.cornerMinEigenVal(grey, 5, ksize=3)
    if mask is not None:
        strength = np.where(mask, 0, strength)
    apart = max(3, round(9 * width / WIDTH)) | 1
    peak = strength >= cv2.dilate(strength, np.ones((apart, apart), np.uint8))
    y, x = np.nonzero(peak & (strength > TEXTURE))
    if not len(x):
        return np.zeros((0, 2), np.float32)
    cell = (y * GRID[1] // height) * GRID[0] + x * GRID[0] // width
    order = np.lexsort((-strength[y, x], cell))
    cell = cell[order]
    rank = np.arange(len(cell)) - np.searchsorted(cell, cell)
    chosen = order[rank < PER_CELL]
    return np.stack([x[chosen], y[chosen]], 1).astype(np.float32)


def follow(frames: np.ndarray, first: int, last: int, mask: np.ndarray | None = None) -> Tracks:
    """Follow corners frame by frame, then straight back, and keep those that return home."""
    height, width = frames.shape[1:]
    if mask is not None:  # the tracker looks at a window, so stay half a window off a subject
        reach = max(3, round(21 * width / WIDTH)) | 1
        mask = cv2.dilate(mask.astype(np.uint8), np.ones((reach, reach), np.uint8)) > 0
    home = corners(frames[first], mask)
    size = np.array([width, height], np.float32)
    if not len(home):
        return Tracks(first, last, home, home, 0.0)
    options = {"winSize": (21, 21), "maxLevel": 3, "criteria": (3, 30, 0.01)}
    here, alive = home[:, None], np.ones(len(home), bool)
    for index in range(first, last):
        here, found, _ = cv2.calcOpticalFlowPyrLK(frames[index], frames[index + 1], here, None,
                                                  **options)
        alive &= found.ravel() > 0
    back, found, _ = cv2.calcOpticalFlowPyrLK(frames[last], frames[first], here,
                                              home[:, None].copy(),
                                              flags=cv2.OPTFLOW_USE_INITIAL_FLOW, **options)
    here, back = here[:, 0], back[:, 0]
    alive &= (found.ravel() > 0) & np.all((here >= 0) & (here < size), 1)
    alive &= np.hypot(*(back - home).T) < MAX_RETURN * max(width / WIDTH, 0.5)
    if mask is not None:
        spot = np.clip(here.round().astype(int), 0, size.astype(int) - 1)
        alive &= ~mask[spot[:, 1], spot[:, 0]]
    return Tracks(first, last, home[alive] / size, here[alive] / size, float(alive.mean()))


def fit(start: np.ndarray, end: np.ndarray, focal: float) -> tuple[np.ndarray, np.ndarray, float]:
    """The one move that best explains where points went, ignoring those that went elsewhere.

    Points are in pixels from the middle of the frame, y down. Returns (turn right, turn up, roll,
    growth) in radians and as a natural logarithm, the leftover [n, 2] in pixels, and the share of
    points that agreed. The sums use the middle of each point's path: that keeps them right to a
    thousandth for a turn of 10 degrees, where the usual small-angle form is 7 percent out.
    """
    x, y = ((start + end) / 2).T
    zero = np.stack([-(focal + x * x / focal), x * y / focal, -y, x], 1)
    one = np.stack([-x * y / focal, focal + y * y / focal, x, y], 1)
    rows, moves = np.concatenate([zero, one]), (end - start).T.reshape(-1)
    weight = np.ones(len(x))
    for _ in range(12):
        both = np.concatenate([weight, weight])[:, None] + 1e-9
        move = np.linalg.lstsq(rows * np.sqrt(both), moves * np.sqrt(both[:, 0]), rcond=None)[0]
        left = (moves - rows @ move).reshape(2, -1).T
        error = np.hypot(*left.T)
        limit = 3.7 * np.median(error) + 1e-6
        weight = np.where(error < limit, (1 - (error / limit) ** 2) ** 2, 0)
    # Tracks good to a tenth of a pixel make a tiny limit. Half a pixel still counts as agreeing.
    return move, left, float(np.mean(error < max(limit, 0.5)))


def rates(parts: list[Tracks], fps: float, hfov: float, shape: tuple[int, int]) -> Motion:
    """Fit every step of a shot and turn the moves into rates. `shape` is the frame's h and w."""
    size = np.array([WIDTH, WIDTH * shape[0] / shape[1]])
    focal = WIDTH / 2 / np.tan(np.radians(hfov) / 2)
    rows = []
    for part in parts:
        middle, seconds = (part.first + part.last) / 2 / fps, (part.last - part.first) / fps
        if len(part.start) < FEWEST or part.survived < SURVIVE:
            rows.append([middle, np.nan, np.nan, np.nan, np.nan, 0.0, np.nan])
            continue
        move, left, kept = fit((part.start - 0.5) * size, (part.end - 0.5) * size, focal)
        turns = np.degrees(move[:3]) / seconds
        rows.append([middle, *turns, move[3] / seconds, kept, float(np.median(np.hypot(*left.T)))])
    return Motion(*np.array(rows, float).reshape(-1, 7).T)


def track(frames: np.ndarray, *, masks: np.ndarray | None = None, step: int = 6) -> list[Tracks]:
    """Follow points through every step of a shot. `camera` fits these."""
    return [follow(frames, a, b, None if masks is None else masks[a])
            for a, b in steps(len(frames), step)]


def camera(frames: np.ndarray, fps: float, hfov: float = 54.4, *,
           masks: np.ndarray | None = None, step: int = 6) -> Motion:
    """Measure the camera's move from one shot's pictures.

    `frames` is [n, h, w] grey, at most 640 wide, all from one shot. `masks` has the same shape and
    is True on moving subjects: once they hold half the points, the fit follows them instead.
    `hfov` only sets the size of a degree. Percentages of the frame from `total` hardly need it.
    """
    if frames.ndim != 3 or frames.dtype != np.uint8:
        raise ValueError("frames must be grey pictures: uint8 [n, height, width]")
    if masks is not None and masks.shape != frames.shape:
        raise ValueError(f"masks are {masks.shape}, frames are {frames.shape}")
    return rates(track(frames, masks=masks, step=step), fps, hfov, frames.shape[1:])


# ------------------------------------------------------------------------------------------------
# From a draft
# ------------------------------------------------------------------------------------------------
def pose(cam: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """A camera from the metrics: position, axes as rows (right, down, forward), half width at 1 m."""
    position = np.array(cam["pos"], float)
    forward = np.array(cam["target"], float) - position
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0.0, 1.0, 0.0])
    if np.linalg.norm(right) < 1e-6:  # looking straight up or down
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    turn = np.radians(cam.get("roll", 0.0))
    right, up = right * np.cos(turn) + up * np.sin(turn), up * np.cos(turn) - right * np.sin(turn)
    return position, np.stack([right, -up, forward]), float(np.tan(np.radians(cam["hfov"]) / 2))


def grid() -> np.ndarray:
    """Evenly spread points, as many per cell as `corners` takes, as fractions of the frame."""
    x, y = (np.arange(n * 2) + 0.5 for n in GRID)
    return np.stack(np.meshgrid(x / (GRID[0] * 2), y / (GRID[1] * 2)), -1).reshape(-1, 2)


def carry(ids: np.ndarray, depth: np.ndarray, metrics: list[dict], first: int, last: int,
          points: np.ndarray | None = None) -> Tracks:
    """Where points on the draft's scenery go between two frames, from its depth and camera.

    Without `points` it uses an even grid. Sky is left out while a third of the grid sees something
    nearer, because clear sky gives a tracker nothing to follow either.

    Points given from a film are corners, and corners sit on the edges of things. A railing in the
    film is never on exactly the drafted pixels, so such a point belongs to the nearest thing
    within `EDGE` pixels and not to the valley behind it.
    """
    height, width = depth.shape[1:]
    aspect = height / width
    even = points is None
    points = grid() if even else np.asarray(points, float)
    if not even:
        around = np.ones((EDGE, EDGE), np.uint8)
        nearest = cv2.erode(np.where(ids[first] == 0, depth[first], np.inf).astype(np.float32),
                            around, borderValue=np.inf)
        farthest = cv2.dilate(depth[last].astype(np.float32), around)

    def look(stack: np.ndarray, index: int, at: np.ndarray) -> np.ndarray:
        x = np.clip((at[:, 0] * width).astype(int), 0, width - 1)
        return stack[index][np.clip((at[:, 1] * height).astype(int), 0, height - 1), x]

    scenery = look(ids, first, points) == 0
    away = look(depth, first, points) if even else look(nearest[None], 0, points)
    if even and np.sum(scenery & np.isfinite(away)) >= len(points) / 3:
        scenery &= np.isfinite(away)
    points, away = points[scenery], np.minimum(away[scenery], FAR)
    here, axes, half = pose(metrics[first]["cam"])
    flat = (points - 0.5) * 2 * half * [1, aspect]
    world = here + (np.column_stack([flat, np.ones(len(flat))]) * away[:, None]) @ axes
    there, axes, half = pose(metrics[last]["cam"])
    x, y, z = ((world - there) @ axes.T).T
    ahead = z > 0.05
    z = np.where(ahead, z, 1.0)
    end = np.column_stack([x / z / half, y / z / half / aspect]) / 2 + 0.5
    seen = ahead & np.all((end >= 0) & (end < 1), 1)
    seen &= look(ids, last, end) == 0  # nothing has moved in front of it
    behind = look(depth, last, end) if even else look(farthest[None], 0, end)
    seen &= behind > np.minimum(z, FAR) * 0.9
    return Tracks(first, last, points[seen], end[seen], float(seen.mean()) if len(seen) else 0.0,
                  np.flatnonzero(scenery)[seen], away[seen])


def expected(ids: np.ndarray, depth: np.ndarray, metrics: list[dict], fps: float, step: int = 6, *,
             hfov: float | None = None) -> Motion:
    """What `camera` would read from one shot of the draft if its flat walls had texture.

    `ids` and `depth` are the shot's own frames from the passes, `metrics` its lines. Give the same
    `hfov` as to `camera`; by default it is the mean over the shot.
    """
    count = min(len(ids), len(depth), len(metrics))
    if hfov is None:
        hfov = float(np.mean([line["cam"]["hfov"] for line in metrics]))
    parts = [carry(ids, depth, metrics, a, b) for a, b in steps(count, step)]
    return rates(parts, fps, hfov, depth.shape[1:])


# ------------------------------------------------------------------------------------------------
# Whole shots
# ------------------------------------------------------------------------------------------------
def total(motion: Motion, hfov: float = 54.4) -> Total:
    """Add a shot's steps up. Give the `hfov` the motion was measured with.

    Steps that could not be measured take the value of their neighbours. With less than half
    measured, the sums are NaN.
    """
    times, good = motion.times, np.isfinite(motion.pan)
    if not len(times):
        return Total(*[np.nan] * 4, 0.0, 0.0)
    lengths = np.gradient(times) if len(times) > 1 else 2 * times
    share = float(good.mean())
    if share < 0.5:
        return Total(*[np.nan] * 4, float(lengths.sum()), share)

    def add(values: np.ndarray) -> float:
        return float(np.sum(np.interp(times, times[good], values[good]) * lengths))

    return Total(100 * add(motion.pan) / hfov, 100 * add(motion.tilt) / hfov, add(motion.roll),
                 100 * add(motion.scale), float(lengths.sum()), share)
