"""Project real focus-ring facets on either side of an exposure, using the saved scene."""

import math
import sys
from pathlib import Path

import numpy as np

RIDGES, FACETS, HEIGHTS = 156, 8, 12
COUNT = RIDGES * FACETS


def centers(mesh):
    """Twelve heights along each of the 1,248 actual planar faces of the sleeve."""
    if mesh.shape != (16 * COUNT, 3):
        raise ValueError("wrong barrel")
    lo, hi = mesh[-COUNT:], mesh[:COUNT]
    if not np.allclose(lo[:, :2], hi[:, :2]) or not np.all(hi[:, 2] - lo[:, 2] > 15):
        raise ValueError("unexpected longitudinal facets")
    t = np.linspace(0.08, 0.92, HEIGHTS)[:, None, None]
    points = (1 - t) * lo + t * hi
    return (points + np.roll(points, -1, axis=1)) / 2


def project(matrix, points):
    p = points @ matrix[:, :3].T + matrix[:, 3]
    if np.min(p[..., 3]) <= 0:
        raise ValueError("behind camera")
    # OpenCV sampling coordinates assign whole numbers to pixel centers.
    xy = (p[..., :2] / p[..., 3:]) * [960, -540] + [959.5, 539.5]
    along = xy[-1] - xy[0]
    normal = np.stack((along[:, 1], -along[:, 0]), axis=-1)
    length = np.linalg.norm(normal, axis=-1, keepdims=True)
    if length.min() < 1:
        raise ValueError("collapsed projection")
    normal /= length
    normal = np.broadcast_to(normal, xy.shape)
    pitch = (np.roll(xy, -FACETS, axis=1) - np.roll(xy, FACETS, axis=1)) / 2
    return xy, normal, (normal * pitch).sum(axis=-1)


def sample(bpy, scene, ring, camera, frame, tree, points):
    from mathutils import Vector

    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    sleeve = ring.evaluated_get(graph)
    cam = camera.evaluated_get(graph)
    pose = cam.matrix_world.inverted() @ sleeve.matrix_world
    clip = cam.calc_matrix_camera(graph, x=1920, y=1080)
    xy, normal, pitch = project(np.asarray(clip @ pose), points)
    eye = pose.inverted().translation
    visible = ((xy > 2) & (xy < [1917, 1077])).all(axis=-1) & (np.abs(pitch) > 8)
    # Keep only front-facing, unobscured points on the sleeve itself. The BVH uses its
    # own millimetre coordinates. This local test doesn't model other objects or blur.
    for j, i in zip(*np.nonzero(visible), strict=True):
        point = Vector(points[j, i])
        ray = point - eye
        cosine = -(point.x * ray.x + point.y * ray.y) / (math.hypot(point.x, point.y) * ray.length)
        if cosine < 0.65:
            visible[j, i] = False
            continue
        hit = tree.ray_cast(eye, ray.normalized())[0]
        visible[j, i] = hit is not None and (hit - point).length < 0.01
    if visible.sum() < 1000:
        raise ValueError(f"too few material samples at {frame}")
    return np.concatenate((xy, normal, pitch[..., None], visible[..., None]), axis=-1)


def main():
    import bpy
    from mathutils.bvhtree import BVHTree

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris import inspect_rig

    root, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    if out.suffix != ".npy" or out.resolve().is_relative_to(root.resolve()):
        raise ValueError("use a new external .npy file")
    report = {}
    scene, _ = inspect_rig.reopen(bpy, root.absolute(), report)
    camera = next(m.camera for m in scene.timeline_markers if m.frame == 61)
    ring = scene.objects["Focus rails   /   156"]
    if ring.modifiers or ring.data.shape_keys:
        raise ValueError("expected a rigid sleeve")
    points = centers(np.array([tuple(v.co) for v in ring.data.vertices]))
    tree = BVHTree.FromObject(ring, bpy.context.evaluated_depsgraph_get())
    result = np.array(
        [sample(bpy, scene, ring, camera, f, tree, points) for f in range(65, 130)], dtype="<f4"
    )
    with out.open("xb") as file:
        np.save(file, result, allow_pickle=False)
    print(report["sha256"], result.shape, int(result[..., 5].sum()))


if __name__ == "__main__":
    main()
