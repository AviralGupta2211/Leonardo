"""Read-only Blender 4.5 audit of the reopened Cycles card scene.

blender -b --factory-startup --disable-autoexec INPUT.blend --python-exit-code 1 \
    --python experiments/cards_audit.py -- INPUT.json FRESH-REPORT.json

Only measurements() and its adapters need Blender. The paper reader validates
the input contract. Motion and projection below are independent of both arms.
"""

import hashlib
import json
import math
import sys
from pathlib import Path

if __package__:
    from .paper_scene import load_scene
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from paper_scene import load_scene

FRAMES = 96
# Absolute per-component bounds for Blender's single precision transforms.
TOLERANCES = {"world": 1e-5, "projection": 1e-5, "normal": 1e-5, "radiance": 1e-5, "color": 1e-6}


class AuditError(ValueError):
    """Only controlled messages can appear in the public report."""


def require(condition, message):
    if not condition:
        raise AuditError(message)


def sample(track, frame):
    """Interpolate source endpoints and change +Y down to +Y up."""
    require(type(frame) is int and 1 <= frame <= FRAMES, "invalid frame")
    t = (frame - 1) / 95
    s = 3 * t**2 - 2 * t**3
    x, y, *rest = [(1 - s) * a + s * b for a, b in zip(*track, strict=True)]
    return (x, -y, *rest)


def project(camera, point):
    """Blender normalized image coordinates with origin at bottom left."""
    x, y, z = point
    cx, cy, cz = camera
    width = 0.8 * (cz - z)
    return 0.5 + (x - cx) / width, 0.5 + (y - cy) / (width * 9 / 16)


def linear_rgb(color):
    def decode(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return tuple(decode(v / 255) for v in bytes.fromhex(color[1:]))


def error(actual, expected):
    require(
        isinstance(actual, (list, tuple))
        and len(actual) == len(expected)
        and all(type(x) in (int, float) and math.isfinite(x) for x in actual),
        "invalid measurement",
    )
    return max(abs(x - y) for x, y in zip(actual, expected))


def check_plane(measured, rect, camera, color, maxima, label):
    """Match each face vertex and its projection to the same source corner."""
    emitter = color is None
    require(measured["visible_camera"] is (not emitter), label + " camera visibility")
    x, y, z, w, h, *energy = rect
    world, uv = measured["world"], measured["projected"]
    require(len(world) == len(uv) == 4, label + " corner count")

    def compare(kind, actual, target):
        delta = error(actual, target)
        require(delta <= TOLERANCES[kind], label + " " + kind)
        maxima[kind] = max(maxima[kind], delta)

    # Face order may start at any corner. Require a complete circuit with
    # the correct winding, even if a crossed quad has the right bounds.
    sign = -1 if emitter else 1
    compare("normal", measured["normal"], (0, 0, sign))
    sx = 1 if world[0][0] > x else -1
    sy = 1 if world[0][1] > y else -1
    for point, image in zip(world, uv):
        corner = (x + sx * w / 2, y + sy * h / 2, z)
        compare("world", point, corner)
        # A hidden emitter can lie in the camera plane, where perspective
        # coordinates are undefined. All receivers have positive depth.
        if camera[2] != z:
            compare("projection", image, project(camera, corner))
        sx, sy = -sign * sy, sign * sx

    if emitter:
        width, height, _ = (max(axis) - min(axis) for axis in zip(*world))
        compare("world", (width, height), (w, h))
        compare("radiance", measured["radiance"], (energy[0],) * 3)
    else:
        albedo = linear_rgb(color)
        compare("color", measured["albedo"], albedo)
        compare("color", measured["fill"], tuple(0.34 * c for c in albedo))


def validate(source, rows):
    """Check a load_scene result against ordered evaluated measurements."""
    checked = 0
    maxima = dict.fromkeys(TOLERANCES, 0.0)
    try:
        layers = source["layers"]
        require(
            all(type(p["pattern"]) is int and p["pattern"] == 0 for p in layers),
            "expected solid colors",
        )
        for frame, row in enumerate(rows, 1):
            require(
                frame <= FRAMES and type(row["frame"]) is int and row["frame"] == frame,
                "unexpected frame",
            )
            camera = sample(source["camera"], frame)
            delta = error(row["camera"], camera)
            require(delta <= TOLERANCES["world"], "camera position")
            maxima["world"] = max(maxima["world"], delta)
            expected = {
                "ground": ((0, 0, 0, 100, 100), source["ground"], "ground"),
                "emitter": (sample(source["light"], frame), None, "emitter"),
            }
            for i, layer in enumerate(layers, 1):
                expected["plate:" + layer["id"]] = (
                    sample(layer["motion"], frame),
                    layer["color"],
                    f"plate {i}",
                )
            planes = row["planes"]
            require(planes.keys() == expected.keys(), "plane inventory")
            for name, (rect, color, label) in expected.items():
                check_plane(planes[name], rect, camera, color, maxima, label)
            checked = frame
        require(checked == FRAMES, "expected 96 frames")
    except AuditError as exc:
        return {
            "passed": False,
            "frames_checked": checked,
            "failures": [f"frame {checked + 1} {exc}"],
        }
    except (
        LookupError,
        TypeError,
        ValueError,
        ArithmeticError,
        AttributeError,
        RuntimeError,
        ReferenceError,
    ):
        return {
            "passed": False,
            "frames_checked": checked,
            "failures": [f"frame {checked + 1} invalid measurement"],
        }
    return {
        "passed": True,
        "frames_checked": checked,
        "plate_count": len(layers),
        "failures": [],
        "tolerances": TOLERANCES.copy(),
        **{f"max_{kind}_error": value for kind, value in maxima.items()},
    }


def check_settings(scene):
    r, view = scene.render, scene.view_settings
    require(
        (scene.frame_start, scene.frame_end, scene.frame_step) == (1, FRAMES, 1)
        and r.fps / r.fps_base == 24
        and r.frame_map_old == r.frame_map_new,
        "timing",
    )
    require(
        r.engine == "CYCLES"
        and not r.use_motion_blur
        and not scene.cycles.use_denoising
        and not scene.cycles.use_adaptive_sampling
        and scene.cycles.pixel_filter_type == "BOX"
        and (scene.cycles.filter_width if hasattr(scene.cycles, "filter_width") else r.filter_size)
        == 1
        and scene.cycles.max_bounces == 0
        and not scene.use_nodes,
        "Cycles settings",
    )
    require(
        r.resolution_x * 9 == r.resolution_y * 16
        and r.pixel_aspect_x == r.pixel_aspect_y
        and r.resolution_percentage == 100
        and not r.use_border
        and r.image_settings.file_format == "PNG"
        and r.image_settings.color_mode == "RGB"
        and r.image_settings.color_depth == "8"
        and r.dither_intensity == 0,
        "image settings",
    )
    require(
        scene.display_settings.display_device == "sRGB"
        and view.view_transform == "Standard"
        and view.look == "None"
        and view.exposure == 0
        and view.gamma == 1
        and not view.use_curve_mapping,
        "color management",
    )


def check_camera(camera):
    data = camera.data
    require(
        data.type == "PERSP"
        and data.sensor_fit == "HORIZONTAL"
        and data.sensor_width == 36
        and data.lens == 45
        and data.shift_x == data.shift_y == 0
        and not data.dof.use_dof,
        "camera optics",
    )
    for i, axis in enumerate(camera.matrix_world.to_3x3().normalized()):
        require(
            error(tuple(axis), tuple(int(i == j) for j in range(3))) <= TOLERANCES["normal"],
            "camera orientation",
        )


def check_keys(obj):
    """Inspect the single-slot 4.5 actions used by the saved card objects."""
    data = obj.animation_data
    require(data and data.action, "missing transform action")
    paths = ("location",) if obj.type == "CAMERA" else ("location", "scale")
    required = {(path, i) for path in paths for i in range(3)}
    for curve in data.action.fcurves:
        channel = curve.data_path, curve.array_index
        if channel in required:
            points = curve.keyframe_points
            require(
                not curve.mute
                and len(points) == FRAMES
                and all(
                    p.co[0] == f and p.interpolation == "LINEAR" for f, p in enumerate(points, 1)
                ),
                "expected linear keys on every frame",
            )
            required.remove(channel)
    require(not required, "missing transform channel")


def upstream(socket):
    require(len(socket.links) == 1, "missing shader")
    link = socket.links[0]
    require(link.is_valid and not link.is_muted and not link.from_node.mute, "inactive shader")
    return link.from_node


def surface(block, graph):
    require(block and block.use_nodes, "expected shader nodes")
    # Material slots on evaluated objects can already point to a copy.
    # Evaluate the owner ID to get its animated embedded shader tree.
    tree = block.original.evaluated_get(graph).node_tree
    output = tree.get_output_node("CYCLES")
    require(output and not output.mute and not output.inputs["Volume"].is_linked, "shader output")
    displacement = output.inputs.get("Displacement")
    require(not displacement or not displacement.is_linked, "material displacement")
    return upstream(output.inputs["Surface"])


def constant(socket):
    if not socket.is_linked:
        return socket.default_value
    node = upstream(socket)
    require(node.type in {"VALUE", "RGB"}, "expected constant shader input")
    return node.outputs[0].default_value


def radiance(node):
    color = constant(node.inputs["Color"])
    strength = constant(node.inputs["Strength"])
    return tuple(c * strength for c in color[:3])


def check_world(world, graph):
    if world is None:
        return
    if world.use_nodes:
        background = surface(world, graph)
        require(background.type == "BACKGROUND", "world shader")
        rgb = radiance(background)
    else:
        rgb = tuple(world.evaluated_get(graph).color)
    require(rgb == (0, 0, 0), "expected black world")


def measure_material(node, emitter):
    if emitter:
        require(node.type == "EMISSION", "emitter shader")
        return {"radiance": radiance(node)}
    require(node.type == "ADD_SHADER", "expected opaque receiver")
    branches = {branch.type: branch for branch in map(upstream, node.inputs)}
    require(branches.keys() == {"BSDF_DIFFUSE", "EMISSION"}, "receiver shaders")
    diffuse = branches["BSDF_DIFFUSE"]
    require(
        constant(diffuse.inputs["Roughness"]) == 0 and not diffuse.inputs["Normal"].is_linked,
        "expected flat Lambertian receiver",
    )
    fill = branches["EMISSION"]
    gate = fill.inputs["Strength"]
    if gate.is_linked:
        require(
            upstream(gate).type == "LIGHT_PATH"
            and gate.links[0].from_socket.name == "Is Camera Ray",
            "invalid fill gate",
        )
        rgb = tuple(constant(fill.inputs["Color"])[:3])
    else:
        rgb = radiance(fill)
    return {
        "albedo": tuple(constant(diffuse.inputs["Color"])[:3]),
        "fill": rgb,
        "camera_only": gate.is_linked,
    }


def measure_plane(scene, graph, camera, obj):
    from bpy_extras.object_utils import world_to_camera_view

    emitter = obj.name == "emitter"
    require(
        obj.type == "MESH"
        and not obj.hide_render
        and not obj.is_holdout
        and not obj.is_shadow_catcher
        and obj.visible_diffuse
        and (emitter or obj.visible_shadow),
        "invalid or hidden plane",
    )
    mesh = obj.data
    require(len(mesh.vertices) == 4 and len(mesh.polygons) == 1, "expected one quad")
    face = mesh.polygons[0]
    require(len(face.vertices) == len(set(face.vertices)) == 4, "degenerate quad")
    matrix = obj.matrix_world
    vertices = [matrix @ mesh.vertices[i].co for i in face.vertices]
    normal = matrix.to_3x3().inverted().transposed() @ face.normal
    projected = [world_to_camera_view(scene, camera, v) for v in vertices]
    if not emitter:
        require(
            all(camera.data.clip_start < p.z < camera.data.clip_end for p in projected),
            "clipped receiver",
        )
    material = obj.material_slots[face.material_index].material
    require(
        material and material.cycles.emission_sampling == ("FRONT" if emitter else "NONE"),
        "emission sampling",
    )
    attributes = measure_material(surface(material, graph), emitter)
    if not emitter and "legacy_fill" in scene:
        require(attributes["camera_only"] != bool(scene["legacy_fill"]), "fill scope")
    return {
        "visible_camera": obj.visible_camera,
        "world": [tuple(v) for v in vertices],
        "projected": [(p.x, p.y) for p in projected],
        "normal": tuple(normal.normalized()),
        **attributes,
    }


def measurements(source_hash, modes):
    import bpy

    scene = bpy.context.scene
    require(bpy.app.version[:2] == (4, 5), "expected Blender 4.5")
    embedded = scene.get("source_json")
    require(
        isinstance(embedded, str)
        and hashlib.sha256(embedded.encode("utf8")).hexdigest() == source_hash
        and scene.get("source_sha256") == source_hash,
        "embedded source mismatch",
    )
    require(not bpy.context.view_layer.material_override, "material override")
    for obj in scene.objects:
        if obj.name != "ground":
            check_keys(obj)
    for frame in range(1, FRAMES + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        check_settings(scene)
        check_world(scene.world, graph)
        require(scene.camera and scene.camera.name == "camera", "missing active camera")
        camera = scene.camera.evaluated_get(graph)
        check_camera(camera)
        planes = {}
        for obj in scene.objects:
            if obj == scene.camera:
                continue
            require(
                obj.visible_get()
                and any(not c.hide_render for c in obj.users_collection)
                and not any(m.show_render != m.show_viewport for m in obj.modifiers),
                "viewport differs from render",
            )
            planes[obj.name] = measure_plane(scene, graph, camera, obj.evaluated_get(graph))
            if obj.name != "emitter":
                modes.add(planes[obj.name]["camera_only"])
                require(len(modes) == 1, "inconsistent fill scope")
        yield {
            "frame": scene.frame_current,
            "camera": tuple(camera.matrix_world.translation),
            "planes": planes,
        }


def main():
    import bpy

    if "--" not in sys.argv or len(sys.argv) - sys.argv.index("--") != 3:
        raise ValueError("expected -- INPUT.json FRESH-REPORT.json")
    source, output = map(Path, sys.argv[-2:])
    require(source.suffix.lower() == output.suffix.lower() == ".json", "expected JSON paths")
    try:
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        plan = load_scene(source)
        project = Path(bpy.data.filepath)
        with project.open("rb") as handle:
            blend_hash = hashlib.file_digest(handle, "sha256").hexdigest()
        modes = set()
        report = validate(plan, measurements(source_hash, modes))
        if report["passed"]:
            require(len(modes) == 1, "empty fill scope")
            report.update(camera_only_fill=modes.pop(), unit_box_filter=True)
        require(hashlib.sha256(source.read_bytes()).hexdigest() == source_hash, "source changed")
        report.update(source_sha256=source_hash, blend_sha256=blend_hash)
    except (OSError, ValueError, RuntimeError, ArithmeticError, RecursionError):
        report = {"passed": False, "frames_checked": 0, "failures": ["invalid source or project"]}
    with output.open("x", encoding="utf8") as dest:
        json.dump(report, dest, indent=2, allow_nan=False)
        dest.write("\n")
    if not report["passed"]:
        raise RuntimeError("Cards audit failed")


if __name__ == "__main__":
    main()
