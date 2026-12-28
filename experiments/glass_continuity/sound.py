"""Every sound is made from the same numbers as the picture. NumPy only, no recordings.

python -m experiments.glass_continuity.sound SHOT.json OUT_DIR
"""

import argparse
import json
import wave
from pathlib import Path

import numpy as np

from experiments.glass_continuity import motion

RATE = 48_000


def at(shot, frame):
    """First sample of a frame. Frame 1 starts at sample 0."""
    return int(round((frame - 1) * RATE / shot["fps"]))


def length(shot):
    return at(shot, shot["frames"] + 1)


def band(rng, n, low, high, order=3):
    f = np.fft.rfftfreq(n, 1 / RATE)
    keep = 1 / (1 + (low / np.maximum(f, 1)) ** (2 * order)) / (1 + (f / high) ** (2 * order))
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * keep, n)
    return x / np.sqrt(np.mean(x * x))


def through(x, response):
    size = 2 ** int(np.ceil(np.log2(len(x) + len(response))))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(response, size), size)
    return y[: len(x) + len(response) - 1]


def ring(rng, low, high, count, life, tilt, seconds):
    """A struck part: partials without a scale, of which the high ones die first."""
    t = np.arange(int(seconds * RATE)) / RATE
    out = np.zeros(len(t))
    for hertz in np.exp(rng.uniform(np.log(low), np.log(high), count)):
        fade = life * (low / hertz) ** 0.7 * rng.uniform(0.6, 1.5)
        out += ((low / hertz) ** tilt * rng.exponential(1)
                * np.sin(2 * np.pi * (hertz * t + rng.random())) * np.exp(-t / fade))
    return out / np.abs(out).max()


def tap(rng, part, hard, bounces):
    """The first touch is sample 0. Smaller touches follow while the part settles."""
    push = np.zeros(int(0.12 * RATE))
    when, level = 0.0, 1.0
    for _ in range(bounces):
        first, width = int(when * RATE), max(3, int(hard * RATE))
        push[first : first + width] += np.hanning(width + 2)[1:-1] * level
        when += 0.030 * level**0.5 * rng.uniform(0.7, 1.2)
        level *= 0.42
    out = through(push, part)
    return out / np.abs(out).max()


def room(rng, x, wet, life=0.32):
    """A dark soft studio around a stem, different on both sides."""
    n = int(1.1 * RATE)
    out = x.copy()
    for side in (0, 1):
        tail = band(rng, n, 180, 4200, 1) * np.exp(-np.arange(n) / RATE / life)
        tail[: int(0.011 * RATE)] = 0
        tail /= np.sqrt(np.sum(tail**2))
        out[:, side] += wet * through(x[:, side], tail)[: len(x)]
    return out


def place(track, start, x, pan=0.0, level=1.0):
    """Pan runs from -1, left, to 1, right."""
    end = min(len(track), start + len(x))
    sides = np.array([np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)])
    if start < end:
        track[start:end] += level * x[: end - start, None] * sides


def frame_of(shot, n):
    return 1 + np.arange(n) / RATE * shot["fps"]


def air(rng, shot, n):
    """The room itself: almost nothing, but never digital silence."""
    low = np.stack([band(rng, n, 35, 220, 1) for _ in "ab"], 1) * 0.0045
    return low + np.stack([band(rng, n, 500, 5000, 1) for _ in "ab"], 1) * 0.0007


def glass(rng, shot, n):
    """A wet finger on a rim. It swells as the light travels, stops before the release, returns."""
    f, t = frame_of(shot, n), np.arange(n) / RATE
    end = shot["spray"]["first"] if "spray" in shot else shot["traveller"]["leaves"]
    swell = motion_curve(f, [(1, 0), (34, 1), (70, 0.45), (end - 3, 1.0), (end - 0.5, 0.0),
                             (end + 6, 0.0), (end + 40, 0.8), (shot["frames"] + 1, 0.0)])
    out = np.zeros((n, 2))
    for hertz, level in ((293.7, 0.5), (587.9, 1.0), (883.0, 0.35), (1611.0, 0.16),
                         (2514.0, 0.05)):
        for side in (0, 1):
            drift = np.cumsum(band(rng, n, 0.05, 0.8, 1)) / RATE * 1.6
            beat = 1 + 0.25 * np.sin(2 * np.pi * rng.uniform(0.6, 2.1) * t + rng.random() * 6)
            out[:, side] += level * beat * np.sin(2 * np.pi * (hertz * t + drift + rng.random()))
    return room(rng, out * swell[:, None] ** 1.6 * 0.022, 0.9, 0.5)


def motion_curve(f, keys):
    x, y = zip(*keys)
    out = np.full(len(f), float(y[0]))
    for a, b, p, q in zip(x, x[1:], y, y[1:]):
        on = f >= a
        out[on] = p + (q - p) * motion.ease((f[on] - a) / (b - a))
    return out


def traveller(rng, shot, n):
    """The part lets go, passes the ear and is set down on stone."""
    move, f = shot["traveller"], frame_of(shot, n)
    out = np.zeros((n, 2))
    if "gravity" in move:
        neck = ring(rng, 600, 5200, 22, 0.05, 0.5, 0.6)
        pop = tap(rng, neck, 0.0010, 1)
        gulp = band(rng, int(0.05 * RATE), 300, 1600) * np.exp(-np.arange(int(0.05 * RATE)) / 500)
        pop[: len(gulp)] += 0.35 * gulp
        place(out, at(shot, move["leaves"]), pop / np.abs(pop).max(), 0.0, 0.30)
        ball = ring(rng, 1100, 9500, 30, 0.07, 0.5, 0.7)
        for when, force in motion.touches(move):
            place(out, at(shot, when), tap(rng, ball, 0.0005, 1), 0.3, 0.30 * force**0.8)
        return room(rng, out, 0.30)
    metal = ring(rng, 1400, 11000, 26, 0.10, 0.5, 0.8)
    slide = band(rng, int(0.16 * RATE), 1800, 7000) * np.hanning(int(0.16 * RATE)) ** 1.5
    place(out, at(shot, move["leaves"] + 3), slide, 0.0, 0.020)
    place(out, at(shot, move["leaves"] + 5.5), tap(rng, metal, 0.0004, 2), 0.05, 0.11)
    grid = np.arange(0, shot["frames"] + 1.01, 0.25)
    way = np.array([motion.traveller(shot, g)[0] for g in grid])
    speed = np.linalg.norm(np.gradient(way, grid, axis=0), axis=1)
    near = np.clip(-way[:, 1], 0.05, 1.1) / 1.1
    swing = np.interp(f, grid, speed / speed.max() * near**1.5)
    pan = np.interp(f, grid, np.clip(way[:, 0] * 1.2, -0.8, 0.8))
    gust = (band(rng, n, 180, 900, 1) * 0.055 + band(rng, n, 900, 3800, 1) * 0.022) * swing**1.4
    out += gust[:, None] * np.stack([np.cos((pan + 1) * np.pi / 4),
                                     np.sin((pan + 1) * np.pi / 4)], 1)
    body = ring(rng, 420, 6500, 34, 0.085, 0.55, 0.9)
    stone = ring(rng, 95, 420, 9, 0.05, 0.2, 0.5)
    touch = tap(rng, body, 0.0009, 3)
    touch[: len(stone)] += 0.8 * tap(rng, stone, 0.0025, 1)[: len(touch)][: len(stone)]
    place(out, at(shot, motion.landed(shot)), touch / np.abs(touch).max(), -0.45, 0.30)
    return room(rng, out, 0.30)


def pump(rng, shot, n):
    """The spring takes up its load, the head reaches the stop and later comes back."""
    out, f = np.zeros((n, 2)), frame_of(shot, n)
    if "press" not in shot:
        return out
    keys = shot["press"]["keys"]
    first, valve = keys[0][0], shot["spray"]["first"]
    small = ring(rng, 900, 9000, 24, 0.018, 0.4, 0.25)
    # Friction comes in tiny steps that get closer as the load grows.
    when = first + 1.0
    while when < valve - 0.6:
        load = (when - first) / (valve - first)
        place(out, at(shot, when), tap(rng, small, 0.0003, 1), 0.03, 0.007 + 0.020 * load**2)
        when += rng.uniform(0.5, 1.2) * (1.5 - load)
    draw = motion_curve(f, [(first - 6, 0), (valve - 4, 1.0), (valve - 0.7, 0.0)])
    breath = band(rng, n, 500, 1500, 1) + 0.6 * band(rng, n, 1800, 4200, 1)
    out += (breath * draw**2.2 * 0.028)[:, None]
    click = ring(rng, 700, 8000, 30, 0.030, 0.4, 0.35)
    place(out, at(shot, keys[2][0]), tap(rng, click, 0.0006, 2), 0.04, 0.10)
    place(out, at(shot, keys[4][0] - 2), tap(rng, click, 0.0005, 2), 0.04, 0.12)
    return room(rng, out, 0.22)


def spray(rng, shot, n):
    """Pressure lets go: a hard start, a bright rush, then an outbreath as the mist spreads."""
    out = np.zeros((n, 2))
    if "spray" not in shot:
        return out
    s, start = shot["spray"], at(shot, shot["spray"]["first"])
    t = np.arange(n - start) / RATE
    hold = (s["last"] - s["first"]) / shot["fps"]
    rush = (1 - np.exp(-t / 0.0012)) * (0.55 + 0.75 * np.exp(-t / 0.045))
    rush *= 1 / (1 + np.exp((t - hold) / 0.035))
    flutter = 1 + 0.10 * band(rng, len(t), 20, 90, 1)
    tail = motion_curve(t, [(0, 0), (hold, 1), (hold + 1.5, 0)]) ** 1.4
    for side, gain in ((0, 0.72), (1, 1.0)):
        hiss = band(rng, len(t), 2600, 13500, 1) + 0.45 * band(rng, len(t), 900, 3000, 1)
        out[start:, side] = gain * (hiss * rush * flutter * 0.082
                                    + band(rng, len(t), 300, 1700, 1) * tail * 0.020)
    thump = ring(rng, 70, 240, 6, 0.045, 0.3, 0.3)
    place(out, start, thump * np.exp(-np.arange(len(thump)) / RATE / 0.05), 0.1, 0.14)
    return room(rng, out, 0.20, 0.4)


STEMS = {"room": air, "glass": glass, "traveller": traveller, "pump": pump, "spray": spray}


def stems(shot):
    """Each stem has its own chance, so an edit to one leaves the others alone."""
    n = length(shot)
    return {name: play(np.random.default_rng([273, i]), shot, n) * shot["sound"].get(name, 0)
            for i, (name, play) in enumerate(STEMS.items())}


def mix(parts):
    total = sum(parts.values()) * 1.6
    fade = int(0.03 * RATE)
    total[:fade] *= np.linspace(0, 1, fade)[:, None]
    total[-12 * fade :] *= np.linspace(1, 0, 12 * fade)[:, None] ** 1.5
    return total


def save(path, x):
    if np.abs(x).max() >= 1:
        raise ValueError(f"Clipped sound: {np.abs(x).max():.2f}")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(np.round(x * 32767).astype("<i2").tobytes())


def make(shot, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    parts = stems(shot)
    for name, x in parts.items():
        save(out / f"stem-{name}.wav", x)
    total = mix(parts)
    save(out / "mix.wav", total)
    return total


if __name__ == "__main__":
    from experiments.glass_continuity.scene import load

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shot", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    m = make(load(a.shot), a.out)
    print(json.dumps({"samples": len(m), "peak": round(float(np.abs(m).max()), 3)}))
