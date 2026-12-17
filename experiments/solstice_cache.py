"""Offline mask reuse experiment. Compare every proposed reuse with fresh tracing."""

import hashlib
import json
import sys
import time
from array import array
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
from solstice_mask import FRAMES, NEEDLE, SIDE, mask, ray_meshes, segments, world_bvh

from leonardo.reuse import choose_key, signature

EPSILON = 1e-5
LAMP_EVENTS = (21, 76)
PART_EVENT = 49


def stamp(objects, deps, lamp, expression):
    """Fingerprint evaluated triangles and factor each world transform into basis and key."""
    h = hashlib.sha256()
    numeric = []
    for part in objects:
        obj = part.evaluated_get(deps)
        mesh, world = obj.data, obj.matrix_world
        if not all(0 < (world @ Vector(c)).z < lamp.z for c in obj.bound_box):
            raise ValueError("Mesh outside receiver interval")
        mesh.calc_loop_triangles()
        coords = array("f", [0]) * (3 * len(mesh.vertices))
        faces = array("i", [0]) * (3 * len(mesh.loop_triangles))
        mesh.vertices.foreach_get("co", coords)
        mesh.loop_triangles.foreach_get("vertices", faces)
        h.update(array("Q", [len(coords), len(faces)]))
        h.update(coords)
        h.update(faces)
        basis = world.to_3x3()
        extent = basis.col[0].length
        numeric.extend(signature(expression, world.translation, lamp, extent))
        numeric.extend(x / extent for row in basis for x in row)
    return tuple(lamp), h.digest(), numeric


def matches(saved, new):
    # Compare against the frame last traced, never chain approximate matches.
    return (
        saved is not None
        and saved[:2] == new[:2]
        and all(abs(x - y) <= EPSILON for x, y in zip(saved[2], new[2], strict=True))
    )


def trial(scene, objects, code):
    masks, traced = [], []
    last_key = last_lamp = None
    start = time.perf_counter()
    for frame in FRAMES:
        scene.frame_set(frame)
        lamp = Vector(NEEDLE)
        if frame in LAMP_EVENTS:
            lamp.x += 0.4
        if last_lamp != lamp:
            rays = segments(lamp)
            last_lamp = lamp
        # One local geometry placement edit in memory, with the source unchanged.
        part = objects[0]
        location = part.location.copy()
        try:
            if frame == PART_EVENT:
                part.location.x += 0.19
                bpy.context.view_layer.update()
            deps = bpy.context.evaluated_depsgraph_get()
            key = stamp(objects, deps, lamp, code) if code else None
            if not code or not matches(last_key, key):
                tree = world_bvh(objects, deps)
                hits = mask(tree, rays)
                result = bytes(int(i in hits) for i in range(SIDE**2))
                traced.append(frame)
                last_key = key
            masks.append(result)
        finally:
            if frame == PART_EVENT:
                part.location = location
                bpy.context.view_layer.update()
    return masks, traced, time.perf_counter() - start


def main():
    path = Path(sys.argv[sys.argv.index("--") + 1])
    scene = bpy.context.scene
    objects = ray_meshes(scene)
    start = time.perf_counter()
    fit = choose_key()
    search_s = time.perf_counter() - start
    dense, _, dense_s = trial(scene, objects, None)
    sparse, traced, sparse_s = trial(scene, objects, fit["expression"])
    cached_again, traced_again, cache_repeat_s = trial(scene, objects, fit["expression"])
    reference, _, reference_s = trial(scene, objects, None)
    changed = {
        i: sum(x != y for x, y in zip(dense[0], dense[i - 1], strict=True))
        for i in (*LAMP_EVENTS, PART_EVENT)
    }
    mismatches = [i for i, (x, y) in enumerate(zip(dense, sparse, strict=True), 1) if x != y]
    result = {
        "search": fit,
        "search_s": search_s,
        "epsilon": EPSILON,
        "frames": len(dense),
        "rays_per_frame": SIDE**2,
        "order": ["dense", "cached", "cached", "dense"],
        "durations_s": [dense_s, sparse_s, cache_repeat_s, reference_s],
        "dense_mean_s": (dense_s + reference_s) / 2,
        "cached_mean_s": (sparse_s + cache_repeat_s) / 2,
        "identical_repeat": reference == dense
        and cached_again == sparse
        and traced_again == traced,
        "traced_frames": traced,
        "changes_vs_first": changed,
        "mismatched_frames": mismatches,
        "dense_sha256": hashlib.sha256(b"".join(dense)).hexdigest(),
        "cached_sha256": hashlib.sha256(b"".join(sparse)).hexdigest(),
        "passed": not mismatches
        and all(changed.values())
        and set(changed) <= set(traced)
        and len(traced) < len(dense),
    }
    result["passed"] = result["passed"] and result["identical_repeat"]
    with path.open("x") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")
    print(result)
    if not result["passed"]:
        raise ValueError("Cache trial failed")


if __name__ == "__main__":
    main()
