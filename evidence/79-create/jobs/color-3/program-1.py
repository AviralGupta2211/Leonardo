import math


def build(kit):
    velvet = kit.material("Green velvet", "green", rough=0.85, pattern="noise", second="#1c6b35", scale=2.5, bump=0.05)
    sheen = velvet.node_tree.nodes["Principled BSDF"].inputs
    sheen["Sheen Weight"].default_value = 0.6
    sheen["Sheen Roughness"].default_value = 0.35
    seam = kit.material("Green piping", "green", rough=0.6)
    wood = kit.material("Walnut", "#6b4428", rough=0.4, pattern="wood", scale=3)
    brass = kit.material("Brass", "gold", rough=0.25, metal=1)
    plaster = kit.material("Warm plaster", "#e6ddd0", rough=0.95)
    rug = kit.material("Wool rug", "#cfc4b2", rough=1, pattern="fabric", second="#b9ad9a", scale=5, bump=0.4)
    kit.sweep(plaster, back=2.6, name="Floor")
    kit.cylinder("Rug", 0.95, 0.02, rug, at=(0, 0, 0.01))

    chair = kit.group("Chair", at=(0, 0, 0.02), turn=(0, 0, 24))
    for i, (x, y) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
        a, b = (0.19 * x, 0.19 * y, 0.33), (0.285 * x, 0.285 * y, 0.0)
        kit.tube(f"Chair leg {i}", [b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0.165), a], [0.012, 0.018, 0.024], wood, parent=chair)
        kit.ring(f"Ferrule {i}", 0.0135, 0.004, brass, at=(0.277 * x, 0.277 * y, 0.03), parent=chair)
    kit.cylinder("Seat base", 0.33, 0.05, wood, at=(0, 0, 0.335), parent=chair, bevel=0.01)

    def pillow(r, h, n=5):
        pts = [(0, -h / 2)]
        for i in range(33):
            q = -math.pi / 2 + math.pi * i / 32
            c, s = math.cos(q), math.sin(q)
            pts.append((r - 0.09 + 0.09 * abs(c) ** (2 / n), h / 2 * math.copysign(abs(s) ** (2 / n), s)))
        dome = [((r - 0.09) * (1 - i / 10), h / 2 + 0.022 * math.sin(math.pi / 2 * i / 10)) for i in range(1, 10)]
        return pts + dome + [(0, h / 2 + 0.022)]

    kit.lathe("Seat", pillow(0.335, 0.15), velvet, at=(0, 0, 0.43), sides=128, parent=chair)
    kit.ring("Seat piping", 0.333, 0.006, seam, at=(0, 0, 0.49), parent=chair)

    # One padded shell wraps the back and drops to become the arms.
    verts, faces, top = [], [], []
    n, m, half = 96, 32, math.radians(122)
    for i in range(n + 1):
        u = -1 + 2 * i / n
        a = math.pi / 2 + u * half
        close = max(0.02, (1 - abs(u) ** 14) ** 0.5)
        rise = 0.5 + 0.5 * math.cos(math.pi * min(1, abs(u) / 0.82))
        low, high = 0.345, 0.60 + 0.24 * rise
        cz, hz = (low + high) / 2, (high - low) / 2 * (0.9 + 0.1 * close)
        for j in range(m):
            q = 2 * math.pi * j / m
            c, s = math.cos(q), math.sin(q)
            across = 0.047 * close * math.copysign(abs(c) ** 0.55, c)
            z = cz + hz * math.copysign(abs(s) ** 0.4, s)
            r = 0.368 + across + 0.10 * max(0, z - 0.45) * (0.3 + rise)
            verts.append((r * math.cos(a), r * math.sin(a), z))
        r = 0.368 + 0.10 * (high - 0.45) * (0.3 + rise)
        if 3 <= i <= n - 3:
            top.append((r * math.cos(a), r * math.sin(a), high + 0.001))
    for i in range(n):
        for j in range(m):
            k = (j + 1) % m
            faces.append((i * m + j, (i + 1) * m + j, (i + 1) * m + k, i * m + k))
    faces += [tuple(range(m)), tuple(n * m + j for j in reversed(range(m)))]
    kit.mesh("Backrest", verts, faces, velvet, parent=chair, smooth=True)
    kit.tube("Back piping", top, 0.006, seam, parent=chair)

    kit.world("#e9eef2", 0.35)
    kit.light("Window key", (-2.4, -1.8, 2.6), (0, 0, 0.45), 1.3, 95, "#fff0dd")
    kit.light("Fill", (2.6, -2.2, 1.4), (0, 0, 0.4), 2.2, 22, "#dde8ff")
    kit.light("Rim", (1.4, 2.0, 2.3), (0, 0, 0.6), 0.9, 45)
    kit.camera([(0, (-0.75, -3.1, 1.15), (0, 0, 0.43)), (4, (0.75, -2.95, 1.0), (0, 0, 0.43))], lens=62)
