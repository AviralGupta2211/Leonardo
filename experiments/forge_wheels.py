"""Machined spur wheels for the Forge assembly. All dimensions are in scene units."""

from math import cos, hypot, pi, sin, tau

if __package__:
    from . import gear_finish, gear_studio
else:  # Blender scripts with experiments on sys.path
    import gear_finish
    import gear_studio


def _finishes():
    turned = gear_finish._metal
    plain = gear_studio.metal
    return {
        "nickel": turned("Satin nickel steel", (0.60, 0.64, 0.68), 0.285),
        "case": turned("Case hardened steel", (0.225, 0.267, 0.31), 0.31),
        "land": turned("Ground lands", (0.66, 0.70, 0.74), 0.215),
        "journal": turned("Honed journals", (0.40, 0.45, 0.50), 0.23),
        "bronze": turned("Thrust bronze", (0.71, 0.36, 0.13), 0.28),
        "cut": plain("Milled returns", (0.29, 0.33, 0.37), 1, 0.34),
        "lock": plain("Phosphate steel", (0.145, 0.174, 0.20), 0.96, 0.305),
        "key": plain("Drawn key stock", (0.50, 0.54, 0.57), 1, 0.26),
    }


def _point(r, a, z):
    return r * cos(a), r * sin(a), z


class _Mesh:
    def __init__(self, segments):
        self.segments = segments
        self.vertices = []
        self.faces = []
        self.slots = {}
        self.indices = []

    def row(self, points):
        start = len(self.vertices)
        self.vertices.extend(points)
        return list(range(start, len(self.vertices)))

    def ring(self, r, z):
        return self.row(_point(r, tau * i / self.segments, z) for i in range(self.segments))

    def face(self, finish, vertices):
        self.indices.append(self.slots.setdefault(finish, len(self.slots)))
        self.faces.append(vertices)

    def strip(self, finish, a, b, *, closed=True):
        # CCW rows, proceeding out across the face and down the outside diameter.
        for i in range(0 if closed else 1, len(a)):
            self.face(finish, (a[i - 1], b[i - 1], b[i], a[i]))

    def turn(self, row, profile):
        for r, z, finish in profile:
            following = self.ring(r, z)
            self.strip(finish, row, following)
            row = following
        return row

    def object(self, name, finishes, parent=None, bevel=0):
        import bpy

        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        for finish in self.slots:
            mesh.materials.append(finishes[finish])
        mesh.polygons.foreach_set("material_index", self.indices)
        mesh.update()
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=0.49)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        if parent is not None:
            obj.parent = parent
        if bevel:
            mod = obj.modifiers.new("Edge break", "BEVEL")
            mod.limit_method = "ANGLE"
            mod.angle_limit = 0.52
            mod.width = bevel
            mod.segments = 3
            mod.harden_normals = True
            obj.modifiers.new("Machined normals", "WEIGHTED_NORMAL").keep_sharp = True
        return obj


def _inset(points, width):
    """Intersect the two inward-offset lines at each corner of a CCW outline."""
    normals = []
    for i, (x, y) in enumerate(points):
        u, v = points[i - 1]
        length = hypot(x - u, y - v)
        normals.append(((v - y) / length, (x - u) / length))
    for i, (x, y) in enumerate(points):
        a, b = normals[i]
        c, d = normals[(i + 1) % len(points)]
        step = width / (1 + a * c + b * d)
        yield x + step * (a + c), y + step * (b + d)


def _teeth(mesh, spec, upper, lower, steel):
    """Keep the sampled involutes intact between two narrow 45 degree chamfers."""
    outline = spec["profile"]
    width = 0.0034
    inset = list(_inset(outline, width))
    top = mesh.row((x, y, 0.15) for x, y in inset)
    high = mesh.row((x, y, 0.15 - width) for x, y in outline)
    low = mesh.row((x, y, width) for x, y in outline)
    bottom = mesh.row((x, y, 0) for x, y in inset)
    mesh.strip("land", top, high)
    mesh.strip("journal" if steel == "nickel" else "case", high, low)
    mesh.strip("land", low, bottom)

    # Each tooth is visible from just inside its root on the centerline.
    # Fan to that point, then close the arcs between fans at each valley.
    teeth = spec["teeth"]
    stride = len(outline) // teeth
    for rim, edge, direction in ((upper, top, 1), (lower, bottom, -1)):
        for i in range(teeth):
            start = round(i * len(rim) / teeth)
            stop = round((i + 1) * len(rim) / teeth)
            valley = i * stride + stride // 2
            for j in range(valley - stride, valley):
                mesh.face(steel, (rim[start], edge[j], edge[j + 1])[::direction])
            for j in range(start, stop):
                mesh.face(steel, (rim[j], edge[valley], rim[(j + 1) % len(rim)])[::direction])


def _port(mesh, center, pitch, inner, outer, z, allowance):
    """Radiused sector mill path with a broader sweep at the rim."""
    corner = min((outer - inner) * 0.32, outer * 0.115)

    def arc(r, half, side):
        radius = r + side * corner
        span = pitch * half - corner / radius
        fillet = corner + allowance
        end = [
            (span + fillet / radius * sin(i * pi / 10), radius - side * fillet * cos(i * pi / 10))
            for i in range(6)
        ]
        path = [(-a, d) for a, d in reversed(end)]
        path.extend((span * i / 6, r - side * allowance) for i in range(-5, 6))
        path.extend(end)
        return mesh.row(_point(d, center + a, z) for a, d in path)

    return arc(inner, 0.305, 1), arc(outer, 0.355, -1)


def _web_face(mesh, steel, hub, rim, inside, outside, start, direction):
    """Join two port lips to the turned shoulders and half a spoke on either side."""
    sector = slice(start + 3, start + 26)
    rows = [hub[sector], inside, outside, rim[sector]]
    for pair in (rows[:2], rows[2:]):
        mesh.strip(steel, *pair[::direction], closed=False)
    for end, sign in ((0, -1), (-1, 1)):
        row = [band[end] for band in rows]
        # Fan from the foot so the diagonal stays outside the rounded port.
        for j in (1, 2):
            mesh.face(steel, (row[0], row[j], row[j + 1])[:: sign * direction])
        seam = start if sign < 0 else start + 28
        for k in (3, 2, 1):
            a = (seam - sign * k) % len(hub)
            b = (a + sign) % len(hub)
            mesh.face(steel, (hub[a], rim[a], rim[b], hub[b])[:: sign * direction])


def _web(mesh, spokes, hub, rim, steel):
    # 22 intervals along each lip and 6 across the spoke. Share every seam
    # between adjoining sectors, including the last spoke at angle zero.
    pitch = tau / spokes
    top, bottom = 0.119, 0.031
    foot = mesh.ring(hub, top)
    back = mesh.ring(hub, bottom)
    lip = mesh.ring(rim, top)
    underside = mesh.ring(rim, bottom)
    for i in range(spokes):
        prior = None
        for z, allowance, finish in (
            (bottom, 0.006, None),
            (bottom + 0.006, 0, "land"),
            (top - 0.006, 0, "cut" if steel == "nickel" else "lock"),
            (top, 0.006, "land"),
        ):
            inside, outside = _port(
                mesh, (i + 0.5) * pitch, pitch, hub + 0.024, rim - 0.024, z, allowance
            )
            loop = outside + inside[::-1]
            if prior is not None:
                mesh.strip(finish, prior, loop)
            prior = loop
            if z == top:
                _web_face(mesh, steel, foot, lip, inside, outside, 28 * i, 1)
            elif z == bottom:
                _web_face(mesh, steel, back, underside, inside, outside, 28 * i, -1)
    return foot, back, lip, underside


def _wheel(spec):
    root = min(hypot(x, y) for x, y in spec["profile"])
    steel = "case" if spec["id"] == "idler" else "nickel"
    spokes = {"driver": 5, "idler": 6, "output": 7}[spec["id"]]
    mesh = _Mesh(28 * spokes)
    hub, rim = 0.138 + root * 0.09, root * 0.82
    foot, back, lip, underside = _web(mesh, spokes, hub, rim, steel)

    # Integral hub with a bearing-side register and a stepped thrust seat.
    end = mesh.turn(
        back,
        [
            (hub - 0.012, 0.019, steel),
            (hub - 0.012, 0.007, steel),
            (hub - 0.019, 0, "land"),
            (0.111, 0, steel),
            (0.111, -0.008, "journal"),
            (0.107, -0.012, "land"),
            (0.070, -0.012, "journal"),
            (0.0654, -0.0074, "land"),
            (0.0654, 0.185, "cut"),
            (0.0704, 0.190, "land"),
            (0.117, 0.190, steel),
            (0.124, 0.183, "land"),
            (0.124, 0.163, "journal"),
            (0.131, 0.156, steel),
            (hub - 0.021, 0.156, steel),
            (hub - 0.014, 0.149, "land"),
            (hub - 0.014, 0.133, steel),
        ],
    )
    mesh.strip(steel, end, foot)

    # A shallow tool relief separates the ground register from the tooth face.
    upper = mesh.turn(
        lip,
        [
            (rim + 0.010, 0.129, steel),
            (rim + 0.010, 0.143, steel),
            (rim + 0.017, 0.150, "land"),
            (rim + 0.026, 0.150, steel),
            (rim + 0.029, 0.147, "journal"),
            (rim + 0.035, 0.147, "cut"),
            (rim + 0.038, 0.150, "land"),
            (root - 0.022, 0.150, steel),
        ],
    )
    lower = mesh.ring(root - 0.022, 0)
    end = mesh.turn(
        lower,
        [
            (rim + 0.017, 0, steel),
            (rim + 0.010, 0.007, "land"),
            (rim + 0.010, 0.021, steel),
        ],
    )
    mesh.strip(steel, end, underside)
    _teeth(mesh, spec, upper, lower, steel)
    return mesh


def _shaft(keyed):
    """Ground shaft, center drill and a flat-bottomed keyseat cut into the OD."""
    mesh = _Mesh(96)
    height = 0.36 if keyed else 0.258
    mouth = mesh.ring(0.010, height - 0.026)
    mesh.face("lock", mouth)
    shoulder = mesh.turn(
        mouth,
        [
            (0.010, height - 0.010, "cut"),
            (0.020, height, "land"),
            (0.060, height, "nickel"),
            (0.065, height - 0.005, "land"),
        ],
    )
    if keyed:
        high = mesh.ring(0.065, 0.342)
        low = mesh.ring(0.065, 0.237)
        mesh.strip("journal", shoulder, high)
        mesh.strip("journal", high[4:-3], low[4:-3], closed=False)
        ends = []
        for row in (high, low):
            arc = row[-4:] + row[:5]
            floor = mesh.row((0.049, *mesh.vertices[j][1:]) for j in arc)
            ends.append(floor)
            pair = (arc, floor) if row is high else (floor, arc)
            mesh.strip("cut", *pair, closed=False)
        mesh.strip("cut", [high[-4], *ends[0], high[4]], [low[-4], *ends[1], low[4]], closed=False)
        shoulder = low
    base = mesh.turn(shoulder, [(0.065, -0.155, "journal"), (0.060, -0.16, "land")])
    mesh.face("journal", base[::-1])
    return mesh


def _key():
    mesh = _Mesh(4)
    ends = []
    for z in (0.2372, 0.3418):
        ends.append(
            mesh.row(
                (x, y, z)
                for x, y in ((0.0491, -0.0166), (0.078, -0.0166), (0.078, 0.0166), (0.0491, 0.0166))
            )
        )
    mesh.face("key", ends[0][::-1])
    mesh.face("key", ends[1])
    mesh.strip("key", ends[1], ends[0])
    return mesh


def _retainer():
    """Bronze thrust washer and six-flat locknut with a circular bore."""
    mesh = _Mesh(96)
    bore = mesh.ring(0.066, 0.1902)
    base = mesh.turn(
        bore,
        [
            (0.066, 0.202, "bronze"),
            (0.112, 0.202, "bronze"),
            (0.112, 0.1902, "bronze"),
        ],
    )
    mesh.strip("bronze", base, bore)
    lower = mesh.ring(0.0655, 0.2022)
    upper = mesh.ring(0.0655, 0.232)
    mesh.strip("lock", lower, upper)
    flats = []
    for z in (0.2022, 0.232):
        flats.append(
            mesh.row(
                _point(0.086 / cos(pi * (i % 16 - 8) / 48), tau * i / 96, z) for i in range(96)
            )
        )
    mesh.strip("lock", upper, flats[1])
    mesh.strip("lock", flats[1], flats[0])
    mesh.strip("lock", flats[0], lower)
    return mesh


def _animate(obj, spec, frame):
    for f in range(1, 97):
        obj.rotation_euler.z = spec["phase"] + spec["omega"] * (f - 1) / 95
        obj.keyframe_insert("rotation_euler", index=2, frame=f)
    for curve in obj.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    obj.rotation_euler.z = spec["phase"] + spec["omega"] * (frame - 1) / 95


def create_wheels(plan):
    """Add one rigid assembly per plan wheel to the active Blender 4.5 collection.

    Return {wheel id: animated wheel object}. Children share the wheel's local
    axis and inherit its motion. Leave the scene, timeline and camera in place.
    """
    import bpy

    finishes = _finishes()
    wheels = {}
    for spec in plan["wheels"]:
        name = spec["id"]
        wheel = _wheel(spec).object(name, finishes)
        wheel.location = (*spec["center"], 0.0)
        wheel["leo_wheel"] = name
        wheel["teeth"] = spec["teeth"]
        keyed = name != "idler"
        _shaft(keyed).object(f"{name} | Shaft", finishes, wheel, 0.001)
        _retainer().object(f"{name} | Retainer", finishes, wheel, 0.0018)
        if keyed:
            _key().object(f"{name} | Parallel key", finishes, wheel, 0.0015)
        _animate(wheel, spec, bpy.context.scene.frame_current_final)
        wheels[name] = wheel
    return wheels
