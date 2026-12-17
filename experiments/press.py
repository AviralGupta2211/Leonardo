"""Build the editable press study. Plain Python imports expose the geometry contract."""

import json
import math
import sys
from pathlib import Path

N = 96
TOP, TRAVEL, CLEARANCE = 3.2, 1.6, 2.4
RADIUS, HEIGHT = 1.8, 5.6
HALF_X, HALF_Y = 8.0, 5.5
LAND = 1.69


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def gap(frame):
    if frame <= 12:
        return CLEARANCE * (1.0 - smooth((frame - 1) / 11))
    return CLEARANCE * smooth((frame - 36) / 16)


def pose(frame, depth):
    """World-space surface, tool bottom, loaded and relaxed shape weights."""
    if not 1 <= frame <= N or not 0 <= depth <= 1:
        raise ValueError("Expect a frame in 1..96 and depth in [0, 1]")
    center = TOP - TRAVEL * depth
    relaxed = depth * smooth((frame - 37) / 21)
    return center, center + gap(frame), depth - relaxed, relaxed


def profile(r, relaxed=False):
    """Signed vertical travel in cm at unit load. Compact support at 4.8 cm."""
    if relaxed:
        return -TRAVEL * (1 - smooth((r - 0.96) / 2.65))
    # The tangent approaches the platen inside the rolled edge.
    well = -TRAVEL * (1 - smooth((r - LAND) / 1.75))
    lip = 0.095 * smooth((r - 2.35) / 1.04) * (1 - smooth((r - 3.39) / 1.41))
    return well + lip


def read_job(path):
    job = json.loads(Path(path).read_text(encoding="utf8"))
    dest = Path(job["dest"])
    if not dest.is_absolute() or dest.exists():
        raise ValueError("dest must be an absolute, fresh directory")
    if job["asset"] not in ("procedural", "hybrid"):
        raise ValueError("Unknown asset mode")
    if job["asset"] == "hybrid" and not Path(job.get("resources", "")).is_absolute():
        raise ValueError("Hybrid jobs require an absolute licensed resources directory")
    d = job["depths"]
    if (
        not isinstance(d, list)
        or len(d) != N
        or any(type(x) not in (int, float) or not 0 <= x <= 1 for x in d)
    ):
        raise ValueError("depths must contain 96 finite numbers in [0, 1]")
    return job


def licensed_image(root):
    """Select one local lighting or material image. Never import a scene or executable."""
    root = Path(root)
    ranking = {
        ".hdr": 0,
        ".exr": 1,
        ".jpg": 2,
        ".jpeg": 2,
        ".png": 2,
        ".tif": 3,
        ".tiff": 3,
        ".webp": 4,
    }

    def rank(path):
        name = path.stem.lower()
        if any(tag in name for tag in ("preview", "thumb", "logo", "license")):
            return 8
        if any(tag in name for tag in ("albedo", "basecolor", "base_color", "diffuse", "_diff")):
            return 1
        return ranking[path.suffix.lower()]

    files = [
        p
        for p in root.rglob("*")
        if p.suffix.lower() in ranking
        and not any(s.startswith(".") for s in p.relative_to(root).parts)
        and not p.is_symlink()
        and p.is_file()
        and p.resolve().is_relative_to(root.resolve())
    ]
    if not files:
        raise ValueError("No supported local image in the licensed resources directory")
    return min(files, key=lambda p: (rank(p), p.as_posix()))


def mesh(name, verts, faces, materials):
    data = bpy.data.meshes.new(name + " • geometry")
    data.from_pydata(verts, [], faces)
    data.update()
    for m in materials:
        data.materials.append(m)
    data.polygons.foreach_set("use_smooth", [True] * len(faces))
    ob = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(ob)
    return ob


def ring_faces(faces, a, b, count, invert=False):
    for i in range(count):
        j = (i + 1) % count
        q = (a + i, b + i, b + j, a + j)
        faces.append(q[::-1] if invert else q)


def edge_distance(c, s, inset):
    """Ray intersection with parallel rounded rectangle contours."""
    c, s = abs(c), abs(s)
    a, b = HALF_X - 0.48, HALF_Y - 0.48
    radius = 0.48 - inset
    if (a + radius) * s <= b * c:
        return (a + radius) / c
    if (b + radius) * c <= a * s:
        return (b + radius) / s
    return a * c + b * s + math.sqrt(max(0, radius**2 - (a * s - b * c) ** 2))


def foam(material):
    # Extra rays keep the corners round without densifying the whole slab.
    angles = {math.tau * i / 320 for i in range(320)}
    for k in (1, -1):
        for base in (0, math.pi):
            for i in range(-14, 15):
                angles.add((base + k * (0.59 + 0.005 * i)) % math.tau)
    rays = [(math.cos(t), math.sin(t)) for t in sorted(angles)]
    n = len(rays)
    verts, faces, affected = [(0, 0, TOP)], [], [(0, 0)]
    previous = None

    def ring(z, r=None, inset=0, blend=1):
        nonlocal previous
        first = len(verts)
        for c, s in rays:
            dist = r if r is not None else 4.8 + blend * (edge_distance(c, s, inset) - 4.8)
            if dist < 4.8:
                affected.append((len(verts), dist))
            verts.append((dist * c, dist * s, z))
        if previous is None:
            faces.extend((0, first + i, first + (i + 1) % n) for i in range(n))
        else:
            ring_faces(faces, previous, first, n)
        previous = first

    for i in range(1, 14):
        ring(TOP, LAND * i / 13)
    for i in range(1, 85):
        ring(TOP, LAND + (4.8 - LAND) * i / 84)
    bevel = 0.22
    for i in range(1, 11):
        ring(TOP, inset=bevel, blend=1 - (1 - i / 10) ** 1.6)
    for i in range(1, 11):
        t = math.pi * i / 20
        ring(TOP - bevel * (1 - math.cos(t)), inset=bevel * (1 - math.sin(t)))
    for i in range(1, 11):
        ring(TOP - bevel - (TOP - 2 * bevel) * i / 10)
    for i in range(1, 11):
        t = math.pi * i / 20
        ring(bevel * (1 - math.sin(t)), inset=bevel * (1 - math.cos(t)))
    ring(0, inset=0.28)
    faces.append(tuple(reversed(range(previous, previous + n))))
    ob = mesh("Foam", verts, faces, [material])
    ob.shape_key_add(name="Basis")
    keys = []
    for relaxed, name in enumerate(("Platen impression", "Recovering impression")):
        key = ob.shape_key_add(name=name, from_mix=False)
        for i, r in affected:
            # Very small variations at the shoulder only. Keep the mating surfaces exact.
            x, y, _ = verts[i]
            theta = math.atan2(y, x)
            fade = smooth((r - 1.87) / 0.58) * (1 - smooth((r - 2.45) / 1.20))
            ripple = 0.013 * math.sin(21 * theta + 0.8 * math.sin(5 * theta) + 2 * r)
            ripple += 0.006 * math.sin(37 * theta - 2 * r)
            key.data[i].co.z = TOP + profile(r, relaxed) + fade * ripple * (0.25 if relaxed else 1)
        keys.append(key)
    return ob, keys


def press(materials):
    # Lathe profile from the underside outward. Rolled foot and recessed witness lines.
    section = [(1.62, 0, 0), (LAND, 0, 0)]
    for i in range(1, 13):
        t = math.pi * i / 24
        section.append((LAND + 0.11 * math.sin(t), 0.11 * (1 - math.cos(t)), 0))
    for h, width, depth in (
        (0.42, 0.048, 0.028),
        (0.54, 0.038, 0.028),
        (1.34, 0.046, 0.035),
        (4.38, 0.035, 0.023),
        (4.52, 0.09, 0.045),
        (5.19, 0.09, 0.045),
    ):
        section.extend(
            [
                (RADIUS, h - 0.018, 0),
                (RADIUS, h, 0),
                (RADIUS - depth, h + 0.009, 0),
                (RADIUS - depth, h + width - 0.009, 1),
                (RADIUS, h + width, 0),
                (RADIUS, h + width + 0.018, 0),
            ]
        )
        if h == 0.54:
            section.extend((RADIUS, 0.625 + i * 0.17 / 4, 2) for i in range(17))
    section.extend(
        [(1.8, 5.49, 0), (1.79, 5.52, 0), (1.72, 5.59, 0), (1.69, HEIGHT, 0), (1.62, HEIGHT, 0)]
    )
    n = 256
    verts, faces, ids = [], [tuple(reversed(range(n)))], [0]
    for k, (r, z, mat) in enumerate(section):
        for i in range(n):
            t = math.tau * i / n
            # Cross-cut knurl with a 1.7 mm pitch. Peaks remain inside the envelope.
            relief = 0
            if mat == 2:
                phase = math.tau * (z - 0.625) / 0.17
                relief = 0.031 * (1 - min(abs(math.sin((64 * t + j * phase) / 2)) for j in (-1, 1)))
            verts.append(((r - relief) * math.cos(t), (r - relief) * math.sin(t), z))
        if k:
            ring_faces(faces, (k - 1) * n, k * n, n, True)
            ids.extend([mat] * n)
    faces.append(tuple(range(len(verts) - n, len(verts))))
    ob = mesh("Press", verts, faces, materials)
    ob.data.polygons.foreach_set("material_index", ids + [0])
    ob.data.polygons.foreach_set("use_smooth", [i != 2 for i in ids + [0]])
    return ob


class Finish:
    """Lay out the editable shader graph in columns."""

    def __init__(self, name, rgb, roughness, metallic=0):
        self.mat = bpy.data.materials.new(name)
        self.mat.diffuse_color = (*rgb, 1)
        self.mat.use_nodes = True
        self.tree = self.mat.node_tree
        self.bs = self.tree.nodes.get("Principled BSDF")
        self.bs.location = (460, 200)
        self.tree.nodes.get("Material Output").location = (800, 200)
        self.bs.inputs["Base Color"].default_value = (*rgb, 1)
        self.bs.inputs["Roughness"].default_value = roughness
        self.bs.inputs["Metallic"].default_value = metallic
        self.tex = self.node("TexCoord", -1510, 180)
        self.coord = self.tex.outputs["Object"]

    def node(self, kind, x, y, label=""):
        n = self.tree.nodes.new("ShaderNode" + kind)
        n.location = (x, y)
        n.label = label
        return n

    def link(self, socket, node, field):
        self.tree.links.new(socket, node.inputs[field])

    def noise(self, scale, detail, y, coord=None, label=""):
        n = self.node("TexNoise", -850, y, label)
        self.link(self.coord if coord is None else coord, n, "Vector")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = 0.63
        return n.outputs["Fac"]

    def ramp(self, src, low, high, y, x=-520):
        n = self.node("ValToRGB", x, y)
        for e, (pos, rgb) in zip(n.color_ramp.elements, (low, high)):
            e.position = pos
            e.color = (*rgb, 1)
        self.link(src, n, "Fac")
        return n.outputs[0]

    def bump(self, src, strength, distance, y, normal=None):
        n = self.node("Bump", 80, y)
        self.link(src, n, "Height")
        if normal is not None:
            self.link(normal, n, "Normal")
        n.inputs["Strength"].default_value = strength
        n.inputs["Distance"].default_value = distance
        return n.outputs[0]


def finishes(mint=False):
    f = Finish(
        ("Mint" if mint else "Ivory") + "  •  open-cell polyurethane",
        (0.24, 0.80, 0.52) if mint else (0.86, 0.74, 0.53),
        0.82,
    )
    # Rest-space coordinates keep the pits attached as the press withdraws.
    rest = f.node("VectorMath", -1260, 380, "Undeformed centimetres")
    rest.operation = "MULTIPLY"
    rest.inputs[1].default_value = (2 * HALF_X, 2 * HALF_Y, TOP)
    f.link(f.tex.outputs["Generated"], rest, 0)
    f.coord = rest.outputs[0]
    f.bs.inputs["Subsurface Weight"].default_value = 0.055
    f.bs.inputs["Subsurface Scale"].default_value = 0.085
    f.bs.inputs["Sheen Weight"].default_value = 0.08
    tint = f.ramp(
        f.noise(1.4, 4, 670, label="Cell mottling"),
        (0.24, (0.092, 0.49, 0.26) if mint else (0.68, 0.556, 0.36)),
        (0.76, (0.42, 0.91, 0.62) if mint else (0.92, 0.849, 0.69)),
        670,
    )
    cells = f.node("TexVoronoi", -850, 190, "Open pores")
    f.link(f.coord, cells, "Vector")
    cells.inputs["Scale"].default_value = 14
    cells.feature = "DISTANCE_TO_EDGE"
    pores = f.ramp(cells.outputs["Distance"], (0.015, (1,) * 3), (0.31, (0.26,) * 3), 190)
    grain = f.noise(21, 2, -330, label="Cell walls")
    mix = f.node("MixRGB", 50, 460, "Occluded recesses")
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 0.46
    f.link(tint, mix, 1)
    f.link(pores, mix, 2)
    f.link(mix.outputs[0], f.bs, "Base Color")
    f.link(f.bump(pores, 0.58, 0.043, 110, f.bump(grain, 0.54, 0.042, -180)), f.bs, "Normal")

    b = Finish("C360  •  spun brass", (0.8, 0.48, 0.18), 0.24, 1)
    b.bs.inputs["Anisotropic"].default_value = 0.5
    patina = b.noise(2.4, 5, 580, label="Tarnish")
    b.link(
        b.ramp(patina, (0.26, (0.72, 0.398, 0.115)), (0.70, (0.92, 0.593, 0.197)), 580),
        b.bs,
        "Base Color",
    )
    vec = b.node("VectorMath", -1130, -60, "Turning direction")
    vec.operation = "MULTIPLY"
    vec.inputs[1].default_value = (0.65, 0.65, 42)
    b.link(b.tex.outputs["Object"], vec, 0)
    streak = b.noise(1, 2, -60, vec.outputs[0], "Lathe grain")
    b.link(b.ramp(streak, (0.22, (0.105,) * 3), (0.78, (0.295,) * 3), 40), b.bs, "Roughness")
    b.link(b.bump(streak, 0.31, 0.017, -160), b.bs, "Normal")
    groove = Finish("Recess  •  oxidised brass", (0.14, 0.065, 0.02), 0.32, 0.82)
    grip = Finish("Knurl  •  cut brass", (0.64, 0.368, 0.104), 0.28, 1)
    table = Finish("Petrol  •  honed slate", (0.025, 0.055, 0.07), 0.46)
    stone = table.noise(0.82, 5, 360, label="Mineral clouds")
    table.link(
        table.ramp(stone, (0.24, (0.007, 0.018, 0.022)), (0.74, (0.036, 0.07, 0.075)), 360),
        table.bs,
        "Base Color",
    )
    table.link(table.bump(table.noise(8, 3, -70), 0.26, 0.018, -80), table.bs, "Normal")
    return f.mat, b.mat, groove.mat, grip.mat, table.mat


def aim(ob, target):
    from mathutils import Vector

    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


def studio(scene, table):
    from mathutils import Vector

    mesh(
        "Slate worktop",
        [(-150, -150, -0.002), (150, -150, -0.002), (150, 150, -0.002), (-150, 150, -0.002)],
        [(0, 1, 2, 3)],
        [table],
    )
    scene.world = bpy.data.worlds.new("Studio • cool ambient")
    scene.world.color = (0.048, 0.065, 0.085)

    def panel(name, loc, size, power, color, target=(0, 0, 3)):
        data = bpy.data.lights.new(name, "AREA")
        data.shape = "RECTANGLE"
        data.size, data.size_y = size
        data.energy, data.color = power, color
        ob = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(ob)
        ob.location = loc
        aim(ob, target)

    panel("01  •  warm rake", (-8, -1, 7.6), (3.8, 4.5), 1610, (1, 0.87, 0.72))
    panel("02  •  cool strip", (5, 6, 8), (1.6, 8), 400, (0.57, 0.80, 1))
    panel("03  •  skylight", (-3, 8, 8), (7, 4), 115, (1, 0.945, 0.8))
    panel("04  •  front bounce", (1, -10, 6), (6, 10), 114, (1, 0.92, 0.8))
    panel("05  •  pin strip", (9, -3, 7), (0.7, 8), 64, (0.8, 0.94, 1))
    data = bpy.data.cameras.new("Macro  •  68 mm")
    cam = bpy.data.objects.new("Camera", data)
    bpy.context.collection.objects.link(cam)
    cam.location = (11.7, -17.7, 14.65)
    aim(cam, (0.75, 0, 3.21))
    data.lens = 68
    data.dof.use_dof = True
    data.dof.focus_distance = (cam.location - Vector((0, -0.62, 3.3))).length
    data.dof.aperture_fstop = 0.137
    data.dof.aperture_blades = 9
    scene.camera = cam
    return cam


def pack_resource(scene, table, root):
    """Light the brass with a restrained environment or layer an image into the slate."""
    path = licensed_image(root)
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    if not width or not height:
        raise ValueError("Blender could not decode the selected licensed image")
    image.pack()
    if not image.packed_file:
        raise RuntimeError("Failed to embed licensed image")
    image.filepath_raw = "//packed/" + path.name
    environment = path.suffix.lower() in (".hdr", ".exr") or any(
        s in path.stem.lower() for s in ("hdri", "panorama", "environment")
    )
    if environment and width >= 1.7 * height:
        scene.world.use_nodes = True
        tree = scene.world.node_tree
        background = tree.nodes.get("Background")
        texture = tree.nodes.new("ShaderNodeTexEnvironment")
        texture.location = (-820, 240)
        mix = tree.nodes.new("ShaderNodeMixRGB")
        mix.location = (-490, 240)
        mix.blend_type = "ADD"
        mix.use_clamp = True
        mix.inputs[0].default_value = 0.13
        mix.inputs[1].default_value = (*scene.world.color, 1)
        tree.links.new(texture.outputs["Color"], mix.inputs[2])
        tree.links.new(mix.outputs[0], background.inputs["Color"])
        usage = "Studio environment"
    else:
        tree = table.node_tree
        base = tree.nodes.get("Principled BSDF").inputs["Base Color"]
        coords = tree.nodes.new("ShaderNodeTexCoord")
        coords.location = (-1520, 820)
        scale = tree.nodes.new("ShaderNodeVectorMath")
        scale.location = (-1260, 820)
        scale.operation = "SCALE"
        scale.inputs["Scale"].default_value = 0.068
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.location = (-960, 820)
        tree.links.new(coords.outputs["Object"], scale.inputs[0])
        tree.links.new(scale.outputs[0], texture.inputs["Vector"])
        mix = tree.nodes.new("ShaderNodeMixRGB")
        mix.location = (30, 620)
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 0.34
        tree.links.new(base.links[0].from_socket, mix.inputs[1])
        tree.links.new(texture.outputs["Color"], mix.inputs[2])
        tree.links.new(mix.outputs[0], base)
        usage = "Slate texture"
    texture.image = image
    texture.label = usage + " • packed"
    return {
        "file": path.relative_to(root).as_posix(),
        "role": usage,
        "size": [width, height],
        "packed": True,
    }


def configure(scene):
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.01
    scene.unit_settings.length_unit = "CENTIMETERS"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_animated_seed = False
    scene.cycles.max_bounces = 5
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.sample_clamp_indirect = 4
    scene.render.resolution_percentage = 100
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = "//frame_"
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, N
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    for f, name in [
        (1, "Approach"),
        (12, "Touch"),
        (13, "Load"),
        (28, "Full depth"),
        (36, "End dwell"),
        (37, "Release"),
        (52, "Clear"),
        (96, "End"),
    ]:
        scene.timeline_markers.new(name, frame=f)


def suspend(tool, cam, brass):
    """A taut three-strand line reels through the top of a stationary shot."""
    from mathutils import Vector

    textile = Finish("Flax braid", (0.63, 0.44, 0.26), 0.68)
    for name, z, r, h in [
        ("Socket", 0.065, 0.29, 0.15),
        ("Ferrule", 0.22, 0.125, 0.21),
        ("Collar", 0.31, 0.146, 0.045),
    ]:
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r, depth=h)
        o = bpy.context.object
        o.name = name
        o.parent = tool
        o.location = (0, 0, HEIGHT + z)
        o.data.materials.append(brass)
        bevel = o.modifiers.new("Turned edge", "BEVEL")
        bevel.width = 0.014
        bevel.segments = 3
    cord = bpy.data.curves.new("Three plies", "CURVE")
    cord.dimensions = "3D"
    cord.bevel_depth = 0.029
    cord.bevel_resolution = 3
    for j in range(3):
        spline = cord.splines.new("POLY")
        spline.points.add(499)
        for i, pt in enumerate(spline.points):
            a = math.tau * (i / 18 + j / 3)
            pt.co = (0.028 * math.cos(a), 0.028 * math.sin(a), HEIGHT + 0.285 + i * 0.032, 1)
    line = bpy.data.objects.new("Suspension cord", cord)
    bpy.context.collection.objects.link(line)
    line.parent = tool
    line.data.materials.append(textile.mat)
    cam.location = (15.9, -23.9, 19.2)
    aim(cam, (0, 0, 5.60))
    cam.data.lens = 43
    cam.data.name = "Suspended press  •  43 mm"
    cam.data.dof.focus_distance = (cam.location - Vector((0, -0.6, 5.2))).length
    cam.data.dof.aperture_fstop = 0.38
    rim = bpy.data.lights.new("Upper glint", "AREA")
    rim.energy = 260
    rim.shape = "RECTANGLE"
    rim.size, rim.size_y = 2, 6
    source = bpy.data.objects.new("Upper glint", rim)
    bpy.context.collection.objects.link(source)
    source.location = (-5, 2, 13)
    aim(source, (0, 0, 8))


def build(job):
    global bpy
    import bpy

    dest = Path(job["dest"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure(scene)
    mint = job.get("mint", False)
    ivory, brass, groove, grip, table = finishes(mint)
    pad, keys = foam(ivory)
    tool = press([brass, groove, grip])
    cam = studio(scene, table)
    if mint:
        suspend(tool, cam, brass)
    packed = []
    if job["asset"] == "hybrid":
        packed.append(pack_resource(scene, table, Path(job["resources"])))
    for frame, d in enumerate(job["depths"], 1):
        _, tool.location.z, keys[0].value, keys[1].value = pose(frame, d)
        tool.keyframe_insert(data_path="location", index=2, frame=frame)
        for key in keys:
            key.keyframe_insert(data_path="value", frame=frame)
    for owner in (tool, pad.data.shape_keys):
        for curve in owner.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.overlay.show_overlays = False
    dest.mkdir(parents=True)
    bpy.ops.wm.save_as_mainfile(
        filepath=str(dest / "press.blend"), check_existing=False, relative_remap=False
    )
    manifest = {
        "asset": job["asset"],
        "mint": mint,
        "materials": job["asset"],
        "external_files": [],
        "packed_resources": packed,
        "output_prefix": "//frame_",
        "blend": "press.blend",
        "frame_pattern": "frame_%04d.png",
        "frames": N,
        "fps": 24,
        "resolution": [640, 360],
        "samples": 16,
        "engine": "CYCLES",
        "device": "CPU",
        "units": "cm",
        "axis": [0, 0, 1],
        "objects": [tool.name, pad.name, cam.name],
        "foam_size": [16, 11, TOP],
        "travel": TRAVEL,
        "press_radius": RADIUS,
        "press_height": HEIGHT,
        "depths": job["depths"],
        "bottom_z": [pose(i, d)[1] for i, d in enumerate(job["depths"], 1)],
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    build(read_job(sys.argv[sys.argv.index("--") + 1]))
