"""Conservative primary-ray bounds for a single Blender film gate.

Call after updating the dependency graph for the desired frame and view layer.
Supply the full raster size at the render aspect ratio, before any border crop.
The caller owns the world and pipeline. Assume ordinary scene scales, a fixed
camera and scene during rendering, identical preview/render transforms and
geometry, no instancing, render-time displacement, volumes, compositor,
sequencer or post effects. Choose padding to cover sampling and numeric error.
This bounds primary geometry only. Background radiance, indirect light and
denoising dependencies outside the rectangle are the caller's responsibility.
"""

import math

# Local operations with no separate render quality or external scene inputs.
_PREVIEW_MODIFIERS = {"BEVEL", "WEIGHTED_NORMAL", "TRIANGULATE", "EDGE_SPLIT"}


def _bounds(meshes, near, width, height, pad):
    """Each mesh supplies a local-to-clip matrix and local XYZ coordinates."""
    full = (0, 0, width, height)
    if not math.isfinite(near) or near <= 0 or not math.isfinite(pad) or pad < 0:
        return full
    left, bottom, right, top = width, height, 0, 0
    for matrix, vertices in meshes:
        a, b, c, d = matrix[0]
        e, f, g, h = matrix[1]
        i, j, k, m = matrix[3]
        xmin = ymin = math.inf
        xmax = ymax = -math.inf
        behind = False
        for x, y, z in vertices:
            w = i * x + j * y + k * z + m
            if not math.isfinite(w):
                return full
            if w < 0:
                behind = True
                continue
            if w <= near:
                return full
            u = (a * x + b * y + c * z + d) / w
            v = (e * x + f * y + g * z + h) / w
            if not (math.isfinite(u) and math.isfinite(v)):
                return full
            xmin, xmax = min(xmin, u), max(xmax, u)
            ymin, ymax = min(ymin, v), max(ymax, v)

        if xmin == math.inf:  # Empty or entirely behind the eye.
            continue
        if behind:  # Potentially straddles the eye, even across offscreen vertices.
            return full

        # With positive w, a projected triangle lies in the convex hull of
        # its projected vertices. Keep even offscreen and far-clipped points
        # until after forming the rectangle. A face can span the entire gate.
        x0 = math.floor((xmin + 1) * width / 2 - pad)
        x1 = math.ceil((xmax + 1) * width / 2 + pad)
        y0 = math.floor((ymin + 1) * height / 2 - pad)
        y1 = math.ceil((ymax + 1) * height / 2 + pad)
        if x1 <= 0 or y1 <= 0 or x0 >= width or y0 >= height:
            continue
        left, bottom = min(left, x0), min(bottom, y0)
        right, top = max(right, x1), max(top, y1)

    if left >= right or bottom >= top:
        return full
    return max(0, left), max(0, bottom), min(width, right), min(height, top)


def _check_shader(block):
    if not block or not block.use_nodes:
        return
    for node in block.node_tree.nodes:
        if node.type not in {"OUTPUT_WORLD", "OUTPUT_MATERIAL"}:
            continue
        if node.inputs["Volume"].is_linked or (
            node.type == "OUTPUT_MATERIAL"
            and block.displacement_method != "BUMP"
            and node.inputs["Displacement"].is_linked
        ):
            raise ValueError("Volume or displacement")


def _meshes(scene, graph, camera_clip):
    # A viewport graph can silently omit a renderable object. Start with
    # scene membership, never just the graph's visible object iterator.
    for source in scene.objects:
        obj = source.evaluated_get(graph)
        if source.hide_render and obj.hide_render:
            continue
        if (
            not obj.is_evaluated
            or obj.is_instancer
            or obj.instance_type != "NONE"
            or obj.particle_systems
        ):
            raise ValueError("Missing evaluation, instances or particles")
        if obj.type in {"CAMERA", "EMPTY", "ARMATURE", "LATTICE", "LIGHT_PROBE"}:
            continue
        if obj.type == "LIGHT" and not obj.visible_camera:
            continue
        if obj.type != "MESH" or obj.mode != "OBJECT":
            raise ValueError("Unsupported renderable object")
        if graph.mode == "VIEWPORT" and not source.visible_get(view_layer=graph.view_layer):
            raise ValueError("Hidden in preview")
        for mod in obj.modifiers:
            if graph.mode == "VIEWPORT" and mod.show_viewport != mod.show_render:
                raise ValueError("Different preview and render stacks")
            if not mod.show_render:
                continue
            if graph.mode == "VIEWPORT" and mod.type not in _PREVIEW_MODIFIERS:
                raise ValueError("Unverified preview geometry")
            if mod.type in {"NODES", "FLUID"}:
                raise ValueError("Potential non-mesh output")
        for slot in obj.material_slots:
            _check_shader(slot.material)
        if scene.render.engine == "CYCLES" and not obj.visible_camera:
            continue
        yield camera_clip @ obj.matrix_world, (vertex.co for vertex in obj.data.vertices)


def project(scene, depsgraph, width, height, pad=12) -> tuple[int, int, int, int]:
    """Return (left, bottom, right, top), in bottom-left, half-open pixels.

    Unsupported, uncertain or empty projections return the full frame so
    the result always defines a usable border for positive raster dimensions.
    A viewport graph supports only matching, simple local modifiers in
    _PREVIEW_MODIFIERS. Render graphs can also supply e.g. final subdivision.
    """
    full = (0, 0, width, height)
    try:
        render = scene.render
        if (
            depsgraph.scene != scene
            or depsgraph.mode not in {"VIEWPORT", "RENDER"}
            or scene.background_set
            or render.engine not in {"CYCLES", "BLENDER_EEVEE_NEXT"}
            or render.use_motion_blur
            or render.use_multiview
            or render.use_freestyle
            or scene.use_nodes
            or scene.camera is None
        ):
            return full
        camera = scene.camera.evaluated_get(depsgraph)
        if (
            not camera.is_evaluated
            or camera.type != "CAMERA"
            or camera.data.type != "PERSP"
            or camera.data.dof.use_dof
            or not 0 < camera.data.clip_start < camera.data.clip_end
        ):
            return full
        _check_shader(scene.world)
        _check_shader(depsgraph.view_layer.material_override)
        if any(instance.is_instance for instance in depsgraph.object_instances):
            return full
        world = camera.matrix_world.normalized()
        if not math.isclose(world.to_3x3().determinant(), 1, abs_tol=1e-6):
            return full
        projection = camera.calc_matrix_camera(
            depsgraph,
            x=width,
            y=height,
            scale_x=render.pixel_aspect_x,
            scale_y=render.pixel_aspect_y,
        )
        meshes = _meshes(scene, depsgraph, projection @ world.inverted())
        return _bounds(meshes, camera.data.clip_start, width, height, pad)
    except (
        ArithmeticError,
        AttributeError,
        LookupError,
        ReferenceError,
        RuntimeError,
        TypeError,
        ValueError,
    ):
        # Missing RNA, invalidated graph data or singular transforms.
        return full
