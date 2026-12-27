"""Original mechanical sound made from the same plan as the picture. NumPy only.

python -m experiments.gear_reveal.sound SHOT.json OUT_DIR
"""

import argparse
import json
import wave
from pathlib import Path

import numpy as np

from experiments.gear_reveal import motion

RATE = 48_000


def at_frame(shot, frame):
    """First sample of a frame. Frame 1 starts at sample 0."""
    return round((frame - 1) * RATE / shot["fps"])


def _band(rng, n, low, high):
    """Noise between two frequencies with soft edges."""
    f = np.fft.rfftfreq(n, 1 / RATE)
    keep = 1 / (1 + (low / np.maximum(f, 1)) ** 6) / (1 + (f / high) ** 6)
    x = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * keep, n)
    return x / np.sqrt(np.mean(x * x))


def _through(sound, response):
    """Play a sound through a part or a room."""
    n = len(sound) + len(response) - 1
    size = 2 ** int(np.ceil(np.log2(n)))
    return np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(response, size), size)[:n]


def _part(rng, low, high, count, life, tilt, seconds):
    """How a small steel part rings: many partials without a scale, the high ones die first."""
    t = np.arange(int(seconds * RATE)) / RATE
    out = np.zeros(len(t))
    for hertz in np.exp(rng.uniform(np.log(low), np.log(high), count)):
        fade = life * (low / hertz) ** 0.6 * rng.uniform(0.6, 1.5)
        level = (low / hertz) ** tilt * rng.exponential(1)
        out += level * np.sin(2 * np.pi * (hertz * t + rng.random())) * np.exp(-t / fade)
    return out / np.abs(out).max()


def _hit(rng, part, spread, count, hard):
    """Surfaces meet more than once within a few milliseconds. The first touch is sample 0."""
    push, at = np.zeros(int(0.04 * RATE)), 0.0
    for i in range(count):
        first, width = int(at * RATE), max(2, int(hard * RATE * rng.uniform(0.6, 1.4)))
        bump = np.hanning(width + 2)[1:-1] * 0.7**i * (1 if i == 0 else rng.uniform(-1, 1))
        if first + width <= len(push):
            push[first : first + width] += bump
        at += rng.exponential(spread)
    out = _through(push, part)
    return out / np.abs(out).max()


def _air(rng, track, wet):
    """A small room around a stem."""
    n = int(0.3 * RATE)
    tail = np.exp(-np.arange(n) / RATE / 0.05)
    tail[: int(0.004 * RATE)] = 0
    out = track.copy()
    for side in (0, 1):
        room = _band(rng, n, 200, 5000) * tail
        out[:, side] += wet * _through(track[:, side], room / np.sqrt(np.sum(room**2)))[: len(out)]
    return out


def _add(track, start, sound, left, right):
    end = min(len(track), start + len(sound))
    if start < end:
        track[start:end] += sound[: end - start, None] * np.array([left, right])


def mesh_times(shot, plan):
    """Frames at which successive driver teeth reach the center line."""
    w = plan["wheels"][0]
    rate = w["teeth"] * w["omega"] * shot["turns"] / 95 / (2 * np.pi)
    lead = -w["phase"] * w["teeth"] / (2 * np.pi)
    first = np.ceil(-lead)
    return [
        1 + (k - lead - 0) / rate
        for k in range(int(first), int(first) + 400)
        if 1 + (k - lead) / rate < shot["frames"] + 1
    ]


def machine(rng, shot, plan, n):
    """A small gearmotor under the table: a low tone, brushes and its own fine teeth."""
    t = np.arange(n) / RATE
    low = np.stack([_band(rng, n, 40, 260), _band(rng, n, 40, 260)], 1) * 0.008
    hum = sum(a * np.sin(2 * np.pi * f * t + f) for f, a in ((118, 0.008), (236, 0.005)))
    hum += _band(rng, n, 1200, 6500) * 0.0036
    fine, pinion = _part(rng, 1200, 14000, 40, 0.008, 0.2, 0.06), np.zeros((n, 2))
    at = 0.01
    while at < n / RATE:
        pan = 0.3 * rng.random()
        touch = _hit(rng, fine, 0.002, 3, 0.0001) * rng.uniform(0.5, 1)
        _add(pinion, int(at * RATE), touch, 1 - pan, 0.7 + pan)
        at += rng.normal(1, 0.04) / 14
    return _air(rng, low + hum[:, None] + pinion * 0.05, 0.3)


def teeth(rng, shot, plan, n):
    """One light touch of steel for each driver tooth, closer as the camera moves in."""
    tooth, ticks = _part(rng, 1500, 12000, 30, 0.04, 0.3, 0.3), np.zeros((n, 2))
    for i, frame in enumerate(mesh_times(shot, plan)):
        near = np.interp(frame, [1, 40, 80, shot["frames"]], [0.35, 0.55, 0.9, 1.0])
        touch = _hit(rng, tooth, 0.002, 2, 0.0001) * rng.uniform(0.7, 1) * near
        _add(ticks, at_frame(shot, frame), touch, *((1.0, 0.8) if i % 2 else (0.8, 1.0)))
    return _air(rng, ticks * 0.17, 0.25)


def arm(rng, shot, plan, n):
    """Air and a soft bearing whirr that follow the arm's real speed, loudest at the lens."""
    frame = 1 + np.arange(n) / RATE * shot["fps"]
    grid = np.arange(0, shot["frames"] + 1.01, 0.25)
    speed = np.abs(np.gradient([motion.arm_angle(shot, 1 + g) for g in grid], grid))
    swing = np.interp(frame - 1, grid, speed / 0.06)
    swing[at_frame(shot, shot["arm"]["contact_frame"]) :] = 0
    close = np.exp(-(((frame - shot["swap_frame"]) / 5.5) ** 2))
    air = _band(rng, n, 160, 900) * close * 0.05 + _band(rng, n, 900, 4200) * close**2 * 0.06
    side = np.clip((frame - shot["swap_frame"]) / 14, -1, 1)
    pan = np.stack([np.sqrt((1 + side) / 2), np.sqrt((1 - side) / 2)], 1)
    return ((air + _band(rng, n, 1500, 2600) * 0.02) * swing)[:, None] * pan


def click(rng, shot, plan, n):
    """The ball knocks on the stop, lifts a little and settles."""
    pin, track = _part(rng, 900, 14000, 40, 0.09, 0.3, 0.9), np.zeros((n, 2))
    knock, contact = shot["arm"], shot["arm"]["contact_frame"]
    _add(track, at_frame(shot, contact), _hit(rng, pin, 0.0025, 3, 0.0003), 1.0, 0.8)
    settle = _hit(rng, pin, 0.0025, 2, 0.0003) * 0.2
    _add(track, at_frame(shot, contact + knock["rebound_frames"]), settle, 1.0, 0.8)
    return _air(rng, track * 0.6, 0.3)


# The numbers choose how each part happens to ring. 13 gives the stop a clean steel knock.
STEMS = {"machine": (machine, 0), "teeth": (teeth, 1), "arm": (arm, 2), "click": (click, 13)}


def stems(shot, plan):
    """Every stem has its own chance, so an edit to one leaves the others alone."""
    n = at_frame(shot, shot["frames"] + 1)
    return {
        name: play(np.random.default_rng([229, seed]), shot, plan, n) * shot["sound"][name]
        for name, (play, seed) in STEMS.items()
    }


def mix(parts, shot):
    total = sum(parts.values())
    n, fade = len(total), int(0.02 * RATE)
    total[:fade] *= np.linspace(0, 1, fade)[:, None]
    total[n - 4 * fade :] *= np.linspace(1, 0, 4 * fade)[:, None] ** 2
    return total


def save(path, sound):
    if np.abs(sound).max() >= 1:
        raise ValueError("Clipped sound")
    data = np.round(sound * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(data.tobytes())


def make(shot, plan, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    parts = stems(shot, plan)
    for name, sound in parts.items():
        save(out / f"stem-{name}.wav", sound)
    total = mix(parts, shot)
    save(out / "mix.wav", total)
    return total


if __name__ == "__main__":
    from experiments.gear_reveal.stage import load, plan_for

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shot", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    s = load(a.shot)
    m = make(s, plan_for(s), a.out)
    print(json.dumps({"samples": len(m), "peak": float(np.abs(m).max())}))
