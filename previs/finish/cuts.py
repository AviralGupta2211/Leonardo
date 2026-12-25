"""Find where one shot ends and the next begins, in any clip.

    sig = signal("film.mp4")        # one set of numbers per frame
    for cut in find(sig): ...       # every cut
    near(sig, 6.0)                  # a second look where a cut is expected

A hard cut is a frame that differs from the last one far more than its neighbours do from theirs. So
the test is a ratio, not a fixed line: a fast pan changes the picture a lot, but in every frame. Four
things look like a cut and are not, and each has its own test on small copies of the frames: a flash
(the old picture comes back), a move (the old picture is there, shifted), a light change (the old
picture is there, brighter) and a caption (only one box changes). A soft cut is a stretch whose
middle frames are a mix of two different pictures, which is true of a dissolve and not of a move. A
fast tracking shot can still pass for one, so points are then followed through it at a larger size.

No neural network is used. Jump cuts inside one framing are often missed; `near` finds more of them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import media
import motion
import numpy as np

READ = 160  # frames are measured this many pixels along the longer side
SMALL = 48  # and kept this small for the second look
REACH = 3  # frames on each side that count as neighbours
REPEAT = 0.1  # a run of still frames shorter than this is a repeat; a longer one is a held picture
FLASH = 0.125  # seconds: odd frames that go away sooner than this are a flash
FLOOR = 0.4  # a neighbour average below this is noise, so it never makes a ratio large
RATIO, SCORE, BOTH = 3.0, 3.0, 25.0  # least ratio, score and their product for a hard cut
WEAK_BOTH, JUMP = 8.0, 8.0  # the second look: least product, and ratio of a jump inside a framing
STEADY = 0.8  # a dissolve keeps fewer of its points than this share of what the shot usually keeps
HALVES = (0.08, 0.125, 0.25, 0.4, 0.6, 0.85)  # half lengths of the soft cuts looked for, seconds


@dataclass(frozen=True)
class Signal:
    """One value per frame. Index 0 is always 0, since the first frame has nothing before it."""

    times: np.ndarray  # seconds of each frame
    score: np.ndarray  # how far the frame is from the one before, 0 to 100
    ratio: np.ndarray  # score over the average of its neighbours
    still: np.ndarray  # True where the frame repeats the one before
    black: np.ndarray  # True where the frame is black
    fps: float
    small: np.ndarray | None = field(default=None, repr=False)  # tiny RGB copies, [n, h, w, 3]
    path: Path | None = None  # the clip itself, for a closer look at soft cuts


@dataclass(frozen=True)
class Cut:
    """The start of a new shot."""

    at: float  # seconds: the first frame of the new shot, or the middle of a soft cut
    strength: float  # the ratio at the cut
    kind: str  # "hard" or "soft"


# ------------------------------------------------------------------------------------------------
# One pass over the clip
# ------------------------------------------------------------------------------------------------
def signal(path: str | Path) -> Signal:
    """Read a clip once and measure how much each frame differs from the one before."""
    clip = media.probe(path)
    long = max(clip.width, clip.height)
    size = [max(2, round(side * READ / long)) for side in (clip.width, clip.height)]
    tiny = [max(2, round(side * SMALL / long)) for side in (clip.width, clip.height)]
    score, still, black, small = [], [], [], []
    before = None
    # Asking for the clip's own rate changes nothing in most files. In one with uneven frames, as
    # phones write, it repeats or drops frames so that number / fps is again the true second.
    for frame in media.read_frames(path, width=size[0], height=size[1], fps=clip.fps):
        hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
        grey = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
        if before is None:
            score.append(0.0)
            still.append(False)
        else:
            step = cv2.absdiff(hsv, before[0])
            step[..., 0] = np.minimum(step[..., 0], 180 - step[..., 0])
            score.append(float(step.mean()) / 2.55)
            change = cv2.absdiff(grey, before[1])
            still.append(bool(change.mean() < 0.5 and np.percentile(change, 99) < 2))
        black.append(bool(grey.mean() < 10 and np.percentile(grey, 98) < 26))
        small.append(cv2.resize(frame, tiny, interpolation=cv2.INTER_AREA))
        before = hsv, grey
    if not score:
        raise media.ToolError(f"{path} has no frames that can be read")
    score, still = np.array(score), np.array(still)
    return Signal(np.arange(len(score)) / clip.fps, score, _ratio(score, still, clip.fps), still,
                  np.array(black), clip.fps, np.array(small), Path(path))


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """The stretches where flags is True, as (first, one past the last)."""
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False]))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def _ratio(score: np.ndarray, still: np.ndarray, fps: float) -> np.ndarray:
    """Score over the mean of the neighbours, leaving out frames that only repeat the last one."""
    real = np.ones(len(score), bool)
    for first, end in _runs(still):
        if end - first < REPEAT * fps:  # 24 frames a second of film in a file of 30 or 60
            real[first:end] = False
    real[0] = False
    ratio, places = np.zeros(len(score)), np.flatnonzero(real)
    for k, i in enumerate(places):
        around = np.r_[places[max(0, k - REACH):k], places[k + 1:k + 1 + REACH]]
        ratio[i] = score[i] / max(FLOOR, score[around].mean() if len(around) else 0.0)
    return ratio


# ------------------------------------------------------------------------------------------------
# What only looks like a cut
# ------------------------------------------------------------------------------------------------
def _gap(a: np.ndarray, b: np.ndarray) -> float:
    """How far apart two small pictures are: RMS in 8-bit steps."""
    return float(np.sqrt(np.mean((a.astype(np.float32) - b) ** 2)))


def _flash(fps: float) -> int:
    """The most frames a flash can last."""
    return max(2, round(FLASH * fps))


def _grey(small: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32)


def _match(a: np.ndarray, b: np.ndarray, shift: bool) -> tuple[float, float]:
    """How well b is a, relit and perhaps shifted: correlation, and the share of the change left."""
    a, b = _grey(a), _grey(b)
    gap = _gap(a, b)
    if shift:
        y, x = b.shape[0] // 5, b.shape[1] // 5
        b = b[y:-y, x:-x]
    if a.std() < 2 or b.std() < 2:
        return 0.0, 1.0
    match = float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED).max())
    return match, float(b.std() * np.sqrt(max(0.0, 1 - match**2)) / (gap + 1e-6))


def _comes_back(small: np.ndarray, i: int, reach: int) -> bool:
    """A flash: within `reach` frames the picture is again what it was."""
    after = range(i + 1, min(len(small), i + 1 + reach))
    if not after:
        return False
    back = min(_gap(small[j], small[k]) for j in range(max(0, i - reach), i) for k in after)
    return back < 0.5 * _gap(small[i - 1], small[i])


def _one_box(a: np.ndarray, b: np.ndarray) -> bool:
    """A caption or one moving thing: nearly all the change lies in a third of the picture."""
    change = ((a.astype(np.float32) - b) ** 2).sum(2)
    rows, columns = np.cumsum(change.sum(1)), np.cumsum(change.sum(0))
    share = 1.0
    for line in (rows, columns):
        first, last = np.searchsorted(line, [0.03 * line[-1], 0.97 * line[-1]])
        share *= (last - first + 1) / len(line)
    return share < 0.33


def _hard(sig: Signal, i: int, *, second_look: bool = False) -> bool:
    """Whether frame i starts a new shot."""
    ratio, score = sig.ratio[i], sig.score[i]
    if second_look:
        passed = ratio >= RATIO and score >= 1 and ratio * score >= WEAK_BOTH
    else:
        passed = ratio >= RATIO and score >= SCORE and ratio * score >= BOTH
    if not passed or sig.small is None:
        return bool(passed)
    a, b = sig.small[i - 1], sig.small[i]
    if _comes_back(sig.small, i, _flash(sig.fps)):
        return False
    relit, left = _match(a, b, shift=False)
    if relit > 0.95 and left < 0.4:
        return False
    if (relit > 0.99 or _one_box(a, b)) and not (second_look and ratio >= JUMP):
        return False
    moved, left = _match(a, b, shift=True)
    return not (moved > 0.92 and left < 0.5 and ratio < 5)  # over 5 no camera starts so suddenly


# ------------------------------------------------------------------------------------------------
# Soft cuts
# ------------------------------------------------------------------------------------------------
def _blank(sig: Signal) -> np.ndarray:
    """Frames without a picture: black, or nearly flat between two that are not."""
    if sig.small is None:
        return sig.black.copy()
    contrast = np.array([_grey(one).std() for one in sig.small])
    reach = max(1, round(0.75 * sig.fps))
    before = [contrast[max(0, i - reach):i + 1].max() for i in range(len(contrast))]
    after = [contrast[i:i + 1 + reach].max() for i in range(len(contrast))]
    return sig.black | (contrast < 0.2 * np.minimum(before, after))


def _dips(sig: Signal, blank: np.ndarray) -> list[tuple[int, str]]:
    """Black or flat stretches between two pictures, each one cut: (frame, kind)."""
    found = []
    for first, end in _runs(blank):
        if first == 0 or end == len(blank):
            continue  # a fade at either end of the clip is not a cut
        if sig.small is not None and any(
                _match(sig.small[max(0, first - k)], sig.small[min(len(blank), end + k) - 1],
                       shift=True)[0] > 0.92 for k in (1, 2, 4, 8)):
            continue  # the same picture on both sides: the lights went out and on
        sharp = sig.score[end] >= SCORE and sig.score[end] * sig.ratio[end] >= BOTH
        found.append((end, "hard") if sharp else ((first + end) // 2, "soft"))
    return found


def _without_flashes(sig: Signal) -> np.ndarray:
    """The small frames, with the odd frames of a flash replaced by the one before it."""
    small = sig.small.copy()
    for i in np.flatnonzero(sig.score >= SCORE):
        step = _gap(small[i - 1], small[i])
        for k in range(i + 1, min(len(small), i + 1 + _flash(sig.fps))):
            if step > 1 and _gap(small[i - 1], small[k]) < 0.5 * step:
                small[i:k] = small[i - 1]
                break
    return small


def _mixes(sig: Signal, broken: np.ndarray) -> list[tuple[float, int, int, int]]:
    """Dissolves, best first: (quality, middle frame, half length, frames the change takes).

    `broken` marks frames no dissolve can run across: blank ones and hard cuts.
    """
    small = _without_flashes(sig)
    flat = small.reshape(len(small), -1).astype(np.float32)
    count = np.cumsum(broken)
    found = []
    for half in sorted({max(2, round(part * sig.fps)) for part in HALVES}):
        mid = np.arange(half, len(flat) - half)
        if not len(mid):
            continue
        a, b = flat[mid - half], flat[mid + half]
        d = b - a
        size = (d * d).sum(1) + 1e-6
        gap = np.sqrt(size / flat.shape[1])
        ok = (gap > 20) & (count[mid + half] == count[mid - half]) & ~broken[mid - half]
        worst = np.zeros(len(mid))
        for off, low, high in ((-(half // 2), -0.05, 0.5), (0, 0.2, 0.8), (half // 2, 0.5, 1.05)):
            m = flat[mid + off] - a
            along = (m * d).sum(1) / size
            left = np.sqrt(np.maximum(0, (m * m).sum(1) / size - along**2))
            worst = np.maximum(worst, left)
            ok &= (along > low) & (along < high)
        for k in np.flatnonzero(ok & (worst < 0.38) & (gap * (1 - worst) > 18)):
            i = int(mid[k])
            first, last = _grey(small[i - half]), _grey(small[i + half])
            spread = np.sqrt((first.var() + last.var()) / 2)
            alike = float(((first - first.mean()) * (last - last.mean())).mean() / (
                first.std() * last.std() + 1e-6))
            if alike > 0.75 or _grey(small[i]).std() > 0.95 * spread:
                continue
            along = (flat[i - half:i + half + 1] - a[k]) @ d[k] / size[k]
            takes = int(((along > 0.08) & (along < 0.92)).sum())
            at = i - half + int(np.argmax(along >= 0.5))
            found.append((float(gap[k] * (1 - worst[k])), at, half, takes, float(worst[k]), i))
    found.sort(reverse=True)
    kept: list[tuple[float, int, int, int]] = []
    for quality, at, half, takes, worst_left, i in found:
        a, middle, b = small[i - half], small[i], small[i + half]
        if any(abs(at - other[1]) < half + other[2] for other in kept) or _one_box(a, b):
            continue
        if worst_left > 0.1 and _match(a, b, shift=True)[0] > 0.92:
            continue
        # The middle of a move is like both ends, once shifted. A mix of two pictures cannot be.
        if worst_left > 0.2 and min(_match(a, middle, shift=True)[0],
                                    _match(middle, b, shift=True)[0]) > 0.88:
            continue
        kept.append((quality, at, half, takes))
    return kept


def goes_on(sig: Signal, at: float, takes: float) -> bool:
    """Whether what looks like a dissolve of `takes` seconds around `at` is one fast shot.

    Points are followed over an eighth of a second, again and again. A fast shot loses them at a
    steady rate, as they leave the frame. A dissolve loses them in its middle and not around it.
    """
    if sig.path is None:
        return False
    within = max(0.25, takes / 2)
    hop, reach = max(1, round(sig.fps / 8)), round((within + 0.4) * sig.fps)
    first = max(0, round(at * sig.fps) - reach)
    frames = [motion.even(frame) for frame in media.read_frames(
        sig.path, width=640, grey=True, fps=sig.fps, start=max(0.0, (first - 0.25) / sig.fps),
        seconds=(2 * reach + 1) / sig.fps)]
    starts = np.arange(0, len(frames) - hop, hop)
    away = (first + starts + hop / 2) / sig.fps - at
    before, middle, after = away < -within, np.abs(away) <= within, away > within
    if not (before.any() and middle.any() and after.any()):
        return False
    frames = np.stack(frames)
    kept = np.array([motion.follow(frames, int(a), int(a) + hop).survived for a in starts])
    usual = min(np.median(kept[before]), np.median(kept[after]))
    pairs = np.convolve(kept[middle], [0.5, 0.5], "valid")  # one bad step alone proves nothing
    return bool(usual > 0.1 and len(pairs) and pairs.min() >= STEADY * usual)


# ------------------------------------------------------------------------------------------------
# The answer
# ------------------------------------------------------------------------------------------------
def _candidates(sig: Signal) -> list[tuple[float, Cut]]:
    """Every cut that passes, with a rank that decides between two close ones."""
    def cut(i: int, kind: str) -> Cut:
        return Cut(float(sig.times[i]), float(sig.ratio[i]), kind)

    blank = _blank(sig)
    ranked = [(3e6, cut(i, kind)) for i, kind in _dips(sig, blank)]
    broken = blank.copy()
    for i in range(1, len(sig.score)):
        if not (blank[i] or blank[i - 1]) and _hard(sig, i):
            ranked.append((1e6 + sig.ratio[i] * sig.score[i], cut(i, "hard")))
            broken[i] = True
    if sig.small is not None:
        for quality, i, _, takes in _mixes(sig, broken):
            if takes <= 3 or not goes_on(sig, float(sig.times[i]), takes / sig.fps):
                ranked.append((quality, cut(i, "soft" if takes > 3 else "hard")))
    return sorted(ranked, key=lambda one: -one[0])


def find(path_or_signal: str | Path | Signal, *, min_shot: float = 0.25) -> list[Cut]:
    """Every cut, in order. Of two cuts closer than `min_shot` seconds only the stronger stays."""
    sig = path_or_signal if isinstance(path_or_signal, Signal) else signal(path_or_signal)
    kept: list[Cut] = []
    end = len(sig.times) / sig.fps
    for _, cut in _candidates(sig):
        if min_shot <= cut.at <= end - min_shot and all(
                abs(cut.at - other.at) >= min_shot for other in kept):
            kept.append(cut)
    return sorted(kept, key=lambda cut: cut.at)


def near(signal: Signal, at: float, within: float = 0.5) -> Cut | None:
    """The likeliest cut within `within` seconds of `at`, or None.

    For a time where a cut is expected. If the usual test finds nothing it looks again with lower
    limits, and also takes a sudden jump of one figure in front of a still background.
    """
    first, last = np.searchsorted(signal.times, [at - within - 1.5, at + within + 1.5])
    part = Signal(*(row[first:last] for row in (signal.times, signal.score, signal.ratio,
                                                signal.still, signal.black)), signal.fps,
                  None if signal.small is None else signal.small[first:last], signal.path)
    here = [cut for _, cut in _candidates(part) if abs(cut.at - at) <= within + 1e-9]
    if here:
        return here[0]
    weak = [i for i in range(1, len(part.times)) if abs(part.times[i] - at) <= within + 1e-9
            and _hard(part, i, second_look=True)]
    if not weak:
        return None
    best = max(weak, key=lambda i: part.ratio[i])
    return Cut(float(part.times[best]), float(part.ratio[best]), "hard")
