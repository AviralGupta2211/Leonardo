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


def _strike(rng, modes, seconds, bite):
    """A struck part: decaying partials plus a short burst as the surfaces meet."""
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    out = np.zeros(n)
    for hertz, level, life in modes:
        out += level * np.sin(2 * np.pi * hertz * t) * np.exp(-t / life)
    burst = _band(rng, n, 1800, 13000) * np.exp(-t / 0.0016)
    return out + bite * burst


def _add(track, start, sound, left, right):
    end = min(len(track), start + len(sound))
    if start < end:
        track[start:end] += sound[: end - start, None] * np.array([left, right])


PIN = [
    (176, 0.55, 0.030),
    (1260, 0.22, 0.018),
    (2870, 0.34, 0.055),
    (4630, 0.26, 0.085),
    (7340, 0.15, 0.060),
    (10350, 0.07, 0.030),
]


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


def stems(shot, plan):
    rng = np.random.default_rng(229)
    n = at_frame(shot, shot["frames"] + 1)
    t = np.arange(n) / RATE
    arm = shot["arm"]
    out = {}

    room = np.stack([_band(rng, n, 40, 260), _band(rng, n, 40, 260)], 1) * 0.0075
    hum = sum(
        a * np.sin(2 * np.pi * f * t + p)
        for f, a, p in ((54, 0.016, 0), (108, 0.010, 1.1), (162, 0.004, 2.0), (741, 0.0011, 0.4))
    )
    hum *= 1 + 0.18 * np.sin(2 * np.pi * 1.82 * t)
    out["machine"] = room + hum[:, None]

    ticks = np.zeros((n, 2))
    for i, frame in enumerate(mesh_times(shot, plan)):
        near = np.interp(frame, [1, 40, 80, shot["frames"]], [0.35, 0.55, 0.9, 1.0])
        modes = [
            (f * (1 + 0.012 * rng.standard_normal()), a, d)
            for f, a, d in ((410, 0.30, 0.012), (1930, 0.20, 0.010), (3480, 0.12, 0.012))
        ]
        _add(
            ticks,
            at_frame(shot, frame),
            _strike(rng, modes, 0.12, 0.10) * 0.055 * near,
            0.9 if i % 2 else 1.0,
            1.0 if i % 2 else 0.85,
        )
    out["teeth"] = ticks

    # Air and a soft bearing whirr follow the arm's real speed. Pass is loudest at the lens.
    grid = np.arange(0, shot["frames"] + 1.01, 0.25)
    speed = np.abs(np.gradient([motion.arm_angle(shot, 1 + g) for g in grid], grid))
    swing = np.interp(t * shot["fps"], grid, speed / speed.max())
    swing[at_frame(shot, arm["contact_frame"]) :] = 0
    frame = 1 + t * shot["fps"]
    close = np.exp(-(((frame - shot["swap_frame"]) / 5.5) ** 2))
    air = _band(rng, n, 160, 900) * close * 0.075 + _band(rng, n, 900, 4200) * close**2 * 0.020
    whirr = _band(rng, n, 1500, 2600) * 0.006
    side = np.clip((frame - shot["swap_frame"]) / 14, -1, 1)
    pan = np.stack([np.sqrt((1 + side) / 2), np.sqrt((1 - side) / 2)], 1)
    out["arm"] = ((air + whirr) * swing)[:, None] * pan * 1.2

    click = np.zeros((n, 2))
    start = at_frame(shot, arm["contact_frame"])
    _add(click, start, _strike(rng, PIN, 0.9, 0.55) * 0.42, 1.0, 0.78)
    second = at_frame(shot, arm["contact_frame"] + arm["rebound_frames"])
    _add(click, second, _strike(rng, PIN, 0.6, 0.35) * 0.075, 1.0, 0.8)
    tail = np.zeros((n, 2))
    for delay, level in ((0.031, 0.10), (0.047, 0.07), (0.073, 0.05), (0.101, 0.03)):
        k = int(delay * RATE)
        tail[k:] += level * click[: n - k, ::-1]
    out["click"] = click + tail
    return {name: sound * shot["sound"][name] for name, sound in out.items()}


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
