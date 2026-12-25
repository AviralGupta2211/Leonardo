"""The sound of a joined film: each take's own sound, a bed underneath, and one loudness.

Every take brings its own room tone, so a plain cut is heard as a step. Two things hide the step: a
short crossfade, where both takes have sound to spare around the cut, and a bed of wind or room that
runs on underneath. Loudness is set once for the whole film, never shot by shot.

Sound is a NumPy array of shape [samples, 2], float32, 48 kHz, full scale at 1.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import cv2
import media
import numpy as np

RATE = 48000
CROSS = 0.25  # seconds: the longest crossfade between two takes
CLICK = 0.010  # seconds: the fade used where a take has no sound to spare
QUIET = 0.2  # seconds: levels either side of a cut are read over this long


@dataclass
class Piece:
    """One shot's sound with whatever its take has on either side of it."""

    sound: np.ndarray
    head: int  # samples before the shot begins
    body: int  # samples of the shot itself

    @property
    def tail(self) -> int:
        return len(self.sound) - self.head - self.body


def load(path: str | Path) -> np.ndarray:
    """A file's whole soundtrack. Silence as long as the picture when it has none."""
    clip = media.probe(path)
    if not clip.has_audio:
        return np.zeros((round(clip.seconds * RATE), 2), np.float32)
    raw = media.run([*media.FFMPEG[:-1], "-i", str(path), "-vn", "-af",
                     "aresample=async=1:first_pts=0", "-ac", "2", "-ar", str(RATE),
                     "-f", "f32le", "-"]).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def load_bed(path: str | Path, samples: int) -> np.ndarray:
    """A sound file made exactly `samples` long: cut, or repeated with a crossfade at each join."""
    raw = media.run([*media.FFMPEG[:-1], "-i", str(path), "-vn", "-ac", "2", "-ar", str(RATE),
                     "-f", "f32le", "-"]).stdout
    sound = np.frombuffer(raw, np.float32).reshape(-1, 2)
    if len(sound) >= samples:
        return sound[:samples].copy()
    over = min(RATE, len(sound) // 4)
    if over < 1:
        raise media.ToolError(f"{path} has no sound in it")
    out, at = np.zeros((samples, 2), np.float32), 0
    up = np.sin(np.linspace(0, np.pi / 2, over, dtype=np.float32))[:, None]
    while at < samples:
        part = sound.copy()
        if at:
            part[:over] *= up
        part[-over:] *= up[::-1]
        part = part[:samples - at]
        out[at:at + len(part)] += part
        at += len(sound) - over
    return out


def piece(sound: np.ndarray, start: int, body: int) -> Piece:
    """The shot that begins at sample `start` of a take. Missing sound is filled with silence."""
    spare = round(CROSS / 2 * RATE)
    head = min(start, spare)
    part = sound[start - head:start + body + spare]
    short = head + body - len(part)
    return Piece(np.pad(part, ((0, max(0, short)), (0, 0))), head, body)


def lay(pieces: list[Piece]) -> np.ndarray:
    """The shots one after another. Cuts keep their place: a crossfade is centred on its cut."""
    out = np.zeros((sum(p.body for p in pieces), 2), np.float32)
    ends = np.cumsum([p.body for p in pieces])
    half = [min(a.tail, b.head) for a, b in pairwise(pieces)]
    for k, p in enumerate(pieces):
        start = int(ends[k]) - p.body
        before, after = half[k - 1] if k else 0, half[k] if k < len(half) else 0
        part = p.sound[p.head - before:p.head + p.body + after].copy()
        click = round(CLICK * RATE)
        rise, fall = (max(click, 2 * n) for n in (before, after))
        part[:rise] *= np.sin(np.linspace(0, np.pi / 2, rise, dtype=np.float32))[:, None]
        part[-fall:] *= np.cos(np.linspace(0, np.pi / 2, fall, dtype=np.float32))[:, None]
        out[start - before:start - before + len(part)] += part
    return out


def fade(sound: np.ndarray, rise: float, fall: float) -> np.ndarray:
    """Fade the beginning and the end, in seconds."""
    out = sound.copy()
    for n, part in ((round(rise * RATE), slice(None)), (round(fall * RATE), slice(None, None, -1))):
        n = min(n, len(out))
        if n:
            out[part][:n] *= np.sin(np.linspace(0, np.pi / 2, n, dtype=np.float32))[:, None] ** 2
    return out


def wind(samples: int, seed: int = 1) -> np.ndarray:
    """Night wind in trees, made from noise: it never repeats and it belongs to us.

    A low push, a moan whose pitch drifts, and a hiss of leaves that rises with each gust.
    """
    size, hop = 4096, 1024
    count = samples // hop + 5
    rng = np.random.default_rng(seed)
    time = np.arange(count) * hop / RATE
    slow = sum(np.sin(2 * np.pi * (f * time + rng.random())) / k
               for k, f in enumerate((0.07, 0.13, 0.23, 0.41), 1))
    gust = (slow - slow.min()) / np.ptp(slow)
    pitch = 330 * 2 ** (0.9 * gust + 0.15 * np.sin(2 * np.pi * 0.31 * time))
    f = np.fft.rfftfreq(size, 1 / RATE)[None] + 1.0
    octaves = np.log2(f / pitch[:, None])
    shape = (0.9 * (0.4 + gust[:, None]) / (1 + (f / 110) ** 2)
             + 0.5 * (0.25 + gust[:, None]) * np.exp(-(octaves / 0.8) ** 2)
             + 0.05 * gust[:, None] ** 2 * np.exp(-((np.log2(f / 3400)) / 1.0) ** 2))
    shape *= f / (f + 45)  # nothing below hearing
    window = np.hanning(size + 1)[:-1]
    many = (3, count, f.shape[1])
    noise = rng.standard_normal(many) + 1j * rng.standard_normal(many)
    both = np.zeros((count * hop + size, 2))
    for side in (0, 1):  # half of it is common to both ears, so it has a place without being mono
        spectrum = (noise[2] + noise[side]) * shape
        for k, block in enumerate(np.fft.irfft(spectrum, size, axis=1)):
            both[k * hop:k * hop + size, side] += block * window
    out = both[size:size + samples]
    return (out / np.sqrt((out ** 2).mean()) * 0.1).astype(np.float32)


def rms_db(sound: np.ndarray) -> float:
    return float(10 * np.log10((sound.astype(np.float64) ** 2).mean() + 1e-12)) if len(sound) else -120


def steps(sound: np.ndarray, cuts: list[int]) -> list[float]:
    """How much the level changes across each cut, in dB, read just before and just after it."""
    n = round(QUIET * RATE)
    return [round(rms_db(sound[at:at + n]) - rms_db(sound[max(0, at - n):at]), 1) for at in cuts]


def loudness(sound: np.ndarray) -> tuple[float, float]:
    """Loudness in LUFS and true peak in dBTP, measured by ffmpeg."""
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(RATE),
                           "-ac", "2", "-i", "-", "-af", "ebur128=peak=true", "-f", "null", "-"],
                          input=sound.astype("<f4").tobytes(), capture_output=True, check=False)
    text = done.stderr.decode("utf-8", "replace").rpartition("Summary:")[2]
    lufs = re.search(r"I:\s+(-?[\d.]+|-inf|nan) LUFS", text)
    peak = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", text)
    if done.returncode or not (lufs and peak):
        raise media.ToolError("ffmpeg could not measure the loudness")
    return float(lufs[1]), float(peak[1])


def _four_times(sound: np.ndarray) -> np.ndarray:
    """The highest level near each sample, also between samples."""
    peak = np.zeros(len(sound))
    for channel in sound.T:
        wide = np.fft.rfft(channel)
        fine = np.fft.irfft(wide, 4 * len(channel))[:4 * len(channel)] * 4
        peak = np.maximum(peak, np.abs(fine).reshape(-1, 4).max(1))
    return peak


def limit(sound: np.ndarray, peak_db: float) -> np.ndarray:
    """Hold the peaks under `peak_db`, turning down smoothly from 10 ms before each one."""
    top = 10 ** (peak_db / 20)
    gain = np.minimum(1, top / np.maximum(_four_times(sound), 1e-9)).astype(np.float32)
    width = 2 * round(0.010 * RATE) + 1
    held = cv2.erode(gain[None], np.ones((1, width), np.uint8)).ravel()
    window = np.hanning(width + 2)[1:-1]
    padded = np.pad(held, width // 2, mode="edge")
    smooth = np.convolve(padded, window / window.sum(), "valid") if len(held) < 4 * width else \
        _slide(padded, window / window.sum())
    return (sound * smooth[:, None]).astype(np.float32)


def _slide(signal: np.ndarray, window: np.ndarray) -> np.ndarray:
    size = 1 << int(np.ceil(np.log2(len(signal) + len(window))))
    full = np.fft.irfft(np.fft.rfft(signal, size) * np.fft.rfft(window, size), size)
    return full[len(window) - 1:len(signal)]


def level(sound: np.ndarray, lufs: float, peak_db: float) -> tuple[np.ndarray, float, float]:
    """Bring the film to a loudness without letting a peak through: (sound, LUFS, dBTP)."""
    now, _ = loudness(sound)
    if not np.isfinite(now) or now < -69:
        return sound, now, -120.0
    gain, out = lufs - now, sound
    for _ in range(4):
        out = limit(sound * 10 ** (gain / 20), peak_db - 0.2)
        now, peak = loudness(out)
        if abs(now - lufs) < 0.2:
            break
        gain += lufs - now
    return out, now, peak
