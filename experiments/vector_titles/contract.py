"""The IRIS interchange is a closed set of drawing commands with numeric samples."""

import json
import math
import re
from collections import Counter


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _scalar(value, smallest, largest):
    check(
        type(value) in (float, int) and smallest <= value <= largest and math.isfinite(value),
        "expected a bounded finite number",
    )


def _point(pair):
    check(type(pair) is list and len(pair) == 2, "point")
    for n in pair:
        _scalar(n, -2400, 2400)


def _path(points, closed):
    check(type(points) is list and (3 if closed else 2) <= len(points) <= 256, "path length")
    for p in points:
        _point(p)


def _visible(layer, frame):
    x, y = frame["position"]
    radius = layer["width"] / 2 + 1
    points = frame.get("points", layer["points"])
    # Guard against either axis escaping the title-safe region even during motion.
    return all(
        96 + radius <= x + u <= 1824 - radius and 54 + radius <= y + v <= 1026 - radius
        for u, v in points
    )


def validate(plan):
    timing = {
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "count": 360,
        "first": 277,
        "last": 360,
        "version": 1,
    }
    check(
        type(plan) is dict
        and set(plan) == set(timing) | {"layers"}
        and all(type(plan[k]) is int and plan[k] == v for k, v in timing.items()),
        "clock",
    )
    check(type(plan["layers"]) is list and len(plan["layers"]) == 27, "layer count")
    names = set()
    sections = Counter()
    moving = 0
    for layer in plan["layers"]:
        check(
            type(layer) is dict
            and set(layer)
            == {
                "name",
                "section",
                "letter",
                "palette",
                "color",
                "closed",
                "width",
                "points",
                "keys",
            },
            "layer fields",
        )
        name = layer["name"]
        check(
            type(name) is str
            and re.fullmatch(r"[a-zA-Z0-9 -]{1,48}", name)
            and name.strip() == name
            and name.casefold() not in names,
            "layer name",
        )
        names.add(name.casefold())
        check(
            layer["section"] in ("word", "caption", "shutter")
            and layer["palette"] in ("primary", "accent"),
            "section or ink",
        )
        sections[layer["section"]] += 1
        word = layer["section"] == "word"
        check(
            type(layer["letter"]) is int
            and (0 <= layer["letter"] < 4 if word else layer["letter"] == -1),
            "letter",
        )
        check(
            type(layer["color"]) is list
            and len(layer["color"]) == 3
            and all(type(v) is int and 0 <= v <= 255 for v in layer["color"]),
            "colour",
        )
        _scalar(layer["width"], 0, 16)
        check(type(layer["closed"]) is bool and (layer["width"] or layer["closed"]), "fill")
        _path(layer["points"], layer["closed"])
        keys = layer["keys"]
        check(type(keys) is list and len(keys) == 84 and type(keys[0]) is dict, "samples")
        blade = "points" in keys[0]
        moving += int(blade)
        fields = {"position", "frame", "opacity"} | ({"points"} if blade else set())
        for f, key in enumerate(keys, 277):
            check(
                type(key) is dict
                and set(key) == fields
                and type(key["frame"]) is int
                and key["frame"] == f,
                "key clock",
            )
            _scalar(key["opacity"], 0, 1)
            _point(key["position"])
            if blade:
                check(
                    layer["section"] == "shutter"
                    and not layer["closed"]
                    and len(layer["points"]) == 2
                    and type(key["points"]) is list
                    and len(key["points"]) == 2,
                    "animated path",
                )
                _path(key["points"], False)
            check(_visible(layer, key), "outside title safe area")
    check(
        sections == {"word": 5, "shutter": 10, "caption": 12} and moving == 9, "incomplete design"
    )
    return plan


def literal(plan):
    """No paths, user text or arbitrarily supplied layouts at the export boundary."""
    return json.dumps(validate(plan), allow_nan=False, ensure_ascii=True, separators=(",", ":"))


def note(raw):
    def unique(pairs):
        check(len(dict(pairs)) == len(pairs), "duplicate setting")
        return dict(pairs)

    def reject(_):
        raise ValueError("nonfinite setting")

    check(type(raw) is str and len(raw) <= 1024, "expected short settings object")
    value = json.loads(raw, object_pairs_hook=unique, parse_constant=reject)
    check(
        type(value) is dict
        and all(type(k) is str and type(v) in (bool, int, str) for k, v in value.items()),
        "expected flat settings",
    )
    return value
