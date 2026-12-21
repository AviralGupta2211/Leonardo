"""Pack a stackless world-space BVH for lathe_geometry.metal."""

import math
import struct

_NODE = struct.Struct("<8f4I")
_BRANCH = 0xFFFFFFFF


def _bounds(obj, frame):
    cx, cy, cz, w, x, y, z = obj["poses"][frame - 1]
    axis = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))
    # Project each profile ring onto each world axis. Both extremes are
    # linear along an edge, so the vertices suffice even for tilted cones.
    low, high = [], []
    profile = obj["profile"]
    size = max(r + abs(h) for r, h in profile)
    rotation_pad = 8 * abs(math.hypot(w, x, y, z) - 1) * size
    for i, center in enumerate((cx, cy, cz)):
        axial = axis[i]
        radial = math.hypot(axis[i - 1], axis[i - 2])
        # Include rounding from packing both the node and the pose as floats.
        pad = 2e-6 * (1 + abs(center) + size) + rotation_pad
        low.append(center + min(axial * h - radial * r for r, h in profile) - pad)
        high.append(center + max(axial * h + radial * r for r, h in profile) + pad)
    return (*low, *high)


def _union(a, b):
    return (
        min(a[0], b[0]),
        min(a[1], b[1]),
        min(a[2], b[2]),
        max(a[3], b[3]),
        max(a[4], b[4]),
        max(a[5], b[5]),
    )


def _areas(order, boxes):
    """Half surface areas of successively larger prefixes."""
    box = boxes[order[0]]
    areas = []
    for i in order:
        box = _union(box, boxes[i])
        x, y, z = box[3] - box[0], box[4] - box[1], box[5] - box[2]
        areas.append(x * y + y * z + z * x)
    return areas


def _split(indices, boxes):
    # Surface area heuristic lets an oversized floor separate from the product.
    n = len(indices)
    best = (math.inf, math.inf)
    for axis in range(3):
        order = sorted(indices, key=lambda i: boxes[i][axis] + boxes[i][axis + 3])
        left = _areas(order, boxes)
        right = _areas(order[::-1], boxes)
        for k in range(1, n):
            cost = (k * left[k - 1] + (n - k) * right[n - k - 1], abs(n - 2 * k))
            if cost < best:
                best = cost
                split = order[:k], order[k:]
    return split


def pack_nodes(objects, frame):
    """Pack 2*N-1 little-endian 48-byte nodes for a validated 1-based frame.

    The two float4s are padded world bounds. The uint4 stores the exclusive
    subtree end, original object index (0xffffffff for a branch), zero, zero.
    """
    if not objects or not 1 <= frame <= 96:
        raise ValueError("expected at least one object and a frame in 1..96")
    boxes = [_bounds(obj, frame) for obj in objects]
    data = bytearray(_NODE.size * (2 * len(boxes) - 1))

    def emit(indices, start):
        end = start + 2 * len(indices) - 1
        if len(indices) == 1:
            body = indices[0]
            box = boxes[body]
        else:
            body = _BRANCH
            left, right = _split(indices, boxes)
            box = _union(emit(left, start + 1), emit(right, start + 2 * len(left)))
        _NODE.pack_into(data, _NODE.size * start, *box[:3], 0, *box[3:], 0, end, body, 0, 0)
        return box

    emit(list(range(len(boxes))), 0)
    return bytes(data)
