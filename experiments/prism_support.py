"""Prism for Interval. Exact support vertices of rigid, machined meshes."""

import math
from array import array
from collections import defaultdict

if __package__:
    from . import interval_plan, interval_stage
    from .lathe_schema import require
else:
    import interval_plan
    import interval_stage
    from lathe_schema import require


def _ring(points):
    """Monotone chain in the original dyadic coordinates, even for near ties."""
    if len(points) <= 3:
        return list(points)
    # Every finite binary float has a power-of-two denominator. Sorting
    # floats is exact, but a rounded determinant could remove an extreme.
    ordered = sorted(points)
    scale = max(v.as_integer_ratio()[1] for p in ordered for v in p)

    def integer(v):
        n, d = v.as_integer_ratio()
        return n * (scale // d)

    xy = [(integer(x), integer(y)) for x, y in ordered]

    def half(indices):
        stack = []
        for i in indices:
            x, y = xy[i]
            while len(stack) > 1:
                a, b = xy[stack[-2]]
                c, d = xy[stack[-1]]
                if (c - a) * (y - b) > (d - b) * (x - a):
                    break
                stack.pop()
            stack.append(i)
        return stack[:-1]

    indices = range(len(xy))
    return [ordered[i] for i in half(indices) + half(reversed(indices))]


def support_hull(vertices):
    """Same convex hull as the input, without constructing a 3D triangulation."""
    levels = defaultdict(set)
    for x, y, z in vertices:
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise ValueError("Nonfinite geometry")
        levels[z].add((x, y))
    return [(x, y, z) for z, points in levels.items() for x, y in _ring(points)]


class MeshCache:
    """Retain local geometry only. Compare the entire evaluated buffer on reuse."""

    def __init__(self):
        self.entries = {}

    def hull(self, obj):
        vertices = obj.data.vertices
        xyz = array("f", [0]) * (3 * len(vertices))
        vertices.foreach_get("co", xyz)
        key = obj.name
        data = xyz.tobytes()
        if key not in self.entries or data != self.entries[key][0]:
            coords = iter(xyz)
            points = support_hull(zip(coords, coords, coords, strict=True))
            self.entries[key] = data, points
        return self.entries[key][1]


def projected(matrix, vertices, near, size):
    """Top-down half-open support. A nonpositive or uncertain depth is fatal."""
    width, height = size
    a, b, c, d = matrix[0]
    e, f, g, h = matrix[1]
    i, j, k, m = matrix[3]
    left = bottom = math.inf
    right = top = -math.inf
    for x, y, z in vertices:
        w = i * x + j * y + k * z + m
        if not near < w < math.inf:
            return None
        u = (a * x + b * y + c * z + d) / w
        v = (e * x + f * y + g * z + h) / w
        if not (math.isfinite(u) and math.isfinite(v)):
            return None
        left, right = min(left, u), max(right, u)
        bottom, top = min(bottom, v), max(top, v)
    if left > right:
        return None
    pad = interval_plan.PAD
    return (
        math.floor((1 + left) * width / 2) - pad,
        math.floor((1 - top) * height / 2) - pad,
        math.ceil((1 + right) * width / 2) + pad,
        math.ceil((1 - bottom) * height / 2) + pad,
    )


def refine(meshes, near, size):
    """Each entry supplies a current clip matrix, local box and lazy hull.

    First visit large projected boxes, usually the complete plinth. Only
    refine a mesh whose box can still change at least one screen extreme.
    """
    width, height = size
    full = (0, 0, width, height)
    if not 0 < near < math.inf:
        return full
    pending = []
    for matrix, corners, hull in meshes:
        box = projected(matrix, corners, near, size)
        if box is None:
            return full
        pending.append((box, matrix, hull))
    current = None
    for box, matrix, hull in sorted(pending, key=lambda v: -interval_plan.area(v[0])):
        if current and interval_plan.union([current, box]) == current:
            continue
        tight = projected(matrix, hull(), near, size)
        if tight is None or interval_plan.union([box, tight]) != box:
            return full
        current = interval_plan.union([current, tight]) if current else tight
    if not current:
        return full
    x, y, r, b = current
    if x <= 0 or y <= 0 or r >= width or b >= height:
        return full
    return current


def support(scene, graph, size, cache):
    # Reuse all Interval checks, including camera visibility of every emitter,
    # every blocker/receiver, shader displacement, motion blur and the world.
    outer = interval_stage.support(scene, graph, size)
    full = (0, 0, *size)
    if outer == full:
        return full
    camera = scene.camera.evaluated_get(graph)
    render = scene.render
    require(
        0 < camera.data.clip_start < camera.data.clip_end
        and math.isclose(camera.matrix_world.normalized().to_3x3().determinant(), 1, abs_tol=1e-6),
        "Invalid camera",
    )
    projection = camera.calc_matrix_camera(
        graph, x=size[0], y=size[1], scale_x=render.pixel_aspect_x, scale_y=render.pixel_aspect_y
    )
    clip = projection @ camera.matrix_world.normalized().inverted()
    meshes = []
    for source in scene.objects:
        obj = source.evaluated_get(graph)
        if obj.type == "MESH":
            meshes.append((clip @ obj.matrix_world, obj.bound_box, lambda o=obj: cache.hull(o)))
    tight = refine(meshes, camera.data.clip_start, size)
    return tight if interval_plan.union([outer, tight]) == outer else full
