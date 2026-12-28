"""Measure contact and stereo sync in the two trusted local match-cut exports.

Frames are one-based, samples zero-based per channel. Live brackets and the
pin trace use source frames. Cues and sample offsets use the delivered clock.
The photographed blade and pins resolve exposures, not sub-frame contact times.
"""

import struct
import wave
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from ..contact_film import cut, evaluate, foley, observe, sync
from ..contact_film.plate import need
from ..iris import delivery
from . import direct


def _gap(green):
    """Track the upper jaw vertically, then look between the two dark pads.

    This fixed crop is specific to the documented HD switch. Three strips
    must show the same narrow bright opening. A lost landmark is not closure.
    """
    jaw = green[518:565, 1110:1190].mean(axis=1)
    fall = jaw[:-10] - jaw[10:]
    if fall.max() < 30:
        return None
    y = 523 + int(fall.argmax())
    rows = green[y : y + 48, 1142:1160].reshape(16, 3, 3, 6).mean(axis=(1, 3))
    centre = rows[7:12]
    peak = centre.max(axis=0)
    contrast = peak - np.maximum(rows[2:6].min(axis=0), rows[12:].min(axis=0))
    if contrast.min() >= 36 and np.ptp(centre.argmax(axis=0)) <= 1:
        state = "open"
    elif contrast.max() <= 15 and np.median(peak) < 80:
        state = "closed"
    else:
        return None
    return {"state": state, "jaw": y, "contrast": contrast.tolist(), "profile": rows[2:].tolist()}


def _moving_slot(closed, opened):
    """An exposure change cannot turn a weak highlight into evidence of travel."""
    # These strips have already been registered to each exposure's upper jaw.
    # Fit independent, non-negative gains plus arbitrary offsets in each one.
    x, y = (np.asarray(s["profile"]) for s in (closed, opened))
    x, y = x - x.mean(axis=0), y - y.mean(axis=0)
    scale = np.maximum(0, (x * y).sum(axis=0)) / np.maximum(1e-12, (x**2).sum(axis=0))
    residual = np.mean((y - x * scale) ** 2, axis=0)
    need(np.all(residual > np.maximum(6**2, 0.36 * (y**2).mean(axis=0))), "stationary pin gap")


def _blend(a, middle, b, fraction):
    """Require a spatial mixture, rejecting an affine exposure change alone."""
    need(0.15 < fraction < 0.85 and abs(fraction - 0.5) >= 0.04, "ambiguous blur")
    for cols in (slice(0, 45), slice(45, 90)):
        first, now, last = (v[:, cols].astype(float) for v in (a, middle, b))
        delta = last - first
        error = np.mean((now - first - fraction * delta) ** 2)
        need(error <= 0.15**2 * np.mean(delta**2), "inconsistent blur residual")
        for endpoint in (first, last):
            # If changing contrast and brightness at a stationary edge explains
            # this strip about as well, we cannot reliably time the movement.
            x, y = endpoint - endpoint.mean(), now - now.mean()
            fit = x * (np.sum(x * y) / max(1.0, np.sum(x**2)))
            need(np.mean((y - fit) ** 2) > max(25, 4 * error), "stationary edge")


def _contacts(live, gaps):
    """Measure the visible live frames in source order, retaining gaps and blur.

    evaluate.impacts requires all 142 exposures. Here the end is trimmed and
    After also omits the middle of the hold. Never date a jump across that cut.
    """
    resolved = [f for f, (span, _) in live.items() if span is not None]
    need(resolved and resolved[0] == 1 and resolved[-1] == direct.LAST, "missing live endpoints")
    events = []
    for left, right in pairwise(resolved):
        before, a = live[left]
        after, b = live[right]
        change = float(after - before)
        if left + 1 not in live:
            need(
                (left, right) == (direct.FIRST - 1, direct.SECOND) and abs(change) < 8,
                "unresolved hold across detail",
            )
            continue
        need(right - left <= 3, "long gap in blade trace")
        if abs(change) < 8:
            continue
        need(right - left <= 2, "uncertain contact across gap")
        delta = b.astype(float) - a
        need(np.mean(delta**2) > 25**2, "unsupported blade displacement")
        moment, fraction, pads = right, None, None
        if right - left == 2:
            # Camera recoil can invalidate a fixed-pixel blend. Prefer a
            # registered view of the physical gap when either end shows it.
            states = [gaps[i] for i in range(left, right + 1)]
            if any(item and item["state"] == "open" for item in states):
                initial, final = ("closed", "open") if change > 0 else ("open", "closed")
                need(all(states), "missing pin gap")
                need((states[0]["state"], states[2]["state"]) == (initial, final), "pin gap")
                for closed in (s for s in states if s["state"] == "closed"):
                    for opened in (s for s in states if s["state"] == "open"):
                        _moving_slot(closed, opened)
                pads = [{k: v for k, v in s.items() if k != "profile"} for s in states]
                if states[1]["state"] == final:
                    moment = left + 1
            else:
                middle = live[left + 1][1]
                fraction = float(np.sum((middle.astype(float) - a) * delta) / np.sum(delta**2))
                _blend(a, middle, b, fraction)
                if fraction > 0.5:
                    moment = left + 1
        events.append(
            {
                "frame": moment,
                "kind": "press" if change < 0 else "release",
                "edge_delta_px": change,
                "bracket": [left, right],
                "blur_fraction": fraction,
                "pads": pads,
            }
        )
    return events


def _picture(path, version, timeline):
    live, angles, gaps = {}, {}, {}
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        need(cap.isOpened() and abs(cap.get(cv2.CAP_PROP_FPS) - 24) < 1e-8, "picture clock")
        for name, frame in timeline:
            ok, image = cap.read()
            need(ok and image.shape == (1080, 1920, 3) and image.dtype == np.uint8, "native frame")
            if name == "Live":
                span = observe._contact_span(image[:, :, ::-1])
                live[frame] = (span, image[545:621, 1060:1150, 1].copy())
                gaps[frame] = _gap(image[:, :, 1])
            elif version == "Before" and 26 <= frame <= 43:
                angles[frame] = evaluate.phase(frame, image)
        need(not cap.read()[0], "extra picture frames")
    finally:
        cap.release()

    events = _contacts(live, gaps)
    measured = [(row["frame"], row["kind"]) for row in events]
    expected = direct.cues(version, measured)  # also checks all six live transitions
    placement = {source: i for i, source in enumerate(timeline, 1)}
    cues = [(placement["Live", f], kind) for f, kind in measured]
    snap = None
    if version == "Before":
        # The return confirms the changed live state. Only the visible pin
        # arrival within the insert can time the first click.
        need(events[0]["bracket"] == [direct.BEFORE - 1, direct.BEFORE], "unclear return")
        snap = evaluate.snap(angles, 1)
        cues[0] = (placement["Detail", snap["frame"]], "press")
    need(cues == expected, "visible snap disagrees with edit")
    return {
        "live": events,
        "missing_spans": [f for f, (span, _) in live.items() if span is None],
        "studio": snap,
        "cues": [list(cue) for cue in cues],
    }


def _sound(mix, decoded, cues):
    """Use #260's measurements directly on this cut's native sample clock."""
    reference = mix.astype(float)
    signal = decoded.astype(float)
    starts = [(frame - 1) * sync.FRAME for frame, _ in cues]
    original = sync._onsets(reference)
    need(original == starts, "mix attacks disagree with picture")
    # Scan every sample of each channel separately. AAC pre-echo can move
    # these coarse edges. Only the signed waveform match decides exact lag.
    edges = {}
    for i, channel in enumerate(sync.CHANNELS):
        found = sync._onsets(signal[:, i : i + 1])
        need(len(found) == len(starts), f"{channel} attack count")
        need(
            all(abs(t - s) <= sync.RADIUS for t, s in zip(found, starts, strict=True)),
            f"{channel} unscheduled attack",
        )
        edges[channel] = found
    candidates = sorted(set(edges["left"] + edges["right"]))
    attacks = []
    for i, (frame, kind) in enumerate(cues):
        row = sync._attack(reference, signal, starts[i], original[i], candidates, kind)
        need(not row["errors"], f"{kind} at frame {frame}: {', '.join(row['errors'])}")
        attacks.append(row)
    residual = sync._residual(reference, signal)
    need(not any(residual["failed_blocks_per_channel"]), "local waveform error")
    offsets = {key: [row[key]["offset_samples"] for row in attacks] for key in sync.CHANNELS}
    return {
        "pass": True,
        "reference_onsets": original,
        "decoded_onsets": edges,
        "attack_offsets_samples": offsets,
        "drift_samples": {key: values[-1] - values[0] for key, values in offsets.items()},
        "attacks": attacks,
        "residual": residual,
    }


def check(root: Path, version: str) -> dict:
    """Return JSON-ready measurements or raise ValueError on any failed gate.

    Use the same local FFmpeg/ffprobe build and export profiles as iris.delivery.
    Read both movies anew, including edit lists, track clocks and frame PTS.
    """
    timeline = direct.edit(version)
    count = len(timeline)
    samples = count * sync.FRAME
    files = {}
    path = root / "Audio" / "Mix.wav"
    try:
        mix = cut.pcm(path, samples).reshape(-1, 2)
        for name in ("Master.mov", "Review.mp4"):
            path = root / "Delivery" / name
            delivery._file(path)
            _, _, probed = delivery._probe(path, count, (1920, 1080))
            picture = _picture(path, version, timeline)
            decoded, pad = evaluate.audio(path, samples)
            need(probed == samples + pad, "inconsistent decoded length")
            if name == "Master.mov":
                need(pad == 0 and np.array_equal(decoded, mix), "master differs from mix")
                # Even a shared one-sample displacement, swap or extra sound
                # in the mix and both exports must fail. No cam in either cut.
                _, rendered = foley.render(count, picture["cues"])
                need(np.array_equal(rendered, mix), "mix differs from visible contact render")
            else:
                need(pad in (0, -samples % 1024), "unexpected AAC padding")
            files[name] = {
                "picture": picture,
                "sound": _sound(mix, decoded, picture["cues"]),
                "decoded_samples": probed,
                "trailing_samples": pad,
            }
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
    except (OSError, EOFError, wave.Error, struct.error, cv2.error, KeyError) as exc:
        raise ValueError(f"{path.name}: invalid or unreadable delivery") from exc
    return {
        "pass": True,
        "version": version,
        "frames": count,
        "sample_rate": foley.RATE,
        "samples_per_channel": samples,
        "files": files,
    }
