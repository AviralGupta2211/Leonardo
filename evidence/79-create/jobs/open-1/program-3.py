import math

import bpy
from mathutils import Vector, noise


def smooth(a, b, x):
    u = min(1, max(0, (x - a) / (b - a)))
    return u * u * (3 - 2 * u)


def build(kit):
    grass = kit.material("Meadow", "#6f9a45", rough=1, pattern="noise", second="#4f7a36", scale=0.25, bump=0.3)
    rock = kit.material("Cliff rock", "#7d7280", rough=0.95, pattern="noise", second="#5b5262", scale=0.3, bump=0.8)
    sand = kit.material("River sand", "#cdb88a", rough=1)
    snow = kit.material("Snow", "#f3f6fb", rough=0.8)
    water = kit.material("River water", "#2f9fb0", rough=0.06, coat=1)
    fall_m = kit.material("Falling water", "#dff4fb", rough=0.3, glow=0.35)
    stone = kit.material("Castle stone", "#e2d7c6", rough=0.85, pattern="noise", second="#cbbda8", scale=1.2, bump=0.2)
    roof = kit.material("Castle roof", "#6a4c9c", rough=0.5, coat=0.3)
    gold = kit.material("Gold finial", "gold", rough=0.2, metal=1)
    lit = kit.material("Lit window", "#ffc766", glow=5)
    pine = kit.material("Pine", "#2f5a3c", rough=1)
    bloom = kit.material("Blossom tree", "#e79ac0", rough=1)
    crystal = kit.material("Crystal", "#8fe3ff", rough=0.05, coat=1, glow=0.9)

    river_x = lambda y: 11 * math.sin(y / 17) - 7
    top = Vector((9, 24))

    def ground(x, y):
        p = Vector((x, y, 0))
        h = 2.6 + 2.6 * noise.fractal(p / 26, 1.0, 2.0, 5) + 0.5 * noise.noise(p / 5)
        d = (Vector((x, y)) - top).length
        wobble = 1.6 * noise.noise(p / 6)
        crag = smooth(15 + wobble, 7.2 + wobble, d)
        h = h * (1 - crag) + (11.5 + 0.35 * noise.noise(p / 3)) * crag
        # A ring of mountains closes the valley.
        far = smooth(44, 112, math.hypot(x * 0.95, y - 12)) * smooth(-70, -10, y)
        ridge = 1 - abs(noise.fractal(p / 34 + Vector((3, 1, 4)), 0.9, 2.1, 6))
        h += far * (8 + 21 * max(0, ridge) ** 2)
        bank = smooth(2.1, 8.5, abs(x - river_x(y)))
        return -1.3 + (max(0.6, h) + 1.3) * bank

    size = (230, 210)
    land = kit.terrain("Land", size, lambda x, y: ground(x, y + 35), grass, at=(0, 35, 0), steps=250)
    for m in (rock, sand, snow):
        land.data.materials.append(m)
    for f in land.data.polygons:
        n = noise.noise(f.center / 7)
        if f.center.z > 19 + 4 * n and abs(f.normal.z) > 0.5:
            f.material_index = 3
        elif abs(f.normal.z) < 0.74 or f.center.z > 15 + 4 * n:
            f.material_index = 1
        elif f.center.z < 0.45:
            f.material_index = 2
    spots, n = [], 260
    for i in range(n + 1):
        y = -68 + 205 * i / n
        spots += [(river_x(y) + s, y, 0.0) for s in (-4.5, -1.5, 1.5, 4.5)]
    faces = [(4 * i + j, 4 * i + j + 1, 4 * i + 5 + j, 4 * i + 4 + j) for i in range(n) for j in range(3)]
    kit.mesh("River", spots, faces, water, smooth=True)

    haze = kit.material("Distant haze", "#c3d0dc", rough=1, glow=0.45)
    kit.ground(haze, z=-1.32, size=6000, name="Far plain")

    # Castle on the crag.
    castle = kit.group("Castle", at=(top.x, top.y, 11.0))

    def tower(tag, x, y, r, h, cone):
        kit.lathe(f"Tower {tag}", [(0, -1), (r * 1.15, -1), (r, 0.8), (r * 0.95, h), (r * 1.22, h + 0.35), (r * 1.22, h + 0.8), (0, h + 0.8)], stone, at=(x, y, 0), sides=28, parent=castle)
        kit.lathe(f"Spire {tag}", [(0, 0), (r * 1.4, 0), (r * 0.72, cone * 0.42), (0, cone)], roof, at=(x, y, h + 0.75), sides=28, parent=castle)
        kit.sphere(f"Finial {tag}", 0.13, gold, at=(x, y, h + 0.75 + cone), parent=castle, sides=12)
        for k in range(5):
            a = math.radians(-150 + 30 * k)
            for lv in (0.45, 0.78):
                kit.box(f"Window {tag} {k} {lv}", (0.1, 0.2, 0.42), lit, at=(x + r * 0.97 * math.cos(a), y + r * 0.97 * math.sin(a), h * lv), turn=(0, 0, math.degrees(a)), parent=castle)

    kit.box("Keep", (4.2, 3.4, 6.4), stone, at=(0, 0.6, 2.2), bevel=0.08, parent=castle)
    kit.extrude("Keep roof", [(-2.4, 0), (2.4, 0), (0, 2.6)], 3.7, roof, at=(0, 0.6, 5.35), parent=castle)
    tower("great", 0.4, 1.9, 1.25, 11.0, 5.0)
    tower("west", -2.5, -0.8, 0.9, 7.2, 3.6)
    tower("east", 2.7, -0.4, 0.95, 8.4, 3.9)
    tower("gate a", -1.0, -4.3, 0.62, 3.6, 2.2)
    tower("gate b", 1.0, -4.3, 0.62, 3.6, 2.2)
    tower("corner a", -4.8, -2.6, 0.72, 4.2, 2.6)
    tower("corner b", 4.8, -2.6, 0.72, 4.2, 2.6)
    tower("corner c", -4.4, 3.6, 0.72, 4.6, 2.6)
    tower("corner d", 4.4, 3.6, 0.72, 4.6, 2.6)
    ring = [(-4.8, -2.6), (-1.0, -4.3), (1.0, -4.3), (4.8, -2.6), (4.4, 3.6), (-4.4, 3.6)]
    for i, a in enumerate(ring):
        b = ring[(i + 1) % 6]
        dx, dy = b[0] - a[0], b[1] - a[1]
        long, turn = math.hypot(dx, dy), math.degrees(math.atan2(dy, dx))
        wall = kit.group(f"Wall {i + 1}", at=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0), turn=(0, 0, turn), parent=castle)
        kit.box(f"Curtain {i + 1}", (long, 0.45, 3.4), stone, at=(0, 0, 1.0), parent=wall)
        for k in range(int(long / 0.6)):
            kit.box(f"Merlon {i + 1} {k}", (0.3, 0.45, 0.36), stone, at=(-long / 2 + 0.3 + 0.6 * k, 0, 2.85), parent=wall)
    kit.box("Gate", (0.9, 0.1, 1.6), lit, at=(0, -4.5, 0.75), parent=castle)

    # Forests, blossom groves and crystals follow the ground.
    rnd = kit.random
    cone = kit.lathe("Pine seed", [(0, 0), (0.16, 0), (0.14, 0.5), (0.85, 0.45), (0.42, 1.25), (0.66, 1.2), (0.28, 2.0), (0.42, 1.95), (0, 3.1)], pine, at=(-40, 5, ground(-40, 5) - 0.1), sides=9, smooth=False)
    puff = kit.organic("Blossom seed", [([(0, 0, 0), (0.05, 0, 1.0)], [0.14, 0.1]), ([(0, 0, 1.3), (0.35, 0.1, 1.5)], [0.6, 0.45]), ([(-0.4, 0.1, 1.45), (0.1, -0.3, 1.75)], [0.45, 0.42])], bloom, at=(-20, -5, ground(-20, -5) - 0.1), detail=0.16, smooth=2)
    puff.data = bpy.data.meshes.new_from_object(puff.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    puff.modifiers.clear()
    pines, blooms = [], []
    while len(pines) < 2600 or len(blooms) < 420:
        x, y = rnd.uniform(-75, 75), rnd.uniform(-45, 95)
        if abs(x - river_x(y)) < 5.5 or (Vector((x, y)) - top).length < 14.5:
            continue
        z = ground(x, y)
        grove = noise.noise(Vector((x, y, 9)) / 13)
        if z > 17 or abs(ground(x + 1, y) - z) > 0.9 or abs(ground(x, y + 1) - z) > 0.9:
            continue
        if grove > 0.04 and len(pines) < 2600:
            pines.append(((x, y, z - 0.12), rnd.uniform(0.6, 1.35), rnd.uniform(0, 360)))
        elif grove < -0.16 and len(blooms) < 420:
            blooms.append(((x, y, z - 0.12), rnd.uniform(0.7, 1.4), rnd.uniform(0, 360)))
    kit.scatter("Pine forest", cone, pines, pine)
    kit.scatter("Blossom groves", puff, blooms, bloom)
    for i in range(16):
        y = rnd.uniform(-34, 40)
        x = river_x(y) + rnd.choice((-1, 1)) * rnd.uniform(6, 9)
        cluster = kit.group(f"Crystal cluster {i + 1}", at=(x, y, ground(x, y) - 0.3))
        for k in range(5):
            h = rnd.uniform(1.0, 3.0)
            kit.lathe(f"Crystal {i + 1} {k}", [(0, 0), (0.22, 0), (0.3, h * 0.75), (0, h)], crystal, turn=(rnd.uniform(-24, 24), rnd.uniform(-24, 24), 0), sides=6, smooth=False, parent=cluster)

    # Floating islands: a grass cap on a hanging root of rock, with a waterfall.
    for i, (x, y, z, r) in enumerate(((-15, 12, 19, 5.2), (25, 8, 21, 4.2), (-33, 45, 27, 7.5), (30, 58, 32, 6.5))):
        isle = kit.group(f"Floating island {i + 1}", at=(x, y, z))
        verts, faces, sides = [], [], 48
        profile = ((0.0, 0.10), (0.55, 0.09), (0.92, 0.04), (1.0, -0.04), (0.86, -0.25), (0.58, -0.62), (0.3, -1.05), (0.12, -1.4), (0.0, -1.6))
        for a, b in profile:
            for k in range(sides):
                q = 2 * math.pi * k / sides
                way = Vector((math.cos(q), math.sin(q), 0))
                wild = 1 + 0.28 * noise.noise(way * 1.6 + Vector((i * 7, 0, b))) + (0.22 * noise.noise(way * 5 + Vector((i, 3, b * 4))) if b < 0 else 0)
                verts.append((*(way.xy * a * r * wild), b * r * (1 if b > 0 else wild)))
        for lv in range(len(profile) - 1):
            for k in range(sides):
                j = (k + 1) % sides
                faces.append((lv * sides + k, lv * sides + j, (lv + 1) * sides + j, (lv + 1) * sides + k))
        body = kit.mesh(f"Island rock {i + 1}", verts, faces, rock, parent=isle)
        body.data.materials.append(grass)
        for f in body.data.polygons:
            f.material_index = int(f.index < 3 * sides)
        for k in range(16):
            a, q = rnd.uniform(0, 6.28), rnd.uniform(0.15, 0.62) * r
            seed, m = (puff, bloom) if k % 3 == 0 else (cone, pine)
            kit.scatter(f"Island tree {i + 1} {k}", seed, [((q * math.cos(a), q * math.sin(a), 0.03 * r), rnd.uniform(0.5, 0.9), 0)], m, parent=isle)
        drop = r * 1.9
        for thread in range(6):
            q0, strip = math.radians(-95 + 20 * i + 4.2 * (thread - 2.5)), []
            tall = drop * rnd.uniform(0.6, 1.1)
            for k in range(25):
                u = k / 24
                out = r * (0.7 + 0.42 * smooth(0, 0.12, u)) + (0.5 + 0.1 * thread % 0.3) * u
                fall = 0.12 * r - tall * max(0, u - 0.08) ** 1.3
                wide = 0.022 * r * (1 - 0.75 * u) * (1 + 0.3 * math.sin(9 * u + thread))
                for s in (-1, 1):
                    strip.append((out * math.cos(q0) - s * wide * math.sin(q0), out * math.sin(q0) + s * wide * math.cos(q0), fall))
            quads = [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(24)]
            kit.mesh(f"Waterfall {i + 1}.{thread + 1}", strip, quads, fall_m, parent=isle, smooth=True)
        kit.key(isle, 0, at=(x, y, z - 0.3))
        kit.key(isle, 4, at=(x, y, z + 0.35), turn=(0, 0, 4))

    world = kit.sky(elevation=9, rotation=235, strength=0.3)
    for node in world.node_tree.nodes:
        if node.type == "TEX_SKY":
            node.sun_disc = False
            node.dust_density = 3.0
    kit.light("Evening sun", (-8, -5, 4.2), (0, 0, 0), 1.0, 4.2, "#ffcf98", kind="SUN")
    kit.camera([(0, (-9, -47, 31), (2, 20, 11.5)), (4, (4, -33, 27.5), (5, 26, 13))], lens=26)
    bpy.context.scene.view_settings.exposure = 0.3
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
