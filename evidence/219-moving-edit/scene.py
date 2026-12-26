"""A synthetic shot that anybody can make: a gloved hand passes close to the lens in front of a brass movement.

Nothing in it is filmed or downloaded. A steel panel carries a toothed wheel that turns, slows down, strikes
and goes on. A polished rail below shows its reflection. The lamp swings and gets warmer. The camera
travels. Seconds later the hand has crossed and the wheel is seen again, further on by as much as it turned
while nobody could see it.

`recipe()` is all there is to direct. `layers()` says for one picture which layers it has, and for every
layer the numbers it depends on *at that moment*. previs/finish/layers.py draws and stacks them and never needs to
know what an edit was. Distances are in heights of the picture, times in frames of the film.
"""

from __future__ import annotations

import copy
import functools
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "previs/finish"))
from layers import Layer

FRAMES = 144
RECIPE = {
    "part": {"teeth": 24, "spokes": 6, "metal": [0.95, 0.66, 0.30], "turn": 0.030, "contact": 108},
    "hand": {"middle": 84, "half": 26, "colour": [0.020, 0.015, 0.013]},
    "lamp": {"from": 20, "to": 130, "angle": [-2.3, -0.75], "warm": [0.0, 0.8], "power": [1.0, 1.35]},
    "gloss": 0.55,  # how much the rail reflects
    "swap": None,  # another wheel from a frame on, such as {"at": 84, "teeth": 31, "spokes": 5}, behind the hand
    "views": {"wide": {"far": [3.1, 2.9], "x": [0.10, 0.02], "y": [-0.05, -0.02], "yaw": [0.10, 0.04]},
              "close": {"far": [1.62, 1.44], "x": [-0.10, 0.07], "y": [0.0, 0.03], "yaw": [-0.10, 0.09]}},
}
# The second scene. Its numbers were written down before anything was made faster, and nothing was tuned on it.
WITHHELD = {
    "part": {"teeth": 17, "spokes": 4, "metal": [0.72, 0.76, 0.80], "turn": -0.041, "contact": 101},
    "hand": {"middle": 79, "half": 21, "colour": [0.045, 0.012, 0.008]},
    "lamp": {"from": 8, "to": 118, "angle": [0.4, -1.9], "warm": [0.7, -0.2], "power": [1.25, 0.9]},
    "gloss": 0.8,
    "swap": None,
    "views": {"wide": {"far": [2.7, 3.0], "x": [-0.12, -0.02], "y": [0.03, -0.03], "yaw": [-0.12, 0.02]},
              "close": {"far": [1.50, 1.62], "x": [0.08, -0.09], "y": [0.02, 0.0], "yaw": [0.11, -0.07]}},
}
WHEEL, PINION = 0.20, 0.075  # radii
PLACE = {"wheel": (-0.05, -0.06), "pinion": (0.2255, -0.06)}
RAIL = (0.215, 0.315)  # from top to bottom
LENS = 1.55  # focal length


def recipe(base: dict = RECIPE, **changes) -> dict:
    """The directions of a scene with some of them changed, such as part__teeth=31."""
    out = copy.deepcopy(base)
    for name, value in changes.items():
        *path, last = name.split("__")
        at = functools.reduce(lambda d, k: d[k], path, out)
        if last not in at:
            raise ValueError(f"no such direction: {name}")
        at[last] = value
    return out


# ------------------------------------------------------------------------------------------------
# What there is at a moment
# ------------------------------------------------------------------------------------------------
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def angle(part: dict, t: float) -> float:
    """The wheel slows down before the contact, strikes, and swings on. It never waits for anybody to look."""
    late = t - part["contact"]
    drag = -5.0 * np.exp(-((late + 6) / 7) ** 2) if late < 0 else -5.0 * np.exp(-(6 / 7) ** 2) * np.exp(-late / 2.2)
    ring = 0.9 * np.exp(-late / 5) * np.sin(1.4 * late) if late >= 0 else 0.0
    return round(float(part["turn"] * (t + drag + ring)), 12)


def lamp(given: dict, t: float) -> dict:
    k = ease((t - given["from"]) / (given["to"] - given["from"]))
    return {key: round(given[key][0] * (1 - k) + given[key][1] * k, 12) for key in ("angle", "warm", "power")}


def hand_at(given: dict, t: float) -> tuple[float, float]:
    """Where the middle of the hand is, and how far it goes in a frame. Quick in, slow in the middle, quick out."""
    def x(at):
        u = (at - given["middle"]) / given["half"]
        return 0.30 * u + 2.0 * u ** 3
    return round(x(t), 12), round(x(t + 0.25) - x(t - 0.25), 12)


def track(view: dict, t: float, size: tuple[int, int], near: float = 0.0) -> np.ndarray:
    """From a plane of the scene, `near` closer to the camera than the panel, to pixels: what a tracker measures."""
    k = t / (FRAMES - 1)
    far, x, y, yaw = (view[key][0] * (1 - k) + view[key][1] * k for key in ("far", "x", "y", "yaw"))
    w, h = size
    c, s = np.cos(yaw), np.sin(yaw)
    lens = np.float64([[LENS * h, 0, w / 2], [0, LENS * h, h / 2], [0, 0, 1]])
    place = np.float64([[c, 0, -c * x - s * near], [0, 1, -y], [s, 0, far - s * x - near * c]])
    out = lens @ place
    return np.round(out / out[2, 2], 12)


# ------------------------------------------------------------------------------------------------
# Drawing. Each function gets the numbers of one moment and nothing else.
# ------------------------------------------------------------------------------------------------
def to_code(light: np.ndarray) -> np.ndarray:
    light = np.clip(light, 0, 1)
    return np.where(light <= 0.0031308, light * 12.92, 1.055 * np.power(light, 1 / 2.4, dtype=np.float32) - 0.055)


def bits(code: np.ndarray) -> np.ndarray:
    return np.uint8(np.clip(code * 255 + 0.5, 0, 255))


def smooth(d: np.ndarray, width: float) -> np.ndarray:
    """1 inside, 0 outside, over one pixel."""
    return np.clip(0.5 - d / width, 0, 1)


def grid(matrix: list, box: tuple) -> tuple[np.ndarray, np.ndarray]:
    """The place in the plane that each pixel of a box shows."""
    back = np.linalg.inv(np.float64(matrix))
    x = np.arange(box[0], box[2], dtype=np.float32) + 0.5
    y = (np.arange(box[1], box[3], dtype=np.float32) + 0.5)[:, None]
    under = np.float32(back[2, 0]) * x + np.float32(back[2, 1]) * y + np.float32(back[2, 2])
    return ((np.float32(back[0, 0]) * x + np.float32(back[0, 1]) * y + np.float32(back[0, 2])) / under,
            (np.float32(back[1, 0]) * x + np.float32(back[1, 1]) * y + np.float32(back[1, 2])) / under)


def light_colour(lit: dict) -> np.ndarray:
    return np.float32([1 + 0.22 * lit["warm"], 1, 1 - 0.32 * lit["warm"]]) * np.float32(lit["power"])


@functools.lru_cache(1)
def panel_texture() -> tuple[np.ndarray, np.ndarray]:
    """Brushed steel, scratched and stained, 3.6 by 2 heights at 900 pixels a height, and its slope."""
    rng, (h, w) = np.random.default_rng(77), (1800, 3240)
    brush = cv2.GaussianBlur(rng.standard_normal((h, w), np.float32), (0, 0), 26, sigmaY=0.7)
    stain = cv2.resize(rng.standard_normal((20, 36), np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    dust = cv2.GaussianBlur(rng.standard_normal((h, w), np.float32), (0, 0), 1.2)
    base = 0.105 * (1 + 0.16 * brush / brush.std() + 0.16 * stain + 0.05 * dust / dust.std())
    high = np.zeros((h, w), np.float32)
    for x in range(-4, 5):  # panel seams and screws
        for y in (-0.62, 0.52):
            at = (int((x * 0.4 + 1.8) * 900), int((y + 1.0) * 900))
            cv2.circle(high, at, 21, 5.0, -1, cv2.LINE_AA)
            cv2.line(high, (at[0] - 15, at[1] - 9), (at[0] + 15, at[1] + 9), 0.0, 5, cv2.LINE_AA)
    for y in (-0.52, 0.42):
        cv2.line(high, (0, int((y + 1) * 900)), (w, int((y + 1) * 900)), -4.0, 5, cv2.LINE_AA)
    for r in (0.25, 0.262):
        cv2.circle(high, (int((PLACE["wheel"][0] + 1.8) * 900), int((PLACE["wheel"][1] + 1) * 900)), int(r * 900), -2.0,
                   3, cv2.LINE_AA)
    high = cv2.GaussianBlur(high, (0, 0), 1.4)
    slope = np.stack([cv2.Sobel(high, cv2.CV_32F, 1, 0) / 8, cv2.Sobel(high, cv2.CV_32F, 0, 1) / 8], 2)
    return base.astype(np.float32), slope


def draw_panel(now: dict) -> np.ndarray:
    base, slope = panel_texture()
    w, h = now["size"]
    into = np.float64(now["track"]) @ np.float64([[1 / 900, 0, -1.8], [0, 1 / 900, -1.0], [0, 0, 1]])
    flags = cv2.INTER_AREA if h < 400 else cv2.INTER_LINEAR
    tone = cv2.warpPerspective(base, into, (w, h), flags=flags, borderMode=cv2.BORDER_REFLECT_101)
    tilt = cv2.warpPerspective(slope, into, (w, h), flags=flags, borderMode=cv2.BORDER_REFLECT_101)
    x, y = grid(now["track"], (0, 0, w, h))
    a = now["lamp"]["angle"]
    from_lamp = (x - 0.75 * np.cos(a)) ** 2 + (y - 0.75 * np.sin(a)) ** 2
    fall = 1.5 / (0.45 + from_lamp)
    edge = 1 - 0.55 * (tilt[..., 0] * np.cos(a) + tilt[..., 1] * np.sin(a))
    sheen = 0.055 * np.exp(-((y - 0.45 * np.sin(a)) / 0.22) ** 2 - ((x - 0.45 * np.cos(a)) / 0.9) ** 2)
    lit = (tone * 0.62 * np.maximum(edge, 0.05) + sheen) * fall
    rail = smooth(np.abs(y - (RAIL[0] + RAIL[1]) / 2) - (RAIL[1] - RAIL[0]) / 2, 1.5 * abs(y[1, 0] - y[0, 0]))
    bevel = np.exp(-((y - RAIL[0] - 0.004) / 0.003) ** 2)
    lit = lit * (1 - rail) + rail * (0.030 + 0.20 * bevel + 0.25 * sheen) * fall
    colour = lit[..., None] * light_colour(now["lamp"]) * np.float32([0.92, 1.0, 1.10])
    return bits(to_code(colour))


def cog(x: np.ndarray, y: np.ndarray, teeth: int, radius: float, turn: float) -> tuple[np.ndarray, ...]:
    """Distance to the outline of a toothed wheel, and polar places on it."""
    r, a = cv2.cartToPolar(x, y)
    a = a - np.float32(turn)
    wave = np.cos(teeth * a)
    steep = np.clip(wave * 1.9, -1, 1)
    depth = np.float32(min(0.42 * 2 * np.pi * radius / teeth, 0.24 * radius))
    out = radius + depth * 0.5 * steep
    side = np.where(np.abs(wave * 1.9) < 1, depth * 0.95 * teeth * np.sin(teeth * a), 0) / np.maximum(r, 1e-4)
    return (r - out) / np.sqrt(1 + side * side), r, a, side


def metal(now: dict, matrix: list, box: tuple, flip: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """The wheel and the pinion as light and cover in a box. Flipped, they are what the rail shows."""
    x, y = grid(matrix, box)
    pixel = abs(float(x[0, 1] - x[0, 0])) if x.shape[1] > 1 else 1e-3
    if flip:
        y = RAIL[0] - (y - RAIL[0]) * 2.6
        pixel *= 2.0
    light = np.zeros((*x.shape, 3), np.float32)
    cover = np.zeros(x.shape, np.float32)
    a = now["lamp"]["angle"]
    to_lamp = np.float32([np.cos(a) * 0.62, np.sin(a) * 0.62, 0.785])
    half = to_lamp + np.float32([0, 0, 1])
    half /= np.linalg.norm(half)
    colour = np.float32(now["metal"])
    for name, radius, teeth, turn, tint in (
            ("wheel", WHEEL, now["teeth"], now["angle"], colour),
            ("pinion", PINION, max(7, round(now["teeth"] * PINION / WHEEL)),
             -now["angle"] * now["teeth"] / max(7, round(now["teeth"] * PINION / WHEEL)) + 0.35,
             np.float32([0.62, 0.64, 0.68]))):
        u, v = x - PLACE[name][0], y - PLACE[name][1]
        d, r, around, side = cog(u, v, teeth, radius, turn)
        bore = 0.16 * radius
        holes = np.full(r.shape, 1.0, np.float32)
        if name == "wheel":  # windows between the spokes
            n = now["spokes"]
            sector = (around + np.pi / n) % (2 * np.pi / n) - np.pi / n
            spoke = r * np.abs(np.sin(sector)) - 0.075 * radius
            ring = np.maximum(0.30 * radius - r, r - 0.72 * radius)
            holes = np.maximum(ring, -spoke)
        solid = np.maximum(np.maximum(d, -holes), bore - r)
        mask = smooth(solid, pixel)
        wide = 0.017 * radius / 0.2
        rim = np.clip(1 + solid / wide, 0, 1)  # the bevel, 1 at the edge
        ux, uy = u / np.maximum(r, 1e-4), v / np.maximum(r, 1e-4)
        inner = np.where(-holes > np.maximum(d, bore - r), -1.0, 1.0).astype(np.float32)
        ex, ey = (ux - uy * -side * 0.5) * inner, (uy + ux * -side * 0.5) * inner
        long = np.maximum(np.sqrt(ex * ex + ey * ey), 1e-3)
        turned = 0.045 * np.sin(r * 2600) + 0.03 * np.sin(r * 1130 + 1)
        nx, ny = ex / long * rim * 0.75 + ux * turned, ey / long * rim * 0.75 + uy * turned
        nz = 1 / np.sqrt(1 + nx * nx + ny * ny)
        nx, ny = nx * nz, ny * nz
        # Turned metal scatters across its grooves: the bright fans that swing with the lamp.
        along = -uy * half[0] + ux * half[1]
        fan = np.power(np.maximum(1 - along * along, 0), 46, dtype=np.float32) * (1 - rim)
        facing = np.maximum(nx * half[0] + ny * half[1] + nz * half[2], 0)
        spark = np.power(facing, 60, dtype=np.float32)
        sky = 0.10 + 0.16 * np.maximum(-(2 * nz * ny), 0) + 0.10 * (0.5 + 0.5 * np.sin(6 * (2 * nz * nx) + 1.0))
        diffuse = np.maximum(nx * to_lamp[0] + ny * to_lamp[1] + nz * to_lamp[2], 0)
        shade = 0.24 * diffuse + sky + 0.55 * fan + 1.1 * spark
        hub = np.clip((r - bore) / (0.10 * radius), 0, 1)
        shade = shade * (0.55 + 0.45 * hub) * np.where(r > 0.80 * radius, 1.0, 0.86)
        one = shade[..., None] * tint * light_colour(now["lamp"])
        light = light * (1 - mask[..., None]) + one * mask[..., None]
        cover = cover + mask - cover * mask
    return light, cover


def draw_part(now: dict) -> np.ndarray:
    light, cover = metal(now, now["track"], now["box"])
    return np.dstack([bits(to_code(light)), bits(cover)])


def draw_reflection(now: dict) -> np.ndarray:
    light, _ = metal(now, now["track"], now["box"], flip=True)
    _, y = grid(now["track"], now["box"])
    tall = now["size"][1]
    light = cv2.GaussianBlur(light, (0, 0), max(0.3, tall / 260), sigmaY=max(0.3, tall / 130))
    rail = smooth(np.abs(y - (RAIL[0] + RAIL[1]) / 2) - (RAIL[1] - RAIL[0]) / 2 + 0.004, 0.003)
    fade = np.clip(1 - (y - RAIL[0]) / 0.12, 0, 1)
    return bits(to_code(light * (rail * fade * now["gloss"])[..., None]))


def draw_shadow(now: dict) -> np.ndarray:
    """The wheel stands off the panel: a tight dark line where it nearly touches, and a soft shadow away from the lamp."""
    x, y = grid(now["track"], now["box"])
    pixel = abs(float(x[0, 1] - x[0, 0]))
    a, out = now["lamp"]["angle"], []
    for lift, blur in ((0.010, 0.006), (0.034, 0.020)):
        u, v = x + np.float32(np.cos(a) * lift), y + np.float32(np.sin(a) * lift)
        one = smooth(cog(u - PLACE["wheel"][0], v - PLACE["wheel"][1], now["teeth"], WHEEL, now["angle"])[0], pixel)
        two = smooth(np.hypot(u - PLACE["pinion"][0], v - PLACE["pinion"][1]) - PINION, pixel)
        out.append(cv2.GaussianBlur(np.maximum(one, two), (0, 0), blur / pixel))
    return bits(1 - (1 - 0.55 * out[0]) * (1 - 0.50 * out[1]))


def capsule(x, y, ax, ay, bx, by, wide):
    dx, dy = bx - ax, by - ay
    k = np.clip(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0, 1)
    return np.hypot(x - ax - k * dx, y - ay - k * dy) - wide


GLOVE = ((0.0, 0.02, 0.0, 0.20, 0.34), (0.0, 0.20, 0.0, 1.0, 0.345),  # palm and wrist
         (-0.27, -0.10, -0.40, -0.62, 0.090), (-0.09, -0.14, -0.13, -0.74, 0.098), (0.10, -0.14, 0.11, -0.72, 0.098),
         (0.27, -0.08, 0.36, -0.58, 0.086), (0.25, 0.24, 0.52, -0.06, 0.092))


def glove(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    d = np.full(x.shape, 9.0, np.float32)
    for bone in GLOVE:
        one = capsule(x, y, *bone).astype(np.float32)
        k = np.clip(0.5 + (d - one) / 0.10, 0, 1)
        d = d * (1 - k) + one * k - 0.05 * k * (1 - k)
    return d


def draw_hand(now: dict) -> np.ndarray:
    """Near the lens, a little out of focus and smeared by its own speed. Drawn at half size: it has no fine detail."""
    w, h = now["size"]
    matrix = np.float64([[0.5, 0, 0], [0, 0.5, 0], [0, 0, 1]]) @ np.float64(now["track"])
    small = (w // 2, h // 2)
    x, y = grid(matrix, (0, 0, *small))
    x = x - np.float32(now["x"])
    d = glove(x, y)
    pixel = 2 / h
    mask = smooth(d, pixel)
    fat = np.sqrt(np.clip(-d / 0.12, 0, 1) * (2 - np.clip(-d / 0.12, 0, 1)))
    crease = 0.012 * np.sin(38 * y + 7 * np.sin(5 * x)) * np.exp(-((y - 0.12) / 0.22) ** 2)
    seam = -0.05 * np.exp(-(np.abs(np.abs(x) - 0.17) / 0.006) ** 2) * (y > -0.02)
    high = 0.12 * fat + crease * 0.35 + seam * 0.10
    step = pixel * 8
    nx, ny = -cv2.Sobel(high, cv2.CV_32F, 1, 0) / step, -cv2.Sobel(high, cv2.CV_32F, 0, 1) / step
    nz = 1 / np.sqrt(1 + nx * nx + ny * ny)
    a = now["lamp"]["angle"]
    # The lamp stands behind the hand, so it lights the edges and leaves the middle dark.
    rimmed = np.maximum((nx * np.cos(a) + ny * np.sin(a)) * nz, 0)
    leather = np.float32(now["colour"]) * (0.45 + 0.9 * nz + 2.2 * rimmed)[..., None]
    shine = (0.30 * rimmed ** 4 + 0.008 * nz ** 14)[..., None]
    light = (leather + shine) * light_colour(now["lamp"]) * mask[..., None]
    both = np.dstack([light, mask])
    smear = abs(now["goes"]) * LENS * h / 2 / max(now["far"], 0.1)
    if smear > 1:
        reach = int(np.ceil(smear / 2))
        line = np.zeros((1, 2 * reach + 1), np.float32)
        line[0] = np.clip(smear / 2 + 0.5 - np.abs(np.arange(-reach, reach + 1)), 0, 1)
        both = cv2.filter2D(both, -1, line / line.sum(), borderType=cv2.BORDER_REPLICATE)
    both = cv2.GaussianBlur(both, (0, 0), h / 420, borderType=cv2.BORDER_REPLICATE)
    both = cv2.resize(both, (w, h), interpolation=cv2.INTER_LINEAR)
    cover = np.clip((both[..., 3:] - 0.002) / 0.996, 0, 1)  # so that covered means covered
    light = both[..., :3] / np.maximum(both[..., 3:], 1e-3)
    return np.dstack([bits(to_code(light)), bits(cover)])


def draw_hand_shadow(now: dict) -> np.ndarray:
    """The hand keeps the lamp off the panel. Very soft, so a quarter of the size is plenty."""
    w, h = now["size"]
    matrix = np.float64([[0.125, 0, 0], [0, 0.125, 0], [0, 0, 1]]) @ np.float64(now["track"])
    x, y = grid(matrix, (0, 0, w // 8 + 1, h // 8 + 1))
    a = now["lamp"]["angle"]
    d = glove((x - np.float32(now["x"] - 0.16 * np.cos(a))) / 1.05, (y + np.float32(0.16 * np.sin(a))) / 1.05)
    soft = 1 / (1 + np.exp(np.clip(d / 0.035, -30, 30)))
    return bits(0.62 * cv2.resize(soft.astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC))


# ------------------------------------------------------------------------------------------------
# The picture
# ------------------------------------------------------------------------------------------------
def bounds(matrix: np.ndarray, left: float, top: float, right: float, bottom: float, size: tuple) -> tuple:
    """The pixels that a rectangle of the panel can reach, or an empty box."""
    corners = matrix @ np.float64([[left, right, left, right], [top, top, bottom, bottom], [1, 1, 1, 1]])
    x, y = corners[0] / corners[2], corners[1] / corners[2]
    x0, y0 = max(0, int(x.min()) - 2), max(0, int(y.min()) - 2)
    x1, y1 = min(size[0], int(x.max()) + 3), min(size[1], int(y.max()) + 3)
    return (x0, y0, x1, y1) if x1 - x0 > 1 and y1 - y0 > 1 else (0, 0, 0, 0)


def layers(given: dict, view: str, t: int, size: tuple[int, int]) -> list[Layer]:
    """One picture from back to front, with all that decides each layer at this moment."""
    cam = given["views"][view]
    onto = track(cam, t, size)
    lit, part, swap = lamp(given["lamp"], t), given["part"], given["swap"]
    if swap and t >= swap["at"]:
        part = {**part, **{k: v for k, v in swap.items() if k != "at"}}
    common = {"track": onto.tolist(), "lamp": lit, "size": list(size)}
    wheel = {**common, "angle": angle(part, t), "teeth": part["teeth"], "spokes": part["spokes"],
             "metal": part["metal"]}
    reach = WHEEL * 1.13
    around = (PLACE["wheel"][0] - reach, PLACE["wheel"][1] - reach, PLACE["pinion"][0] + PINION * 1.13,
              PLACE["wheel"][1] + reach)
    part_box = bounds(onto, *around, size)
    shade_box = bounds(onto, around[0] - 0.11, around[1] - 0.11, around[2] + 0.11, around[3] + 0.11, size)
    rail_box = bounds(onto, around[0] - 0.03, RAIL[0], around[2] + 0.03, RAIL[0] + 0.12, size)
    x, goes = hand_at(given["hand"], t)
    near = 0.45
    out = [Layer("panel", "over", draw_panel, common, (0, 0, *size)),
           Layer("contact shadow", "shade", draw_shadow,
                 {k: wheel[k] for k in ("track", "lamp", "size", "angle", "teeth")}, shade_box),
           Layer("reflection", "add", draw_reflection, {**wheel, "gloss": given["gloss"]}, rail_box),
           Layer("mechanism", "over", draw_part, wheel, part_box)]
    if abs(t - given["hand"]["middle"]) <= given["hand"]["half"] * 1.15 and view == "close":
        k = t / (FRAMES - 1)
        out += [Layer("hand shadow", "shade", draw_hand_shadow, {**common, "x": x}, (0, 0, *size)),
                Layer("hand", "over", draw_hand,
                      {**common, "track": track(cam, t, size, near).tolist(), "x": x, "goes": goes,
                       "colour": given["hand"]["colour"],
                       "far": round(cam["far"][0] * (1 - k) + cam["far"][1] * k - near, 12)}, (0, 0, *size))]
    return [one for one in out if one.box[2] > one.box[0]]
