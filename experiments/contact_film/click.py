"""Delay the single close-up strike in the 216-frame procedural effects cut."""

from collections.abc import Mapping
from numbers import Integral

import numpy as np

from . import foley

FRAMES = 216
FRAME = foley.FRAME
SHIFT = 2 * FRAME
CONTACTS = ("case", "latch", "spring", "skin")


def _warp_cam(pcm):
    """Retime a copy of the insert in place, from local frame 28 up to 46."""
    samples = np.arange(27 * FRAME, 45 * FRAME)
    f = 1 + samples / FRAME

    def smooth(a, b):
        u = np.clip((f - a) / (b - a), 0, 1)
        return u * u * (3 - 2 * u)

    # Keep the picture clock's arithmetic order even at half-LSB rounding ties.
    t = f - 2 * smooth(28, 35) * (1 - smooth(39, 46))
    source = (t - 1) * FRAME
    for channel in pcm.T:
        channel[samples] = np.rint(np.interp(source, samples, channel[samples]))


def delay(stems, macro):
    """Return independent stereo PCM16 stems and their exact sum, as in foley.render.

    Supply the original procedural stems with one isolated press on insert frame
    36. The one-based insert start stays fixed. Only the cam changes speed.
    """
    if (
        isinstance(macro, bool)
        or not isinstance(macro, Integral)
        or not 1 <= macro <= FRAMES - foley.INSERT + 1
    ):
        raise ValueError("expected a one-based start for a complete insert")
    if not isinstance(stems, Mapping) or stems.keys() != {"room", "cam", *CONTACTS}:
        raise ValueError("expected the six original foley stems")
    for pcm in stems.values():
        if (
            not isinstance(pcm, np.ndarray)
            or pcm.dtype != np.int16
            or pcm.shape != (FRAMES * FRAME, 2)
        ):
            raise ValueError("expected 216 frames of stereo PCM16")

    cut = (int(macro) - 1) * FRAME
    end = cut + foley.INSERT * FRAME
    hit = cut + foley.TRIP * FRAME
    cam = stems["cam"]
    if cam[:cut].any() or cam[end:].any() or not cam[cut:end].any():
        raise ValueError("expected cam motion confined to the insert")

    result = {name: pcm.copy() for name, pcm in stems.items()}
    for name in CONTACTS:
        pcm = stems[name]
        # The dry strike lasts six frames. Allow another for the last reflection.
        # The latch dies within two, so a second, overlapping cue also fails here.
        stop = hit + (2 if name == "latch" else 7) * FRAME
        if pcm[:hit].any() or not pcm[hit].any() or pcm[stop:end].any():
            raise ValueError("expected one isolated close-up strike on frame 36")
        # Move the whole impulse response rigidly, including the quiet tail.
        result[name][hit : hit + SHIFT] = 0
        result[name][hit + SHIFT : stop + SHIFT] = pcm[hit:stop]

    _warp_cam(result["cam"][cut:end])
    mix = np.zeros((FRAMES * FRAME, 2), dtype=np.int32)
    for pcm in result.values():
        mix += pcm
    return result, foley._pcm(mix)
