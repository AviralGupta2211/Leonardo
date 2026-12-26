"""The sound of a joined film: each take's own sound, a bed underneath, and one loudness.

Every take brings its own room tone, so a plain cut is heard as a step. Three things hide the step:
a short crossfade on every cut, a shot whose sound is carried on under the next one, and a bed of
wind or room that runs underneath them all. Loudness is set once for the whole film, not by shot.

Sound is a NumPy array of shape [samples, 2], float32, 48 kHz, full scale at 1.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import media
import numpy as np

RATE = 48000
CROSS = 0.25  # seconds: the crossfade between two takes
QUIET = 0.2  # seconds: levels either side of a cut are read over this long


@dataclass
class Piece:
    """One shot's sound with a little more on either side of it."""

    sound: np.ndarray
    head: int  # samples before the shot begins
    body: int  # samples of the shot itself
    carry: int  # samples it runs on under the next shot, fading out
    missing: int = 0  # body samples replaced by silence beyond frame rounding


def load(path: str | Path) -> np.ndarray:
    """A file's whole soundtrack. Silence as long as the picture when it has none."""
    clip = media.probe(path)
    if not clip.has_audio:
        return np.zeros((round(clip.seconds * RATE), 2), np.float32)
    raw = media.run([*media.FFMPEG[:-1], "-i", str(path), "-vn", "-af",
                     "aresample=async=1:first_pts=0", "-ac", "2", "-ar", str(RATE),
                     "-f", "f32le", "-"]).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def read(path: str | Path) -> np.ndarray:
    """A sound file, or the sound of a film, as it is and as long as it is."""
    if not Path(path).is_file():
        raise media.ToolError(f"no such file: {path}")
    raw = media.run([*media.FFMPEG[:-1], "-i", str(path), "-vn", "-ac", "2", "-ar", str(RATE),
                     "-f", "f32le", "-"]).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def load_bed(path: str | Path, samples: int) -> np.ndarray:
    """A sound file made exactly `samples` long: cut, or repeated with a crossfade at each join."""
    sound = read(path)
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


def piece(sound: np.ndarray, start: int, body: int, carry: float = 0.0,
          mirror: bool = True, *, rounding: int = 0) -> Piece:
    """The shot that begins at sample `start` of a take, with the sound just before and after it.

    A take often begins and ends with the shot. Then its own sound is mirrored at the end, which
    for wind, rain and engines nobody can hear. A voice that runs backwards everybody hears. Without
    `mirror` the sound runs on only for as long as the take really does. `rounding` is the
    most the last picture can overrun the recorded sound when converting frame rates.
    """
    head, run = round(CROSS / 2 * RATE), round(carry * RATE)
    selected = sound[start:start + body]
    gap = body - len(selected)
    if not len(selected) or gap > rounding:
        # A fade handle can be all that remains of the recording. Keep every selected
        # sample, silence the gap and leave nothing to carry across it.
        padded = np.pad(selected, ((head, gap + head), (0, 0)))
        return Piece(padded, head, body, 0, missing=gap)
    if not mirror:
        run = min(run, max(0, len(sound) - start - body))
    run = run if run > head else 0
    tail = max(head, run)
    first, last = max(0, start - head), min(len(sound), start + body + tail)
    part = sound[first:last]
    before, after = head - (start - first), start + body + tail - last
    # Rounding video up can leave even a body longer than a half-fade short of samples.
    # For a short shot or insufficient handles, allow padding out to the standard fade
    # before checking the extra carry. Otherwise keep the original one-reflection limit.
    fade_gap = max(0, start + body + head - last)
    required, available = after, len(part)
    if body <= head or max(before, fade_gap) >= available:
        required -= fade_gap
        available += before + fade_gap
    if required >= available:
        raise media.ToolError("a take's sound is too short to be carried on that long")
    if gap:
        # Even a legitimate rounding pad can reflect past the in-point of a short
        # trim. Only its selected samples may supply either fade or a requested carry.
        part, before = selected, head
    # Never reflect a fade handle into the opposite side of a short shot.
    # Preserve real handles and mirror at most the samples needed to fill a gap.
    out = np.zeros((head + body + tail, 2), dtype=part.dtype)
    stop = before + len(part)
    out[before:stop] = part
    if mirror and before:
        left = part[:min(head - before + len(selected), before + 1)]
        out[:before] = np.pad(left, ((before, 0), (0, 0)), mode="reflect")[:before]
    if mirror and after:
        right = part[max(head - before, len(part) - after - 1):]
        out[stop:] = np.pad(right, ((0, after), (0, 0)), mode="reflect")[-after:]
    return Piece(out, head, body, run)


def lay(pieces: list[Piece]) -> np.ndarray:
    """The shots one after another. Cuts keep their place: a crossfade is centred on its cut."""
    out = np.zeros((sum(p.body for p in pieces), 2), np.float32)
    at = 0
    for k, p in enumerate(pieces):
        # Fit the two halves of each fade to the shorter adjacent shot. An authored
        # carry can run beyond that fade. Keep the pieces intact for any later mix.
        head = min(p.head, p.body, pieces[k - 1].body) if k else 0
        tail = len(p.sound) - p.head - p.body if k + 1 < len(pieces) else 0
        if tail and not p.carry:
            tail = min(tail, p.body, pieces[k + 1].body)
        part = p.sound[p.head - head:p.head + p.body + tail].copy()
        if head:
            part[:2 * head] *= np.sin(np.linspace(0, np.pi / 2, 2 * head, dtype=np.float32))[:, None]
        if tail:
            fall = tail if p.carry else 2 * tail
            part[-fall:] *= np.cos(np.linspace(0, np.pi / 2, fall, dtype=np.float32))[:, None]
        start, end = at - head, min(len(out), at + p.body + tail)
        out[start:end] += part[:end - start]
        at += p.body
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
        out = limit(sound * 10 ** (gain / 20), peak_db)
        now, peak = loudness(out)
        if abs(now - lufs) < 0.2:
            break
        gain += lufs - now
    return out, now, peak
