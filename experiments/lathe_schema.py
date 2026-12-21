"""Validate the closed profiles and rigid 96-sample timelines of a Lathe design."""

import json
import math
import re
import struct

COUNT = 96


def require(condition, message):
    if not condition:
        raise ValueError(message)


def vec(values, length, lo=-1000, hi=1000):
    require(
        isinstance(values, (tuple, list))
        and len(values) == length
        and all(type(x) in (int, float) and lo <= x <= hi for x in values),
        "Invalid vector",
    )


def segments(profile):
    return list(zip(profile, profile[1:] + profile[:1], strict=True))


def area(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def crosses(a, b, c, d):
    for k in (0, 1):
        if min(a[k], b[k]) > max(c[k], d[k]) or min(c[k], d[k]) > max(a[k], b[k]):
            return False
    return area(a, b, c) * area(a, b, d) <= 0 and area(c, d, a) * area(c, d, b) <= 0


def validate_profile(points):
    require(3 <= len(points) <= 96, "Profile needs 3..96 vertices")
    for p in points:
        vec(p, 2)
        require(p[0] >= 0, "Negative radius")
    edges = segments(points)
    require(sum(a[0] * b[1] - a[1] * b[0] for a, b in edges) > 1.0e-10, "Clockwise or zero area")
    for i, (a, b) in enumerate(edges):
        require(math.dist(a, b) > 1.0e-7, "Degenerate edge")
        prev = edges[i - 1][0]
        if area(prev, a, b) == 0:
            require(
                (a[0] - prev[0]) * (b[0] - a[0]) + (a[1] - prev[1]) * (b[1] - a[1]) > 0,
                "Backtracking edge",
            )
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            require(not crosses(a, b, *edges[j]), "Self intersection")


def f32(row):
    fmt = f"<{len(row)}f"
    return struct.unpack(fmt, struct.pack(fmt, *row))


def validate(doc):
    require(
        set(doc) == {"version", "name", "materials", "objects", "camera", "lights"}
        and type(doc["version"]) is int
        and doc["version"] == 1,
        "Expected Lathe v1",
    )
    materials = doc["materials"]
    require(isinstance(materials, dict) and 1 <= len(materials) <= 32, "Material count")
    require(
        1 <= len(doc["objects"]) <= 128 and 1 <= len(doc["lights"]) <= 4, "Object or light count"
    )
    for key, m in materials.items():
        require(isinstance(key, str) and 1 <= len(key.encode()) <= 50, "Material name")
        require(set(m) == {"base", "metal", "rough", "finish"}, "Material keys")
        vec(m["base"], 3, 0, 1)
        vec([m["metal"], m["rough"]], 2, 0, 1)
        require(
            m["rough"] >= 0.1 and type(m["finish"]) is int and 0 <= m["finish"] <= 3,
            "Unsupported finish",
        )
    ids = set()
    for group in ("objects", "lights"):
        for o in doc[group]:
            name = o["id"]
            require(
                isinstance(name, str) and re.fullmatch(r"[ -~]{1,50}", name) and name not in ids,
                "Duplicate or invalid object name",
            )
            ids.add(name)
            require(len(o["poses"]) == COUNT, "Expected 96 poses")
            if group == "lights":
                require(set(o) == {"id", "radius", "poses"}, "Light keys")
                vec([o["radius"]], 1, 0.0001, 1000)
                for pose in o["poses"]:
                    vec(pose, 6, -1e5, 1e5)
                    require(min(pose[3:]) >= 0, "Negative emission")
                    require(
                        math.hypot(*pose[:3]) + o["radius"] <= 2400, "Emitter outside ray range"
                    )
            else:
                require(
                    set(o) == {"id", "material", "profile", "poses"} and o["material"] in materials,
                    "Part or finish mismatch",
                )
                try:
                    validate_profile(o["profile"])
                    points = [f32(pair) for pair in o["profile"]]
                    validate_profile(points)
                    extent = max(math.hypot(*pair) for pair in points)
                except ValueError as exc:
                    raise ValueError(f"{name}: {exc}") from exc
                for pose in o["poses"]:
                    vec(pose, 7)
                    require(abs(math.hypot(*pose[3:]) - 1) < 1e-5, "Non-unit quaternion")
                    require(math.hypot(*pose[:3]) + extent <= 2400, "Part outside ray range")
    require(len(doc["camera"]) == COUNT, "Expected 96 cameras")
    for cam in doc["camera"]:
        vec(cam, 7)
        require(0.1 < cam[-1] < 160 and math.dist(cam[:2], cam[3:5]) > 1.0e-5, "Invalid camera")
        packed = f32(cam)
        require(math.dist(packed[:2], packed[3:5]) > 1.0e-5, "Invalid float32 camera")
    return doc


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def load(path):
    return validate(json.loads(path.read_bytes(), object_pairs_hook=unique))
