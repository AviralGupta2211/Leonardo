import math

import bpy
from mathutils import Vector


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
            x, y = rnd.uniform(-seed_area[0], seed_area[0]), rnd.uniform(-5, seed_area[1])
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


def build(kit):
    hide = kit.material("Elephant hide", "#7d7a77", rough=0.9, pattern="noise", second="#625f5d", scale=1.7, bump=0.9)
    bump = next(n for n in hide.node_tree.nodes if n.type == "BUMP")
    bump.inputs["Distance"].default_value = 0.05
    ivory = kit.material("Ivory", "#efe4c8", rough=0.35)
    nail = kit.material("Toenail", "#b8ab98", rough=0.6)
    shine = kit.material("Dark eye", "#120c08", rough=0.05, coat=1)
    tuft = kit.material("Tail hair", "#2b2623", rough=0.8)
    speed, cycle, duty, begin = 0.65, 1.5, 0.7, -1.3

    elephant = kit.group("Elephant")
    strokes = [
        ([(-1.2, 0, 1.95), (-0.55, 0, 1.92), (0.1, 0, 1.98), (0.75, 0, 2.12)], [0.72, 0.9, 0.9, 0.74]),
        ([(-1.25, 0, 2.15), (-0.6, 0, 2.42), (0.1, 0, 2.38), (0.8, 0, 2.5)], [0.52, 0.4, 0.42, 0.42]),
        ([(0.75, 0, 2.35), (1.35, 0, 2.58)], [0.62, 0.52]),
        ([(1.42, 0, 2.66), (1.66, 0, 2.62)], [0.52, 0.42]),
        ([(1.6, 0, 2.6), (1.92, 0, 2.28)], [0.42, 0.29]),
        ([(1.45, 0, 2.25), (1.82, 0, 1.98)], [0.3, 0.13]),
    ]
    for s in (-1, 1):
        strokes += [
            ([(1.4, s * 0.17, 2.95), (1.5, s * 0.17, 2.9)], [0.27, 0.26]),
            ([(1.75, s * 0.2, 2.3), (1.88, s * 0.25, 2.05)], [0.16, 0.11]),
            ([(-1.15, s * 0.4, 1.95), (-1.12, s * 0.42, 1.55)], [0.48, 0.38]),
            ([(0.72, s * 0.4, 1.95), (0.72, s * 0.42, 1.6)], [0.42, 0.33]),
        ]
    kit.organic("Elephant body", strokes, hide, parent=elephant, detail=0.035, smooth=14)

    trunk = kit.organic("Trunk", [([(-0.12, 0, 0.1), (0.1, 0, -0.18), (0.24, 0, -0.6), (0.25, 0, -1.05), (0.2, 0, -1.45), (0.28, 0, -1.72), (0.42, 0, -1.78)], [0.29, 0.265, 0.2, 0.155, 0.12, 0.1, 0.085])], hide, at=(1.9, 0, 2.3), parent=elephant, detail=0.025)
    for t, a, b in ((0, 3, -4), (0.9, -4, 5), (1.8, 3, -4), (2.7, -4, 5), (3.6, 3, -4), (4, 1, -2)):
        kit.key(trunk, t, turn=(b, a, 0))

    # Wide thin ears fan out from the side of the head.
    outline = [(0.0, 0.32), (-0.35, 0.42), (-0.78, 0.36), (-1.05, 0.1), (-1.08, -0.25), (-0.92, -0.62), (-0.66, -0.98), (-0.4, -1.12), (-0.2, -0.92), (-0.04, -0.5), (0.02, -0.1)]
    dense = []
    for i in range(len(outline)):
        p0, p1, p2, p3 = (Vector(outline[(i + k) % len(outline)]) for k in (-1, 0, 1, 2))
        for k in range(6):
            t = k / 6
            dense.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t * t * t))
    hub, rings, n = Vector((-0.25, -0.05)), 10, len(dense)
    for s in (-1, 1):
        verts, faces = [(hub.x, 0, hub.y)], []
        for r in range(1, rings + 1):
            for p in dense:
                q = hub.lerp(p, r / rings)
                back = max(0, -q.x)
                verts.append((q.x, s * (0.10 * math.sin(q.y * 5 + 1) * back + 0.16 * back * back), q.y))
        faces += [(0, 1 + j, 1 + (j + 1) % n) for j in range(n)]
        for r in range(rings - 1):
            for j in range(n):
                k = (j + 1) % n
                faces.append((1 + r * n + j, 1 + (r + 1) * n + j, 1 + (r + 1) * n + k, 1 + r * n + k))
        flap = kit.mesh(f"Elephant ear {s}", verts, faces, hide, at=(1.42, s * 0.44, 2.72), parent=elephant, smooth=True)
        thick = flap.modifiers.new("Thickness", "SOLIDIFY")
        thick.thickness, thick.offset = 0.045, 0
        for t, a in ((0, 18), (1.1, 30), (2.0, 19), (3.1, 32), (4, 20)):
            kit.key(flap, t, turn=(0, 0, -s * a))
        kit.tube(f"Tusk {s}", [(1.72, s * 0.22, 2.12), (1.95, s * 0.28, 1.86), (2.2, s * 0.31, 1.7), (2.5, s * 0.27, 1.76)], [0.075, 0.068, 0.05, 0.012], ivory, parent=elephant)
        kit.sphere(f"Elephant eye {s}", 0.055, shine, at=(1.76, s * 0.385, 2.54), parent=elephant)
        kit.ring(f"Eye fold {s}", 0.062, 0.018, hide, at=(1.76, s * 0.388, 2.54), turn=(90, 0, 0), parent=elephant)
    tail = kit.group("Tail", at=(-1.85, 0, 2.2), parent=elephant)
    kit.tube("Tail cord", [(0.1, 0, 0.08), (-0.12, 0, -0.15), (-0.16, 0, -0.7), (-0.12, 0, -1.1)], [0.08, 0.06, 0.035, 0.022], hide, parent=tail)
    kit.organic("Tail tuft", [([(-0.12, 0, -1.05), (-0.11, 0, -1.3)], [0.04, 0.03])], tuft, parent=tail)
    for t, a in ((0, -9), (1, 9), (2, -8), (3, 10), (4, -5)):
        kit.key(tail, t, turn=(a, 0, 0))

    # Two-bone legs solved so each foot stays planted while the body passes over it.
    upper, lower, hip_z, ankle = 0.84, 0.795, 1.76, 0.17
    bob = lambda t: 0.018 * math.sin(4 * math.pi * t / cycle)

    def pose(t, phase):
        p = (t / cycle + phase) % 1
        span = speed * cycle * duty
        if p < duty:
            x, lift, tilt = span / 2 - span * p / duty, 0, 0
        else:
            u = (p - duty) / (1 - duty)
            e = u * u * (3 - 2 * u)
            x, lift, tilt = -span / 2 + span * e, 0.2 * math.sin(math.pi * u), 24 * math.sin(math.pi * u) * (1 - u)
        z = ankle + lift - hip_z - bob(t)
        d = min(math.hypot(x, z), upper + lower - 1e-4)
        a1 = math.atan2(x, -z) + math.acos((upper**2 + d * d - lower**2) / (2 * upper * d))
        kx, kz = upper * math.sin(a1), -upper * math.cos(a1)
        a2 = math.atan2(x - kx, -(z - kz))
        return math.degrees(a1), math.degrees(a2), tilt

    for name, x, y, phase, r in (("Hind left", -1.12, 0.42, 0, 0.36), ("Front left", 0.72, 0.42, 0.25, 0.31), ("Hind right", -1.12, -0.42, 0.5, 0.36), ("Front right", 0.72, -0.42, 0.75, 0.31)):
        hip = kit.group(f"{name} leg", at=(x, y, hip_z), parent=elephant)
        kit.organic(f"{name} thigh", [([(0, 0, 0.12), (0, 0, -0.4), (0, 0, -upper)], [r, r * 0.86, 0.235])], hide, parent=hip, detail=0.03)
        knee = kit.group(f"{name} knee", at=(0, 0, -upper), parent=hip)
        kit.organic(f"{name} shin", [([(0, 0, 0.03), (0, 0, -0.4), (0, 0, -lower)], [0.235, 0.195, 0.2])], hide, parent=knee, detail=0.03)
        foot = kit.group(f"{name} foot", at=(0, 0, -lower), parent=knee)
        kit.lathe(f"{name} sole", [(0, -ankle), (0.235, -ankle), (0.26, -ankle + 0.03), (0.245, -0.03), (0.2, 0.08), (0, 0.1)], hide, parent=foot)
        for k in range(4):
            a = math.radians(-54 + 36 * k)
            toe = kit.sphere(f"{name} nail {k + 1}", 0.055, nail, at=(0.248 * math.cos(a), 0.248 * math.sin(a), -ankle + 0.06), parent=foot, turn=(0, 0, math.degrees(a)))
            toe.scale = (0.55, 1, 0.9)
        kit.follow(hip, lambda t, p=(x, y, hip_z): p, lambda t, q=phase: (0, -pose(t, q)[0], 0))
        kit.follow(knee, lambda t: (0, 0, -upper), lambda t, q=phase: (0, pose(t, q)[0] - pose(t, q)[1], 0))
        kit.follow(foot, lambda t: (0, 0, -lower), lambda t, q=phase: (0, pose(t, q)[1] + pose(t, q)[2], 0))
    kit.follow(elephant, lambda t: (begin + speed * t, 0, bob(t)))

    savanna(kit, lambda x, y: abs(y) < 0.75 and abs(x) < 4.5, [(-8, 22, 1.2), (6, 30, 1.4), (17, 36, 1.2), (-20, 38, 1.5)])
    daylight(kit, (4, -7, 4.5), (0, 0, 1))
    kit.camera([(0, (2.4, -10.4, 1.6), (-0.8, 0, 1.6)), (4, (4.2, -9.8, 1.6), (1.35, 0, 1.6))], lens=48)
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
