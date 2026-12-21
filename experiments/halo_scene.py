"""Sample editable physical poses for both the Blender and native paths.

Coordinates and radiance are scene linear. One unit equals one Blender unit.
"""

import argparse
import json
import math
from math import cos, pi, sin
from pathlib import Path


def pose(frame, variant="orbit"):
    if not 1 <= frame <= 96 or variant not in ("orbit", "arc"):
        raise ValueError("Unknown pose")
    t = (frame - 1) / 95
    phase = (1 - cos(t * pi)) / 2
    objects = []
    lights = []
    black = [0, 0, 0]
    gold = [0.91, 0.47, 0.19]
    silver = [0.9, 0.94, 0.97]
    blue = [0.026, 0.20, 0.26]
    ivory = [0.74, 0.62, 0.49]
    pink = [0.64, 0.108, 0.048]

    def body(name, x, y, z, r, diffuse, mirror):
        objects.append(
            {"id": name, "center": [x, y, z], "radius": r, "diffuse": diffuse, "mirror": mirror}
        )

    def emit(name, center, r, color, power):
        lights.append(
            {"id": name, "center": center, "radius": r, "emission": [v * power for v in color]}
        )

    if variant == "orbit":
        body("Chalice", -0.54, 0.14, 1.26, 1.26, [0.022, 0.025, 0.027], silver)
        body("Tangerine", 1.58, 0.83, 0.84, 0.84, pink, [0.055] * 3)
        body("Cove", -2.2, 1.35, 0.73, 0.73, blue, [0.1] * 3)
        body("Porcelain", -1.84, -1.01, 0.51, 0.51, ivory, [0.035] * 3)
        a = -1.5 + 1.18 * phase
        body("Gold", -0.54 + 2.24 * cos(a), 0.14 + 2.24 * sin(a), 0.48, 0.48, black, gold)
        body("Opal", 2.6, -0.70 + 0.22 * sin(pi * t), 0.31, 0.31, ivory, [0.075] * 3)
        body("Seed", -2.47, -1.58 + 0.15 * phase, 0.21, 0.21, black, gold)
        body("Dawn", -1.21, 0.88, 3.05 + 0.21 * sin(t * pi), 0.33, blue, [0.1] * 3)
        body("Glint", 0.42, 0.72, 2.56 + 0.38 * phase, 0.19, black, gold)
    else:
        # A second arrangement with a moving, elevated occluder and a chain
        # of mixed conductor / ceramic reflections above the contact plane.
        body("Lacquer", -1.68, 0.63, 1.13, 1.13, blue, [0.07] * 3)
        body("Copper", 1.4, 0.35, 1.1, 1.1, [0.055, 0.012, 0.01], gold)
        body("Stone", -0.06, -0.93, 0.67, 0.67, ivory, [0.015] * 3)
        for i in range(7):
            u = i / 6
            a = 0.26 + 2.52 * u
            body(
                f"Link.{i}",
                2.76 * cos(a),
                -0.5,
                1.53 + 1.53 * sin(a) + 0.22 * cos(2 * pi * t - a),
                0.245,
                pink if i % 2 else black,
                [0.05] * 3 if i % 2 else silver,
            )
        body("Fob", -1.54 + 3.08 * phase, -2.03, 0.23, 0.23, black, gold)

    emit("Window", [-4.0 + 2.1 * phase, -3.6, 7.45], 1.65, [1, 0.85, 0.68], 20 + 5 * phase)
    emit("North", [5.5, -0.4, 5.6], 1.20, [0.61, 0.81, 1], 19 - 5 * phase)
    emit("Rim", [1.7 - 4.0 * phase, 4.4, 4.7], 0.87, [0.57, 0.77, 1], 25)
    azimuth = -pi / 2 + (phase - 0.5) * 0.41
    radius = 10.1 - 0.55 * phase
    return {
        "frame": frame,
        "eye": [radius * cos(azimuth), radius * sin(azimuth), 5.52 - 0.59 * phase],
        "target": [0, 0, 1.36],
        "vfov": 27.0,
        "floor": {"diffuse": [0.069, 0.11, 0.15], "mirror": [0.048] * 3},
        "objects": objects,
        "lights": lights,
    }


def validate(p):
    def vec(v, nonnegative=False):
        if len(v) != 3 or not all(math.isfinite(x) and (not nonnegative or x >= 0) for x in v):
            raise ValueError("Expected a finite vector")

    eye, target = p["eye"], p["target"]
    vec(eye)
    vec(target)
    if not 0 < p["vfov"] < 150 or eye[2] <= 0 or eye[:2] == target[:2]:
        raise ValueError("Invalid camera")
    if not (1 <= len(p["objects"]) <= 12 and 1 <= len(p["lights"]) <= 4):
        raise ValueError("Sphere count outside native capacity")
    for m in [p["floor"], *p["objects"]]:
        for key in ("diffuse", "mirror"):
            vec(m[key], True)
        if any(d + s > 1 for d, s in zip(m["diffuse"], m["mirror"], strict=True)):
            raise ValueError("Reflectance exceeds one")
    for light in p["lights"]:
        vec(light["emission"], True)
    bodies = p["objects"] + p["lights"]
    if len({o["id"] for o in bodies}) != len(bodies):
        raise ValueError("Duplicate object name")
    for index, obj in enumerate(bodies):
        center, r = obj["center"], obj["radius"]
        vec(center)
        if not 0 < r <= center[2] or math.dist(center, eye) <= r:
            raise ValueError("Sphere intersects floor or contains camera")
        for prev in bodies[:index]:
            if math.dist(center, prev["center"]) <= r + prev["radius"]:
                raise ValueError(f"Intersecting {obj['id']} and {prev['id']} at {p['frame']}")


def scene(variant):
    frames = [pose(i, variant) for i in range(1, 97)]
    for p in frames:
        validate(p)
    return {"version": 1, "frames": frames}


def payload(p):
    validate(p)

    def material(m):
        return [*m["diffuse"], *m["mirror"]]

    numbers = [
        *p["eye"],
        *p["target"],
        p["vfov"],
        *material(p["floor"]),
        len(p["objects"]),
        len(p["lights"]),
    ]
    for obj in p["objects"]:
        numbers.extend([*obj["center"], obj["radius"], *material(obj)])
    for light in p["lights"]:
        numbers.extend([*light["center"], light["radius"], *light["emission"]])
    return (" ".join(map(str, numbers)) + "\n").encode("ascii")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("variant", choices=["orbit", "arc"])
    cli.add_argument("dest", type=Path)
    args = cli.parse_args()
    with args.dest.open("x") as stream:
        json.dump(scene(args.variant), stream, allow_nan=False, indent=2)
        stream.write("\n")
