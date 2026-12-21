"""Physical detail pass for the two Nightshift pressings and Satsuma settings."""

from copy import deepcopy
from itertools import pairwise

from .lathe_ceramic import _round_arc


def _tracks(objects, record):
    # Keep the original bead, flat lead-in, label seat and track centres. Recess
    # the playing field so the new bands sit on it without overlapping solids.
    profile = record["profile"]
    breaks = [(a + b) / 2 for (a, z), (b, h) in pairwise(profile) if z == h == -0.002]
    start = max(r for r, _ in profile) - 0.08
    end = profile[-5][0]
    floor = -0.00016
    outer, inner = start - 0.003, end + 0.003
    profile[9:-5] = [[start, 0], [outer, floor], [inner, floor]]

    # One closed annulus per track keeps each under 96 vertices. Very shallow
    # flanks supplement finish 3 at roughly its radial period. Leave a narrow
    # strip of the floor visible at each break.
    starts = [outer, *(r - 0.0015 for r in breaks)]
    ends = [*(r + 0.0015 for r in breaks), inner]
    for i, (high, low) in enumerate(zip(starts, ends, strict=True)):
        width = high - low - 0.005
        steps = 2 * round(width / 0.006)
        surface = [
            [high - 0.0025 - width * j / steps, -0.00004 if j % 2 else 0] for j in range(steps + 1)
        ]
        objects.append(
            {
                "id": f"Track{i}",
                "material": record["material"],
                "poses": record["poses"],
                "profile": [[high, floor], *surface, [low, floor]],
            }
        )


def _vinyl(doc, parts):
    _tracks(doc["objects"], parts["Record"])
    mat = parts["Mat"]["profile"]
    # Fine drainage cuts with broad flat lands at the original bearing height.
    cuts = []
    for i in range(29):
        r = 1.956 - 0.032 * i
        cuts.extend([[r, -0.028], [r - 0.005, -0.0286], [r - 0.01, -0.028]])
    mat[5:-1] = cuts

    # Taper the tube from its buried root to the original seat, 0.042 above
    # the apex. The shank still encloses the centre of the end cap.
    rod = parts["Cantilever"]
    length = max(z for _, z in rod["profile"])
    rod["profile"] = [[0, 0], [0.007, 0], [0.005, length * 0.4], [0.0035, length], [0, length]]
    parts["Stylus"]["profile"] = [
        [0, 0],
        [0.002, 0.006],
        [0.0045, 0.014],
        [0.005, 0.043],
        [0.004, 0.046],
        [0, 0.046],
    ]
    materials = doc["materials"]
    materials["Diamond"].update(base=[0.16, 0.2, 0.23], rough=0.22)
    for ink in ("Bone", "Ink", "Vermilion", "Lagoon", "Saffron"):
        materials[ink].update(rough=0.74, finish=2)


def _ceramic(doc, parts):
    for name, part in parts.items():
        profile = part["profile"]
        if name.endswith("Glaze"):
            # Leave the buried Bowl interface and the Stroke joint untouched.
            # Omit one nearly collinear point near the rim so three smoothing
            # passes fit the profile budget, including the flat centre.
            arc = _round_arc([profile[10], *profile[12:]], passes=3)
            profile[10:] = [list(point) for point in arc]
        elif name.startswith(("Plum", "Heart", "Dew")):
            width, height = 1, 0.4
            if name.startswith("Plum"):
                flower, petal = map(int, name.removeprefix("Plum").split("_"))
                # Rotate five reusable slip profiles around the fixed tangent points.
                shapes = ((0.9, 0.36), (1, 0.31), (0.94, 0.4), (0.87, 0.27), (0.97, 0.33))
                width, height = shapes[(petal + flower) % len(shapes)]
            part["profile"] = [[r * width, z * height] for r, z in profile]

    # Satin body and lining, glossy cobalt, softer speckled saucer glazes.
    materials = doc["materials"]
    materials["Bone"]["rough"] = 0.35
    materials["Rice"]["rough"] = 0.31
    materials["Arita"]["rough"] = 0.185
    materials["Shu"].update(rough=0.24, finish=2)
    materials["Madder"].update(rough=0.29, finish=2)
    materials["Ink"].update(rough=0.36, finish=2)


def refine(doc):
    """Return an independent detail revision of an original Lathe v1 design."""
    result = deepcopy(doc)
    parts = {p["id"]: p for p in result["objects"]}
    if result["name"] == "Nightshift":
        _vinyl(result, parts)
    elif result["name"] == "Satsuma":
        _ceramic(result, parts)
    else:
        raise ValueError("Expected Nightshift or Satsuma")
    return result
