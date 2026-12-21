"""Export the active perspective camera's 16:9 calibration for frames 1 through 96."""

import hashlib
import json
import math
import sys
from pathlib import Path


def _check_finite(values):
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Expected finite numbers")


def _check_matrix(matrix):
    if len(matrix) != 4 or any(len(row) != 4 for row in matrix):
        raise ValueError("Expected a 4x4 matrix")
    for row in matrix:
        _check_finite(row)


def project(matrix, point, width, height):
    """Return unclipped (x, y) pixels from a world XYZ point, with y increasing down.

    The top-left edge is (0, 0), so pixel (i, j) has center (i + 0.5, j + 0.5).
    """
    _check_matrix(matrix)
    x, y, z = point
    _check_finite((x, y, z, width, height))
    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive")

    clip = [a * x + b * y + c * z + d for a, b, c, d in matrix]
    _check_finite(clip)
    if clip[3] == 0:
        raise ValueError("Cannot project with w = 0")
    pixels = ((1 + clip[0] / clip[3]) * (width / 2), (1 - clip[1] / clip[3]) * (height / 2))
    _check_finite(pixels)
    return pixels


def _camera_matrix(context):
    camera = context.scene.camera
    if camera is None:
        raise ValueError("No active camera")
    depsgraph = context.evaluated_depsgraph_get()
    evaluated = camera.evaluated_get(depsgraph)
    if evaluated.data.type != "PERSP":
        raise ValueError("Expected a perspective camera")
    projection = evaluated.calc_matrix_camera(depsgraph, x=16, y=9)
    # Camera object scale does not change the field of view.
    view = evaluated.matrix_world.normalized().inverted()
    matrix = [list(row) for row in projection @ view]
    _check_matrix(matrix)
    return matrix


def export(output):
    import bpy

    with Path(bpy.data.filepath).open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()

    scene = bpy.context.scene
    original = scene.frame_current, scene.frame_subframe
    frames = list(range(1, 97))
    matrices = []
    try:
        for frame in frames:
            scene.frame_set(frame)
            matrices.append(_camera_matrix(bpy.context))
    finally:
        scene.frame_set(original[0], subframe=original[1])

    payload = {"matrices": matrices, "frames": frames, "blend_sha256": digest}
    with output.open("x", encoding="utf-8") as target:
        json.dump(payload, target, allow_nan=False)


if __name__ == "__main__":
    (path,) = sys.argv[sys.argv.index("--") + 1 :]
    export(Path(path))
