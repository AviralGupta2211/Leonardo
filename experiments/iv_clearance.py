"""Sample raw involute rim boundaries in world XY, independent of the gear generator.

blender -b --disable-autoexec -t 2 insert.blend --python-exit-code 1 \
    -P experiments/iv_clearance.py -- clearance.json
"""

import hashlib
import json
import sys
from math import pi
from pathlib import Path

import bpy
from mathutils import Matrix
from mathutils.bvhtree import BVHTree


def rim(wheel):
    """Keep the extruded boundary walls, excluding caps and their radial seams."""
    (obj,) = [
        child
        for child in wheel.children
        if child.type == "MESH" and child.data.name.startswith("Involute rim")
    ]
    points = [v.co.copy() for v in obj.data.vertices]
    low, high = sorted({p.z for p in points})
    walls = [
        tuple(f.vertices) for f in obj.data.polygons if len({points[i].z for i in f.vertices}) > 1
    ]
    if not walls or any(len(face) != 4 for face in walls):
        raise ValueError(f"Expected extruded rim walls on {wheel.name}")
    return obj, points, walls, low, high


def boundary(raw, phase=0.0):
    obj, points, walls, low, high = raw
    world = obj.matrix_world @ Matrix.Rotation(phase, 4, "Z")
    vertices = [world @ p for p in points]
    # Put both sets of walls on the same Z interval. Nothing is edited in Blender.
    for v, p in zip(vertices, points, strict=True):
        v.z = p.z - (low + high) / 2
    tree = BVHTree.FromPolygons(vertices, walls, epsilon=0.0)
    return tree, [(v.x, v.y, 0.0) for v in vertices if v.z < 0]


def measure(driver, satellite, wrong):
    a, va = driver
    b, vb = satellite
    hits = len(a.overlap(b))
    # For disjoint planar segments the minimum is attained by an endpoint
    # against the opposite segment. Check both directions at wall mid-height.
    gap = (
        0.0
        if hits
        else min(
            min(a.find_nearest(p)[3] for p in vb),
            min(b.find_nearest(p)[3] for p in va),
        )
    )
    return {"wall_pairs": hits, "gap_bu": gap, "control_wall_pairs": len(a.overlap(wrong[0]))}


def summary(rows):
    closest = min(rows, key=lambda r: r["gap_bu"])
    return {
        "pair_samples": len(rows),
        "intersections": sum(r["wall_pairs"] > 0 for r in rows),
        "positive_controls_detected": sum(r["control_wall_pairs"] > 0 for r in rows),
        "closest": closest,
    }


def main(output):
    source = Path(bpy.data.filepath)
    scene = bpy.context.scene
    wheels = {}
    for index in range(6):
        key = f"iv.wheel.{index}"
        (wheel,) = [o for o in scene.objects if o.get("part_id") == key]
        wheels[key] = (rim(wheel), wheel["teeth"])
    primary, _ = wheels.pop("iv.wheel.0")
    rows = []
    for frame in range(45, 75):
        scene.frame_set(frame + 1)
        driver = boundary(primary)
        for key, (raw, teeth) in wheels.items():
            result = measure(driver, boundary(raw), boundary(raw, pi / teeth))
            rows.append({"frame": frame, "satellite": key, **result})
    report = {
        "source": source.name,
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "blender": bpy.app.version_string,
        "scope": "iv.wheel.0 vs each satellite, raw world XY rim walls before modifiers. "
        "Integer source frames only (Blender frame = source + 1). Gap in Blender units. "
        "No Z separation, subframes, other parts or manufacturing tolerances tested.",
        "control": "Rotate each satellite locally by half a tooth pitch (+pi/teeth) in memory.",
        "frames_61_70": summary([r for r in rows if 61 <= r["frame"] <= 70]),
        "frames_45_74": summary(rows),
        "samples": rows,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(report["frames_61_70"], report["frames_45_74"])


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]))
