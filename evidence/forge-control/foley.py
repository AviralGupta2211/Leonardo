"""Make two original nonmusical mechanical effects stems from the gear train's angular speed."""
import json
import math
import subprocess
from pathlib import Path

import numpy as np

RATE, TOTAL = 48000, 192000
RNG = np.random.default_rng(8047)


def coloured(n, center, width):
    bins = np.fft.rfftfreq(n, 1.0 / RATE)
    spectrum = np.fft.rfft(RNG.standard_normal(n))
    response = np.exp(-0.5 * (np.log(np.maximum(bins, 1) / center) / width) ** 2)
    samples = np.fft.irfft(spectrum * response, n=n)
    return samples / np.std(samples)


def wav(name, data):
    assert data.shape == (TOTAL, 2) and np.isfinite(data).all()
    assert np.abs(data).max() < 1
    subprocess.run(["ffmpeg", "-v", "error", "-n", "-f", "f32le", "-ar", str(RATE), "-ac", "2",
                    "-i", "-", "-c:a", "pcm_s24le", str(name)], input=data.astype("<f4").tobytes(), check=True)


def make(plan_file, dest):
    plan = json.loads(Path(plan_file).read_bytes())
    driver = next(spec for spec in plan["wheels"] if spec["id"] == "driver")
    crossing = driver["teeth"] * abs(driver["omega"]) / (2 * math.pi) * 24 / 95
    assert math.isclose(crossing, 24 * 24 / 95)
    times = np.arange(TOTAL) / RATE
    ramp = np.clip((times - 1.23) / 0.68, 0, 1) * np.clip((3.35 - times) / 0.59, 0, 1)
    phi = 2 * np.pi * crossing * times
    # Soft motor and bearing friction. Spatially diffuse at high frequencies.
    motion = 0.26 + 0.74 * np.sqrt(np.clip(0.5 - 0.5 * np.cos(phi + 0.4), 0, 1))
    shaft = np.sin(9 * phi + 0.035 * np.sin(phi))
    motor = (0.039 * shaft + 0.012 * np.sin(18 * phi + 1.3) + 0.008 * np.sin(31 * phi + 0.16))
    shared = motor + 0.013 * coloured(TOTAL, 127, 0.52) + 0.010 * coloured(TOTAL, 680, 0.82) * motion
    channels = [shared + 0.004 * coloured(TOTAL, 1560, 0.73) * motion for _ in range(2)]
    bed = np.column_stack(channels) * (0.88 + 0.23 * ramp)[:, None]
    wav(dest / "Bearings.wav", bed)
    # Each tooth pair excites the housing briefly. The effect is an artistic approximation.
    events = []
    ticks = np.zeros((TOTAL, 2))
    t = np.arange(round(0.132 * RATE)) / RATE
    for k in range(driver["teeth"]):
        start = round((k + 0.23) * RATE / crossing)
        events.append(start)
        detail = float(ramp[start])
        force = RNG.uniform(0.72, 1.08) * (0.88 + 0.46 * detail)
        tap = np.zeros_like(t)
        for freq, decay, strength in [(272, 0.026, 0.048), (817, 0.018, 0.060), (1907, 0.013, 0.055),
                                        (3010, 0.008, 0.036), (5018, 0.004, 0.026)]:
            tap += strength * np.cos(2 * np.pi * freq * t + RNG.uniform(-0.19, 0.19)) * np.exp(-t / decay)
        tap += 0.039 * coloured(len(t), 2160, 0.47) * np.exp(-t / 0.003)
        tap *= (1 - np.exp(-t / 0.00022)) * np.exp(-t / 0.10) * force
        for channel, direct in enumerate((1.0 - 0.13 * detail, 0.90 + 0.11 * detail)):
            for offset, level in ((0, direct), (359 + 53 * channel, 0.079), (835 - 100 * channel, 0.044)):
                place = start + offset
                end = min(TOTAL, place + len(tap))
                ticks[place:end, channel] += level * tap[:end - place]
    wav(dest / "Mesh.wav", ticks)
    (dest / "sound-events.json").write_text(json.dumps(
        {"rate": RATE, "samples": TOTAL, "tooth_frequency_hz": crossing, "onset_samples": events,
         "description": "Original synthesized foley timed to pitch frequency with an artistic phase offset."}, indent=2
    ) + "\n")
