"""Layers of a shot, stacked into pictures, each drawn only when something that decides it is new.

A scene says for one moment which layers there are, back to front, and for each of them the numbers it
is drawn from *at that moment*: not "24 teeth from frame 40 on" but "24 teeth, turned by 1.31, seen from here".
A layer is kept under those numbers and the code that draws it. So a wheel that strikes three frames later is
drawn again where it really stands elsewhere, and nowhere else. Nobody has to say what an edit was.

What cannot be seen is not drawn. If the layers in front cover the whole box of a layer with nothing of it
showing through, in 8 bits, the layer is left out of that picture. It still moves on: the
next picture where it can be seen takes its numbers from the clock, not from the picture before. A shadow or
a reflection that reaches past the cover has a box of its own and is still drawn.

A layer is an array of 8 bit numbers in its box. Pictures are display code, sRGB, and add up as light:

    over    colour and cover, or colour alone if it covers everything
    shade   takes away light, 255 all of it
    add     adds light
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

import numpy as np
import reuse

_CODE = np.arange(256) / 255
LIGHT = np.where(_CODE <= 0.04045, _CODE / 12.92, ((_CODE + 0.055) / 1.055) ** 2.4).astype(np.float32)
_ROOT = np.linspace(0, 1, 16385) ** 2
# Light back to code, looked up by its root. Fine enough that all 256 codes come back as they were.
BACK = np.uint8(np.where(_ROOT <= 0.0031308, _ROOT * 12.92, 1.055 * _ROOT ** (1 / 2.4) - 0.055) * 255 + 0.5)


@dataclass(frozen=True)
class Layer:
    name: str
    how: str  # over, shade or add
    draw: Callable[[dict], np.ndarray]
    now: dict  # everything that `draw` is given
    box: tuple[int, int, int, int]  # left, top, right, bottom: all that it can reach

    def values(self) -> dict:
        return {**self.now, "box": list(self.box)}


def _cut(box: tuple) -> tuple[slice, slice]:
    return slice(box[1], box[3]), slice(box[0], box[2])


def hidden(box: tuple, front: list[tuple[tuple, np.ndarray]]) -> bool:
    """Whether one layer in front covers all of a box, with nothing shining through."""
    for (left, top, right, bottom), data in front:
        around = left <= box[0] and top <= box[1] and right >= box[2] and bottom >= box[3]
        if (around and data.shape[2] == 4
                and (data[box[1] - top:box[3] - top, box[0] - left:box[2] - left, 3] == 255).all()):
            return True
    return False


def stack(size: tuple[int, int], drawn: list[tuple[Layer, np.ndarray]]) -> np.ndarray:
    """The picture, 8 bit."""
    out = np.zeros((size[1], size[0], 3), np.float32)
    for layer, data in drawn:
        part = out[_cut(layer.box)]
        if layer.how == "shade":
            part *= 1 - (data.astype(np.float32) / 255)[..., None]
        elif layer.how == "add":
            part += LIGHT[data]
        elif data.shape[2] == 3:
            part[:] = LIGHT[data]
        else:
            cover = data[..., 3:].astype(np.float32) / 255
            part *= 1 - cover
            part += LIGHT[data[..., :3]] * cover
    return BACK[(np.sqrt(np.clip(out, 0, 1)) * 16384 + 0.5).astype(np.uint16)]


def picture(layers: list[Layer], size: tuple[int, int], code: str, kept: reuse.Store | None = None, *,
            cull: bool = True) -> tuple[np.ndarray, dict[str, str]]:
    """One picture, and what was done for each layer: made, kept or hidden. `code` names the drawing code."""
    front, drawn, did = [], [], {}
    for layer in reversed(layers):
        if cull and hidden(layer.box, front):
            did[layer.name] = "hidden"
            continue
        name = kept.name("layer", {"code": code, "layer": layer.name, "now": layer.values()}) if kept else ""
        data = kept.get(name)[0] if kept else None
        did[layer.name] = "made" if data is None else "kept"
        if data is None:
            data = layer.draw(layer.values())
            if data.dtype != np.uint8 or data.shape[:2] != (layer.box[3] - layer.box[1], layer.box[2] - layer.box[0]):
                raise ValueError(f"{layer.name} does not fill its box")
            if kept:
                kept.put(name, data)
        drawn.append((layer, data))
        if layer.how == "over":
            front.append((layer.box, data))
    return stack(size, drawn[::-1]), did


def timed(layers: list[Layer], *rest, **options) -> tuple[np.ndarray, dict, float]:
    began = perf_counter()
    return *picture(layers, *rest, **options), perf_counter() - began
