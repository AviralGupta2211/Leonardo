import math

import bpy
from mathutils import Vector


def build(kit):
    paint = kit.material("Red paint", "red", rough=0.22, coat=1)
    black = kit.material("Black frame", "#17181a", rough=0.4, coat=0.2)
    rubber = kit.material("Rubber", "#1b1b1c", rough=0.8)
    alloy = kit.material("Alloy", "silver", rough=0.28, metal=1)
    chrome = kit.material("Chrome", "silver", rough=0.08, metal=1)
    seat_m = kit.material("Seat leather", "#2a211c", rough=0.55)
    jacket = kit.material("Leather jacket", "#2b2320", rough=0.5, coat=0.15)
    denim = kit.material("Denim", "#34496b", rough=0.9, pattern="noise", second="#2a3c59", scale=3)
    white = kit.material("Helmet white", "#f1f0ea", rough=0.15, coat=1)
    visor_m = kit.material("Visor", "#0b0d12", rough=0.05, coat=1)
    lamp_m = kit.material("Headlamp", "#fff3d6", glow=6)
    tail_m = kit.material("Tail lamp", "#ff2414", glow=3)
    road_m = kit.material("Asphalt", "#4c4c4e", rough=0.92, pattern="speckle", second="#6c6b69", scale=1.4)
    line_m = kit.material("Road paint", "#ece6d6", rough=0.8)
    sand = kit.material("Desert", "#c79a68", rough=1, pattern="noise", second="#a97a4b", scale=0.5, bump=0.4)
    rock = kit.material("Mesa rock", "#a65f3d", rough=1, pattern="noise", second="#7c4028", scale=0.06, bump=0.6)
    shrub = kit.material("Shrub", "#77794a", rough=1)
    post_m = kit.material("Marker post", "#e9e6de", rough=0.6)

    # Speed starts at 3 m/s and climbs at 4 m/s each second.
    v0, gain, r = 3.0, 4.0, 0.33
    dist = lambda t: v0 * t + 0.5 * gain * t * t
    kit.ground(sand, z=-0.03, size=1200, name="Desert floor")
    kit.box("Road", (400, 7.2, 0.06), road_m, at=(60, 0.6, -0.03))
    for i in range(46):
        kit.box(f"Lane dash {i + 1}", (2.2, 0.12, 0.012), line_m, at=(-28 + 5 * i, 0.9, 0.0))
    for y, n in ((-2.8, "near"), (4.0, "far")):
        kit.box(f"Edge line {n}", (400, 0.1, 0.012), line_m, at=(60, y, 0.0))
    for i in range(26):
        kit.box(f"Marker post {i + 1}", (0.09, 0.05, 1.0), post_m, at=(-22 + 6 * i, 5.0, 0.46), bevel=0.01)
        kit.box(f"Marker band {i + 1}", (0.094, 0.054, 0.14), paint, at=(-22 + 6 * i, 5.0, 0.82))
    rnd = kit.random
    bush = kit.organic("Shrub", [([(0, 0, 0.1), (rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), rnd.uniform(0.15, 0.4))], [0.16, 0.1]) for _ in range(9)], shrub, at=(3, 9, 0), detail=0.05, smooth=1)
    graph = bpy.context.evaluated_depsgraph_get()
    bush.data = bpy.data.meshes.new_from_object(bush.evaluated_get(graph))
    bush.modifiers.clear()
    kit.scatter("Shrubs", bush, [((rnd.uniform(-40, 120), rnd.uniform(6.5, 60), -0.08), rnd.uniform(0.6, 1.9), rnd.uniform(0, 360)) for _ in range(160)], shrub)
    for i, (x, y, w, h) in enumerate(((10, 210, 46, 34), (95, 260, 70, 48), (-75, 240, 60, 40), (190, 300, 80, 44))):
        edge = [(w / 2 * (1 + 0.16 * math.sin(3 * a) + 0.09 * math.sin(7 * a + i)) , a) for a in (2 * math.pi * k / 72 for k in range(72))]
        verts, faces, levels = [], [], ((1.7, 0), (1.12, 0.42), (1.0, 0.46), (0.95, 1.0), (0.0, 1.0))
        for s, z in levels:
            verts += [(x + s * q * math.cos(a), y + s * q * math.sin(a), h * z - 0.1) for q, a in edge]
        for lv in range(4):
            for k in range(72):
                j = (k + 1) % 72
                faces.append((72 * lv + k, 72 * lv + j, 72 * lv + 72 + j, 72 * lv + 72 + k))
        kit.mesh(f"Mesa {i + 1}", verts, faces, rock)

    # The motorcycle points along +X. The wheels sit at x = -0.72 and 0.74.
    bike = kit.group("Motorcycle")
    lean = kit.group("Chassis", parent=bike)
    axles = {"Rear wheel": (-0.72, 0, r), "Front wheel": (0.74, 0, r)}
    for name, at in axles.items():
        wheel = kit.group(name, at=at, parent=bike)
        wide = 0.075 if name.startswith("Rear") else 0.058
        kit.ring(f"{name[:-6]} tyre", r - wide, wide, rubber, turn=(90, 0, 0), parent=wheel)
        rim = [(0.215, -0.05), (0.262, -0.055), (0.268, 0), (0.262, 0.055), (0.215, 0.05), (0.225, 0), (0.215, -0.05)]
        kit.lathe(f"{name[:-6]} rim", rim, alloy, turn=(90, 0, 0), parent=wheel)
        kit.cylinder(f"{name[:-6]} hub", 0.05, 0.13, alloy, turn=(90, 0, 0), parent=wheel, bevel=0.008)
        for k in range(5):
            a = 72 * k
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            kit.box(f"{name[:-6]} spoke {k + 1}", (0.2, 0.028, 0.034), alloy, at=(0.132 * c, 0, 0.132 * s), turn=(0, -a, 0), bevel=0.006, parent=wheel)
        kit.lathe(f"{name[:-6]} disc", [(0.09, 0.062), (0.15, 0.062), (0.15, 0.067), (0.09, 0.067), (0.09, 0.062)], chrome, turn=(90, 0, 0), parent=wheel)
        kit.cylinder(f"{name[:-6]} disc carrier", 0.095, 0.006, black, at=(0, -0.0645, 0), turn=(90, 0, 0), parent=wheel)
        kit.follow(wheel, lambda t, p=at: p, lambda t: (0, math.degrees(dist(t) / r), 0))
        kit.cylinder(f"{name[:-6]} axle", 0.014, 0.26, chrome, at=at, turn=(90, 0, 0), parent=bike)
    part = dict(parent=lean)
    for s in (-1, 1):
        kit.tube(f"Fork leg {s}", [(0.74, s * 0.1, 0.33), (0.62, s * 0.1, 0.62), (0.47, s * 0.1, 0.98)], 0.022, chrome, **part)
        kit.tube(f"Swingarm {s}", [(-0.72, s * 0.11, 0.33), (-0.4, s * 0.12, 0.37), (-0.1, s * 0.1, 0.42)], 0.024, black, **part)
        kit.tube(f"Shock {s}", [(-0.6, s * 0.125, 0.38), (-0.44, s * 0.12, 0.76)], 0.022, chrome, **part)
        kit.tube(f"Cradle {s}", [(0.4, s * 0.03, 0.86), (0.33, s * 0.12, 0.5), (0.2, s * 0.13, 0.27), (-0.12, s * 0.13, 0.27), (-0.18, s * 0.12, 0.5), (-0.3, s * 0.1, 0.74)], 0.017, black, **part)
        kit.tube(f"Subframe {s}", [(0.3, s * 0.06, 0.82), (-0.2, s * 0.1, 0.74), (-0.55, s * 0.1, 0.78), (-0.78, s * 0.08, 0.82)], 0.015, black, **part)
        kit.tube(f"Exhaust {s}", [(0.2, s * 0.1, 0.52), (0.33, s * 0.14, 0.42), (0.24, s * 0.17, 0.27), (-0.1, s * 0.18, 0.25), (-0.4, s * 0.18, 0.28)], 0.022, chrome, **part)
        kit.tube(f"Silencer {s}", [(-0.36, s * 0.18, 0.275), (-0.45, s * 0.18, 0.285), (-0.9, s * 0.18, 0.33), (-0.98, s * 0.18, 0.338)], [0.028, 0.045, 0.045, 0.034], chrome, **part)
        kit.tube(f"Foot peg {s}", [(-0.1, s * 0.12, 0.33), (-0.1, s * 0.26, 0.33)], 0.012, black, **part)
        kit.tube(f"Handlebar {s}", [(0.44, 0, 1.04), (0.45, s * 0.12, 1.05), (0.42, s * 0.24, 1.1), (0.34, s * 0.36, 1.08)], 0.012, chrome, **part)
        kit.tube(f"Grip {s}", [(0.375, s * 0.31, 1.092), (0.31, s * 0.41, 1.07)], 0.018, rubber, **part)
        kit.tube(f"Mirror stem {s}", [(0.4, s * 0.27, 1.095), (0.42, s * 0.32, 1.22)], 0.005, chrome, **part)
        mirror = kit.sphere(f"Mirror {s}", 0.05, chrome, at=(0.42, s * 0.325, 1.25), **part)
        mirror.scale = (0.3, 1, 0.75)
    for z in (0.86, 1.0):
        kit.box(f"Triple clamp {z}", (0.07, 0.26, 0.03), alloy, at=(0.465 + (0.98 - z) * 0.42, 0, z), bevel=0.008, **part)
    kit.tube("Steering head", [(0.52, 0, 0.84), (0.44, 0, 1.05)], 0.03, black, **part)
    kit.lathe("Headlamp shell", [(0, -0.12), (0.05, -0.11), (0.085, -0.05), (0.095, 0.02), (0.095, 0.03), (0, 0.03)], black, at=(0.62, 0, 0.93), turn=(0, 90, 0), **part)
    kit.lathe("Headlamp glass", [(0, 0.05), (0.05, 0.045), (0.086, 0.028), (0, 0.02)], lamp_m, at=(0.62, 0, 0.93), turn=(0, 90, 0), **part)
    kit.tube("Headlamp stay", [(0.5, 0, 0.92), (0.6, 0, 0.92)], 0.03, black, **part)
    kit.box("Crankcase", (0.42, 0.24, 0.2), alloy, at=(0.02, 0, 0.37), bevel=0.04, **part)
    kit.cylinder("Clutch cover", 0.085, 0.3, alloy, at=(-0.05, 0, 0.38), turn=(90, 0, 0), bevel=0.012, **part)
    for tilt, x in ((28, 0.12), (-22, -0.06)):
        lean_r = math.radians(tilt)
        up = Vector((math.sin(lean_r), 0, math.cos(lean_r)))
        for k in range(8):
            p = Vector((x, 0, 0.45)) + up * (0.028 * k)
            kit.box(f"Fin {x} {k + 1}", (0.17 if k < 7 else 0.13, 0.19, 0.016), alloy, at=p, turn=(0, tilt, 0), bevel=0.004, **part)
        core = Vector((x, 0, 0.45)) + up * 0.09
        kit.cylinder(f"Cylinder {x}", 0.06, 0.24, black, at=core, turn=(0, tilt, 0), **part)
    kit.organic("Tank", [([(-0.08, 0, 0.83), (0.1, 0, 0.87), (0.32, 0, 0.9)], [0.085, 0.13, 0.115]), ([(0.02, -0.06, 0.84), (0.3, -0.07, 0.87)], [0.09, 0.105]), ([(0.02, 0.06, 0.84), (0.3, 0.07, 0.87)], [0.09, 0.105])], paint, detail=0.012, smooth=12, **part)
    kit.cylinder("Fuel cap", 0.03, 0.03, chrome, at=(0.22, 0, 1.01), bevel=0.006, **part)
    kit.organic("Seat", [([(-0.1, 0, 0.8), (-0.35, 0, 0.785), (-0.62, 0, 0.83)], [0.075, 0.09, 0.075]), ([(-0.3, -0.06, 0.785), (-0.6, -0.05, 0.82)], [0.075, 0.06]), ([(-0.3, 0.06, 0.785), (-0.6, 0.05, 0.82)], [0.075, 0.06])], seat_m, detail=0.012, **part)
    for name, center, radius, a0, a1, w in (("Rear fender", (-0.72, r), 0.385, 20, 150, 0.095), ("Front fender", (0.74, r), 0.365, 45, 150, 0.07)):
        verts, faces, n = [], [], 28
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            for y, d in ((-1, -0.03), (-0.7, 0.008), (0, 0.018), (0.7, 0.008), (1, -0.03)):
                q = radius + d
                verts.append((center[0] + q * math.cos(a), y * w, center[1] + q * math.sin(a)))
        faces = [(5 * i + j, 5 * i + j + 1, 5 * i + 6 + j, 5 * i + 5 + j) for i in range(n) for j in range(4)]
        fender = kit.mesh(name, verts, faces, paint, smooth=True, **part)
        skin = fender.modifiers.new("Thickness", "SOLIDIFY")
        skin.thickness = 0.006
    for s in (-1, 1):
        kit.tube(f"Fender stay {s}", [(0.66, s * 0.1, 0.52), (0.62, s * 0.066, 0.68)], 0.008, chrome, **part)
        kit.tube(f"Rear fender stay {s}", [(-0.6, s * 0.1, 0.78), (-0.66, s * 0.09, 0.70)], 0.01, black, **part)
    kit.box("Tail lamp", (0.05, 0.1, 0.06), tail_m, at=(-0.83, 0, 0.8), bevel=0.012, **part)
    kit.tube("Tail bracket", [(-0.6, 0, 0.8), (-0.82, 0, 0.8)], 0.02, black, **part)

    rider = kit.group("Rider", parent=lean)
    body = dict(parent=rider)
    kit.organic("Rider torso", [([(-0.3, 0, 0.93), (-0.2, 0, 1.18), (-0.04, 0, 1.4)], [0.155, 0.16, 0.165]), ([(-0.05, -0.15, 1.4), (-0.05, 0.15, 1.4)], [0.095, 0.095]), ([(-0.03, 0, 1.45), (0.03, 0, 1.55)], [0.09, 0.07])], jacket, detail=0.016, **body)
    for s in (-1, 1):
        kit.organic(f"Rider arm {s}", [([(-0.05, s * 0.18, 1.4), (0.1, s * 0.31, 1.2), (0.31, s * 0.36, 1.11)], [0.085, 0.058, 0.043])], jacket, detail=0.012, **body)
        kit.organic(f"Rider glove {s}", [([(0.3, s * 0.36, 1.105), (0.37, s * 0.355, 1.09), (0.39, s * 0.36, 1.05)], [0.045, 0.048, 0.035])], black, detail=0.01, **body)
        kit.organic(f"Rider thigh {s}", [([(-0.3, s * 0.09, 0.92), (0.1, s * 0.2, 0.86), (0.14, s * 0.21, 0.82)], [0.125, 0.085, 0.075]), ([(0.14, s * 0.21, 0.82), (-0.02, s * 0.22, 0.56), (-0.1, s * 0.215, 0.43)], [0.075, 0.062, 0.05])], denim, detail=0.014, **body)
        kit.organic(f"Rider boot {s}", [([(-0.1, s * 0.215, 0.48), (-0.12, s * 0.215, 0.38), (0.06, s * 0.225, 0.37)], [0.062, 0.05, 0.042])], black, detail=0.012, **body)
    kit.sphere("Helmet", 0.145, white, at=(0.07, 0, 1.68), **body)
    kit.organic("Helmet chin", [([(0.12, -0.075, 1.6), (0.195, 0, 1.592), (0.12, 0.075, 1.6)], [0.045, 0.042, 0.045])], white, detail=0.008, **body)
    stripe = kit.ring("Helmet stripe", 0.1455, 0.004, paint, at=(0.07, 0, 1.68), turn=(90, 0, 0), **body)
    stripe.scale = (1, 1, 6)
    verts, faces = [], []
    for i in range(17):
        for j in range(9):
            a, b = math.radians(-72 + 9 * i), math.radians(-24 + 6 * j)
            verts.append((0.07 + 0.151 * math.cos(b) * math.cos(a), 0.151 * math.cos(b) * math.sin(a), 1.675 + 0.151 * math.sin(b)))
    faces = [(9 * i + j, 9 * i + 9 + j, 9 * i + 10 + j, 9 * i + j + 1) for i in range(16) for j in range(8)]
    glass = kit.mesh("Helmet visor", verts, faces, visor_m, smooth=True, **body)
    skin = glass.modifiers.new("Thickness", "SOLIDIFY")
    skin.thickness, skin.offset = 0.012, 0

    kit.follow(bike, lambda t: (dist(t), 0, 0))
    # The nose lifts a little as the throttle opens.
    for t, a in ((0, 0), (0.6, -1.6), (1.4, -0.9), (4, -1.2)):
        kit.key(lean, t, turn=(0, a, 0))

    world = kit.sky(elevation=14, rotation=200, strength=0.17)
    for node in world.node_tree.nodes:
        if node.type == "TEX_SKY":
            node.sun_disc = False
    kit.light("Sun", (-3, -7, 4), (0, 0, 0), 1.0, 4.0, "#ffd9a6", kind="SUN")
    # A chase car that falls slightly behind as the motorcycle pulls away.
    camera = kit.camera([(0, (2.1, -4.9, 0.95), (0, 0, 0.86))], lens=42)
    for f in range(kit.frames):
        t = f / kit.fps
        x = dist(t) - 0.055 * t * t
        eye, look = Vector((x + 2.1 - 0.3 * t, -4.9 - 0.12 * t, 0.95)), Vector((x + 0.02 + 0.04 * t, 0, 0.86))
        camera.location, camera.rotation_euler = eye, (look - eye).to_track_quat("-Z", "Y").to_euler()
        camera.keyframe_insert("location", frame=f + 1)
        camera.keyframe_insert("rotation_euler", frame=f + 1)
    # Blur samples between and past the keys, so every track must run straight through them.
    for obj in bpy.context.scene.objects:
        if obj.animation_data and obj.animation_data.action and obj != lean:
            for track in obj.animation_data.action.fcurves:
                track.extrapolation = "LINEAR"
                for point in track.keyframe_points:
                    point.interpolation = "LINEAR"
    bpy.context.scene.render.use_motion_blur = True
    bpy.context.scene.render.motion_blur_shutter = 0.5
    bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
