import math

import bpy
from mathutils import Vector, noise


def spline(points, steps=14):
    out = []
    for i in range(len(points) - 1):
        p0, p1, p2, p3 = (Vector(points[min(len(points) - 1, max(0, i + k))]) for k in (-1, 0, 1, 2))
        for k in range(steps):
            t = k / steps
            out.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t**3))
    return [*out, Vector(points[-1])]


def build(kit):
    scene = bpy.context.scene
    scene.view_settings.look, scene.view_settings.exposure = "AgX - Punchy", 0.85

    def flat(name, color, **more):
        """Woodblock ink: mostly its own color, with a trace of light."""
        return kit.material(name, color, rough=1, glow=0.9, **more)

    navy = flat("Prussian blue", "navy")
    blue = flat("Mid blue", "#4b7ba6")
    pale = flat("Pale blue", "#a9c6cf")
    foam_m = kit.material("Foam paper", "#fbf4e2", rough=1, glow=2.0)
    sand = kit.material("Sand", "tan", rough=1, glow=0.42, pattern="speckle", second="#b8935c", scale=1.1, bump=0)
    fuji_m = flat("Fuji blue", "#5f7f95")
    pink = flat("Blossom pink", "pink")
    rose = flat("Blossom heart", "#c2475f")
    bark = flat("Cherry bark", "#4a3428")
    wood = flat("Boat wood", "#c79a5b")
    line = bpy.data.materials.new("Ink line")
    line.use_nodes = True
    nodes, link = line.node_tree.nodes, line.node_tree.links.new
    nodes.clear()
    out, mix, clear, solid, geo = (nodes.new(n) for n in ("ShaderNodeOutputMaterial", "ShaderNodeMixShader", "ShaderNodeBsdfTransparent", "ShaderNodeEmission", "ShaderNodeNewGeometry"))
    solid.inputs["Color"].default_value = (*kit.rgb("#14213a"), 1)
    link(geo.outputs["Backfacing"], mix.inputs["Fac"])
    link(solid.outputs[0], mix.inputs[1])
    link(clear.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs["Surface"])

    def inked(obj, width):
        """Key-block outline: a slightly larger shell seen only from inside."""
        obj.data.materials.append(line)
        shell = obj.modifiers.new("Ink line", "SOLIDIFY")
        shell.thickness, shell.offset = -width, -1
        shell.use_flip_normals, shell.use_rim = True, False
        shell.material_offset = len(obj.data.materials) - 1
        return obj

    # Graded sky, the bokashi of a print.
    sky = bpy.data.materials.new("Graded sky")
    sky.use_nodes = True
    n, link = sky.node_tree.nodes, sky.node_tree.links.new
    coords, split, ramp = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
    link(coords.outputs["Generated"], split.inputs[0])
    link(split.outputs["Z"], ramp.inputs["Fac"])
    rows = ((0.0, "#f0b777"), (0.09, "#f5d39a"), (0.18, "#f7e5bb"), (0.27, "#b9d2cf"), (0.36, "#3f7298"))
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = rows[0][0], rows[-1][0]
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*kit.rgb(rows[0][1]), 1), (*kit.rgb(rows[-1][1]), 1)
    for at, color in rows[1:-1]:
        ramp.color_ramp.elements.new(at).color = (*kit.rgb(color), 1)
    ink = n["Principled BSDF"].inputs
    ink["Base Color"].default_value = (0, 0, 0, 1)
    ink["Emission Strength"].default_value = 1.7
    link(ramp.outputs["Color"], ink["Emission Color"])
    kit.box("Sky panel", (150, 0.2, 60), sky, at=(0, 49.3, 28))

    # Beach falls gently into the sea.
    shore = lambda x: 0.55 * math.sin(x * 0.45 + 0.6) + 0.25 * math.sin(x * 1.1)
    slope = 0.075
    kit.terrain("Beach", (44, 22), lambda x, y: -slope * (y - 8 - shore(x)), sand, at=(0, -8, 0), steps=110)

    # The sea: swell carried by two shape keys a quarter wave apart.
    nx, ny, w, d = 300, 200, 72.0, 50.0
    height = lambda y: 0.05 + 0.32 * min(1, max(0, (y - 1) / 9)) + 0.68 * min(1, max(0, (y - 20) / 16))
    number = lambda y: 2.1 / (1 + 0.035 * y)
    rest, swell_a, swell_b = [], [], []
    for j in range(ny + 1):
        y = -0.6 + d * (j / ny) ** 1.5
        for i in range(nx + 1):
            x = (i / nx - 0.5) * w
            ph = number(y) * y + 0.9 * noise.noise(Vector((x / 7, y / 9, 0))) * 2
            rest.append((x, y, -0.03))
            swell_a.append(height(y) * math.sin(ph))
            swell_b.append(height(y) * math.cos(ph))
    m = nx + 1
    faces = [(j * m + i, j * m + i + 1, (j + 1) * m + i + 1, (j + 1) * m + i) for j in range(ny) for i in range(nx)]
    sea = kit.mesh("Sea", rest, faces, navy, smooth=True)
    for extra in (blue, pale):
        sea.data.materials.append(extra)
    for f in sea.data.polygons:
        x, y = f.center.x, f.center.y
        bend = y + 1.3 * noise.noise(Vector((x / 9, y / 9, 3))) + 0.22 * math.sin(x * 0.55)
        band = (bend / (0.95 + 0.03 * y)) % 1
        f.material_index = 2 if band < 0.12 or y < 0.7 else 1 if band < 0.42 else 0
    sea.shape_key_add(name="Rest")
    for name, table, phase in (("Swell A", swell_a, 0), ("Swell B", swell_b, math.pi / 2)):
        shape = sea.shape_key_add(name=name)
        shape.slider_min = -1
        for i, dz in enumerate(table):
            shape.data[i].co.z += dz
        for f in range(0, kit.frames + 1, 3):
            shape.value = math.cos(1.9 * f / kit.fps - phase)
            shape.keyframe_insert("value", frame=1 + f)

    # Water running up the sand: a sheet, and a scalloped foam edge.
    lap = kit.group("Shoreline")
    edge, sheet = [], []
    for i in range(301):
        x = -20 + 40 * i / 300
        lobes = 0.30 * abs(math.sin(x * 0.75 + 0.8 * math.sin(x * 0.31))) + 0.10 * abs(math.sin(x * 2.9))
        y = shore(x) - 0.65 - lobes
        z = -slope * (y - shore(x))
        edge.append((x, y, z))
        sheet += [(x, y + 0.03, z + 0.012), (x, y + 0.5, z - slope * 0.5 + 0.03), (x, y + 1.7, z - slope * 1.7 + 0.075)]
    kit.mesh("Water sheet", sheet, [(3 * i + j, 3 * i + 3 + j, 3 * i + 4 + j, 3 * i + 1 + j) for i in range(300) for j in range(2)], pale, parent=lap, smooth=True)
    foam = kit.group("Foam edge", parent=lap)
    kit.tube("Foam lip", edge, 0.055, foam_m, parent=foam)
    for k, (back, r) in enumerate(((0.42, 0.024), (0.8, 0.018))):
        kit.tube(f"Foam line {k + 1}", [(x, y + back + 0.08 * math.sin(3 * x), z - slope * back + 0.04 + 0.03 * k) for x, y, z in edge[::3]], r, foam_m, parent=foam)
    for i in range(170):
        x, y, z = edge[kit.random.randrange(10, 290)]
        back = kit.random.uniform(0.0, 0.3)
        kit.sphere(f"Foam bead {i + 1}", kit.random.uniform(0.025, 0.07), foam_m, at=(x, y + back, z - slope * back + 0.03), sides=12, parent=foam)
    for t, s in ((0, 0.55), (1.7, -0.75), (2.1, -0.75), (4, 0.4)):
        kit.key(lap, t, at=(0, s, -slope * s + 0.012))

    # The great wave, cut as stacked paper shapes.
    wave = kit.group("Great wave", at=(-3.6, 7.0, -0.5))
    spine = spline([(-7.5, 0), (-5.2, 1.0), (-3.2, 2.5), (-1.5, 4.1), (0.3, 5.05), (1.9, 4.95), (2.9, 4.2), (3.25, 3.35)])
    hollow = spline([(3.25, 3.35), (2.55, 3.75), (1.6, 3.75), (0.75, 3.1), (0.45, 2.1), (0.85, 1.05), (2.0, 0.35), (4.2, 0)])
    inked(kit.extrude("Wave body", [tuple(p) for p in (*spine, *hollow[1:])], 0.5, navy, parent=wave), 0.05)

    def along(curve, u):
        s = u * (len(curve) - 1)
        k = min(len(curve) - 2, int(s))
        return curve[k].lerp(curve[k + 1], s - k)

    inner = list(reversed(hollow))
    for k in range(6):
        mix_ = 0.14 + 0.135 * k
        lane = []
        for i in range(29):
            u = 0.07 + 0.86 * i / 28
            p = along(spine, u).lerp(along(inner, u), mix_)
            lane.append((p.x, -0.27, p.y))
        kit.tube(f"Wave stripe {k + 1}", lane, [0.02 + 0.075 * math.sin(math.pi * i / 28) for i in range(29)], pale if k % 2 else blue, parent=wave)
    # Foam runs along the crest and breaks into claws at the lip.
    count = 0
    for i in range(26):
        u = 0.36 + 0.64 * i / 25
        p = along(spine, u)
        r = 0.2 + 0.26 * u * (0.7 + 0.3 * math.sin(i * 2.4))
        count += 1
        inked(kit.cylinder(f"Foam curl {count}", r, 0.3 + 0.02 * (i % 4), foam_m, at=(p.x, -0.2, p.y - 0.04), turn=(90, 0, 0), sides=28, parent=wave), 0.028)
    for i in range(17):
        u = 0.62 + 0.38 * i / 16
        p, q = along(spine, u), along(spine, min(1, u + 0.02))
        way = (q - p).normalized() if (q - p).length > 1e-6 else Vector((0.3, -0.95))
        out = Vector((-way.y, way.x))
        size = 0.85 + 0.5 * u
        for h, side in enumerate((0.12, 0.42)):
            a = p + out * 0.1
            b = a + out * size * 0.35 + way * size * (0.35 + side)
            c = b + way * size * 0.32 - out * size * 0.3
            e = c - out * size * 0.26 - way * size * 0.05
            pts = [(v.x, -0.36 - 0.02 * h, v.y) for v in (a, b, c, e)]
            kit.tube(f"Claw line {i}{h}", pts, [0.15, 0.13, 0.09, 0.035], line_ink(kit), parent=wave)
            kit.tube(f"Claw {i}{h}", [(x, y - 0.05, z) for x, y, z in pts], [0.12, 0.1, 0.063, 0.014], foam_m, parent=wave)
    for t, x, z, a in ((0, -3.9, -0.75, -2.5), (2.2, -3.2, -0.45, 1.5), (4, -2.7, -0.6, 3)):
        kit.key(wave, t, at=(x, 7.0, z), turn=(0, a, 0))
    for i, (x, y, s, h) in enumerate(((6.2, 9.5, 5.0, 1.15), (1.6, 13, 6.5, 1.5), (13, 15, 8, 1.7))):
        crest = spline([(-s, -1.2), (-s * 0.5, h * 0.35), (0, h), (s * 0.3, h * 0.62), (s, -1.2)])
        roll = kit.group(f"Roller {i + 1}", at=(x, y, -0.2))
        inked(kit.extrude(f"Roller body {i + 1}", [tuple(p) for p in crest], 0.3, blue if i % 2 else navy, parent=roll), 0.04)
        kit.tube(f"Roller foam {i + 1}", [(p.x, -0.17, p.y) for p in crest[8:44]], [0.03 + 0.11 * math.sin(math.pi * k / 35) for k in range(36)], foam_m, parent=roll)
        for t in (0, 2, 4):
            kit.key(roll, t, at=(x + 0.25 * t, y, -0.2 + 0.22 * math.sin(1.9 * t + i)))

    # Mount Fuji with a cut-paper snowcap.
    fuji = kit.group("Mount Fuji", at=(8.5, 44, -1.2))
    side = lambda u: 11.5 * (1 - u) ** 1.75
    outline = [(-0.8 - side(i / 20) * 1.15, 9.6 * i / 20) for i in range(21)] + [(-0.5, 9.35), (0.4, 9.7)]
    outline += [(0.8 + side(i / 20) * 1.15, 9.6 * i / 20) for i in range(20, -1, -1)]
    inked(kit.extrude("Fuji body", outline, 0.6, fuji_m, parent=fuji), 0.09)
    verts, faces = [], []
    levels = [0.62 + 0.38 * i / 8 for i in range(9)]
    for u in levels:
        half = 0.8 + side(u) * 1.15
        verts += [(-half + 2 * half * k / 12, -0.75, 9.6 * u + (0.12 * math.sin(k * 2.2) if u == levels[-1] else 0)) for k in range(13)]
    faces = [(13 * i + k, 13 * i + k + 1, 13 * i + 14 + k, 13 * i + 13 + k) for i in range(8) for k in range(12)]
    for k in range(12):
        verts.append(((verts[k][0] + verts[k + 1][0]) / 2, -0.75, 5.95 - (1.5 if k % 2 else 0.7)))
        faces.append((k, len(verts) - 1, k + 1))
    snow = kit.mesh("Fuji snow", verts, faces, foam_m, parent=fuji)
    sheet = snow.modifiers.new("Paper", "SOLIDIFY")
    sheet.thickness, sheet.offset = 1.0, 0

    # A cherry tree leans in from the right.
    tree = kit.group("Cherry tree", at=(5.6, -1.6, 0.35))
    limbs = [
        ([(0, 0, -0.4), (-0.12, 0, 0.9), (0.15, 0, 1.9), (-0.25, 0, 2.9), (-0.9, -0.1, 3.7)], [0.27, 0.22, 0.18, 0.14, 0.1]),
        ([(-0.9, -0.1, 3.7), (-1.7, -0.15, 4.0), (-2.6, -0.2, 3.9), (-3.5, -0.2, 4.15)], [0.1, 0.075, 0.05, 0.02]),
        ([(-0.25, 0, 2.9), (-1.0, -0.2, 3.05), (-1.8, -0.3, 2.85), (-2.5, -0.3, 3.05)], [0.11, 0.075, 0.045, 0.018]),
        ([(0.15, 0, 1.9), (0.8, 0, 2.9), (0.9, 0, 4.0), (0.4, 0, 4.8)], [0.14, 0.1, 0.07, 0.03]),
        ([(-0.9, -0.1, 3.7), (-1.1, -0.1, 4.3), (-1.7, -0.1, 4.8)], [0.09, 0.055, 0.02]),
    ]
    for i, (pts, radii) in enumerate(limbs):
        kit.tube(f"Limb {i + 1}", pts, radii, bark, parent=tree)
    rnd = kit.random
    for i, (pts, _) in enumerate(limbs[1:], 1):
        path = spline([Vector(p) for p in pts], 10)
        verts, faces, marks = [], [], []
        for _k in range(64):
            p = along(path, rnd.uniform(0.12, 1))
            r = rnd.uniform(0.08, 0.14)
            c = p + Vector((rnd.gauss(0, 0.13), -0.05 - rnd.uniform(0, 0.12), rnd.gauss(0, 0.13)))
            twist, tip = rnd.uniform(0, 6.28), rnd.uniform(-0.35, 0.35)
            for petal in range(5):
                a, base = twist + petal * 2 * math.pi / 5, len(verts)
                for u, v in ((0, 0), (0.45, -0.36), (0.88, -0.32), (0.8, 0), (0.88, 0.32), (0.45, 0.36)):
                    x, z = r * (u * math.cos(a) - v * math.sin(a)), r * (u * math.sin(a) + v * math.cos(a))
                    verts.append((c.x + x, c.y + x * tip - 0.25 * r * u, c.z + z))
                faces.append(tuple(base + q for q in range(6)))
                marks.append(0)
            base = len(verts)
            for q in range(6):
                a = q * math.pi / 3
                verts.append((c.x + 0.24 * r * math.cos(a), c.y - 0.3 * r, c.z + 0.24 * r * math.sin(a)))
            faces.append(tuple(base + q for q in range(6)))
            marks.append(1)
            # A short stalk joins each flower to its branch.
            base = len(verts)
            verts += [(p.x - 0.006, p.y, p.z), (p.x + 0.006, p.y, p.z), (c.x + 0.006, c.y, c.z), (c.x - 0.006, c.y, c.z)]
            faces.append((base, base + 1, base + 2, base + 3))
            marks.append(1)
        spray = kit.mesh(f"Blossom {i}", verts, faces, pink, parent=tree)
        spray.data.materials.append(rose)
        for f, mark in zip(spray.data.polygons, marks):
            f.material_index = mark
    for t, a in ((0, -0.6), (1.6, 0.8), (3, -0.3), (4, 0.6)):
        kit.key(tree, t, turn=(0, a, 0))

    # One long fishing boat rides behind the wave.
    boat = kit.group("Fishing boat", at=(3.4, 7.6, 0.25))
    hull = [tuple(p) for p in spline([(-2.1, 0.75), (-1.3, 0.12), (0, -0.12), (1.3, 0.12), (2.3, 0.95)])]
    inked(kit.extrude("Hull", hull + [(1.5, 0.42), (0, 0.22), (-1.4, 0.4)], 0.5, wood, parent=boat), 0.03)
    for i in range(5):
        x = -1.0 + 0.5 * i
        kit.organic(f"Rower {i + 1}", [([(x, 0, 0.15), (x + 0.1, 0, 0.5)], [0.15, 0.12])], navy, parent=boat, detail=0.03)
        kit.sphere(f"Rower head {i + 1}", 0.1, foam_m, at=(x + 0.16, 0, 0.68), parent=boat, sides=20)
    for t in (0, 1, 2, 3, 4):
        kit.key(boat, t, at=(3.4 + 0.1 * t, 7.6, 0.3 + 0.16 * math.sin(1.9 * t)), turn=(0, 5 * math.cos(1.9 * t), 0))

    kit.world("#fff6e4", 0.2)
    kit.light("Soft sun", (-5, -8, 9), (0, 5, 0), 4, 0.6, "#fff2d8", kind="SUN")
    kit.camera([(0, (-0.4, -12.6, 3.5), (-0.1, 8, 2.2)), (4, (0.4, -12.0, 3.35), (0.15, 8, 2.25))], lens=34)


def line_ink(kit):
    """The dark key-block ink, made once and shared."""
    found = bpy.data.materials.get("Key ink")
    return found or kit.material("Key ink", "#14213a", rough=1, glow=0.7)
