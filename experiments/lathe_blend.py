"""Editable Lathe export and integer-frame audit for Blender 4.5. No rendering.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
    -P experiments/lathe_blend.py -- build source.json shot.blend
blender -b --factory-startup --disable-autoexec shot.blend --python-exit-code 1 \
    -P experiments/lathe_blend.py -- check source.json receipt.json

Use fresh destinations. Input feasibility (including profile simplicity and
light clearance) belongs to the study validator. Finishes approximate surface
texture with small variations in roughness in object space. Object and surface
names are source IDs. Identical profiles share a mesh with object material slots.
Receipt geometry counts include each distinct mesh once.
"""

import hashlib
import json
import math
import os
import sys
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory

FRAMES, SEGMENTS, RINGS = 96, 192, 96
WIDTH, HEIGHT = 1920, 1080
WORLD = (0.065, 0.085, 0.115)
SENSOR = 36
FINISH_SCALE = {1: 20, 2: 145, 3: 52}


class Mismatch(ValueError):
    """Only fixed labels from this script may appear in a receipt."""


def require(ok, label):
    if not ok:
        raise Mismatch(label)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def number(x):
    return type(x) in (int, float) and abs(x) <= 3.4e38


def vector(row, size):
    require(isinstance(row, list) and len(row) == size and all(map(number, row)), "numeric row")


def identifier(name):
    require(
        isinstance(name, str) and 1 <= len(name) <= 50 and name.isascii() and name.isprintable(),
        "Blender id",
    )


def poses(rows, size):
    require(isinstance(rows, list) and len(rows) == FRAMES, "expected 96 samples")
    for row in rows:
        vector(row, size)


def focal_length(degrees):
    return SENSOR / (2 * math.tan(math.radians(degrees) / 2))


def prepare(raw):
    data = json.loads(raw, object_pairs_hook=unique)
    require(set(data) == {"version", "name", "materials", "objects", "lights", "camera"}, "schema")
    require(type(data["version"]) is int and data["version"] == 1, "version")
    require(isinstance(data["name"], str) and "\0" not in data["name"], "name")
    materials, bodies, lights = data["materials"], data["objects"], data["lights"]
    require(isinstance(materials, dict) and 1 <= len(materials) <= 32, "material count")
    require(isinstance(bodies, list) and 1 <= len(bodies) <= 128, "object count")
    require(isinstance(lights, list) and 1 <= len(lights) <= 4, "light count")
    for name, spec in materials.items():
        identifier(name)
        require(set(spec) == {"base", "metal", "rough", "finish"}, "material fields")
        vector(spec["base"], 3)
        require(0 <= min(spec["base"]) and max(spec["base"]) <= 1, "base color")
        require(number(spec["metal"]) and 0 <= spec["metal"] <= 1, "metal")
        require(number(spec["rough"]) and 0.1 <= spec["rough"] <= 1, "roughness")
        require(type(spec["finish"]) is int and spec["finish"] in range(4), "finish")
    names = set()
    for item in bodies + lights:
        identifier(item["id"])
        require(item["id"] not in names, "duplicate object id")
        names.add(item["id"])
    for body in bodies:
        require(set(body) == {"id", "profile", "material", "poses"}, "body fields")
        require(body["material"] in materials, "material reference")
        profile = body["profile"]
        require(isinstance(profile, list) and 3 <= len(profile) <= 96, "profile size")
        for point in profile:
            vector(point, 2)
            require(point[0] >= 0, "negative radius")
        area = 0
        for (r, z), (s, h) in zip(profile, profile[1:] + profile[:1]):
            require(r != s or z != h, "zero length segment")
            area += r * h - s * z
        require(area > 0, "profile winding")
        poses(body["poses"], 7)
        for row in body["poses"]:
            require(abs(math.hypot(*row[3:]) - 1) <= 1e-5, "unit quaternion")
    for light in lights:
        require(set(light) == {"id", "radius", "poses"}, "light fields")
        require(number(light["radius"]) and light["radius"] > 0, "emitter radius")
        poses(light["poses"], 6)
        require(all(min(row[3:]) >= 0 for row in light["poses"]), "negative emission")
    poses(data["camera"], 7)
    for row in data["camera"]:
        require(row[:3] != row[3:6], "camera direction")
        require(0 < row[6] < 180 and focal_length(row[6]) >= 1, "vertical fov")
    return data


def circle(offset):
    angles = (math.tau * (j + offset) / SEGMENTS for j in range(SEGMENTS))
    return [(math.cos(t), math.sin(t)) for t in angles]


CIRCLE = circle(0)
MIDPOINTS = circle(0.5)


def ring_sizes(profile):
    # Omit an intermediate point on a run of axis edges (no incident faces).
    for i, (r, _) in enumerate(profile):
        if r:
            yield SEGMENTS
        else:
            yield int(bool(profile[i - 1][0] or profile[(i + 1) % len(profile)][0]))


def lathe(profile, sphere=False):
    """CCW in (r,z) gives outward (dz,-dr). Split each band at its profile edges.

    Rings have no seam duplicate. A pole is one shared vertex with one corner
    per triangle, using the middle azimuth for a pointed tip. Axis-to-axis
    edges generate no faces. Sphere corners instead use the radial normal.
    """
    vertices, faces, normals, rings = [], [], [], []
    for size, (r, z) in zip(ring_sizes(profile), profile):
        rings.append(len(vertices))
        if r:
            vertices.extend((r * x, r * y, z) for x, y in CIRCLE)
        elif size:
            vertices.append((0, 0, z))

    for i, (s, h) in enumerate(profile):
        r, z = profile[i - 1]
        if not (r or s):
            continue
        a, b = rings[i - 1], rings[i]
        length = math.hypot(h - z, s - r)
        nr, nz = (h - z) / length, (r - s) / length
        band = [(nr * x, nr * y, nz) for x, y in CIRCLE]
        for j, (x, y) in enumerate(MIDPOINTS):
            k = (j + 1) % SEGMENTS
            if not r:
                face = (a, b + k, b + j)
                corners = ((nr * x, nr * y, nz), band[k], band[j])
            elif not s:
                face = (a + j, a + k, b)
                corners = (band[j], band[k], (nr * x, nr * y, nz))
            else:
                face = (a + j, a + k, b + k, b + j)
                corners = (band[j], band[k], band[k], band[j])
            faces.append(face)
            normals.extend((vertices[v] for v in face) if sphere else corners)
    return vertices, faces, normals


def unit_sphere():
    angles = (math.pi * i / RINGS for i in range(1, RINGS))
    arc = [(math.sin(t), -math.cos(t)) for t in angles]
    return lathe([(0, -1), *arc, (0, 1)], sphere=True)


def split_edges(mesh, profile):
    import numpy as np

    sizes = np.asarray(list(ring_sizes(profile)))
    rings = np.repeat(np.arange(len(profile)), sizes)
    ends = np.empty((len(mesh.edges), 2), dtype=np.int32)
    mesh.edges.foreach_get("vertices", ends.ravel())
    a, b = rings[ends].T
    # A cone's tip needs a distinct normal for each triangle, even for
    # very shallow cones. Its outer corners retain matching band normals.
    heights = np.asarray([z for _, z in profile])
    cone = ((sizes[a] == 1) | (sizes[b] == 1)) & (heights[a] != heights[b])
    return (a == b) | cone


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
            "film_transparent": False,
            "use_border": False,
            "use_sequencer": False,
            "use_compositing": False,
        },
    )
    yield scene.display_settings, {"display_device": "sRGB"}
    yield (
        scene.view_settings,
        {
            "view_transform": "AgX",
            "look": "AgX - Medium High Contrast",
            "exposure": 0,
            "gamma": 1,
            "use_curve_mapping": False,
            "use_white_balance": False,
        },
    )
    yield (
        scene.cycles,
        {
            "samples": 32,
            "pixel_filter_type": "BOX",
            "filter_width": 1,
            "use_denoising": True,
            "use_adaptive_sampling": False,
        },
    )


def material(name, spec=None):
    import bpy

    mat = bpy.data.materials.new(name)
    require(mat.name == name, "renamed material")
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    link = tree.links.new

    def node(kind, x):
        n = tree.nodes.new("ShaderNode" + kind)
        n.location = (x, 0)
        return n

    out = node("OutputMaterial", 350)
    if spec is None:
        mat.cycles.emission_sampling = "FRONT"
        shader = node("Emission", 0)
        shader.name = "Emission"
        shader.inputs["Strength"].default_value = 1
    else:
        mat.cycles.emission_sampling = "NONE"
        shader = node("BsdfPrincipled", 0)
        shader.inputs["Base Color"].default_value = (*spec["base"], 1)
        shader.inputs["Metallic"].default_value = spec["metal"]
        shader.inputs["Roughness"].default_value = spec["rough"]
        mat.diffuse_color = (*spec["base"], 1)
        finish = mat["finish"] = spec["finish"]
        if finish:
            coords = node("TexCoord", -750)
            if finish == 2:
                texture = node("TexNoise", -550)
                texture.inputs["Detail"].default_value = 2
            else:
                texture = node("TexWave", -550)
                texture.wave_type, texture.rings_direction = "RINGS", "Z"
            texture.inputs["Scale"].default_value = FINISH_SCALE[finish]
            link(coords.outputs["Object"], texture.inputs["Vector"])
            adjust = node("MapRange", -260)
            adjust.inputs["To Min"].default_value = max(0.1, spec["rough"] - 0.025)
            adjust.inputs["To Max"].default_value = min(1, spec["rough"] + 0.025)
            link(texture.outputs["Fac"], adjust.inputs["Value"])
            link(adjust.outputs["Result"], shader.inputs["Roughness"])
    link(shader.outputs[0], out.inputs["Surface"])
    return mat


def available_name(base, taken):
    name = base
    i = 0
    while name in taken:
        i += 1
        name = f"{base}.{i:03}"
    return name


def camera_name(data):
    ids = {item["id"] for item in data["objects"] + data["lights"]}
    return available_name("Camera", ids)


def key_rotation(obj, rotation, previous, frame):
    # q and -q represent the same rotation. Avoid interpolating through zero.
    if previous is not None and previous.dot(rotation) < 0:
        rotation.negate()
    obj.rotation_quaternion = rotation
    obj.keyframe_insert("rotation_quaternion", frame=frame)
    return rotation


def populate(scene, data):
    import bpy
    from mathutils import Matrix, Quaternion, Vector

    for owner, props in settings(scene):
        for key, value in props.items():
            setattr(owner, key, value)
    scene["lathe_name"] = data["name"]
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.use_nodes = False
    scene.world.color = WORLD

    def link(name, block):
        obj = bpy.data.objects.new(name, block)
        require(obj.name == name, "renamed object")
        scene.collection.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        return obj

    def mesh(name, profile=None):
        vertices, faces, normals = lathe(profile) if profile else unit_sphere()
        block = bpy.data.meshes.new(name)
        block.from_pydata(vertices, [], faces, shade_flat=False)
        block.shade_smooth()
        if profile:
            # Blender otherwise merges nearly parallel bands before encoding normals.
            block.edges.foreach_set("use_edge_sharp", split_edges(block, profile))
            block.update()
        block.normals_split_custom_set(normals)
        block.materials.append(None)
        return block

    name = camera_name(data)
    lens = bpy.data.cameras.new(name)
    lens.type, lens.sensor_fit, lens.sensor_height = "PERSP", "VERTICAL", SENSOR
    lens.dof.use_dof = False
    lens.clip_start, lens.clip_end = 0.001, 1000
    camera = scene.camera = link(name, lens)
    previous = None
    for frame, row in enumerate(data["camera"], 1):
        camera.location = row[:3]
        camera.keyframe_insert("location", frame=frame)
        back = Vector(tuple(a - b for a, b in zip(row[:3], row[3:6]))).normalized()
        right = Vector((0, 0, 1)).cross(back)
        right = right.normalized() if right.length else Vector((1, 0, 0))
        rotation = Matrix((right, back.cross(right), back)).transposed().to_quaternion()
        previous = key_rotation(camera, rotation, previous, frame)
        lens.lens = focal_length(row[6])
        lens.keyframe_insert("lens", frame=frame)

    surfaces = {name: material(name, spec) for name, spec in data["materials"].items()}
    profiles = {}
    sphere = mesh("Unit sphere")
    for item in data["objects"] + data["lights"]:
        name = item["id"]
        emitter = "radius" in item
        if emitter:
            obj = link(name, sphere)
            obj.scale = (item["radius"],) * 3
            mat = material(available_name("Emitter:" + name, bpy.data.materials))
            color = mat.node_tree.nodes.get("Emission").inputs["Color"]
        else:
            profile = tuple(map(tuple, item["profile"]))
            if profile not in profiles:
                profiles[profile] = mesh(name, profile)
            obj = link(name, profiles[profile])
            mat = surfaces[item["material"]]
        obj.material_slots[0].link = "OBJECT"
        obj.active_material = mat
        previous = None
        for frame, row in enumerate(item["poses"], 1):
            obj.location = row[:3]
            obj.keyframe_insert("location", frame=frame)
            if emitter:
                color.default_value = (*row[3:], 1)
                color.keyframe_insert("default_value", frame=frame)
            else:
                previous = key_rotation(obj, Quaternion(row[3:]).normalized(), previous, frame)

    for mat in surfaces.values():
        if not mat.users:
            mat.use_fake_user = True
    # Blender 4.5 may give the camera object and lens separate slots on one action.
    for action in bpy.data.actions:
        for bag in action.layers[0].strips[0].channelbags:
            for curve in bag.fcurves:
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
    scene.frame_set(1)


def close(actual, expected, label, tolerance=1e-6):
    error = 0.0
    for a, b in zip(actual, expected, strict=True):
        require(math.isclose(a, b, abs_tol=tolerance, rel_tol=tolerance), label)
        error = max(error, abs(a - b))
    return error


def check_keys(owner, **channels):
    anim = owner.animation_data
    require(anim and anim.action and not anim.drivers and not anim.nla_tracks, "animation")
    curves = anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves
    expected = {(key, i) for key, size in channels.items() for i in range(size)}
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


def check_mesh(mesh, profile):
    """Inspect static mesh arrays once, including winding and stored split normals."""
    import numpy as np

    vertices, faces, normals = lathe(profile) if profile else unit_sphere()
    require(not mesh.shape_keys and not mesh.animation_data, "static geometry")
    require(
        len(mesh.vertices) == len(vertices)
        and len(mesh.polygons) == len(faces)
        and len(mesh.loops) == len(normals),
        "mesh size",
    )

    def read(collection, field, dtype=np.int32, width=1):
        values = np.empty(len(collection) * width, dtype=dtype)
        collection.foreach_get(field, values)
        return values.reshape(-1, width) if width > 1 else values

    coords = read(mesh.vertices, "co", np.float32, 3)
    require(np.array_equal(coords, np.asarray(vertices, dtype=np.float32)), "mesh vertices")
    sizes = np.fromiter(map(len, faces), dtype=np.int32)
    indices = np.fromiter(chain.from_iterable(faces), dtype=np.int32)
    require(
        np.array_equal(read(mesh.polygons, "loop_total"), sizes)
        and np.array_equal(read(mesh.loops, "vertex_index"), indices)
        and read(mesh.polygons, "use_smooth", np.bool_).all()
        and not read(mesh.polygons, "material_index").any(),
        "mesh faces",
    )
    if profile:
        sharp = read(mesh.edges, "use_edge_sharp", np.bool_)
        require(sharp[split_edges(mesh, profile)].all(), "profile edges")
    actual = read(mesh.corner_normals, "vector", np.float32, 3)
    error = float(np.max(np.linalg.norm(actual - np.asarray(normals, dtype=np.float32), axis=1)))
    # Blender quantizes offsets in corner space. Thin fillets have more
    # roundoff in the underlying float32 face normals than the sphere does.
    require(error < (0.00075 if profile else 0.0005), "mesh normals")
    return error


def check_material(mat, spec=None):
    require(mat and mat.use_nodes and not mat.animation_data, "material")
    tree = mat.node_tree
    nodes = {n.type: n for n in tree.nodes}
    finish = spec["finish"] if spec else 0
    kinds = {"OUTPUT_MATERIAL", "BSDF_PRINCIPLED" if spec else "EMISSION"}
    if finish:
        kinds.update({"TEX_COORD", "MAP_RANGE", "TEX_NOISE" if finish == 2 else "TEX_WAVE"})
    require(
        set(nodes) == kinds
        and len(tree.nodes) == len(kinds)
        and not any(n.mute for n in tree.nodes),
        "shader nodes",
    )
    require(mat.cycles.emission_sampling == ("NONE" if spec else "FRONT"), "emission sampling")
    out = nodes["OUTPUT_MATERIAL"]
    require(out.is_active_output and out.target == "ALL", "shader output")

    def connected(socket, source):
        require(
            len(socket.links) == 1
            and not socket.links[0].is_muted
            and socket.links[0].from_socket == source,
            "shader link",
        )

    require(len(tree.links) == (4 if finish else 1), "shader links")
    shader = nodes["BSDF_PRINCIPLED" if spec else "EMISSION"]
    connected(out.inputs["Surface"], shader.outputs[0])
    inputs = shader.inputs
    if not spec:
        require(inputs["Strength"].default_value == 1, "emission strength")
        check_keys(tree, **{inputs["Color"].path_from_id("default_value"): 4})
        return shader.name

    require(not tree.animation_data and mat.get("finish") == finish, "surface finish")
    close(inputs["Base Color"].default_value, (*spec["base"], 1), "base color")
    close([inputs["Metallic"].default_value], [spec["metal"]], "metal")
    close([inputs["Roughness"].default_value], [spec["rough"]], "roughness")
    close(
        [
            inputs[k].default_value
            for k in ("Alpha", "IOR", "Transmission Weight", "Coat Weight", "Emission Strength")
        ],
        (1, 1.5, 0, 0, 0),
        "principled defaults",
    )
    if finish:
        coords, adjust = nodes["TEX_COORD"], nodes["MAP_RANGE"]
        require(not coords.object and adjust.interpolation_type == "LINEAR", "finish coordinates")
        if finish == 2:
            texture = nodes["TEX_NOISE"]
            require(
                texture.noise_dimensions == "3D" and texture.inputs["Detail"].default_value == 2,
                "noise",
            )
        else:
            texture = nodes["TEX_WAVE"]
            require(texture.wave_type == "RINGS" and texture.rings_direction == "Z", "grooves")
        require(texture.inputs["Scale"].default_value == FINISH_SCALE[finish], "finish scale")
        connected(texture.inputs["Vector"], coords.outputs["Object"])
        connected(adjust.inputs["Value"], texture.outputs["Fac"])
        connected(inputs["Roughness"], adjust.outputs["Result"])
        close(
            [adjust.inputs[k].default_value for k in ("From Min", "From Max", "To Min", "To Max")],
            (0, 1, max(0.1, spec["rough"] - 0.025), min(1, spec["rough"] + 0.025)),
            "finish roughness",
        )


def check_camera(scene, cam, row):
    lens = cam.data
    require(
        lens.type == "PERSP"
        and lens.sensor_fit == "VERTICAL"
        and not lens.dof.use_dof
        and lens.shift_x == lens.shift_y == 0,
        "pinhole",
    )
    close((lens.clip_start, lens.clip_end, lens.sensor_height), (0.001, 1000, SENSOR), "optics")
    world = cam.matrix_world
    close(world.translation, row[:3], "eye")
    x, y, z = (a - b for a, b in zip(row[3:6], row[:3]))
    length, horizontal = math.hypot(x, y, z), math.hypot(x, y)
    right = (y / horizontal, -x / horizontal, 0) if horizontal else (1, 0, 0)
    close(world.col[0][:3], right, "camera roll")
    close(
        world.col[1][:3], (right[1] * z / length, -right[0] * z / length, horizontal / length), "up"
    )
    close(world.col[2][:3], (-x / length, -y / length, -z / length), "aim")
    # Check Blender's actual projection independent of our focal length conversion.
    half = math.tan(math.radians(row[6]) / 2)
    error = 0
    for c in lens.view_frame(scene=scene):
        w, h = abs(c.x / c.z), abs(c.y / c.z)
        close((w, h), (half * WIDTH / HEIGHT, half), "field of view")
        error = max(error, abs(math.degrees(2 * math.atan(h)) - row[6]))
    return error


def audit(bpy, data, report):
    from mathutils import Matrix, Quaternion

    scene = bpy.context.scene
    for owner, props in settings(scene):
        for key, value in props.items():
            require(getattr(owner, key) == value, key)
    require(scene.get("lathe_name") == data["name"] and not scene.animation_data, "scene")
    require(scene.world and not scene.world.use_nodes and not scene.world.animation_data, "world")
    close(scene.world.color, WORLD, "world color")
    require(
        len(scene.view_layers) == 1 and not scene.view_layers[0].material_override, "view layer"
    )
    items = data["objects"] + data["lights"]
    camera = scene.camera
    require(camera and camera.name == camera_name(data), "active camera")
    require(
        set(scene.objects.keys()) == {camera.name, *(item["id"] for item in items)}, "inventory"
    )
    check_keys(camera, location=3, rotation_quaternion=4)
    check_keys(camera.data, lens=1)
    for name, spec in data["materials"].items():
        check_material(bpy.data.materials.get(name), spec)

    meshes = {}
    report.update(max_body_normal_error=0, max_light_normal_error=0)
    names = set(data["materials"])
    tracks = []
    for item in items:
        obj = scene.objects[item["id"]]
        require(
            obj.type == "MESH"
            and not obj.modifiers
            and not obj.constraints
            and not obj.parent
            and obj.name in scene.collection.objects
            and len(obj.material_slots) == 1,
            "mesh object",
        )
        emitter = "radius" in item
        if emitter:
            check_keys(obj, location=3)
            name = available_name("Emitter:" + item["id"], names)
            names.add(name)
            require(obj.active_material.name == name, "emitter material")
            shader = check_material(obj.active_material)
            profile = None
        else:
            check_keys(obj, location=3, rotation_quaternion=4)
            require(obj.active_material.name == item["material"], "material assignment")
            shader = None
            profile = tuple(map(tuple, item["profile"]))
        if obj.data not in meshes:
            meshes[obj.data] = profile
            error = check_mesh(obj.data, profile)
            metric = "max_light_normal_error" if emitter else "max_body_normal_error"
            report[metric] = max(report[metric], error)
        require(meshes[obj.data] == profile, "shared geometry")
        tracks.append((obj, item, shader))

    require(set(bpy.data.materials.keys()) == names, "material inventory")
    report.update(
        max_normal_error=max(report["max_body_normal_error"], report["max_light_normal_error"]),
        meshes=len(meshes),
        vertices=sum(len(m.vertices) for m in meshes),
        faces=sum(len(m.polygons) for m in meshes),
        segments=SEGMENTS,
        resolution=[WIDTH, HEIGHT],
        fps=scene.render.fps,
        max_position_error=0,
        max_basis_error=0,
        max_emission_error=0,
        max_fov_error_degrees=0,
    )
    for frame, view in enumerate(data["camera"], 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        require(scene.frame_current_final == frame and scene.camera == camera, "camera time")
        error = check_camera(scene, camera.evaluated_get(graph), view)
        report["max_fov_error_degrees"] = max(report["max_fov_error_degrees"], error)
        for obj, item, shader in tracks:
            evaluated = obj.evaluated_get(graph)
            require(
                not evaluated.hide_render
                and evaluated.visible_camera
                and evaluated.visible_glossy
                and evaluated.visible_diffuse
                and evaluated.visible_shadow
                and not evaluated.is_holdout
                and not evaluated.is_shadow_catcher,
                "ray visibility",
            )
            row = item["poses"][frame - 1]
            world = evaluated.matrix_world
            error = close(world.translation, row[:3], "position")
            report["max_position_error"] = max(report["max_position_error"], error)
            if shader:
                node = evaluated.active_material.node_tree.nodes[shader]
                error = close(node.inputs["Color"].default_value, (*row[3:], 1), "radiance")
                report["max_emission_error"] = max(report["max_emission_error"], error)
                expected = Matrix.Scale(item["radius"], 3)
            else:
                expected = Quaternion(row[3:]).normalized().to_matrix()
            for i, axis in enumerate(expected):
                error = close(world[i][:3], axis, "rotation or scale")
                report["max_basis_error"] = max(report["max_basis_error"], error)
        report["frames_checked"] = frame


def build(source, output):
    import bpy

    data = prepare(source.read_bytes())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    populate(bpy.context.scene, data)
    with TemporaryDirectory(dir=output.parent.resolve()) as directory:
        staged = Path(directory) / "lathe.blend"
        status = bpy.ops.wm.save_as_mainfile(filepath=str(staged), copy=True, relative_remap=False)
        require("FINISHED" in status, "save failed")
        os.link(staged, output)


def check(source, output):
    import bpy

    report = {
        "version": 1,
        "passed": False,
        "frames_checked": 0,
        "blender": bpy.app.version_string,
        "blend_sha256": None,
        "source_sha256": None,
        "counts": {},
    }
    try:
        blend = Path(bpy.data.filepath)
        require(bpy.data.is_saved and blend.is_file(), "saved project")
        with blend.open("rb") as stream:
            report["blend_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        raw = source.read_bytes()
        report["source_sha256"] = hashlib.sha256(raw).hexdigest()
        data = prepare(raw)
        counts = {key: len(data[key]) for key in ("objects", "materials", "lights")}
        report.update(counts=counts, **counts)
        audit(bpy, data, report)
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
    require(not os.path.lexists(output), "destination exists")
    (build if command == "build" else check)(source, output)
