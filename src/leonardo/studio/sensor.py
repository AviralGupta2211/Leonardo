"""Solve and certify a fixed-centre, integer-pixel lens-shift shot.

No renderer state is cached across shots. The camera and geometry remain
editable. Spatially different ray origins, changing light or moving subjects
invalidate the accelerated path.
"""

import math


def offsets(width, frames, speed):
    """Closest strictly increasing integer sequence to an eased scan.

    Subtract i, solve the monotone least-squares problem by merging adjacent
    violating blocks, clamp to fixed endpoints, then round each block mean.
    For squared error, consecutive integer level sets can be optimized by the
    same threshold cuts of the real isotonic solution. Ties round to even.
    """
    radius = round(width * speed * 0.07)
    if 2 * radius < frames - 1:
        raise ValueError(
            "A lens scan needs one pixel of travel per transition. Increase speed or width."
        )
    blocks = []
    for i in range(frames):
        t = i / (frames - 1)
        desired = radius * (2 * t * t * (3 - 2 * t) - 1)
        blocks.append((desired - i, 1))
        while len(blocks) > 1:
            a, n = blocks[-2]
            b, m = blocks[-1]
            if a * m <= b * n:
                break
            blocks[-2:] = [(a + b, n + m)]
    left, right = -radius, radius - frames + 1
    fitted = [min(right, max(left, round(s / n))) for s, n in blocks for _ in range(n)]
    return [x + i for i, x in enumerate(fitted)]


def validate_reuse(plan):
    if plan.get("effects", {}).get("steam"):
        raise ValueError("Animated steam requires per-frame light transport")
    if plan["family"] != "tabletop" or plan["moving_light"] or plan["camera"] != "scan":
        raise ValueError("Sensor reuse needs a static tabletop scene and a lens scan")


def check_projection(projection, atlas, width, border, displacement):
    """Maximum discrepancy in pixels over the four film-plane extremities."""
    large = width + 2 * border
    height = width * 9 // 16
    errors = []
    # Perspective NDC from a unit-depth ray is scale * slope - principal offset.
    for i, (src, dst, start) in enumerate(
        ((width, large, border + displacement), (height, height, 0))
    ):
        for x in (0, src / 2, src):
            slope = (2 * x / src - 1 + projection[i][2]) / projection[i][i]
            observed = (atlas[i][i] * slope - atlas[i][2] + 1) * dst / 2
            errors.append(abs(observed - x - start))
    if not all(math.isfinite(e) and e < 0.002 for e in errors):
        raise ValueError("Overscan projection disagrees with a saved camera")
    return max(errors)


def render_plate(bpy, root, plan, settings):
    """Compile only freshly generated, static studio scenes. Called after saving."""
    validate_reuse(plan)
    scene = bpy.context.scene
    cam = scene.camera
    data = cam.data
    if scene.render.use_motion_blur or scene.use_nodes or data.type != "PERSP":
        raise ValueError("Unsupported film effects")
    track = data.animation_data
    if not track or not track.action or track.drivers or track.nla_tracks:
        raise ValueError("Expected a simple shift animation")
    curves = list(track.action.fcurves)
    if len(curves) != 1 or curves[0].data_path != "shift_x":
        raise ValueError("Unexpected animated camera property")
    for group in (
        bpy.data.objects,
        bpy.data.meshes,
        bpy.data.materials,
        bpy.data.lights,
        bpy.data.worlds,
        bpy.data.scenes,
        bpy.data.curves,
    ):
        for item in group:
            nodes = getattr(item, "node_tree", None)
            if item.animation_data or (nodes and nodes.animation_data):
                raise ValueError("Scene animation precludes sensor reuse")
    if any(img.source in {"SEQUENCE", "MOVIE"} for img in bpy.data.images):
        raise ValueError("Animated texture precludes sensor reuse")
    width, count = settings["width"], settings["frames"]
    pixels = offsets(width, count, plan["speed"])
    border = max(map(abs, pixels))
    large = width + 2 * border
    height = scene.render.resolution_y

    def matrix(w):
        graph = bpy.context.evaluated_depsgraph_get()
        return cam.calc_matrix_camera(graph, x=w, y=height).copy()

    views = []
    for i, x in enumerate(pixels, start=1):
        scene.frame_set(i)
        if abs(data.shift_x * width - x) > 0.001:
            raise ValueError("Invalid shift key")
        views.append(matrix(width))
    scene.frame_set(1)
    # All mutations below affect this worker's in-memory scene only.
    data.animation_data_clear()
    data.shift_x = 0
    data.sensor_width *= large / width
    scene.render.resolution_x = large
    bpy.context.view_layer.update()
    full = matrix(large)
    error = max(
        check_projection(view, full, width, border, k)
        for view, k in zip(views, pixels, strict=True)
    )
    scene.render.filepath = str(root / "plate.png")
    bpy.ops.render.render(write_still=True)
    return {
        "width": large,
        "left": [border + k for k in pixels],
        "projection_error_px": error,
        "traced_pixels": large * height,
        "output_pixels": count * width * height,
    }


def expand(root, info, size, frames):
    """Extract the same perspective rays without interpolation, filling or warping."""
    from PIL import Image

    width, height = size
    if len(info["left"]) != frames:
        raise ValueError("Unexpected scan length")
    with Image.open(root / "plate.png") as plate:
        if plate.size != (info["width"], height) or plate.mode != "RGB":
            raise ValueError("Unexpected overscan raster")
        previous = -1
        for i, x in enumerate(info["left"], 1):
            if type(x) is not int or x <= previous or x + width > plate.width:
                raise ValueError("Invalid scan bounds")
            previous = x
            region = plate.crop((x, 0, x + width, height))
            with (root / "frames" / f"frame_{i:04}.png").open("xb") as f:
                region.save(f, format="PNG", compress_level=1)
