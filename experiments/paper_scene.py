"""Validated paper scenes, independent RGB renderer requests and geometric visibility."""

import json
import math
import re
from itertools import pairwise
from pathlib import Path

FRAMES = 96


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _fields(obj, required, where):
    if type(obj) is not dict or obj.keys() != required:
        raise ValueError(f"{where} must have exactly {sorted(required)}")


def _rgb(color):
    if type(color) is not str or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("expected #rrggbb color")
    return bytes.fromhex(color[1:])


def _track(track, size, where):
    if type(track) is not list or len(track) != 2:
        raise ValueError(f"{where} needs two endpoints")
    for row in track:
        if type(row) is not list or len(row) != size:
            raise ValueError(f"{where} needs {size} numbers per endpoint")
        try:
            finite = all(type(x) in (int, float) and math.isfinite(x) for x in row)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError(f"{where} needs finite numbers")
        if size >= 5 and min(row[3:5]) <= 0:
            raise ValueError(f"{where} needs positive width and height")
        if size == 6 and row[5] < 0:
            raise ValueError("light energy must be nonnegative")
        if size == 5 and row[2] <= 0:
            raise ValueError("needs strictly increasing z above ground")
        if any(abs(x) > 1000 for x in row) or min(row[2 : min(5, size)]) < 1e-5:
            raise ValueError(f"{where} outside renderer range")


def _schema(scene):
    _fields(scene, {"name", "camera", "light", "ground", "layers"}, "scene")
    if type(scene["name"]) is not str or not scene["name"].strip():
        raise ValueError("expected a nonempty scene name")
    _track(scene["camera"], 3, "camera")
    _track(scene["light"], 6, "light")
    _rgb(scene["ground"])
    if type(scene["layers"]) is not list or len(scene["layers"]) > 6:
        raise ValueError("expected a list of at most six layers")
    ids = set()
    for i, layer in enumerate(scene["layers"]):
        _fields(layer, {"id", "color", "motion", "pattern"}, f"layers[{i}]")
        name = layer["id"]
        if type(name) is not str or not name.strip() or name in ids:
            raise ValueError("layer ids must be nonempty unique strings")
        ids.add(name)
        _rgb(layer["color"])
        _track(layer["motion"], 5, f"{name}.motion")
        if type(layer["pattern"]) is not int or not 0 <= layer["pattern"] <= 5:
            raise ValueError(f"{name} needs an integer pattern in 0..5")


def _interpolate(track, s):
    if s == 0 or s == 1:
        return tuple(map(float, track[int(s)]))
    # Avoid overflow of b - a for endpoints of opposite sign.
    return tuple(
        a * (1 - s) + b * s if (a < 0) != (b < 0) else a + (b - a) * s for a, b in zip(*track)
    )


def _margin(limit, extent, where):
    if not math.isfinite(limit) or not math.isfinite(extent):
        raise ValueError(f"{where} has nonfinite geometry")
    # Allow roundoff at a touching edge after interpolation.
    if extent - limit > 8 * math.ulp(limit):
        raise ValueError(where)
    return max(0.0, limit - extent)


def _geometry(camera, light, plates, frame):
    """Return projected rectangles, screen clearances and light clearances (ground first)."""
    cx, cy, cz = camera
    lx, ly, lz, lw, lh, _ = light
    rects, screen, projection = [], [], []
    previous = -1
    for i, (x, y, z, w, h) in enumerate([(0, 0, 0, 0, 0), *plates]):
        where = f"frame {frame}, plane {i}"
        if z <= previous:
            raise ValueError(f"{where} needs strictly increasing z above ground")
        previous = z
        if cz <= z or lz <= z:
            raise ValueError(f"{where} must be below camera and light")
        depth = cz - z
        vw = 0.8 * depth
        vh = vw * (9 / 16)
        if vh <= 0:
            raise ValueError(f"{where} has degenerate view")
        limit = 2 * (lz - z)
        error = f"{where} exceeds light projection bound"
        projection.append(
            (
                _margin(limit, abs(lx - cx) + lw / 2 + vw / 2, error),
                _margin(limit, abs(ly - cy) + lh / 2 + vh / 2, error),
            )
        )
        if i == 0:
            continue
        dx, dy = x - cx, y - cy
        error = f"{where} extends off screen"
        screen.append(
            (
                _margin(vw / 2, abs(dx) + w / 2, error) / vw,
                _margin(vh / 2, abs(dy) + h / 2, error) / vh,
            )
        )
        # Project to unit camera depth. The common viewport scale cancels in area ratios.
        left, right = (dx - w / 2) / depth, (dx + w / 2) / depth
        top, bottom = (dy - h / 2) / depth, (dy + h / 2) / depth
        if left >= right or top >= bottom:
            raise ValueError(f"{where} has degenerate projected rectangle")
        rects.append((left, top, right, bottom))
    return rects, screen, projection


def _frame(scene, frame):
    if type(frame) is not int or not 1 <= frame <= FRAMES:
        raise ValueError(f"expected integer frame in 1..{FRAMES}")
    t = (frame - 1) / (FRAMES - 1)
    s = t * t * (3 - 2 * t)
    camera = _interpolate(scene["camera"], s)
    light = _interpolate(scene["light"], s)
    plates = [_interpolate(layer["motion"], s) for layer in scene["layers"]]
    return camera, light, plates, _geometry(camera, light, plates, frame)


def load_scene(path: Path) -> dict:
    """Load strict JSON and check all frames, including both smoothstep endpoints."""
    scene = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)
    # Ordering and containment are linear inequalities in s. Checking intermediate
    # samples as well catches loss of precision in the actual renderer inputs.
    _schema(scene)
    for frame in range(1, FRAMES + 1):
        _frame(scene, frame)
    return scene


def sample(scene: dict, frame: int) -> str:
    """Serialize one independent renderer request without its terminating newline."""
    _schema(scene)
    camera, light, plates, _ = _frame(scene, frame)
    fields = [*camera, *light, *_rgb(scene["ground"]), len(plates)]
    for layer, plate in zip(scene["layers"], plates):
        fields.extend((*plate, *_rgb(layer["color"]), layer["pattern"]))
    return " ".join(map(str, fields))


def _uncovered(rect, higher):
    """Clip higher plates, then integrate gaps in their union between successive x edges."""
    left, top, right, bottom = rect
    clips = []
    edges = {left, right}
    for x0, y0, x1, y1 in higher:
        a, b = max(left, x0), min(right, x1)
        c, d = max(top, y0), min(bottom, y1)
        if a < b and c < d:
            edges.update((a, b))
            clips.append((a, c, b, d))

    # Normalize each axis separately to avoid dividing by a tiny rectangle area.
    strips = []
    for start, end in pairwise(sorted(edges)):
        cursor = top
        gap = 0.0
        for lo, hi in sorted((c, d) for a, c, b, d in clips if a <= start and end <= b):
            gap += max(0.0, lo - cursor)
            cursor = max(cursor, hi)
        gap += bottom - cursor
        strips.append(((end - start) / (right - left)) * (gap / (bottom - top)))
    return min(1.0, math.fsum(strips))


def audit(scene: dict) -> dict:
    """Report geometric visibility in frame order, ignoring color, patterns and shadows.

    Screen margins are fractions of view width/height. Projection margins are
    world units remaining in the light bound, minimized across all planes and frames.
    """
    _schema(scene)
    layers = [
        {"id": layer["id"], "visible_fraction": [], "min_screen_margin_xy": [0.5, 0.5]}
        for layer in scene["layers"]
    ]
    margins = [math.inf, math.inf]
    for frame in range(1, FRAMES + 1):
        _, _, _, (rects, screen, projection) = _frame(scene, frame)
        for clearance in projection:
            margins = list(map(min, margins, clearance))
        for i, layer in enumerate(layers):
            layer["visible_fraction"].append(_uncovered(rects[i], rects[i + 1 :]))
            layer["min_screen_margin_xy"] = list(map(min, layer["min_screen_margin_xy"], screen[i]))

    invisible = []
    for layer in layers:
        values = layer["visible_fraction"]
        layer["min_visible_fraction"] = min(values)
        layer["max_visible_fraction"] = max(values)
        layer["invisible_frames"] = [f for f, value in enumerate(values, 1) if value == 0]
        if not any(values):
            invisible.append(layer["id"])
    return {
        "frames": FRAMES,
        "min_projection_margin_xy": margins,
        "min_projection_margin": min(margins),
        "layers": layers,
        "invisible_layers": invisible,
    }
