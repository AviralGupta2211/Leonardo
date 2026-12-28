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
        self.gray = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in frames]
        finder = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        shape = (n, H // BLOCK, W // BLOCK)
        self.step, self.odd = np.zeros(shape, np.float32), np.zeros(shape, np.float32)
        self.sign, self.flow = np.zeros(shape, np.float32), np.zeros((*shape, 2), np.float32)
        ahead = [None] * n
        for t in range(1, n):
            back = finder.calc(self.gray[t], self.gray[t - 1], None)
            ahead[t - 1] = finder.calc(self.gray[t - 1], self.gray[t], None)
            was = self._level(warp(self.soft[t - 1], back), self.soft[t])
            diff = self.soft[t] - was
            self.step[t] = blocks(self._least(diff, self.soft[t], was))
            self.sign[t] = blocks(diff.mean(2))
            self.flow[t] = np.stack([blocks(-back[..., i]) for i in (0, 1)], -1)
        for t in range(1, n - 1):
            back = finder.calc(self.gray[t], self.gray[t - 1], None)
            was = self._level(warp(self.soft[t - 1], back), self.soft[t])
            will = self._level(warp(self.soft[t + 1], ahead[t]), self.soft[t])
            a, b = np.abs(self.soft[t] - was).mean(2), np.abs(self.soft[t] - will).mean(2)
            self.odd[t] = blocks(np.maximum(np.minimum(a, b) - np.abs(was - will).mean(2), 0))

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

    def steps(self):
        """Changes that happen between two frames in a place that is quiet around them."""
        n = len(self.step)
        out = np.zeros_like(self.step)
        for t in range(2, n - 2):
            near = np.maximum(np.maximum(self.step[t - 1], self.step[t + 1]),
                              0.8 * np.maximum(self.step[t - 2], self.step[t + 2]))
            out[t] = np.maximum(self.step[t] - 1.3 * cv2.dilate(near, np.ones((3, 3))), 0)
        return out

    def singles(self):
        """Odd frames. Real motion that is hard to follow is odd for several frames in a row."""
        out = np.zeros_like(self.odd)
        for t in range(2, len(self.odd) - 2):
            near = np.maximum(self.odd[t - 2], self.odd[t + 2])
            near = np.maximum(near, 0.5 * np.minimum(self.odd[t - 1], self.odd[t + 1]))
            out[t] = np.maximum(self.odd[t] - 1.5 * cv2.dilate(near, np.ones((3, 3))), 0)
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
