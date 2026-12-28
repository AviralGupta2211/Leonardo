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


def _contacts(live):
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
        moment, fraction = right, None
        if right - left == 2:
            # Project the unresolved exposure onto the observed green-channel
            # change. A nearly equal blend cannot select an exposure reliably.
            middle = live[left + 1][1].astype(float) - a
            fraction = float(np.sum(middle * delta) / np.sum(delta**2))
            need(0.15 < fraction < 0.85 and abs(fraction - 0.5) >= 0.04, "ambiguous blur")
            if fraction > 0.5:
                moment = left + 1
        events.append(
            {
                "frame": moment,
                "kind": "press" if change < 0 else "release",
                "edge_delta_px": change,
                "bracket": [left, right],
                "blur_fraction": fraction,
            }
        )
    return events


def _picture(path, version, timeline):
    live, angles = {}, {}
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        need(cap.isOpened() and abs(cap.get(cv2.CAP_PROP_FPS) - 24) < 1e-8, "picture clock")
        for name, frame in timeline:
            ok, image = cap.read()
            need(ok and image.shape == (1080, 1920, 3) and image.dtype == np.uint8, "native frame")
            if name == "Live":
                span = observe._contact_span(image[:, :, ::-1])
                live[frame] = (span, image[545:621, 1060:1150, 1].copy())
            elif version == "Before" and 26 <= frame <= 43:
                angles[frame] = evaluate.phase(frame, image)
        need(not cap.read()[0], "extra picture frames")
    finally:
        cap.release()

    events = _contacts(live)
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
