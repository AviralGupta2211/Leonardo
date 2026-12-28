"""AFTER RAIN's perch. Design and sample in local millimetres, link in metres.

The same two swept coordinates sculpt the blade and drive the finer veins in
the shader. Water seats against the triangulation, including between rows.
Only build() and its helpers need Blender.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from math import cos, exp, hypot, pi, sin, sqrt, tau
from random import Random

_MM = 0.001
_FEET = ((-6.2, 6.0), (6.2, 6.0), (-7.6, -9.2), (7.6, -9.2))

# Half widths down the blade. The stalk opens into unequal shoulders, then a
# long drip tip. Hermite interpolation preserves the tangent at each station.
_OUTLINE = (
    (-113, 1.4),
    (-109, 8.7),
    (-99, 17.3),
    (-81, 25.8),
    (-59, 30.6),
    (-36, 31.4),
    (-18, 29.1),
    (0, 26.5),
    (12, 22.7),
    (23, 14.1),
    (31, 5.1),
    (36, 0.12),
)
_ROOTS = (
    -140,
    -119,
    -108,
    -97,
    -86,
    -73,
    -63,
    -51,
    -40,
    -30,
    -18.6,
    -7.1,
    -0.9,
    9.4,
    17.4,
    23.7,
    29.1,
    33.4,
    36.5,
    40,
)


def _mix(a, b, t):
    return a + (b - a) * t


def _ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _spine(y):
    return 3.4 * _ease((y - 12) / 24) - 5.3 * _ease((-y - 14) / 95) * cos((y + 104) / 31)


def _width(y):
    i = max(0, min(len(_OUTLINE) - 2, bisect_right(_OUTLINE, (y, float("inf"))) - 1))
    a, b = _OUTLINE[i]
    c, d = _OUTLINE[i + 1]
    p, q = _OUTLINE[max(0, i - 1)]
    r, s = _OUTLINE[min(len(_OUTLINE) - 1, i + 2)]
    t = (y - a) / (c - a)
    return _mix(b, d, _ease(t)) + (c - a) * t * (1 - t) * (
        (1 - t) * (d - q) / (c - p) - t * (s - b) / (r - a)
    )


def _edge(y, side):
    width = _width(y)
    asymmetry = side * (0.042 * sin(0.081 * y + 1.3) - 0.025)
    ripple = 0.42 * sin(0.32 * y + 1.6 * side) + 0.17 * sin(1.32 * y + 0.7 * side)
    ripple += 0.105 * sin(2.71 * y - side) + 0.065 * sin(4.11 * y)
    # Small adjacent bites on one margin, a single older wound opposite.
    if side < 0:
        ripple -= 1.36 * exp(-(((y + 15.5) / 1.17) ** 2)) + 0.83 * exp(-(((y + 13.8) / 0.7) ** 2))
    else:
        ripple -= 1.75 * exp(-(((y - 10.2) / 1.28) ** 2))
    return _spine(y) + side * (width * (1 + asymmetry) + ripple * _ease(width / 7))


def _veins(x, y):
    """Follow each lateral back to its origin. Integers fall on veins."""
    u = x - _spine(y)
    d = abs(u)
    root = y - d * (0.45 + 0.011 * d + 0.045 * sin(0.19 * y)) - 0.063 * u
    root += 0.34 * sin(0.63 * d + 0.18 * y) * _ease(d / 5)
    i = min(len(_ROOTS) - 2, max(0, bisect_right(_ROOTS, root) - 1))
    fan = i + (root - _ROOTS[i]) / (_ROOTS[i + 1] - _ROOTS[i])
    # Bow cross-veins between the laterals, with different forks at each join.
    cross = 0.32 * d + 0.068 * y - 0.35 * abs(sin(pi * fan))
    cross += 0.13 * sin(0.74 * d + 0.51 * y) + 0.18 * sin(0.25 * u - 0.22 * y)
    return fan, cross


def _rib(x, y):
    width = 0.19 + 0.006 * (36 - y)
    distance = abs(x - _spine(y)) / width
    return exp(-distance * distance) * _ease(3.5 - distance) * _ease((36 - y) / 9)


def height(x, y):
    """Upper surface height in mm at a point on the blade, before shader bump."""
    saddle = 0.007 * x * x + 0.009 * x - 0.0018 * y * y
    d = x - _spine(y)
    rib = (0.14 + 0.0047 * (36 - y)) * _rib(x, y)
    free = 1 - (1 - _ease((abs(x) - 9) / 8)) * (1 - _ease((abs(y) - 12) / 10))
    if not free:
        return saddle + rib
    width = _width(y)
    u = d / max(width, 3)
    bend = 10.2 * _ease((-y - 25) / 94) - 4.9 * _ease((y - 14) / 22)
    twist = d * (0.084 * sin(0.066 * y - 0.6) + 0.054 * cos(0.13 * y))
    curl = _ease(width / 12) * u**3 * (0.83 * sin(0.23 * y) - 0.97 * u + 0.37 * sin(0.53 * y + u))
    fan, _ = _veins(x, y)
    # Puffed lamina either side of a narrow raised vascular bundle.
    relief = 0.14 * exp(-(((fan - round(fan)) / 0.066) ** 2)) - 0.15 * cos(tau * fan)
    return saddle + rib + free * (bend + twist + curl + relief * _ease(abs(d) / 4))


@dataclass
class _Mesh:
    points: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    veins: list = field(default_factory=list)
    sap: list = field(default_factory=list)

    def bridge(self, start, count):
        """Join a pair of successive closed rings, winding outwards."""
        for j in range(count):
            a = start + j
            b = start + (j + 1) % count
            self.faces.append((a, a + count, b + count, b))


# Reserve the closest sampling for the moving foreground and the four contacts.
_ROWS = tuple(range(-113, -25)) + tuple(i / 2 for i in range(-50, 73))
_HALF = 61
_STRIDE = 2 * _HALF + 1


def _blade():
    mesh = _Mesh()
    for y in _ROWS:
        left, right, center = _edge(y, -1), _edge(y, 1), _spine(y)
        for col in range(-_HALF, _HALF + 1):
            t = abs(col) / _HALF
            # A tighter grid on the rib and along the curled margins.
            r = t * (0.32 + t * (1.66 - 0.98 * t))
            x = _mix(center, left if col < 0 else right, r)
            a = len(mesh.points)
            mesh.points.append((x, y, height(x, y)))
            wear = 0.57 + 0.31 * sin(0.48 * y + 2.4 * r) + 0.09 * cos(1.66 * y)
            mesh.veins.append((*_veins(x, y), wear * _ease((r - 0.963) / 0.037)))
            mesh.sap.append(_rib(x, y))
            if y != _ROWS[-1] and col != _HALF:
                mesh.faces.extend(((a, a + 1, a + _STRIDE + 1), (a, a + _STRIDE + 1, a + _STRIDE)))

    # Fold the lip under. A single translucent sheet through the interior
    # admits raking backlight without a second diffuse bounce.
    end = len(mesh.points)
    rim = [
        *range(_STRIDE - 1),
        *range(_STRIDE - 1, end - 1, _STRIDE),
        *range(end - 1, end - _STRIDE, -1),
        *range(end - _STRIDE, 0, -_STRIDE),
    ]
    for inset, depth in ((-0.022, 0.046), (0.075, 0.125)):
        start = len(mesh.points)
        for j, a in enumerate(rim):
            x, y, z = mesh.points[a]
            mesh.points.append((_mix(x, _spine(y), inset / _width(y)), y, z - depth))
            mesh.veins.append((*mesh.veins[a][:2], 1.0))
            mesh.sap.append(0.0)
            b = (j + 1) % len(rim)
            mesh.faces.append((a, start + j, start + b, rim[b]))
        rim = list(range(start, len(mesh.points)))
    return mesh


def _seat(blade, x, y):
    """Intersect a vertical line with the explicit diagonal of a blade quad."""
    row = bisect_right(_ROWS, y) - 1
    if not 0 <= row < len(_ROWS) - 1:
        raise ValueError("Water beyond leaf tip or stem")
    t = (y - _ROWS[row]) / (_ROWS[row + 1] - _ROWS[row])
    points = blade.points

    def column_x(i):
        a = row * _STRIDE + i
        return _mix(points[a][0], points[a + _STRIDE][0], t)

    col = bisect_right(range(_STRIDE), x, key=column_x) - 1
    if not 0 <= col < _STRIDE - 1:
        raise ValueError("Water beyond blade margin")
    a = row * _STRIDE + col
    b = a + _STRIDE + 1
    dx = _mix(points[a][0], points[b][0], t)
    dz = _mix(points[a][2], points[b][2], t)
    i = a if x >= dx else b - 1
    return dz + (x - dx) * (points[i + 1][2] - points[i][2]) / (points[i + 1][0] - points[i][0])


def _stalk(t):
    """Petiole centre and its outward unit tangent in the perch frame."""
    base = _spine(-113)
    position = (
        base - 6.7 * t + 1.5 * sin(3.7 * t),
        -111.7 - 37 * t,
        height(base, -113) - 0.86 - 12.4 * t - 7.3 * t * t,
    )
    direction = (-6.7 + 5.55 * cos(3.7 * t), -37, -12.4 - 14.6 * t)
    length = hypot(*direction)
    return position, tuple(v / length for v in direction)


def petiole_end():
    """Return the local junction in mm and the unit vector toward the plant."""
    return _stalk(1.0)


def _petiole():
    mesh = _Mesh()
    sides = 20
    for i in range(33):
        t = i / 32
        (x, y, z), (dx, dy, dz) = _stalk(t)
        flat = hypot(dx, dy)
        radius = 1.37 - 0.41 * t + 0.49 * exp(-14 * t)
        for j in range(sides):
            angle = -tau * j / sides
            u, v = cos(angle), sin(angle)
            # Shallow channel above, round below.
            h = radius * (0.83 * v - 0.28 * max(v, 0) ** 8)
            mesh.points.append(
                (
                    x - (dy * u * radius + dx * dz * h) / flat,
                    y + (dx * u * radius - dy * dz * h) / flat,
                    z + flat * h,
                )
            )
            mesh.veins.append((0.5, 1.5 + 4 * u, 0.0))
            mesh.sap.append(0.42 + 0.31 * v)
        if i:
            mesh.bridge((i - 1) * sides, sides)
    mesh.faces.append(tuple(range(sides)))
    mesh.faces.append(tuple(reversed(range(32 * sides, 33 * sides))))
    return mesh


@dataclass(frozen=True)
class _Bead:
    x: float
    y: float
    radius: float
    stretch: float
    angle: float
    spin: float

    @property
    def reach(self):
        return self.radius * self.stretch * 1.13


def _dew():
    """Pin six large lenses by hand. Scatter smaller beads in broken trails."""
    drops = [
        _Bead(-13.8, 8.7, 2.04, 1.09, 79, 1.07),
        _Bead(12.7, 0.6, 1.56, 1.03, 92, -0.43),
        _Bead(7.1, 21.8, 1.78, 1.12, 76, 1.91),
        _Bead(-16.8, -15.9, 1.47, 1.06, 86, 2.29),
        _Bead(10.3, -29.2, 2.35, 1.21, 72, -1.36),
        _Bead(-10.8, -52.7, 1.91, 1.15, 80, 0.82),
    ]
    rng = Random(250)
    for cx, cy, count, spread in (
        (-14, 9, 21, 4.1),
        (15, 1, 16, 4.7),
        (-4, 18, 13, 3.2),
        (5, 26, 10, 3.1),
        (-17, -18, 13, 6.4),
        (11, -32, 19, 6.6),
        (-12, -54, 13, 8.5),
        (6, -82, 11, 7.4),
        (5, -8, 27, 14.6),
    ):
        for _ in range(count):
            y = rng.gauss(cy, spread)
            x = rng.gauss(cx + 0.37 * (y - cy), spread * 0.58)
            r = 0.084 + 0.84 * rng.random() ** 3.6
            bead = _Bead(x, y, r, rng.uniform(1, 1.15), rng.uniform(78, 102), rng.random() * tau)
            gap = bead.reach + 0.45
            if not -108 < y < 32 or abs(x - _spine(y)) < gap + 0.72:
                continue
            if any(not _edge(v, -1) + gap < x < _edge(v, 1) - gap for v in (y - gap, y, y + gap)):
                continue
            if any(hypot(x - a, y - b) < gap + 2.3 for a, b in _FEET):
                continue
            if all(hypot(x - d.x, y - d.y) > bead.reach + d.reach + 0.12 for d in drops):
                drops.append(bead)
    return drops


def _cap(blade, bead):
    """A rounded free surface relaxing to a pinned, slightly lobed footprint."""
    x, y, r = bead.x, bead.y, bead.radius
    z = _seat(blade, x, y)
    step = r * 0.46
    sx = (_seat(blade, x + step, y) - _seat(blade, x - step, y)) / (2 * step)
    sy = (_seat(blade, x, y + step) - _seat(blade, x, y - step)) / (2 * step)
    # Local tangent frame. The apex leans with the blade, even on the rolled edge.
    n = 1 / sqrt(1 + sx * sx + sy * sy)
    e = 1 / hypot(1, sx)
    normal = (-sx * n, -sy * n, n)
    tangent = (e, 0, sx * e)
    across = (-sy * sx * n * e, n / e, sy * n * e)
    theta = bead.angle * pi / 180
    sides, rings = (44, 17) if r > 1 else (24, 10) if r > 0.36 else (14, 7)
    mesh = _Mesh()
    sink = min(0.039, r * 0.09)
    for i in range(rings + 1):
        t = i / rings
        h = r * (cos(theta * t) - cos(theta)) / sin(theta)
        radius = r * sin(theta * t) / sin(theta)
        pin = _ease((t - 0.48) / 0.52)
        for j in range(sides if i else 1):
            a = tau * j / sides
            rho = radius * (1 + pin * (0.033 * sin(3 * a + bead.spin) + 0.016 * cos(5 * a)))
            u = rho * cos(a) * _mix(1, bead.stretch, 0.35 + 0.65 * t)
            v = rho * sin(a)
            p = u * cos(bead.spin) - v * sin(bead.spin)
            q = u * sin(bead.spin) + v * cos(bead.spin)
            xx = x + p * tangent[0] + q * across[0]
            yy = y + q * across[1]
            zz = z + p * tangent[2] + q * across[2]
            if pin:
                zz = _mix(zz, _seat(blade, xx, yy) - sink, pin)
            mesh.points.append((xx + h * normal[0], yy + h * normal[1], zz + h * normal[2]))
        if i > 1:
            mesh.bridge(1 + (i - 2) * sides, sides)
    # Close just inside the cuticle. Subdivide larger bases to follow the
    # puckers, keeping glass from jutting through the back as a pointed cone.
    footprint = mesh.points[-sides:]
    divisions = 5 if r > 1 else 2 if r > 0.36 else 1
    for k in range(1, divisions):
        for px, py, _ in footprint:
            xx, yy = _mix(px, x, k / divisions), _mix(py, y, k / divisions)
            mesh.points.append((xx, yy, _seat(blade, xx, yy) - sink))
        mesh.bridge(len(mesh.points) - 2 * sides, sides)
    base = len(mesh.points)
    mesh.points.append((x, y, z - sink))
    for j in range(sides):
        k = (j + 1) % sides
        mesh.faces.append((0, 1 + j, 1 + k))
        mesh.faces.append((base, base - sides + k, base - sides + j))
    return mesh


def _graph(name):
    import bpy

    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()

    def node(kind, label, x, y, **properties):
        item = tree.nodes.new("ShaderNode" + kind)
        item.name = item.label = label
        item.location = (x * 244, y * 240)
        for key, value in properties.items():
            setattr(item, key, value)
        return item

    return material, node, tree.links.new


def _chlorophyll():
    material, node, link = _graph("Perch | Emerald and olive cuticle")
    material.diffuse_color = (0.026, 0.106, 0.023, 1.0)

    def math(op, name, x, y, a, b, c=None):
        result = node("Math", name, x, y, operation=op)
        for i, value in enumerate((a, b, c)):
            if isinstance(value, float):
                result.inputs[i].default_value = value
            elif value is not None:
                link(value, result.inputs[i])
        return result.outputs[0]

    def falloff(name, x, y, source, width, strength):
        profile = node("MapRange", name, x, y, interpolation_type="SMOOTHSTEP")
        link(source, profile.inputs["Value"])
        profile.inputs["From Max"].default_value = width
        profile.inputs["To Min"].default_value = strength
        profile.inputs["To Max"].default_value = 0
        return profile.outputs["Result"]

    def noise(name, y, scale, detail, distortion):
        texture = node("TexNoise", name, -6, y)
        texture.inputs["Scale"].default_value = scale
        texture.inputs["Detail"].default_value = detail
        texture.inputs["Roughness"].default_value = 0.63
        texture.inputs["Distortion"].default_value = distortion
        link(local, texture.inputs["Vector"])
        return texture.outputs["Fac"]

    local = node("TexCoord", "Fixed to the perch", -8, 0).outputs["Object"]
    pigment = noise("Uneven chlorophyll", 2, 167, 4.4, 0.38)
    grain = noise("Epidermis", -2.6, 4260, 2.6, 0.12)
    cells = node("TexVoronoi", "Areoles", -6, -0.3, feature="DISTANCE_TO_EDGE")
    cells.inputs["Scale"].default_value = 1280
    link(local, cells.inputs["Vector"])
    net = falloff("Fine tracery", -5, -0.4, cells.outputs["Distance"], 0.092, 0.116)

    field = node("Attribute", "Vein coordinates", -8, 5, attribute_name="Perch veins")
    split = node("SeparateXYZ", "Laterals, cross veins, margin", -7, 5)
    link(field.outputs["Vector"], split.inputs[0])
    rib = node("Attribute", "Primary", -4, 3.1, attribute_name="Perch midrib")
    lateral = math("PINGPONG", "Lateral spacing", -6, 5, split.outputs["X"], 0.5)
    cross = math("PINGPONG", "Cross spacing", -6, 3.6, split.outputs["Y"], 0.5)
    bundle = falloff("Secondary", -5, 5, lateral, 0.034, 0.77)
    strand = falloff("Tertiary", -5, 3.4, cross, 0.046, 0.32)
    veins = math("MAXIMUM", "Forks", -4, 4.6, bundle, strand)
    veins = math("MAXIMUM", "Spine", -3, 4.3, veins, rib.outputs["Fac"])
    veins = math("MAXIMUM", "Reticulum", -2, 3.2, veins, net)
    value = math("MULTIPLY_ADD", "Sap", -1, 3.2, veins, 0.256, pigment)
    ramp = node("ValToRGB", "Rain forest greens", 0, 3.2)
    link(value, ramp.inputs[0])
    colors = ramp.color_ramp.elements
    colors[0].position, colors[0].color = 0.22, (0.002, 0.017, 0.006, 1)
    colors[1].color = (0.21, 0.26, 0.052, 1)
    colors.new(0.43).color = (0.007, 0.055, 0.014, 1)
    colors.new(0.57).color = (0.016, 0.096, 0.019, 1)
    colors.new(0.69).color = (0.051, 0.134, 0.017, 1)
    colors.new(0.80).color = (0.103, 0.182, 0.029, 1)
    edge = node("MixRGB", "Bruised copper edge", 1.5, 3.6)
    link(split.outputs["Z"], edge.inputs[0])
    link(ramp.outputs[0], edge.inputs[1])
    edge.inputs[2].default_value = (0.116, 0.064, 0.009, 1)

    relief = math("MULTIPLY_ADD", "Pores and veins", 0, 0.7, grain, 0.41, veins)
    bump = node("Bump", "Wax relief", 1.5, 0.7)
    bump.inputs["Strength"].default_value = 0.53
    bump.inputs["Distance"].default_value = 0.049 * _MM
    link(relief, bump.inputs["Height"])
    gloss = math("MULTIPLY_ADD", "Patchy gloss", 1.5, -1, pigment, 0.44, 0.092)
    wax = node("BsdfPrincipled", "Waxy film", 3, 2.6)
    wax.inputs["IOR"].default_value = 1.43
    wax.inputs["Specular IOR Level"].default_value = 0.39
    wax.inputs["Coat Weight"].default_value = 0.17
    wax.inputs["Coat Roughness"].default_value = 0.135
    link(edge.outputs[0], wax.inputs["Base Color"])
    link(gloss, wax.inputs["Roughness"])
    link(bump.outputs[0], wax.inputs["Normal"])
    link(bump.outputs[0], wax.inputs["Coat Normal"])

    tint = node("VectorMath", "Warm transmitted light", 3, 4.4, operation="MULTIPLY")
    tint.inputs[1].default_value = (3.2, 2.36, 1.18)
    link(edge.outputs[0], tint.inputs[0])
    thin = node("BsdfTranslucent", "Sun through the blade", 4.5, 4.4)
    link(tint.outputs[0], thin.inputs["Color"])
    mix = node("MixShader", "Leaf thickness", 5.5, 3.5)
    mix.inputs[0].default_value = 0.27
    link(wax.outputs[0], mix.inputs[1])
    link(thin.outputs[0], mix.inputs[2])
    link(mix.outputs[0], node("OutputMaterial", "Leaf", 6.5, 3.5).inputs["Surface"])
    return material


def _rainwater():
    material, node, link = _graph("Perch | Clear rain")
    material.diffuse_color = (0.67, 0.92, 0.96, 0.72)
    glass = node("BsdfGlass", "Rain lens", 0, 0)
    glass.inputs["IOR"].default_value = 1.333
    glass.inputs["Roughness"].default_value = 0.024
    # Keep the refraction for camera rays. Transmit a soft contact shadow
    # without tracing a specular caustic for direct lighting.
    path = node("LightPath", "Direct lighting", 0, 2)
    through = node("BsdfTransparent", "Damped shadow", 0, -1.6)
    through.inputs["Color"].default_value = (0.78, 0.84, 0.81, 1)
    mix = node("MixShader", "Wet contact", 1.2, 0.5)
    link(path.outputs["Is Shadow Ray"], mix.inputs[0])
    link(glass.outputs[0], mix.inputs[1])
    link(through.outputs[0], mix.inputs[2])
    link(mix.outputs[0], node("OutputMaterial", "Water", 2.3, 0.5).inputs["Surface"])
    return material


def _link(root, name, geometry, material, origin=(0, 0, 0)):
    import bpy

    mesh = bpy.data.meshes.new(name)
    vertices = [
        tuple((v - offset) * _MM for v, offset in zip(point, origin)) for point in geometry.points
    ]
    mesh.from_pydata(vertices, [], geometry.faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    if geometry.veins:
        field = mesh.attributes.new("Perch veins", "FLOAT_VECTOR", "POINT")
        field.data.foreach_set("vector", [v for point in geometry.veins for v in point])
        rib = mesh.attributes.new("Perch midrib", "FLOAT", "POINT")
        rib.data.foreach_set("value", geometry.sap)
    mesh.materials.append(material)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = root
    obj.location = tuple(v * _MM for v in origin)
    return obj


def build(root):
    """Attach the editable wet perch to root and return the blade object."""
    tissue = _chlorophyll()
    water = _rainwater()
    blade = _blade()
    main = _link(root, "Perch | Lanceolate blade", blade, tissue)
    _link(root, "Perch | Channelled petiole", _petiole(), tissue)
    spray = _Mesh()
    for i, bead in enumerate(_dew()):
        cap = _cap(blade, bead)
        if bead.radius > 1:
            origin = (bead.x, bead.y, _seat(blade, bead.x, bead.y))
            _link(root, f"Perch | Rain lens {i + 1:02d}", cap, water, origin)
        else:
            offset = len(spray.points)
            spray.points.extend(cap.points)
            spray.faces.extend(tuple(offset + j for j in face) for face in cap.faces)
    _link(root, "Perch | Scattered dew", spray, water)
    return main
