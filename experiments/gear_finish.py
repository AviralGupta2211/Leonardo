"""Local, positive-Z dial work for the involute transmission (Blender 4.5).

Call decorate(plan, objects) once after creating the gears. The wheel origins
are the shaft centers, with unit scale and an unrotated top face at z=0.15.
All colors are scene-linear. No operators, external textures or scene setup.
"""

from math import acos, cos, pi, sin, tau

_FACE = 0.15


def _metal(name, color, roughness, metallic=1.0):
    """Vary polish across fine circular tool paths in local Blender units."""
    import bpy

    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.diffuse_color = (*color, 1)
    material.metallic = metallic
    material.roughness = roughness
    nodes = material.node_tree.nodes
    link = material.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = material.diffuse_color
    shader.inputs["Metallic"].default_value = metallic

    coords = nodes.new("ShaderNodeTexCoord")
    radius = nodes.new("ShaderNodeVectorMath")
    radius.operation = "LENGTH"
    plane = nodes.new("ShaderNodeVectorMath")
    plane.operation = "MULTIPLY"
    plane.inputs[1].default_value = (1, 1, 0)
    link(coords.outputs["Object"], plane.inputs[0])
    link(plane.outputs[0], radius.inputs[0])
    grain = nodes.new("ShaderNodeTexNoise")
    grain.noise_dimensions = "1D"
    grain.inputs["Scale"].default_value = 420
    grain.inputs["Detail"].default_value = 1
    link(radius.outputs["Value"], grain.inputs["W"])
    polish = nodes.new("ShaderNodeMath")
    polish.operation = "MULTIPLY_ADD"
    polish.inputs[1].default_value = 0.12
    polish.inputs[2].default_value = roughness - 0.06
    link(grain.outputs["Fac"], polish.inputs[0])
    link(polish.outputs[0], shader.inputs["Roughness"])
    for i, node in enumerate((coords, plane, radius, grain, polish), start=-5):
        node.location = (shader.location.x + 200 * i, shader.location.y)
    return material


def _point(r, angle, z):
    return r * cos(angle), r * sin(angle), _FACE + z


class _Relief:
    """Accumulate the turned profiles, pocket walls and small parts in one mesh."""

    def __init__(self, radius):
        self.radius = radius
        self.height = min(0.135, 0.18 * radius)
        self.segments = 96 if radius < 0.6 else 160
        self.vertices = []
        self.faces = []
        self.indices = []
        self.materials = []

    def row(self, points):
        start = len(self.vertices)
        self.vertices.extend(points)
        return list(range(start, len(self.vertices)))

    def face(self, material, indices):
        if material not in self.materials:
            self.materials.append(material)
        self.indices.append(self.materials.index(material))
        self.faces.append(indices)

    def strip(self, material, a, b, closed=True):
        # Rows run counterclockwise. From inner to outer this faces +Z.
        for i in range(0 if closed else 1, len(a)):
            self.face(material, (a[i - 1], b[i - 1], b[i], a[i]))

    def turn(self, profile, segments=None):
        """Each (radius, elevation, material) finishes the band from the prior row."""
        count = segments or self.segments
        prior = None
        for r, z, material in profile:
            row = self.row(_point(r, tau * i / count, z) for i in range(count))
            if prior is not None:
                self.strip(material, prior, row)
            prior = row
        return prior

    def attach(self, wheel):
        import bpy

        name = f"{wheel.name} | Dial"
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        for material in self.materials:
            mesh.materials.append(material)
        mesh.polygons.foreach_set("material_index", self.indices)
        mesh.update()
        detail = bpy.data.objects.new(name, mesh)
        detail.parent = wheel
        wheel.users_collection[0].objects.link(detail)


def _web(part, hub, body, edge, shadow, graphite):
    """Round-ended sector pockets cut into a raised web above a common dark floor."""
    r, h = part.radius, part.height
    bays = 5 if r < 0.5 else 6 if r < 0.95 else 8
    pitch = tau / bays
    inner, outer = hub + 0.037 * r, 0.722 * r
    corner = 0.051 * r
    half = 0.34 * pitch
    top = 0.30 * h
    part.turn([(hub - 0.01 * r, 0.03 * h, None), (0.78 * r, 0.03 * h, graphite)])

    def boundary(center, allowance):
        # A rounded rectangle in polar coordinates. Keep the corner centers
        # fixed between courses so the polished bevel follows the entire opening.
        fillet = corner + allowance
        sweep = fillet / ((outer + inner) / 2)
        flat = half - corner / ((outer + inner) / 2)
        end = [(flat + sweep * sin(i * pi / 8), fillet * cos(i * pi / 8)) for i in range(5)]
        samples = [(-a, d) for a, d in reversed(end)]
        samples.extend((flat * i / 8, fillet) for i in range(-7, 8))
        samples.extend(end)
        return [(center + a, inner + corner - d, outer - corner + d) for a, d in samples]

    spokes = []
    for i in range(bays):
        center = (i + 0.5) * pitch
        prior = None
        for allowance, z, finish in (
            (0, 0.02 * h, None),
            (0, 0.21 * h, shadow),
            (0.045 * h, 0.26 * h, body),
            (0.105 * h, top, edge),
        ):
            outline = boundary(center, allowance)
            outside = part.row(_point(hi, a, z) for a, _, hi in outline)
            inside = part.row(_point(lo, a, z) for a, lo, _ in outline)
            loop = outside + inside[::-1]
            if prior is not None:
                part.strip(finish, prior, loop)
            prior = loop

        # Continue the top face to the two turned collars. Bridge the gap
        # between successive pockets with a solid, radially tapered spoke.
        limits = (hub - 0.008 * r, 0.78 * r)
        foot = part.row(_point(limits[0], a, top) for a, _, _ in outline)
        lip = part.row(_point(limits[1], a, top) for a, _, _ in outline)
        part.strip(body, foot, inside, closed=False)
        part.strip(body, outside, lip, closed=False)
        start = [foot[0], inside[0], outside[0], lip[0]]
        end = [foot[-1], inside[-1], outside[-1], lip[-1]]
        spokes.append((start, end))

    for i, (start, _) in enumerate(spokes):
        previous = spokes[i - 1][1]
        # Split long chords so they stay beneath the circular rim.
        extent = pitch / 2 - half - 0.105 * h / ((outer + inner) / 2)
        for offset in (-0.5, 0, 0.5):
            angle = i * pitch + offset * extent
            row = part.row(
                _point(x, angle, top)
                for x in (limits[0], inner + corner, outer - corner, limits[1])
            )
            part.strip(body, row, previous, closed=False)
            previous = row
        part.strip(body, start, previous, closed=False)


def _dial(part, body, edge, shadow, graphite):
    r, h = part.radius, part.height
    hub = 0.085 + 0.13 * r
    _web(part, hub, body, edge, shadow, graphite)
    part.turn(
        [
            (0.072, 0.50 * h, None),
            (hub - 0.045 * r, 0.50 * h, body),
            (hub - 0.034 * r, 0.46 * h, edge),
            (hub - 0.025 * r, 0.46 * h, shadow),
            (hub - 0.017 * r, 0.50 * h, edge),
            (hub, 0.50 * h, body),
            (hub + 0.014 * r, 0.42 * h, edge),
            (hub + 0.014 * r, 0.015 * h, shadow),
        ]
    )
    # The chapter ring sits below a pair of bright, chamfered guard rails.
    part.turn(
        [
            (r * x, h * z, material)
            for x, z, material in (
                (0.756, 0.015, None),
                (0.756, 0.38, shadow),
                (0.769, 0.46, edge),
                (0.810, 0.46, body),
                (0.817, 0.42, edge),
                (0.817, 0.36, shadow),
                (0.940, 0.36, graphite),
                (0.940, 0.42, shadow),
                (0.948, 0.46, edge),
                (0.982, 0.46, body),
                (0.999, 0.34, edge),
                (0.999, -0.001, shadow),
            )
        ]
    )
    count = 60 if r < 0.6 else 120
    for i in range(count):
        major = i % 5 == 0
        angle = tau * i / count
        width = (0.095 if major else 0.048) * tau / count
        mark = part.row(
            _point(x * r, angle + delta, 0.366 * h)
            for x, delta in (
                (0.835 if major else 0.881, -width),
                (0.925, -width),
                (0.925, width),
                (0.835 if major else 0.881, width),
            )
        )
        part.face(edge if major else body, mark)


def _axle(part, body, edge, steel, shadow, graphite):
    """Fixed-size washer, fluted nut and split, bevelled steel screw head."""
    base = 0.50 * part.height
    part.turn(
        [
            (0.050, base + 0.017, None),
            (0.069, base + 0.017, shadow),
            (0.073, base + 0.021, edge),
            (0.080, base + 0.021, body),
            (0.086, base + 0.015, edge),
            (0.086, base - 0.003, shadow),
        ],
        80,
    )
    lower = part.row(_point(0.066 - (i % 2) * 0.003, tau * i / 96, base + 0.016) for i in range(96))
    upper = part.row(_point(0.066 - (i % 2) * 0.003, tau * i / 96, base + 0.036) for i in range(96))
    part.strip(steel, upper, lower)
    crown = part.turn(
        [
            (0.044, base + 0.036, None),
            (0.049, base + 0.042, shadow),
            (0.059, base + 0.042, steel),
        ],
        96,
    )
    part.strip(steel, crown, upper)
    floor = part.row(_point(0.046, tau * i / 64, base + 0.037) for i in range(64))
    part.face(graphite, floor)
    for direction in (0.37, 0.37 + pi):
        prior = None
        for radius, slot, height, material in (
            (0.045, 0.005, 0.036, None),
            (0.045, 0.005, 0.054, shadow),
            (0.041, 0.008, 0.058, steel),
        ):
            span = acos(slot / radius)
            row = part.row(
                _point(radius, direction + span * (i / 16 - 1), base + height) for i in range(33)
            )
            if prior is not None:
                part.strip(material, row, prior)
            prior = row
        part.face(steel, row)


def decorate(plan, objects):
    """Finish the original wheel faces and parent one local relief to each wheel."""
    alloys = {
        "driver": ("Honey brass", (0.86, 0.47, 0.135)),
        "idler": ("Tempered blue steel", (0.22, 0.36, 0.53)),
        "output": ("Rose bronze", (0.81, 0.32, 0.135)),
    }
    gilt = _metal("Pale gold", (0.98, 0.74, 0.38), 0.19)
    steel = _metal("Polished nickel", (0.75, 0.81, 0.86), 0.21)
    shadow = _metal("Gunmetal", (0.065, 0.089, 0.125), 0.32, 0.86)
    graphite = _metal("Recess enamel", (0.008, 0.016, 0.030), 0.42, 0.36)
    for wheel in plan["wheels"]:
        key = wheel["id"]
        obj = objects[key]
        name, color = alloys[key]
        body = _metal(name, color, 0.285)
        if not obj.material_slots:
            obj.data.materials.append(body)
        if obj.data.users > 1:
            obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = body
        root = plan["module"] * (wheel["teeth"] / 2 - 1.25)
        part = _Relief(root - 0.011)
        edge = steel if key == "idler" else gilt
        _dial(part, body, edge, shadow, graphite)
        _axle(part, body, edge, steel, shadow, graphite)
        part.attach(obj)
