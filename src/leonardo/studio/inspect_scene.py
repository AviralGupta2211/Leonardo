"""Inspect the open .blend with -P inspect_scene.py -- plan.json geometry.json N WIDTH.

Boxes are in bottom-left image coordinates, after near/far clipping but before
image cropping. Visibility means a mesh face intersects the camera frustum with
positive projected area. Occlusion and shading need the actual rendered images.

Tabletop framing includes the evaluated surfaces of entire vessel assemblies.
Each frame's samples count face vertices once per mesh. Clipped samples include
both depth and image clipping. Motion is relative to the first visible pose,
scaled by the initial world bounding box diagonal of each part for hero motion
and of their union for camera translation.
"""

import hashlib
import json
import math
import re
import sys
from array import array
from itertools import pairwise
from operator import itemgetter
from pathlib import Path

# Ignore floating-point noise in dimensionless displacements.
MOTION_EPSILON = 1e-5


def _expected_heroes(plan):
    """Mirror the builders' object identities independently of the saved tags."""
    subjects = plan["subjects"]
    if plan["family"] == "kinetic":
        (action,) = subjects
        if action in ("bounce", "roll"):
            count = plan.get("count")
            limit = 3 if action == "bounce" else 2
            if type(count) is not int or not 1 <= count <= limit:
                raise ValueError(f"Invalid {action} count")
            if action == "bounce":
                # A single ball occupies the middle pad, a pair the outer pads.
                pads = {1: (2,), 2: (1, 3), 3: (1, 2, 3)}
                return {f"Hero.Rebound {i}" for i in pads[count]}
            return {f"Hero.Roller {i}" for i in range(1, count + 1)}
        prefix, count = {"pendulum": ("Bob", 5), "domino": ("Domino", 9)}[action]
        return {f"Hero.{prefix} {i}" for i in range(1, count + 1)}

    parts = {
        "tabletop": {
            "mug": ("Mug",),
            "bowl": ("Bowl",),
            "vase": ("Vase",),
            "teapot": ("Teapot", "Lid"),
            "bottle": ("Bottle", "Atomizer", "Stopper"),
        },
        "landscape": {
            "mountain": ("Mountain.Divide", "Mountain.Spurs"),
            "forest": ("Forest.Spruce",),
            "river": ("River",),
            "lake": ("Lake",),
        },
    }[plan["family"]]
    return {f"Hero.{part}" for subject in subjects for part in parts[subject]}


def _identity(name):
    # The forest builder selects a variable number of specimen trees.
    if re.fullmatch(r"Hero\.Forest\.Spruce\.\d{3}", name):
        return "Hero.Forest.Spruce"
    return name


def _in_assembly(obj):
    parent = obj.parent
    while parent is not None:
        if parent.type == "EMPTY" and parent.name.startswith("Assembly."):
            return True
        parent = parent.parent
    return False


def _framing_objects(scene, plan, errors):
    expected = _expected_heroes(plan)
    found = set()
    objects = []
    for obj in scene.objects:
        if obj.name.startswith("Hero."):
            if obj.type != "MESH":
                errors.append(f"Expected a hero mesh for {obj.name}")
                continue
            found.add(_identity(obj.name))
        elif not (
            plan["family"] == "tabletop" and obj.type in {"MESH", "CURVE"} and _in_assembly(obj)
        ):
            continue
        objects.append(obj)
    if found != expected:
        errors.append(
            f"Missing heroes {sorted(expected - found)}, unexpected {sorted(found - expected)}"
        )
    return objects


def _uses_texture(owner, node_type, image):
    """An orphaned packed image cannot satisfy a shader dependency."""
    if not owner or not owner.use_nodes:
        return False
    stack = [n for n in owner.node_tree.nodes if getattr(n, "is_active_output", False)]
    seen = set()
    while stack:
        node = stack.pop()
        if node in seen or node.mute:
            continue
        seen.add(node)
        if node.type == node_type and node.image == image:
            return True
        for socket in node.inputs:
            stack.extend(link.from_node for link in socket.links if not link.is_muted)
    return False


def _check_assets(bpy, family, mode, errors):
    scene = bpy.context.scene
    if mode not in ("procedural", "hybrid") or scene.get("assets") != mode:
        errors.append(f"Saved asset path does not match settings ({mode})")
    expected = {}
    if mode == "hybrid":
        expected["sky.hdr"] = (scene.world, "TEX_ENVIRONMENT")
        if family == "tabletop":
            ground = scene.objects.get("Ground")
            expected["wood.jpg"] = (ground.active_material if ground else None, "TEX_IMAGE")
    for image in bpy.data.images:
        if image.source == "VIEWER":
            continue  # Blender's Render Result and Viewer Node
        name = Path(image.filepath).name
        if image.source != "FILE" or name not in expected:
            errors.append(f"Unexpected texture {image.name}")
            continue
        owner, node_type = expected.pop(name)
        packed = image.packed_file
        resource = Path(__file__).with_name("resources") / name
        if not packed or packed.data != resource.read_bytes():
            errors.append(f"Missing or incorrect packed texture {name}")
        if not _uses_texture(owner, node_type, image):
            errors.append(f"Disconnected texture {name}")
    for name in expected:
        errors.append(f"Missing packed texture {name}")


def _clip(polygon, axis, limit, keep_above):
    """Clip a convex polygon to one half-space, interpolating crossing edges."""
    if not polygon:
        return []
    result = []
    a = polygon[-1]
    for b in polygon:
        inside_a = a[axis] >= limit if keep_above else a[axis] <= limit
        inside_b = b[axis] >= limit if keep_above else b[axis] <= limit
        if inside_a != inside_b:
            t = (limit - a[axis]) / (b[axis] - a[axis])
            crossing = [x + t * (y - x) for x, y in zip(a, b, strict=True)]
            crossing[axis] = limit
            result.append(crossing)
        if inside_b:
            result.append(b)
        a = b
    return result


def _visible(polygon):
    # Two disjoint faces can straddle the image without covering a single pixel.
    for axis in (0, 1):
        polygon = _clip(polygon, axis, 0, True)
        polygon = _clip(polygon, axis, 1, False)
        if len(polygon) < 3:
            return False
    x, y = polygon[0]
    return any((a - x) * (d - y) != (b - y) * (c - x) for (a, b), (c, d) in pairwise(polygon[1:]))


def _bounds(points, dimensions):
    # Scan one axis at a time to avoid transposing large terrain meshes in memory.
    return [op(map(itemgetter(i), points)) for op in (min, max) for i in range(dimensions)]


def _union(boxes):
    boxes = [box for box in boxes if box is not None]
    if not boxes:
        return None
    half = len(boxes[0]) // 2
    return [(min if i < half else max)(axis) for i, axis in enumerate(zip(*boxes, strict=True))]


def _world_vertices(obj, mesh):
    if not mesh.vertices or not mesh.polygons:
        raise ValueError(f"Empty hero mesh {obj.name}")
    # Loose vertices cannot contribute to either the silhouette or the motion.
    indices = array("i", [0]) * len(mesh.loops)
    mesh.loops.foreach_get("vertex_index", indices)
    used = set(indices)
    matrix = obj.matrix_world
    world = {}
    for i, vertex in enumerate(mesh.vertices):
        point = matrix @ vertex.co
        if not all(map(math.isfinite, point)):
            raise ValueError(f"Non-finite hero geometry in {obj.name}")
        if i in used:
            world[i] = point
    mesh.calc_loop_triangles()
    for triangle in mesh.loop_triangles:
        a, b, c = (world[i] for i in triangle.vertices)
        if (b - a).cross(c - a).length_squared > 0:
            return world
    raise ValueError(f"No nondegenerate faces in {obj.name}")


def _uv(point):
    x, y, depth = point
    return (0.5 + 0.5 * x / depth, 0.5 + 0.5 * y / depth)


def _coverage(mesh, clip, near, far, depth_clipped):
    """Find a visible triangle and all extra extrema introduced by depth clipping."""
    visible = False
    crossings = []
    for triangle in mesh.loop_triangles:
        polygon = [clip[i] for i in triangle.vertices]
        if depth_clipped and any(not near <= p[2] <= far for p in polygon):
            # A landscape can cross a clip plane or fill the entire image
            # without having any vertices in frame. Divide only after clipping.
            polygon = _clip(polygon, 2, near, True)
            polygon = _clip(polygon, 2, far, False)
            face = [_uv(p) for p in polygon]
            crossings.extend(face)
        elif visible:
            continue
        else:
            face = [_uv(p) for p in polygon]
        if not visible and _visible(face):
            visible = True
            if not depth_clipped:
                break
    return visible, crossings


def _project(mesh, world, transform, near, far):
    # For perspective projection the homogeneous w is positive camera depth.
    clip = {}
    points = []
    inside = 0
    for index, point in world.items():
        x, y, _, depth = transform @ point.to_4d()
        if not all(map(math.isfinite, (x, y, depth))):
            raise ValueError(f"Non-finite projection of {mesh.name}")
        clip[index] = (x, y, depth)
        if near <= depth <= far:
            u, v = _uv(clip[index])
            points.append((u, v))
            inside += 0 <= u <= 1 and 0 <= v <= 1

    depth_clipped = len(clip) - len(points)
    depths = [op(map(itemgetter(2), clip.values())) for op in (min, max)]
    bbox = _bounds(points, 2) if points else None
    visible = False
    overlaps = bbox and bbox[0] < 1 and bbox[1] < 1 and bbox[2] > 0 and bbox[3] > 0
    if depths[0] <= far and depths[1] >= near and (overlaps or depth_clipped):
        visible, crossings = _coverage(mesh, clip, near, far, depth_clipped)
        if crossings:
            bbox = _union([bbox, _bounds(crossings, 2)])
    return {
        "bbox": bbox,
        "depth_range": depths,
        "visible": visible,
        "samples": len(clip),
        "clipped_samples": len(clip) - inside,
        "depth_clipped_samples": depth_clipped,
    }


def _camera(scene, graph):
    active = scene.camera
    if active is None or active.type != "CAMERA":
        raise ValueError("Missing active camera")
    camera = active.evaluated_get(graph)
    data = camera.data
    near, far = data.clip_start, data.clip_end
    if data.type != "PERSP" or not 0 < data.lens < math.inf or not 0 < near < far < math.inf:
        raise ValueError("Expected a perspective camera with valid lens and clipping range")
    render = scene.render
    projection = camera.calc_matrix_camera(
        graph,
        x=render.resolution_x,
        y=render.resolution_y,
        scale_x=render.pixel_aspect_x,
        scale_y=render.pixel_aspect_y,
    )
    pose = camera.matrix_world.normalized()
    if not all(math.isfinite(v) for matrix in (projection, pose) for row in matrix for v in row):
        raise ValueError("Non-finite camera matrix")
    return projection @ pose.inverted(), {
        "camera_position": list(pose.translation),
        "camera_rotation": list(pose.to_quaternion()),
        "lens_mm": data.lens,
        "clip_range": [near, far],
        "projection": [list(row) for row in projection],
    }


def _render_objects(layer):
    """An object can have more than one path through the collection tree."""
    if layer.exclude or layer.holdout or layer.indirect_only or layer.collection.hide_render:
        return
    yield from layer.collection.objects
    for child in layer.children:
        yield from _render_objects(child)


def _sun_direction(renderable, graph):
    suns = []
    for original in renderable:
        if original.type != "LIGHT":
            continue
        obj = original.evaluated_get(graph)
        if not obj.hide_render and not obj.is_holdout and obj.data.type == "SUN":
            suns.append(obj)
    if len(suns) != 1 or suns[0].name != "Daylight":
        raise ValueError("Expected one renderable Daylight Sun")
    sun = suns[0]
    if not 0 < sun.data.energy < math.inf or not any(c > 0 for c in sun.data.color):
        raise ValueError("Inactive Daylight Sun")
    # A Sun emits along local -Z. Translation, roll and scale are not a sweep.
    direction = [-sun.matrix_world[i][2] for i in range(3)]
    length = math.hypot(*direction)
    if not 0 < length < math.inf:
        raise ValueError("Invalid Sun direction")
    return [v / length for v in direction]


def _displacement(reference, world, bounds):
    """Largest world-space excursion in units of the part's initial diagonal."""
    first, box = reference
    if first.keys() == world.keys():
        distance = max(math.dist(first[i], point) for i, point in world.items())
    else:
        # Vertex correspondence is lost when an evaluated modifier changes topology.
        distance = max(math.dist(box[:3], bounds[:3]), math.dist(box[3:], bounds[3:]))
    return distance / math.dist(box[:3], box[3:])


def _frame(scene, number, graph, renderable, objects, references):
    transform, row = _camera(scene, graph)
    heroes = {}
    for original in objects:
        if original not in renderable:
            continue
        obj = original.evaluated_get(graph)
        if obj.hide_render or obj.is_holdout or not obj.visible_camera:
            continue
        # Evaluated meshes already include modifiers. Tessellate beveled curves
        # on the evaluated object and release the temporary mesh even on failure.
        curve = obj.type == "CURVE"
        mesh = obj.to_mesh() if curve else obj.data
        try:
            if mesh is None:
                raise ValueError(f"Missing evaluated geometry for {obj.name}")
            world = _world_vertices(obj, mesh)
            hero = _project(mesh, world, transform, *row["clip_range"])
        finally:
            if curve:
                obj.to_mesh_clear()
        bounds = _bounds(world.values(), 3)
        hero["world_bounds"] = bounds
        hero["relative_motion"] = 0.0
        if hero["visible"]:
            # Keep independent references so a fixed frame or pivot cannot mask
            # motion of a bob, wheel, or individual domino. No camera contribution.
            if original.name in references:
                hero["relative_motion"] = _displacement(references[original.name], world, bounds)
            else:
                references[original.name] = (world, bounds)
        heroes[original.name] = hero
    if not heroes:
        raise ValueError("No renderable Hero. meshes")

    parts = heroes.values()
    world_box = _union(h["world_bounds"] for h in parts)
    bbox = _union(h["bbox"] for h in parts)
    row.update(
        frame=number,
        bbox=bbox,
        bottom_z=world_box[2],
        top_z=world_box[5],
        world_bounds=world_box,
        heroes=heroes,
        visible_hero_count=sum(h["visible"] for h in parts),
        hero_motion=max(h["relative_motion"] for h in parts),
    )
    for field in ("samples", "clipped_samples", "depth_clipped_samples"):
        row[field] = sum(h[field] for h in parts)
    if bbox:
        left, bottom, right, top = bbox
        row["margin"] = min(left, bottom, 1 - right, 1 - top)
        row["cropped"] = row["margin"] < 0
    return row


def _motion(rows):
    """Compare every pose with the first, including loops that return to rest."""
    first = rows[0]
    box = first["world_bounds"]
    scale = math.dist(box[:3], box[3:])
    position = first["camera_position"]
    rotation = first["camera_rotation"]
    opposite = [-v for v in rotation]  # q and -q describe the same rotation.
    translation = max(math.dist(position, r["camera_position"]) for r in rows)
    chord = max(
        min(math.dist(rotation, q), math.dist(opposite, q))
        for q in (r["camera_rotation"] for r in rows)
    )
    angle = 4 * math.asin(min(1, chord / 2))
    projection_change = max(
        math.dist(a, b)
        for r in rows
        for a, b in zip(first["projection"], r["projection"], strict=True)
    )
    return {
        "epsilon": MOTION_EPSILON,
        "camera_translation_m": translation,
        "camera_translation_relative": translation / scale,
        "camera_rotation_rad": angle,
        "projection_change": projection_change,
        "camera_moved": max(translation / scale, angle) > MOTION_EPSILON,
        "hero_motion": max(r["hero_motion"] for r in rows),
    }


def _check_render(context, settings, count, width):
    scene = context.scene
    render = scene.render
    fps = render.fps / render.fps_base
    if (scene.frame_start, scene.frame_end, scene.frame_step, fps) != (1, count, 1, 24):
        yield f"Expected frames 1 through {count} at 24 fps with step 1"
    if (render.resolution_x, render.resolution_y, render.resolution_percentage) != (
        width,
        width * 9 // 16,
        100,
    ):
        yield f"Expected {width} x {width * 9 // 16} at 100%"
    if render.use_border:
        border = [
            render.border_min_x,
            render.border_min_y,
            render.border_max_x,
            render.border_max_y,
        ]
        if border != [0, 0, 1, 1]:
            yield f"Render border {border} changes the output"
    if not context.view_layer.use:
        yield "Active view layer disabled for rendering"
    if render.engine != "CYCLES":
        yield "Expected Cycles render engine"
    else:
        cycles = scene.cycles
        if cycles.device != {"CPU": "CPU", "METAL": "GPU"}[settings["device"]]:
            yield "Cycles device does not match settings"
        samples = settings["samples"]
        if (
            cycles.samples != samples
            or context.view_layer.samples not in (0, samples)
            or cycles.use_adaptive_sampling
            or cycles.time_limit
        ):
            yield f"Expected {samples} fixed Cycles samples"
    if not math.isclose(scene.view_settings.exposure, settings["ev"], abs_tol=1e-5):
        yield "Exposure does not match settings"
    if (render.image_settings.file_format, render.image_settings.color_mode) != ("PNG", "RGB"):
        yield "Expected RGB PNG output"


def expected_lens(plan, framing):
    """Focal length contract independent of the scene builders."""
    if plan["family"] == "tabletop":
        base = 58
    elif plan["family"] == "landscape":
        base = 32 if {"mountain", "river"} & set(plan["subjects"]) else 36
    else:
        base = {"bounce": 50, "pendulum": 55, "roll": 54, "domino": 58}[plan["subjects"][0]]
    if type(framing) not in {int, float} or not 0.7 <= framing <= 2:
        raise ValueError("Invalid framing")
    return base / framing


def inspect_scene(bpy, plan, count, width, *, settings, plan_sha256):
    if not 2 <= count <= 240 or width * 9 // 16 < 1:
        raise ValueError("Invalid frame count or width")
    scene = bpy.context.scene
    render = scene.render
    rows, errors = [], []
    if scene.get("plan_sha256") != plan_sha256:
        errors.append("Saved plan SHA-256 does not match plan file")
    if (settings["frames"], settings["width"]) != (count, width):
        errors.append("Frame count or width disagrees with settings.json")
    _check_assets(bpy, plan["family"], settings["assets"], errors)
    objects = _framing_objects(scene, plan, errors)
    required = {obj.name for obj in objects if obj.name.startswith("Hero.")}
    report = {
        "passed": False,
        "errors": errors,
        "frames": rows,
        "version": bpy.app.version_string,
        "family": plan["family"],
        "camera": plan["camera"],
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "frame_step": scene.frame_step,
        "fps": render.fps / render.fps_base,
        "engine": render.engine,
        "render_samples": scene.cycles.samples if render.engine == "CYCLES" else None,
        "resolution": [render.resolution_x, render.resolution_y],
        "resolution_percentage": render.resolution_percentage,
        "object_count": len(scene.objects),
        "mesh_count": sum(obj.type == "MESH" for obj in scene.objects),
        "hero_count": len(objects),
        "material_count": len(
            {s.material for o in scene.objects for s in o.material_slots if s.material}
        ),
    }
    references = {}
    sun_reference = None
    render_errors = set()
    for number in range(1, count + 1):
        scene.frame_set(number)
        graph = bpy.context.evaluated_depsgraph_get()
        for error in _check_render(bpy.context, settings, count, width):
            if error not in render_errors:
                errors.append(f"Frame {number}: {error}")
                render_errors.add(error)
        renderable = set(_render_objects(bpy.context.view_layer.layer_collection))
        try:
            direction = _sun_direction(renderable, graph)
            if sun_reference is not None:
                moved = math.dist(sun_reference, direction) > MOTION_EPSILON
                if moved != plan["moving_light"]:
                    errors.append(
                        f"Frame {number}: Sun direction {'changed' if moved else 'did not change'}"
                    )
            if sun_reference is None or plan["moving_light"]:
                sun_reference = direction
            row = _frame(scene, number, graph, renderable, objects, references)
            row["sun_direction"] = direction
            if "framing" in settings and not math.isclose(
                row["lens_mm"], expected_lens(plan, settings["framing"]), abs_tol=1e-4
            ):
                errors.append(f"Frame {number}: focal length disagrees with framing")
        except ValueError as exc:
            errors.append(f"Frame {number}: {exc}")
            rows.append({"frame": number, "bbox": None, "error": str(exc)})
            continue
        rows.append(row)
        missing = required - row["heroes"].keys()
        if missing:
            errors.append(f"Frame {number}: non-renderable heroes {sorted(missing)}")
        visible = {_identity(name) for name, hero in row["heroes"].items() if hero["visible"]}
        outside = {_identity(name) for name in required} - visible
        if outside:
            errors.append(f"Frame {number}: heroes outside view {sorted(outside)}")
        if not row["visible_hero_count"]:
            errors.append(f"Frame {number}: no hero surface in view")

    valid = [r for r in rows if r.get("visible_hero_count")]
    if valid:
        motion = report["motion"] = _motion(valid)
        changed = motion["projection_change"] > MOTION_EPSILON
        if changed and plan["camera"] != "scan":
            errors.append("Unexpected camera projection change")
        if plan["camera"] == "locked":
            if motion["camera_moved"]:
                errors.append("Locked camera moved")
        elif plan["camera"] == "scan":
            if not changed:
                errors.append("No camera projection change for scan")
        elif not motion["camera_moved"]:
            errors.append("No camera motion")
        if plan["family"] == "kinetic" and motion["hero_motion"] <= MOTION_EPSILON:
            errors.append("No visible kinetic mesh motion")

        # Partial cropping, including intentional landscape overflow, is a
        # composition measurement for the controller, independent of integrity.
        report["framing"] = {
            "cropped_frames": [r["frame"] for r in valid if r["cropped"]],
            "depth_clipped_frames": [r["frame"] for r in valid if r["depth_clipped_samples"]],
            "min_margin": min(r["margin"] for r in valid),
            "min_height": min(r["bbox"][3] - r["bbox"][1] for r in valid),
            "max_clipped_fraction": max(r["clipped_samples"] / r["samples"] for r in valid),
            "bottom_z": min(r["bottom_z"] for r in valid),
            "top_z": max(r["top_z"] for r in valid),
        }
    report["passed"] = not errors
    return report


def main():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 4:
        raise ValueError("Expected -- plan.json geometry.json N WIDTH")
    plan_path, destination, count, width = args
    with Path(destination).open("x", encoding="utf-8") as output:
        try:
            import bpy

            path = Path(plan_path)
            raw = path.read_bytes()
            settings = json.loads(path.with_name("settings.json").read_text(encoding="utf-8"))
            report = inspect_scene(
                bpy,
                json.loads(raw),
                int(count),
                int(width),
                settings=settings,
                plan_sha256=hashlib.sha256(raw).hexdigest(),
            )
            payload = json.dumps(report, allow_nan=False)
        except Exception as exc:
            json.dump(
                {"passed": False, "errors": [f"{type(exc).__name__}: {exc}"], "frames": []}, output
            )
            raise
        output.write(payload + "\n")
    if not report["passed"]:
        raise RuntimeError(report["errors"][0])


if __name__ == "__main__":
    main()
