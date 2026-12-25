import math

import bpy
from mathutils import Vector, noise


def ear(kit, name, length, width, skin, inner, at, turn, parent):
    """A cupped leaf: open on local -Y, point up."""
    verts, faces, rows, cols = [], [], 14, 16
    for i in range(rows + 1):
        h = i / rows
        r = width / 2 * max(0.03, math.sin(math.pi * (0.22 + 0.78 * h)) ** 0.8)
        for j in range(cols + 1):
            a = math.radians(-20 + 220 * j / cols)
            verts.append((r * math.cos(a), 0.75 * r * math.sin(a) - 0.12 * length * h * h, length * h))
    w = cols + 1
    faces = [(i * w + j, i * w + j + 1, (i + 1) * w + j + 1, (i + 1) * w + j) for i in range(rows) for j in range(cols)]
    obj = kit.mesh(name, verts, faces, skin, at=at, turn=turn, parent=parent, smooth=True)
    obj.data.materials.append(inner)
    shell = obj.modifiers.new("Thickness", "SOLIDIFY")
    shell.thickness, shell.offset, shell.material_offset = width * 0.07, 0, 1
    return obj


def nearest(p, strokes):
    """(distance, stroke index, length along that stroke) of the closest bone."""
    best = (1e9, 0, 0)
    for k, (points, _) in enumerate(strokes):
        run = 0
        for a, b in zip(points, points[1:]):
            d = [b[i] - a[i] for i in range(3)]
            n = sum(c * c for c in d)
            u = min(1, max(0, sum((p[i] - a[i]) * d[i] for i in range(3)) / n))
            gap = math.dist(p, [a[i] + u * d[i] for i in range(3)])
            if gap < best[0]:
                best = (gap, k, run + u * math.sqrt(n))
            run += math.sqrt(n)
    return best


def paint(obj, materials, choose):
    """Freeze the remeshed body and give every face its own coat color."""
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
    obj.modifiers.clear()
    obj.data = mesh
    mesh.materials.clear()
    for m in materials:
        mesh.materials.append(m)
    for p in mesh.polygons:
        p.use_smooth = True
        p.material_index = choose(p.center)
    return obj


def crest(kit, name, line, height, thick, materials, stripe, parent):
    """A standing mane along a line of points."""
    verts, faces, n, marks = [], [], 60, []
    for i in range(n + 1):
        s = i / n * (len(line) - 1)
        k = min(len(line) - 2, int(s))
        a, b = Vector(line[k]), Vector(line[k + 1])
        p, along = a.lerp(b, s - k), (b - a).normalized()
        up = Vector((-along.z, 0, along.x))
        h = height * min(1, 6 * i / n + 0.2, 6 * (n - i) / n + 0.2)
        for y, z in ((-thick, -0.03), (-thick * 0.6, h), (thick * 0.6, h), (thick, -0.03)):
            verts.append(p + up * z + Vector((0, y, 0)))
    for i in range(n):
        for j in range(4):
            k = (j + 1) % 4
            faces.append((4 * i + j, 4 * i + 4 + j, 4 * i + 4 + k, 4 * i + k))
            marks.append(stripe(i / n))
    obj = kit.mesh(name, verts, faces, materials[0], parent=parent)
    for m in materials[1:]:
        obj.data.materials.append(m)
    for p, m in zip(obj.data.polygons, marks):
        p.material_index = m
    return obj


def savanna(kit, clear, acacias, seed_area=(16, 14), count=1500):
    """Dry ground, grass and flat-topped trees."""
    soil = kit.material("Dry soil", "#c0a05c", rough=1, pattern="noise", second="#a38548", scale=1.5, bump=0.5)
    kit.ground(soil, size=900)
    tones = [kit.material(f"Grass {i}", c, rough=0.9) for i, c in enumerate(("#c2a559", "#a99148", "#8d8a45"))]
    rnd = kit.random
    for t, tone in enumerate(tones):
        verts, faces = [], []
        for _ in range(11):
            a, r = rnd.uniform(0, 6.28), rnd.uniform(0, 0.07)
            x, y, lean, h = r * math.cos(a), r * math.sin(a), rnd.uniform(0.02, 0.13), rnd.uniform(0.12, 0.32)
            b, base = rnd.uniform(0, 6.28), len(verts)
            dx, dy = 0.006 * math.cos(b), 0.006 * math.sin(b)
            for u, w in ((-0.02, 1), (0.5, 0.8), (1, 0.1)):
                cx, cy = x + lean * u * abs(u) * math.cos(a), y + lean * u * abs(u) * math.sin(a)
                verts += [(cx - dx * w, cy - dy * w, h * u), (cx + dx * w, cy + dy * w, h * u)]
            faces += [(base, base + 1, base + 3, base + 2), (base + 2, base + 3, base + 5, base + 4)]
        tuft = kit.mesh(f"Tuft {t + 1}", verts, faces, tone, at=(-2.0 + t, 5.5, 0))
        spots = []
        while len(spots) < count:
            x, y = rnd.uniform(-seed_area[0], seed_area[0]), rnd.uniform(-4.5, seed_area[1])
            if not clear(x, y):
                spots.append(((x, y, 0), rnd.uniform(0.6, 1.5), rnd.uniform(0, 360)))
        field = kit.scatter(f"Grass field {t + 1}", tuft, spots, tone)
        field["leonardo_role"] = "ground"
    bark = kit.material("Bark", "#5b4632", rough=0.95, pattern="noise", scale=2)
    leaf = kit.material("Acacia leaf", "#5f7038", rough=0.95, pattern="noise", second="#3d4c22", scale=1.6, bump=1)
    for i, (x, y, s) in enumerate(acacias):
        tree = kit.group(f"Acacia {i + 1}", at=(x, y, 0))
        tree.scale = (s, s, s)
        for k, (dx, dy, z) in enumerate(((-1.5, 0.2, 4.1), (0.2, -0.5, 4.4), (1.6, 0.4, 4.2))):
            kit.tube(f"Limb {i}{k}", [(0, 0, -0.1), (0.05, 0, 1.4), (dx * 0.4, dy * 0.4, 2.8), (dx, dy, z)], [0.2, 0.16, 0.1, 0.05], bark, parent=tree)
            pads = [([(dx + rnd.uniform(-1.3, 1.3), dy + rnd.uniform(-1, 1), z + rnd.uniform(-0.1, 0.25)), (dx + rnd.uniform(-1.3, 1.3), dy + rnd.uniform(-1, 1), z + rnd.uniform(-0.1, 0.25))], [0.42, 0.32]) for _ in range(6)]
            pads.append(([(dx, dy, z), (dx * 0.6, dy, z + 0.1)], [0.5, 0.45]))
            kit.organic(f"Canopy {i}{k}", pads, leaf, parent=tree, detail=0.13, smooth=2)


def daylight(kit, sun_at, aim, power=3.6, elevation=16):
    world = kit.sky(elevation=elevation, rotation=200, strength=0.16)
    for node in world.node_tree.nodes:
        if node.type == "TEX_SKY":
            node.sun_disc = False
    kit.light("Sun", sun_at, aim, 1.2, power, "#ffdcae", kind="SUN")


def hooves(kit, kind, spots, radius, height, material, parent):
    for i, (x, y) in enumerate(spots):
        kit.lathe(f"{kind} hoof {i + 1}", [(0, 0), (radius * 1.15, 0), (radius * 0.9, height), (0, height)], material, at=(x, y, 0), parent=parent)


def build(kit):
    white = kit.material("Zebra white", "white", rough=0.7)
    black = kit.material("Zebra black", "black", rough=0.65)
    cream = kit.material("Giraffe cream", "#ecd9b0", rough=0.75)
    brown = kit.material("Giraffe brown", "#8a4f24", rough=0.75)
    dark = kit.material("Hoof and tuft", "#2a221d", rough=0.7)
    shine = kit.material("Dark eye", "#0d0908", rough=0.05, coat=1)
    pinkish = kit.material("Inner ear", "#b9a08f", rough=0.8)

    zebra = kit.group("Zebra", at=(-1.75, -2.6, 0), turn=(0, 0, -58))
    trunk = [
        ([(-0.66, 0, 1.02), (-0.25, 0, 0.98), (0.2, 0, 0.98), (0.5, 0, 1.03)], [0.28, 0.31, 0.3, 0.26]),
        ([(0.42, 0, 1.08), (0.78, 0, 1.42), (0.92, 0, 1.62)], [0.23, 0.155, 0.13]),
        ([(0.9, 0, 1.63), (1.08, 0, 1.53), (1.28, 0, 1.39), (1.35, 0, 1.345)], [0.13, 0.108, 0.075, 0.07]),
    ]
    legs = {}
    for side, s in (("left", 1), ("right", -1)):
        legs[f"hind {side}"] = ([(-0.64, s * 0.14, 0.95), (-0.55, s * 0.16, 0.64), (-0.72, s * 0.16, 0.42), (-0.69, s * 0.16, 0.13), (-0.66, s * 0.16, 0.05)], [0.2, 0.115, 0.06, 0.042, 0.05])
        legs[f"front {side}"] = ([(0.48, s * 0.13, 0.92), (0.5, s * 0.15, 0.52), (0.5, s * 0.15, 0.44), (0.5, s * 0.15, 0.13), (0.53, s * 0.15, 0.05)], [0.16, 0.066, 0.058, 0.04, 0.048])
    bones = [*trunk, *legs.values()]
    pitch = [0.115, 0.085, 0.052, *[0.075] * 4]

    def stripes(p, part=0):
        _, k, run = nearest(p, [bones[part]] if part else trunk)
        k += part
        if k == 2 and run > 0.42:
            return 1
        warp = 0.035 * noise.noise(p * 5) + 0.02 * noise.noise(p * 11)
        belly = k == 0 and p.z < 0.76
        return 0 if belly else int(math.sin(2 * math.pi * (run + warp) / pitch[k]) > 0.05)

    body = kit.organic("Zebra body", trunk, white, parent=zebra, detail=0.013)
    paint(body, [white, black], stripes)
    for part, (name, stroke) in enumerate(legs.items(), 3):
        leg = kit.organic(f"Zebra {name} leg", [stroke], white, parent=zebra, detail=0.012)
        paint(leg, [white, black], lambda p, n=part: stripes(p, n))
    hooves(kit, "Zebra", [(-0.65, 0.16), (-0.65, -0.16), (0.54, 0.15), (0.54, -0.15)], 0.052, 0.07, dark, zebra)
    crest(kit, "Zebra mane", [(0.3, 0, 1.28), (0.66, 0, 1.54), (0.83, 0, 1.73), (0.97, 0, 1.75)], 0.1, 0.022, [white, black], lambda u: int(math.sin(u * 60) > 0), zebra)
    for s in (-1, 1):
        ear(kit, f"Zebra ear {s}", 0.2, 0.1, white, pinkish, (0.89, s * 0.075, 1.72), (s * -14, 0, 90 + s * -25), zebra)
        kit.sphere(f"Zebra eye {s}", 0.026, shine, at=(1.05, s * 0.1, 1.585), parent=zebra)
        kit.sphere(f"Zebra nostril {s}", 0.014, shine, at=(1.4, s * 0.035, 1.355), parent=zebra)
    tail = kit.group("Zebra tail", at=(-0.9, 0, 1.12), parent=zebra)
    kit.tube("Zebra tail cord", [(0.05, 0, 0.02), (-0.09, 0, -0.1), (-0.12, 0, -0.4)], [0.035, 0.026, 0.018], white, parent=tail)
    kit.organic("Zebra tail tuft", [([(-0.12, 0, -0.38), (-0.12, 0, -0.55), (-0.11, 0, -0.74)], [0.022, 0.045, 0.02])], black, parent=tail)

    giraffe = kit.group("Giraffe", at=(1.25, 0.5, 0), turn=(0, 0, -122))
    trunk2 = [
        ([(-0.62, 0, 1.95), (0.0, 0, 2.08), (0.45, 0, 2.22)], [0.33, 0.4, 0.36]),
        ([(0.45, 0, 2.35), (0.74, 0, 2.95), (0.94, 0, 3.5), (1.02, 0, 3.8)], [0.3, 0.185, 0.14, 0.13]),
        ([(1.0, 0, 3.86), (1.22, 0, 3.77), (1.46, 0, 3.6), (1.53, 0, 3.56)], [0.135, 0.11, 0.07, 0.068]),
    ]
    legs2 = {}
    for side, s in (("left", 1), ("right", -1)):
        legs2[f"hind {side}"] = ([(-0.62, s * 0.17, 1.85), (-0.5, s * 0.19, 1.2), (-0.64, s * 0.19, 0.88), (-0.6, s * 0.19, 0.16), (-0.56, s * 0.19, 0.06)], [0.23, 0.11, 0.072, 0.05, 0.065])
        legs2[f"front {side}"] = ([(0.45, s * 0.17, 2.05), (0.47, s * 0.18, 1.12), (0.47, s * 0.18, 0.98), (0.47, s * 0.18, 0.16), (0.51, s * 0.18, 0.06)], [0.22, 0.09, 0.082, 0.05, 0.065])

    def patches(p):
        if p.z < 0.95 or (p.x > 1.25 and p.z > 3.4):
            return 0
        scale = 4.0 if p.z < 2.6 else 5.2
        near, _ = noise.voronoi(Vector((p.x, p.y, p.z * 0.85)) * scale + noise.noise_vector(p * 6) * 0.12)
        return int(near[1] - near[0] > 0.13)

    body2 = kit.organic("Giraffe body", trunk2, cream, parent=giraffe, detail=0.02)
    paint(body2, [cream, brown], patches)
    for name, stroke in legs2.items():
        leg = kit.organic(f"Giraffe {name} leg", [stroke], cream, parent=giraffe, detail=0.016)
        paint(leg, [cream, brown], patches)
    hooves(kit, "Giraffe", [(-0.55, 0.19), (-0.55, -0.19), (0.52, 0.18), (0.52, -0.18)], 0.075, 0.1, dark, giraffe)
    crest(kit, "Giraffe mane", [(0.2, 0, 2.58), (0.57, 0, 3.02), (0.8, 0, 3.54), (0.9, 0, 3.88)], 0.07, 0.02, [brown], lambda u: 0, giraffe)
    for s in (-1, 1):
        ear(kit, f"Giraffe ear {s}", 0.2, 0.1, cream, pinkish, (0.96, s * 0.1, 3.9), (s * -62, 0, 90 + s * -20), giraffe)
        kit.sphere(f"Giraffe eye {s}", 0.032, shine, at=(1.17, s * 0.105, 3.84), parent=giraffe)
        kit.sphere(f"Giraffe nostril {s}", 0.014, shine, at=(1.575, s * 0.035, 3.6), parent=giraffe)
        kit.tube(f"Ossicone {s}", [(1.02, s * 0.05, 3.93), (0.99, s * 0.06, 4.05), (0.97, s * 0.065, 4.13)], [0.03, 0.024, 0.024], cream, parent=giraffe)
        kit.sphere(f"Ossicone tip {s}", 0.036, dark, at=(0.97, s * 0.065, 4.14), parent=giraffe)
    tail2 = kit.group("Giraffe tail", at=(-0.92, 0, 2.05), parent=giraffe)
    kit.tube("Giraffe tail cord", [(0.05, 0, 0.02), (-0.08, 0, -0.12), (-0.1, 0, -0.65)], [0.035, 0.026, 0.016], cream, parent=tail2)
    kit.organic("Giraffe tail tuft", [([(-0.1, 0, -0.62), (-0.1, 0, -0.85), (-0.09, 0, -1.1)], [0.02, 0.05, 0.02])], dark, parent=tail2)
    for t, a in ((0, -8), (1, 12), (2, -10), (3, 9), (4, -4)):
        kit.key(tail, t, turn=(a, 0, 0))
        kit.key(tail2, min(4, t + 0.0), turn=(-a, 0, 0))

    savanna(kit, lambda x, y: abs(x + 1.75) < 0.8 and -4.2 < y < -1.7 or abs(x - 1.35) < 0.75 and abs(y - 0.5) < 0.9, [(-9, 24, 1.1), (7, 34, 1.3), (17, 28, 1.0), (-22, 40, 1.4)])
    daylight(kit, (-5, -7, 5), (0, 0, 1))
    kit.camera([(0, (0, -11.5, 1.75), (-0.1, 0, 2.12))], lens=50)
