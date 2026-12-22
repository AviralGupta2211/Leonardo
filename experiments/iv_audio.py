"""Synthesize a four-second stereo contact cue with no recorded sounds.

render_audio(folder, cue_sample) places one dry latch strike at a zero-based
48 kHz sample index. All four 16-bit PCM stems share the mix's time origin
and sum exactly at unity gain. detect_cue(path) measures the strike in PCM.
"""

import wave
from array import array
from functools import cache
from math import exp, sin, tau
from operator import add, sub
from pathlib import Path
from random import Random

SAMPLE_RATE = 48_000
SAMPLES = 4 * SAMPLE_RATE
_LEAD = round(1.25 * SAMPLE_RATE)
_TAIL = round(1.60 * SAMPLE_RATE)


def _fade(x):
    """Smoothstep with zero slope at both ends."""
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _click():
    # A short, centered impact. Higher modes die first as the hand damps the latch.
    random = Random(151).random
    grain = contact = body = 0.0
    duration = 0.040
    for i in range(1, round(duration * SAMPLE_RATE) + 1):
        t = i / SAMPLE_RATE
        phase = tau * t
        grain += 0.42 * (2 * random() - 1 - grain)
        contact += 0.47 * (grain - contact)
        strike = (
            0.22 * sin(362 * phase) * exp(-122 * t)
            + 0.30 * sin(853 * phase) * exp(-197 * t)
            + 0.30 * sin(1513 * phase) * exp(-302 * t)
            + 0.20 * sin(2761 * phase) * exp(-600 * t)
            + 0.09 * sin(4135 * phase) * exp(-950 * t)
            + 0.33 * grain * exp(-430 * t)
            + 1.18 * contact * _fade(t / 0.001) * exp(-250 * t)
        )
        # Remove the net impulse without leaving a DC step in the stem.
        body += 0.009 * (strike - body)
        dry = (strike - body) * _fade((duration - t) / 0.010)
        yield dry, 0.98 * dry


def _pulse():
    # The housing settles onto B1. Keep the bass centered and give small
    # speakers some of the same movement through the second and third harmonics.
    for i in range(SAMPLE_RATE):
        t = i / SAMPLE_RATE
        phase = tau * (61.735 * t + 1.15 * (1 - exp(-31 * t)))
        gain = _fade(t / 0.018) * exp(-5.5 * t) * _fade((1 - t) / 0.18)
        tone = 0.30 * sin(phase) + 0.10 * sin(2 * phase) + 0.05 * sin(3 * phase) * exp(-5 * t)
        yield gain * tone, gain * tone


def _ring():
    # A softly excited brass rim. A close pair beats slowly across the field
    # while the shorter, inharmonic upper modes recede into the room.
    for i in range(_TAIL):
        t = i / SAMPLE_RATE
        phase = tau * t
        gain = _fade(t / 0.029) * _fade((_TAIL - i) / (0.26 * SAMPLE_RATE))
        rim = 0.046 * sin(493.88 * phase) * exp(-2.55 * t)
        shimmer = 0.029 * sin(495.35 * phase) * exp(-3.3 * t)
        edge = 0.026 * sin(744.2 * phase) * exp(-3.7 * t)
        glass = 0.018 * sin(1269 * phase) * exp(-6.5 * t)
        shell = 0.027 * sin(246.94 * phase) * exp(-3.4 * t)
        left = shell + rim + 0.3 * shimmer + 0.55 * edge + glass
        right = shell + 0.67 * rim + shimmer + edge + 0.4 * glass
        yield gain * left, gain * right


def _air():
    # Filter two independent streams of friction noise. Open the bandwidth as
    # the hand approaches, leave space for the strike, then let the air escape.
    random = Random(731).random
    left = right = soft_l = soft_r = low_l = low_r = 0.0
    for i in range(-_LEAD, _TAIL):
        t = i / SAMPLE_RATE
        if i < 0:
            approach = _fade((i + _LEAD) / (1.12 * SAMPLE_RATE)) * _fade(-t / 0.088)
            gain = 0.073 * approach
            cutoff = 0.06 + 0.14 * approach
        else:
            release = _fade(t / 0.17) * exp(-2.6 * t) * _fade((_TAIL - i) / (0.28 * SAMPLE_RATE))
            gain = 0.100 * release
            cutoff = 0.06 + 0.25 * release
        left += cutoff * (2 * random() - 1 - left)
        right += cutoff * (2 * random() - 1 - right)
        soft_l += cutoff * (left - soft_l)
        soft_r += cutoff * (right - soft_r)
        low_l += 0.023 * (soft_l - low_l)
        low_r += 0.023 * (soft_r - low_r)
        yield gain * (soft_l - low_l), gain * (soft_r - low_r)


@cache
def _score() -> dict[str, bytes]:
    """Cache only cue-relative PCM so retiming needs no resynthesis."""
    tracks = {}
    for name, start, voice in (
        ("click.wav", _LEAD, _click()),
        ("pulse.wav", _LEAD, _pulse()),
        ("ring.wav", _LEAD, _ring()),
        ("air.wav", 0, _air()),
    ):
        pcm = array("h", [0]) * (2 * (_LEAD + _TAIL))
        for i, (left, right) in enumerate(voice, start):
            pcm[2 * i] = round(32767 * left)
            pcm[2 * i + 1] = round(32767 * right)
        tracks[name] = pcm
    # Quantize before summing. Out-of-range samples raise OverflowError.
    tracks["mix.wav"] = array("h", map(sum, zip(*tracks.values(), strict=True)))
    # wave handles conversion between native sample order and little-endian WAV.
    return {name: pcm.tobytes() for name, pcm in tracks.items()}


def render_audio(folder: Path | str, cue_sample: int = 96_000) -> dict:
    """Write mix.wav and four editable stereo stems. Return JSON-safe relative names.

    The inclusive range 64000..112000 keeps both fades intact, even for
    sample-accurate edits between the 24 fps contact frames 32 and 56.
    """
    if type(cue_sample) is not int or not 64_000 <= cue_sample <= 112_000:
        raise ValueError("cue_sample must be an integer from 64000 through 112000")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    before = bytes(4 * (cue_sample - _LEAD))
    after = bytes(4 * (SAMPLES - cue_sample - _TAIL))
    tracks = _score()
    for name, pcm in tracks.items():
        with wave.open(str(folder / name), "wb") as out:
            out.setparams((2, 2, SAMPLE_RATE, SAMPLES, "NONE", "not compressed"))
            out.writeframes(before + pcm + after)
    return {
        "sample_rate": SAMPLE_RATE,
        "samples_per_channel": SAMPLES,
        "channels": 2,
        "bits_per_sample": 16,
        "cue_sample": cue_sample,
        "mix": "mix.wav",
        "stems": [name for name in tracks if name != "mix.wav"],
    }


def detect_cue(wav_path: Path | str) -> int:
    """Locate the isolated attack in a stereo 48 kHz PCM16 mix or dry stem.

    Measure first differences to suppress bass and search the entire waveform.
    Reject silence and sustained sounds without a distinct contact transient.
    """
    with wave.open(str(wav_path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (2, 2, SAMPLE_RATE):
            raise ValueError("expected 48 kHz stereo 16-bit PCM")
        pcm = array("h", wav.readframes(wav.getnframes()))
    mono = array("i", map(add, pcm[::2], pcm[1::2]))
    slope = array("i", map(abs, map(sub, mono[1:], mono)))
    peak = max(slope, default=0)
    if not peak:
        raise ValueError("no click in audio")
    center = slope.index(peak)
    radius = SAMPLE_RATE // 100  # 10 ms on either side of the sharpest edge
    start = max(0, center - radius)
    background = max(slope[:start] + slope[center + radius :], default=0)
    if peak < 4 * background:
        raise ValueError("no isolated click in audio")
    return 1 + next(i for i in range(start, center + 1) if slope[i] >= 0.25 * peak)
