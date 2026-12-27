"""Original stereo mechanical effects for a 50 mm prime, synthesized at 48 kHz."""

import json
import wave
from pathlib import Path

import numpy as np

_RATE = 48_000
_STEP = _RATE // 24
_TAIL = _RATE // 5
_LENGTH = 360 * _STEP
_STEMS = ("Air.wav", "Focus.wav", "Blades.wav", "Mount.wav", "Contacts.wav")

# Relative pressure response of the lubricated helicoid, spring leaves and collar.
# The steel edge is heard through the same housing on all three mechanisms.
_HZ = (0, 90, 160, 280, 440, 630, 900, 1250, 1800, 2400, 3500, 4900, 7200, 11000, 15500)
_FOCUS = (0, 0, 0.18, 0.94, 0.6, 0.81, 0.32, 0.37, 0.14, 0.20, 0.09, 0.05, 0.03, 0.008, 0)
_LEAVES = (0, 0, 0, 0.07, 0.24, 0.4, 0.62, 0.36, 0.54, 0.28, 0.31, 0.17, 0.09, 0.025, 0)
_COLLAR = (0, 0.03, 0.46, 0.81, 0.99, 0.49, 0.44, 0.22, 0.32, 0.16, 0.11, 0.08, 0.035, 0.01, 0)
_EDGE = (0, 0, 0, 0, 0.06, 0.14, 0.38, 0.26, 0.73, 0.39, 0.64, 0.31, 0.26, 0.073, 0)
_SHELL = ((714, 0.47), (1181, 0.45), (2069, 0.46), (3431, 0.30), (5612, 0.22))


def _colour(source, hz, response, modes=()):
    freq = np.fft.rfftfreq(len(source), 1 / _RATE)
    band = np.interp(freq, hz, response)
    for center, gain in modes:
        # Broad, lossy housing resonances common to the sliding and seating sounds.
        band *= 1 + 2 * gain / (1 + ((freq - center) / (0.032 * center + 11)) ** 2)
    signal = np.fft.irfft(np.fft.rfft(source) * band, n=len(source))
    return signal / signal.std()


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _lay(stem, frame, sound, pan):
    start = (frame - 1) * _STEP
    stem[start : start + len(sound), 0] += sound * (1 - pan)
    stem[start : start + len(sound), 1] += sound * (1 + pan)


def _studio(stem):
    """Continuous room pressure. Keep the deepest part common to both capsules."""
    rng = np.random.default_rng(5049)
    t = np.arange(_LENGTH) / _RATE
    bass = _colour(rng.normal(size=_LENGTH), [0, 29, 57, 89, 146, 235], [0, 0, 1, 0.66, 0.19, 0])
    proximity = 1.0 - 0.52 * _ease((t - 1.35) / 1.44) + 0.44 * _ease((t - 10.4) / 2.1)
    fade = _ease(t / 0.50) * _ease((15 - t) / 1.1)
    for channel in stem.T:
        sides = _colour(
            rng.normal(size=_LENGTH), [0, 68, 133, 230, 670, 1600], [0, 0, 1, 0.53, 0.08, 0]
        )
        air = _colour(
            rng.normal(size=_LENGTH), [0, 220, 590, 1100, 3500, 7900], [0, 0, 1, 0.52, 0.13, 0]
        )
        channel[:] = fade * (proximity * (0.020 * bass + 0.009 * sides) + 0.0025 * air)

    # Sound bridges the hard cuts. The two passes of air follow the key light
    # and settle before the limit stops. There is no pitched accompaniment.
    for start, span, direction, body in ((0.05, 2.4, 1, 98), (11.48, 3.12, -1, 78)):
        n = round(span * _RATE)
        u = np.linspace(0, 1, n)
        pan = direction * 0.6 * (2 * u - 1)
        band = _colour(rng.normal(size=n), [0, 32, body, 165, 315, 810], [0, 0, 1, 0.56, 0.16, 0])
        hush = _colour(rng.normal(size=n), [0, 96, 425, 850, 2200, 4400], [0, 0, 1, 0.42, 0.12, 0])
        for channel, sign in enumerate((-1, 1)):
            glow = 0.068 * band * np.sin(np.pi * u) ** 2
            glow += 0.034 * hush * np.sin(np.pi * np.sqrt(u)) ** 3
            offset = round(start * _RATE)
            stem[offset : offset + n, channel] += glow * (1 + sign * pan)


def _slide(stem, first, moving, stop, seed, surface, passes, level, pan, stroke=None):
    """One smooth stroke. Take up play, then follow the eased angular distance."""
    rng = np.random.default_rng(seed)
    n = (stop - first) * _STEP
    frame = first + np.arange(n) / _STEP
    u = np.clip((frame - moving) / (stop - moving), 0, 1)
    if stroke is None:
        distance = _ease(u)
        speed = 4 * u * (1 - u)
    else:
        path = np.asarray(stroke, dtype=float)
        if not (
            path.shape == (n + 1,)
            and path[0] == 0
            and path[-1] == 1
            and np.all(np.diff(path) >= 0)
            and np.max(np.diff(path)) <= 2 / n
            and first == moving
        ):
            raise ValueError("invalid mechanical stroke")
        # Keep contacts at their precise angular locations. Filter quantization
        # noise only on the pressure response with a 10 ms centered derivative.
        distance = path[:-1]
        half = _RATE // 200
        padded = np.pad(path, half, mode="edge")
        speed = (padded[2 * half : -1] - padded[:n]) * (n / (3 * half))
    slip = np.sqrt(speed)
    load = _ease((frame - first) / 2.2) * _ease((stop - frame) / 2.4)

    # Uneven overlapping contact patches. The knurl changes the load on the
    # grease film but never interrupts it. Leaves rub across nine separate tips.
    centers = (np.arange(passes) + rng.uniform(0.18, 0.82, passes)) / passes
    pressure = np.interp(distance, centers, rng.uniform(0.85, 1.10, passes))
    patches = np.zeros(n)
    for center in centers:
        width = rng.uniform(0.09, 0.38) / passes
        patches += rng.uniform(0.26, 1.15) * np.exp(-0.5 * ((distance - center) / width) ** 2)

    # Microscopic high spots stay at fixed positions on the track. A damped
    # bearing runs underneath the intermittent release of individual tips.
    grid = np.linspace(0, 1, n // 14)
    drag = np.interp(distance, grid, rng.normal(size=len(grid)))
    body = _colour(1.30 * rng.normal(size=n) + drag * slip, _HZ, surface, _SHELL)
    grit = rng.normal(size=n) * (rng.random(n) < 0.012 + 0.058 * speed)
    for place in rng.uniform(0.035, 0.965, 3 * passes):
        # Short clusters, with fresh grain at every catch and no repeating teeth.
        i = np.searchsorted(distance, place)
        length = min(rng.integers(96, 620), n - i)
        pulse = np.exp(-np.arange(length) * 4 / length)
        grit[i : i + length] += rng.uniform(0.28, 1.14) * pulse * rng.normal(size=length)
    grain = _colour(grit, _HZ, _EDGE, _SHELL)
    contact = (0.18 + 0.82 * slip) * pressure
    sound = contact * body + (0.107 + 0.19 * patches) * slip * grain
    _lay(stem, first, level * load * sound, pan * (1 - 2 * distance))


def _snap(stem, frame, seed, surface, pan, level, decay, strikes):
    """Contact pressure, flex of the shell and the much faster release of the pin."""
    rng = np.random.default_rng(seed)
    t = np.arange(_TAIL) * 1000 / _RATE  # milliseconds
    body = _colour(rng.normal(size=len(t)), _HZ, surface, _SHELL)
    edge = _colour(rng.normal(size=len(t)), _HZ, _EDGE, _SHELL)
    sound = np.zeros_like(t)

    # Each force has a different mix of flange and pin. Only the small shared
    # housing resonances repeat. Successive contacts excite fresh surface noise.
    for delay, weight, bite in strikes:
        age = np.maximum(t - delay, 0)
        tail = _ease(age / 0.56) * np.exp(-age / decay)
        flex = np.zeros_like(t)
        for hz, gain in _SHELL:
            flex += gain * np.sin(np.pi * 2 * hz * age / 1000) * np.exp(-age * hz / 28000)
        sound += weight * tail * (body + flex)
        sound += 0.82 * bite * _ease(age / 0.25) * np.exp(-age / 2.6) * edge

    # The leading pressure front and its rarefaction are one continuous pulse.
    # A short rounded crest keeps the onset intact even in the quiet rotor cue.
    z = t / 0.062
    front = (1 - z * z) * np.exp(-0.5 * z * z)
    # Match the first 20 ms of the mechanism before adding the direct edge.
    sound *= level / sound[: _RATE // 50].std()
    sound = 0.61 * np.tanh(sound / 0.61) + min(3.2 * level, 0.725) * front
    # Return a little mass under the release pin, never a separate beat.
    weight = _colour(rng.normal(size=len(t)), (0, 48, 95, 210, 410, 650), (0, 0, 1, 0.34, 0.1, 0))
    sound += level * 0.42 * weight * _ease(t / 4) * np.exp(-t / (decay * 1.5))
    sound *= _ease((200 - t) / 16)
    recoil = t * np.exp(-t / 6)
    sound = 0.78 * np.tanh(sound / 0.75)
    sound -= recoil * (sound.sum() / recoil.sum())
    _lay(stem, frame, sound, pan)


def _reflect(stem):
    """Direct sound stays dry at the capsule. Scatter a little into the room."""
    rng = np.random.default_rng(826)
    mono = stem.mean(axis=1)
    n = _LENGTH + _TAIL
    spectrum = np.fft.rfft(mono, n)
    time = np.arange(_TAIL) / _RATE
    for channel, delays in zip(stem.T, ((39, 173, 319, 592, 913), (48, 122, 372, 511, 1081))):
        # Table, early wall paths, then a dense, dark tail without feedback.
        room = 0.0075 * rng.normal(size=len(time)) * _ease((time - 0.006) / 0.012)
        room *= np.exp(-time / 0.057)
        room[list(delays)] = [0.125, -0.097, 0.071, 0.052, -0.036]
        room = np.convolve(room, [0.06, 0.24, 0.40, 0.24, 0.06])[:_TAIL]
        channel += np.fft.irfft(spectrum * np.fft.rfft(room, n), n)[:_LENGTH]


def _perform(stems, stroke=None):
    events = []
    _studio(stems["Air.wav"])

    def cue(name, frame, seed, surface, pan, level, decay, strikes):
        # Each strike is (offset in ms, force on housing, force on pin).
        target = "Focus.wav" if name == "rotor" else "Contacts.wav"
        events.append({"name": name, "frame": frame, "sample": (frame - 1) * _STEP, "stem": target})
        _snap(stems[target], frame, seed, surface, pan, level, decay, strikes)

    # 39 degrees across a 156-flute grip, ending at the 1.5 m mark.
    cue("rotor", 71, 11, _FOCUS, -0.12, 0.094, 9, [(0, 0.68, 1), (4.1, 0.43, 0.18)])
    _slide(stems["Focus.wav"], 71, 71, 108, 12, _FOCUS, 17, 0.096, -0.18, stroke)
    detent = [(0, 0.72, 1.2), (2.8, 0.53, 0.38), (12.6, 0.73, 1), (30.4, 0.23, 0.16)]
    cue("latch", 108, 13, _FOCUS, 0.07, 0.235, 18, detent)

    blades = stems["Blades.wav"]
    _slide(blades, 140, 142, 168, 21, _LEAVES, 9, 0.067, 0.09)
    closing = [(0, 0.68, 0.84), (1.9, 0.86, 0.47), (5.5, 0.38, 0.72), (14.1, 0.28, 0.34)]
    cue("close", 168, 22, _LEAVES, -0.04, 0.199, 13, closing)
    _slide(blades, 176, 177, 192, 23, _LEAVES, 9, 0.054, -0.08)
    returning = [(0, 0.88, 1.1), (3.3, 0.43, 0.21), (9.8, 0.36, 0.65)]
    cue("open", 192, 24, _LEAVES, 0.04, 0.155, 10, returning)

    # 34 degrees across a 120-flute grip. The heavier shoulder seats before the
    # spring pin snaps home, followed by a last small release of tension.
    _slide(stems["Mount.wav"], 211, 218, 249, 31, _COLLAR, 11, 0.103, 0.14)
    bayonet = [
        (0, 0.87, 1.1),
        (3.8, 0.53, 0.32),
        (18.8, 0.82, 1.54),
        (21.9, 0.6, 0.4),
        (52, 0.22, 0.48),
    ]
    cue("lock", 249, 32, _COLLAR, -0.02, 0.271, 25, bayonet)
    for name in _STEMS[1:]:
        _reflect(stems[name])
    return events


def _write(path, pcm):
    if np.abs(pcm).max() >= 32767:
        raise ValueError(f"No PCM headroom in {path.name}")
    with path.open("xb") as file, wave.open(file, "wb") as wav:
        wav.setparams((2, 2, _RATE, _LENGTH, "NONE", "not compressed"))
        wav.writeframes(pcm.astype("<i2").tobytes())


def make_audio(directory: Path, *, stroke=None) -> dict:
    """Write a new take. Mix the five individually rounded stems at unity gain."""
    directory.mkdir(parents=True)
    stems = {name: np.zeros((_LENGTH, 2)) for name in _STEMS}
    events = _perform(stems, stroke)
    mix = np.zeros((_LENGTH, 2), dtype=np.int32)
    for name, stem in stems.items():
        pcm = np.rint(stem * 1.19 * 32768).astype(np.int32)
        _write(directory / name, pcm)
        mix += pcm
    _write(directory / "Mix.wav", mix)
    info = {
        "mix": "Mix.wav",
        "stems": list(_STEMS),
        "events": events,
        "sample_rate": _RATE,
        "samples": _LENGTH,
        "fps": 24,
        "channels": 2,
    }
    with (directory / "sound.json").open("x", encoding="utf-8") as file:
        json.dump(info, file, indent=2)
        file.write("\n")
    return info
