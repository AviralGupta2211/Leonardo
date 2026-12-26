"""The little tank engine in Signal 2. Three stereo stems for the 33 second cut.

The camera jumps up the line several times. Keep one turning crank across the cuts, but
change how much of the stack, undercarriage and reflected sound reaches the listener.
All times are seconds from the first frame, including the four quiet seconds inside.
"""

from __future__ import annotations

import numpy as np

RATE = 48000
SAMPLES = 33 * RATE
PEAK = .74
TURN = 2 * np.pi
BRAKE, LOCK, STOP = 22.5, 22.75, 28.0


def _time(start, end):
    return np.arange(round(start * RATE), round(end * RATE)) / RATE


def _curve(t, *points):
    times, values = zip(*points)
    return np.interp(t, times, values)


def _rise(t, start, end):
    u = np.clip((t - start) / (end - start), 0, 1)
    return u * u * (3 - 2 * u)


def _wander(rng, n, rate):
    """Irregular changes in pressure, contact or load, with knots per second given by rate."""
    x = np.arange(int(n * rate / RATE) + 2) * (RATE / rate)
    return np.interp(np.arange(n), x, rng.uniform(-1, 1, len(x)))


def _noise(rng, n, low, high):
    """A fresh band of turbulent air or steel roughness. Taper both edges in frequency."""
    first, last = round(low * n / RATE), round(high * n / RATE)
    spectrum = np.zeros(last, np.complex64)
    size = last - first
    bins = rng.standard_normal(size) + 1j * rng.standard_normal(size)
    spectrum[first:] = bins * np.hanning(size)
    wave = np.fft.irfft(spectrum, n)
    return wave / wave.std()


def _speed(t):
    # Local speeds in film.js, joined through the camera changes. The wheels lock a quarter
    # second into "wheels", but the mass of the train keeps moving over the rail joints.
    return _curve(t, (5, 16), (6, 17), (8, 17), (12, 12), (14, 12), (15, 17), (16.5, 17),
                  (16.75, 14), (18.5, 13), (20.8, 12.4), (21.1, 15), (22.25, 15),
                  (BRAKE, 7.4), (23.95, 6.17), (24, 6.6), (25.95, 4.2), (26, 3.5),
                  (27.45, 1.75), (STOP, 0))


def _motion():
    """Running metres along the cut, shared by the cylinders, axles and sliding wheels."""
    t = np.arange(5 * 200, int(STOP * 200) + 1) / 200
    speed = _speed(t)
    return t, np.r_[0, np.cumsum(speed[1:] + speed[:-1]) / 400]


def _near(t):
    # The two closest views before braking are the low trackside shot and the cab.
    return _curve(t, (5, 0), (6.1, .10), (7.9, .18), (8.15, .11), (10.4, .08),
                  (12, .16), (14.9, .26), (15.08, .54), (16.45, 1), (16.7, .32),
                  (18.42, .54), (18.7, .37), (20.9, .68), (21.12, .95), (22.35, .86),
                  (22.7, .96), (23.45, 1), (24.12, .58), (25.9, .82), (26.12, .59), (28, .53))


def _pan(t):
    # Travelling to screen right. Head-on from the bridge, then across us at the brink.
    return _curve(t, (4.4, -.44), (6.5, -.12), (7.9, -.05), (8.2, -.39), (14.9, -.44),
                  (15.12, -.52), (16.1, -.12), (16.49, .48), (16.75, -.09), (18.45, 0),
                  (18.75, -.42), (20.94, -.30), (21.1, .16), (22.4, .14), (22.59, -.43),
                  (23.85, .49), (24.14, -.06), (25.96, 0), (26.15, -.24), (28, .10),
                  (29.12, -.16))


def _place(out, at, mono, pan):
    part = out[round(at * RATE):][:len(mono)]
    part[:, 0] += mono * np.sqrt(1 - pan)
    part[:, 1] += mono * np.sqrt(1 + pan)


def _average(x, width):
    total = np.empty(len(x) + 1, np.float64)
    total[0] = 0
    np.cumsum(x, out=total[1:], dtype=np.float64)
    total[width:] -= total[:-width]
    return (total[1:] / width).astype(np.float32)


def _finish(out):
    """Keep the direct sound in phase. Short, dark returns differ by less than 0.5 ms per ear."""
    mono = _average(out.mean(axis=1), 9)
    for side, delays in enumerate(((361, 1019, 2162), (377, 998, 2175))):
        channel = out[:, side]
        for lag, gain in zip(delays, (.17, .11, .07)):
            channel[lag:] += gain * mono[:-lag]
        channel -= _average(channel, 1200)  # lose the slow pressure offset of the exhaust
    # Round just the hardest peaks. One gain for both channels preserves the moving image.
    out /= np.max(np.abs(out))
    np.tanh(1.32 * out, out=out)
    out *= PEAK / np.max(np.abs(out))
    return out


def _whistle(out, rng, start, length, strength):
    """A single steam bell catching, holding under uneven pressure, then blowing out."""
    t = _time(0, length)
    n = len(t)
    valve = _rise(t, 0, .15) * (1 - _rise(t, length - .36, length))
    pressure = valve * (1 + .12 * _wander(rng, n, 7))
    # The keeper runs into the oncoming sound until he stands his ground in "swing".
    film = t + start
    closing = _speed(film) + _curve(film, (11, 0), (12, 4.9), (18.4, 4.9), (18.6, 0))
    hz = 355 + 21 * pressure + 6 * _wander(rng, n, 23) + 12 * _wander(rng, n, 125)
    hz *= 343 / (343 - closing)
    phase = np.cumsum(hz) * (TURN / RATE)
    lip = np.sin(phase + .23 * np.sin(2.01 * phase))
    lip += .41 * np.sin(2.013 * phase) + .25 * np.sin(3.09 * phase + .8)
    # Air arrives before the bell speaks. At the end the pitch dissolves back into air.
    jet = .27 * _noise(rng, n, 190, 720) + .14 * _noise(rng, n, 780, 3200)
    call = np.sqrt(valve) * jet + pressure * _rise(pressure, .31, .82) * lip
    call *= strength * (.78 + .56 * _near(film))
    _place(out, start, call, _pan(film))
    # A faint answer off the hillside is easier to hear on the first, distant call.
    _place(out, start + .183, .19 * _average(call, 31), .34)


def _engine(rng, clock, metres):
    out = np.zeros((SAMPLES, 2), np.float32)
    _whistle(out, rng, 4.46, 1.94, .20)
    _whistle(out, rng, 16.95, 3.72, .37)

    # Two double-acting cylinders, four uneven exhausts per turn of a 55 cm radius driver.
    t = _time(5, 23)
    puffs = np.zeros_like(t)
    spray = np.zeros_like(t)
    stack = np.zeros_like(t)
    quarter = TURN * .55 / 4
    age = _time(0, .135)
    tail = 1 - _rise(age, .11, .135)
    for i, x in enumerate(np.arange(.31, metres[-1], quarter)):
        at = np.interp(x + rng.uniform(-.018, .018), metres, clock)
        if at >= LOCK:
            break
        start = round((at - 5) * RATE)
        part = slice(start, start + len(age))
        push = (1.13, .35, .77, .42)[i % 4] * rng.uniform(.82, 1.18)
        release = rng.uniform(.014, .024)
        burst = push * (1 - np.exp(-age / .0016)) * np.exp(-age / release) * tail
        puffs[part] += burst
        # The jet opens out just behind the pressure front. One valve leaks on the back stroke.
        vent = _rise(age, .002, .009) * np.exp(-age / (1.52 * release)) * tail
        spray[part] += (push + (.22 if i % 4 == 2 else 0)) * vent
        # The pressure front excites the short stack and the hollow smokebox.
        phase = TURN * age * (rng.uniform(90, 99) - 22 * _rise(age, 0, .04))
        stack[part] += burst * (.99 * np.sin(phase) + .42 * np.sin(2.27 * phase))
    near = _near(t)
    air = .80 * _noise(rng, len(t), 370, 1620) + near * .66 * _noise(rng, len(t), 870, 3850)
    air += near ** 2 * .33 * _noise(rng, len(t), 2600, 7700)
    exhaust = stack + (.058 + puffs) * _noise(rng, len(t), 82, 515)
    exhaust += (.035 + spray) * (.23 + near) * air + .20 * _noise(rng, len(t), 29, 140)
    _place(out, 5, exhaust * near * (1 - _rise(t, 22.24, LOCK)), _pan(t))

    # Steam hangs over the gap after the last movement. The cut to inside closes off its top.
    t = _time(27.5, 33)
    outside = 1 - _rise(t, 28.93, 29.09)
    sigh = .63 * _noise(rng, len(t), 115, 680) + outside * _noise(rng, len(t), 600, 3600)
    pressure = _curve(t, (27.5, 0), (27.98, .07), (28.23, .26), (28.9, .15), (29.08, .045),
                      (31, .017), (32.89, 0))
    _place(out, 27.5, sigh * pressure * (1 + .17 * _wander(rng, len(t), 12)), _pan(t))
    return _finish(out)


def _joints(out, rng, clock, metres):
    """As each axle crosses a rail end the wheel strikes steel, then the sleeper answers."""
    # Axle centres measured back from the buffers in signal/film.js, with lighter trucks
    # and progressively more distant carriage bogies. The two rails meet slightly out of line.
    axles = [(1.5, .51), (2.9, 1), (4.35, .54), (5.8, .86)]
    for centre, weight in ((14.8, .48), (25.1, .24)):
        axles.extend((centre + offset, weight) for offset in (-3.6, -2.5, 2.5, 3.6))
    age = _time(0, .155)
    bite = _rise(age, 0, .00038)
    wood = _rise(age, .003, .005) * np.exp(-age / .018) * np.sin(TURN * 106 * age)
    edge = bite * np.exp(-age / .0041)
    for side in (-1, 1):
        # Leave a little beating between the two long, slightly different steel rails.
        phase = TURN * age * (1 + side * .017)
        knock = bite * np.exp(-age / .010) * np.sin(232 * phase)
        ring = bite * (.44 * np.sin(785 * phase) + .32 * np.sin(1843 * phase))
        ring *= np.exp(-age / .016)
        tick = edge * (.54 * np.sin(2437 * phase) + .39 * np.sin(3517 * phase))
        for joint in np.arange(-24, metres[-1], 12.0):
            x = joint + side * rng.uniform(.054, .134)
            hard = rng.uniform(.61, 1.08) * (1 + .24 * side)
            for offset, weight in axles:
                if not 0 < x + offset < metres[-1]:
                    continue
                at = np.interp(x + offset, metres, clock)
                near = _near(at)
                pan = _pan(at) + side * .17 - .008 * offset
                hit = rng.uniform(.71, 1.28) * knock + rng.uniform(.62, 1.24) * wood
                hit += near * (rng.uniform(.58, 1.36) * ring + rng.uniform(.52, 1.4) * tick)
                grit = np.convolve(rng.standard_normal(len(age)), [.1, .2, .4, .2, .1], "same")
                hit += (.15 + near) * 1.78 * edge * grit
                _place(out, at, weight * hard * hit, pan)


def _clatter(rng, clock, metres):
    out = np.zeros((SAMPLES, 2), np.float32)
    _joints(out, rng, clock, metres)
    t = _time(5, 28.25)
    x = np.interp(t, clock, metres)
    near = _near(t)
    # Underneath the joint hits, individual wheel roughness and the short sleeper spacing
    # modulate a continuous rumble. The rods fall quiet when the driving wheels lock.
    rolling = 1 - _rise(t, BRAKE, LOCK)
    bearings = 1 + .18 * np.sin(x / .38) + .16 * rolling * np.sin(x / .55)
    bed = .15 * bearings * _noise(rng, len(t), 27, 148)
    grain = 1 + .23 * np.sin(TURN * x / .64) + .31 * _wander(rng, len(t), 38)
    bed += grain * (.076 * _noise(rng, len(t), 134, 570)
                    + .053 * near * _noise(rng, len(t), 760, 3500))
    _place(out, 5, bed, _pan(t) - .1)
    weight = near * np.sqrt(_speed(t) / 16) * (1 - _rise(t, 27.8, STOP))
    out[5 * RATE:][:len(t)] *= weight[:, None]
    return _finish(out)


def _brakes(rng, clock, metres):
    out = np.zeros((SAMPLES, 2), np.float32)
    t = _time(BRAKE, 28.25)
    n = len(t)
    pan = _pan(t)
    # A sharp valve opening, then a much wider cloud from the cylinders at lock.
    hiss = _curve(t, (BRAKE, 0), (22.516, .83), (22.63, .39), (LOCK, .61),
                  (23.06, .44), (23.61, .18), (23.76, .26), (24.33, .08), (25.3, 0))
    jet = .48 * _noise(rng, n, 670, 2950) + .37 * _noise(rng, n, 2100, 9800)
    jet += .29 * _noise(rng, n, 120, 760)
    _place(out, BRAKE, hiss * jet * (1 + .24 * _wander(rng, n, 64)), pan - .19)

    # Locked steel skidding on wet rail. Bursts of grip and release get farther apart in
    # time as the speed falls. Keep the scrape irregular even in the last half metre.
    speed = _speed(t) / 7.4
    metres_left = metres[-1] - np.interp(t, clock, metres)
    slip = TURN * metres_left / .117 + 2.7 * _wander(rng, n, 21)
    chatter = 1 + .21 * np.sin(slip) + .13 * np.sin(2.18 * slip) + .32 * _wander(rng, n, 87)
    load = _rise(t, 22.54, LOCK) * _near(t) * speed ** .29 * (1 - _rise(t, 27.83, STOP))
    rough = .23 * _noise(rng, n, 109, 470) + .23 * _noise(rng, n, 410, 2250)
    rough += .17 * speed * _noise(rng, n, 1650, 7900)
    _place(out, BRAKE, load * chatter * rough, pan)

    # Wheel and rail flex in several unrelated modes. Under load each one grabs, chatters
    # and drops out independently. The upper modes lose their drive first as the slide dies.
    for hz, strength, side in ((351, .24, .16), (793, .27, -.21), (1391, .45, .22),
                               (2133, .36, -.16), (3221, .38, .11), (4877, .20, -.25)):
        grip = _wander(rng, n, rng.uniform(5, 13))
        pitch = 1 + .018 * grip + .011 * _wander(rng, n, 96) + .025 * speed
        phase = np.cumsum(pitch) * (TURN * hz / RATE)
        scrape = np.sin(phase + .46 * np.sin(slip) + .49 * _wander(rng, n, 970))
        # Two wheels on the same axle sing out of true as the load transfers.
        scrape += .34 * np.sin(phase * 1.014 + .28 * np.sin(2 * slip))
        drive = (.18 + _rise(grip, -.73, .16)) * (.71 + .26 * _wander(rng, n, 43))
        drive *= speed ** (hz / 4100) if hz > 1000 else 1.6 - speed
        _place(out, BRAKE, load * strength * chatter * drive * scrape, pan + side)
    return _finish(out)


def render() -> dict[str, np.ndarray]:
    """Render three independent 48 kHz float32 stereo stems, each peaking at 0.74."""
    clock, metres = _motion()
    return {
        "engine": _engine(np.random.default_rng(19101), clock, metres),
        "brakes": _brakes(np.random.default_rng(19102), clock, metres),
        "clatter": _clatter(np.random.default_rng(19103), clock, metres),
    }
