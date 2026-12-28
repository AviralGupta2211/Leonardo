"""Check the switch mix on the final picture clock, independently of its generator.

The caller verifies the native stream rate, start time and padding, and supplies
picture cues independently of the audio. All sample positions are zero-based.
Positive offsets mean late. The measurements are specific to this type of click.
"""

import numpy as np

FRAME = 2000  # 48 kHz at 24 fps
WINDOW = 960  # 20 ms, including the stop and early reflections
FRONT = 48  # first millisecond
RADIUS = 128  # allow AAC to smear the edge when proposing candidates only
CHANNELS = ("left", "right")


def _validate(reference, decoded, cues):
    if (
        any(
            not isinstance(track, np.ndarray)
            or track.dtype != np.int16
            or track.shape not in ((142 * FRAME, 2), (216 * FRAME, 2))
            for track in (reference, decoded)
        )
        or reference.shape != decoded.shape
    ):
        raise ValueError("expected matching full-length 142 or 216 frame stereo PCM16 arrays")
    if len(cues) != 6:
        raise ValueError("expected six actions")
    previous = 0
    for i, (frame, kind) in enumerate(cues):
        if (
            isinstance(frame, bool)
            or not isinstance(frame, (int, np.integer))
            or not previous < frame <= len(reference) // FRAME
            or kind != ("press", "release")[i % 2]
        ):
            raise ValueError("expected ordered, one-based press/release pairs within the cut")
        previous = frame


def _onsets(track):
    """Scan *all* samples for new sharp edges, even in the reference.

    Compare the RMS of first differences in consecutive 64-sample windows.
    Requiring a sudden rise separates contacts from the moving cam, ringing
    and room. Keep the strongest edge of each burst, including at sample 0.
    """
    width = 64
    edges = np.diff(track, axis=0, prepend=0.0)
    power = np.mean(edges**2, axis=1)
    sums = np.cumsum(np.pad(power, (width + 1, width - 1)))
    level = np.sqrt((sums[width:] - sums[:-width]) / width)
    rise = level[width:] - 3 * level[:-width]
    hot = np.flatnonzero(rise > 350)
    if not len(hot):
        return []
    bursts = np.split(hot, np.flatnonzero(np.diff(hot) > RADIUS) + 1)
    return [int(b[np.argmax(rise[b])]) for b in bursts]


def _match(template, signal, center, radius):
    """Find the signed, energy-normalized waveform match at single-sample lags."""
    lo = max(0, center - radius)
    section = signal[lo : center + radius + WINDOW]
    if len(section) < WINDOW:
        return 0.0, None
    dots = np.correlate(section, template, mode="valid")
    sums = np.cumsum(np.r_[0.0, section**2])
    power = sums[WINDOW:] - sums[:-WINDOW]
    scores = dots / np.sqrt(np.maximum(1, power * (template @ template)))
    peak = int(np.argmax(abs(scores)))
    return float(scores[peak]), lo + peak


def _gain(x, y):
    return float((x @ y) / max(1, x @ x))


def _channel(reference, decoded, start, anchor, candidates):
    # Prefer the scheduled copy. A second, louder copy elsewhere is an error
    # in its own right and should not steal the time of the first.
    if anchor is None:
        return {"offset_samples": None, "lag_samples": None, "correlation": None, "errors": []}
    template = reference[anchor : anchor + WINDOW]
    score, sample = _match(template, decoded, start, RADIUS)
    if abs(score) < 0.90 or abs(sample - start) == RADIUS:
        score, sample = _match(template, decoded, start, FRAME)
    if abs(score) < 0.90:
        for center in candidates:
            trial, at = _match(template, decoded, center, RADIUS)
            if abs(trial) > abs(score):
                score, sample = trial, at
    if abs(score) < 0.90:
        return {
            "offset_samples": None,
            "lag_samples": None,
            "correlation": score,
            "errors": ["missing or low match"],
        }

    found = decoded[sample : sample + WINDOW]
    gain = _gain(template, found)
    front = _gain(template[:FRONT], found[:FRONT])
    errors = []
    if sample != start:
        errors.append("shifted")
    if score < 0:
        errors.append("inverted")
    if not 0.80 <= gain <= 1.20:
        errors.append("attack gain")
    if not 0.70 <= front <= 1.30:
        errors.append("front gain")
    return {
        "offset_samples": sample - start,
        "lag_samples": sample - anchor,
        "correlation": score,
        "gain": gain,
        "front_gain": front,
        "errors": errors,
    }


def _residual(reference, decoded):
    """Catch added or displaced sound even on a tail or during cam motion.

    Centre 400-sample blocks across frame boundaries so AAC pre-echo shares
    the allowance of its own transient. Keep a PCM16 floor for quiet blocks.
    """

    def levels(x):
        blocks = np.pad(x, ((200, 200), (0, 0))).reshape(-1, 400, 2)
        return np.sqrt(np.mean(blocks**2, axis=1))

    error = levels(decoded - reference)
    limit = 160 + 0.30 * levels(reference)
    block, channel = np.unravel_index(np.argmax(error / limit), error.shape)
    return {
        "failed_blocks_per_channel": np.sum(error > limit, axis=0).tolist(),
        "worst_start_sample": max(0, int(block) * 400 - 200),
        "channel": CHANNELS[channel],
        "rms_pcm16": float(error[block, channel]),
        "limit_pcm16": float(limit[block, channel]),
    }


def _attack(reference, decoded, start, onset, observed, kind):
    # The edge estimate can move a few samples with a very light release over
    # an earlier tail. Use the cue as the template origin in that case. A
    # larger shared error must stay visible even when PCM and AAC agree.
    errors = []
    offset = None if onset is None else onset - start
    anchor = onset
    if offset is None or onset + WINDOW > len(reference):
        errors.append("missing reference attack")
        anchor = None
    elif abs(offset) > 4:
        errors.append("mistimed reference attack")
    else:
        anchor = start
    row = {
        "frame": start // FRAME + 1,
        "kind": kind,
        "expected_sample": start,
        "reference_offset_samples": offset,
        "errors": errors,
    }
    for i, name in enumerate(CHANNELS):
        result = _channel(reference[:, i], decoded[:, i], start, anchor, observed)
        row[name] = result
        errors.extend(f"{name} {reason}" for reason in result["errors"])

    # Compare L-R only on a matched stereo pair. Missing or independently
    # delayed channels already failed, and cannot diagnose a channel swap.
    lag = row["left"]["offset_samples"]
    side = None
    if lag is not None and lag == row["right"]["offset_samples"]:
        ref = np.diff(reference[anchor : anchor + WINDOW], axis=1).ravel()
        out = np.diff(decoded[start + lag : start + lag + WINDOW], axis=1).ravel()
        side = float((ref @ out) / max(1, np.linalg.norm(ref) * np.linalg.norm(out)))
        if side < 0.50:
            errors.append("swapped or lost stereo")
    row["side_correlation"] = side
    return row


def check(reference, decoded, cues):
    """Compare trimmed stereo int16 arrays with six (frame, kind) picture cues.

    Supply three chronological press/release pairs. The directed cut's first
    cue must describe the visible snap inside the insert, in final-cut frames.
    Channel offsets are relative to picture, lags relative to the PCM template.
    The onset lists are coarse edge estimates, subject to AAC pre-echo.
    Malformed clocks or cue sheets raise ValueError. Audio failures return a
    JSON-compatible report, retaining measurements for the other actions.
    """
    _validate(reference, decoded, cues)
    reference = reference.astype(float)
    decoded = decoded.astype(float)
    expected = [(int(frame) - 1) * FRAME for frame, _ in cues]
    original = _onsets(reference)
    observed = _onsets(decoded)
    extra = [t for t in observed if all(abs(t - s) > RADIUS for s in expected)]
    residual = _residual(reference, decoded)
    errors = []
    if len(original) != len(expected):
        errors.append("reference attack count")
    if extra:
        errors.append("unscheduled decoded attacks")
    if any(residual["failed_blocks_per_channel"]):
        errors.append("local waveform error")

    attacks = []
    for i, start in enumerate(expected):
        if len(original) == len(expected):
            onset = original[i]
        else:
            onset = next((t for t in original if abs(t - start) <= RADIUS), None)
        row = _attack(reference, decoded, start, onset, observed, cues[i][1])
        attacks.append(row)
        if row["errors"]:
            errors.append(f"{row['kind']} at frame {row['frame']}")
    offsets = {name: [row[name]["offset_samples"] for row in attacks] for name in CHANNELS}
    return {
        "pass": not errors,
        "errors": errors,
        "frames": len(reference) // FRAME,
        "sample_rate": 48000,
        "reference_onsets": original,
        "decoded_onsets": observed,
        "unexpected_samples": extra,
        "attack_offsets_samples": offsets,
        "drift_samples": {
            name: v[-1] - v[0] if None not in (v[0], v[-1]) else None for name, v in offsets.items()
        },
        "attacks": attacks,
        "residual": residual,
    }
