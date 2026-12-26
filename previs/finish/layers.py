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

import json
import os
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import media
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
    for outer, data in front:
        cover = data[box[1] - outer[1]:box[3] - outer[1], box[0] - outer[0]:box[2] - outer[0], 3:]
        if _around(outer, box) and (cover == 255).all():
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
            cull: bool = True) -> tuple[np.ndarray, dict[str, str], str]:
    """One picture, what was done for each layer, and the name it is kept under.

    `code` names the drawing code. A layer is made, kept or hidden. If nothing that can be seen is
    new, the whole picture is taken from the store.
    """
    names = [kept.name("layer", {"code": code, "layer": x.name, "how": x.how, "now": x.values()}) if kept else ""
             for x in layers]
    front, did, drawn = [], {}, {}

    def data(k: int) -> np.ndarray:
        if k not in drawn:
            layer = layers[k]
            found = kept.get(names[k])[0] if kept else None
            did[layer.name] = "made" if found is None else "kept"
            if found is None:
                found = layer.draw(layer.values())
                want = (layer.box[3] - layer.box[1], layer.box[2] - layer.box[0])
                if found.dtype != np.uint8 or found.shape[:2] != want:
                    raise ValueError(f"{layer.name} does not fill its box")
                if kept:
                    kept.put(names[k], found)
            drawn[k] = found
        return drawn[k]

    # Front to back: only a layer with a cover that reaches around others is looked at for this.
    seen = []
    for k in range(len(layers) - 1, -1, -1):
        layer = layers[k]
        if cull and hidden(layer.box, front):
            did[layer.name] = "hidden"
            continue
        seen.insert(0, k)
        if cull and layer.how == "over" and any(_around(layer.box, x.box) for x in layers[:k]):
            front.append((layer.box, data(k)))
    name = kept.name("stack", {"size": list(size), "layers": [names[k] for k in seen]}) if kept else ""
    whole = kept.get(name)[0] if kept else None
    if whole is not None:
        return whole, {x.name: did.get(x.name, "in the picture") for x in layers}, name
    whole = stack(size, [(layers[k], data(k)) for k in seen])
    if kept:
        kept.put(name, whole)
    return whole, did, name


def _around(outer: tuple, inner: tuple) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3]


def write_take(path: Path, moments: Iterable[list[Layer]], size: tuple[int, int], fps: float, code: str,
               kept: reuse.Store, *, jobs: int = 4, cull: bool = True) -> list[dict[str, str]]:
    """A take as a list of kept pictures, which polish.py --parts reads like a video. Gives back what was done.

    The pictures stay where they are. The list says what each of them holds, so nobody has to unpack
    a picture to learn whether it changed.
    """
    def one(layers: list[Layer]) -> tuple[str, str, dict]:
        # What came out for the same layers before: the name of the picture, what it holds and what was hidden.
        # Only the seal of the picture is looked at then.
        same = kept.name("moment", {"size": list(size), "cull": cull, "code": code, "layers": [
            [x.name, x.how, x.values()] for x in layers]})
        found, told, _ = kept.get(same)
        if found is not None and kept.whole(told["name"]):
            return told["name"], told["holds"], {x.name: "hidden" if x.name in told["hidden"] else "in the picture"
                                                 for x in layers}
        whole, did, name = picture(layers, size, code, kept, cull=cull)
        holds = reuse.digest_array(whole)
        kept.put(same, np.zeros(0, np.uint8), {"name": name, "holds": holds,
                                               "hidden": [k for k, v in did.items() if v == "hidden"]})
        return name, holds, did

    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(one, moments))
    if kept.full:
        raise media.ToolError(f"no room on the disk for the pictures of {path}")
    told = {"format": "previs-frames/1", "size": list(size), "fps": fps,
            "store": os.path.relpath(kept.folder, path.parent), "frames": [[name, holds] for name, holds, _ in rows]}
    with TemporaryDirectory(dir=path.parent, prefix=".frames-") as folder:
        part = Path(folder) / path.name
        part.write_text(json.dumps(told), encoding="utf-8")
        part.replace(path)
    return [did for _, _, did in rows]
