"""AFTER RAIN. Original noise, water impacts and damped membrane effects.

write(path) prints six synchronous stereo stems. To move a brush four frames,
use write(new_path, timings={"pass": (74, 86, 98)}). Frame numbers start at 1.
remix(path, sibling, {"drops": -3}) always works from the preserved original.
No audio device, samples, codecs or scene access are needed.
"""

import hashlib
import json
import math
import struct
from collections.abc import Mapping
from contextlib import ExitStack
from itertools import pairwise
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48_000
FPS = 24
FRAMES = 240
SPF = SAMPLE_RATE // FPS
SAMPLES = FRAMES * SPF

# Cue name -> first frame, intended accent, last frame (both endpoints inclusive).
# The accent is an edit handle for the gesture. It need not be the waveform peak.
TIMINGS = {
    "first_bead": (10, 12, 22),
    "runoff": (36, 39, 51),
    "pass": (70, 82, 94),
    "pool": (95, 97, 104),
    "reveal": (112, 132, 148),
    "last_bead": (231, 234, 239),
    "recovery": (181, 189, 211),
    "push_1": (182, 186, 194),
    "push_2": (200, 204, 212),
    "push_3": (219, 223, 230),
}
STEMS = {
    "canopy": "Air through wet foliage and scattered rain beyond the perch",
    "drops": "Beads strike leaves and shallow water with smaller splashes behind them",
    "pass": "A broad leaf brushes across the near field",
    "reveal": "Two thin surfaces part with a soft dry catch at the edges",
    "pushes": "Three strokes recede from the perch",
    "recovery": "Water film breaks and the wet tip flexes back",
}


def _timeline(edits):
    if not isinstance(edits, Mapping) or edits.keys() - TIMINGS.keys():
        raise ValueError("Expected named timing overrides")
    cues = []
    for name, default in TIMINGS.items():
        frames = edits.get(name, default)
        if (
            not isinstance(frames, (list, tuple))
            or len(frames) != 3
            or any(type(f) is not int for f in frames)
        ):
            raise ValueError(f"{name} needs three integer frames")
        first, accent, last = frames
        if not 1 <= first < accent < last <= FRAMES:
            raise ValueError(f"{name} needs increasing frames within 1 through {FRAMES}")
        stem = "pushes" if name.startswith("push_") else name if name in STEMS else "drops"
        cues.append(
            {
                "name": name,
                "stem": stem,
                "frames": list(frames),
                "start_sample": (first - 1) * SPF,
                "accent_sample": (accent - 1) * SPF,
                "stop_sample": last * SPF,
            }
        )
    for stem in ("drops", "pushes"):
        group = [c for c in cues if c["stem"] == stem]
        if any(a["stop_sample"] > b["start_sample"] for a, b in pairwise(group)):
            raise ValueError(f"Keep the {stem} in order with separate handles")
    return cues


def _smooth(x):
    u = np.clip(x, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _puff(t, peak, rise, fall):
    """An asymmetric, soft-edged pulse with finite support."""
    return _smooth(1 + (t - peak) / rise) * _smooth(1 - (t - peak) / fall)


def _band(rng, n, low, high):
    """A fresh broad noise band with soft shoulders and unit RMS."""
    size = ((n + 1023) // 1024) * 1024
    f = np.fft.rfftfreq(size, 1 / SAMPLE_RATE)
    shape = (f * f / (f * f + low * low)) / np.sqrt(1 + (f / high) ** 8)
    spectrum = rng.standard_normal(len(f)) + 1j * rng.standard_normal(len(f))
    signal = np.fft.irfft(spectrum * shape, n=size)[:n]
    return signal / np.sqrt(np.mean(signal**2))


def _place(field, sound, pan, start=0):
    """A positive pan goes right. Give the far ear a little acoustic shadow."""
    direct = field[start : start + len(sound)]
    soft = np.convolve(sound, [0.025, 0.10, 0.20, 0.35, 0.20, 0.10, 0.025])[: len(sound)]
    for channel, side in enumerate((-pan, pan)):
        shadow = np.maximum(-side, 0) * (soft - sound)
        direct[:, channel] += (sound + shadow) * np.sqrt(1 + side)


def _scatter(field):
    # Fleeting, darker reflections from surrounding leaves. No repeating delay.
    soft = np.convolve(field.mean(axis=1), [0.08, 0.22, 0.4, 0.22, 0.08], "same")
    for delay, gain, pan in (
        (337, 0.11, -0.8),
        (581, 0.09, 0.72),
        (1093, 0.06, -0.4),
        (1651, 0.047, 0.92),
        (2393, 0.035, -0.87),
        (3347, 0.02, 0.3),
    ):
        _place(field, gain * soft[:-delay], pan, delay)


def _bead(field, rng, start, level, pan, depth, clear):
    """A wet thud, the tearing spray and a short rising bubble resonance."""
    n = min(len(field) - start, round(0.14 * SAMPLE_RATE))
    if n < 100:
        return
    t = np.arange(n) / SAMPLE_RATE
    body = _band(rng, n, 190 * depth, 730 * depth)
    spray = _band(rng, n, 1350 * depth, 5400 * depth)
    hit = 0.87 * body * np.exp(-103 * t) + 0.72 * spray * np.exp(-245 * t)
    air = np.maximum(0, t - rng.uniform(0.001, 0.004))
    # A trapped pocket shrinks. Higher modes die first, well inside a frame.
    rate = rng.uniform(960, 1760) * depth
    # The wet sheet takes the impulse before the smaller pocket speaks.
    skin = math.tau * 0.37 * rate * t
    hit += (0.51 * np.sin(skin) + 0.23 * np.sin(1.73 * skin)) * np.exp(-128 * t)
    cycles = rate * (air + 0.16 * air * (1 - np.exp(-85 * air)))
    hit += clear * np.sin(math.tau * cycles) * np.exp(-95 * air)
    hit += 0.26 * spray * _puff(t, 0.012, 0.01, 0.047)
    edge = _smooth(t / 0.00135) * _smooth((n / SAMPLE_RATE - t) / 0.01)
    # Balance each impulse locally, leaving real silence between the beads.
    sound = hit * edge
    release = edge * np.exp(-48 * t)
    sound -= release * (sound.sum() / release.sum())
    _place(field, level * sound, pan, start)


def _margins(field):
    """Stridulation in the distance. Different pulse trains on either bank."""
    rng = np.random.default_rng(66101)
    for pan, centre, rate in ((-0.63, 4300, 72), (0.74, 6020, 120), (0.3, 7720, 240)):
        at = rng.uniform(-0.1, 0.6)
        while at < 9.6:
            n = round(rng.uniform(0.13, 0.52) * SAMPLE_RATE)
            start = max(0, round(at * SAMPLE_RATE))
            n = min(n, SAMPLES - start)
            t = np.arange(n) / SAMPLE_RATE
            sweep = rng.uniform(-0.035, 0.04)
            f = centre * (rng.uniform(0.95, 1.04) + sweep * t + 0.036 * rng.normal(size=n))
            pulse = np.sin(math.tau * rate * rng.uniform(0.81, 1.21) * t) ** 4
            fine = np.sin((math.tau / SAMPLE_RATE) * np.cumsum(f))
            body = (fine + 0.25 * _band(rng, n, 2400, 8300)) * pulse
            window = _puff(t / n * SAMPLE_RATE, 0.28, 0.28, 0.72)
            _place(field, body * window * rng.uniform(0.053, 0.135), pan, start)
            at += n / SAMPLE_RATE + rng.uniform(0.018, 0.53)

    # Dense, high, distant rain in open air. Short bursts carry individual spatters.
    for pan in (-0.9, 0.83):
        hiss = _band(rng, SAMPLES, 2350, 11600)
        swells = np.interp(
            np.arange(SAMPLES), np.linspace(0, SAMPLES, 44), rng.uniform(0.026, 0.116, 44)
        )
        _place(field, hiss * swells, pan)
    return field


def _canopy():
    rng = np.random.default_rng(121)
    field = np.zeros((SAMPLES, 2))
    t = np.arange(SAMPLES) / SAMPLE_RATE
    # The widest layers are warmer. Let the fine patter move independently
    # on either side instead of spreading a mono loop with a phase offset.
    for pan, low, high, level, knots in (
        (0, 54, 217, 0.23, 13),
        (-0.96, 218, 690, 0.24, 20),
        (0.94, 208, 704, 0.24, 22),
        (-0.69, 530, 1920, 0.22, 34),
        (0.75, 460, 1780, 0.22, 31),
        (-0.84, 1700, 6090, 0.11, 73),
        (0.79, 1540, 5810, 0.11, 61),
    ):
        swell = np.interp(t, np.linspace(0, 10, knots), rng.uniform(0.45, 1.27, knots))
        _place(field, level * swell * _band(rng, SAMPLES, low, high), pan)

    # Separate tiny impacts cluster underneath individual patches of canopy.
    for _ in range(68):
        origin = rng.uniform(0, 9.5)
        pan = rng.uniform(-0.98, 0.98)
        weight = rng.uniform(0.24, 0.93)
        for _ in range(int(rng.integers(2, 8))):
            start = int((origin + rng.exponential(0.19)) * SAMPLE_RATE)
            _bead(
                field,
                rng,
                start,
                weight * rng.uniform(0.24, 1),
                pan,
                rng.uniform(0.71, 1.63),
                rng.uniform(0.22, 0.79),
            )

    arc = np.interp(
        t,
        [0, 1.7, 3.2, 4.6, 5.1, 6.7, 7.25, 7.68, 9.2, 10],
        [1.09, 1.0, 0.86, 0.53, 0.57, 0.92, 0.53, 0.71, 0.66, 0.46],
    )
    arc *= _smooth((t - 0.018) / 0.23) * _smooth((9.94 - t) / 0.59)
    return _margins(field) * arc[:, None]


def _drops(field, rng, name, accent):
    level, pan, depth, clear = {
        "first_bead": (2.80, -0.35, 1.04, 1.6),
        "runoff": (2.55, 0.64, 0.74, 0.61),
        "pool": (2.45, 0.28, 0.9, 1.58),
        "last_bead": (2.29, 0.28, 1.16, 1.08),
    }[name]
    _bead(field, rng, accent, level * 0.47, pan, depth, clear)
    for delay, scale in ((0.026, 0.26), (0.094, 0.21), (0.178, 0.11)):
        start = accent + round(delay * rng.uniform(0.79, 1.29) * SAMPLE_RATE)
        _bead(
            field,
            rng,
            start,
            level * scale,
            pan * rng.uniform(0.64, 1.14),
            rng.uniform(0.87, 1.52),
            clear * 0.76,
        )


def _friction(rng, n, high, density):
    """Irregular fine snags above the softer continuous sliding sound."""
    texture = np.full(n, 0.19)
    for _ in range(round(density * n / SAMPLE_RATE)):
        start = int(rng.integers(n))
        width = int(rng.integers(155, 1550))
        segment = texture[start : start + width]
        u = np.arange(len(segment)) / width
        segment += rng.uniform(0.17, 1.15) * _puff(u, 0.16, 0.16, 0.84)
    return texture * _band(rng, n, high * 0.31, high)


def _motion(field, rng, cue, accent):
    n = len(field)
    # Warp the gesture about its accent. Grain sizes and resonances stay in
    # physical seconds even when the editor stretches either side.
    delta = np.arange(n) - accent
    u = delta / np.where(delta < 0, accent, n - accent)
    name = cue["name"]
    if name == "pass":
        pan = 0.82 - 1.68 * _smooth(0.5 + 1.7 * (u - 0.09))
        air = _band(rng, n, 95, 436) * _puff(u, 0.04, 0.59, 0.68)
        brush = _band(rng, n, 490, 1950) * _puff(u, 0.07, 0.52, 0.58)
        edge = _puff(u, -0.068, 0.27, 0.25) + 0.75 * _puff(u, 0.14, 0.17, 0.47)
        _place(field, 0.52 * air + 0.29 * brush + 0.33 * edge * _friction(rng, n, 6270, 65), pan)
    elif name == "reveal":
        for side in (-1, 1):
            x = u - side * 0.046
            catch = _puff(x, -0.65, 0.21, 0.32)
            open_out = _puff(x, 0, 0.52, 0.82) + 0.42 * _puff(x, 0.62, 0.17, 0.29)
            silk = _friction(rng, n, 5370 + 320 * side, 87) * (0.22 * catch + 0.26 * open_out)
            fold = _band(rng, n, 325, 1480) * (0.16 * catch + 0.24 * open_out)
            _place(field, silk + fold, side * (0.09 + 0.36 * _smooth(0.5 + x)))
    elif name == "recovery":
        # Tension lets go at the base. Each return moves less air.
        flex = (
            _puff(u, 0, 0.84, 0.34)
            + 0.51 * _puff(u, 0.37, 0.19, 0.33)
            + 0.19 * _puff(u, 0.77, 0.21, 0.22)
        )
        sound = 0.41 * _band(rng, n, 240, 916) + 0.28 * _friction(rng, n, 5560, 44)
        _place(field, flex * sound, 0.17)
        _bead(field, rng, round(0.024 * SAMPLE_RATE), 1.21, -0.07, 1.17, 0.26)
        _bead(field, rng, accent + round(0.3 * (n - accent)), 1.22, 0.22, 0.84, 0.95)
    else:
        level, pan, cutoff = {
            "push_1": (0.94, 0.03, 1.0),
            "push_2": (0.57, -0.51, 0.89),
            "push_3": (0.31, -0.71, 0.77),
        }[name]
        # Broad pressure crest, then a much lighter return. Separate leading
        # edges rasp briefly before the low, shared displacement of air.
        crest = _puff(u, 0, 0.78, 0.54)
        back = _puff(u, 0.57, 0.23, 0.39)
        pressure = 0.60 * _band(rng, n, 123, 461 * cutoff) * (crest + 0.29 * back)
        _place(field, level * pressure, pan)
        for side in (-1, 1):
            lip = _puff(u, -0.14 + 0.048 * side, 0.59, 0.51)
            air = 0.32 * _band(rng, n, 557, 2810 * cutoff) * (lip + 0.42 * back)
            paper = 0.46 * _friction(rng, n, 5100 * cutoff, 82) * (lip + 0.51 * back)
            _place(field, level * (air + paper), pan + side * 0.24 * level)


def _render(cues):
    tracks = {"canopy": _canopy()}
    for cue in cues:
        name = cue["name"]
        # Binding the random stream to the cue preserves every unrelated edit.
        rng = np.random.default_rng(int.from_bytes(name.encode(), "big"))
        n = cue["stop_sample"] - cue["start_sample"]
        accent = cue["accent_sample"] - cue["start_sample"]
        field = np.zeros((n, 2))
        if cue["stem"] == "drops":
            _drops(field, rng, name, accent)
        else:
            _motion(field, rng, cue, accent)
        _scatter(field)
        ramp = _smooth(np.arange(960) / 959)[:, None]
        field[:960] *= ramp
        field[-960:] *= ramp[::-1]
        if cue["stem"] not in tracks:
            tracks[cue["stem"]] = np.zeros((SAMPLES, 2))
        tracks[cue["stem"]][cue["start_sample"] : cue["stop_sample"]] = field
    return tracks


# Fixed calibration keeps unrelated PCM identical across edits. Sum only
# after quantization and reject overload instead of limiting the master.
_GAIN = 0.12
_CEILING = int(32768 * 10 ** (-1.5 / 20))
_PATHS = {name: f"Stems/{name}.wav" for name in STEMS}
_DATA_BYTES = SAMPLES * 4
_HEADER = struct.pack(
    "<4sI4s4sIHHIIHH4sI",
    b"RIFF",
    36 + _DATA_BYTES,
    b"WAVE",
    b"fmt ",
    16,
    1,
    2,
    SAMPLE_RATE,
    SAMPLE_RATE * 4,
    4,
    16,
    b"data",
    _DATA_BYTES,
)


def _pcm(signal):
    if not np.isfinite(signal).all() or signal.max() > _CEILING or signal.min() < -_CEILING:
        raise ValueError("Audio exceeds the 1.5 dB headroom reserve")
    return np.rint(signal).astype("<i2")


def _levels(pcm):
    def db(value):
        return round(20 * math.log10(value / 32768), 3) if value else None

    peak = max(int(pcm.max()), -int(pcm.min()))
    return {
        "peak_pcm": peak,
        "peak_dbfs": db(peak),
        "rms_dbfs": db(np.sqrt(np.mean(np.square(pcm, dtype=float)))),
    }


def _loudness(pcm):
    """Integrated LUFS estimate for this 48 kHz stereo print.

    Apply the two K-weighting sections with zero padding for their decay.
    Gate 400 ms blocks at 100 ms steps, first absolutely, then relatively.
    """
    size = SAMPLES + 11520
    z = np.exp(-2j * math.pi * np.fft.rfftfreq(size))
    shelf = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z**2) / (
        1 - 1.69065929318241 * z + 0.73248077421585 * z**2
    )
    weight = shelf * (1 - z) ** 2 / (1 - 1.99004745483398 * z + 0.99007225036621 * z**2)
    power = np.zeros(SAMPLES)
    for channel in pcm.T:
        weighted = np.fft.irfft(np.fft.rfft(channel / 32768, n=size) * weight)
        power += weighted[:SAMPLES] ** 2
    steps = power.reshape(-1, SAMPLE_RATE // 10).mean(axis=1)
    blocks = np.convolve(steps, np.full(4, 0.25), mode="valid")
    audible = blocks[blocks > 10 ** ((-70 + 0.691) / 10)]
    if not len(audible):
        return None
    gated = audible[audible > audible.mean() / 10]
    return round(-0.691 + 10 * math.log10(gated.mean()), 2)


def _json(score):
    return (json.dumps(score, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def _package(cues, tracks, gains, reference=None):
    total = np.zeros((SAMPLES, 2), dtype=np.int32)
    cues = [cue.copy() for cue in cues]
    files = {}
    levels = {}
    for name, path in _PATHS.items():
        db = gains.get(name, 0)
        track = tracks[name]
        if db:
            track = _pcm(track * (10.0 ** (db / 20)))
        total += track
        files[path] = _HEADER + track.tobytes()
        levels[name] = _levels(track)
        for cue in cues:
            if cue["stem"] == name:
                part = track[cue["start_sample"] : cue["stop_sample"]]
                energy = np.square(part, dtype=np.int64).reshape(-1, 2 * SPF).sum(axis=1)
                cue["highest_rms_frame"] = (
                    cue["frames"][0] + int(energy.argmax()) if energy.any() else None
                )
    mix = _pcm(total)
    files["Mix.wav"] = _HEADER + mix.tobytes()
    levels["mix"] = {**_levels(mix), "integrated_lufs_estimate": _loudness(mix)}
    score = {
        "format": "after-rain-audio-v1",
        "source": "Original procedural noise, damped impact and water effects",
        "sample_rate": SAMPLE_RATE,
        "samples_per_channel": SAMPLES,
        "sample_frames": SAMPLES,
        "bits_per_sample": 16,
        "channels": 2,
        "fps": FPS,
        "frames": FRAMES,
        "mix": "Mix.wav",
        "stems": _PATHS.copy(),
        "layers": STEMS.copy(),
        "cues": cues,
        "gains_db": dict(gains),
        "reference_score_sha256": reference,
        "levels": levels,
        "sha256": {path: hashlib.sha256(data).hexdigest() for path, data in files.items()},
        "usage": [
            "Start all six stereo stems at sample zero at unity gain. Play Mix.wav separately.",
            "Cue frames give first, intended accent and last, counting from 1, inclusive.",
            "Highest RMS frame measures each printed stem in isolation over the cue.",
            "Sample offsets start at zero and stop before stop_sample. Check sync against picture.",
            "Canopy spans the cut. Cue handles include space for the tails.",
            "Remix from the original into a fresh sibling. An empty gain map restores its PCM.",
            "Levels use full duration RMS and sample peaks. Null means silence or below the gate.",
        ],
    }
    files["score.json"] = _json(score)
    return score, files


def _fresh(folder):
    if folder.exists() or folder.is_symlink():
        raise FileExistsError(folder)


def _publish(folder, score, files):
    # Reserve exclusively, write the manifest last and unwind our own files
    # on an interrupted write. Never replace a previous or partial directory.
    with ExitStack() as undo:
        folder.mkdir(parents=True)
        undo.callback(folder.rmdir)
        stems = folder / "Stems"
        stems.mkdir()
        undo.callback(stems.rmdir)
        for path, data in files.items():
            file = folder / path
            with file.open("xb") as stream:
                undo.callback(file.unlink)
                stream.write(data)
        undo.pop_all()
    return score


def write(folder, *, timings=None):
    """Create an original in a fresh folder, optionally overriding entries of TIMINGS."""
    folder = Path(folder)
    _fresh(folder)
    cues = _timeline({} if timings is None else timings)
    tracks = {name: _pcm(x * (32768 * _GAIN)) for name, x in _render(cues).items()}
    return _publish(folder, *_package(cues, tracks, {}))


def _read(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing, linked or oversized audio input {path.name}")
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def _original(folder):
    # The manifest never supplies a filesystem path. Rebuild the canonical
    # receipt and master from the fixed local files before trusting a level edit.
    if folder.is_symlink() or (folder / "Stems").is_symlink():
        raise ValueError("Expected an original folder without links")
    receipt = _read(folder / "score.json", 65536)
    try:
        info = json.loads(receipt)
        edits = {cue["name"]: cue["frames"] for cue in info["cues"]}
    except (KeyError, TypeError, ValueError, RecursionError) as error:
        raise ValueError("Invalid audio score") from error
    cues = _timeline(edits)
    tracks = {}
    size = _DATA_BYTES + len(_HEADER)
    for name, path in _PATHS.items():
        data = _read(folder / path, size)
        if len(data) != size or not data.startswith(_HEADER):
            raise ValueError(f"Invalid stereo PCM in {path}")
        track = np.frombuffer(data, dtype="<i2", offset=len(_HEADER)).reshape(-1, 2)
        if track.max() > _CEILING or track.min() < -_CEILING:
            raise ValueError(f"Invalid headroom in {path}")
        tracks[name] = track
    _, expected = _package(cues, tracks, {})
    if receipt != expected["score.json"] or _read(folder / "Mix.wav", size) != expected["Mix.wav"]:
        raise ValueError("Original score, stems and mix must agree")
    return cues, tracks, hashlib.sha256(receipt).hexdigest()


def remix(source, dest, gains):
    """Apply stem dB offsets from an intact original. Use -120 for silence.

    Start every revision from source to avoid cumulative rounding. The
    reference digest identifies the original to retain for a lossless undo.
    """
    source, dest = Path(source), Path(dest)
    # The parent must already exist. Creating a missing path component
    # through an alias such as original/child/../../take would alter the owner.
    if not dest.parent.is_dir() or dest.parent.resolve() != source.parent.resolve():
        raise ValueError("Choose a fresh sibling of the original")
    _fresh(dest)
    if not isinstance(gains, Mapping) or gains.keys() - STEMS.keys():
        raise ValueError("Expected a mapping of stem names to dB offsets")
    if any(type(db) not in (int, float) or not -120 <= db <= 90 for db in gains.values()):
        raise ValueError("Expected finite dB offsets within the PCM range")
    cues, tracks, reference = _original(source)
    return _publish(dest, *_package(cues, tracks, gains, reference))
