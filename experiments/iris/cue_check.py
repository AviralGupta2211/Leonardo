"""Measure the five IRIS attacks in both decoded exports, independently of the cue sheet.

Run python -m experiments.iris.cue_check Audio Screen/Cut/Delivery OUT.json.
This complements the delivery clock and whole-stream checks. It measures timing and
waveform agreement with the isolated stems. Confidence is the absolute normalized
correlation of first differences. Gain is the signed least-squares amplitude ratio.
Artistic quality is outside the scope of this check.
"""

import argparse
import json
import wave
from pathlib import Path

import numpy as np

from . import delivery

# Editorial targets are 1-based frames, independently fixed here. The WAVs supply
# shapes only. Neither a changed sound.json nor a shifted mix can move a target.
_CUES = (
    ("rotor", 71, "Focus.wav"),
    ("latch", 108, "Contacts.wav"),
    ("close", 168, "Contacts.wav"),
    ("open", 192, "Contacts.wav"),
    ("lock", 249, "Contacts.wav"),
)
_CODECS = {"Iris.mp4": "aac", "Master.mov": "pcm_s16le"}
_RATE = 48_000
_LENGTH = 720_000
_STEP = _RATE // 24
_WIDTH = 960  # 20 ms of attack
_FRONT = 48  # first millisecond
# Both project codecs preserve the exact peak sample. Allow AAC to smooth the
# leading edge more than the whole 20 ms attack. These limits are specific to IRIS.
_LIMITS = {
    "max_abs_offset_samples": 0,
    "min_stem_std_pcm16": 32,
    "min_confidence": 0.90,
    "gain_range": (0.80, 1.20),
    "front_gain_range": (0.70, 1.30),
    "duplicate_min_confidence": 0.50,
    "duplicate_min_abs_gain": 0.35,
    "peak_guard_samples": 24,
}


def _stereo(data):
    return np.frombuffer(data, "<i2").reshape(-1, 2).astype(np.float64)


def _stem(path):
    delivery._file(path)
    with wave.open(str(path), "rb") as source:
        if source.getparams()[:4] != (2, 2, _RATE, _LENGTH):
            raise ValueError("Expected 15 seconds of stereo PCM16 at 48 kHz")
        data = source.readframes(_LENGTH)
    if len(data) != _LENGTH * 4:
        raise ValueError("Truncated stem")
    return _stereo(data)


def _decode(path):
    """Check the native clock before decoding without resampling or downmixing."""
    delivery._file(path)
    codec = _CODECS[path.name]
    expected = {
        "codec_name": codec,
        "channels": 2,
        "sample_rate": str(_RATE),
        "time_base": "1/48000",
        "start_pts": 0,
        "duration_ts": _LENGTH,
    }
    source = delivery._input(path, "mov")
    probe = delivery._run(
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a",
        "-show_entries",
        "stream=" + ",".join(expected),
        "-of",
        "json",
        *source,
    )
    streams = json.loads(probe).get("streams", [])
    if len(streams) != 1 or any(streams[0].get(k) != v for k, v in expected.items()):
        raise ValueError(f"Expected one stereo {codec} track on the IRIS clock")
    data = delivery._ff(*source, "-map", "0:a:0", "-f", "s16le", "-")
    padding = len(data) // 4 - _LENGTH
    if len(data) % 4 or not 0 <= padding <= (1023 if codec == "aac" else 0):
        raise ValueError("Unexpected decoded sample count")
    return _stereo(data)[:_LENGTH], padding


def _channel(samples, subtract=()):
    """First differences emphasize the pin over the slower room and sliding sounds."""
    edges = np.diff(samples, prepend=0.0)
    # Remove only the five prescribed windows. A copy already present elsewhere
    # in a reference stem must remain visible in the decoded soundtrack.
    for start, stem in subtract:
        edges[start : start + _WIDTH] -= np.diff(stem[start : start + _WIDTH], prepend=0.0)
    sums = np.cumsum(np.r_[0.0, edges * edges])
    norms = np.sqrt(sums[_WIDTH:] - sums[:-_WIDTH])
    return edges, np.fft.rfft(edges), norms


def _correlate(channel, template):
    """Signed normalized match and least-squares gain at every valid sample."""
    edges, spectrum, norms = channel
    energy = template @ template
    # Circular correlation is linear on the valid prefix. Discard all wrapped lags.
    product = spectrum * np.fft.rfft(template, n=len(edges)).conj()
    dot = np.fft.irfft(product, n=len(edges))[: len(norms)]
    scores = np.divide(dot, norms * np.sqrt(energy), out=np.zeros_like(dot), where=norms > 0)
    return np.clip(scores, -1, 1), dot / energy


def _primary(channel, template, start):
    scores, gains = _correlate(channel, template)
    strengths = np.abs(scores)
    guard = _LIMITS["peak_guard_samples"]
    # Keep the original when a louder repeat elsewhere would win a global search.
    peak = start - guard + int(strengths[start - guard : start + guard + 1].argmax())
    if strengths[peak] < _LIMITS["min_confidence"]:
        peak = int(strengths.argmax())
    confidence = float(strengths[peak])
    found = confidence >= _LIMITS["min_confidence"]
    front = template[:_FRONT]
    edges, _, _ = channel
    front_gain = edges[peak : peak + _FRONT] @ front / (front @ front)
    return {
        "expected_correlation": float(scores[start]),
        "expected_gain": float(gains[start]),
        "peak_sample": peak if found else None,
        "offset_samples": peak - start if found else None,
        "confidence": confidence,
        "polarity": int(np.sign(scores[peak])) if found else 0,
        "gain": float(gains[peak]) if found else None,
        "front_gain": float(front_gain) if found else None,
    }


def _secondary(residual, template, start, peak):
    """Find an additional copy even if it overlaps a louder intended attack."""
    scores, gains = _correlate(residual, template)
    strengths = np.abs(scores)
    # Exclude the main lobe and the subtraction error of a displaced attack.
    guard = _LIMITS["peak_guard_samples"]
    for at in (start, peak):
        if at is not None:
            strengths[max(0, at - guard) : at + guard + 1] = 0
    strengths[np.abs(gains) < _LIMITS["duplicate_min_abs_gain"]] = 0
    second = int(strengths.argmax())
    return {
        "second_sample": second if strengths[second] else None,
        "second_confidence": float(strengths[second]),
        "second_gain": float(gains[second]) if strengths[second] else None,
    }


def _failures(row):
    if row["peak_sample"] is None:
        return ["missing or low confidence"]
    errors = []
    if abs(row["offset_samples"]) > _LIMITS["max_abs_offset_samples"]:
        errors.append("shifted")
    if row["polarity"] < 0:
        errors.append("inverted")
    for key in ("gain", "front_gain"):
        low, high = _LIMITS[key + "_range"]
        if not low <= row[key] * row["polarity"] <= high:
            errors.append(key)
    if row["second_confidence"] >= _LIMITS["duplicate_min_confidence"]:
        errors.append("duplicate")
    return errors


def _measure(channel, residual, stem, start):
    attack = stem[start : start + _WIDTH]
    if np.any(stem[start - _FRONT : start]) or not attack[0]:
        return {"ok": False, "errors": ["missing or mistimed stem onset"]}
    # Require structure in both the pressure front and the subsequent decay.
    if min(attack[:_FRONT].std(), attack[_FRONT:].std()) < _LIMITS["min_stem_std_pcm16"]:
        return {"ok": False, "errors": ["degenerate stem attack"]}
    template = np.diff(attack, prepend=0.0)
    row = _primary(channel, template, start)
    row.update(_secondary(residual, template, start, row["peak_sample"]))
    errors = _failures(row)
    return {"ok": not errors, "errors": errors, **row}


def _movie(path, stems):
    samples, padding = _decode(path)
    cues = {}
    for index, side in enumerate(("left", "right")):
        channel = _channel(samples[:, index])
        # Subtract only for the duplicate search. Primary timing, confidence and
        # polarity always come from the untouched decoded channel.
        windows = (
            ((frame - 1) * _STEP, stems[source][:, index])
            for _, frame, source in _CUES
            if source in stems
        )
        residual = _channel(samples[:, index], windows)
        for name, frame, source in _CUES:
            start = (frame - 1) * _STEP
            cue = cues.setdefault(name, {"frame": frame, "expected_sample": start, "stem": source})
            if source in stems:
                cue[side] = _measure(channel, residual, stems[source][:, index], start)
            else:
                cue[side] = {"ok": False, "errors": ["unavailable stem"]}
    return {
        "ok": all(c[side]["ok"] for c in cues.values() for side in ("left", "right")),
        "codec": _CODECS[path.name],
        "decoded_samples": len(samples) + padding,
        "padding_samples": padding,
        "cues": cues,
    }


def check(audio: Path, delivery_dir: Path) -> dict:
    """Retain evidence from the other stem, channel and export after any failed check."""
    stems = {}
    errors = {}
    for name in sorted({cue[2] for cue in _CUES}):
        try:
            stems[name] = _stem(audio / name)
        except (OSError, EOFError, wave.Error, ValueError, RuntimeError) as exc:
            errors[name] = str(exc) or type(exc).__name__
    files = {}
    for name in _CODECS:
        try:
            files[name] = _movie(delivery_dir / name, stems)
        except (OSError, ValueError) as exc:
            files[name] = {"ok": False, "error": str(exc)}
    return {
        "ok": not errors and all(movie["ok"] for movie in files.values()),
        "sample_rate": _RATE,
        "window_samples": _WIDTH,
        "front_samples": _FRONT,
        "limits": _LIMITS.copy(),
        "confidence_metric": "absolute normalized correlation of first differences",
        "duplicate_search": "decoded minus the five prescribed attack windows",
        "stem_errors": errors,
        "files": files,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("audio", "delivery", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        output = args.output.open("x", encoding="utf-8")
    except FileExistsError:
        parser.error("Evidence already exists. Choose a new output file.")
    with output as out:
        report = check(args.audio, args.delivery)
        json.dump(report, out, indent=2, allow_nan=False)
        out.write("\n")
    if not report["ok"]:
        raise SystemExit("IRIS cue check failed. See the JSON measurements.")


if __name__ == "__main__":
    main()
