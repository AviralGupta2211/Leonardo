"""Constrained, non-iterative framing of static product geometry in an animated film gate."""

import math
import re

W, H = 640, 360
DIRECTIONS = {"left": (-90, 0), "right": (90, 0), "up": (0, 58), "down": (0, -58)}


def route(direction, brief):
    """Support an optional second, perpendicular leg within the same film gate."""
    if direction not in DIRECTIONS:
        raise ValueError("Unknown direction")
    text = " ".join(brief.casefold().split())
    # Keep product descriptions and lighting instructions out of the motion clause.
    move = re.compile(
        r"\b(?:shift(?:s|ing)?|slide(?:s)?|mov(?:es?|ing)|reframe|travel(?:s)?)\b"
        r"[^.!?;]{0,65}?\b" + direction + r"(?:ward(?:s)?)?\b"
        r"\s*[, ]*\s*(?:and )?(?:then|followed by)\s+"
        r"(?:(?:smoothly|slowly|to|the|by|a|shift|move|slide|view|framing)\s+)*"
        r"(?:(\d+)\s*[- ]?(?:px|pixels?)\s+)?"
        r"(?:to (?:the )?)?(left|right|up|down)(?:ward(?:s)?)?\b"
    )
    second = move.search(text)
    if not second:
        return (direction,)
    count, other = second.groups()
    if bool(DIRECTIONS[direction][0]) == bool(DIRECTIONS[other][0]):
        raise ValueError("Second leg must be perpendicular")
    if count and int(count) != sum(map(abs, DIRECTIONS[other])):
        raise ValueError("Unsupported second leg length")
    return direction, other


def displacement(route, fraction=1.0):
    """Cubic travel with zero endpoint velocity. Coordinates are in field pixels."""
    if isinstance(route, str):
        route = (route,)
    if (
        not 1 <= len(route) <= 2
        or not (0 <= fraction <= 1)
        or any(d not in DIRECTIONS for d in route)
    ):
        raise ValueError("Invalid film travel")
    dx = dy = 0.0
    for i, direction in enumerate(route):
        u = max(0, min(1, len(route) * fraction - i))
        r = u * u * (3 - 2 * u)
        x, y = DIRECTIONS[direction]
        dx += x * r
        dy += y * r
    return dx, dy


def constraints(brief):
    """Read simple dimensions and edge distances in output pixels."""
    s = " ".join(brief.casefold().split())
    limits = {}
    for value, kind in re.findall(
        r"\b(\d{1,4})\s*[- ]?(?:px|pixels?)\s*(?:in )?(wide|width|high|tall|height)\b",
        s,
    ):
        limits["width" if kind.startswith("w") else "height"] = int(value)
    for value, side in re.findall(
        r"\b(\d{1,4})\s*[- ]?(?:px|pixels?)\s+(?:in )?(?:from|below|above|inside) (?:the )?(?:frame )?(left|right|top|bottom|upper|lower)(?: frame)?(?: edge| border| margin)\b",
        s,
    ):
        limits[{"upper": "top", "lower": "bottom"}.get(side, side)] = int(value)
    for side, value in re.findall(
        r"\b(left|right|top|bottom)(?: edge| margin)(?: starts?| begins?)? (?:at |of )?(\d{1,4})\s*(?:px|pixels?)\b",
        s,
    ):
        limits[side] = int(value)
    for dim in ("width", "height"):
        match = re.search(
            r"\b(\d{1,3})\s*(?:%|percent) of (?:the )?(?:frame |image |screen )?" + dim,
            s,
        )
        if match:
            limits[dim] = round((W if dim == "width" else H) * int(match[1]) / 100)
    return limits


def solve(box, direction, limits):
    """Fit once in image space. A fixed nodal point makes all coordinates affine in lens."""
    dx, dy = displacement(direction)
    left, top, right, bottom = box
    if not all(math.isfinite(x) for x in box) or right <= left or bottom <= top:
        raise ValueError("Empty bounds")
    width, height = right - left, bottom - top
    margin = 12
    axes = [
        (W, -dx, "left", "right", "width", width),
        (H, dy, "top", "bottom", "height", height),
    ]
    caps = []
    fixed = []
    for length, travel, near, far, size, span in axes:
        lo = margin - min(0, travel)
        hi = length - margin - max(0, travel)
        if near in limits:
            lo = limits[near]
        if far in limits:
            hi = length - limits[far]
        if size in limits:
            fixed.append(limits[size] / span)
        if near in limits and far in limits:
            fixed.append((hi - lo) / span)
        caps.append((hi - lo) / span)
    if fixed and (min(fixed) <= 0 or max(fixed) > 1.000001 * min(fixed)):
        raise ValueError("Inconsistent requested aspect ratio")
    scale = min(fixed) if fixed else min(min(caps) * 0.89, 1.12)
    if not 0 < scale < 10 or scale > min(caps) + 1e-6:
        raise ValueError("Impossible framing")
    pos = []
    for length, travel, near, far, _, span in axes:
        extent = span * scale
        start = (length - extent - travel) * 0.5
        if near in limits:
            start = limits[near]
        elif far in limits:
            start = length - limits[far] - extent
        if min(start, start + travel) < 1 or max(start, start + travel) + extent > length - 1:
            raise ValueError("Object leaves image")
        pos.append(start)
    x, y = pos
    mean_x = x + width * scale / 2 - dx / 2
    mean_y = y + height * scale / 2 + dy / 2
    mid_x = W / 2 + ((left + right) / 2 - W / 2) * scale
    mid_y = H / 2 + ((top + bottom) / 2 - H / 2) * scale
    return {
        "scale": scale,
        "center": [(mid_x - mean_x) / W, (mean_y - mid_y) / W],
        "first": [x, y, x + width * scale, y + height * scale],
        "last": [x - dx, y + dy, x - dx + width * scale, y + dy + height * scale],
    }


def bounds(points, projection):
    import numpy as np

    q = np.array(projection, dtype=float) @ points
    if not np.isfinite(q).all() or np.any(q[3] <= 0) or np.any(abs(q[2]) >= q[3]):
        raise ValueError("Clipped geometry")
    x = (q[0] / q[3] + 1) * W / 2
    y = (1 - q[1] / q[3]) * H / 2
    return [float(x.min()), float(y.min()), float(x.max()), float(y.max())]


def fit(scene, facts, direction, limits):
    """Project evaluated vertices, including curve and bevel geometry. Compare both endpoints."""
    import bpy
    import numpy as np

    camera = scene.camera
    lens = camera.data
    lens.shift_x = lens.shift_y = 0.0
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    view = camera.matrix_world.normalized().inverted()
    cloud = []
    root = scene.objects[facts["root"]]
    for source in root.children_recursive:
        if (
            source.hide_render
            or not source.visible_camera
            or source.type not in ("MESH", "FONT", "CURVE", "SURFACE")
        ):
            continue
        ob = source.evaluated_get(deps)
        mesh = ob.to_mesh()
        try:
            count = len(mesh.vertices)
            if not count:
                continue
            co = np.empty(3 * count, dtype=np.float32)
            mesh.vertices.foreach_get("co", co)
            transform = np.array(view @ ob.matrix_world, dtype=float)
            cloud.append(transform @ np.vstack([co.reshape(-1, 3).T, np.ones(count)]))
        finally:
            ob.to_mesh_clear()
    if not cloud:
        raise ValueError("Missing subject")
    points = np.concatenate(cloud, axis=1)

    def project():
        bpy.context.view_layer.update()
        return bounds(points, camera.calc_matrix_camera(deps, x=W, y=H))

    spec = solve(project(), direction, limits)
    lens.lens *= spec["scale"]
    cx, cy = spec["center"]
    dx, dy = displacement(direction)
    for t, name in ((-0.5, "first"), (0.5, "last")):
        lens.shift_x = cx + t * dx / W
        lens.shift_y = cy + t * dy / W
        got = project()
        error = max(abs(a - b) for a, b in zip(got, spec[name], strict=True))
        if error > 0.01:
            raise ValueError("Film gate verification failed")
        spec[name + "_error"] = error
    lens.shift_x, lens.shift_y = cx, cy
    facts["framing"] = {"constraints": limits, "vertices": points.shape[1], **spec}
