"""Render the original weather and mechanical effects for Signal 2 in a fresh folder.

The camera pass uses the existing finish/polish.py command. All audio is made from
seeded air, water and impact models. Each layer starts at zero on a common 48 kHz clock.
"""

from __future__ import annotations

import argparse
import json
import wave
from pathlib import Path

import numpy as np
import rail_foley

RATE = 48_000
FPS = 24
LENGTH = 33 * RATE
RECIPE = Path(__file__).resolve().parents[1] / "films/signal-2/foley"


def _floor():
    return np.zeros((LENGTH, 2), np.float32)


def _band(rng, n, low, high):
    """Filter the pressure field with smooth shoulders, far from the limits of hearing."""
    f = np.fft.rfftfreq(n, 1 / RATE)
    keep = (f**2 / (low**2 + f**2)) / (1 + (f / high) ** 4)
    noise = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * keep, n)
    return noise / max(noise.std(), 1e-10)


def _place(out, second, pulse, pan):
    # Short interaural delay plus level difference, small enough for headphone playback.
    first = round(second * RATE)
    n = len(pulse)
    for c, side in enumerate((-1, 1)):
        start = first + round(23 * max(0.0, -side * pan))
        end = min(start + n, len(out))
        if start < end:
            out[start:end, c] += pulse[: end - start] * np.sqrt(1 + side * pan)


def _impact(rng, strength, wet, surface, decay):
    """Mass hitting a damped resonator. Higher modes lose energy sooner."""
    t = np.arange(round(decay * 6 * RATE)) / RATE
    modes = np.zeros_like(t)
    for j, frequency in enumerate(surface):
        phase = 2 * np.pi * frequency * rng.uniform(0.965, 1.035) * t
        modes += np.sin(phase) * np.exp(-t * (1 + 0.33 * j) / decay) / (1 + 0.72 * j)
    air = _band(rng, len(t), 700, 7600) * np.exp(-t / (0.009 + 0.046 * wet))
    contact = _band(rng, len(t), 95, 470) * np.exp(-t / 0.031)
    return (
        strength * (1 - np.exp(-t / 0.00068)) * (modes + 0.39 * contact + (0.10 + 0.29 * wet) * air)
    )


def _finish(stem):
    n = round(0.025 * RATE)
    fade = np.linspace(0, 1, n, dtype=np.float32) ** 2
    stem[:n] *= fade[:, None]
    stem[-n:] *= fade[::-1, None]
    return stem * np.float32(0.745 / np.max(np.abs(stem)))


def rain():
    """Ravine wind, water underneath the bridge, close drops and a cut to the carriage."""
    rng = np.random.default_rng(19104)
    out = _floor()
    t = np.arange(LENGTH) / RATE
    wind = _band(rng, LENGTH, 45, 310)
    gust = np.interp(t, np.linspace(0, 33, 39), rng.uniform(0.24, 0.95, 39))
    water = np.interp(
        t,
        [0, 2.6, 4, 5.8, 6.1, 23.9, 24.3, 28.9, 29.03, 33],
        [0.88, 1.1, 0.6, 0.44, 0.2, 0.26, 0.83, 0.81, 0, 0],
    )
    exterior = np.interp(t, [0, 28.965, 29.02, 33], [1, 1, 0.055, 0.055])
    for c in (0, 1):
        air = _band(rng, LENGTH, 1350, 11800)
        river = _band(rng, LENGTH, 260, 2100)
        out[:, c] = (
            0.66 * gust * wind + 0.35 * water * river + (0.23 + 0.12 * gust) * air
        ) * exterior
    # Random individual drops arrive at slightly different depths on each side.
    for _ in range(840):
        start = rng.uniform(0, 29)
        drop = np.arange(rng.integers(300, 1520)) / RATE
        rim = np.sin(drop * rng.uniform(6900, 28200) * (1 + 3 * drop))
        spray = rng.standard_normal(len(drop) + 1)
        taps = 0.30 * rim + 0.29 * np.diff(spray)
        body = np.exp(-drop * rng.uniform(160, 450))
        _place(out, start, rng.uniform(0.16, 1.05) * body * taps, rng.uniform(-0.95, 0.95))
    return _finish(out)


def _stones(out, rng, at, count, width, amp):
    for _ in range(count):
        lag = rng.uniform(0, width)
        sound = _impact(
            rng,
            amp * (1 - 0.66 * lag / width),
            0.22,
            rng.uniform(580, 4300, 3),
            rng.uniform(0.005, 0.034),
        )
        _place(out, at + lag, sound, rng.uniform(-0.8, 0.8))


def boots(events):
    rng = np.random.default_rng(19105)
    out = _floor()
    for cue in events:
        f, shot, side = cue["frame"], cue["shot"], cue["side"]
        if type(f) is not int or not 0 <= f < 792 or side not in ("left", "right"):
            raise ValueError("Invalid boot contact")
        strength = {1: 0.33, 8: 0.72, 9: 1, 11: 0.67}[shot]
        pan = (-1 if side == "left" else 1) * (0.38 if shot == 9 else 0.13)
        t = f / FPS
        surface = (84, 168, 372, 725) if shot == 1 else (69, 148, 232)
        _place(out, t, _impact(rng, strength, 0.92 if shot == 9 else 0.45, surface, 0.048), pan)
        _place(out, t + 0.057, _impact(rng, strength * 0.33, 0.76, (177, 410, 804), 0.023), pan)
        if shot != 1:
            _stones(out, rng, t + 0.024, 9 if shot == 9 else 4, 0.14, 0.14 * strength)
    _place(out, 2.755, _impact(rng, 0.69, 0.65, (79, 184, 351), 0.065), 0.12)
    return _finish(out)


def bridge():
    rng = np.random.default_rng(19106)
    out = _floor()
    _stones(out, rng, 3.35, 29, 0.66, 0.185)
    _stones(out, rng, 27.69, 40, 1.18, 0.24)
    # The iron bends under load. Irregular friction excites the flexing structure.
    for start, duration, level, pan in [
        (1.42, 0.94, 0.15, -0.36),
        (8.16, 2.34, 0.39, 0.13),
        (25.68, 2.32, 0.4, -0.23),
    ]:
        t = np.arange(round(duration * RATE)) / RATE
        v = t / duration
        strain = np.sin(np.pi * v) ** 0.55 * (1 + 0.42 * np.sin(2 * np.pi * (4 + 1.7 * v) * t))
        rub = _band(rng, len(t), 111, 455)
        phase = np.cumsum((58 + 98 * v**2 + 4 * rub) * 2 * np.pi / RATE)
        tone = np.sin(phase) + 0.37 * np.sin(phase * 3.23 + 0.15 * rub)
        _place(out, start, level * strain * (tone + 0.44 * rub), pan)
    for onset, amp, pan, modes, decay in [
        (8.38, 0.43, 0.14, (117, 309, 884), 0.095),
        (9.27, 0.39, -0.09, (78, 278, 512), 0.09),
        (10.50, 1.27, 0.04, (78, 215, 847, 1531, 2663, 4019), 0.205),
        (10.528, 0.92, -0.18, (153, 391, 1704, 2623), 0.106),
        (11.02, 0.31, 0.38, (243, 741, 1601), 0.245),
        (21.50, 0.93, 0.33, (107, 259, 492, 1283), 0.115),
        (28.0, 1.85, -0.04, (48, 71, 119, 248, 790), 0.198),
        (28.09, 1.12, 0.18, (64, 174, 411, 1277), 0.16),
    ]:
        _place(out, onset, _impact(rng, amp, 0.55, modes, decay), pan)
    for i in range(9):
        pulse = _impact(rng, 0.42 * 0.77**i, 0.09, (573, 1371, 2707), 0.033)
        _place(out, 11.06 + i * 0.052, pulse, 0.32)
    return _finish(out)


def interior():
    """Water through glass and small irregular ticks as the train settles."""
    rng = np.random.default_rng(19107)
    out = _floor()
    start = RATE * 29
    for c in range(2):
        t = np.arange(LENGTH - start) / RATE
        air = _band(rng, len(t), 165, 1350) + 0.36 * _band(rng, len(t), 46, 218)
        out[start:, c] = (0.083 + 0.04 * np.exp(-t)) * air * np.minimum(1, t / 0.09)
    for i, start in enumerate([29.23, 29.78, 30.72, 31.22, 31.50, 32.49]):
        _place(
            out, start, _impact(rng, 0.22 if i % 2 else 0.34, 0.1, (727, 1156, 2377), 0.017), 0.47
        )
    return _finish(out)


def _write(path, stem):
    if stem.shape != (LENGTH, 2) or not np.isfinite(stem).all() or not 0 < np.abs(stem).max() < 1:
        raise ValueError("Invalid sound field")
    # Little-endian 24-bit PCM.
    raw = np.rint(stem.astype(np.float64) * 8388607).astype("<i4")
    with wave.open(str(path), "wb") as writer:
        writer.setparams((2, 3, RATE, LENGTH, "NONE", "not compressed"))
        writer.writeframes(raw.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())


def make(out: Path):
    cues = json.loads((RECIPE / "steps.json").read_text(encoding="utf-8"))
    if cues["fps"] != FPS:
        raise ValueError("Different contact clock")
    out.mkdir(parents=True)
    stems = rail_foley.render()
    stems.update(rain=rain(), boots=boots(cues["events"]), bridge=bridge(), interior=interior())
    data = (RECIPE / "plan.json").read_bytes()
    plan = json.loads(data)
    if {s["file"] for s in plan["sound"]} != {f"{k}.wav" for k in stems}:
        raise ValueError("Recipe and stems differ")
    for name, stem in stems.items():
        _write(out / f"{name}.wav", stem)
    (out / "plan.json").write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    make(parser.parse_args().out)
