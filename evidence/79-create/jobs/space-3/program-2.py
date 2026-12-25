import math

import bpy


def build(kit):
    steel = kit.material("Brushed steel", "#b9bcc0", rough=0.32, metal=1, pattern="brushed", second="#a3a6ab", scale=2, bump=0.03)
    dark = kit.material("Black enamel", "#141517", rough=0.25, coat=0.6)
    glass = kit.material("Smoked glass", "#c9c4bd", rough=0.03, glass=1)
    bars = kit.material("Chrome", "silver", rough=0.12, metal=1)
    wood = kit.material("Oak front", "#c69a68", rough=0.5, pattern="wood", second="#a97c4c", scale=1.4, bump=0.05)
    wall = kit.material("Painted wall", "#dfe3dd", rough=0.9)
    tile = kit.material("Floor stone", "#a7a199", rough=0.6, pattern="noise", second="#969087", scale=2, bump=0.03)
    crust = kit.material("Bread crust", "#b06a2c", rough=0.75, pattern="noise", second="#7c431a", scale=4, bump=0.5)
    kit.ground(tile, name="Floor")
    kit.box("Wall", (8, 0.1, 4), wall, at=(0, 0.42, 1.98))

    # A built-in tower: drawer, microwave, oven, cupboard.
    for s in (-1, 1):
        kit.box(f"Tower side {s}", (0.03, 0.66, 2.0), wood, at=(s * 0.326, 0.04, 1.0), bevel=0.003)
    kit.box("Plinth", (0.63, 0.56, 0.09), dark, at=(0, 0.06, 0.045))
    kit.box("Drawer", (0.625, 0.6, 0.36), wood, at=(0, 0.03, 0.27), bevel=0.004)
    kit.box("Drawer pull", (0.22, 0.03, 0.014), bars, at=(0, -0.28, 0.37), bevel=0.004)
    kit.box("Cupboard", (0.625, 0.6, 0.5), wood, at=(0, 0.03, 1.74), bevel=0.004)
    kit.box("Cupboard pull", (0.22, 0.03, 0.014), bars, at=(0, -0.28, 1.56), bevel=0.004)

    def display(name, parent, at, words):
        kit.box(name + " screen", (0.1, 0.006, 0.034), dark, at=at, parent=parent, bevel=0.001)
        led = kit.material(name + " digits", "#8fe9ff", glow=3)
        digits = kit.text(name + " time", words, 0.028, 0.002, led, at=(at[0], at[1] - 0.0035, at[2]))
        digits.parent = parent

    micro = kit.group("Microwave", at=(0, 0, 0.45))
    kit.box("Microwave case", (0.622, 0.54, 0.39), steel, at=(0, 0.02, 0.195), bevel=0.004, parent=micro)
    door = kit.group("Microwave door", parent=micro)
    kit.box("Microwave door panel", (0.45, 0.035, 0.36), steel, at=(-0.075, -0.265, 0.195), bevel=0.006, parent=door)
    kit.box("Microwave window", (0.34, 0.008, 0.24), dark, at=(-0.095, -0.284, 0.195), bevel=0.003, parent=door)
    mesh_dot = kit.material("Window mesh", "#3b3d42", rough=0.5, metal=0.6)
    for i in range(13):
        kit.box(f"Window line {i + 1}", (0.29, 0.002, 0.0022), mesh_dot, at=(-0.095, -0.2885, 0.105 + 0.015 * i), parent=door)
    kit.cylinder("Microwave handle", 0.009, 0.3, bars, at=(0.118, -0.315, 0.195), parent=door)
    for z in (0.075, 0.315):
        kit.box(f"Microwave handle post {z}", (0.014, 0.04, 0.014), bars, at=(0.118, -0.297, z), parent=door)
    kit.box("Microwave controls", (0.125, 0.03, 0.36), dark, at=(0.222, -0.262, 0.195), bevel=0.005, parent=micro)
    display("Microwave", micro, (0.222, -0.279, 0.325), "0:45")
    key = kit.material("Keys", "#c9ccd0", rough=0.5)
    for r in range(4):
        for c in range(3):
            kit.box(f"Key {r}{c}", (0.024, 0.006, 0.018), key, at=(0.19 + 0.032 * c, -0.279, 0.265 - 0.034 * r), bevel=0.002, parent=micro)
    kit.box("Start key", (0.088, 0.006, 0.024), kit.material("Start", "green", rough=0.4), at=(0.222, -0.279, 0.09), bevel=0.002, parent=micro)

    oven = kit.group("Oven", at=(0, 0, 0.84))
    case = kit.group("Oven case", parent=oven)
    w, h = 0.622, 0.65
    for name, size, at in (
        ("Oven floor", (w, 0.54, 0.05), (0, 0.02, 0.025)),
        ("Oven roof", (w, 0.54, 0.16), (0, 0.02, h - 0.08)),
        ("Oven left wall", (0.05, 0.54, h), (-w / 2 + 0.025, 0.02, h / 2)),
        ("Oven right wall", (0.05, 0.54, h), (w / 2 - 0.025, 0.02, h / 2)),
        ("Oven back", (w, 0.03, h), (0, 0.275, h / 2)),
    ):
        kit.box(name, size, dark, at=at, parent=case)
    front = kit.group("Oven door", parent=oven)
    for name, size, at in (
        ("Door top rail", (0.612, 0.04, 0.07), (0, -0.27, 0.455)),
        ("Door bottom rail", (0.612, 0.04, 0.07), (0, -0.27, 0.045)),
        ("Door left stile", (0.07, 0.036, 0.36), (-0.271, -0.27, 0.25)),
        ("Door right stile", (0.07, 0.036, 0.36), (0.271, -0.27, 0.25)),
    ):
        kit.box(name, size, steel, at=at, bevel=0.003, parent=front)
    kit.box("Oven window", (0.48, 0.01, 0.35), glass, at=(0, -0.268, 0.25), parent=front)
    kit.cylinder("Oven handle", 0.011, 0.5, bars, at=(0, -0.33, 0.455), turn=(0, 90, 0), parent=front)
    for x in (-0.22, 0.22):
        kit.box(f"Oven handle post {x}", (0.018, 0.05, 0.018), bars, at=(x, -0.308, 0.455), parent=front)
    kit.box("Oven controls", (0.622, 0.035, 0.145), steel, at=(0, -0.265, 0.572), bevel=0.004, parent=oven)
    display("Oven", oven, (0, -0.285, 0.572), "200")
    for i, x in enumerate((-0.23, -0.14, 0.14, 0.23)):
        kit.lathe(f"Knob {i + 1}", [(0, 0), (0.03, 0), (0.028, 0.006), (0.022, 0.008), (0.02, 0.032), (0, 0.034)], bars, at=(x, -0.281, 0.572), turn=(90, 0, 0), parent=oven)
        kit.box(f"Knob mark {i + 1}", (0.003, 0.004, 0.016), dark, at=(x, -0.315, 0.58), parent=oven)
    for i in range(12):
        kit.cylinder(f"Rack wire {i + 1}", 0.003, 0.5, bars, at=(-0.22 + 0.04 * i, 0.0, 0.16), turn=(90, 0, 0), parent=oven)
    for y in (-0.2, 0.2):
        kit.cylinder(f"Rack bar {y}", 0.004, 0.54, bars, at=(0, y, 0.16), turn=(0, 90, 0), parent=oven)
    kit.organic("Loaf", [([(-0.12, 0, 0.225), (0.12, 0, 0.225)], [0.065, 0.065])], crust, parent=oven, detail=0.006)
    lamp = kit.light("Oven lamp", (0.12, -0.16, 1.29), (0, 0, 1), 0.03, 1.5, "#ffb56b", kind="POINT")
    for t, e in ((0, 2.5), (2, 5), (4, 3.5)):
        kit.value(lamp.data, "energy", t, e)

    kit.world("#e8edf2", 0.45)
    kit.light("Window key", (-2.6, -2.6, 2.6), (0, 0, 1.0), 1.4, 95, "#fff3e2")
    kit.light("Fill", (2.8, -2.4, 1.4), (0, 0, 1.0), 2.4, 32, "#e0e9ff")
    kit.camera([(0, (0, -3.4, 1.0), (0, 0, 0.97))], lens=50)
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
    assert math.isfinite(h)
