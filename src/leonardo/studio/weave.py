"""Controlled membrane in metres. The caller owns the 24 fps clock and shot.

Only build() needs Blender. The undeformed grid and both relative shape keys
share the same row-major indices, with +X along rows and +Y towards the cove.
"""

from math import atan2, cos, isfinite, log1p, pi, sin, sqrt

RADIUS = 0.12
HALF_WIDTH = 0.65
RAIL_WIDTH = 0.045
GROUND_Z = -0.43
MAX_DEPTH = 0.28
GRID = 97
CENTER_INDEX = GRID * GRID // 2  # 4704, also on the evaluated mesh
_STEP = 2 * HALF_WIDTH / (GRID - 1)


def _rise(distance_sq):
    # A tensioned membrane has a logarithmic far field. Round the point
    # load over the ball's footprint and flatten the four incident quads.
    rounded = sqrt(0.09**2 + max(0.0, distance_sq - 2 * _STEP**2)) - 0.09
    return log1p(rounded / HALF_WIDTH)


_RIM = _rise(HALF_WIDTH**2)


def _modes(x, y):
    """Vertical displacements of the full-load pocket and compression folds."""
    if max(abs(x), abs(y)) >= HALF_WIDTH:
        return 0.0, 0.0
    # Circular at contact, constant on the entire square boundary.
    distance_sq = x * x + y * y - (x * y / HALF_WIDTH) ** 2
    sag = MAX_DEPTH * (_rise(distance_sq) / _RIM - 1)
    # Keep every face touching the projected ball free of wrinkles.
    inner = RADIUS + 2 * _STEP
    u = (sqrt(distance_sq) - inner) / (HALF_WIDTH - inner)
    if u <= 0:
        return sag, 0.0
    theta = atan2(y, x)
    # A small bend in the radial creases, mirrored in both axes and diagonals.
    angle = theta + 0.035 * sin(4 * theta) * sin(pi * u)
    folds = 0.0045 * cos(20 * angle) + 0.002 * cos(32 * angle)
    return sag, folds * sin(pi * u) ** 2


def _weights(depth):
    load = depth / MAX_DEPTH
    return load, max(0.0, load) * (1.6 - 0.6 * load)


def fabric_z(x, y, depth):
    """Evaluate the same relative keys as the mesh, with positive depth down."""
    sag, folds = _modes(x, y)
    load, compression = _weights(depth)
    return load * sag + compression * folds


def _grid():
    axis = [(i - GRID // 2) * _STEP for i in range(GRID)]
    vertices = [(x, y, 0.0) for y in axis for x in axis]
    faces = [
        (i, i + 1, i + 1 + GRID, i + GRID)
        for row in range(GRID - 1)
        for i in range(row * GRID, row * GRID + GRID - 1)
    ]
    return vertices, faces


def _controls(samples):
    """Reject impossible contact before creating any geometry."""
    if not samples:
        raise ValueError("Expected at least one ball and fabric sample")
    for frame, (z, depth) in enumerate(samples, 1):
        if not isfinite(z) or not -MAX_DEPTH <= depth <= MAX_DEPTH:
            raise ValueError(f"Invalid ball height or fabric depth at frame {frame}")
        if z + depth < RADIUS - 1e-9:
            raise ValueError(f"Ball penetrates fabric at frame {frame}")
        yield frame, z, *_weights(depth)


def _material(name, color, roughness):
    import bpy

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = roughness
    return mat, shader.inputs


def _node(mat, kind, x, y=0):
    node = mat.node_tree.nodes.new("ShaderNode" + kind)
    node.location = (x, y)
    return node


def _tint(mat, signal, low, high, start=0.2, end=0.8):
    ramp = _node(mat, "ValToRGB", -420, 220)
    a, b = ramp.color_ramp.elements
    a.color, b.color = (*low, 1), (*high, 1)
    a.position, b.position = start, end
    link = mat.node_tree.links.new
    link(signal, ramp.inputs["Fac"])
    link(ramp.outputs["Color"], mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"])


def _bump(mat, inputs, signal, height):
    bump = _node(mat, "Bump", -370, -150)
    bump.inputs["Strength"].default_value = 0.26
    bump.inputs["Distance"].default_value = height
    link = mat.node_tree.links.new
    link(signal, bump.inputs["Height"])
    link(bump.outputs["Normal"], inputs["Normal"])


def _grain(mat, stretch, scale, *, vary_by_object=False):
    link = mat.node_tree.links.new
    coords = _node(mat, "TexCoord", -1320)
    vector = _node(mat, "VectorMath", -1110)
    vector.operation = "MULTIPLY"
    vector.inputs[1].default_value = stretch
    link(coords.outputs["Object"], vector.inputs[0])
    noise = _node(mat, "TexNoise", -850, 230)
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 3.5
    noise.inputs["Distortion"].default_value = 0.22
    link(vector.outputs[0], noise.inputs["Vector"])
    if vary_by_object:
        # Each cut of oak samples a different section of the same grain.
        noise.noise_dimensions = "4D"
        info = _node(mat, "ObjectInfo", -1110, -245)
        link(info.outputs["Random"], noise.inputs["W"])
    return vector.outputs[0], noise.outputs["Fac"]


def _fabric_material():
    mat, inputs = _material("Indigo canvas", (0.018, 0.135, 0.46), 0.69)
    inputs["Sheen Weight"].default_value = 0.24
    # XY are material coordinates. Discard Z so neither dye nor yarns swim
    # as the keys deform the surface. All relief is shading only.
    xy, dye = _grain(mat, (1, 1, 0), 47)
    _tint(mat, dye, (0.009, 0.084, 0.32), (0.025, 0.17, 0.56))
    link = mat.node_tree.links.new
    # The diagonal phase advances half a cycle per yarn. Alternate which
    # thread sits on top at successive crossings, with smooth transitions.
    weave = _node(mat, "MixRGB", -600, -260)
    for i, axis in enumerate(("DIAGONAL", "X", "Y")):
        band = _node(mat, "TexWave", -850, -190 - 420 * i)
        band.label = ("Over / under", "Warp", "Weft")[i]
        band.wave_type = "BANDS"
        band.bands_direction = axis
        band.inputs["Scale"].default_value = 185
        band.inputs["Distortion"].default_value = 0.18
        band.inputs["Detail Scale"].default_value = 35
        link(xy, band.inputs["Vector"])
        link(band.outputs["Fac"], weave.inputs[i])
    _bump(mat, inputs, weave.outputs[0], 0.00022)
    return mat


def _rubber():
    mat, inputs = _material("Marigold rubber", (0.98, 0.69, 0.008), 0.4)
    _, pores = _grain(mat, (1, 1, 1), 460)
    _bump(mat, inputs, pores, 0.00009)
    return mat


def _oak(name, stretch):
    mat, inputs = _material(name, (0.39, 0.175, 0.063), 0.41)
    inputs["Coat Weight"].default_value = 0.18
    inputs["Coat Roughness"].default_value = 0.26
    _, grain = _grain(mat, stretch, 7, vary_by_object=True)
    _tint(mat, grain, (0.19, 0.066, 0.021), (0.58, 0.298, 0.112), 0.28, 0.73)
    _bump(mat, inputs, grain, 0.00032)
    return mat


def _mesh(scene, name, geometry, mat, *, bevel=0.0):
    import bpy

    vertices, faces = geometry
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    if bevel:
        edge = obj.modifiers.new("Eased edges", "BEVEL")
        edge.width = bevel
        edge.segments = 4
        edge.harden_normals = True
    else:
        for face in mesh.polygons:
            face.use_smooth = True
    return obj


def _ball(scene):
    # Exact poles at +/- radius, without depending on an active view layer.
    import bmesh
    import bpy

    mesh = bpy.data.meshes.new("Hero.Ball")
    sphere = bmesh.new()
    bmesh.ops.create_uvsphere(sphere, u_segments=80, v_segments=48, radius=RADIUS)
    for face in sphere.faces:
        face.smooth = True
    sphere.to_mesh(mesh)
    sphere.free()
    mesh.materials.append(_rubber())
    ball = bpy.data.objects.new("Hero.Ball", mesh)
    scene.collection.objects.link(ball)
    return ball


def _fabric(scene):
    grid = _grid()
    fabric = _mesh(scene, "Hero.Fabric", grid, _fabric_material())
    fabric.shape_key_add(name="Basis", from_mix=False)
    pocket = fabric.shape_key_add(name="Pocket 28 cm", from_mix=False)
    pocket.slider_min = -1.0  # The unloaded cloth can overshoot on release.
    creases = fabric.shape_key_add(name="Compression folds", from_mix=False)
    for i, (x, y, _) in enumerate(grid[0]):
        sag, folds = _modes(x, y)
        pocket.data[i].co.z = sag
        creases.data[i].co.z = folds
    fabric["center_index"] = CENTER_INDEX
    return pocket, creases


def _timber(bottom, top, z0, z1):
    vertices = [(x, y, z) for z, outline in ((z0, bottom), (z1, top)) for x, y in outline]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7)]
    for i in range(4):
        j = (i + 1) % 4
        faces.append((i, j, j + 4, i + 4))
    return vertices, faces


def _frame(scene):
    rails = _oak("Oiled oak · rails", (1, 19, 24))
    legs = _oak("Oiled oak · legs", (21, 19, 1))
    w, outer = HALF_WIDTH, HALF_WIDTH + RAIL_WIDTH
    # Mitres meet at the diagonals. The cloth terminates on the inner
    # vertical face just below the small roundover on the clamping lip.
    outline = [(-outer, -outer), (outer, -outer), (w, -w), (-w, -w)]
    shoulder = -0.062
    rail = _timber(outline, outline, shoulder, 0.004)

    def square(r):
        return [(-r, -r), (r, -r), (r, r), (-r, r)]

    leg = _timber(square(0.015), square(0.021), GROUND_Z, shoulder)
    c = w + RAIL_WIDTH / 2
    corners = [("Front", -c, -c), ("Right", c, -c), ("Back", c, c), ("Left", -c, c)]
    for i, (edge, x, y) in enumerate(corners):
        obj = _mesh(scene, "Rail." + edge, rail, rails, bevel=0.0025)
        obj.rotation_euler.z = i * pi / 2
        foot = _mesh(scene, f"Leg.{i + 1}", leg, legs, bevel=0.002)
        foot.location = (x, y, 0)


def _sweep():
    profile = [(-6, GROUND_Z)]
    for i in range(33):
        angle = i * pi / 64
        profile.append((1.2 + 1.4 * sin(angle), GROUND_Z + 1.4 * (1 - cos(angle))))
    profile.append((profile[-1][0], 6))
    vertices = [(x, y, z) for y, z in profile for x in (-8, 8)]
    faces = [(i, i + 1, i + 3, i + 2) for i in range(0, len(vertices) - 2, 2)]
    return vertices, faces


def _cove(scene):
    mat, _ = _material("Neutral studio sweep", (0.61, 0.61, 0.61), 0.81)
    coord = _node(mat, "TexCoord", -950)
    split = _node(mat, "SeparateXYZ", -730)
    mat.node_tree.links.new(coord.outputs["Generated"], split.inputs[0])
    # Fade from charcoal under the feet to light gray around the bend.
    _tint(mat, split.outputs["Y"], (0.054,) * 3, (0.61,) * 3, 0.8, 0.96)
    _mesh(scene, "Studio.Cove", _sweep(), mat)


def build(scene, samples):
    """Build geometry from [ball center Z, downward depth] at t=(frame-1)/24."""
    controls = list(_controls(samples))
    ball = _ball(scene)
    pocket, creases = _fabric(scene)
    _frame(scene)
    _cove(scene)
    for frame, z, load, compression in controls:
        ball.location.z = z
        ball.keyframe_insert(data_path="location", index=2, frame=frame)
        for key, weight in ((pocket, load), (creases, compression)):
            key.value = weight
            key.keyframe_insert(data_path="value", frame=frame)
    # Linear interpolation preserves clearance on subframes as well.
    for owner in (ball, pocket.id_data):
        for curve in owner.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
