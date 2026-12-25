import math

import bpy


def build(kit):
    wall_m = kit.material("Wall paint", "#e4e0d8", rough=0.95)
    accent = kit.material("Slate wall", "#4d5b66", rough=0.95)
    carpet = kit.material("Carpet", "#6b727a", rough=1, pattern="noise", second="#5a6169", scale=6, bump=0.3)
    white = kit.material("White trim", "#f0f0ee", rough=0.5)
    steel = kit.material("Chair steel", "silver", rough=0.25, metal=1)
    shell = kit.material("Chair shell", "#2e3338", rough=0.55)
    slide = kit.material("Slide", "#f5f7fa", rough=0.8, glow=0.75)
    ink = kit.material("Slide ink", "#1d3557", rough=0.8, glow=0.6)
    dark = kit.material("Dark shoe", "#1b1816", rough=0.4)
    eye = kit.material("Eye", "#17110d", rough=0.1, coat=1)
    lips = kit.material("Lips", "#a65f52", rough=0.6)

    kit.ground(carpet, size=30, name="Floor")
    kit.box("Back wall", (9, 0.12, 3.2), accent, at=(0, 3.7, 1.58))
    kit.box("Right wall", (0.12, 9, 3.2), wall_m, at=(4.2, -0.8, 1.58))
    kit.box("Ceiling", (9, 9.1, 0.1), wall_m, at=(0, -0.85, 3.2))
    kit.box("Skirting", (8.4, 0.03, 0.1), white, at=(0, 3.63, 0.05), bevel=0.005)
    glow = kit.material("Light panel", "#fff8ee", glow=5)
    for i, (x, y) in enumerate(((-1.8, 1.9), (1.8, 1.9), (-1.8, -0.6), (1.8, -0.6))):
        kit.box(f"Ceiling light {i + 1}", (1.2, 0.3, 0.03), glow, at=(x, y, 3.145))
    # The left wall is a run of windows.
    pane = kit.material("Bright window", "#dcebf7", glow=2.2)
    kit.box("Window wall", (0.1, 9, 3.2), wall_m, at=(-4.2, -0.8, 1.58))
    for i in range(4):
        y = 2.6 - 1.75 * i
        kit.box(f"Window {i + 1}", (0.03, 1.4, 1.7), pane, at=(-4.14, y, 1.75))
        kit.box(f"Window rail {i + 1}", (0.05, 0.05, 1.72), white, at=(-4.12, y, 1.75))
        kit.box(f"Window sill {i + 1}", (0.14, 1.5, 0.05), white, at=(-4.1, y, 0.88), bevel=0.006)

    screen = kit.group("Screen", at=(0.95, 3.6, 1.78))
    kit.box("Screen frame", (3.1, 0.09, 1.8), dark, at=(0, 0, 0), parent=screen, bevel=0.01)
    kit.box("Slide face", (3.0, 0.02, 1.7), slide, at=(0, -0.045, 0), parent=screen)
    title = kit.text("Slide title", "Where we grow next", 0.23, 0.01, ink, at=(-0.25, -0.058, 0.6))
    title.parent = screen
    kit.box("Slide rule", (2.5, 0.012, 0.012), ink, at=(0, -0.058, 0.43), parent=screen)
    kit.box("Chart axis", (1.75, 0.012, 0.014), ink, at=(-0.35, -0.058, -0.66), parent=screen)
    for i, (h, c) in enumerate(((0.3, "#7fb2d6"), (0.44, "#5b9bc9"), (0.62, "#3b80b5"), (0.95, "#f28c38"))):
        bar = kit.group(f"Chart bar {i + 1}", at=(-1.0 + 0.43 * i, -0.058, -0.66), parent=screen)
        m = kit.material(f"Bar color {i + 1}", c, glow=0.7)
        kit.box(f"Bar {i + 1}", (0.28, 0.014, h), m, at=(0, 0, h / 2), parent=bar)
        kit.key(bar, 0.3 + 0.35 * i, scale=(1, 1, 0.08))
        kit.key(bar, 1.0 + 0.35 * i, scale=(1, 1, 1))
    for i in range(3):
        kit.box(f"Bullet line {i + 1}", (0.62 - 0.1 * (i % 2), 0.012, 0.045), ink, at=(1.02, -0.058, 0.2 - 0.24 * i), parent=screen)

    skins = [kit.material(f"Skin {i}", c, rough=0.55) for i, c in enumerate(("#e0ac84", "#8d5a3a", "#c68a5e", "#f0c6a4", "#6b4028"))]
    for m in skins:
        m.node_tree.nodes["Principled BSDF"].inputs["Subsurface Weight"].default_value = 0.08
    hairs = [kit.material(f"Hair {i}", c, rough=0.5) for i, c in enumerate(("#1c1512", "#4a2f1d", "#8a5a30", "#2b211c", "#a9a39b"))]

    def head(tag, parent, skin, hair, style, at):
        """Origin at the neck. The face looks along -Y."""
        h = kit.group(f"{tag} head", at=at, parent=parent)
        kit.organic(f"{tag} skull", [([(0, 0.02, -0.08), (0, 0.0, 0.05)], [0.052, 0.055]), ([(0, 0.015, 0.17), (0, 0.0, 0.16)], [0.098, 0.092]), ([(0, -0.02, 0.1), (0, -0.045, 0.065)], [0.07, 0.042]), ([(0, -0.09, 0.145), (0, -0.112, 0.118)], [0.014, 0.017])], skin, parent=h, detail=0.007, smooth=5)
        for s in (-1, 1):
            ear = kit.sphere(f"{tag} ear {s}", 0.026, skin, at=(s * 0.094, 0.01, 0.14), parent=h)
            ear.scale = (0.45, 0.8, 1.15)
        caps = [([(0, 0.035, 0.2), (0, 0.0, 0.215)], [0.102, 0.09]), ([(0, 0.055, 0.15), (0, 0.05, 0.19)], [0.088, 0.1])]
        if style == "long":
            caps += [([(s * 0.055, 0.06, 0.16), (s * 0.075, 0.055, 0.0), (s * 0.07, 0.05, -0.08)], [0.07, 0.05, 0.035]) for s in (-1, 1)]
            caps.append(([(0, 0.08, 0.14), (0, 0.085, -0.09)], [0.075, 0.05]))
        elif style == "bun":
            caps.append(([(0, 0.13, 0.25), (0, 0.15, 0.255)], [0.05, 0.048]))
        else:
            caps.append(([(0, 0.075, 0.1), (0, 0.07, 0.07)], [0.06, 0.045]))
        kit.organic(f"{tag} hair", caps, hair, parent=h, detail=0.009, smooth=4)
        return h

    # Presenter: standing, facing the room.
    navy = kit.material("Navy blazer", "navy", rough=0.75)
    shirt = kit.material("White shirt", "white", rough=0.8)
    trouser = kit.material("Charcoal trousers", "#3b3d42", rough=0.85)
    p = kit.group("Presenter", at=(-1.35, 2.55, 0), turn=(0, 0, 14))
    kit.organic("Presenter jacket", [([(0, 0, 0.88), (0, 0, 1.08), (0, 0, 1.3)], [0.145, 0.13, 0.15]), ([(-0.07, 0, 0.9), (-0.09, 0, 1.28)], [0.12, 0.12]), ([(0.07, 0, 0.9), (0.09, 0, 1.28)], [0.12, 0.12]), ([(-0.17, 0, 1.4), (0.17, 0, 1.4)], [0.062, 0.062]), ([(0, 0.01, 1.4), (0, 0.01, 1.47)], [0.09, 0.055])], navy, parent=p, detail=0.012)
    kit.extrude("Shirt front", [(-0.05, 1.47), (0.05, 1.47), (0.012, 1.12), (-0.012, 1.12)], 0.03, shirt, at=(0, -0.128, 0), parent=p)
    for s in (-1, 1):
        kit.organic(f"Presenter leg {s}", [([(s * 0.085, 0, 0.92), (s * 0.1, -0.01, 0.5), (s * 0.105, 0.01, 0.09)], [0.11, 0.075, 0.056])], trouser, parent=p, detail=0.012)
        kit.organic(f"Presenter shoe {s}", [([(s * 0.105, 0.03, 0.045), (s * 0.115, -0.15, 0.035)], [0.05, 0.036])], dark, parent=p, detail=0.009)
    face = head("Presenter", p, skins[2], hairs[0], "short", (0, 0, 1.5))
    for s in (-1, 1):
        kit.sphere(f"Presenter eye {s}", 0.012, eye, at=(s * 0.034, -0.083, 0.163), parent=face)
        kit.tube(f"Presenter brow {s}", [(s * 0.016, -0.094, 0.19), (s * 0.036, -0.092, 0.197), (s * 0.056, -0.078, 0.19)], 0.0055, hairs[0], parent=face)
    kit.tube("Presenter mouth", [(-0.026, -0.082, 0.083), (0, -0.09, 0.077), (0.026, -0.082, 0.083)], 0.0065, lips, parent=face)

    def arm(word, s, shoulder, elbow):
        up = kit.group(f"Presenter {word} arm", at=(s * 0.2, 0, 1.39), parent=p)
        kit.organic(f"Presenter {word} sleeve", [([(0, 0, 0.01), (0, 0, -0.29)], [0.066, 0.05])], navy, parent=up, detail=0.01)
        low = kit.group(f"Presenter {word} elbow", at=(0, 0, -0.29), parent=up)
        kit.organic(f"Presenter {word} forearm", [([(0, 0, 0.0), (0, 0, -0.22)], [0.05, 0.038])], navy, parent=low, detail=0.01)
        kit.cylinder(f"Presenter {word} cuff", 0.034, 0.03, shirt, at=(0, 0, -0.262), parent=low)
        fingers = [([(0, 0, -0.26), (0, 0, -0.33)], [0.026, 0.032])]
        fingers += [([(0, 0.024 - 0.016 * k, -0.34), (0, 0.03 - 0.02 * k, -0.42 + 0.008 * abs(k - 1.2))], [0.0115, 0.009]) for k in range(4)]
        fingers.append(([(0, -0.02, -0.29), (0, -0.062, -0.345)], [0.013, 0.01]))
        kit.organic(f"Presenter {word} hand", fingers, skins[2], parent=low, detail=0.0055, smooth=3)
        for t, a in shoulder:
            kit.key(up, t, turn=a)
        for t, a in elbow:
            kit.key(low, t, turn=a)

    # The left arm points to the slide. The right hand talks.
    arm("left", 1, ((0, (-20, -28, 0)), (0.9, (-8, -88, 0)), (2.3, (-12, -95, 0)), (3.2, (-22, -40, 0)), (4, (-24, -34, 0))), ((0, (-55, 0, 0)), (0.9, (-6, -10, 0)), (2.3, (-4, -14, 0)), (3.2, (-60, 0, 0)), (4, (-72, 0, 0))))
    arm("right", -1, ((0, (-14, 14, 0)), (1.2, (-22, 20, 0)), (2.2, (-12, 14, 0)), (3.1, (-32, 26, 0)), (4, (-20, 16, 0))), ((0, (-70, 0, 0)), (0.7, (-95, 0, 0)), (1.5, (-62, 0, 0)), (2.4, (-98, 0, 0)), (3.2, (-70, 0, 0)), (4, (-92, 0, 0))))
    for t, a in ((0, (4, 0, -6)), (0.9, (0, 0, 32)), (2.0, (0, 0, 26)), (2.8, (5, 0, -10)), (3.5, (0, 0, -18)), (4, (4, 0, -8))):
        kit.key(face, t, turn=a)

    tops = ["#b5533c", "#3f7d6e", "#d9b13b", "#7d8fb3", "#efe9dc", "#8c4a6b", "#5c7f3f", "#c9774a"]
    styles = ["short", "long", "bun", "short", "long", "short", "short", "bun"]
    seats = [(-1.9, 0.55), (-0.62, 0.7), (0.66, 0.7), (1.95, 0.55), (-2.35, -0.95), (-0.95, -0.8), (0.6, -0.8), (2.15, -0.95)]
    for i, (x, y) in enumerate(seats):
        look = math.degrees(math.atan2(-1.0 - x, 2.9 - y)) * -0.55
        c = kit.group(f"Colleague {i + 1}", at=(x, y, 0), turn=(0, 0, 180 + look))
        cloth = kit.material(f"Top {i + 1}", tops[i], rough=0.9)
        skin, hair = skins[(i * 2 + 1) % 5], hairs[(i * 3) % 5]
        kit.box(f"Chair {i + 1} seat", (0.46, 0.44, 0.045), shell, at=(0, 0.02, 0.44), bevel=0.018, parent=c)
        kit.box(f"Chair {i + 1} back", (0.44, 0.035, 0.36), shell, at=(0, 0.245, 0.73), bevel=0.015, parent=c, turn=(-7, 0, 0))
        for sx in (-1, 1):
            kit.tube(f"Chair {i + 1} side {sx}", [(sx * 0.2, -0.2, 0.0), (sx * 0.2, -0.17, 0.43), (sx * 0.2, 0.2, 0.43), (sx * 0.2, 0.245, 0.62), (sx * 0.2, 0.26, 0.8)], 0.011, steel, parent=c)
            kit.tube(f"Chair {i + 1} rear leg {sx}", [(sx * 0.2, 0.17, 0.43), (sx * 0.2, 0.25, 0.0)], 0.011, steel, parent=c)
            kit.organic(f"Colleague {i + 1} thigh {sx}", [([(sx * 0.09, 0.06, 0.55), (sx * 0.11, -0.36, 0.53), (sx * 0.11, -0.38, 0.1)], [0.095, 0.07, 0.05])], trouser, parent=c, detail=0.016)
            kit.organic(f"Colleague {i + 1} shoe {sx}", [([(sx * 0.11, -0.36, 0.045), (sx * 0.12, -0.52, 0.035)], [0.05, 0.036])], dark, parent=c, detail=0.014)
            kit.organic(f"Colleague {i + 1} upper arm {sx}", [([(sx * 0.19, 0.06, 1.0), (sx * 0.24, 0.02, 0.74), (sx * 0.12, -0.2, 0.67)], [0.062, 0.05, 0.04])], cloth, parent=c, detail=0.013)
            kit.organic(f"Colleague {i + 1} hand {sx}", [([(sx * 0.12, -0.2, 0.67), (sx * 0.07, -0.29, 0.645)], [0.032, 0.03])], skin, parent=c, detail=0.01)
        kit.organic(f"Colleague {i + 1} body", [([(0, 0.08, 0.56), (0, 0.1, 0.8), (0, 0.06, 0.95)], [0.14, 0.125, 0.13]), ([(-0.08, 0.08, 0.58), (-0.09, 0.07, 0.92)], [0.1, 0.105]), ([(0.08, 0.08, 0.58), (0.09, 0.07, 0.92)], [0.1, 0.105]), ([(-0.16, 0.06, 1.02), (0.16, 0.06, 1.02)], [0.06, 0.06]), ([(0, 0.06, 1.02), (0, 0.06, 1.08)], [0.08, 0.055])], cloth, parent=c, detail=0.014)
        h = head(f"Colleague {i + 1}", c, skin, hair, styles[i], (0, 0.05, 1.11))
        a, b = kit.random.uniform(-9, 9), kit.random.uniform(-9, 9)
        for t, z, x_ in ((0, a, 0), (1.1 + 0.1 * i % 0.7, b, 4), (2.4, a * 0.4, -3), (4, b, 2)):
            kit.key(h, t, turn=(x_, 0, z))

    kit.world("#dfe7ef", 0.35)
    kit.light("Window light", (-3.9, 0, 1.9), (0, 0.6, 1.1), 2.6, 120, "#e6f0ff")
    kit.light("Presenter light", (-0.2, 0.0, 3.0), (-1.3, 2.6, 1.3), 0.7, 60, "#fff0dc")
    kit.light("Room fill", (0.5, -4.4, 2.9), (0, 1, 1.0), 2.0, 45, "#fff4e6")
    kit.camera([(0, (1.35, -4.3, 2.05), (0.0, 2.2, 1.3)), (4, (0.75, -3.6, 1.95), (-0.1, 2.4, 1.32))], lens=30)
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
