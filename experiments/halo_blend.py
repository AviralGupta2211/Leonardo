"""Editable Halo shot and read-only Blender 4.5 reopen audit. No rendering.

Use fresh output names. The receipt measures fidelity at integer frames.
It also counts analytic light spheres intersecting the 16:9 view, without
occlusion testing. Placement comes from the input, never from visibility tricks.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
    -P experiments/halo_blend.py -- build poses.json shot.blend
blender -b --factory-startup --disable-autoexec shot.blend --python-exit-code 1 \
    -P experiments/halo_blend.py -- check poses.json receipt.json
"""

import hashlib
import json
import math
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

FRAMES = 96
SEGMENTS, RINGS = 256, 128
WIDTH, HEIGHT = 640, 360
SENSOR_HEIGHT = 36
BLACK = (0, 0, 0)


class Mismatch(ValueError):
    """Only fixed labels, never source strings or paths, go in the receipt."""


def require(ok, label):
    if not ok:
        raise Mismatch(label)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def number(x):
    return type(x) in (int, float) and abs(x) <= 3.4e38


def vector(v, color=False):
    require(isinstance(v, list) and len(v) == 3 and all(map(number, v)), "finite triple")
    if color:
        require(min(v) >= 0, "negative color")


def spheres(pose):
    for group, prefix in (("objects", "Object:"), ("lights", "Light:")):
        for item in pose[group]:
            yield prefix + item["id"], item


def prepare(raw):
    data = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(data, dict) and set(data) == {"version", "frames"}, "pose document")
    require(type(data["version"]) is int and data["version"] == 1, "version")
    poses = data["frames"]
    require(isinstance(poses, list) and len(poses) == FRAMES, "expected 96 poses")
    for i, p in enumerate(poses, 1):
        keys = {"frame", "eye", "target", "vfov", "floor", "objects", "lights"}
        require(isinstance(p, dict) and set(p) == keys, "pose fields")
        require(type(p["frame"]) is int and p["frame"] == i, "frame sequence")
        vector(p["eye"])
        vector(p["target"])
        require(p["eye"] != p["target"], "camera direction")
        require(number(p["vfov"]) and 0 < p["vfov"] < 180, "vertical FOV")
        require(focal_length(p) >= 1, "vertical FOV exceeds Blender lens range")
        floor = p["floor"]
        require(isinstance(floor, dict) and set(floor) == {"diffuse", "mirror"}, "floor")
        for color in floor.values():
            vector(color, True)
        fixed = {}
        for group, colors in (("objects", ("diffuse", "mirror")), ("lights", ("emission",))):
            require(isinstance(p[group], list), "sphere list")
            for item in p[group]:
                fields = {"id", "center", "radius", *colors}
                require(isinstance(item, dict) and set(item) == fields, "sphere fields")
                name = item["id"]
                require(isinstance(name, str) and name and "\0" not in name, "sphere id")
                require(len(name.encode()) <= 63 - len(group), "Blender name length")
                require((group, name) not in fixed, "duplicate sphere id")
                vector(item["center"])
                require(number(item["radius"]) and item["radius"] > 0, "sphere radius")
                for key in colors:
                    vector(item[key], True)
                fixed[group, name] = (item["radius"], item.get("diffuse"), item.get("mirror"))
        if i == 1:
            baseline = fixed
        require(fixed == baseline and floor == poses[0]["floor"], "identity, radius or material")
    return poses


def focal_length(p):
    return SENSOR_HEIGHT / (2 * math.tan(math.radians(p["vfov"]) / 2))


def floor_extent(poses):
    """Bound all downward frusta including their top corners, plus reflection room."""
    extent = 4096.0
    for p in poses:
        x, y, z = p["eye"]
        dx, dy, dz = (a - b for a, b in zip(p["target"], p["eye"]))
        h = math.tan(math.radians(p["vfov"]) / 2)
        # Minimum downward component of a ray with unit forward component.
        down = (-dz - h * math.hypot(dx, dy)) / math.hypot(dx, dy, dz)
        extent = max(extent, 2 * max(map(abs, p["eye"])))
        if down > 0 and z > 0:
            distance = z * math.hypot(1, h, h * WIDTH / HEIGHT) / down
            extent = max(extent, 2 * (max(abs(x), abs(y)) + distance))
        for _, item in spheres(p):
            extent = max(extent, 2 * (max(map(abs, item["center"])) + item["radius"]))
    return extent


def settings(scene):
    yield scene, {"frame_start": 1, "frame_end": FRAMES, "frame_step": 1, "use_nodes": False}
    yield (
        scene.render,
        {
            "engine": "CYCLES",
            "resolution_x": WIDTH,
            "resolution_y": HEIGHT,
            "resolution_percentage": 100,
            "pixel_aspect_x": 1,
            "pixel_aspect_y": 1,
            "fps": 24,
            "fps_base": 1,
            "use_motion_blur": False,
            "use_border": False,
            "film_transparent": False,
            "dither_intensity": 0,
            "use_sequencer": False,
            "use_compositing": False,
        },
    )
    yield (
        scene.render.image_settings,
        {"file_format": "PNG", "color_mode": "RGB", "color_depth": "8"},
    )
    yield scene.display_settings, {"display_device": "sRGB"}
    yield (
        scene.view_settings,
        {
            "view_transform": "Standard",
            "look": "None",
            "exposure": 0,
            "gamma": 1,
            "use_curve_mapping": False,
            "use_white_balance": False,
        },
    )
    yield (
        scene.cycles,
        {
            "device": "CPU",
            "pixel_filter_type": "BOX",
            "filter_width": 1,
            "film_exposure": 1,
            "use_denoising": False,
            "use_adaptive_sampling": False,
            "use_fast_gi": False,
            "max_bounces": 3,
            "min_light_bounces": 3,
            "glossy_bounces": 3,
            "diffuse_bounces": 0,
            "transmission_bounces": 0,
            "volume_bounces": 0,
            "transparent_max_bounces": 0,
            "blur_glossy": 0,
            "sample_clamp_direct": 0,
            "sample_clamp_indirect": 0,
        },
    )


def unit_sphere():
    """UV topology, with exact poles and no duplicated seam."""
    verts = [(0, 0, 1)]
    faces = []
    for ring in range(1, RINGS):
        a = math.pi * ring / RINGS
        for j in range(SEGMENTS):
            b = math.tau * j / SEGMENTS
            verts.append((math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a)))
            k = len(verts) - 1
            n = k + 1 if j + 1 < SEGMENTS else k + 1 - SEGMENTS
            if ring == 1:
                faces.append((0, k, n))
            else:
                faces.append((k - SEGMENTS, k, n, n - SEGMENTS))
            if ring == RINGS - 1:
                faces.append((n, k, 1 + SEGMENTS * (RINGS - 1)))
    verts.append((0, 0, -1))
    return verts, faces


def ground(extent):
    return [(x * extent, y * extent, 0) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def add_material(obj, spec):
    import bpy

    mat = bpy.data.materials.new(obj.name)
    obj.material_slots[0].link = "OBJECT"
    obj.active_material = mat
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.location = (x, y)
        return n

    output = node("OutputMaterial", 400, 0)
    if "emission" in spec:
        mat.cycles.emission_sampling = "FRONT"
        shader = node("Emission", 100, 0)
        shader.inputs["Strength"].default_value = 1
    else:
        mat.cycles.emission_sampling = "NONE"
        diffuse = node("BsdfDiffuse", -200, 160)
        diffuse.inputs["Color"].default_value = (*spec["diffuse"], 1)
        diffuse.inputs["Roughness"].default_value = 0
        glossy = node("BsdfAnisotropic", -200, -100)
        glossy.distribution = "GGX"
        glossy.inputs["Color"].default_value = (*spec["mirror"], 1)
        glossy.inputs["Roughness"].default_value = 0
        glossy.inputs["Anisotropy"].default_value = 0
        shader = node("AddShader", 100, 0)
        tree.links.new(diffuse.outputs[0], shader.inputs[0])
        tree.links.new(glossy.outputs[0], shader.inputs[1])
    tree.links.new(shader.outputs[0], output.inputs["Surface"])
    if "emission" in spec:
        return shader.inputs["Color"]


def populate(scene, poses):
    import bpy
    from mathutils import Matrix, Vector

    for owner, values in settings(scene):
        for key, value in values.items():
            setattr(owner, key, value)
    scene.world = bpy.data.worlds.new("Black")
    scene.world.use_nodes = False
    scene.world.color = BLACK

    def link(name, data):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        require(obj.name == name, "Blender renamed object")
        return obj

    extent = floor_extent(poses)
    lens = bpy.data.cameras.new("Camera")
    lens.type, lens.sensor_fit, lens.sensor_height = "PERSP", "VERTICAL", SENSOR_HEIGHT
    lens.dof.use_dof = False
    lens.clip_start, lens.clip_end = 0.0001, 4 * extent
    camera = scene.camera = link("Camera", lens)
    camera.rotation_mode = "QUATERNION"
    floor = bpy.data.meshes.new("Floor")
    floor.from_pydata(ground(extent), [], [(0, 1, 2, 3)])
    floor.materials.append(None)
    add_material(link("Floor", floor), poses[0]["floor"])
    ball = bpy.data.meshes.new("Unit sphere")
    verts, faces = unit_sphere()
    ball.from_pydata(verts, [], faces, shade_flat=False)
    ball.shade_smooth()
    ball.normals_split_custom_set_from_vertices(verts)
    ball.materials.append(None)
    colors = {}
    for name, item in spheres(poses[0]):
        obj = link(name, ball)
        obj.scale = (item["radius"],) * 3
        colors[name] = add_material(obj, item)

    previous = None
    for p in poses:
        frame = p["frame"]
        camera.location = p["eye"]
        back = Vector(tuple(a - b for a, b in zip(p["eye"], p["target"]))).normalized()
        right = Vector((0, 0, 1)).cross(back)
        right = right.normalized() if right.length else Vector((1, 0, 0))
        rotation = Matrix((right, back.cross(right), back)).transposed().to_quaternion()
        if previous and previous.dot(rotation) < 0:
            rotation.negate()
        previous = rotation
        camera.rotation_quaternion = rotation
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_quaternion", frame=frame)
        lens.lens = focal_length(p)
        lens.keyframe_insert("lens", frame=frame)
        for name, item in spheres(p):
            obj = scene.objects[name]
            obj.location = item["center"]
            obj.keyframe_insert("location", frame=frame)
            if "emission" in item:
                colors[name].default_value = (*item["emission"], 1)
                colors[name].keyframe_insert("default_value", frame=frame)
    # Blender 4.5 shares an action between the camera object and lens datablock.
    for action in bpy.data.actions:
        for bag in action.layers[0].strips[0].channelbags:
            for curve in bag.fcurves:
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
    scene.frame_set(1)


def close(actual, expected, label):
    require(
        all(
            math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)
            for a, b in zip(actual, expected, strict=True)
        ),
        label,
    )


def check_keys(owner, **channels):
    anim = owner.animation_data
    require(anim and anim.action and not anim.drivers and not anim.nla_tracks, "animation")
    curves = anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves
    expected = {(k, i) for k, size in channels.items() for i in range(size)}
    require({(c.data_path, c.array_index) for c in curves} == expected, "animation channels")
    for curve in curves:
        points = curve.keyframe_points
        require(
            not curve.mute
            and not curve.modifiers
            and len(points) == FRAMES
            and all(k.co.x == i and k.interpolation == "LINEAR" for i, k in enumerate(points, 1)),
            "sampled keys",
        )


def check_mesh(mesh, extent=None):
    import numpy as np

    require(not mesh.shape_keys and not mesh.animation_data, "static geometry")
    verts, faces = unit_sphere() if extent is None else (ground(extent), [(0, 1, 2, 3)])
    coords = np.empty((len(verts), 3), dtype=np.float32)
    require(len(mesh.vertices) == len(verts) and len(mesh.polygons) == len(faces), "mesh size")
    mesh.vertices.foreach_get("co", coords.ravel())
    require(np.array_equal(coords, np.asarray(verts, dtype=np.float32)), "mesh vertices")
    require(
        all(
            tuple(p.vertices) == f and p.use_smooth == (extent is None) and p.material_index == 0
            for p, f in zip(mesh.polygons, faces)
        ),
        "mesh faces",
    )
    normals = np.empty((len(mesh.loops), 3), dtype=np.float32)
    mesh.corner_normals.foreach_get("vector", normals.ravel())
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    target = coords[indices] if extent is None else (0, 0, 1)
    # Blender quantizes custom loop normals on storage.
    error = float(np.max(np.linalg.norm(normals - target, axis=1)))
    require(error < 0.0003, "mesh normals")
    return error


def check_material(obj, spec):
    mat = obj.active_material
    require(mat and mat.use_nodes and not mat.animation_data, "material")
    tree = mat.node_tree
    nodes = {n.type: n for n in tree.nodes}
    light = "emission" in spec
    kinds = {"EMISSION"} if light else {"BSDF_DIFFUSE", "BSDF_GLOSSY", "ADD_SHADER"}
    require(
        set(nodes) == kinds | {"OUTPUT_MATERIAL"}
        and len(tree.nodes) == len(nodes)
        and not any(n.mute for n in tree.nodes),
        "shader nodes",
    )
    require(mat.cycles.emission_sampling == ("FRONT" if light else "NONE"), "emission sampling")
    out = nodes["OUTPUT_MATERIAL"]
    require(out.is_active_output and out.target == "ALL", "shader output")

    def connected(socket, source):
        require(
            len(socket.links) == 1
            and not socket.links[0].is_muted
            and socket.links[0].from_socket == nodes[source].outputs[0],
            "shader links",
        )

    connected(out.inputs["Surface"], "EMISSION" if light else "ADD_SHADER")
    require(len(tree.links) == (1 if light else 3), "shader links")
    if light:
        emission = nodes["EMISSION"]
        require(emission.inputs["Strength"].default_value == 1, "emission strength")
        color = emission.inputs["Color"]
        check_keys(tree, **{color.path_from_id("default_value"): 4})
        return emission.name
    require(not tree.animation_data, "animated surface")
    for i, (kind, key) in enumerate((("BSDF_DIFFUSE", "diffuse"), ("BSDF_GLOSSY", "mirror"))):
        connected(nodes["ADD_SHADER"].inputs[i], kind)
        inputs = nodes[kind].inputs
        close(inputs["Color"].default_value, (*spec[key], 1), key)
        require(inputs["Roughness"].default_value == 0, "roughness")
    glossy = nodes["BSDF_GLOSSY"]
    require(
        glossy.distribution == "GGX" and glossy.inputs["Anisotropy"].default_value == 0,
        "mirror distribution",
    )


def check_transform(obj, center, radius):
    close(obj.matrix_world.translation, center, "position")
    for i, row in enumerate(obj.matrix_world.to_3x3()):
        close(row, [radius if j == i else 0 for j in range(3)], "scale or rotation")


def check_camera(scene, camera, pose, extent):
    lens = camera.data
    require(
        lens.type == "PERSP"
        and lens.sensor_fit == "VERTICAL"
        and not lens.dof.use_dof
        and lens.shift_x == lens.shift_y == 0,
        "pinhole",
    )
    close((lens.clip_start, lens.clip_end), (0.0001, 4 * extent), "clipping")
    world = camera.matrix_world
    close(world.translation, pose["eye"], "eye")
    x, y, z = (a - b for a, b in zip(pose["target"], pose["eye"]))
    length, horizontal = math.hypot(x, y, z), math.hypot(x, y)
    right = (y / horizontal, -x / horizontal, 0) if horizontal else (1, 0, 0)
    close(world.col[0][:3], right, "camera roll")
    close(
        world.col[1][:3], (right[1] * z / length, -right[0] * z / length, horizontal / length), "up"
    )
    close(world.col[2][:3], (-x / length, -y / length, -z / length), "aim")
    # Check Blender's effective projection, independent of the lens formula used to key it.
    h = math.tan(math.radians(pose["vfov"]) / 2)
    w = h * WIDTH / HEIGHT
    corners = lens.view_frame(scene=scene)
    for corner in corners:
        close((abs(corner.x / corner.z), abs(corner.y / corner.z)), (w, h), "field of view")
    rays = [world.to_3x3() @ (c / -c.z) for c in corners]
    if world.translation.z > 0 and all(ray.z < 0 for ray in rays):
        for ray in rays:
            depth = -world.translation.z / ray.z
            hit = world.translation + depth * ray
            require(
                lens.clip_start < depth < lens.clip_end and max(abs(hit.x), abs(hit.y)) < extent,
                "floor coverage",
            )


def view_distance(x, y, depth, vfov):
    """Distance from a camera-space point to the closed forward viewing pyramid."""
    h = math.tan(math.radians(vfov) / 2)
    w = h * WIDTH / HEIGHT
    x, y = abs(x), abs(y)
    # For each forward depth t the nearest point is the clamp to its rectangle.
    # Minimize the piecewise quadratic for interior, each side, corner and apex.
    depths = (
        0,
        depth,
        (depth + x * w) / (1 + w * w),
        (depth + y * h) / (1 + h * h),
        (depth + x * w + y * h) / (1 + w * w + h * h),
    )
    return min(
        math.hypot(max(x - t * w, 0), max(y - t * h, 0), depth - t) for t in depths if t >= 0
    )


def audit(bpy, poses, report):
    scene = bpy.context.scene
    for owner, values in settings(scene):
        for key, value in values.items():
            require(getattr(owner, key) == value, key)
    require(
        not scene.animation_data
        and scene.world
        and not scene.world.use_nodes
        and not scene.world.animation_data
        and tuple(scene.world.color) == BLACK,
        "black world",
    )
    require(
        len(scene.view_layers) == 1 and not scene.view_layers[0].material_override, "view layer"
    )
    objects = scene.objects
    items = dict(spheres(poses[0]))
    require(set(objects.keys()) == {"Floor", "Camera", *items}, "scene inventory")
    extent = floor_extent(poses)
    camera = objects["Camera"]
    check_keys(camera, location=3, rotation_quaternion=4)
    check_keys(camera.data, lens=1)
    check_mesh(objects["Floor"].data, extent)
    require(not objects["Floor"].animation_data, "static floor")
    shared = None
    lamps = {}
    for name, spec in {"Floor": poses[0]["floor"], **items}.items():
        obj = objects[name]
        require(
            obj.type == "MESH"
            and not obj.modifiers
            and not obj.constraints
            and obj.name in scene.collection.objects
            and len(obj.material_slots) == 1,
            "mesh object",
        )
        emitter = check_material(obj, spec)
        if emitter:
            lamps[name] = emitter
        if name != "Floor":
            check_keys(obj, location=3)
            if shared is None:
                shared = obj.data
                report["max_radial_normal_error"] = check_mesh(shared)
            require(obj.data == shared, "shared sphere")
    report.update(
        objects=len(items) - len(lamps),
        lights=len(lamps),
        floor_half_extent=extent,
        sphere_segments=SEGMENTS,
        sphere_rings=RINGS,
        primary_view_light_intersections=0,
        resolution=[WIDTH, HEIGHT],
        fps=scene.render.fps,
    )
    for p in poses:
        scene.frame_set(p["frame"])
        graph = bpy.context.evaluated_depsgraph_get()
        require(scene.frame_current_final == p["frame"] and scene.camera == camera, "camera time")
        cam = camera.evaluated_get(graph)
        check_camera(scene, cam, p, extent)
        to_camera = cam.matrix_world.inverted()
        for name, item in [("Floor", {"center": (0, 0, 0), "radius": 1}), *spheres(p)]:
            obj = objects[name].evaluated_get(graph)
            require(
                not obj.hide_render
                and obj.visible_camera
                and obj.visible_glossy
                and obj.visible_diffuse
                and obj.visible_shadow
                and not obj.is_holdout
                and not obj.is_shadow_catcher,
                "ray visibility",
            )
            check_transform(obj, item["center"], item["radius"])
            if name in lamps:
                node = obj.active_material.node_tree.nodes[lamps[name]]
                close(node.inputs["Color"].default_value, (*item["emission"], 1), "radiance")
                x, y, z = to_camera @ obj.matrix_world.translation
                if view_distance(x, y, -z, p["vfov"]) <= item["radius"]:
                    report["primary_view_light_intersections"] += 1
        report["frames_checked"] = p["frame"]


def build(source, output):
    import bpy

    poses = prepare(source.read_bytes())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    populate(bpy.context.scene, poses)
    # As in cards_blender, publish the completed file without overwriting another job.
    with TemporaryDirectory(dir=output.parent.resolve()) as directory:
        staged = Path(directory) / "halo.blend"
        status = bpy.ops.wm.save_as_mainfile(filepath=str(staged), copy=True, relative_remap=False)
        require("FINISHED" in status, "save failed")
        os.link(staged, output)


def check(source, output):
    import bpy

    report = {"version": 1, "passed": False, "frames_checked": 0, "blender": bpy.app.version_string}
    try:
        blend = Path(bpy.data.filepath)
        require(bpy.data.is_saved and blend.is_file(), "saved project")
        with blend.open("rb") as stream:
            report["blend_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        raw = source.read_bytes()
        report["poses_sha256"] = hashlib.sha256(raw).hexdigest()
        audit(bpy, prepare(raw), report)
        report["passed"] = True
    except Exception as exc:
        report["failure"] = str(exc) if isinstance(exc, Mismatch) else type(exc).__name__
        raise
    finally:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    import bpy

    command, src, dst = sys.argv[sys.argv.index("--") + 1 :]
    source, output = Path(src), Path(dst)
    require(bpy.app.version[:2] == (4, 5), "requires Blender 4.5")
    require(
        command in ("build", "check")
        and source.suffix.lower() == ".json"
        and output.suffix == (".blend" if command == "build" else ".json"),
        "arguments",
    )
    if os.path.lexists(output):
        raise FileExistsError(output)
    (build if command == "build" else check)(source, output)
