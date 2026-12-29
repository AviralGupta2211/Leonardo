"""When and where everything moves. Plain numbers, shared by picture, spray and sound.

One scene unit is 100 mm. Frame 1 starts at sample 0. Frames may be fractions.
"""

from itertools import pairwise

import numpy as np


def ease(x):
    """From 0 to 1 with no speed and no force at either end."""
    x = np.clip(x, 0.0, 1.0)
    return x * x * x * (10 + x * (6 * x - 15))


def keyed(keys, frame):
    """Values given as [frame, value], joined by eased moves."""
    if frame <= keys[0][0]:
        return np.array(keys[0][1], float)
    for (a, p), (b, q) in pairwise(keys):
        if frame <= b:
            t = ease((frame - a) / (b - a))
            return np.array(p, float) * (1 - t) + np.array(q, float) * t
    return np.array(keys[-1][1], float)


def curve(points, t):
    """A smooth line through all points, t from 0 to 1 at even steps of length."""
    p = np.array(points, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        s = np.linspace(0, 1, 40, endpoint=False)[:, None]
        out.append(
            0.5 * (2 * b + (c - a) * s + (2 * a - 5 * b + 4 * c - d) * s**2)
            + 0.5 * (3 * b - a - 3 * c + d) * s**3
        )
    line = np.vstack([*out, p[-2:-1]])
    way = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    return np.array([np.interp(t * way[-1], way, line[:, i]) for i in range(3)])


def traveller(shot, frame):
    """Place and tilt of the part that is lifted off, crosses the glass and lands."""
    move = shot["traveller"]
    if "gravity" in move:
        return throw(move, frame), 0.0
    t = ease((frame - move["leaves"]) / (move["lands"] - move["leaves"]))
    # The last stretch sets down softly but still moving, so that the touch can be heard.
    tilt = np.radians(move["tilt"]) * np.sin(np.pi * t) ** 2
    return curve(move["path"], t), tilt


def throw(move, frame):
    """A part that jumps off, falls, bounces twice and rolls to a stop."""
    a, b = np.array(move["path"][0], float), np.array(move["path"][-1], float)
    g, fall = move["gravity"], move["lands"] - move["leaves"]
    t = frame - move["leaves"]
    if t <= 0:
        return a
    # Rolling friction slows the way along the table after the first touch.
    share = 0.72 * min(t / fall, 1) + 0.28 * (1 - np.exp(-max(t - fall, 0) / (0.39 * fall)))
    at = a + (b - a) * share
    rise = g * fall / 2 - (a[2] - b[2]) / fall
    if t <= fall:
        at[2] = a[2] + rise * t - g * t * t / 2
        return at
    at[2], t, up = b[2], t - fall, (g * fall - rise) * move["bounce"]
    while up > 0.02 * g:
        long = 2 * up / g
        if t < long:
            at[2] += up * t - g * t * t / 2
            break
        t, up = t - long, up * move["bounce"]
    return at


def touches(move):
    """Frame and force of every time a thrown part meets the table."""
    fall = move["lands"] - move["leaves"]
    rise = move["gravity"] * fall / 2 - (move["path"][0][2] - move["path"][-1][2]) / fall
    first = move["gravity"] * fall - rise
    out, t, up = [(move["lands"], 1.0)], move["lands"], first * move["bounce"]
    while up > 0.02 * move["gravity"]:
        t += 2 * up / move["gravity"]
        out.append((t, up / first))
        up *= move["bounce"]
    return out


def turn(shot, frame):
    return float(np.radians(keyed(shot["turn"], frame)))


def press(shot, frame):
    """How far the pump head is down, from 0 to 1."""
    return float(keyed(shot["press"]["keys"], frame)) if "press" in shot else 0.0


def landed(shot):
    """Frame at which the part comes to rest: the last thousandth of its way is not visible."""
    move = shot["traveller"]
    if "gravity" in move:
        return move["lands"]
    return move["leaves"] + (move["lands"] - move["leaves"]) * 0.93


def seconds(shot, frame):
    return (frame - 1) / shot["fps"]
