"""Does a generated film do what its draft asked? Shot by shot, in numbers and in pictures.

    python previs/finish/match.py DRAFT_DIR take.mp4 [--shots 2-4] [--out DIR] [--json]
    python previs/finish/match.py DRAFT_DIR --takes a.mp4 b.mp4 ...
    python previs/finish/match.py DRAFT_DIR key.png --shots 3      # a key picture, before any film

Cuts are matched first, in seconds, and every other check runs inside matched shots. Otherwise one
late cut would fail everything after it. Places and sizes are fractions of each frame, so the film
may have another size or shape than the draft.

What the film cannot show is reported as `not measured`, which never counts as a pass. A check whose
trust is low can ask for a look but cannot fail a shot. What each check can and cannot see is in
previs/CHECKING.md, with a table of planted faults it caught and missed.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cuts
import cv2
import detect
import media
import motion
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH = 640  # film frames are measured at most this wide
STILL = 1920  # and single ones, in which a small figure has to be found, at most this wide
RANK = {"not measured": 0, "pass": 0, "warn": 1, "fail": 2}
PICTURES = {".png", ".jpg", ".jpeg", ".webp"}

# Each pair is the largest value that passes and the largest that only warns.
CUT = 0.2, 0.5  # seconds off
CLOCK = 0.01, 0.06  # share the whole film runs fast or slow
MOVE = 5.0  # percent of the frame: a drafted move smaller than this counts as none
ROLL = 3.0  # degrees, the same for roll
KEPT = 0.6, 1.6  # share of a drafted move that must be there
GONE = 0.3  # below this share a move has stopped
DRIFT = 0.5, 2.0  # percent of the width per second in a locked shot
EXTRA = 5.0, 15.0  # percent of the frame moved along a direction the draft holds still
OBEY = 0.6  # share of the points that must move as the draft's camera and depth say
CENTRE = 8.0, 15.0  # percent of the frame
HEIGHT = 1.25, 1.5  # times too large or too small
STALL = 0.12  # seconds a picture may repeat before it is a stall
PUMP = 0.6, 1.2  # percent of swing in the light of the whole frame


# ------------------------------------------------------------------------------------------------
# Results
# ------------------------------------------------------------------------------------------------
@dataclass
class Check:
    """One comparison. `off` is how far out it is in units of its own limit, for ranking takes."""

    name: str
    draft: object
    film: object
    unit: str
    limit: str
    result: str  # pass, warn, fail or not measured
    trust: str = "high"
    look: list[float] = field(default_factory=list)  # seconds of the film worth looking at
    say: str = ""  # one plain sentence, given whenever the result is not a pass
    off: float = 0.0

    def __post_init__(self) -> None:
        if self.trust == "low" and self.result == "fail":
            self.result = "warn"

    def record(self) -> dict:
        return {"name": self.name, "draft": _plain(self.draft), "film": _plain(self.film),
                "unit": self.unit, "limit": self.limit, "result": self.result,
                "trust": self.trust, "look_at_s": _plain(self.look), "say": self.say}


def _plain(value: object) -> object:
    """Numbers short enough to read and ready for JSON."""
    if isinstance(value, (list, tuple, np.ndarray)):
        return [_plain(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return round(float(value), 3) if np.isfinite(value) else None
    return int(value) if isinstance(value, np.integer) else value


def grade(value: float, limits: tuple[float, float]) -> str:
    return "pass" if value <= limits[0] else "warn" if value <= limits[1] else "fail"


def blank(name: str, reason: str, draft: object = None) -> Check:
    return Check(name, draft, None, "", "", "not measured", "high", [], reason)


# ------------------------------------------------------------------------------------------------
# What is compared
# ------------------------------------------------------------------------------------------------
class Drafted:
    """One shot of the draft, with whatever the folder holds about it."""

    def __init__(self, draft: media.Draft, shot: dict, passes: tuple | None) -> None:
        self.index, self.id, self.count = shot["index"], shot["id"], shot["frames"]
        self.first, self.fps = shot["start"], draft.fps
        self.start, self.seconds = shot["start"] / draft.fps, shot["frames"] / draft.fps
        try:
            self.lines = draft.metrics(self.index)[:self.count]
        except FileNotFoundError:
            self.lines = []
        facts = [s for s in draft.spec.get("shots", []) if s["index"] == self.index]
        self.facts = facts[0] if facts else {}
        self.cast = draft.spec.get("cast", {})
        self.drawn = draft.spec.get("drawn") is True
        self.view = [self._whole(line["objects"]) for line in self.lines]
        self.ids = self.depth = None
        if passes is not None:
            ids, depth, names = passes
            span = slice(shot["start"], shot["start"] + shot["frames"])
            loose = [number for number, name in names.items() if self._moves(name)]
            self.ids, self.depth = np.where(np.isin(ids[span], loose), ids[span], 0), depth[span]

    def _whole(self, objects: dict) -> dict:
        """What one frame shows, with every part joined to its whole: carriages belong to a train."""
        found = dict(objects)
        for name, info in self.cast.items():
            whole, piece = info.get("part"), objects.get(name)
            if not whole or piece is None:
                continue
            one = found.get(whole, piece)
            found[whole] = {**one, **{key: _hull(one[key], piece[key]) for key in ("box", "full")
                                      if key in one and key in piece}}
        return found

    def _moves(self, name: str) -> bool:
        """Whether an object moves by itself. A parked train is as good as scenery to follow."""
        seen = [line["objects"][name] for line in self.lines if name in line["objects"]]
        if not seen or "head" in seen[0] or self.cast.get(name, {}).get("class") == "person":
            return True
        spots = np.array([one["pos"] for one in seen])
        return bool(np.ptp(spots, axis=0).max() > 0.02)

    @property
    def hfov(self) -> float:
        return float(np.mean([line["cam"]["hfov"] for line in self.lines]))

    def frame(self, share: float) -> int:
        """The frame shown at a share of the shot, 0 for the first and 1 for the last."""
        return round(float(np.clip(share, 0, 1)) * (self.count - 1))

    def pictures(self, video: Path, width: int = 320) -> np.ndarray | None:
        """The shot as drawn in clean.mp4, or None when there is no such file."""
        if not video.is_file():
            return None
        frames = list(media.read_frames(video, width=width, seconds=self.seconds,
                                        start=max(0.0, (self.first - 0.25) / self.fps)))
        return np.stack(frames[:self.count]) if frames else None

    def seen(self, name: str, share: float) -> dict | None:
        return self.view[self.frame(share)].get(name) if self.view else None

    def stir(self) -> tuple[np.ndarray, np.ndarray]:
        """How fast the draft's picture moves in each frame, in percent of its width per second.

        The first array counts everything that moves, the second the camera alone.
        """
        anything, turning = np.zeros(self.count), np.zeros(self.count)
        if self.lines and self.depth is not None:
            for a, b in motion.steps(self.count, 6):
                path = motion.carry(self.ids, self.depth, self.lines, a, b)
                if len(path.start):
                    move = np.median(np.hypot(*(path.end - path.start).T))
                    turning[a + 1:b + 1] = move * 100 * self.fps / (b - a)
        for name in {n for line in self.lines for n in line["objects"]}:
            boxes = np.array([line["objects"].get(name, {}).get("box", [np.nan] * 4)
                              for line in self.lines])
            step = np.nan_to_num(np.abs(np.diff(boxes, axis=0)).max(1)) * 100 * self.fps
            anything[1:len(step) + 1] = np.maximum(anything[1:len(step) + 1], step)
        return np.maximum(anything, turning), turning


def _hull(a: list, b: list) -> list:
    """The smallest box around two boxes."""
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


class Take:
    """A generated film. Black bars around the picture are cut away before anything is measured."""

    def __init__(self, path: str | Path) -> None:
        self.path, self.clip = Path(path), media.probe(path)
        self.signal = cuts.signal(path)
        self.fps, self.count = self.clip.fps, len(self.signal.score)
        self.seconds = self.count / self.fps
        self.bars = _bars(np.stack(list(media.read_frames(path, width=320, fps=2, grey=True))
                                   or [np.zeros((2, 2), np.uint8)]))

    @property
    def shape(self) -> tuple[int, int]:
        """Width and height of the picture inside the bars."""
        x0, y0, x1, y1 = self.bars
        return round(self.clip.width * (x1 - x0)), round(self.clip.height * (y1 - y0))

    def read(self, first: int, last: int, width: int = WIDTH) -> np.ndarray:
        """Frames `first` up to but not including `last`, RGB."""
        width = min(width, self.clip.width)
        found = [self._crop(frame) for frame in media.read_frames(
            self.path, width=width, start=max(0.0, (first - 0.25) / self.fps),
            seconds=max(1, last - first) / self.fps)]
        if not found:
            raise media.ToolError(f"{self.path} has no frames from {first} to {last}")
        return np.stack(found[:last - first])

    def stills(self, numbers: list[int]) -> list[np.ndarray]:
        """Single frames, larger than `read` gives them, in the order asked for."""
        found = dict(media.pick_frames(self.path, numbers, width=min(STILL, self.clip.width)))
        nearest = [min(found, key=lambda n: abs(n - number)) for number in numbers]
        return [self._crop(found[n]) for n in nearest]

    def _crop(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        x0, y0, x1, y1 = self.bars
        return frame[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)]


def _bars(frames: np.ndarray) -> tuple[float, float, float, float]:
    """The part of the frame that ever shows a picture, as fractions. Bars must match in pairs."""
    level = np.percentile(frames, 95, axis=0) if len(frames) > 1 else frames[0]
    edges = []
    for axis in (0, 1):  # columns, then rows
        lit = np.flatnonzero((level.max(axis) > 24) | (np.ptp(level, axis=axis) > 8))
        size = level.shape[1 - axis]
        low, high = (int(lit[0]), size - 1 - int(lit[-1])) if len(lit) else (0, 0)
        paired = min(low, high) >= 0.01 * size and abs(low - high) <= 0.02 * size + 1
        edges.append((low / size, 1 - high / size) if paired else (0.0, 1.0))
    (x0, x1), (y0, y1) = edges
    return x0, y0, x1, y1


@dataclass
class Span:
    """The stretch of film that shows one drafted shot."""

    shot: Drafted
    first: int  # film frame
    last: int  # one past the last film frame
    firm: tuple[bool, bool]  # whether each end is a cut that was found, not an estimate

    def second(self, share: float, fps: float) -> float:
        return (self.first + share * (self.last - 1 - self.first)) / fps


# ------------------------------------------------------------------------------------------------
# Cuts
# ------------------------------------------------------------------------------------------------
def align(draft: list[float], film: list[float]) -> tuple[float, list[tuple]]:
    """Pair drafted cuts with film cuts, keeping their order. Unpaired ones come with None.

    A pair costs its distance over half a second and a missing or extra cut costs 1, so nothing
    further than a second apart is ever paired.
    """
    n, m = len(draft), len(film)
    cost = np.zeros((n + 1, m + 1))
    cost[:, 0], cost[0] = np.arange(n + 1), np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost[i, j] = min(cost[i - 1, j] + 1, cost[i, j - 1] + 1,
                             cost[i - 1, j - 1] + abs(draft[i - 1] - film[j - 1]) / 0.5)
    pairs, i, j = [], n, m
    while i or j:
        if i and j and cost[i, j] == cost[i - 1, j - 1] + abs(draft[i - 1] - film[j - 1]) / 0.5:
            i, j = i - 1, j - 1
            pairs.append((i, j))
        elif i and cost[i, j] == cost[i - 1, j] + 1:
            i -= 1
            pairs.append((i, None))
        else:
            j -= 1
            pairs.append((None, j))
    return float(cost[n, m]), pairs[::-1]


def clock(draft: list[float], film: list[float], ends: tuple[float, float]) -> tuple[float, float]:
    """The one stretch and offset that explain most cuts, or (1, 0) when the draft's times do.

    A film that runs 3 percent slow has one fault, not eight late cuts. But two numbers can explain
    any two cuts, so a clock is only believed when it lands three marks (cuts or the film's end)
    within 0.12 s, and halves an error that is worth explaining.
    """
    marks = [*film, ends[1]]

    def misses(stretch: float, offset: float) -> np.ndarray:
        """Distance from each drafted cut and the end to the mark it is paired with."""
        moved = [stretch * t + offset for t in draft]
        gaps = [abs(moved[i] - film[j]) if i is not None and j is not None else 1.0
                for i, j in align(moved, film)[1] if i is not None]
        return np.array([*gaps, min(1.0, abs(stretch * ends[0] + offset - ends[1]))])

    def price(stretch: float, offset: float) -> float:
        return float(misses(stretch, offset).sum() * 2 + 8 * abs(stretch - 1) + abs(offset) / 2)

    offsets = [0.0] + [f - d for d in draft for f in film if 0.2 < abs(f - d) <= 2]
    tries = [(s, o) for s in np.arange(0.9, 1.1001, 0.005) for o in offsets]
    best = min(tries, key=lambda pair: price(*pair))
    before, after = misses(1.0, 0.0), misses(*best)
    needed = 3 if best[1] == 0 else 4  # an offset is a second number to explain things with
    if before.max() <= CUT[0] or np.sum(after <= 0.12) < min(needed, len(marks) + 1) \
            or after.sum() > before.sum() / 2:
        return 1.0, 0.0
    # Refine on the pairs: the median slope between any two of them, then the median offset.
    moved = [best[0] * t + best[1] for t in draft]
    pairs = [(draft[i], film[j]) for i, j in align(moved, film)[1]
             if i is not None and j is not None]
    pairs += [(0.0, 0.0)] if best[1] == 0 else []
    if abs(best[0] * ends[0] + best[1] - ends[1]) <= 0.12:
        pairs.append(ends)
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for k, a in enumerate(pairs) for b in pairs[k + 1:]
              if abs(b[0] - a[0]) > 0.5]
    stretch = float(np.median(slopes)) if slopes else float(best[0])
    offset = float(np.median([f - stretch * d for d, f in pairs])) if best[1] else 0.0
    return stretch, offset


def survival(take: Take, at: float, kind: str) -> float:
    """Share of corners that can be followed across a moment. A cut kills them, a flash does not."""
    reach = 1 if kind == "hard" else round(0.6 * take.fps)  # a dissolve takes a while
    middle = round(at * take.fps)
    first = max(0, middle - reach)
    last = min(take.count, middle + (1 if kind == "hard" else reach))
    pictures = take.read(first, last)
    if len(pictures) < 2:
        return 1.0
    grey = np.stack([motion.even(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)) for f in pictures])
    return motion.follow(grey, 0, len(grey) - 1).survived


def match_cuts(drafted: list[Drafted], take: Take) -> tuple[list[dict], list[Span], tuple]:
    """Find every drafted cut in the film. Returns the cuts, the shots' places, and the clock."""
    begin = drafted[0].start
    wanted = [shot.start - begin for shot in drafted[1:]]
    length = drafted[-1].start + drafted[-1].seconds - begin
    cuts_found = cuts.find(take.signal)
    found, kinds = [cut.at for cut in cuts_found], {cut.at: cut.kind for cut in cuts_found}
    stretch, offset = clock(wanted, found, (length, take.seconds))
    due = [stretch * t + offset for t in wanted]
    pairs = align(due, found)[1]
    placed: dict[int, tuple[float, str]] = {i: (found[j], "found") for i, j in pairs
                                            if i is not None and j is not None}
    spare = [found[j] for i, j in pairs if i is None]
    for i, at in enumerate(due):  # look again where a cut is missing, with a lower threshold
        if i in placed:
            continue
        again = cuts.near(take.signal, at, CUT[1])
        taken = [t for t, _ in placed.values()]
        if again and all(abs(again.at - t) > 0.1 for t in taken + spare) \
                and survival(take, again.at, again.kind) < 0.6:
            placed[i] = again.at, "weak"
    # A cut more than a second out is still the same cut if nothing else can be.
    for i in range(len(due)):
        low = max([placed[k][0] for k in placed if k < i], default=0.0)
        high = min([placed[k][0] for k in placed if k > i], default=take.seconds)
        gap = [t for t in spare if low < t < high]
        lone = i not in placed and all(k in placed for k in (i - 1, i + 1) if 0 <= k < len(due))
        if lone and len(gap) == 1 and abs(gap[0] - due[i]) < 2.5:
            placed[i] = gap[0], "found"
            spare.remove(gap[0])
    rows, edges = [], [(0.0, True)]
    for i, at in enumerate(due):
        when, how = placed.get(i, (None, "missing"))
        off = None if when is None else when - at
        rows.append({"draft_s": round(wanted[i] + begin, 3),
                     "film_s": None if when is None else round(when, 3),
                     "off_s": None if off is None else round(off, 3),
                     "result": "fail" if off is None else grade(abs(off), CUT), "how": how})
        edges.append((at if when is None else when, when is not None))
    for at in spare:
        alive = survival(take, at, kinds[at])
        if alive < 0.35:  # above that the picture went on: a flash or a jolt, checked elsewhere
            sure = kinds[at] == "hard" and alive < 0.2
            rows.append({"draft_s": None, "film_s": round(at, 3), "off_s": None,
                         "result": "fail" if sure else "warn", "how": "extra"})
    due_end = stretch * length + offset
    # A take that runs on past its last drafted moment has a tail, which is not part of the shot.
    edges.append((take.seconds if take.seconds < due_end + CUT[0] else due_end, True))
    # Keep the actual half-open cut interval even if it has just one picture or none.
    # Borrowing a neighbour for motion analysis can turn an empty edit into a usable one.
    marks = np.maximum.accumulate([min(take.count, round(t * take.fps)) for t, _ in edges])
    spans = []
    for k, shot in enumerate(drafted):
        spans.append(Span(shot, int(marks[k]), int(marks[k + 1]), (edges[k][1], edges[k + 1][1])))
    rows.sort(key=lambda row: row["film_s"] if row["film_s"] is not None else row["draft_s"])
    return rows, spans, (stretch, offset)


def timing(span: Span, rows: list[dict], clocks: tuple, take: Take, opening: bool) -> list[Check]:
    """The cut into a shot, its length, and cuts inside it that nobody asked for."""
    shot, fps, checks = span.shot, take.fps, []
    if not opening:
        row = next(r for r in rows if r["draft_s"] == round(shot.start, 3))
        limit = f"within {CUT[0]} s, {CUT[1]} at most"
        if row["film_s"] is None:
            checks.append(Check("cut.in", shot.start, None, "s", limit, "fail", "high",
                                [span.first / fps], "The cut into this shot is missing.", 4.0))
        else:
            off = row["off_s"]
            checks.append(Check("cut.in", shot.start, row["film_s"], "s", limit, row["result"],
                                "medium" if row["how"] == "weak" else "high", [row["film_s"]],
                                f"It starts {abs(off):.2f} s {'late' if off > 0 else 'early'}.",
                                abs(off) / CUT[1]))
    have, want = (span.last - span.first) / fps, shot.seconds * clocks[0]
    short = want - have
    limit = f"no more than {CUT[0]} s short, {CUT[1]} at most"
    if not all(span.firm):
        checks.append(blank("length", "An end of this shot is an estimate.", shot.seconds))
    elif short > CUT[0]:
        checks.append(Check("length", shot.seconds, have, "s", limit, grade(short, CUT), "high",
                            [span.first / fps, span.last / fps],
                            f"It is {short:.2f} s too short.", short / CUT[1]))
    else:
        long = -short > CUT[0]
        checks.append(Check("length", shot.seconds, have, "s", limit, "warn" if long else "pass",
                            "high", [span.last / fps] if long else [],
                            f"It is {-short:.2f} s too long and can be trimmed." if long else ""))
    inside = [r for r in rows if r["how"] == "extra"
              and span.first / fps <= r["film_s"] < span.last / fps]
    times = [r["film_s"] for r in inside]
    worst = max((r["result"] for r in inside), key=RANK.get, default="pass")
    where = " and ".join(f"{t:.2f} s" for t in times)
    checks.append(Check("cut.extra", 0, len(times), "cuts", "none", worst, "high", times,
                        f"There is a cut at {where} that the draft does not have." if times else "",
                        2.0 * len(times)))
    return checks


# ------------------------------------------------------------------------------------------------
# Broken pictures
# ------------------------------------------------------------------------------------------------
def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """Start and length of every run of True."""
    edges = np.flatnonzero(np.diff(np.r_[0, flags.astype(int), 0]))
    return [(int(a), int(b - a)) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def repeats(grey: np.ndarray, stir: np.ndarray, turning: np.ndarray, fps: float,
            begin: float) -> Check:
    """Pictures shown again.

    `stir` is how fast anything in the draft moves at each of these frames, `turning` how fast the
    camera does. Coding makes the frames of a quiet shot nearly equal, so a frozen picture is only
    believed when the frames on both sides of it move. At the edge of a shot there is one side, and
    the draft's camera has to be moving instead.
    """
    name, limit = "picture.repeats", f"none, or under {STALL} s"
    if len(grey) < 2:
        return blank(name, "Only one frame to check.")
    change, block = np.zeros(len(grey)), np.zeros(len(grey))
    for i in range(1, len(grey)):
        step = cv2.absdiff(grey[i], grey[i - 1])
        h, w = step.shape
        tiles = cv2.resize(step.astype(np.float32), (max(1, w // 20), max(1, h // 20)),
                           interpolation=cv2.INTER_AREA)
        change[i], block[i] = step.mean(), np.percentile(tiles, 99)
    if np.median(block[1:]) < 2:
        if np.median(stir) > 1:
            return Check(name, 0, len(grey), "frames", limit, "fail", "medium", [begin],
                         "The picture stands still while the draft moves.", 4.0)
        return blank(name, "Nothing moves here, so a frozen picture would not show.")
    same = (change < 0.5) & (block < 2)
    same[0] = False
    real = []
    for start, count in _runs(same):
        sides = [block[max(1, start - 2):start], block[start + count:start + count + 2]]
        around = [side.mean() for side in sides if len(side)]
        moving = min(around, default=0) > max(3.0, 4 * block[start:start + count].mean())
        if moving and (len(around) == 2 or turning[start:start + count].max() > 1):
            real.append((start, count))
    if not real:
        return Check(name, 0, 0, "frames", limit, "pass")
    total = sum(count for _, count in real)
    start, longest = max(real, key=lambda run: run[1])
    if longest / fps >= STALL:
        held = stir[start:start + longest].max() > 1
        return Check(name, 0, longest, "frames", limit, "fail" if held else "warn", "high",
                     [begin + start / fps],
                     f"The picture freezes for {longest} frames at {begin + start / fps:.2f} s.", 2.0)
    gaps = np.diff([start for start, _ in real])
    if len(gaps) >= 3 and np.mean(gaps % np.median(gaps) == 0) >= 0.6:
        return Check(name, 0, total, "frames", limit, "warn", "high", [begin + real[0][0] / fps],
                     f"One frame in {np.median(gaps):.0f} is a repeat, as when a film is stored at "
                     "another rate than it was made at.", 0.5)
    return Check(name, 0, total, "frames", limit, "warn", "high",
                 [begin + start / fps for start, _ in real[:3]],
                 f"{total} frame{'s are' if total > 1 else ' is'} shown twice.", 0.5)


def _flashes(small: np.ndarray, black: np.ndarray) -> list[int]:
    """Frames where another picture shows for up to three frames and the old one comes back."""
    flat = small.astype(np.float32).reshape(len(small), -1)
    gap = np.sqrt(np.mean(np.diff(flat, axis=0) ** 2, 1))
    usual, found, i = float(np.median(gap)) if len(gap) else 0.0, [], 1
    while i < len(flat) - 1:
        if gap[i - 1] > max(6.0, 4 * usual) and not black[i]:
            back = [np.sqrt(np.mean((flat[k] - flat[i - 1]) ** 2))
                    for k in range(i + 1, min(i + 4, len(flat)))]
            if min(back) < 0.4 * gap[i - 1]:
                found.append(i)
                i += 1 + int(np.argmin(back))
        i += 1
    return found


def _dark(small: np.ndarray) -> np.ndarray:
    grey = small.astype(np.float32).mean(-1).reshape(len(small), -1)
    return (grey.mean(1) < 10) & (np.percentile(grey, 98, axis=1) < 26)


def odd_frames(small: np.ndarray, plan: np.ndarray | None, fps: float, begin: float,
               edge: tuple[bool, bool]) -> list[Check]:
    """Black frames and stray flashes, unless the draft has them too.

    `small` holds the film's frames at 64 pixels across and `plan` the draft's, as many of them.
    `edge` says whether the shot opens or closes the film, where a fade to black is no fault.
    """
    black, limit, checks = _dark(small), "none the draft does not have", []
    drafted = 0
    if plan is not None:  # allow the film a third of a second of slack around the draft's dark
        dark = plan.astype(np.float32).mean((1, 2, 3)) < 40
        drafted = int(_dark(plan).sum())
        reach = 2 * round(fps / 3) + 1
        black &= ~(np.convolve(dark, np.ones(reach), "same")[:len(black)] > 0)
    if black.any():
        runs = _runs(black)
        fades = all((edge[0] and a == 0) or (edge[1] and a + n == len(black)) for a, n in runs)
        at = begin + runs[0][0] / fps
        count = int(black.sum())
        checks.append(Check("picture.black", drafted, count, "frames", limit,
                            "warn" if fades and black.mean() < 0.3 else "fail", "high", [at],
                            f"{count} black frame{'s' if count > 1 else ''} from {at:.2f} s.", 2.0))
    else:
        checks.append(Check("picture.black", drafted, 0, "frames", limit, "pass"))
    found = _flashes(small, _dark(small))
    known = _flashes(plan, _dark(plan)) if plan is not None else []
    stray = [i for i in found if not known]
    times = [begin + i / fps for i in stray]
    checks.append(Check(
        "picture.flash", len(known), len(found), "flashes", limit, "fail" if stray else "pass",
        "medium", times[:3], f"A stray picture flashes up at {times[0]:.2f} s." if stray else "",
        2.0 * bool(stray)))
    return checks


def swing(small: np.ndarray, fps: float) -> float:
    """How much the light of the whole frame swells and sinks, in percent either way.

    Each cell of a 4 by 4 grid is compared with its own level a moment before and after. A lamp, a
    subject or a camera move changes some cells more than others. Pumping lifts all of them alike,
    so what counts is the change that four cells in five share. Three distances in time are tried,
    since a slow swell hardly shows between neighbouring frames.
    """
    grey = small.astype(np.float32).mean(-1)
    cells = np.stack([cv2.resize(f, (4, 4), interpolation=cv2.INTER_AREA) for f in grey])
    level, most = 100 * np.log(np.maximum(cells.reshape(len(cells), -1), 4)), 0.0
    for lag in (1 / 24, 1 / 12, 1 / 6):
        k = max(1, round(lag * fps))
        if len(level) < 2 * k + 8:
            continue
        bend = level[2 * k:] - 2 * level[k:-k] + level[:-2 * k]
        low, high = np.percentile(bend, [20, 80], axis=1)
        shared = np.maximum(np.maximum(low, -high), 0)
        # A steady swing of 1 percent either way bends by 4, and half the time by over 2.83.
        most = max(most, float(np.median(shared)) / 2.83)
    return most


def pumping(small: np.ndarray, plan: np.ndarray | None, fps: float, begin: float) -> Check:
    """Light that pumps, beyond what the draft's own lamps do."""
    if len(small) < 0.75 * fps:
        return blank("picture.pumping", "The shot is too short to tell.")
    have, want = swing(small, fps), swing(plan, fps) if plan is not None else 0.0
    over = max(0.0, have - want)
    return Check("picture.pumping", want, have, "% of light", f"{PUMP[0]} over the draft, "
                 f"{PUMP[1]} at most", grade(over, PUMP), "high", [begin + len(small) / 2 / fps],
                 f"The light pumps by about {have:.1f} percent." if over > PUMP[0] else "",
                 over / PUMP[1])


# ------------------------------------------------------------------------------------------------
# Camera
# ------------------------------------------------------------------------------------------------
WORDS = {"pan": ("move right", "move left"), "tilt": ("move up", "move down"),
         "scale": ("push in", "pull back"), "roll": ("roll clockwise", "roll counterclockwise")}
UNITS = {"pan": "% of width over shot", "tilt": "% of width over shot",
         "scale": "% of size over shot", "roll": "degrees over shot"}


def moves(span: Span, grey: np.ndarray, fps: float, masks: dict) -> tuple:
    """The camera's move in the film and in the draft, read from the same places of the picture.

    Also how many of those places go where the draft sends them, see `_obeyed`.
    """
    shot, last = span.shot, len(grey) - 1
    step = max(2, round(fps / 4))
    film = motion.track(grey, masks=masks, step=step)
    plan = [motion.carry(shot.ids, shot.depth, shot.lines, shot.frame(part.first / last),
                         max(shot.frame(part.first / last) + 1, shot.frame(part.last / last)),
                         part.start) for part in film]
    hfov = shot.hfov
    return (motion.rates(film, fps, hfov, grey.shape[1:]),
            motion.rates(plan, shot.fps, hfov, shot.depth.shape[1:]), _obeyed(film, plan, grey))


def _obeyed(film: list, plan: list, grey: np.ndarray) -> tuple[float, float, float] | None:
    """The share of points whose path in the film is the drafted one: of all, of the near, of the far.

    A step takes a quarter of a second. Points that the draft moves by less than half a percent of
    the frame's width in it are left out. None when too few are left to say anything.
    """
    size, right, away = np.array([1.0, grey.shape[1] / grey.shape[2]]), [np.zeros(0)], [np.zeros(0)]
    for have, want in zip(film, plan, strict=True):
        path = (want.end - want.start) * size
        off = np.hypot(*((have.end - have.start)[want.index] * size - path).T)
        long = np.hypot(*path.T)
        right.append((off < 0.3 * long + 0.001)[long > 0.005])
        away.append(want.away[long > 0.005])
    right, away = np.concatenate(right), np.concatenate(away)
    if len(right) < 100:
        return None
    near, far = np.quantile(away, [1 / 3, 2 / 3])
    return tuple(float(part.mean()) for part in (right, right[away <= near], right[away >= far]))


def camera(span: Span, grey: np.ndarray, fps: float, masks: dict) -> list[Check]:
    """Whether the drafted move happened, stopped or turned round, and whether a held shot holds.

    The surest sign is that points of the film go where the draft's depth and camera send them. The
    four directions then say what went wrong. A step sideways and a turn look alike to those.
    """
    if len(grey) < 2 or span.shot.count < 2:
        return [blank("camera", "A single frame cannot show a camera move.")]
    if span.shot.depth is None or not span.shot.lines:
        return [blank("camera", "The draft has no passes or metrics to compare with.")]
    film, plan, obeyed = moves(span, grey, fps, masks)
    hfov = span.shot.hfov
    have, want = motion.total(film, hfov), motion.total(plan, hfov)
    known = np.isfinite([have.pan, want.pan]).all()
    if not known and obeyed is None:
        return [blank("camera", "Too few points could be followed.")]
    sure = known and np.nanmean(film.kept) > 0.6 and have.measured > 0.8
    trust = "high" if sure else "medium"
    begin, end = span.first / fps, (span.last - 1) / fps
    look = [begin, (begin + end) / 2, end]
    if not known:
        return [_path(obeyed, [], trust, look)]
    if max(abs(want.pan), abs(want.tilt), abs(want.scale)) < MOVE and abs(want.roll) < ROLL:
        return [held(film, plan, hfov, trust, look)]
    checks = []
    for axis, (plus, minus) in WORDS.items():
        a, b = getattr(want, axis), getattr(have, axis)
        size, name = ROLL if axis == "roll" else MOVE, f"camera.{axis}"
        unit = "degrees" if axis == "roll" else "percent"
        if abs(a) < size:  # the draft holds this direction still
            grown = 1.0 if axis != "roll" else ROLL / MOVE
            result = grade(abs(b - a), (EXTRA[0] * grown, EXTRA[1] * grown))
            checks.append(Check(
                name, a, b, UNITS[axis], f"within {EXTRA[0] * grown:g} of draft, "
                f"{EXTRA[1] * grown:g} at most", result, trust, look, "" if result == "pass" else
                f"The camera should not {plus if b > a else minus}. It does, by {abs(b - a):.0f} "
                f"{unit}.", abs(b - a) / EXTRA[1] / grown))
            continue
        ratio = b / a
        result = ("fail" if ratio < GONE else "pass" if KEPT[0] <= ratio <= KEPT[1] else "warn")
        did = ("It holds still" if abs(ratio) < GONE else "It goes the other way" if ratio < 0 else
               f"It does {ratio:.1f} times that")
        checks.append(Check(
            name, a, b, UNITS[axis], f"{KEPT[0]} to {KEPT[1]} of draft", result, trust, look,
            "" if result == "pass" else f"The camera should {plus if a > 0 else minus} by "
            f"{abs(a):.0f} {unit}. {did}.", abs(np.log(max(ratio, 0.05))) / np.log(1 / GONE)))
    return checks if obeyed is None else [_path(obeyed, checks, trust, look), *checks]


def _path(obeyed: tuple[float, float, float], checks: list[Check], trust: str, look: list) -> Check:
    """How much of the picture moves as drafted. It overrules what the four directions say."""
    every, near, far = obeyed
    wrong = [check for check in checks if RANK[check.result]]
    result, say = "warn", f"Only {every:.0%} of the picture moves as drafted."
    if every >= OBEY:
        result, say = "pass", ""
        for check in wrong:
            check.result, check.say, check.off = "pass", "", 0.0
            check.limit += ", or camera.path passes"
    elif near >= OBEY:  # the camera is right and the sense of depth is not
        say = ("What is near moves as drafted. The background does not: "
               f"{far:.0%} of it goes where a real one would.")
        for check in wrong:
            check.result, check.off = "not measured", 0.0
            check.say = "Near and far parts of the picture disagree. See camera.path."
    elif not wrong and checks:
        say += " Its directions add up right over the shot, but not moment by moment."
    return Check("camera.path", 1.0, every, "share of the points that move as drafted",
                 f"{OBEY} or more", result, trust, look, say, (1 - every) * (result != "pass"))


def held(film: motion.Motion, plan: motion.Motion, hfov: float, trust: str, look: list) -> Check:
    """A locked shot must not drift: how far the picture wanders from where it began, per second."""
    good = np.isfinite(film.pan) & np.isfinite(plan.pan)
    seconds = np.gradient(film.times)
    paths = [np.cumsum(((a - b) * seconds)[good]) * grow for a, b, grow in (
        (film.pan, plan.pan, 100 / hfov), (film.tilt, plan.tilt, 100 / hfov),
        (film.scale, plan.scale, 50))]  # growth moves the edge of the frame by half its amount
    wander = max(np.ptp(np.r_[0, path]) for path in paths)
    drift = float(wander / max(seconds.sum(), 0.5))
    return Check("camera.held", 0.0, drift, "% of width per second",
                 f"up to {DRIFT[0]}, {DRIFT[1]} at most", grade(drift, DRIFT), trust, look,
                 f"The camera should hold still. It drifts by {drift:.1f} percent of the width per "
                 "second." if drift > DRIFT[0] else "", drift / DRIFT[1])


# ------------------------------------------------------------------------------------------------
# Subjects
# ------------------------------------------------------------------------------------------------
SMALLEST = 0.05  # share of the frame's height below which a subject is not judged
PLAIN = 0.1  # the same for one of no everyday class, which only its colour can give away
CLOSE = 64  # pixels: what is lower than this in the detector's own picture gets a closer look
NEAR = 0.15  # share of the frame: this far from its drafted place a subject still counts as there
HINT = 0.25  # the score that will do in a closer look, as the draft says that something is there
FACED = 0.12  # share of the frame's height that a head needs before its face is judged
NOSE = 0.58  # how far a nose stands out in front of the eyes, in gaps between them
ASTRAY = 45  # degrees between the drafted turn of a head and the one that is seen
PROFILE = 60, 130  # degrees of turn between which a head is seen from the side
TO_US = 12  # degrees: a face turned less than this looks at the camera. Real profiles measured 19 up
SLACK = 0.04  # share of the frame's height that a subject may be off, however small it is
FACE = 0.78  # height of a found face over the height of the head it is on, both ending at the chin
# A detector may call a pickup a truck. One of the same family is accepted, and said.
FAMILIES = ({"car", "truck", "bus", "train"}, {"motorcycle", "bicycle"},
            {"dog", "cat", "sheep", "cow", "horse", "bear", "zebra", "giraffe", "elephant"},
            {"chair", "couch", "bench"}, {"cup", "bowl", "vase", "bottle", "wine glass"},
            {"tv", "laptop"}, {"bird", "kite", "airplane"})
LIMBED = {"person"} | FAMILIES[1] | FAMILIES[2]  # how tall they look depends on which half is in view
SEARCH = 160  # pixels across the small pictures the colour finder works on
COLOURS = 24  # groups the shot's colours are sorted into
PARTS = (("start", 0.0, 0.2), ("middle", 0.35, 0.65), ("end", 0.8, 1.0))  # shares of the shot
WHOLE = (("", 0.0, 1.0),)  # the same for a single picture
ARRIVAL = 0.5, 1.0  # seconds a subject may come or go early or late


@dataclass
class Sighting:
    """Where one subject was found in the sampled frames, beside where the draft has it."""

    name: str
    draft: list  # one box per sample as fractions, or None while the draft does not show it
    film: list  # the same for the film
    trust: str
    how: str  # "detector" or "colour"
    note: str = ""
    faces: frozenset = frozenset()  # samples in which faces are compared instead of bodies
    other: bool = False  # something else stands in its place, so its size means nothing


def _middle(box: tuple) -> np.ndarray:
    return np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])


def _overlap(a: tuple, b: tuple) -> float:
    """Shared area over joint area of two boxes."""
    wide = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    high = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    both = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - wide * high
    return wide * high / both if both > 0 else 0.0


def _in_view(one: dict | None) -> float:
    """Share of a subject's width that the draft shows, 0 when it is not there.

    A train that fills a quarter of the frame is in view, however long the rest of it is.
    """
    if one is None:
        return 0.0
    full, wide = one.get("full", one["box"]), one["box"][2] - one["box"][0]
    return min(1.0, max(wide / max(full[2] - full[0], 1e-6), wide / 0.25))


def _half_in(one: dict | None) -> bool:
    """Whether a side of the frame cuts off part of a subject.

    Somebody who rides in from the side shows a hand first, then a helmet, then the legs. For a few
    frames the box around what can be seen says nothing about their size.
    """
    left, _, right, _ = (one or {}).get("full", (0, 0, 1, 1))
    return max(0.0, -left) + max(0.0, right - 1) > 0.1 * (right - left)


def _judged(one: dict | None, least: float = SMALLEST) -> bool:
    """Whether the draft shows enough of a subject for anyone to find it."""
    return _in_view(one) >= 0.4 and one["box"][3] - one["box"][1] >= least


def _colour(text: str | None) -> np.ndarray | None:
    """A colour such as #d8a21b in Lab, or None."""
    if not text or len(text) != 7:
        return None
    rgb = np.array([[[int(text[i:i + 2], 16) for i in (1, 3, 5)]]], np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[0, 0].astype(float)


class Palette:
    """A shot's colours sorted into groups, so that patches can be compared by counting."""

    def __init__(self, pictures: np.ndarray) -> None:
        self.size = SEARCH, max(8, round(SEARCH * pictures.shape[1] / pictures.shape[2]))
        points = self._points(pictures)
        some = np.random.default_rng(0).choice(len(points), min(6000, len(points)), False)
        cv2.setRNGSeed(1)
        _, _, self.centres = cv2.kmeans(points[some], min(COLOURS, len(some)), None,
                                        (3, 12, 0.5), 1, cv2.KMEANS_PP_CENTERS)

    def _points(self, pictures: np.ndarray) -> np.ndarray:
        small = [cv2.cvtColor(cv2.resize(f, self.size, interpolation=cv2.INTER_AREA),
                              cv2.COLOR_RGB2LAB) for f in pictures]
        return (np.stack(small) * [0.7, 1, 1]).astype(np.float32).reshape(-1, 3)  # light varies

    def tables(self, pictures: np.ndarray) -> list[np.ndarray]:
        """For each picture, running counts per colour, from which any box is four look-ups."""
        points = np.array_split(self._points(pictures), len(pictures))
        found = []
        for part in points:
            group = ((part[:, None] - self.centres[None]) ** 2).sum(-1).argmin(1)
            table = np.zeros((self.size[1] + 1, self.size[0] + 1, len(self.centres)), np.int32)
            table[1:, 1:] = np.eye(len(self.centres), dtype=np.int32)[group].reshape(
                self.size[1], self.size[0], -1)
            found.append(table.cumsum(0).cumsum(1))
        return found

    @staticmethod
    def count(table: np.ndarray, boxes: np.ndarray) -> np.ndarray:
        """Pixels of each colour inside each box, boxes in pixels."""
        h, w = table.shape[0] - 1, table.shape[1] - 1
        x0, y0, x1, y1 = (np.clip(np.round(v).astype(int), 0, m)
                          for v, m in zip(boxes.T, (w, h, w, h), strict=True))
        return (table[y1, x1] - table[y0, x1] - table[y1, x0] + table[y0, x0]).astype(float)

    def tint(self, shares: np.ndarray) -> np.ndarray:
        """Mean colour of patches, without lightness."""
        return shares @ self.centres[:, 1:]


def _shares(counts: np.ndarray) -> np.ndarray:
    return counts / np.maximum(counts.sum(-1, keepdims=True), 1)


def _tried(table: np.ndarray, size: tuple, scales: tuple) -> np.ndarray:
    """Boxes to try all over the picture, at several sizes and shapes around the wanted one."""
    h, w = table.shape[0] - 1, table.shape[1] - 1
    tried = [np.zeros((0, 4))]
    for scale in scales:
        for shape in (0.75, 1.0, 1.33):
            wide, high = size[0] * w * scale * shape**0.5, size[1] * h * scale / shape**0.5
            if min(wide, high) < 3 or wide > 0.95 * w:
                continue
            x, y = np.meshgrid(np.arange(wide * 0.3, w - wide * 0.3, max(1, wide * 0.15)),
                               np.arange(high * 0.3, h - high * 0.3, max(1, high * 0.15)))
            tried.append(np.stack([x - wide / 2, y - high / 2, x + wide / 2, y + high / 2],
                                  -1).reshape(-1, 4))
    return np.concatenate(tried)


def _candidates(palette: Palette, table: np.ndarray, size: tuple, colour: np.ndarray | None,
                most: int = 8) -> tuple[np.ndarray, np.ndarray]:
    """Boxes near the wanted size whose colours differ most from the colours just around them.

    A box smaller than the subject has more of the subject around it, and a larger one holds some
    background, so the difference peaks where the box fits. Returns boxes as fractions and scores.
    """
    boxes = _tried(table, size, (0.5, 0.63, 0.8, 1.0, 1.25, 1.6, 2.0))
    if not len(boxes):
        return boxes, np.zeros(0)
    extent = boxes[:, 2:] - boxes[:, :2]
    inside = palette.count(table, boxes)
    around = palette.count(table, np.concatenate([boxes[:, :2] - extent * 0.22,
                                                  boxes[:, 2:] + extent * 0.22], 1)) - inside
    a, b = _shares(inside), _shares(around)
    score = 0.5 * ((a - b) ** 2 / (a + b + 1e-6)).sum(1)
    if colour is not None:  # a hint, as the draft's colours are meant to be close to the real ones
        away = np.hypot(*(palette.tint(a) - colour[1:]).T)
        score = score + 0.3 * np.exp(-((away / 25) ** 2))
    kept: list[int] = []
    middles = (boxes[:, :2] + boxes[:, 2:]) / 2
    for i in np.argsort(-score)[:3000]:
        if all(np.any(np.abs(middles[i] - middles[j]) > 0.35 * extent[i])
               or not 0.6 < extent[i, 1] / extent[j, 1] < 1.6 for j in kept):
            kept.append(int(i))
            if len(kept) == most:
                break
    h, w = table.shape[0] - 1, table.shape[1] - 1
    return np.clip(boxes[kept] / [w, h, w, h], 0, 1), score[kept]


def _trace(options: list, plan: list) -> tuple[list[int], float, float]:
    """One candidate per sample, so that they stand out and keep a steady offset from the draft.

    Clutter moves with the scenery. A subject that was only put in the wrong place still moves as
    the draft says, so its offset stays the same through the shot. Returns the choice, how well it
    stands out, and how far from the draft it is.
    """
    offsets = []
    for (boxes, _), want in zip(options, plan, strict=True):
        shift = (boxes[:, :2] + boxes[:, 2:]) / 2 - _middle(want)
        tall = np.log(np.maximum(boxes[:, 3] - boxes[:, 1], 1e-3) / (want[3] - want[1]))
        offsets.append(np.column_stack([shift, tall]))
    value = [score - 0.8 * np.hypot(*off[:, :2].T)
             for (_, score), off in zip(options, offsets, strict=True)]
    best, back = value[0], []
    for k in range(1, len(value)):
        jump = np.abs(offsets[k][:, None] - offsets[k - 1][None])
        links = best[None] - jump @ np.array([2.5, 1.5, 0.4])
        back.append(links.argmax(1))
        best = value[k] + links.max(1)
    path = [int(best.argmax())]
    for links in reversed(back):
        path.append(int(links[path[-1]]))
    path.reverse()
    away = np.median([offsets[k][i, :2] for k, i in enumerate(path)], axis=0)
    return (path, float(np.median([options[k][1][i] for k, i in enumerate(path)])),
            float(np.hypot(*away)))


def stand_out(shot: Drafted, pictures: np.ndarray, shares: list[float], names: list[str]
              ) -> list[Sighting]:
    """Find subjects no detector knows: whatever stands out and moves as the draft says.

    This follows colour and place, not meaning. It cannot tell a gorilla from a red door that
    happens to be where the gorilla should be, so everything it finds has low trust.
    """
    palette = Palette(pictures)
    tables = palette.tables(pictures)
    found, taken = [], []
    for name in names:
        seen = [shot.seen(name, share) for share in shares]
        plan = [tuple(one["box"]) if _judged(one, PLAIN) else None for one in seen]
        film: list = [None] * len(shares)
        colour = _colour(shot.cast.get(name, {}).get("colour"))
        options, where = [], []
        for k, box in enumerate(plan):
            if box is None:
                continue
            boxes, score = _candidates(palette, tables[k], (box[2] - box[0], box[3] - box[1]),
                                       colour)
            free = np.array([not any(k in other and _overlap(one, other[k]) > 0.4
                                     for other in taken) for one in boxes], bool)
            if free.any():
                options.append((boxes[free], score[free]))
                where.append(k)
        if where:
            path, strength, away = _trace(options, [plan[k] for k in where])
            # The further from its place, the more it has to stand out to be taken for the subject.
            if strength >= 0.55 + 1.2 * max(0.0, away - 0.05):
                for k, (boxes, _), i in zip(where, options, path, strict=True):
                    film[k] = tuple(float(v) for v in boxes[i])
        taken.append({k: box for k, box in enumerate(film) if box})
        found.append(Sighting(name, plan, film, "low", "colour"))
    return found


def _family(kind: str) -> set[str]:
    return next((family for family in FAMILIES if kind in family), {kind})


def _around(picture: np.ndarray, box: tuple) -> tuple[np.ndarray, tuple]:
    """A square cut out around a box, lit up if it is dark, and where it lies in the picture."""
    high, wide = picture.shape[:2]
    x, y = _middle(box) * [wide, high]
    side = max(4 * (box[3] - box[1]) * high, 1.3 * (box[2] - box[0]) * wide, 0.2 * wide) / 2
    x0, x1 = int(max(0, x - side)), int(min(wide, x + side))
    y0, y1 = int(max(0, y - side)), int(min(high, y + side))
    part = picture[y0:y1, x0:x1].copy()
    level = max(part.mean() / 255, 0.001)
    if level < 0.25:
        curve = (np.arange(256) / 255) ** max(0.4, np.log(0.35) / np.log(level))
        part = (255 * curve).astype(np.uint8)[part]
    return part, (x0 / wide, y0 / high, x1 / wide, y1 / high)


def spot(picture: np.ndarray, seats: list, names: set[str]) -> list[detect.Found]:
    """Everyday things in a picture, looking again wherever a subject is small or missing.

    `seats` holds the (box, class) of what the draft shows. The detector shrinks a picture to 640
    pixels, in which a man far away in the dark is a smudge. Cut out and lit up, he is found.
    """
    things = detect.objects(picture, names=names)
    tall = picture.shape[0] * detect.OBJECT_SIDE / max(picture.shape[:2])
    for box, kind in seats:
        there = [t for t in things if t.name in _family(kind)
                 and np.hypot(*(_middle(t.box) - _middle(box))) < NEAR]
        if there and (box[3] - box[1]) * tall >= CLOSE:
            continue
        part, (x0, y0, x1, y1) = _around(picture, box)
        size = np.array([x1 - x0, y1 - y0] * 2)
        found = [detect.Found(t.name, tuple(map(float, t.box * size + [x0, y0, x0, y0])), t.score)
                 for t in detect.objects(part, score=HINT, names=_family(kind))]
        found = [t for t in found if np.hypot(*(_middle(t.box) - _middle(box))) < NEAR]
        if not found:
            continue
        best = min(found, key=lambda t: np.hypot(*(_middle(t.box) - _middle(box))) - 0.1 * t.score)
        if there and any(inner and abs(edge - side) < 0.01 for edge, side, inner in zip(
                best.box, (x0, y0, x1, y1), (x0 > 0, y0 > 0, x1 < 1, y1 < 1), strict=True)):
            continue  # the cut-out shows only a part of it, and the whole was found before
        things = [t for t in things if t.name not in _family(kind)
                  or _overlap(t.box, best.box) < 0.4] + [best]
    return things


def _assign(wanted: list, seen: list) -> list:
    """Give each wanted (box, kind) the found thing nearest to it, no thing twice.

    Every combination of the four nearest is tried, so two people side by side are not both given
    to the same one. Leaving a subject out costs as much as the width of the frame.
    """
    costs = []
    for box, kind in wanted:
        row = []
        for j, thing in enumerate(seen):
            if thing.name in _family(kind):
                tall = abs(np.log((thing.box[3] - thing.box[1] + 1e-3) / (box[3] - box[1] + 1e-3)))
                row.append((np.hypot(*(_middle(thing.box) - _middle(box))) + 0.3 * min(tall, 1.0)
                            + 0.15 * (thing.name != kind) - 0.1 * thing.score, j))
        costs.append([*sorted(row)[:4], (1.0, None)])
    best: tuple[float, list] = (np.inf, [])

    def place(k: int, spent: float, used: list) -> None:
        nonlocal best
        if spent + 0.1 * (k - len(costs)) >= best[0]:
            return
        if k == len(costs):
            best = spent, used
            return
        for cost, j in costs[k]:
            if j is None or j not in used:
                place(k + 1, spent + cost, [*used, j])

    place(0, 0.0, [])
    return [None if j is None else seen[j] for j in best[1]]


def detected(shot: Drafted, pictures: list[np.ndarray], shares: list[float], names: list[str]
             ) -> tuple[list[Sighting], list[list]]:
    """Find subjects of an everyday class. Also returns everything of those classes, to count.

    When the frame cuts a person off, two very different sizes can both reach from the top of the
    frame to its bottom. Then the face is compared with the drafted head instead of the body.
    """
    kinds = {name: shot.cast[name]["class"] for name in names}
    wanted = set().union(*(_family(kind) for kind in kinds.values()))
    things = []
    draft = {name: [None] * len(shares) for name in names}
    film = {name: [None] * len(shares) for name in names}
    scores: dict[str, list] = {name: [] for name in names}
    called: dict[str, list] = {name: [] for name in names}
    close: dict[str, set] = {name: set() for name in names}
    for k, share in enumerate(shares):
        here = [(name, one) for name in names if _judged(one := shot.seen(name, share))]
        seats = [(one["box"], kinds[name]) for name, one in here]
        things.append(spot(pictures[k], seats, wanted))
        faces = None
        for (name, one), thing in zip(here, _assign(seats, things[k]), strict=True):
            draft[name][k] = tuple(one["box"])
            if thing is None:
                continue
            film[name][k] = thing.box
            scores[name].append(thing.score)
            called[name].append(thing.name)
            head = one.get("head")
            if not head or one["box"][3] < 0.97 or head[3] - head[1] < 0.08 \
                    or abs(one.get("facing", 0)) > 80 or head[1] < -0.02:
                continue
            faces = detect.faces(pictures[k]) if faces is None else faces
            box = thing.box
            mine = [f for f in faces if box[0] <= _middle(f.box)[0] <= box[2]
                    and box[1] - 0.05 <= _middle(f.box)[1] <= box[3]]
            if mine:
                film[name][k] = max(mine, key=lambda f: f.box[3] - f.box[1]).box
                draft[name][k] = (head[0], head[3] - FACE * (head[3] - head[1]), head[2], head[3])
                close[name].add(k)
    found = []
    for name in names:
        other = [c for c in called[name] if c != kinds[name]]
        note = ""
        if len(other) > len(called[name]) / 2:
            note = f"It looks more like a {max(set(other), key=other.count)}."
        sure = scores[name] and np.median(scores[name]) >= 0.5 and not note
        found.append(Sighting(name, draft[name], film[name], "high" if sure else "medium",
                              "detector", note, frozenset(close[name])))
    return found, things


def _label(shot: Drafted, name: str) -> str:
    text = shot.cast.get(name, {}).get("label") or name
    return text[0].upper() + text[1:]


def _when(part: str) -> str:
    return f" at the {part}" if part else ""


def _low(label: str) -> str:
    """A label for the middle of a sentence. Names keep their capital, "The guard" loses it."""
    return label[0].lower() + label[1:] if label.lower().startswith(("the ", "a ", "an ")) else label


def placed(shot: Drafted, sight: Sighting, shares: list[float], times: list[float],
           parts: tuple = PARTS) -> list[Check]:
    """Whether a subject is there, and its place and height at the start, middle and end."""
    name, label = f"subject.{sight.name}", _label(shot, sight.name)
    due = [k for k, box in enumerate(sight.draft) if box]
    if not due:
        return [blank(f"{name}.there", f"{label} is too small or too much hidden to judge.")]
    both = [k for k in due if sight.film[k]]
    share = len(both) / len(due)
    gone = [times[k] for k in due if not sight.film[k]]
    result = "pass" if share >= 0.7 else "warn" if share >= 0.3 else "fail"
    say = "" if result == "pass" else (f"{label} cannot be found." if share < 0.3 else
                                       f"{label} is there for only part of the shot.")
    checks = [Check(f"{name}.there", len(due), len(both), "sampled frames", "7 in 10", result,
                    sight.trust, gone[:3], sight.note if result == "pass" and sight.note else say,
                    0.0 if result == "pass" else 2 * (1 - share))]
    if result == "pass" and sight.note:
        checks[0].result = "warn"
    if share < 0.3:
        return checks
    if sight.other:
        return checks + [blank(f"{name}.{what}", f"{label} was not recognised, so this is not known.")
                         for what in ("centre", "height")]
    if shot.cast[sight.name].get("class") in LIMBED:
        both = [k for k in both if not _half_in(shot.seen(sight.name, shares[k]))] or both
    found = []
    for part, low, high in parts:
        here = [k for k in both if low <= shares[k] <= high]
        if here:
            shift = np.median([_middle(sight.film[k]) - _middle(sight.draft[k]) for k in here], 0)
            tall = np.median([np.log((sight.film[k][3] - sight.film[k][1])
                                     / (sight.draft[k][3] - sight.draft[k][1])) for k in here])
            headless = np.mean([sight.film[k][1] < 0.012 and sight.draft[k][1] > 0.04 for k in here])
            found.append((part, here[len(here) // 2], shift, float(np.exp(tall)), headless > 0.5))
    if not found:
        return checks
    part, k, shift, *_ = max(found, key=lambda p: np.hypot(*p[2]))
    away, where = 100 * float(np.hypot(*shift)), _middle(sight.draft[k])
    result = grade(away, CENTRE)
    way = (("too far right" if shift[0] > 0 else "too far left") if abs(shift[0]) >= abs(shift[1])
           else ("too low" if shift[1] > 0 else "too high"))
    checks.append(Check(
        f"{name}.centre", where, where + shift, "fraction of the frame, x and y",
        f"within {CENTRE[0]:g} % of the frame, {CENTRE[1]:g} at most", result, sight.trust,
        [times[k]], "" if result == "pass" else
        f"{label} is {away:.0f} percent of the frame {way}{_when(part)}.", away / CENTRE[1]))
    part, k, _, ratio, headless = max(found, key=lambda p: (p[4], abs(np.log(p[3]))))
    size = max(ratio, 1 / ratio)
    high = sight.draft[k][3] - sight.draft[k][1]
    result = "pass" if abs(high * ratio - high) < SLACK else grade(size, HEIGHT)
    say = f"{label} is {size:.1f} times too {'large' if ratio > 1 else 'small'}{_when(part)}."
    if headless:  # what can be seen is only part of the height, so the real one is larger
        result = "fail" if ratio > HEIGHT[0] else "warn"
        say = f"The top of the frame cuts {_low(label)} off{_when(part)}. In the draft it does not."
    checks.append(Check(
        f"{name}.height", high, high * ratio, "fraction of the frame's height",
        f"{1 / HEIGHT[0]:.2f} to {HEIGHT[0]} of draft, {1 / HEIGHT[1]:.2f} to {HEIGHT[1]} at most, "
        f"or {SLACK:.0%} of the frame",
        result, sight.trust, [times[k]], "" if result == "pass" else say,
        float(np.log(size) / np.log(HEIGHT[1])) + headless))
    return checks


def head_turn(face: detect.Found, aspect: float) -> float:
    """Degrees that a head is turned, positive to the right of the frame.

    The nose moves along the line of the eyes, to the side that a head turns to, by the tangent of
    the turn. `aspect` is the frame's width over its height.
    """
    right, left, nose = (np.array(p) * [aspect, 1] for p in face.points[:3])
    eyes = left - right
    aside = (nose - (right + left) / 2) @ eyes / max(eyes @ eyes, 1e-12)
    return float(np.degrees(np.arctan(aside / NOSE)))


def looking(shot: Drafted, stills: list[np.ndarray], sights: list[Sighting], shares: list[float],
            times: list[float]) -> list[Check]:
    """Whether a face can be seen where the draft shows one, and is turned to the drafted side.

    A profile may or may not pass for a face, so nobody is missed there. But a face that looks at the
    camera where the draft shows a profile is somebody who turned away from what they should look at.
    """
    checks = []
    for sight in sights:
        if shot.cast.get(sight.name, {}).get("class") != "person" or sight.other:
            continue
        name, label = f"subject.{sight.name}.face", _label(shot, sight.name)
        front, back, lost, wrong, shown, beside, turned = [], [], [], [], [], [], []
        for k, share in enumerate(shares):
            one = shot.seen(sight.name, share)
            head = one.get("head") if one else None
            if not head or head[3] - head[1] < FACED or _in_view(one) < 0.4:
                continue
            turn, body = one["facing"], sight.film[k] or one["box"]
            here = [f for f in detect.faces(stills[k])
                    if body[0] - 0.05 <= _middle(f.box)[0] <= body[2] + 0.05
                    and body[1] - 0.05 <= _middle(f.box)[1] <= body[3]]
            if abs(turn) >= PROFILE[1]:
                back.append(k)
                shown += [k] if here else []
                continue
            if abs(turn) <= PROFILE[0]:
                front.append(k)
                lost += [] if here else [k]
            if not here:
                continue
            high, wide = stills[k].shape[:2]
            seen = head_turn(max(here, key=lambda f: f.box[3] - f.box[1]), wide / high)
            if abs(turn) > PROFILE[0]:
                beside.append(k)
                turned += [k] if seen * np.sign(turn) < TO_US else []
            elif abs(turn) > 15 and seen * turn < 0 and abs(seen - turn) > ASTRAY:
                wrong.append(k)
        if len(front) >= 3:
            side = np.median([shot.seen(sight.name, shares[k])["facing"] for k in front])
            drafted, other = ("right", "left") if side > 0 else ("left", "right")
            bad, result, say = [], "pass", ""
            if len(wrong) >= 0.3 * len(front):
                bad, result = wrong, "fail"
                say = f"{label} looks to the {other} of the frame, and should look to the {drafted}."
            elif len(lost) >= 0.4 * len(front):
                bad, result = lost, "warn"
                say = f"The face of {_low(label)} cannot be seen for part of the shot, and should be."
            checks.append(Check(name, len(front), len(front) - len(wrong) - len(lost),
                                "frames with the face turned as drafted", "7 in 10", result,
                                "medium", [times[k] for k in bad[:3]], say,
                                3 * len(wrong) / len(front) + len(lost) / len(front)))
        elif len(back) >= 3:
            result = "warn" if len(shown) >= 0.4 * len(back) else "pass"
            checks.append(Check(name, 0, len(shown), "frames that show the face", "4 in 10", result,
                                "medium", [times[k] for k in shown[:3]], "" if result == "pass" else
                                f"The face of {_low(label)} can be seen. The draft shows the back.",
                                len(shown) / len(back)))
        if len(beside) >= 3:
            result = "warn" if len(turned) >= max(2, 0.25 * len(beside)) else "pass"
            checks.append(Check(f"subject.{sight.name}.profile", 0, len(turned),
                                "frames with the face to the camera", "1 in 4", result, "medium",
                                [times[k] for k in turned[:3]], "" if result == "pass" else
                                f"{label} turns to the camera. The draft shows a profile.",
                                len(turned) / len(beside)))
    return checks


def ordered(shot: Drafted, sights: list[Sighting], shares: list[float], times: list[float],
            parts: tuple = PARTS) -> list[Check]:
    """Left to right order, wherever the draft keeps two subjects clearly apart."""
    pairs, wrong, sights = 0, [], [s for s in sights if not s.other]
    for i, one in enumerate(sights):
        for two in sights[i + 1:]:
            for part, low, high in parts:
                here = [k for k, s in enumerate(shares) if low <= s <= high and one.draft[k]
                        and two.draft[k] and one.film[k] and two.film[k]]
                if not here:
                    continue
                want, have = (np.median([_middle(getattr(one, side)[k])[0]
                                         - _middle(getattr(two, side)[k])[0] for k in here])
                              for side in ("draft", "film"))
                if abs(want) < 0.08:
                    continue
                pairs += 1
                if want * have < 0 and abs(have) > 0.05:
                    trust = "low" if "low" in (one.trust, two.trust) else "medium"
                    first, last = (one, two) if want < 0 else (two, one)
                    wrong.append((part, times[here[len(here) // 2]], trust, first, last))
    if not pairs:
        return []
    names = [s.name for s in sights]
    if not wrong:
        low = any(s.trust == "low" for s in sights)
        return [Check("subjects.order", names, names, "left to right", "the same", "pass",
                      "low" if low else "high")]
    part, at, trust, first, last = wrong[0]
    return [Check("subjects.order", [first.name, last.name], [last.name, first.name],
                  "left to right", "the same", "fail", trust, [at],
                  f"{_label(shot, first.name)} should be left of {_low(_label(shot, last.name))}. "
                  f"They are the other way round{_when(part)}.", 3.0)]


def counted(shot: Drafted, things: list[list], shares: list[float], times: list[float]
            ) -> list[Check]:
    """How many of each everyday class there are, by the count most frames agree on."""
    checks = []
    kinds = {info.get("class") for info in shot.cast.values()} & set(detect.NAMES)
    for kind in sorted(kinds):
        want, have = [], []
        for k, share in enumerate(shares):
            ones = [shot.seen(name, share) for name, info in shot.cast.items()
                    if info.get("class") == kind and not info.get("part")]
            if any(one and not _judged(one) for one in ones):
                continue  # somebody is half in view, so either count would be right
            want.append(sum(one is not None for one in ones))
            have.append(sum(t.name == kind and t.box[3] - t.box[1] >= SMALLEST for t in things[k]))
        if len(want) < 3 or not max(want):
            continue
        same = np.mean(np.equal(want, have))
        usual, found = (max(set(values), key=values.count) for values in (want, have))
        steady = have.count(found) / len(have) >= 0.7
        result = "pass" if same >= 0.7 else "fail" if steady and found != usual else "warn"
        checks.append(Check(
            f"count.{kind}", usual, found, "in most frames", "the same in 7 frames of 10", result,
            "medium", times[:1], "" if result == "pass" else
            f"There should be {usual} of class {kind}, and {found} can be seen."
            if result == "fail" else f"The number of class {kind} is not steady.",
            0.0 if result == "pass" else abs(found - usual) + 0.5))
    return checks


def arrivals(span: Span, take: Take, rgb: np.ndarray, sights: list[Sighting],
             shares: list[float]) -> list[Check]:
    """When subjects come into view and leave it, looked for around the drafted moment."""
    checks, last = [], len(rgb) - 1
    shot, fps, begin = span.shot, take.fps, span.first / take.fps
    for sight in sights:
        view = np.array([_in_view(objects.get(sight.name)) for objects in shot.view])
        if not len(view) or view.max() < 0.6:
            continue
        turns = []
        if view[:3].max() < 0.2:
            turns.append(("enters", int(np.argmax(view >= 0.5))))
        if view[-3:].max() < 0.2:
            turns.append(("leaves", len(view) - 1 - int(np.argmax(view[::-1] >= 0.5))))
        for turn, local in turns:
            name, label = f"subject.{sight.name}.{turn}", _label(shot, sight.name)
            due = local / (shot.count - 1) * last
            box = shot.view[local][sight.name]["box"]
            if box[3] - box[1] < PLAIN:  # it grows out of the distance, which is no moment
                checks.append(blank(name, f"{label} is too small to see when it {turn}.",
                                    begin + due / fps))
                continue
            frames = np.unique(np.round(due + np.arange(-6, 7) * fps / 4).astype(int))
            frames = frames[(frames >= 0) & (frames <= last)]
            there = _presence(span, take, rgb, sight, shares, frames, local, turn)
            if there is None:
                checks.append(blank(name, f"{label} was not found, so when it {turn} is not known.",
                                    begin + due / fps))
                continue
            inside = there if turn == "enters" else ~there
            # The moment that agrees with most frames: outside before it, inside after it.
            wrong = [int(inside[:k].sum() + (~inside[k:]).sum()) for k in range(len(frames) + 1)]
            k = int(np.argmin(wrong))
            limit = f"within {ARRIVAL[0]} s, {ARRIVAL[1]} at most"
            if k in (0, len(frames)):
                early = k == 0
                room = abs(frames[0 if early else -1] - due) / fps
                result = "pass" if room <= ARRIVAL[0] else "warn" if room <= ARRIVAL[1] else "fail"
                verb = {"enters": ("is in view before it should enter", "never comes in"),
                        "leaves": ("leaves too early", "does not leave")}[turn][not early]
                checks.append(Check(name, begin + due / fps, None, "s", limit, result, sight.trust,
                                    [begin + due / fps], "" if result == "pass" else
                                    f"{label} {verb}.", 1.5 * (result != "pass")))
                continue
            at = (frames[k - 1] + frames[k]) / 2
            off = (at - due) / fps
            result = grade(abs(off), ARRIVAL)
            checks.append(Check(name, begin + due / fps, begin + at / fps, "s", limit, result,
                                sight.trust, [begin + at / fps], "" if result == "pass" else
                                f"{label} {turn} {abs(off):.1f} s {'late' if off > 0 else 'early'}.",
                                abs(off) / ARRIVAL[1]))
    return checks


def _presence(span: Span, take: Take, rgb: np.ndarray, sight: Sighting, shares: list[float],
              frames: np.ndarray, local: int, turn: str) -> np.ndarray | None:
    """Whether a subject is in view in each of these film frames, or None if it was never found."""
    shot = span.shot
    known = [k for k, box in enumerate(sight.film) if box and sight.draft[k]]
    if not known or sight.other:
        return None
    last = len(rgb) - 1
    if sight.how == "detector":
        kind, there = shot.cast[sight.name]["class"], []
        stills = take.stills([span.first + int(frame) for frame in frames])
        for frame, still in zip(frames, stills, strict=True):
            now = shot.frame(frame / last)
            seat = max(now, local) if turn == "enters" else min(now, local)
            rest = [one["box"] for name, one in shot.view[now].items()
                    if name != sight.name and shot.cast.get(name, {}).get("class") == kind]
            mine = shot.view[seat][sight.name]["box"]
            things = spot(still, [(mine, kind)], _family(kind))
            got = _assign([(mine, kind), *((box, kind) for box in rest)], things)[0]
            there.append(got is not None and np.hypot(*(_middle(got.box) - _middle(mine))) < 0.35)
        return np.array(there)
    # By colour: what the subject looked like where it was found, searched for all over the frame.
    samples = np.stack([rgb[round(shares[k] * last)] for k in known])
    palette = Palette(np.concatenate([samples, rgb[frames]]))
    tables = palette.tables(np.concatenate([samples, rgb[frames]]))
    pixels = np.array([*palette.size, *palette.size])
    looks = np.concatenate([_shares(palette.count(table, np.array([sight.film[k]]) * pixels))
                            for table, k in zip(tables, known, strict=False)])
    look = looks.mean(0)
    alike = float(np.median(np.minimum(looks, look).sum(1)))
    box = sight.film[known[0 if turn == "enters" else -1]]
    there = []
    for table in tables[len(known):]:
        boxes = _tried(table, (box[2] - box[0], box[3] - box[1]), (0.63, 0.8, 1.0, 1.25))
        best = np.minimum(_shares(palette.count(table, boxes)), look).sum(1).max()
        there.append(best > 0.75 * alike)
    return np.array(there)


# ------------------------------------------------------------------------------------------------
# Sound
# ------------------------------------------------------------------------------------------------
RATE = 48000
HOP = 240  # samples between measurements, 5 ms
SPOKEN = 0.3, 0.7  # seconds a line may begin early or late
STRUCK = 0.2, 0.5  # seconds an impact may be off the drafted moment


class Sound:
    """The soundtrack as loudness in the voice band and suddenness, every 5 ms."""

    def __init__(self, samples: np.ndarray) -> None:
        size = 1536  # 32 ms
        padded = np.pad(samples, (size // 2, size))
        count = max(0, len(samples) // HOP)
        window, bins = np.hanning(size), np.fft.rfftfreq(size, 1 / RATE)
        band = (bins >= 300) & (bins <= 3400)
        voice, flux, before = np.zeros(count), np.zeros(count), None
        for start in range(0, count, 512):
            stop = min(count, start + 512)
            rows = np.lib.stride_tricks.sliding_window_view(padded, size)[
                start * HOP:(stop - 1) * HOP + 1:HOP]
            power = np.abs(np.fft.rfft(rows * window, axis=1)) ** 2 / (window.sum() / 2) ** 2
            voice[start:stop] = 10 * np.log10(power[:, band].sum(1) + 1e-10)
            level = np.log10(power + 1e-7)
            joined = level if before is None else np.concatenate([before, level])
            rise = np.maximum(np.diff(joined, axis=0), 0).mean(1)
            flux[stop - len(rise):stop] = rise
            before = level[-1:]
        self.voice, self.flux = voice, flux
        middle = np.median(flux) if count else 0.0
        self.sharp = middle + 6 * (np.median(np.abs(flux - middle)) + 1e-6) if count else np.inf

    def peak(self, at: float, reach: float) -> float | None:
        """The second of the sharpest attack near a moment, or None if nothing is sharp."""
        low, high = max(0, int((at - reach) * RATE / HOP)), int((at + reach) * RATE / HOP)
        part = self.flux[low:high]
        if not len(part) or part.max() < self.sharp:
            return None
        return float((low + part.argmax()) * HOP / RATE)


def heard(shot: Drafted, sound: Sound | None, begin: float, end: float) -> list[Check]:
    """Whether something is said and struck when the draft says so.

    Only loudness is measured, so a line spoken by the wrong person or in the wrong words passes.
    """
    lines, hits = shot.facts.get("speech", []), [
        e for e in shot.facts.get("events", []) if e.get("contact") and e.get("sound")]
    names = [f"speech.{k}" for k in range(1, len(lines) + 1)]
    names += [f"impact.{k}" for k in range(1, len(hits) + 1)]
    if sound is None or not len(sound.voice):
        return [blank(name, "The film has no sound.") for name in names]
    scale, checks = (end - begin) / shot.seconds, []
    slots = [(begin + line["start"] * scale, begin + line["end"] * scale) for line in lines]
    at = np.arange(len(sound.voice)) * HOP / RATE
    spoken = np.zeros(len(at), bool)
    for start, stop in slots:
        spoken |= (at >= start - 0.1) & (at <= stop + 0.1)
    near = (at >= begin - 1) & (at <= end + 1) & ~spoken
    quiet = float(np.median(sound.voice[near])) if near.any() else -100.0
    for name, (start, stop) in zip(names, slots, strict=False):
        slot = (at >= start) & (at <= stop)
        limit = f"within {SPOKEN[0]} s, {SPOKEN[1]} at most"
        loud = float(np.percentile(sound.voice[slot], 60)) if slot.any() else -100.0
        if loud < quiet + 6:
            if quiet > -45:
                checks.append(blank(name, "The sound around this line is as loud as the line, so "
                                    "nothing can be said.", start))
            else:
                checks.append(Check(name, start, None, "s", limit, "warn", "low", [start],
                                    f"No voice is heard at {start:.1f} s, where a line is due.", 1.0))
            continue
        window = (at >= start - SPOKEN[1] - 0.2) & (at <= stop)
        width = min(16, len(sound.voice))
        smooth = np.convolve(sound.voice, np.ones(width) / width, "same")[window]
        first = float(at[window][np.argmax(smooth > (loud + max(quiet, -80)) / 2)])
        off = first - start
        result = grade(abs(off), SPOKEN)
        checks.append(Check(name, start, first, "s", limit, result, "low", [start],
                            "" if result == "pass" else f"The line due at {start:.1f} s begins "
                            f"{abs(off):.1f} s {'late' if off > 0 else 'early'}.",
                            abs(off) / SPOKEN[1]))
    for name, event in zip(names[len(lines):], hits, strict=True):
        due = begin + event["at"] * scale
        found = sound.peak(due, 0.6)
        limit = f"within {STRUCK[0]} s of the drafted moment, {STRUCK[1]} at most"
        if found is None:
            checks.append(Check(name, due, None, "s", limit, "warn", "low", [due],
                                f"No sharp sound is heard near {due:.1f} s: {event['sound']}.", 1.0))
            continue
        result = grade(abs(found - due), STRUCK)
        checks.append(Check(name, due, found, "s", limit, result, "low", [due], "" if
                            result == "pass" else f"The sound due at {due:.1f} s comes "
                            f"{abs(found - due):.2f} s {'late' if found > due else 'early'}.",
                            abs(found - due) / STRUCK[1]))
    return checks


# ------------------------------------------------------------------------------------------------
# Flat look
# ------------------------------------------------------------------------------------------------
FLAT = 5.0, 20.0  # percent of the frame that still looks like the draft
GREY = 24  # levels between the strongest and the weakest channel, up to which the draft's scenery goes


def flat_share(film: np.ndarray, plan: np.ndarray, drawn: bool = False) -> float:
    """Share of a film frame that is even in tone and painted in one of the draft's own colours.

    A drawn film is even in tone by nature, and its cast wears the colours that the draft gave it. Only
    the grey of the scenery then tells the draft from the drawing.
    """
    small = cv2.resize(film, (320, round(320 * film.shape[0] / film.shape[1])),
                       interpolation=cv2.INTER_AREA).astype(np.float32)
    mean = cv2.blur(small, (9, 9))
    spread = np.sqrt(np.maximum(cv2.blur(small**2, (9, 9)) - mean**2, 0)).max(-1)
    paints = plan.reshape(-1, 3).astype(int)
    keys, counts = np.unique((paints + 4) // 8 @ [4096, 64, 1], return_counts=True)
    keys = keys[counts >= 0.01 * len(paints)]
    colours = np.stack([keys // 4096, keys // 64 % 64, keys % 64], 1) * 8.0
    colours = colours[colours.max(1) > 24] if len(colours) else colours  # black is flat anyway
    if drawn and len(colours):
        colours = colours[np.ptp(colours, axis=1) <= GREY]
    if not len(colours):
        return 0.0
    near = np.min([np.abs(mean - colour).max(-1) for colour in colours], axis=0) < 10
    alike = (near & (spread < 1.5)).astype(np.uint8)
    alike = cv2.morphologyEx(alike, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    _, parts, stats, _ = cv2.connectedComponentsWithStats(alike)
    total = 0
    for k in range(1, len(stats)):  # real walls and skies shade off across their width
        area = stats[k, cv2.CC_STAT_AREA]
        if area >= 0.01 * alike.size and mean[parts == k].std(0).max() < 2.5:
            total += area
    return float(total / alike.size)


def flat_look(rgb: np.ndarray, plan: np.ndarray | None, begin: float, fps: float,
              drawn: bool = False) -> Check:
    """Whether the draft's flat colours leaked into the film."""
    name = "look.flat"
    if plan is None:
        return blank(name, "The draft has no clean.mp4 to compare with.")
    at = [round(share * (len(rgb) - 1)) for share in (0.1, 0.3, 0.5, 0.7, 0.9)]
    share = 100 * float(np.median([flat_share(rgb[i], plan[i], drawn) for i in at]))
    result = grade(share, FLAT)
    return Check(name, 100.0, share, "% of the frame", f"up to {FLAT[0]:g} %, {FLAT[1]:g} at most",
                 result, "medium", [begin + at[2] / fps], "" if result == "pass" else
                 f"{share:.0f} percent of the frame still looks like the flat draft.",
                 share / FLAT[1])


# ------------------------------------------------------------------------------------------------
# One shot, one take
# ------------------------------------------------------------------------------------------------
def _masks(shot: Drafted, sights: list[Sighting], shares: list[float], count: int, fps: float,
           size: tuple[int, int]) -> dict:
    """Where moving subjects are, drafted and found, at the first frame of every measured step."""
    masks, (high, wide) = {}, size
    loose = {name for line in shot.lines for name in line["objects"] if shot._moves(name)}
    for first, _ in motion.steps(count, max(2, round(fps / 4))):
        share = first / max(1, count - 1)
        mask = np.zeros(size, bool)
        near = int(np.argmin(np.abs(np.array(shares) - share)))
        boxes = [one["box"] for name in loose if (one := shot.seen(name, share))]
        boxes += [s.film[near] for s in sights if s.name in loose and s.film[near]]
        for x0, y0, x1, y1 in boxes:
            dx, dy = 0.1 * (x1 - x0) + 0.01, 0.1 * (y1 - y0) + 0.01
            mask[int(max(0, y0 - dy) * high):int(min(1, y1 + dy) * high) + 1,
                 int(max(0, x0 - dx) * wide):int(min(1, x1 + dx) * wide) + 1] = True
        masks[first] = mask
    return masks


def subjects(span: Span, take: Take, rgb: np.ndarray
             ) -> tuple[list[Check], list[Sighting], list[float]]:
    """Every check about who is where in a shot, and the sightings behind them."""
    if not span.shot.facts.get("subjects") or not span.shot.lines:
        return [], [], [0.0]
    last = len(rgb) - 1
    # Nine looks at a shot, or one every half second in a long one.
    looks = max(9, min(17, 2 * round(span.shot.seconds) + 1))
    at = np.unique(np.linspace(min(1, last), max(0, last - 1), looks).round().astype(int))
    shares, times = [i / max(1, last) for i in at], [(span.first + i) / take.fps for i in at]
    checks, sights = seen_in(span.shot, take.stills([span.first + int(i) for i in at]), rgb[at],
                             shares, times)
    if last and span.shot.count > 1:
        checks += _doubted(arrivals(span, take, rgb, sights, shares), span.shot.drawn)
    return checks, sights, shares


def seen_in(shot: Drafted, stills: list[np.ndarray], small: np.ndarray, shares: list[float],
            times: list[float], parts: tuple = PARTS) -> tuple[list[Check], list[Sighting]]:
    """Who is where in some pictures of a shot. `small` holds the same pictures in one array."""
    names = list(dict.fromkeys(shot.cast.get(one["name"], {}).get("part") or one["name"]
                               for one in shot.facts["subjects"]))
    known = [n for n in names if shot.cast.get(n, {}).get("class") in detect.NAMES]
    checks, sights, things = [], [], []
    if known:
        try:
            sights, things = detected(shot, stills, shares, known)
        except media.ToolError as problem:
            checks.append(blank("subjects.detector", f"The detector could not be used, so colour "
                                f"had to do: {problem}"))
            known = []
    lost = [s.name for s in sights if any(s.draft)
            and sum(b is not None for b in s.film) < 0.3 * sum(b is not None for b in s.draft)]
    others = [name for name in names if name not in known]
    if others or lost:
        guesses = {s.name: s for s in stand_out(shot, small, shares, others + lost)}
        for sight in list(sights):
            guess = guesses.pop(sight.name, None)
            if guess and any(guess.film) and _astray(guess) < 0.12:
                guess.note = (f"Something is where {_low(_label(shot, sight.name))} should be, "
                              f"but it does not look like a {shot.cast[sight.name]['class']}.")
                guess.other, guess.trust = True, "medium"
                sights[sights.index(sight)] = guess
        sights += guesses.values()
    sights.sort(key=lambda s: names.index(s.name))
    for sight in sights:
        checks += placed(shot, sight, shares, times, parts)
    checks += ordered(shot, sights, shares, times, parts)
    if known:
        checks += looking(shot, stills, sights, shares, times)
    if things:
        checks += counted(shot, things, shares, times)
    return _doubted(checks, shot.drawn), sights


# What a detector says when it does not see somebody. It learned from photographs, so in a drawing that
# may be its own fault, and a take must not be paid for again because of it.
UNSEEN = ".there", ".face", ".profile", ".enters", ".leaves"


def _doubted(checks: list[Check], drawn: bool = False) -> list[Check]:
    """Colour can confirm that a subject is in its place, but it accuses nobody."""
    for check in checks:
        if check.trust == "low" and RANK[check.result]:
            check.result, check.off = "not measured", 0.0
            check.say = f"Only its colour could be looked for. Judge by eye: {check.say}"
        elif drawn and RANK[check.result] and (check.name.startswith("count.")
                                               or check.name.endswith(UNSEEN)):
            check.result, check.off = "not measured", 0.0
            check.say = f"The detector may not know a drawing. Judge by eye: {check.say}"
    return checks


def _astray(sight: Sighting) -> float:
    """Median distance of a sighting from its drafted place, as a fraction of the frame."""
    return float(np.median([np.hypot(*(_middle(a) - _middle(b)))
                            for a, b in zip(sight.film, sight.draft, strict=True) if a and b]))


def check_shot(span: Span, take: Take, rows: list[dict], clocks: tuple, sound: Sound | None,
               video: Path, ends: tuple[bool, bool]) -> tuple[list[Check], list[Sighting], list]:
    """Everything that is measured about one shot."""
    shot, fps, begin = span.shot, take.fps, span.first / take.fps
    checks = timing(span, rows, clocks, take, ends[0])
    if span.first == span.last:
        return checks, [], []
    rgb = take.read(span.first, span.last)
    count = len(rgb)
    grey = np.stack([cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) for frame in rgb])
    beside = [shot.frame(i / max(1, count - 1)) for i in range(count)]
    plan = shot.pictures(video)
    if plan is not None:
        plan = plan[np.minimum(beside, len(plan) - 1)]
    small, small_plan = (None if frames is None else np.stack(
        [cv2.resize(f, (64, 36), interpolation=cv2.INTER_AREA) for f in frames])
        for frames in (rgb, plan))
    stir, turning = (values[beside] for values in shot.stir())
    checks += [repeats(grey, stir, turning, fps, begin),
               *odd_frames(small, small_plan, fps, begin, ends),
               pumping(small, small_plan, fps, begin)]
    found, sights, shares = subjects(span, take, rgb)
    checks += found
    checks += camera(span, grey, fps, _masks(shot, sights, shares, count, fps, grey.shape[1:]))
    checks += heard(shot, sound, begin, span.last / fps)
    checks.append(flat_look(rgb, plan, begin, fps, shot.drawn))
    return checks, sights, shares


def judge(checks: list[Check]) -> tuple[str, str, str]:
    """The shot's verdict, what to do about it, and why in one or two sentences."""
    wrong = sorted((c for c in checks if RANK[c.result] > 0), key=lambda c: -RANK[c.result])
    unknown = [c.name for c in checks if c.result == "not measured"]
    if not wrong:
        if len(unknown) == len(checks):
            return "not measured", "look", "Nothing could be measured."
        rest = f" Not measured: {', '.join(unknown)}." if unknown else ""
        return "pass", "keep", "Does what the draft asks." + rest
    verdict, short = wrong[0].result, any(c.name == "length" and "short" in c.say for c in wrong)
    if all(c.name == "length" or (c.name == "cut.in" and c.film is not None) for c in wrong):
        action = "redo" if short and verdict == "fail" else "trim"
    else:
        action = "redo" if verdict == "fail" else "look"
    why = wrong[0].say
    if len(wrong) > 1:
        why += f" {wrong[1].say}"
    if len(wrong) > 2:
        why += f" And {len(wrong) - 2} more."
    return verdict, action, why


def _pick(draft: media.Draft, shots: tuple[int, int] | None) -> list[dict]:
    chosen = [s for s in draft.shots if shots is None or shots[0] <= s["index"] <= shots[1]]
    if not chosen:
        raise media.ToolError(f"the draft has shots 1 to {len(draft.shots)}, not {shots}")
    return chosen


def match(folder: str | Path, film: str | Path, *, shots: tuple[int, int] | None = None,
          out: str | Path | None = None) -> dict:
    """Check one take against its draft. With `out`, also write the report and the sheets."""
    return _match_with_bounds(folder, film, shots, out)[0]


def _match_with_bounds(folder: str | Path, film: str | Path, shots: tuple[int, int] | None,
                       out: str | Path | None,
                       edit_fps: float | None = None) -> tuple[dict, dict[int, tuple[int, int]]]:
    """Keep integer edit boundaries alongside the report, which gives times in seconds."""
    draft, take = media.Draft.open(folder), Take(film)
    try:
        passes = draft.passes()
    except (FileNotFoundError, KeyError):
        passes = None
    drafted = [Drafted(draft, shot, passes) for shot in _pick(draft, shots)]
    if take.count < len(drafted):
        raise media.ToolError(f"{film} has only {take.count} frames")
    rows, spans, clocks = match_cuts(drafted, take)
    samples = media.audio_samples(take.path, rate=RATE)
    sound = Sound(samples) if len(samples) else None
    rate = draft.fps if edit_fps is None else edit_fps
    bounds = {}
    entries, pages = [], []
    for k, span in enumerate(spans):
        ends = k == 0, k == len(spans) - 1
        checks, sights, shares = check_shot(span, take, rows, clocks, sound, draft.video, ends)
        shot = span.shot
        first, end = take.clip.edit_range(span.first, span.last, rate)
        end = min(end, first + media.rescale_frames(shot.count, draft.fps, rate))
        bounds[shot.index] = first, end
        if end <= first:
            checks.append(Check("edit.frames", 1, 0, "frames", "at least one", "fail",
                                say=f"This cut has no frames at {rate:g} fps."))
        verdict, action, why = judge(checks)
        entries.append({"index": shot.index, "id": shot.id,
                        "film_s": [span.first / take.fps, span.last / take.fps],
                        "verdict": verdict, "action": action, "why": why,
                        "sheet": f"shot-{shot.index:02d}.jpg",
                        "checks": [c.record() for c in checks],
                        "off": round(sum(c.off for c in checks), 3)})
        pages.append((span, sights, shares))
    verdict = max((e["verdict"] for e in entries), key=RANK.get)
    notes = _notes(draft, take, clocks, spans)
    if abs(clocks[0] - 1) > CLOCK[1]:
        verdict = "fail"
    elif verdict == "pass" and (clocks[0] != 1 or clocks[1] != 0):
        verdict = "warn"
    report = {"format": "previs-match/1", "film": str(film), "draft": str(folder),
              "shots_covered": [shot.index for shot in drafted],
              "clock": {"stretch": round(clocks[0], 4), "offset_s": round(clocks[1], 3)},
              "verdict": verdict, "notes": notes, "cuts": rows, "shots": entries}
    if out is not None:
        write(report, pages, draft, take, Path(out))
    return report, bounds


def _notes(draft: media.Draft, take: Take, clocks: tuple, spans: list[Span]) -> list[str]:
    """What a reader has to know before believing the numbers."""
    notes, (stretch, offset) = [], clocks
    if abs(stretch - 1) > CLOCK[0]:
        slow = "slow" if stretch > 1 else "fast"
        notes.append(f"The whole film runs {abs(stretch - 1):.1%} {slow}. This is one fault, and "
                     "cuts are judged after allowing for it. Changing the speed of the file cures "
                     "it.")
    if offset:
        notes.append(f"The whole film is {abs(offset):.2f} s {'late' if offset > 0 else 'early'}. "
                     "Cuts are judged after allowing for it.")
    if take.bars != (0.0, 0.0, 1.0, 1.0):
        notes.append("The film has black bars around the picture. They were cut away before "
                     "measuring.")
    wide, high = take.shape
    have, want = wide / high, draft.timeline["width"] / draft.timeline["height"]
    if abs(have / want - 1) > 0.03:
        notes.append(f"The film is {have:.2f} times as wide as high and the draft {want:.2f}. "
                     "Places and sizes are compared as shares of each frame, so a subject of the "
                     "same shape can read as too tall or too short.")
    tail = take.seconds - spans[-1].last / take.fps
    if tail > CUT[0]:
        notes.append(f"The film goes on for {tail:.2f} s after its last drafted moment. That part "
                     "was not checked.")
    return notes


# ------------------------------------------------------------------------------------------------
# Report
# ------------------------------------------------------------------------------------------------
def _text(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, (list, tuple)):
        return ", ".join(_text(v) for v in value)
    return f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def plain(report: dict) -> list[str]:
    """One line per shot for people."""
    lines = []
    for shot in report["shots"]:
        start, end = shot["film_s"]
        lines.append(f"Shot {shot['index']}, {shot['id']} ({start:.2f} to {end:.2f} s): "
                     f"{shot['verdict']}, {shot['action']}. {shot['why']}")
    return lines


def markdown(report: dict) -> str:
    """The report for people: one line per shot first, then the numbers."""
    out = [f"# {Path(report['film']).name} against its draft", "",
           f"Verdict: **{report['verdict']}**", ""]
    out += [f"- {line}" for line in plain(report)]
    if report["notes"]:
        out += ["", "## Read this first", "", *(f"- {note}" for note in report["notes"])]
    if report["cuts"]:
        out += ["", "## Cuts", "", "| In the draft, s | In the film, s | Off, s | Result |",
                "|---|---|---|---|"]
        for row in report["cuts"]:
            how = {"extra": "not in the draft", "missing": "missing",
                   "weak": "faint, found on a second look"}.get(row["how"], "")
            out.append(f"| {_text(row['draft_s'])} | {_text(row['film_s'])} | "
                       f"{_text(row['off_s'])} | {row['result']}{', ' + how if how else ''} |")
    for shot in report["shots"]:
        out += ["", f"## Shot {shot['index']}, {shot['id']}", "",
                f"**{shot['verdict']}**, {shot['action']}. {shot['why']}", "",
                f"![Shot {shot['index']}, draft above film]({shot['sheet']})", "",
                "| Check | Draft | Film | Unit | Limit | Result | Trust |",
                "|---|---|---|---|---|---|---|"]
        for c in shot["checks"]:
            if c["result"] == "not measured":
                out.append(f"| {c['name']} | {_text(c['draft'])} |  |  | {c['say']} | "
                           "not measured |  |")
            else:
                out.append(f"| {c['name']} | {_text(c['draft'])} | {_text(c['film'])} | "
                           f"{c['unit']} | {c['limit']} | {c['result']} | {c['trust']} |")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------
# Sheets: the draft above the film
# ------------------------------------------------------------------------------------------------
SHEET = 2520  # pixels across, inside the 2560 that a vision model can still read
PAPER, INK, FAINT = (22, 22, 24), (236, 236, 236), (150, 150, 155)
TONES = ((255, 205, 0), (0, 215, 255), (255, 110, 220), (130, 255, 110), (255, 140, 60))
BADGE = {"pass": (60, 170, 90), "warn": (225, 160, 30), "fail": (215, 60, 50)}


def _boxed(picture: np.ndarray, width: int, boxes: list[tuple]) -> Image.Image:
    """A frame at the wanted width with named boxes on it: (box, name, tone, dotted)."""
    height = round(width * picture.shape[0] / picture.shape[1])
    image = Image.fromarray(picture).resize((width, height), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(max(12, width // 40))
    for box, name, tone, dotted in boxes:
        x0, y0, x1, y1 = (round(v * m) for v, m in zip(box, (width, height) * 2, strict=True))
        x0, y0, x1, y1 = max(1, x0), max(1, y0), min(width - 2, x1), min(height - 2, y1)
        if x1 <= x0 or y1 <= y0:
            continue
        if dotted:
            for x in range(x0, x1, 14):
                draw.line([(x, y0), (min(x + 7, x1), y0)], tone, 2)
                draw.line([(x, y1), (min(x + 7, x1), y1)], tone, 2)
            for y in range(y0, y1, 14):
                draw.line([(x0, y), (x0, min(y + 7, y1))], tone, 2)
                draw.line([(x1, y), (x1, min(y + 7, y1))], tone, 2)
            continue
        draw.rectangle([x0, y0, x1, y1], outline=tone, width=3)
        left, _, right, bottom = draw.textbbox((0, 0), name, font)
        up = y0 - (bottom + 6) if y0 > bottom + 6 else y0
        draw.rectangle([x0, up, x0 + right - left + 10, up + bottom + 6], fill=tone)
        draw.text((x0 + 5, up + 1), name, (0, 0, 0), font)
    return image


def _lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, room: int
           ) -> list[str]:
    """Break a sentence into lines that fit."""
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if draw.textlength(longer, font) > room and lines[-1]:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def sheet(entry: dict, span: Span, sights: list[Sighting], shares: list[float],
          draft: media.Draft, take: Take) -> Image.Image:
    """Draft above film at the start, middle and end of a shot, and the frames at its two cuts."""
    shot, fps, gap = span.shot, take.fps, 15
    big = (SHEET - 2 * gap) // 3
    count, video = span.last - span.first, draft.video if draft.video.is_file() else None
    tone = {s.name: TONES[k % len(TONES)] for k, s in enumerate(sights)}
    head, body, note = (ImageFont.load_default(size) for size in (40, 30, 24))

    def drafted(frame: int, width: int) -> np.ndarray:
        frame = int(np.clip(frame, 0, draft.timeline["frames"] - 1))
        if video is None:
            return np.full((round(width * 9 / 16), width, 3), 60, np.uint8)
        return media.frame_at(video, (frame + 0.5) / shot.fps, width=width)

    # The three big pairs.
    picks = [0, len(shares) // 2, len(shares) - 1] if len(shares) > 2 else [0, 0, 0]
    top, low, titles = [], [], []
    for part, k in zip(("start", "middle", "end"), picks, strict=True):
        share = shares[k] if len(shares) > 2 else {"start": 0.02, "middle": 0.5, "end": 0.98}[part]
        place, at = shot.frame(share), round(share * max(0, count - 1))
        named = {s.name: f"{s.name}, face" if k in s.faces else s.name for s in sights}
        plans = [(s.draft[k], named[s.name], tone[s.name]) for s in sights if s.draft[k]]
        finds = [(s.film[k], f"{s.name}?" if s.other else named[s.name], tone[s.name], False)
                 for s in sights if s.film[k]]
        top.append(_boxed(drafted(shot.first + place, big), big, [(*p, False) for p in plans]))
        if count:
            low.append(_boxed(take.read(span.first + at, span.first + at + 1, SHEET)[0], big,
                              [(*p, True) for p in plans] + finds))
        else:
            low.append(Image.new("RGB", top[-1].size, PAPER))
        when = f"{(span.first + at) / fps:.2f} s" if count else "no frames"
        titles.append(f"{part}: draft {shot.start + place / shot.fps:.2f} s, film {when}")
    # Four frames at each end of the shot, the cut in the middle of them.
    tiny = (SHEET - 9 * gap) // 8
    strips = []
    for ends, plan_cut, film_cut in (("into", shot.first, span.first),
                                     ("out of", shot.first + shot.count, span.last)):
        inside = 0 < film_cut < take.count and 0 < plan_cut < draft.timeline["frames"]
        if not inside:
            continue
        plan = [_boxed(drafted(plan_cut + d, tiny), tiny, []) for d in (-2, -1, 0, 1)]
        # Clamp the frame number before computing its exclusive end, as for the draft.
        numbers = [max(0, min(take.count - 1, film_cut + d)) for d in (-2, -1, 0, 1)]
        film = [_boxed(take.read(n, n + 1)[0], tiny, []) for n in numbers]
        firm = span.firm[0 if ends == "into" else 1]
        title = (f"cut {ends} this shot: draft {plan_cut / shot.fps:.2f} s, film "
                 f"{film_cut / fps:.2f} s{'' if firm else ' (an estimate, no cut found)'}")
        strips.append((title, plan, film))
    room = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    words = _lines(room, entry["why"], body, SHEET - 40)
    high = 70 + 38 * len(words) + 40 + top[0].height + low[0].height + gap + 10
    if strips:
        high += 60 + strips[0][1][0].height + max(f.height for _, _, film in strips for f in film)
    page = Image.new("RGB", (SHEET, high + 20), PAPER)
    draw = ImageDraw.Draw(page)
    badge = BADGE.get(entry["verdict"], FAINT)
    draw.rectangle([0, 0, 18, 60 + 38 * len(words)], fill=badge)
    draw.text((34, 10), f"Shot {shot.index}, {shot.id}: {entry['verdict']}, {entry['action']}",
              INK, head)
    key = "Upper row: draft. Lower row: film, dotted where the draft has it, solid where found."
    draw.text((SHEET - 20 - draw.textlength(key, note), 22), key, FAINT, note)
    y = 62
    for line in words:
        draw.text((34, y), line, INK, body)
        y += 38
    y += 8
    for k, title in enumerate(titles):
        x = k * (big + gap)
        draw.text((x + 4, y), title, FAINT, note)
        page.paste(top[k], (x, y + 32))
        page.paste(low[k], (x, y + 32 + top[k].height + 6))
    y += 32 + top[0].height + low[0].height + gap + 12
    x = 0
    for title, plan, film in strips:
        draw.text((x + 4, y), title, FAINT, note)
        for k in range(4):
            left = x + k * (tiny + gap)
            page.paste(plan[k], (left, y + 32))
            if k < len(film):
                page.paste(film[k], (left, y + 38 + plan[k].height))
        middle = x + 2 * (tiny + gap) - gap // 2 - 1
        draw.rectangle([middle - 2, y + 32, middle + 2, y + 38 + plan[0].height + film[0].height],
                       fill=BADGE["fail"])
        x += 4 * (tiny + gap) + gap
    return page


def write(report: dict, pages: list, draft: media.Draft, take: Take, out: Path) -> None:
    """Write match.json, match.md and one sheet per shot."""
    out.mkdir(parents=True, exist_ok=True)
    for entry, (span, sights, shares) in zip(report["shots"], pages, strict=True):
        sheet(entry, span, sights, shares, draft, take).save(out / entry["sheet"], quality=88)
    (out / "match.json").write_text(json.dumps(report, indent=1) + "\n", "utf-8")
    (out / "match.md").write_text(markdown(report), "utf-8")


# ------------------------------------------------------------------------------------------------
# Key pictures
# ------------------------------------------------------------------------------------------------
def match_key(folder: str | Path, picture: str | Path, index: int) -> dict:
    """Check a realistic picture against the draft frame it was made from.

    Whoever is too large or in the wrong place here will be so in every take made from it, and a
    picture costs a small part of what a take does.
    """
    draft = media.Draft.open(folder)
    shot = Drafted(draft, _pick(draft, (index, index))[0], None)
    if not shot.facts.get("subjects") or not shot.lines:
        raise media.ToolError(f"the draft has no measurements of shot {index}")
    try:
        rgb = np.asarray(Image.open(picture).convert("RGB"))
    except OSError as problem:
        raise media.ToolError(f"could not read {picture}: {problem}") from problem
    high, wide = rgb.shape[:2]
    key = shot.facts.get("key", shot.seconds / 2)
    small = cv2.resize(rgb, (WIDTH, round(WIDTH * high / wide)), interpolation=cv2.INTER_AREA)
    # Counting and faces want to see a thing three times before they believe it.
    checks, _ = seen_in(shot, [rgb] * 3, np.stack([small] * 3),
                        [key * shot.fps / max(1, shot.count - 1)] * 3, [key] * 3, WHOLE)
    want, have = draft.timeline["width"] / draft.timeline["height"], wide / high
    checks.append(Check("shape", want, have, "width over height", "within 3 %",
                        "pass" if abs(have / want - 1) <= 0.03 else "warn", "high", [],
                        "" if abs(have / want - 1) <= 0.03 else
                        f"It is {have:.2f} times as wide as high, and the film {want:.2f} times."))
    verdict, _, why = judge(checks)
    return {"format": "previs-key/1", "picture": str(picture), "draft": str(folder),
            "index": shot.index, "id": shot.id, "at": key, "verdict": verdict, "why": why,
            "checks": [c.record() for c in checks], "off": round(sum(c.off for c in checks), 3)}


# ------------------------------------------------------------------------------------------------
# Several takes
# ------------------------------------------------------------------------------------------------
def _together(path: Path, new: dict, key: str, shots: set[int]) -> dict:
    """The new lines, with those that an earlier run wrote about the film's other shots.

    Replace ranking results in full. On edit lines preserve authored settings such as mirror,
    carry and gain when a new take supplies the source and its boundaries.
    """
    try:
        old = json.loads(path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return new
    if any(old.get(name) != new.get(name) for name in ("format", "film", "draft")):
        return new
    lines = new["shots"]
    if key == "shot":
        previous = {line.get(key): line for line in old.get("shots", [])}
        lines = [{**previous.get(line[key], {}), **line} for line in lines]
    done = {line[key] for line in lines}
    kept = [line for line in old.get("shots", []) if line.get(key) in shots - done]
    return {**new, **old, "shots": sorted([*kept, *lines], key=lambda line: line[key])}


def compare_takes(draft: str | Path, takes: list, *, shots: tuple[int, int] | None = None,
                  out: str | Path | None = None) -> dict:
    """Rank takes shot by shot: fewest fails, then fewest warnings, then smallest distance.

    Splicing can correct a cut's timing only when the cut was found. A missing cut and a shot
    that is too short still count against the take. A check measured in another take but missing
    here adds 1 to the distance.
    """
    root = None if out is None else Path(out)
    plan = media.Draft.open(draft)
    timeline, edit_fps = plan.timeline, plan.fps
    if root is not None:
        # Merge first so boundary conversion and splice.read_edit use the same rate.
        shot_numbers = {s["index"] for s in plan.shots}
        edit = {"format": "previs-edit/1", "film": timeline["name"],
                "shots": [{"shot": s["index"]} for s in _pick(plan, shots)],
                "label": "AI-generated video"}
        edit = _together(root / "edit.json", edit, "shot", shot_numbers)
        edit_fps = edit.get("fps", plan.fps)
        edits = {line["shot"]: line for line in edit["shots"]}
    reports, bounds = [], {}
    for k, take in enumerate(takes, 1):
        dest = None if root is None else root / f"take-{k}-{Path(take).stem}"
        report, bounds[str(take)] = _match_with_bounds(draft, take, shots, dest, edit_fps)
        reports.append(report)
    results = []
    for entries in zip(*(r["shots"] for r in reports), strict=True):
        shot = timeline["shots"][entries[0]["index"] - 1]
        # A cut can disappear at the edit rate. It cannot win or penalise the other takes.
        usable = []
        for take, entry in zip(takes, entries, strict=True):
            first, end = bounds[str(take)][shot["index"]]
            if end > first:
                usable.append((take, entry))
        if not usable:
            raise media.ToolError(f"shot {shot['index']} has no frames at {edit_fps:g} fps")
        measured = {c["name"] for _, e in usable for c in e["checks"]
                    if c["result"] != "not measured"}
        ranking = []
        for take, entry in usable:
            count = [c for c in entry["checks"]
                     if not (c["name"] == "cut.in" and c["film"] is not None)
                     and not (c["name"] == "length" and "long" in c["say"])]
            unknown = sum(c["result"] == "not measured" and c["name"] in measured for c in count)
            fails = [c["name"] for c in count if c["result"] == "fail"]
            ranking.append({"film": str(take), "fails": fails,
                            "warnings": [c["name"] for c in count if c["result"] == "warn"],
                            "distance": round(entry["off"] + unknown, 3),
                            "film_s": entry["film_s"], "why": entry["why"]})
        ranking.sort(key=lambda r: (len(r["fails"]), len(r["warnings"]), r["distance"]))
        every = set.intersection(*(set(r["fails"]) for r in ranking))
        best = ranking[0]
        first, end = bounds[best["film"]][shot["index"]]
        frames = end - first
        results.append({"index": shot["index"], "id": shot["id"], "use": best["film"],
                        "in": best["film_s"][0], "frames": frames,
                        "action": "respec" if every and len(ranking) > 1 else
                        "redo" if best["fails"] else "look" if best["warnings"] else "keep",
                        "every_take_fails": sorted(every), "ranking": ranking})
        if root is not None:
            edits[shot["index"]].update(take=str(Path(best["film"]).resolve()),
                                        from_frame=first, frames=frames)
    found = {"format": "previs-takes/1", "draft": str(draft), "shots": results}
    if root is not None:
        ranked = _together(root / "takes.json", found, "index", shot_numbers)
        for name, whole in (("takes.json", ranked), ("edit.json", edit)):
            (root / name).write_text(json.dumps(whole, indent=1) + "\n", "utf-8")
    return found


def advice(found: dict) -> list[str]:
    """Which take to use for each shot, one line each."""
    lines = []
    for shot in found["shots"]:
        best, *rest = shot["ranking"]
        state = ("fails " + ", ".join(best["fails"]) if best["fails"] else
                 "warns on " + ", ".join(best["warnings"]) if best["warnings"] else "is clean")
        line = (f"Shot {shot['index']}, {shot['id']}: use {Path(shot['use']).name} from "
                f"{shot['in']:.2f} s, {shot['frames']} frames. It {state}.")
        if shot["every_take_fails"]:
            line += (f" Every take fails {', '.join(shot['every_take_fails'])}, so change the "
                     "request, not the seed.")
        elif rest:
            line += " Then " + ", ".join(
                f"{Path(r['film']).name} ({len(r['fails'])} fails, {len(r['warnings'])} warnings)"
                for r in rest) + "."
        lines.append(line)
    return lines


def _span(text: str) -> tuple[int, int]:
    first, _, last = text.partition("-")
    try:
        found = int(first), int(last or first)
    except ValueError:
        raise argparse.ArgumentTypeError("give a shot or a run of shots, like 3 or 2-4") from None
    if found[0] < 1 or found[1] < found[0]:
        raise argparse.ArgumentTypeError("give a shot or a run of shots, like 3 or 2-4")
    return found


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a generated film against its draft.")
    parser.add_argument("draft", type=Path, help="the draft's folder")
    parser.add_argument("take", type=Path, nargs="?", help="the generated film, or a key picture")
    parser.add_argument("--takes", type=Path, nargs="+", help="several of them, to rank")
    parser.add_argument("--shots", type=_span, help="the shots the film covers, like 3 or 2-4")
    parser.add_argument("--out", type=Path, help="where to write (default: in the draft's folder)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    options = parser.parse_args(arguments)
    if bool(options.take) == bool(options.takes):
        parser.error("give one take, or several after --takes")
    given = options.takes or [options.take]
    pictures = [path.suffix.lower() in PICTURES for path in given]
    if any(pictures) and (not all(pictures) or not options.shots
                          or options.shots[0] != options.shots[1]):
        parser.error("say which shot the key pictures show, like --shots 3, and give no films")
    try:
        if any(pictures):
            found = sorted((match_key(options.draft, path, options.shots[0]) for path in given),
                           key=lambda one: (RANK[one["verdict"]], one["off"]))
            print(json.dumps(found, indent=1) if options.json else "\n".join(
                f"{Path(one['picture']).name}: {one['verdict']}. {one['why']}" for one in found))
            bad = found[0]["verdict"] == "fail"
        elif options.takes:
            out = options.out or options.draft / "match" / "takes"
            found = compare_takes(options.draft, options.takes, shots=options.shots, out=out)
            print(json.dumps(found, indent=1) if options.json else "\n".join(advice(found)))
            bad = any(shot["ranking"][0]["fails"] for shot in found["shots"])
        else:
            out = options.out or options.draft / "match" / options.take.stem
            report = match(options.draft, options.take, shots=options.shots, out=out)
            print(json.dumps(report, indent=1) if options.json else "\n".join(
                [f"{options.take.name}: {report['verdict']}", *report["notes"], *plain(report),
                 f"Sheets and numbers: {out}"]))
            bad = report["verdict"] == "fail"
    except media.ToolError as problem:
        print(f"match: {problem}", file=sys.stderr)
        return media.EXIT_ERROR
    return media.EXIT_FAULT if bad else media.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
