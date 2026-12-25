import math


def build(kit):
    glaze = kit.material("Pink glaze", "pink", rough=0.22, coat=0.8)
    foot = kit.material("Bare clay", "#e8d3c0", rough=0.85, pattern="speckle", second="#b99a86", scale=3)
    cloth = kit.material("Warm paper", "#efe3d6", rough=0.9)
    linen = kit.material("Linen", "#9fb0a4", rough=0.95, pattern="fabric", second="#8a9c90", scale=2.2, bump=0.9)
    kit.sweep(cloth, back=5, name="Table")
    # A folded linen square under the bowl gives scale.
    for i, turn in enumerate((0, 1.5)):
        kit.box(f"Linen fold {i + 1}", (2.7 - 0.05 * i, 2.7 - 0.05 * i, 0.03), linen, at=(0, 0, 0.014 + 0.029 * i), bevel=0.012, turn=(0, 0, 38 + turn))
    base = 0.057
    bowl = kit.group("Bowl", at=(0, 0, base))
    outer, inner = [], []
    for i in range(41):
        u = i / 40
        r = 0.4 + 0.66 * math.sin(u * math.pi / 2) ** 0.85
        z = 0.17 + 0.72 * (1 - math.cos(u * math.pi / 2)) ** 0.92
        outer.append((r, z))
        inner.append((r - 0.055, z + 0.05 * (1 - u) + 0.012 * u))
    lip = [(1.052, 0.916), (1.032, 0.926), (1.012, 0.918)]
    profile = [(0, 0.17), *outer, *lip, *reversed(inner), (0, inner[0][1])]
    kit.lathe("Bowl shell", profile, glaze, sides=160, parent=bowl)
    kit.lathe("Foot ring", [(0.36, 0.2), (0.36, 0.0), (0.375, -0.004), (0.41, -0.004), (0.425, 0.0), (0.44, 0.22)], foot, sides=120, parent=bowl)
    kit.world("#f3e9e2", 0.35)
    kit.light("Window key", (-4, -1.5, 4.2), (0, 0, 0.4), 2.2, 420, "#fff0df")
    kit.light("Fill", (4.5, -3, 2.5), (0, 0, 0.4), 4, 90, "#dfe8ff")
    kit.light("Rim", (1.5, 4, 3.5), (0, 0, 0.6), 1.5, 160)
    kit.camera([(0, (-1.0, -5.3, 2.0), (0, 0, 0.44)), (4, (1.3, -4.9, 1.7), (0, 0, 0.45))], lens=62)
