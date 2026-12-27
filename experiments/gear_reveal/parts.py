"""Wheels, inspection arm and stop as editable Blender 4.5 meshes."""

import itertools
from math import cos, hypot, pi, radians, sin, tau

from experiments import forge_wheels
from experiments.gear_reveal.outlines import inside, offset, ports

TOP, BOTTOM = 0.119, 0.031


def _triangles(outer, holes):
    """Fill between outlines. Returns points in order plus triangles, all facing +Z."""
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt

    loops = [outer, *holes]
    points, edges = [], []
    for loop in loops:
        first = len(points)
        points.extend(loop)
        edges.extend((first + i, first + (i + 1) % len(loop)) for i in range(len(loop)))
    got, _, faces, origin, _, _ = delaunay_2d_cdt([Vector(p) for p in points], edges, [], 0, 1e-7)
    if len(got) != len(points) or any(len(o) != 1 for o in origin):
        raise ValueError("Outlines touch")
    back = [o[0] for o in origin]
    kept = []
    for a, b, c in faces:
        a, b, c = back[a], back[b], back[c]
        (ax, ay), (bx, by), (cx, cy) = points[a], points[b], points[c]
        middle = (ax + bx + cx) / 3, (ay + by + cy) / 3
        if inside(middle, outer) and not any(inside(middle, h) for h in holes):
            ccw = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) > 0
            kept.append((a, b, c) if ccw else (a, c, b))
    return kept


def _edge(z, ease, up, steps=4):
    """(depth from the face, how far the edge has opened) around a quarter round."""
    sign = -1 if up else 1
    return [
        (z + sign * ease * (1 - cos(pi / 2 * i / steps)), ease * (1 - sin(pi / 2 * i / steps)))
        for i in range(steps + 1)
    ]


def cut(mesh, outer_row, inner_row, holes, z, ease, faces, wall):
    """Pierce a turned disc. The rows are the disc's own rings at each face."""
    top, bottom = z
    n = mesh.segments
    rows = []
    for side, height, up in ((0, top, True), (1, bottom, False)):
        lips = []
        for hole in holes:
            stack = []
            for level, open_by in _edge(height, ease, up):
                stack.append(mesh.row((x, y, level) for x, y in offset(hole, open_by)))
            lips.append(stack)
        flat = [mesh.vertices[i][:2] for i in outer_row[side]]
        bore = [mesh.vertices[i][:2] for i in inner_row[side]]
        index = list(outer_row[side]) + list(inner_row[side])
        cuts = [bore]
        for stack in lips:
            index.extend(stack[0])
            cuts.append([mesh.vertices[i][:2] for i in stack[0]])
        for tri in _triangles(flat, cuts):
            f = tuple(index[i] for i in tri)
            mesh.face(faces, f if up else f[::-1])
        rows.append(lips)
    assert len(outer_row[0]) == n
    for upper, lower in zip(*rows, strict=True):
        stack = upper + lower[::-1]
        for a, b in itertools.pairwise(stack):
            # Walls of an opening face its middle.
            mesh.strip(wall, b, a)


def openings(spec, design):
    """The planned outlines of a web's openings, between hub and rim."""
    root = min(hypot(x, y) for x, y in spec["profile"])
    hub, rim = 0.138 + root * 0.09, root * 0.82
    return ports(design, hub + 0.030, rim - 0.030)


def wheel_mesh(spec, design):
    """Forge's hub, rim and involute teeth around a new web."""
    root = min(hypot(x, y) for x, y in spec["profile"])
    face, flank = "face", "flank"
    mesh = forge_wheels._Mesh(280)
    hub, rim = 0.138 + root * 0.09, root * 0.82
    foot, back = mesh.ring(hub, TOP), mesh.ring(hub, BOTTOM)
    lip, under = mesh.ring(rim, TOP), mesh.ring(rim, BOTTOM)
    holes = openings(spec, design)
    cut(mesh, (lip, under), (foot, back), holes, (TOP, BOTTOM), 0.008, "web", "wall")
    end = mesh.turn(
        back,
        [
            (hub - 0.012, 0.019, face),
            (hub - 0.012, 0.007, face),
            (hub - 0.019, 0, "land"),
            (0.111, 0, face),
            (0.111, -0.008, "bore"),
            (0.107, -0.012, "land"),
            (0.070, -0.012, "bore"),
            (0.0654, -0.0074, "land"),
            (0.0654, 0.185, "bore"),
            (0.0704, 0.190, "land"),
            (0.117, 0.190, "bush"),
            (0.124, 0.183, "bush"),
            (0.124, 0.163, "bush"),
            (0.131, 0.156, face),
            (hub - 0.021, 0.156, face),
            (hub - 0.014, 0.149, "land"),
            (hub - 0.014, 0.133, face),
            (hub - 0.010, 0.124, "land"),
            (hub - 0.004, 0.120, "land"),
        ],
    )
    mesh.strip(face, end, foot)
    upper = mesh.turn(
        lip,
        [
            (rim + 0.004, 0.120, "land"),
            (rim + 0.009, 0.125, "land"),
            (rim + 0.011, 0.143, face),
            (rim + 0.013, 0.148, "land"),
            (rim + 0.018, 0.150, "land"),
            (rim + 0.026, 0.150, face),
            (rim + 0.029, 0.146, "groove"),
            (rim + 0.034, 0.146, "groove"),
            (rim + 0.037, 0.150, "land"),
            (root - 0.022, 0.150, face),
        ],
    )
    lower = mesh.ring(root - 0.022, 0)
    end = mesh.turn(
        lower,
        [(rim + 0.017, 0, face), (rim + 0.010, 0.007, "land"), (rim + 0.010, 0.021, face)],
    )
    mesh.strip(face, end, under)
    _rim(mesh, spec, upper, lower, face, flank)
    return mesh


def _rim(mesh, spec, upper, lower, face, flank):
    """Teeth with a rounded edge break. The involute between the breaks is exact."""
    outline = spec["profile"]
    ease = 0.0052
    stack = []
    for level, back in _edge(0.15, ease, True) + _edge(0.0, ease, False)[::-1]:
        loop = forge_wheels._inset(outline, back) if back > 1e-9 else outline
        stack.append(mesh.row((x, y, level) for x, y in loop))
    for i, (a, b) in enumerate(itertools.pairwise(stack)):
        mesh.strip(flank if i == 4 else "land", a, b)
    teeth, stride = spec["teeth"], len(outline) // spec["teeth"]
    for ring, edge, direction in ((upper, stack[0], 1), (lower, stack[-1], -1)):
        for i in range(teeth):
            start = round(i * len(ring) / teeth)
            stop = round((i + 1) * len(ring) / teeth)
            valley = i * stride + stride // 2
            for j in range(valley - stride, valley):
                mesh.face(face, (ring[start], edge[j], edge[j + 1])[::direction])
            for j in range(start, stop):
                k = (j + 1) % len(ring)
                mesh.face(face, (ring[j], edge[valley], ring[k])[::direction])


def finish_object(mesh, name, finishes, parent=None):
    obj = mesh.object(name, finishes, parent)
    obj.modifiers.new("Machined normals", "WEIGHTED_NORMAL").keep_sharp = True
    return obj


def lathe(name, finishes, profile, count=128, parent=None, solid=True):
    """Turn (radius, height, finish) from the axis on top, outwards and down."""
    mesh = forge_wheels._Mesh(count)
    r, z, _ = profile[0]
    first = row = mesh.ring(r, z)
    if solid:
        mesh.face(profile[1][2], list(first))
    row = mesh.turn(first, profile[1:])
    if solid:
        mesh.face(profile[-1][2], list(row)[::-1])
    return finish_object(mesh, name, finishes, parent)


def plate(name, finishes, outer, holes, z, ease, face, wall, parent=None):
    """A milled plate with rounded edges and openings."""
    top, bottom = z
    mesh = forge_wheels._Mesh(len(outer))
    sides = {}
    for up, height in ((True, top), (False, bottom)):
        rim = [
            mesh.row((x, y, level) for x, y in offset(outer, -back))
            for level, back in _edge(height, ease, up)
        ]
        lips = [
            [
                mesh.row((x, y, level) for x, y in offset(h, back))
                for level, back in _edge(height, ease, up)
            ]
            for h in holes
        ]
        index = list(rim[0])
        for stack in lips:
            index.extend(stack[0])
        flat = [mesh.vertices[i][:2] for i in rim[0]]
        cuts = [[mesh.vertices[i][:2] for i in stack[0]] for stack in lips]
        for tri in _triangles(flat, cuts):
            f = tuple(index[i] for i in tri)
            mesh.face(face, f if up else f[::-1])
        sides[up] = rim, lips
    stack = sides[True][0] + sides[False][0][::-1]
    for a, b in itertools.pairwise(stack):
        mesh.strip(wall, a, b)
    for upper, lower in zip(sides[True][1], sides[False][1], strict=True):
        stack = upper + lower[::-1]
        for a, b in itertools.pairwise(stack):
            mesh.strip(wall, b, a)
    return finish_object(mesh, name, finishes, parent)


def etched(name, material, text, radius, size, z, start, parent):
    """Laser marking that follows the rim and turns with the wheel."""
    import bpy
    from mathutils import Matrix

    vertices, faces = [], []
    angle = start
    deps = bpy.context.evaluated_depsgraph_get()
    for letter in text:
        curve = bpy.data.curves.new("letter", "FONT")
        curve.body, curve.size, curve.align_x = letter, size, "CENTER"
        curve.offset = size * 0.022
        obj = bpy.data.objects.new("letter", curve)
        bpy.context.collection.objects.link(obj)
        deps.update()
        if letter != " ":
            mesh = obj.evaluated_get(deps).to_mesh()
            turn = Matrix.Rotation(angle - pi / 2, 4, "Z")
            first = len(vertices)
            vertices.extend(
                tuple(turn @ (v.co + _vector(0, radius - size * 0.35, z))) for v in mesh.vertices
            )
            faces.extend(tuple(first + i for i in p.vertices) for p in mesh.polygons)
        bpy.data.objects.remove(obj)
        bpy.data.curves.remove(curve)
        angle -= size * (0.36 if letter in " I1." else 0.72) / radius
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    return obj


def _vector(*xyz):
    from mathutils import Vector

    return Vector(xyz)


def ticks(name, material, inner, outer, count, major, z, parent, width=0.0022, span=tau):
    """Graduations around a turned face."""
    import bpy

    vertices, faces = [], []
    for i in range(count):
        a = span * i / count
        r0 = inner if i % major == 0 else inner + 0.45 * (outer - inner)
        c, s, w = cos(a), sin(a), width / 2
        first = len(vertices)
        vertices.extend(
            (r * c - k * w * s, r * s + k * w * c, z)
            for r, k in ((r0, -1), (outer, -1), (outer, 1), (r0, 1))
        )
        faces.append(tuple(range(first, first + 4)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    return obj


def _bar(length, root, end):
    """A tapered beam outline from behind the pivot to the far collet."""
    back, n = -0.24, 24
    out = [(length + end * cos(a), end * sin(a)) for a in (-pi / 2 + pi * i / n for i in range(n))]
    out += [(back + root * cos(a), root * sin(a)) for a in (pi / 2 + pi * i / n for i in range(n))]
    dense = []
    for (ax, ay), (bx, by) in zip(out, out[1:] + out[:1]):
        k = max(1, int(hypot(bx - ax, by - ay) / 0.04))
        dense.extend((ax + (bx - ax) * j / k, ay + (by - ay) * j / k) for j in range(k))
    return dense


def _slot(a, b, half_a, half_b, n=12):
    out = [
        (b + half_b * cos(t), half_b * sin(t)) for t in (-pi / 2 + pi * i / n for i in range(n + 1))
    ]
    out += [
        (a + half_a * cos(t), half_a * sin(t)) for t in (pi / 2 + pi * i / n for i in range(n + 1))
    ]
    return out


def arm(shot, finishes):
    """Column, beam, dial head, stem and ruby ball. The pivot object carries the swing."""
    import bpy

    a = shot["arm"]
    px, py = a["pivot"]
    height, reach, head, big = a["height"], a["reach"], a["head"], a["head_radius"]
    base = lathe(
        "Arm | Column",
        finishes,
        [
            (0.066, height - 0.052, None),
            (0.070, height - 0.056, "land"),
            (0.070, -0.16, "post"),
            (0.085, -0.175, "land"),
            (0.150, -0.180, "dark"),
            (0.160, -0.190, "land"),
            (0.160, -0.270, "dark"),
            (0.172, -0.282, "land"),
            (0.335, -0.300, "dark"),
            (0.350, -0.315, "land"),
            (0.350, -0.405, "dark"),
            (0.340, -0.419, "dark"),
        ],
    )
    base.location = (px, py, 0)
    pivot = bpy.data.objects.new("Arm | Swing", None)
    bpy.context.collection.objects.link(pivot)
    pivot.location = (px, py, height)
    plate(
        "Arm | Beam",
        finishes,
        _bar(head, 0.135, 0.082),
        [_slot(0.26, 0.74, 0.066, 0.062), _slot(0.92, head - big - 0.09, 0.058, 0.054)],
        (0.045, -0.045),
        0.010,
        "brushed",
        "milled",
        pivot,
    )
    plate(
        "Arm | Beam core",
        finishes,
        _bar(head - 0.05, 0.10, 0.05),
        [],
        (0.012, -0.012),
        0.002,
        "dark",
        "dark",
        pivot,
    )
    lathe(
        "Arm | Pivot cap",
        finishes,
        [
            (0.018, 0.098, None),
            (0.024, 0.104, "brass"),
            (0.072, 0.104, "brass"),
            (0.080, 0.096, "brass"),
            (0.080, 0.062, "brass"),
            (0.086, 0.056, "brass"),
            (0.112, 0.056, "face"),
            (0.118, 0.050, "land"),
            (0.118, 0.043, "face"),
        ],
        parent=pivot,
    )
    dial = lathe(
        "Arm | Dial head",
        finishes,
        [
            (0.010, 0.074, None),
            (big - 0.050, 0.074, "dial"),
            (big - 0.046, 0.078, "land"),
            (big - 0.040, 0.092, "face"),
            (big - 0.032, 0.098, "land"),
            (big - 0.016, 0.098, "face"),
            (big - 0.006, 0.090, "land"),
            (big - 0.004, 0.052, "knurl"),
            (big - 0.012, 0.046, "land"),
            (big - 0.012, 0.038, "groove"),
            (big, 0.030, "land"),
            (big, -0.052, "face"),
            (big - 0.012, -0.064, "land"),
            (0.10, -0.066, "face"),
            (0.08, -0.080, "dark"),
        ],
        count=192,
        parent=pivot,
    )
    dial.location.x = head
    ticks(
        "Arm | Dial marks",
        finishes["mark"],
        big - 0.085,
        big - 0.056,
        100,
        10,
        0.0745,
        dial,
        0.0034,
    )
    needle = plate(
        "Arm | Needle",
        finishes,
        [(0.19, -0.0014), (0.19, 0.0014), (0, 0.007), (-0.06, 0.009), (-0.06, -0.009), (0, -0.007)],
        [],
        (0.082, 0.079),
        0.0004,
        "mark",
        "mark",
        dial,
    )
    needle.rotation_euler.z = 1.1
    lathe(
        "Arm | Needle hub",
        finishes,
        [
            (0.006, 0.091, None),
            (0.014, 0.089, "brass"),
            (0.017, 0.085, "brass"),
            (0.017, 0.074, "brass"),
        ],
        count=48,
        parent=dial,
    )
    # A domed glass. Its highlight travels while the head passes, a flat one would stand still.
    edge, steps = big - 0.047, 24
    dome = [(edge * i / steps, 0.084 + 0.03 * (1 - (i / steps) ** 2)) for i in range(1, steps + 1)]
    lathe(
        "Arm | Glass",
        finishes,
        [(0.002, 0.114, None), *((r, z, "glass") for r, z in [*dome, (edge, 0.07)])],
        count=192,
        parent=dial,
    )
    drop = a["ball_height"] - height
    stem = lathe(
        "Arm | Stem",
        finishes,
        [
            (0.050, -0.050, None),
            (0.060, -0.052, "face"),
            (0.060, -0.075, "face"),
            (0.054, -0.083, "land"),
            (0.040, -0.120, "face"),
            (0.026, -0.124, "land"),
            (0.026, drop + 0.250, "post"),
            (0.022, drop + 0.244, "land"),
            (0.020, drop + 0.225, "brass"),
            (0.020, drop + 0.190, "brass"),
            (0.014, drop + 0.160, "land"),
            (0.0085, drop + 0.150, "post"),
            (0.0085, drop + 0.008, "post"),
        ],
        count=64,
        parent=pivot,
    )
    stem.location.x = reach
    rings = [
        (a["ball_radius"] * sin(t), drop + a["ball_radius"] * cos(t), "ruby")
        for t in (pi * i / 24 for i in range(1, 24))
    ]
    ball = lathe("Arm | Ruby ball", finishes, rings, count=48, parent=pivot)
    ball.location.x = reach
    return pivot


def stop(shot, finishes, deck=-0.065):
    """A hardened pin in a brass collar, bolted to the deck behind the mesh."""
    a = shot["arm"]
    r, top = a["stop_radius"], a["ball_height"] + 0.055
    obj = lathe(
        "Contact stop",
        finishes,
        [
            (0.008, top - 0.006, None),
            (0.012, top, "land"),
            (r - 0.007, top, "face"),
            (r, top - 0.007, "land"),
            (r, 0.075, "post"),
            (r + 0.016, 0.071, "brass"),
            (r + 0.022, 0.065, "brass"),
            (r + 0.022, 0.030, "brass"),
            (r + 0.018, 0.026, "brass"),
            (r + 0.018, 0.018, "groove"),
            (r + 0.022, 0.014, "brass"),
            (r + 0.022, deck + 0.022, "brass"),
            (r + 0.040, deck + 0.018, "face"),
            (r + 0.044, deck + 0.014, "land"),
            (r + 0.044, deck + 0.0005, "face"),
        ],
        count=96,
    )
    obj.location = (*a["stop"], 0)
    return obj


def bench(things, specs, sets, finishes, table=-0.42):
    """Spare parts on the table behind the gearbox. They stay out of focus and never move."""

    def put(obj, thing, x=0.0, y=0.0):
        a = radians(thing.get("turn", 0))
        obj.rotation_euler.z = a
        obj.location.x = thing["at"][0] + x * cos(a) - y * sin(a)
        obj.location.y = thing["at"][1] + x * sin(a) + y * cos(a)
        return obj

    for number, thing in enumerate(things, 1):
        name = f"Bench | {number} "
        if thing["kind"] == "wheel":
            spec = specs[thing["like"]]
            obj = finish_object(
                wheel_mesh(spec, thing["web"]), name + "wheel", sets[thing["metal"]]
            )
            low, high = (f(corner[2] for corner in obj.bound_box) for f in (min, max))
            put(obj, thing).location.z = table - low + thing.get("level", 0) * (high - low)
        elif thing["kind"] == "pins":
            half = 0.13 * (thing["count"] - 1) + 0.02
            outer, z = _slot(-half, half, 0.15, 0.15), (table + 0.2, table + 0.0005)
            put(plate(name + "block", finishes, outer, [], z, 0.012, "dark", "dark"), thing)
            for i in range(thing["count"]):
                r, top = 0.036 + 0.008 * i, table + 0.40 + 0.03 * i
                profile = [(0.006, top, None), (r - 0.012, top, "face"), (r, top - 0.012, "land")]
                profile.append((r, table + 0.19, "post"))
                pin = lathe(f"{name}pin {i + 1}", finishes, profile, count=64)
                put(pin, thing, x=0.26 * i - 0.13 * (thing["count"] - 1))
        else:
            for i, (long, deep, high) in enumerate(thing["sizes"]):
                bottom = table + 0.0005 + sum(s[2] + 0.0005 for s in thing["sizes"][:i])
                outer = [(-long, -deep), (long, -deep), (long, deep), (-long, deep)]
                outer = [(x / 2, y / 2) for x, y in outer]
                z = (bottom + high, bottom)
                put(
                    plate(
                        f"{name}gauge {i + 1}", finishes, outer, [], z, 0.007, "brushed", "brushed"
                    ),
                    thing | {"turn": thing.get("turn", 0) + 7 * i},
                )
