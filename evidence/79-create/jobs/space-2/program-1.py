import math

import bpy


def brick(kit):
    m = kit.material("Brick wall", "#8d4a38", rough=0.9)
    nodes, link = m.node_tree.nodes, m.node_tree.links.new
    coords, mapping, tex = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeMapping"), nodes.new("ShaderNodeTexBrick")
    mapping.inputs["Rotation"].default_value = (math.radians(90), 0, 0)
    link(coords.outputs["Object"], mapping.inputs["Vector"])
    link(mapping.outputs[0], tex.inputs["Vector"])
    for name, value in (("Color1", "#8a4635"), ("Color2", "#a2604a"), ("Mortar", "#b9aa9c")):
        tex.inputs[name].default_value = (*kit.rgb(value), 1)
    tex.inputs["Scale"].default_value = 3.6
    tex.inputs["Mortar Size"].default_value = 0.012
    link(tex.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.invert = True
    bump.inputs["Distance"].default_value = 0.01
    link(tex.outputs["Fac"], bump.inputs["Height"])
    link(bump.outputs[0], nodes["Principled BSDF"].inputs["Normal"])
    return m


def visor(kit, name, radius, depth, material, at, parent):
    """An open hood: a sleeve that covers the top and sides of a lens."""
    verts, faces, n = [], [], 40
    for i in range(n + 1):
        a = math.radians(-35 + 250 * i / n)
        reach = depth * (0.55 + 0.45 * max(0, math.sin(a)))
        for r, y in ((radius, 0.02), (radius, -reach), (radius + 0.007, -reach), (radius + 0.007, 0.02)):
            verts.append((r * math.cos(a), y, r * math.sin(a)))
    for i in range(n):
        for j in range(4):
            k = (j + 1) % 4
            faces.append((4 * i + j, 4 * i + k, 4 * i + 4 + k, 4 * i + 4 + j))
    faces += [(0, 1, 2, 3), (4 * n + 3, 4 * n + 2, 4 * n + 1, 4 * n)]
    return kit.mesh(name, verts, faces, material, at=at, parent=parent)


def build(kit):
    paving = kit.material("Paving", "#8f8c86", rough=0.9, pattern="speckle", second="#6f6c67", scale=1.2)
    asphalt = kit.material("Asphalt", "#3a3b3e", rough=0.95, pattern="speckle", second="#59595c", scale=1.5)
    stone = kit.material("Curb stone", "#b3afa6", rough=0.85)
    steel = kit.material("Painted steel", "#2f3a36", rough=0.45, coat=0.3)
    shell = kit.material("Signal housing", "#1d2220", rough=0.4, coat=0.4)
    paint = kit.material("Hydrant paint", "red", rough=0.32, coat=0.6)
    metal = kit.material("Worn steel", "silver", rough=0.4, metal=1)
    kit.ground(paving, name="Pavement")
    kit.box("Curb", (14, 0.18, 0.05), stone, at=(0, -1.25, 0.0), bevel=0.015)
    kit.box("Road", (30, 6, 0.02), asphalt, at=(0, -4.3, 0.0))
    kit.box("Wall", (14, 0.3, 6), brick(kit), at=(0, 1.75, 2.98))
    kit.box("Wall base", (14, 0.36, 0.35), stone, at=(0, 1.73, 0.17), bevel=0.02)

    light = kit.group("Traffic light", at=(-0.72, 0, 0))
    kit.cylinder("Pole", 0.055, 1.62, steel, at=(0, 0.05, 0.81), parent=light)
    kit.lathe("Pole base", [(0, 0), (0.17, 0), (0.17, 0.05), (0.13, 0.08), (0.1, 0.3), (0.06, 0.36), (0, 0.36)], steel, at=(0, 0.05, 0), parent=light)
    for i in range(4):
        a = math.radians(45 + 90 * i)
        kit.cylinder(f"Anchor bolt {i + 1}", 0.014, 0.03, metal, at=(0.147 * math.cos(a), 0.05 + 0.147 * math.sin(a), 0.062), parent=light, sides=6)
    kit.box("Housing", (0.36, 0.22, 0.98), shell, at=(0, 0, 2.08), bevel=0.035, parent=light)
    kit.box("Backboard", (0.52, 0.02, 1.14), shell, at=(0, 0.09, 2.08), bevel=0.008, parent=light)
    kit.lathe("Cap", [(0, 0.06), (0.05, 0.055), (0.08, 0.02), (0.08, 0), (0, 0)], shell, at=(0, 0, 2.565), parent=light)
    lamps = (("Red lens", "red", 2.38), ("Amber lens", "yellow", 2.08), ("Green lens", "green", 1.78))
    glow = {"Green lens": ((0, 5), (1.3, 5), (1.38, 0.12)), "Amber lens": ((0, 0.1), (1.3, 0.1), (1.38, 4), (2.5, 4), (2.58, 0.1)), "Red lens": ((0, 0.12), (2.5, 0.12), (2.58, 7), (4, 7))}
    for name, color, z in lamps:
        glass = kit.material(name + " glass", color, rough=0.2, coat=1, glow=0.1)
        strength = glass.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
        for t, v in glow[name]:
            kit.value(strength, "default_value", t, v, ease="LINEAR")
        kit.lathe(name, [(0, 0.03), (0.05, 0.028), (0.09, 0.019), (0.118, 0), (0.118, -0.03), (0, -0.03)], glass, at=(0, -0.115, z), turn=(90, 0, 0), parent=light)
        kit.ring(name.split()[0] + " bezel", 0.123, 0.01, shell, at=(0, -0.112, z), turn=(90, 0, 0), parent=light)
        visor(kit, name.split()[0] + " visor", 0.131, 0.21, shell, (0, -0.11, z), light)

    hydrant = kit.group("Fire hydrant", at=(0.72, -0.1, 0))
    body = [(0, 0), (0.2, 0), (0.2, 0.035), (0.145, 0.04), (0.14, 0.09), (0.125, 0.1), (0.125, 0.52), (0.135, 0.54), (0.17, 0.55), (0.17, 0.585), (0.165, 0.59), (0.17, 0.595), (0.17, 0.63), (0.145, 0.64)]
    dome = [(0.14 * math.cos(q), 0.64 + 0.16 * math.sin(q)) for q in (math.radians(9 * i) for i in range(1, 9))]
    kit.lathe("Hydrant body", [*body, *dome, (0.045, 0.795), (0.045, 0.82), (0, 0.82)], paint, parent=hydrant)
    kit.cylinder("Top nut", 0.03, 0.06, metal, at=(0, 0, 0.845), sides=5, parent=hydrant)
    for ring, r, z in (("Flange", 0.15, 0.638), ("Foot", 0.172, 0.042)):
        for i in range(8):
            a = 2 * math.pi * (i + 0.5) / 8
            kit.cylinder(f"{ring} bolt {i + 1}", 0.013, 0.022, metal, at=(r * math.cos(a), r * math.sin(a), z), sides=6, parent=hydrant)
    cap = [(0, 0), (0.06, 0), (0.06, 0.05), (0.082, 0.055), (0.082, 0.1), (0.07, 0.115), (0.025, 0.12), (0.025, 0.15), (0, 0.15)]
    kit.lathe("Left outlet", cap, paint, at=(-0.115, 0, 0.42), turn=(0, -90, 0), parent=hydrant)
    kit.lathe("Right outlet", cap, paint, at=(0.115, 0, 0.42), turn=(0, 90, 0), parent=hydrant)
    kit.lathe("Front outlet", [(r * 1.3, z) for r, z in cap], paint, at=(0, -0.11, 0.38), turn=(90, 0, 0), parent=hydrant)
    for s in (-1, 1):
        links = [(s * 0.2, -0.07, 0.4), (s * 0.19, -0.11, 0.3), (s * 0.15, -0.14, 0.25), (s * 0.1, -0.15, 0.27), (s * 0.08, -0.16, 0.33)]
        kit.tube(f"Chain {s}", links, 0.007, metal, parent=hydrant)

    kit.world("#7f93b8", 0.45)
    kit.light("Evening key", (-4.5, -5, 5), (0, 0, 1.1), 2.0, 620, "#ffe2bd")
    kit.light("Sky fill", (4, -5, 4), (0, 0, 1), 5, 240, "#c5d6ff")
    kit.camera([(0, (0, -6.6, 1.38), (0, 0, 1.3))], lens=68)
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
