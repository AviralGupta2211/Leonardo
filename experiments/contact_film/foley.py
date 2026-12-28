"""Original mechanical effects. One-based picture cues, 48 kHz stereo at 24 fps."""

from operator import index

import numpy as np

RATE = 48_000
FRAME = RATE // 24
INSERT = 74
TRIP = 35  # Zero-based offset of the over-centre snap in movement.trip.
FADE = RATE // 100


def _grain(rng, size, fine, coarse):
    """Band of air or friction from two concentric averages of the same noise."""
    walk = np.cumsum(rng.standard_normal(size + coarse))
    left = (coarse - fine) // 2
    small = walk[left + fine : left + fine + size] - walk[left : left + size]
    large = walk[coarse:] - walk[:-coarse]
    return (small / fine - large / coarse) / np.sqrt(1 / fine - 1 / coarse)


def _air(size, seed):
    # Shared low room pressure and a more diffuse upper register.
    rng = np.random.default_rng(seed)
    mid = 0.00052 * _grain(rng, size, 92, 840) + 0.00025 * _grain(rng, size, 16, 130)
    side = 0.00026 * _grain(rng, size, 32, 194) + 0.00009 * _grain(rng, size, 5, 31)
    return np.column_stack((mid + side, mid - side))


def _room(size, cut):
    # Preserve every original sample on either side of the insert. Crossfade
    # inside its handles so there is no step in the low frequencies at either cut.
    extra = 0 if cut is None else INSERT * FRAME
    body = _air(size - extra, 705)
    ramp = np.sin(np.linspace(0, np.pi / 2, FADE))[:, None]
    if body.size:
        body[:FADE] *= ramp
        body[-FADE:] *= ramp[::-1]
    if cut is not None:
        bridge = _air(extra, 706)
        bridge[:FADE] *= ramp
        bridge[-FADE:] *= ramp[::-1]
        if 0 < cut < len(body):
            bridge[:FADE] += body[cut : cut + FADE] * ramp[::-1]
            bridge[-FADE:] += body[cut - FADE : cut] * ramp
        body = np.concatenate((body[:cut], bridge, body[cut:]))
    return body


def _ring(t, modes):
    """Impulse response of a part. Each mode has frequency, decay in ms and weight."""
    return sum(
        weight * np.sin(2 * np.pi * hz * t) * np.exp(-1000 * t / decay)
        for hz, decay, weight in modes
    )


def _contact(number, press, close, reverse):
    # Seed by action, so a trim or a change of direction keeps the other takes.
    rng = np.random.default_rng([194, number])
    t = (np.arange(RATE // 4) + 1) / RATE
    weight = rng.uniform(0.91, 1.07)
    heavy = close and reverse
    flex = t * rng.uniform(0.981, 1.018) * (0.86 if heavy else 1)

    # The pawl hits first. Small, irregular bounces go back through the same metal.
    bite = _ring(
        flex if press else flex * 1.16,
        ((1273, 6.1, 0.41), (2287, 3.6, 0.59), (3862, 2.1, 0.52), (6353, 0.8, 0.22)),
    )
    bite += 0.23 * _grain(rng, len(t), 3, 15) * np.exp(-t / 0.0018)
    bite *= 1 - np.exp(-t / 0.00012)
    latch = bite.copy()
    for delay, gain in ((rng.integers(33, 65), -0.29), (rng.integers(95, 153), 0.19)):
        latch[delay:] += gain * bite[:-delay]

    # The stop seats a few ms later. The finger damps the downstroke. On
    # return the lighter cap rings against its upper stop with less low end.
    case = _ring(flex, ((137, 20, 0.31), (297, 14, 0.56), (514, 10, 0.38), (936, 6, 0.19)))
    if not press:
        case = 0.55 * case + _ring(flex, ((752, 11, 0.43), (1567, 7, 0.24)))
    case *= 1 - np.exp(-t / 0.00018)
    seat = rng.integers(175, 358) if press else rng.integers(98, 185)
    case[seat:] += 0.63 * case[:-seat]
    latch[seat:] += (0.25 if press else 0.42) * bite[:-seat]

    # Two nearby spring modes briefly beat against one another after unloading.
    spring = _ring(flex, ((1831, 29, 0.64), (1889, 21, 0.41), (3127, 12, 0.33)))
    spring *= 1 - np.exp(-t / 0.0014)
    if not press:
        spring[seat:] += 0.47 * spring[:-seat]

    # An uneven fingertip slip and the much softer drag of the guide.
    slip = t / rng.uniform(0.013, 0.023)
    nap = _grain(rng, len(t), 17, 93) + 0.22 * _grain(rng, len(t), 4, 22)
    skin = nap * slip * np.exp(1 - slip) * (1 + 0.24 * _grain(rng, len(t), 255, 881))
    skin += 1.6 * _grain(rng, len(t), 41, 381) * np.exp(-t / 0.018)
    skin *= 1 - np.exp(-t / 0.001)

    # Round the hardest edges at the source. The mix has no shared dynamics,
    # so changing one action cannot duck the room or alter another action.
    latch_drive, case_drive = (1.55, 1.5) if press else (1.23, 1.05)
    if heavy:
        latch_drive, case_drive = 1.22, 1.96
    return {
        "latch": 0.39 * np.tanh(latch_drive * weight * latch),
        "case": 0.39 * np.tanh(case_drive * weight * case),
        "spring": spring * (0.108 if close else 0.055 if press else 0.082),
        "skin": skin * (0.008 if close else 0.019 if press else 0.013),
    }


def _cam(reverse):
    """Dry rubbing follows the slow wind, fast traverse and dying recoil."""
    rng = np.random.default_rng(718)
    f = 1 + np.arange(INSERT * FRAME) / FRAME

    def travel(a, b):
        u = np.clip((f - a) / (b - a), 0, 1)
        return 4 * u * (1 - u)

    fast = travel(29, 36)
    recoil = np.maximum(f - 36, 0)
    speed = 0.18 * travel(7, 29) + fast + 0.32 * recoil * np.exp(-0.63 * recoil)
    # A heavier back face bears on the spindle on the reverse turn.
    rub = _grain(rng, len(f), 33, 213)
    # Scan an irregular surface by distance travelled. As the cam accelerates,
    # its scratches crowd together and brighten without producing a pitched whine.
    surface = _grain(rng, len(f), 6, 40)
    distance = np.cumsum(speed)
    hiss = np.interp(distance, np.arange(len(f)), surface)
    grit = 1 + 0.30 * _grain(rng, len(f), 249, 1401)
    sweep = (0.032 * rub + 0.008 * hiss) if reverse else (0.020 * rub + 0.016 * hiss)
    pan = (1 if reverse else -1) * 0.16 * np.tanh((f - 32) / 4)
    return (sweep * speed * grit)[:, None] * np.column_stack((1 - pan, 1 + pan))


def _near(dry, pan):
    # Keep the direct wave in phase. A few short, dull, unequal returns
    # suggest a hard work surface and a small room around the close mic.
    stereo = dry[:, None] * np.array([1 - pan, 1 + pan])
    # Causal filtering preserves the first two reflected samples even when
    # the editor moves a strike all the way to frame one.
    dull = np.convolve(dry, [0.125, 0.25, 0.25, 0.25, 0.125])[: len(dry)]
    for delay, left, right in (
        (77, 0.15, 0),
        (130, 0, -0.13),
        (333, 0.087, -0.025),
        (421, -0.012, 0.079),
        (709, -0.041, 0.011),
        (905, 0.018, -0.030),
    ):
        stereo[delay:, 0] += left * dull[:-delay]
        stereo[delay:, 1] += right * dull[:-delay]
    return stereo


def _pcm(samples):
    if samples.min() < -32768 or samples.max() > 32767:
        raise ValueError("foley exceeds PCM headroom")
    return samples.astype(np.int16)


def render(count, cues, *, macro=None, reverse=False):
    """Render named stereo int16 stems and their exact integer sum.

    Each array has shape (count * 2000, 2). Supply (frame, "press" or
    "release") pairs in final edit order, starting the clock at frame one.
    The room, case, latch, spring and skin are separate. Setting macro to the
    first frame of a 74-frame insert adds a cam stem. Its first press at
    macro + 35 replaces the filmed strike. Reverse affects only this insert.
    """
    size = index(count) * FRAME
    cut = None if macro is None else (index(macro) - 1) * FRAME
    events = [((index(frame) - 1) * FRAME, kind) for frame, kind in cues]
    if size <= 0 or any(kind not in ("press", "release") for _, kind in events):
        raise ValueError("expected a positive duration and press/release cues")
    prev = -1
    for start, _ in events:
        if not prev < start < size:
            raise ValueError("cues must be ordered, one-based and within the cut")
        prev = start
    if cut is not None and (
        not 0 <= cut <= size - INSERT * FRAME
        or not events
        or events[0] != (cut + TRIP * FRAME, "press")
    ):
        raise ValueError("expected a full insert with the first press on its frame 36")

    stems = {}
    mix = np.zeros((size, 2), dtype=np.int32)

    def add(name, signal):
        stems[name] = _pcm(np.rint(signal * 32768))
        mix[:] += stems[name]

    add("room", _room(size, cut))
    if cut is not None:
        cam = np.zeros((size, 2))
        cam[cut : cut + INSERT * FRAME] = _cam(reverse)
        add("cam", cam)
    pan = {"case": 0.025, "latch": 0.065, "spring": 0.09, "skin": -0.045}
    dry = {name: np.zeros(size) for name in pan}
    for i, (start, kind) in enumerate(events):
        parts = _contact(i, kind == "press", cut is not None and i == 0, reverse)
        for name, part in parts.items():
            dry[name][start : start + len(part)] += part[: size - start]
    # A contact on the last frame must still end quietly at the film boundary.
    tail = np.linspace(1, 0, FADE)[:, None]
    for name, track in dry.items():
        signal = _near(track, pan[name])
        signal[-FADE:] *= tail
        add(name, signal)
    return stems, _pcm(mix)
