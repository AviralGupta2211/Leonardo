"""The critic. It gets one coded film and nothing else: no scene, plan, name or answer.

python -m experiments.glass_continuity.critic FILM.mp4 [MORE.mp4 ...] > verdicts.json

What it looks for, in pictures and sound only:
  odd frame   a frame that both of its neighbours contradict while they agree with each other
  step        a place that changes from one frame to the next and is quiet before and after
  drift       print that moves against the rest of the picture and stops again
  attack      the hardest start in the sound against the hardest start in the picture
"""

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

W, H, BLOCK = 480, 270, 6
RATE = 48_000
# Frozen on the first setup. See evidence/glass-continuity.
LIMITS = json.loads((Path(__file__).with_name("limits.json")).read_text())


def read(film):
    """Decoded pictures at 480 x 270, their times, and the decoded sound."""
    video = ["ffmpeg", "-v", "error", "-i", str(film), "-map", "0:v:0", "-vf",
             f"scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(video, check=True, capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
    audio = ["ffmpeg", "-v", "error", "-i", str(film), "-map", "0:a:0", "-f", "f32le",
             "-ar", str(RATE), "-ac", "2", "-"]
    raw = subprocess.run(audio, check=True, capture_output=True).stdout
    sound = np.frombuffer(raw, np.float32).reshape(-1, 2)
    probe = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=r_frame_rate", "-of", "csv=p=0", str(film)]
    a, b = subprocess.run(probe, check=True, capture_output=True, text=True).stdout.split("/")
    return frames, sound, float(a) / float(b)


def warp(x, flow):
    grid = np.stack(np.meshgrid(np.arange(W), np.arange(H)), -1).astype(np.float32)
    return cv2.remap(x, grid + flow, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def blocks(x):
    h, w = H // BLOCK, W // BLOCK
    return x[: h * BLOCK, : w * BLOCK].reshape(h, BLOCK, w, BLOCK).mean((1, 3))


class Motion:
    """Each frame against its neighbours, after their motion is taken out."""

    def __init__(self, frames):
        n = len(frames)
        self.soft = [cv2.GaussianBlur(f, (0, 0), 1.0).astype(np.float32) for f in frames]
        # A little blur keeps film grain out of the letters and the flow.
        self.gray = [cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (0, 0), 0.6)
                     for f in frames]
        finder = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        shape = (n, H // BLOCK, W // BLOCK)
        self.step, self.odd = np.zeros(shape, np.float32), np.zeros(shape, np.float32)
        self.sign, self.flow = np.zeros(shape, np.float32), np.zeros((*shape, 2), np.float32)
        ahead, back = [None] * n, [None] * n
        calm = np.zeros((H, W, 2), np.float32)
        for t in range(1, n):
            back[t] = finder.calc(self.gray[t], self.gray[t - 1], None)
            ahead[t - 1] = finder.calc(self.gray[t - 1], self.gray[t], None)
            self.flow[t] = np.stack([blocks(-back[t][..., i]) for i in (0, 1)], -1)
        for t in range(1, n):
            # One flow can go wrong. A place has changed only if no likely motion explains it.
            ways = [back[t], calm] + [back[i] for i in (t - 1, t + 1) if 0 < i < n]
            was = [self._level(warp(self.soft[t - 1], w), self.soft[t]) for w in ways]
            gaps = np.stack([blocks(self._least(self.soft[t] - w, self.soft[t], w)) for w in was])
            self.step[t] = self._above_grain(gaps.min(0))
            self.sign[t] = np.take_along_axis(
                np.stack([blocks((self.soft[t] - w).mean(2)) for w in was]), gaps.argmin(0)[None],
                0)[0]
        for t in range(1, n - 1):
            was = self._level(warp(self.soft[t - 1], back[t]), self.soft[t])
            will = self._level(warp(self.soft[t + 1], ahead[t]), self.soft[t])
            split = np.abs(was - will).mean(2)
            near = [np.minimum(self._least(self.soft[t] - x, self.soft[t], x),
                               self._least(self.soft[t] - y, self.soft[t], y))
                    for x, y in ((was, self.soft[t - 1]), (will, self.soft[t + 1]))]
            self.odd[t] = self._above_grain(
                blocks(np.maximum(np.minimum(*near) - 0.7 * split, 0)))

    @staticmethod
    def _above_grain(x):
        """Grain moves every block of a picture about as much. A fault never fills half of it."""
        return np.maximum(x - 2.2 * np.median(x), 0)

    @staticmethod
    def _level(x, like):
        """Take out one gain for the whole picture, so that exposure is not a fault."""
        a, b = np.median(like[::4, ::4], (0, 1)).sum(), np.median(x[::4, ::4], (0, 1)).sum()
        return x * np.clip((a + 6) / (b + 6), 0.7, 1.4)

    @staticmethod
    def _least(diff, now, was):
        """The difference that is left when either picture may shift by a pixel."""
        full = np.abs(diff).mean(2)
        g = was.mean(2)
        low, high = cv2.erode(g, np.ones((3, 3))), cv2.dilate(g, np.ones((3, 3)))
        x = now.mean(2)
        return np.minimum(full, np.maximum(np.maximum(x - high, low - x), 0) * 1.5 + 0.15 * full)

    def followed(self):
        if not hasattr(self, "_followed"):
            self._followed = follow(self)
        return self._followed

    def steps(self):
        """Changes that happen between two frames in a place that is quiet around them."""
        n = len(self.step)
        out = np.zeros_like(self.step)
        for t in range(2, n - 2):
            near = np.maximum(np.maximum(self.step[t - 1], self.step[t + 1]),
                              0.8 * np.maximum(self.step[t - 2], self.step[t + 2]))
            left = np.maximum(self.step[t] - 1.3 * cv2.dilate(near, np.ones((3, 3))), 0)
            # Thin lines are edges that moved. Keep what is at least two blocks wide.
            out[t] = cv2.morphologyEx(left, cv2.MORPH_OPEN, np.ones((2, 2)))
        return out

    def singles(self):
        """Odd frames. Real motion that is hard to follow is odd for several frames in a row."""
        out = np.zeros_like(self.odd)
        for t in range(2, len(self.odd) - 2):
            near = np.maximum(self.odd[t - 2], self.odd[t + 2])
            near = np.maximum(near, 0.5 * np.minimum(self.odd[t - 1], self.odd[t + 1]))
            left = np.maximum(self.odd[t] - 1.5 * cv2.dilate(near, np.ones((3, 3))), 0)
            out[t] = cv2.morphologyEx(left, cv2.MORPH_OPEN, np.ones((2, 2)))
        return out


def spots(field, low):
    """Connected places above a level: strength, box in blocks and mask, strongest first."""
    count, marks, stats, _ = cv2.connectedComponentsWithStats((field > low).astype(np.uint8), None,
                                                              connectivity=8)
    out = []
    for i in range(1, count):
        mask = marks == i
        out.append((float(field[mask].sum()), [int(v) for v in stats[i][:4]], mask))
    return sorted(out, key=lambda s: -s[0])


def onsets(sound, fps):
    """Hard starts in the sound: (frame, strength). The spectrum is watched every 2 ms."""
    x = sound.mean(1)
    hop, size = 96, 480
    n = (len(x) - size) // hop
    if n < 10:
        return []
    cut = np.lib.stride_tricks.sliding_window_view(x, size)[::hop][:n] * np.hanning(size)
    power = np.abs(np.fft.rfft(cut, axis=1)) ** 2
    edges = np.unique(np.geomspace(2, size // 2, 17).astype(int))
    bands = np.stack([power[:, a:b].sum(1) for a, b in zip(edges, edges[1:])], 1)
    level = 10 * np.log10(bands + 1e-9 + bands.mean() * 1e-3)
    lag = 5
    rise = np.zeros(n)
    rise[lag:] = np.maximum(level[lag:] - level[:-lag], 0).mean(1)
    out = []
    for i in range(lag, n - lag):
        near = rise[max(0, i - 40) : i + 41]
        if rise[i] == near.max() and rise[i] > 2.5:
            # The window looks ahead, so the start lies where half of it holds the new sound.
            out.append(((i * hop + size * 0.62 - hop * lag * 0.35) / RATE * fps + 1,
                        float(rise[i])))
    return out


PW, PH = 76, 34


def letters(g):
    """How many letter-like marks, dark or light, lie in a box around each pixel."""
    out = np.zeros((H, W), np.float32)
    for kind in (cv2.MORPH_BLACKHAT, cv2.MORPH_TOPHAT):
        marks = cv2.morphologyEx(g, kind, np.ones((13, 13)))
        count, _, box, middle = cv2.connectedComponentsWithStats((marks > 22).astype(np.uint8))
        dots = np.zeros((H, W), np.float32)
        for (_, _, w, h, area), (x, y) in zip(box[1:count], middle[1:count]):
            if 4 <= h <= 20 and 2 <= w <= 20 and h < 4.5 * w and 0.2 < area / (w * h) < 0.9:
                dots[int(y), int(x)] = 1
        out = np.maximum(out, cv2.boxFilter(dots, -1, (PW, PH), normalize=False))
    return out


def find_print(gray):
    """The print is the group of letters that keeps its look, while reflections change theirs.

    Returns a frame, a box in it and how well the pattern is found again in other frames.
    """
    n = len(gray)
    looks = np.unique(np.linspace(1, n - 2, 9).astype(int))
    asked = []
    for t in looks[[1, 4, 7]]:
        dense = cv2.GaussianBlur(letters(gray[t]), (0, 0), 3)
        for _ in range(3):
            _, count, _, (x, y) = cv2.minMaxLoc(dense)
            x, y = int(np.clip(x - PW // 2, 0, W - PW)), int(np.clip(y - PH // 2, 0, H - PH))
            asked.append((count, int(t), x, y))
            dense[max(0, y - PH // 3) : y + PH, max(0, x - PW // 3) : x + PW] = 0
    best = (0, 0, 0, 0)
    for count, t, x, y in asked:
        patch = gray[t][y : y + PH, x : x + PW]
        found = []
        for u in looks:
            if u == t:
                continue
            likes = []
            for k in (0.7, 0.8, 0.9, 1.0, 1.12, 1.25, 1.4):
                small = cv2.resize(patch, None, fx=k, fy=k)
                likes.append(cv2.matchTemplate(gray[u], small, cv2.TM_CCOEFF_NORMED).max())
            found.append(max(likes))
        mark = float(np.median(found)) ** 2 * count
        best = max(best, (mark, t, x, y))
    mark, t, x, y = best
    # Any window that holds all letters counts the same. Move it so that they sit in the middle.
    dots = letters(gray[t])
    for _ in range(3):
        near = dots[y : y + PH, x : x + PW]
        near = near * (near >= 0.8 * near.max())
        if near.sum() <= 0:
            break
        ys, xs = np.mgrid[y : y + PH, x : x + PW]
        cx, cy = (near * xs).sum() / near.sum(), (near * ys).sum() / near.sum()
        x = int(np.clip(round(cx - PW / 2), 0, W - PW))
        y = int(np.clip(round(cy - PH / 2), 0, H - PH))
    return t, [x, y, PW, PH], mark


def follow(motion):
    """The way of the print and of what surrounds it, frame by frame, in pixels."""
    gray, n = motion.gray, len(motion.gray)
    start, (x, y, w, h), _ = find_print(gray)
    ways, boxes = np.full((n, 2, 2), np.nan), np.zeros((n, 4), int)
    lk = {"winSize": (11, 11), "maxLevel": 2}

    def pace(a, b, mask):
        points = cv2.goodFeaturesToTrack(a, 60, 0.03, 3, mask=mask, blockSize=3)
        if points is None or len(points) < 6:
            return None
        to, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, points, None, **lk)
        back, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, to, None, **lk)
        good = ((ok & ok2).ravel() > 0) & (
            np.linalg.norm((back - points).reshape(-1, 2), axis=1) < 0.3)
        d = (to - points).reshape(-1, 2)[good]
        return np.median(d, 0) if len(d) >= 5 else None

    for way in (1, -1):
        at, speed = np.array([x, y], float), np.zeros(2)
        t = start
        boxes[t] = [x, y, w, h]
        while 0 < t + way < n if way < 0 else t + way < n:
            px, py = np.clip(at, 0, [W - w, H - h]).astype(int)
            inside, ring = np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)
            inside[py : py + h, px : px + w] = 255
            ring[max(0, py - 80) : py + h + 50, max(0, px - 40) : px + w + 40] = 255
            ring[max(0, py - 10) : py + h + 10, max(0, px - 12) : px + w + 12] = 0
            row = t + way if way > 0 else t
            for k, mask in enumerate((inside, ring)):
                d = pace(gray[t], gray[t + way], mask)
                if d is not None:
                    ways[row, k] = d * way
            # Behind something in front, the print goes on as before.
            if np.isfinite(ways[row, 0]).all() and np.abs(ways[row, 0] - speed).max() < 2.5:
                speed = ways[row, 0]
            else:
                ways[row, 0] = np.nan
            at += speed * way
            t += way
            boxes[t] = [*np.clip(at, 0, [W - w, H - h]).astype(int), w, h]
    return boxes, ways


def smooth_gap(speed, reach=14):
    """Speed against a slow trend around it: a glide is a short bump, a camera move is not."""
    n = len(speed)
    out = np.zeros(n)
    for t in range(2, n - 1):
        a, b = max(1, t - reach), min(n, t + reach + 1)
        near = speed[a:b]
        near = near[np.isfinite(near)]
        if len(near) >= 8 and np.isfinite(speed[t]):
            out[t] = speed[t] - np.median(near)
    return out


def starts(motion):
    """Hard starts in the picture: a place that was still begins to move and goes on."""
    soft = [cv2.GaussianBlur(g, (0, 0), 1.0).astype(np.float32) for g in motion.gray]
    n = len(soft)
    busy = np.zeros((n, H // BLOCK, W // BLOCK), np.float32)
    for t in range(1, n):
        busy[t] = blocks(np.abs(soft[t] - soft[t - 1]))
    gain = np.zeros_like(busy)
    for t in range(6, n - 3):
        before = cv2.dilate(busy[t - 5 : t].max(0), np.ones((3, 3)))
        now = np.minimum(busy[t], np.maximum(busy[t + 1], busy[t + 2]))
        gain[t] = np.maximum(now - 2.5 * before - 3, 0)
    total = gain.sum((1, 2))
    out = []
    for t in range(6, n - 3):
        if total[t] < 60 or total[t] < total[max(0, t - 6) : t + 7].max():
            continue
        # The camera itself starts to move. That is no event on the stage.
        if np.abs(np.median(motion.flow[t : t + 3], (1, 2))).max() > LIMITS["camera"]:
            continue
        # The strongest frame can come late. Go back to the first one that moves the same place.
        place = cv2.dilate((gain[t] > 0).astype(np.uint8), np.ones((5, 5))) > 0
        first = t
        while first > 6 and t - first < 4:
            still = cv2.dilate(busy[first - 6 : first - 1].max(0), np.ones((3, 3)))
            if (busy[first - 1] - 2 * still - 1)[place].max() <= 0:
                break
            first -= 1
        ys, xs = np.nonzero(gain[t])
        box = [int(v) * BLOCK for v in (xs.min(), ys.min(), np.ptp(xs) + 1, np.ptp(ys) + 1)]
        out.append((first + 1, float(total[t]), box))
    return out


def glides(motion):
    """Print that starts to move against its own steady way and stops again."""
    if hasattr(motion, "_glides"):
        return motion._glides
    boxes, ways = motion.followed()
    out = []
    own = np.stack([smooth_gap(ways[:, 0, i]) for i in (0, 1)], 1)
    rest = np.stack([smooth_gap(ways[:, 1, i]) for i in (0, 1)], 1)
    run = np.ones(3) / 3
    pull = np.stack([np.convolve(own[:, i], run, "same") for i in (0, 1)], 1)
    ring = np.stack([np.convolve(rest[:, i], run, "same") for i in (0, 1)], 1)
    size = np.linalg.norm(pull, axis=1)
    t = 1
    while t < len(size):
        if size[t] < LIMITS.get("glide_speed", 0.15):
            t += 1
            continue
        a = t
        while t < len(size) and size[t] >= LIMITS.get("glide_speed", 0.15):
            t += 1
        way = own[a:t].sum(0)
        far = float(np.linalg.norm(way))
        along = float(ring[a:t].sum(0) @ way / max(far, 1e-6) ** 2)
        out.append({"frames": [a + 1, t], "far": far, "with": along,
                    "way": [round(float(v), 2) for v in way],
                    "region": [int(v) for v in boxes[(a + t) // 2]]})
    motion._glides = out
    return out


CAUSES = {
    "reflection": "Light and mirror images come from an older place of the moving part.",
    "contact": "The part gets no shade and no mirror image where it stands on the table.",
    "ghost": "The glass still shows something that is no longer behind it.",
    "pop": "One frame was made with other light or another pose than its neighbours.",
    "slip": "The print moves on the glass while the glass keeps its own way.",
    "attack": "The hardest sound does not start with the hardest start in the picture.",
}


def middle(spot):
    x, y, w, h = spot
    return x + w / 2, y + h / 2


def shaded(motion, t, box):
    """Is the change on a surface smooth, like shade, or does it bring edges of its own?"""
    x, y, w, h = box
    a, b = (motion.soft[i][y : y + h, x : x + w].mean(2) for i in (t - 1, t))
    ratio = np.log((b + 4) / (a + 4))
    return float(np.std(ratio - cv2.GaussianBlur(ratio, (0, 0), 4))) < LIMITS["shade_edges"]


def name_step(motion, t, places, prints):
    """Tell the three lasting faults apart by where they are and what they look like."""
    px, py, pw, ph = prints[t]
    cx, cy = px + pw / 2, py + ph / 2
    total = sum(p[0] for p in places)
    glass = printed = 0.0
    table = []
    for strength, box, _ in places:
        x, y = middle(box)
        on_print = abs(x - cx) < pw * 0.55 and abs(y - cy) < ph * 0.9
        if on_print and shaded(motion, t, box):
            printed += strength
        elif abs(x - cx) < pw * 1.15 and y > cy - 3 * ph:
            glass += strength
        else:
            table.append((strength, box))
    if printed > 0.4 * total:
        return "reflection"
    if glass > 0.5 * total:
        return "ghost"
    strong = [b for s, b in table if s > 0.25 * table[0][0]] if table else []
    apart = max((abs(middle(a)[0] - middle(b)[0]) for a in strong for b in strong), default=0)
    return "reflection" if apart > 30 else "contact"


def look(motion):
    """All faults that the pictures alone can show."""
    n, found = len(motion.gray), []
    prints, ways = motion.followed()

    # One frame against its neighbours, over the whole picture and by the way of the print.
    odd = np.array([o[o > 1.5].sum() for o in motion.odd])
    pops = []
    own = np.stack([smooth_gap(ways[:, 0, i]) for i in (0, 1)], 1)
    for t in range(2, n - 2):
        near = np.r_[odd[max(1, t - 4) : t], odd[t + 1 : t + 5]]
        score = odd[t] / max(LIMITS["odd"], LIMITS["odd_ratio"] * near.max())
        back = min(np.abs(own[t]).max(), np.abs(own[t + 1]).max())
        # Print that was lost and found again tells nothing about one frame.
        if not np.isfinite(ways[t - 1 : t + 3, 0]).all():
            back = 0.0
        if own[t] @ own[t + 1] < 0 and np.abs(own[t] + own[t + 1]).max() < 0.5 * back:
            score = max(score, back / LIMITS["jerk"])
        short = any(g["frames"][0] <= t + 1 <= g["frames"][1] and
                    g["frames"][1] - g["frames"][0] < 3 for g in glides(motion))
        # A jump of the print for one frame counts more than either sign alone.
        if score > 1 or (short and score > 0.6):
            field = cv2.blur(motion.odd[t], (3, 3))
            ys, xs = np.nonzero(field > 0.3 * field.max())
            box = [int(v) * BLOCK for v in (xs.min(), ys.min(), np.ptp(xs) + 1, np.ptp(ys) + 1)]
            pops.append({"family": "pop", "frames": [t + 1, t + 1], "region": box,
                         "score": max(score, 1.0)})
    found += pops
    popped = {f["frames"][0] + d for f in pops for d in (0, 1)}

    # Places that change at once, in pairs where the fault has an end inside the film.
    steps, events = motion.steps(), []
    for t in range(2, n - 2):
        if t + 1 in popped:
            continue
        places = []
        for strength, box, mask in spots(steps[t], LIMITS["step_level"]):
            passing = max(np.abs(motion.flow[t - 1][mask]).max(),
                          np.abs(motion.flow[t + 1][mask]).max())
            if strength > LIMITS["step_part"] and passing < LIMITS["passing"]:
                places.append((strength, [v * BLOCK for v in box], mask))
        if places:
            events.append({"t": t, "sum": sum(p[0] for p in places), "places": places})
    used = set()
    for i, first in sorted(enumerate(events), key=lambda e: -e[1]["sum"]):
        if i in used or first["sum"] < LIMITS["step"]:
            continue
        used.add(i)
        partner = None
        mask = np.any([p[2] for p in first["places"]], 0)
        wide = cv2.dilate(mask.astype(np.uint8), np.ones((5, 5))) > 0
        for j, other in enumerate(events):
            shares = any((p[2] & wide).any() for p in other["places"])
            if j not in used and shares and 2 <= abs(other["t"] - first["t"]) <= 48:
                if partner is None or other["sum"] > events[partner]["sum"]:
                    partner = j
        ends = [first["t"]]
        if partner is not None:
            used.add(partner)
            ends.append(events[partner]["t"])
        a, b = min(ends), max(ends)
        boxes = np.array([p[1] for p in first["places"]])
        low, high = boxes[:, :2].min(0), (boxes[:, :2] + boxes[:, 2:]).max(0)
        found.append({"family": name_step(motion, first["t"], first["places"], prints),
                      "frames": [a + 1, b] if partner is not None else [a, a + 1],
                      "open": partner is None,
                      "region": [int(v) for v in (*low, *(high - low))],
                      "score": first["sum"] / LIMITS["step"]})

    # Print on its own way. A camera move takes the surroundings along.
    runs = [g for g in glides(motion) if g["far"] > LIMITS["glide"]
            and g["with"] < LIMITS["with"]
            and not any(g["frames"][0] - 2 <= f <= g["frames"][1] + 1 for f in popped)]
    while runs:
        g = runs.pop(0)
        a, b = g["frames"]
        for other in runs:
            if np.dot(g["way"], other["way"]) < 0 and other["frames"][0] - a <= 48:
                b = other["frames"][1]
                runs.remove(other)
                break
        found.append({"family": "slip", "frames": [a, b], "region": g["region"],
                      "way_pixels": g["way"], "score": g["far"] / LIMITS["glide"]})
    return sorted(found, key=lambda f: -f["score"])


def listen(motion, sound, fps):
    """The hardest sound needs a hard start in the picture at the same moment."""
    heard = [h for h in onsets(sound, fps) if h[1] > LIMITS["onset"]]
    seen = [s for s in starts(motion) if s[1] > LIMITS["start"]]
    found = []
    for frame, strength in sorted(heard, key=lambda h: -h[1])[:2]:
        gaps = [(frame - s[0], s) for s in seen]
        if not gaps or min(abs(g[0]) for g in gaps) <= LIMITS["late"]:
            continue
        near = [g for g in gaps if abs(g[0]) <= 14
                and all(abs(h[0] - g[1][0]) > LIMITS["late"] for h in heard)]
        if near:
            gap, (start, power, box) = max(near, key=lambda g: g[1][1])
            found.append({"family": "attack", "frames": sorted([int(start), int(round(frame))]),
                          "region": box, "offset_frames": round(gap, 2),
                          "score": abs(gap) / LIMITS["late"]})
    return found[:1]


def advice(fault):
    a, b = fault["frames"]
    x, y, w, h = fault["region"]
    where = f"frames {a} to {b}, box {x}, {y}, {w} x {h}"
    return {
        "reflection": f"Give mirrors and lamps the present place of the moving part, {where}.",
        "contact": f"Let the part cast shade and be mirrored by the table again, {where}.",
        "ghost": f"Take the old copy out of what the glass can see, {where}.",
        "pop": f"Render frame {a} again with the light and pose of its neighbours.",
        "slip": f"Tie the print to the glass again, {where}.",
        "attack": f"Move the hard sound by {-fault.get('offset_frames', 0):+.1f} frames, "
                  "only the stem it belongs to.",
    }[fault["family"]]


def judge(film):
    frames, sound, fps = read(film)
    motion = Motion(frames)
    faults = look(motion) + listen(motion, sound, fps)
    for f in faults:
        f["score"] = round(float(f["score"]), 2)
        # Close to a limit the critic could as well have said nothing.
        f["doubt"] = round(float(min(0.5, 0.5 / f["score"])), 2)
        f["cause"], f["repair"] = CAUSES[f["family"]], advice(f)
    return {"frames": len(frames), "faults": faults}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("films", type=Path, nargs="+")
    print(json.dumps({f.name: judge(f) for f in p.parse_args().films}, indent=1))
