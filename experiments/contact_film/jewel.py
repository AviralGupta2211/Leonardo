"""CONTACT. An original, serviceable machine for the photographed switch.

An axial plunger drives a slotted dial above a jewel. The alternating
bronze sectors and recessed ink register progress against the fixed bezel.
The linkage is art directed. All coordinates in mm before conversion.
"""

from math import cos, radians, sin, tau

import bpy

from . import metal
from .metal import MM, box, object_at, polar, radial, ring, sector, stone, surface, vec


def palette():
    p = {
        "case": surface("Warm cast nickel", (0.37, 0.335, 0.28), 0.92, 0.36, 0.88),
        "inside": surface("Manganese black", (0.026, 0.022, 0.016), 0.66, 0.32, 0.52),
        "spring": surface("Spring steel", (0.44, 0.49, 0.51), 1, 0.235, 0.38),
        "lip": surface("Fine cut gilding", (0.87, 0.51, 0.177), 1, 0.224, 0.44, milled=True),
        "edge": surface("Bevels", (0.92, 0.64, 0.293), 0.99, 0.168, 0.32),
        "deep": surface("Oxidised recess", (0.011, 0.008, 0.006), 0.18, 0.47, 0.36),
        "rotor": surface(
            "Brushed phosphor bronze", (0.518, 0.209, 0.063), 1, 0.286, 0.59, milled=True
        ),
        "paint": surface("Fired black enamel", (0.018, 0.032, 0.037), 0.28, 0.265, 0.12, 0.58),
        "bars": surface("Bone inlay", (0.76, 0.63, 0.38), 0.58, 0.31, 0.19),
        "board": surface("Phenolic laminate", (0.072, 0.029, 0.014), 0, 0.54, 1),
        "hot": surface("Excited lacquer", (0.58, 0.031, 0.008), 0.34, 0.27, 0.1, 0.37),
        "glass": surface("Cabochon", (0.74, 0.033, 0.009), 0.07, 0.12, 0.06, 0.62),
        "reflect": surface("Reflector", (0.97, 0.39, 0.07), 0.93, 0.136, 0.31),
    }
    gem = p["glass"].node_tree.nodes["Principled BSDF"]
    gem.inputs["Transmission Weight"].default_value = 0.73
    gem.inputs["IOR"].default_value = 1.67
    p["hot"].node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (
        1,
        0.081,
        0.004,
        1,
    )
    return p


def actuator(p):
    fixed = object_at("Rivet | fixed housing")
    shuttle = object_at("Pushrod | vertical travel", fixed)
    wheel = object_at("Contact | commutator", fixed)
    ring(fixed, "Pressed skirt", p["rotor"], 2.99, 5, -0.17, 0.54, 0.09, n=480)
    ring(fixed, "Silhouette", p["edge"], 4.71, 5.038, 0.031, 0.094, 0.031, n=420)
    ring(fixed, "Foil", p["inside"], 4.54, 4.979, 0.369, 0.068, 0.016)
    ring(
        fixed,
        "Coining",
        p["lip"],
        4.13,
        4.947,
        0.437,
        0.478,
        0.066,
        n=1024,
        flutes=128,
        depth=0.089,
    )
    ring(fixed, "Raised lip", p["edge"], 4.235, 4.795, 0.915, 0.138, 0.056)
    ring(fixed, "Enamel seat", p["deep"], 3.81, 4.573, 0.716, 0.091, 0.012)
    ring(fixed, "Dial", p["paint"], 3.768, 4.229, 0.803, 0.204, 0.045)
    ring(fixed, "Outer stroke", p["edge"], 4.167, 4.19, 1.006, 0.016, 0.005)
    ring(fixed, "Inner stroke", p["lip"], 3.758, 3.844, 0.995, 0.037, 0.014)
    for i in range(60):
        phase = tau * i / 60
        size = (0.225, 0.057, 0.017) if i % 5 == 0 else (0.09, 0.024, 0.015)
        radius = 4.126 - size[0] / 2
        obj = box(
            fixed,
            "Index",
            p["bars"] if i % 15 else p["hot"],
            polar(radius, phase, 1.0145),
            size,
            0.0052,
        )
        obj.rotation_euler[2] = phase
    ring(fixed, "Aperture seat", p["inside"], 1.82, 3.766, -0.16, 0.603, 0.064)
    ring(fixed, "Vane track", p["spring"], 1.987, 3.701, 0.443, 0.095, 0.021)
    ring(fixed, "Light trap", p["deep"], 1.977, 3.715, 0.538, 0.089, 0.025)
    ring(wheel, "Annular balance", p["rotor"], 2.028, 3.69, 0.641, 0.096, 0.020)
    for k in range(9):
        a = tau * k / 9
        sector(
            wheel,
            "Recess",
            p["inside"],
            a + 0.015,
            a + 0.674,
            2.152,
            3.578,
            0.737,
            0.769,
            0.011,
            0.234,
        )
        sector(
            wheel,
            "Brass wing",
            p["lip"] if k % 3 == 0 else p["case"],
            a + 0.027,
            a + 0.607,
            2.184,
            3.555,
            0.769,
            0.914,
            0.025,
            0.238,
        )
        sector(
            wheel,
            "Copper land",
            p["edge"],
            a + 0.051,
            a + 0.101,
            2.26,
            3.484,
            0.914,
            0.938,
            0.009,
            0.237,
        )
        sector(
            wheel,
            "Scribe",
            p["inside"],
            a + 0.155,
            a + 0.174,
            2.25,
            3.487,
            0.914,
            0.922,
            0.002,
            0.237,
        )
        sector(
            wheel,
            "Glazed slot",
            p["hot"],
            a + 0.632,
            a + 0.657,
            2.238,
            3.492,
            0.768,
            0.811,
            0.008,
            0.234,
        )
        boss = object_at("Tension pin", wheel, xyz=polar(3.236, a + 0.563, 0.914))
        ring(boss, "Setting", p["inside"], 0.02, 0.172, 0, 0.039, 0.012, n=40)
        ring(boss, "Fastener", p["spring"], 0.001, 0.127, 0.039, 0.036, 0.011, n=44)
        s = box(boss, "Slot", p["deep"], (0, 0, 0.075), (0.183, 0.025, 0.008), 0.003)
        s.rotation_euler.z = a * 3 + 0.14
    ring(fixed, "Counterbore", p["edge"], 3.697, 3.753, 0.685, 0.249, 0.023)
    ring(fixed, "Return spring", p["rotor"], 1.26, 1.969, -0.20, 0.48, 0.04)
    ring(fixed, "Telescope sleeve", p["spring"], 1.895, 2.019, 0.15, 0.877, 0.029)
    ring(fixed, "Seal", p["deep"], 1.839, 1.895, 0.312, 0.504, 0.016)
    ring(shuttle, "Pushrod", p["lip"], 1.40, 1.814, 0.451, 0.786, 0.055)
    ring(shuttle, "Bezel", p["edge"], 1.332, 1.74, 1.234, 0.11, 0.036)
    ring(shuttle, "Furnace", p["hot"], 0.0001, 1.384, 0.78, 0.194, 0.05)
    ring(shuttle, "Spark", p["reflect"], 0.0001, 1.338, 0.979, 0.035, 0.009)
    ring(shuttle, "Filament", p["hot"], 0.669, 1.229, 1.014, 0.036, 0.013)
    radial(shuttle, "Incisions", p["lip"], 18, 0.38, 0.471, 0.04, 0.03, 1.038, 0.03, 0.006)
    stone(
        shuttle,
        "Ruby",
        p["glass"],
        [
            (1.28, 1.064),
            (1.326, 1.121),
            (1.332, 1.267),
            (1.322, 1.346),
            (1.226, 1.461),
            (1.041, 1.564),
            (0.71, 1.65),
            (0.32, 1.706),
            (0.18, 1.716),
            (0.078, 1.719),
        ],
    )
    return fixed, wheel, shuttle


def support(p):
    body = object_at("Macro | stamped carrier")
    block = box(body, "Bridge", p["case"], (0, 1, -1.29), (17.8, 17, 2.25), 0.38)
    block.rotation_euler.z = radians(-1.8)
    box(body, "Fibre", p["board"], (0, 1, -3.56), (24.8, 18.2, 2.292), 0.39)
    box(body, "Upturned leg", p["case"], (-8.11, 1, 1.22), (1.62, 16.56, 3.61), 0.29)
    other = object_at("Rear socket", body, xyz=(-0.08, 8.96, -0.164))
    ring(other, "Second collar", p["lip"], 2.198, 3.41, 0, 0.60, 0.183)
    ring(other, "Second barrel", p["inside"], 0.002, 2.198, -0.2, 0.31, 0.057)
    for x in [-6.16, 6.16]:
        for y in [-5.07, 5.32]:
            screw = object_at("Mount", body, xyz=(x, y, -0.165))
            ring(screw, "Recess", p["deep"], 0.001, 0.734, 0, 0.094, 0.037, n=80)
            ring(screw, "Countersink", p["spring"], 0.001, 0.58, 0.094, 0.16, 0.074, n=96)
            mark = box(screw, "Screwdriver", p["deep"], (0, 0, 0.256), (0.83, 0.11, 0.024), 0.011)
            mark.rotation_euler.z = x * 0.19 + y * 0.7
    for i in range(4):
        rail = box(
            body,
            "Bend",
            p["edge"] if i == 0 else p["spring"],
            (-7 + 4 * i, 11.7, -0.125),
            (1.395, 4, 0.47),
            0.18,
        )
        rail.rotation_euler.z = -0.36
    return body


def stroke(wheel, shuttle, p, frame, s, turn=1):
    wheel.rotation_euler.z = radians(-9 + (29 * s * turn))
    wheel.keyframe_insert("rotation_euler", frame=frame)
    shuttle.location.z = -0.13 * s * MM
    shuttle.keyframe_insert("location", frame=frame)
    emit = p["hot"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    emit.default_value = 0.025 + s * 4.85
    emit.keyframe_insert("default_value", frame=frame)


def assets(scene, hero):
    p = palette()
    fixed, wheel, shuttle = actuator(p)
    if hero:
        support(p)
    data = bpy.data.cameras.new("Bench telephoto")
    cam = object_at("Macro probe", data=data)
    data.clip_start = 0.0002
    data.clip_end = 3
    scene.camera = cam
    scene.world = bpy.data.worlds.new("Milk glass")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.9, 0.86, 0.79, 1)
    bg.inputs["Strength"].default_value = 0.235 if hero else 0.62
    metal.light("Book light", (-10, -7, 13), (0, 0, 0), 8, 23, 0.0056, (1, 0.87, 0.73))
    metal.light("Window", (11, 6, 6), (0, 0, 0.4), 4, 21, 0.004, (0.71, 0.86, 1))
    strip = metal.light(
        "Flag | white", (-2, 12, 10), (0, 0, 0.2), 13, 1.82, 0.0039, (1, 0.94, 0.79)
    )
    metal.light("Bounce", (9, -7, 1.8), (0, 0, 0.3), 8, 11, 0.0013, (1, 0.52, 0.29))
    return p, fixed, wheel, shuttle, cam, strip


def view(cam, at, position, roll):
    from mathutils import Quaternion

    cam.location = vec(position)
    direction = cam.location - vec(at)
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = direction.to_track_quat("Z", "Y") @ Quaternion(
        (0, 0, 1), radians(roll)
    )
    return direction.length


def hero(scene, clock, turn):
    p, _, w, s, cam, strip = assets(scene, True)
    cam.data.lens = 68
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_blades = 9
    for f, x, angle, elevation, gate, offset, action in clock:
        dist = gate * 68 / 36
        angle, elevation = map(radians, (angle, elevation))
        look = (offset, 0.14, 0.76)
        pos = (
            look[0] + dist * cos(elevation) * sin(angle),
            look[1] - dist * cos(elevation) * cos(angle),
            look[2] + dist * sin(elevation),
        )
        length = view(cam, look, pos, -13 + 16 * x)
        cam.data.dof.focus_distance = length - 0.00028 + 0.00008 * cos(x * 3.45)
        cam.data.dof.aperture_fstop = 43
        for name in ("location", "rotation_quaternion"):
            cam.keyframe_insert(name, frame=f)
        cam.data.dof.keyframe_insert("focus_distance", frame=f)
        strip.location = vec((-9 + 17 * x, 11.02, 8.37))
        strip.rotation_euler = strip.location.to_track_quat("Z", "Y").to_euler()
        for name in ("location", "rotation_euler"):
            strip.keyframe_insert(name, frame=f)
        stroke(w, s, p, f, action, turn)
    return cam
