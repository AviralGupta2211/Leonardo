"""Build one take as an editable Blender 4.5 project.

python -m experiments.glass_continuity.scene SHOT.json TAKE.blend [--set light=dawn]
"""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

from experiments.glass_continuity import glass, look, motion

HERE = Path(__file__).resolve().parent


def load(path, changes=None):
    """Read a shot. One that names a base holds only its changes, as dotted paths."""
    path = Path(path)
    shot = json.loads(path.read_text())
    if "base" in shot:
        shot = load(path.parent / shot["base"], shot["set"])
    for name, value in (changes or {}).items():
        *parents, last = name.split(".")
        spot = shot
        for part in parents:
            spot = spot[int(part)] if isinstance(spot, list) else spot[part]
        spot[int(last) if isinstance(spot, list) else last] = value
    if isinstance(shot["light"], str):
        shot["light"] = json.loads((HERE / "lights.json").read_text())[shot["light"]]
    return shot


def changes(pairs):
    out = {}
    for pair in pairs or []:
        name, _, value = pair.partition("=")
        try:
            out[name] = json.loads(value)
        except ValueError:
            out[name] = value
    return out


class Stage:
    """Holds the scene while it is put together."""

    def __init__(self, bpy, shot):
        self.bpy, self.shot, self.scene = bpy, shot, bpy.context.scene

    def put(self, name, data, parent=None, at=(0, 0, 0)):
        obj = self.bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(obj)
        obj.parent, obj.location = parent, at
        return obj

    def key(self, owner, path, values, how="LINEAR"):
        """values: (frame, value) pairs for one property."""
        for frame, value in values:
            setattr(owner, path, value)
            owner.keyframe_insert(path, frame=frame)
        action = owner.animation_data
        for curve in action.action.layers[0].strips[0].channelbag(action.action_slot).fcurves:
            if curve.data_path == path:
                for k in curve.keyframe_points:
                    k.interpolation = how

    def every(self):
        return range(self.shot["frames"] + 2)

    def switch(self, obj, first, last):
        """Show a part only on these frames. It changes between two exposures."""
        for path in ("hide_render", "hide_viewport"):
            self.key(obj, path, [(-10, True), (first - 0.5, False), (last + 0.5, True)],
                     "CONSTANT")


def font(bpy, family):
    run = subprocess.run(["fc-match", "-f", "%{file}", family], capture_output=True, text=True,
                         check=False)
    return bpy.data.fonts.load(run.stdout) if run.returncode == 0 and run.stdout else None


def print_on(stage, name, lines, skin, ink, parent, lift, center=0.0):
    """Lines of (text, height, size, spacing, family), laid on the outer skin of the glass."""
    bpy = stage.bpy
    for i, (text, z, size, spacing, family) in enumerate(lines):
        curve = bpy.data.curves.new("line", "FONT")
        curve.body, curve.size, curve.space_character = text, size, spacing
        curve.align_x, curve.align_y, curve.resolution_u = "CENTER", "CENTER", 8
        face = font(bpy, family)
        if face:
            curve.font = face
        flat = bpy.data.objects.new("line", curve)
        stage.scene.collection.objects.link(flat)
        stage.bpy.context.view_layer.update()
        mesh = bpy.data.meshes.new_from_object(flat)
        bpy.data.objects.remove(flat)
        points = np.empty(len(mesh.vertices) * 3)
        mesh.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3)
        x = points[:, 0] - spacing * 0.0
        h = points[:, 1] + z
        y = -skin.front(x, h) - lift
        mesh.vertices.foreach_set("co", np.stack([x, y, h], 1).ravel())
        mesh.materials.clear()
        mesh.materials.append(ink)
        mesh.update()
        stage.put(f"{name} | {i + 1}", mesh, parent)


def paper(stage, name, skin, half, low, high, stock, parent, lift=0.0016):
    """A thin label that follows the glass, with rounded corners."""
    nx, nz = 72, 48
    xs, zs = np.linspace(-half, half, nx), np.linspace(low, high, nz)
    r = 0.012
    verts = []
    for z in zs:
        rim = min(z - low, high - z)
        cutin = r - np.sqrt(max(r * r - max(r - rim, 0) ** 2, 0))
        x = xs * (half - cutin) / half
        verts += [(u, v, z) for u, v in zip(x, -skin.front(x, np.full(nx, z)) - lift)]
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i)
             for j in range(nz - 1) for i in range(nx - 1)]
    mesh = stage.bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(stock)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    obj = stage.put(name, mesh, parent)
    thick = obj.modifiers.new("Thickness", "SOLIDIFY")
    thick.thickness, thick.offset = 0.0011, 1.0
    return obj


def vessel(stage, make, turner):
    """Glass, liquid and air as separate boundaries, so that every ray bends as it should."""
    shot = stage.shot
    outer, inner = make()
    level = shot["liquid"]["level"]
    low, high = glass.cut(inner, level)
    tint = shot["liquid"]["color"]
    skin = look.clear("Glass", 1.50, (0.90, 0.93, 0.92))
    cavity = look.clear("Glass to air", 1.50)
    wet = look.clear("Glass to liquid", 1.36 / 1.50, tint, shot["liquid"]["depth"], tint)
    top = look.clear("Liquid to air", 1.36, (0.98,) * 3, shot["liquid"]["depth"], tint)
    stage.put("Glass | outside", outer.mesh("Glass", [skin], close=(True, False)), turner)
    stage.put("Glass | inside", high.mesh("Inside", [cavity], close=(False, False), flip=True),
              turner)
    stage.put("Liquid", low.mesh("Liquid", [wet, top], lambda r: int(r == -2)), turner)
    return outer


def atomizer(stage, turner):
    shot = stage.shot
    skin = vessel(stage, glass.atomizer, turner)
    metal = look.brushed("Champagne metal", shot.get("metal", (0.83, 0.66, 0.46)))
    dark = look.solid("Inside of the cap", (0.02, 0.02, 0.022), 0.5)
    collar = glass.lathe(
        [(0.80, 0.03), (0.80, 0.112), (0.806, 0.118), (0.872, 0.118), (0.880, 0.110),
         (0.880, 0.07), (0.893, 0.066), (0.893, 0.03)])
    stage.put("Collar", collar.mesh("Collar", [metal]), turner)
    head = stage.put("Pump head", None, turner)
    stem = glass.lathe([(0.80, 0.030), (0.95, 0.030)])
    stage.put("Stem", stem.mesh("Stem", [look.solid("Steel", (0.7, 0.7, 0.72), 0.18, 1.0)]), head)
    button = glass.lathe(
        [(0.945, 0.03), (0.945, 0.066), (0.951, 0.072), (1.058, 0.072), (1.070, 0.064),
         (1.066, 0.045), (1.060, 0.02)])
    stage.put("Button", button.mesh("Button", [metal]), head)
    # The nozzle insert sits in the side of the button and looks where the spray goes.
    yaw = np.radians(shot["spray"]["yaw"])
    eye = glass.lathe([(0.0, 0.017), (0.010, 0.017), (0.0125, 0.014), (0.0125, 0.006),
                       (0.008, 0.004)], 48)
    plug = stage.put("Nozzle", eye.mesh("Nozzle", [look.solid("Ivory", (0.80, 0.76, 0.68), 0.35)]),
                     head, (0.066 * np.cos(yaw), 0.066 * np.sin(yaw), 1.012))
    plug.rotation_euler = (0, np.pi / 2, yaw)
    stage.key(head, "location",
              [(f, (0, 0, -shot["press"]["depth"] * motion.press(shot, f))) for f in stage.every()])
    tube = glass.lathe([(0.150, 0.004), (0.150, 0.0125), (0.80, 0.0125), (0.80, 0.004)], 32)
    stage.put("Dip tube", tube.mesh("Tube", [look.solid("Tube", (0.85, 0.85, 0.83), 0.3,
                                                       through=0.85)]), turner)

    stock = look.solid("Paper", (0.80, 0.76, 0.69), 0.62, grain=0.0004, scale=420)
    ink = look.solid("Ink", (0.022, 0.020, 0.022), 0.42)
    foil = look.solid("Foil", (0.80, 0.58, 0.34), 0.24, 1.0)
    label = stage.put("Label", None, turner)
    paper(stage, "Label | paper", skin, 0.185, 0.225, 0.475, stock, label)
    lift = 0.0030
    print_on(stage, "Label | ink", [
        ("HELD", 0.402, 0.062, 1.35, "Bitstream Charter"),
        ("BREATH", 0.342, 0.062, 1.22, "Bitstream Charter"),
        ("EAU DE PARFUM   50 ML", 0.262, 0.0165, 1.35, "Inter"),
    ], skin, ink, label, lift)
    print_on(stage, "Label | foil", [("\u2014", 0.300, 0.060, 1.0, "Inter")], skin, foil, label,
             lift)

    cap = stage.put("Cap", None)
    shell = glass.lathe(
        [(0.03, 0.02), (0.29, 0.08), (0.30, 0.118), (0.006, 0.121), (0.0, 0.124), (0.0, 0.130),
         (0.007, 0.137), (0.318, 0.137), (0.336, 0.130), (0.340, 0.118)], 160)
    # Rings one to three are the dark inside.
    stage.put("Cap | shell", shell.mesh("Cap", [metal, dark], lambda r: int(r in (-1, 0, 1, 2))),
              cap)
    # The outline starts at the inner roof, so its first ring has to sit up there.
    return cap


def carafe(stage, turner):
    skin = vessel(stage, glass.carafe, turner)
    label = stage.put("Label", None, turner)
    ink = look.solid("Enamel", (0.86, 0.85, 0.80), 0.35)
    print_on(stage, "Label | ink", [
        ("No. 2", 0.235, 0.130, 1.1, "Bitstream Charter"),
        ("COLD WATER", 0.145, 0.036, 1.3, "Inter"),
    ], skin, ink, label, 0.0014)
    ball = stage.put("Cap", None)
    r = 0.125
    t = np.linspace(-np.pi / 2 + 0.03, np.pi / 2 - 0.03, 48)
    steel = look.solid("Polished steel", (0.72, 0.73, 0.75), 0.08, 1.0)
    stage.put("Cap | ball", glass.lathe([(r + r * np.sin(a), r * np.cos(a)) for a in t], 96)
              .mesh("Ball", [steel]), ball)
    return ball


def tumbler(stage, turner):
    skin = vessel(stage, glass.tumbler, turner)
    label = stage.put("Label", None, turner)
    stock = look.solid("Dark paper", (0.035, 0.040, 0.050), 0.6, grain=0.0004, scale=420)
    ink = look.solid("Pale ink", (0.80, 0.77, 0.68), 0.45)
    paper(stage, "Label | paper", skin, 0.17, 0.27, 0.50, stock, label)
    print_on(stage, "Label | ink", [
        ("NORTH", 0.425, 0.062, 1.25, "Bitstream Charter"),
        ("CASK 17", 0.345, 0.052, 1.15, "Inter"),
    ], skin, ink, label, 0.0030)
    lid = stage.put("Cap", None)
    disc = glass.lathe([(0.0, 0.10), (0.0, 0.225), (0.008, 0.235), (0.062, 0.235), (0.072, 0.225),
                        (0.074, 0.10)], 128)
    stage.put("Cap | lid", disc.mesh("Lid", [look.brushed("Copper", (0.80, 0.42, 0.27))]), lid)
    return lid


SUBJECTS = {"atomizer": atomizer, "carafe": carafe, "tumbler": tumbler}


def doubles(stage, first, last, who="Cap"):
    """Split a part for some frames: one copy only the lens sees, one only the light sees."""
    empty = stage.bpy.data.objects[who]
    pairs = []
    for part in [o for o in stage.scene.objects if o.parent == empty and o.type == "MESH"]:
        lens, light = (stage.put(f"{part.name} | {n}", part.data, empty) for n in ("lens", "light"))
        for ray in ("diffuse", "glossy", "transmission", "shadow", "volume_scatter"):
            setattr(lens, "visible_" + ray, False)
        light.visible_camera = False
        for copy in (lens, light):
            stage.switch(copy, first, last)
        for path in ("hide_render", "hide_viewport"):
            stage.key(part, path, [(-10, False), (first - 0.5, True), (last + 0.5, False)],
                      "CONSTANT")
        pairs.append((lens, light))
    return empty, pairs


def held(stage, parts, frame, name):
    """Leave parts where their owner was at an earlier frame."""
    at, tilt = motion.traveller(stage.shot, frame)
    pin = stage.put(name, None, None, tuple(at))
    pin.rotation_euler = (tilt * 0.8, -tilt * 0.6, 0)
    for part in parts:
        part.parent = pin


def old_mirror(stage, fault, name):
    """The part has moved on, its reflection and shadow have not."""
    _, pairs = doubles(stage, fault["from"], fault["to"])
    held(stage, [light for _, light in pairs], fault["pose"], name)


def no_contact(stage, fault, name):
    """The part stands on the table without touching it with any light or shade."""
    _, pairs = doubles(stage, fault["from"], fault["to"])
    for _, light in pairs:
        stage.bpy.data.objects.remove(light)


def ghost(stage, fault, name):
    """Glass still shows a part that is no longer behind it."""
    empty = stage.bpy.data.objects["Cap"]
    copies = []
    for part in [o for o in stage.scene.objects if o.parent == empty and o.type == "MESH"]:
        copy = stage.put(f"{name} | {part.name}", part.data)
        for ray in ("camera", "diffuse", "glossy", "shadow", "volume_scatter"):
            setattr(copy, "visible_" + ray, False)
        stage.switch(copy, fault["from"], fault["to"])
        copies.append(copy)
    pin = stage.put(name, None, None, fault["at"])
    for copy in copies:
        copy.parent = pin


def lamp_named(stage, name):
    """A lamp can share its name with a part. Blender then adds a number to it."""
    return next(o.data for o in stage.scene.objects
                if o.type == "LIGHT" and o.name.split(".")[0] == name)


def pop(stage, fault, name):
    """One frame with another lamp level or another turn of the glass."""
    f, objects = fault["from"], stage.bpy.data.objects
    if fault["what"] == "turn":
        turner = objects["Turntable"]
        turner.rotation_euler.z = motion.turn(stage.shot, f) + np.radians(fault["amount"])
        turner.keyframe_insert("rotation_euler", frame=f)
        for d in (-0.4, 0.4):
            turner.keyframe_insert("rotation_euler", frame=f + d)
        for d in (-0.6, 0.6):
            turner.rotation_euler.z = motion.turn(stage.shot, f + d)
            turner.keyframe_insert("rotation_euler", frame=f + d)
    else:
        lamp = lamp_named(stage, fault["what"])
        now = lamp.energy
        stage.key(lamp, "energy", [(f - 0.5, now * fault["amount"]), (f + 0.5, now)], "CONSTANT")


def slip(stage, fault, name):
    """The label glides on the glass and stays where it stopped, or comes back."""
    label = stage.bpy.data.objects["Label"]
    a, b, d = fault["from"], fault["to"], np.array(fault["by"], float)
    keys = [[a, [0, 0, 0]], [a + fault["ease"], d]]
    keys += [[b - fault["ease"], d], [b, [0, 0, 0]]]
    stage.key(label, "location", [(f, tuple(motion.keyed(keys, f))) for f in stage.every()])


def dim(stage, fault, name):
    """A lamp goes down and comes up again, on purpose."""
    lamp = lamp_named(stage, fault["lamp"])
    a, b, now = fault["from"], fault["to"], lamp.energy
    keys = [[a, [1]], [a + fault["ease"], [fault["amount"]]],
            [b - fault["ease"], [fault["amount"]]], [b, [1]]]
    stage.key(lamp, "energy", [(f, now * float(motion.keyed(keys, f)[0])) for f in stage.every()])


def sweep(stage, fault, name):
    """A quick extra blade of light. Its reflections run over glass and metal."""
    from mathutils import Vector

    blade = stage.shot["light"]["blade"]
    lamp = look.panel(name, fault["path"][0], blade["target"], fault["power"], blade["size"],
                      blade["color"], 0.6)
    keys = [[fault["from"], fault["path"][0]], [fault["to"], fault["path"][1]]]
    old = None
    for f in stage.every():
        lamp.location = at = Vector(motion.keyed(keys, f))
        old = lamp.rotation_euler = look.aim(at, Vector(blade["target"]), old)
        lamp.keyframe_insert("location", frame=f)
        lamp.keyframe_insert("rotation_euler", frame=f)
    # It comes up and goes down over four frames. A lamp that jumps on is a fault, not a sweep.
    a, b = fault["from"], fault["to"]
    for f, power in ((a - 1, 0), (a + 4, fault["power"]), (b - 4, fault["power"]), (b + 1, 0)):
        lamp.data.energy = power
        lamp.data.keyframe_insert("energy", frame=f)
    stage.switch(lamp, fault["from"], fault["to"])


def bar(stage, fault, name):
    """A dark rod passes close to the lens."""
    rod = glass.lathe([(-3, 0.01), (-3, 0.09), (3, 0.09), (3, 0.01)], 48)
    rod = stage.put(name, rod.mesh(name, [look.brushed(name, (0.3, 0.3, 0.32))]))
    a, b = fault["from"], fault["to"]
    for f in stage.every():
        t = (f - a) / (b - a)
        rod.location = np.array(fault["path"][0]) * (1 - t) + np.array(fault["path"][1]) * t
        rod.keyframe_insert("location", frame=f)
    stage.switch(rod, a, b)


def nudge(stage, fault, name):
    """The camera makes an extra quick move and returns."""
    eye = stage.bpy.data.objects["Camera"]
    a, b = fault["from"], fault["to"]
    keys = [[a, [0]], [(a + b) / 2, [1]], [b, [0]]]
    for f in stage.every():
        push = float(motion.keyed(keys, f)[0])
        if push:
            stage.scene.frame_set(f)
            eye.location = np.array(eye.location) + push * np.array(fault["by"])
            eye.keyframe_insert("location", frame=f)


FAULTS = {"dim": dim, "sweep": sweep, "bar": bar, "nudge": nudge,
          "reflection": old_mirror, "contact": no_contact, "ghost": ghost, "pop": pop,
          "slip": slip}


def build(bpy, shot, spray_dir=None):
    from mathutils import Euler, Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    stage = Stage(bpy, shot)
    scene, light = stage.scene, shot["light"]
    scene.frame_start, scene.frame_end = 1, shot["frames"]
    scene.render.fps = shot["fps"]

    scene.world = bpy.data.worlds.new("Room")
    n = look.Nodes(scene.world)
    n.out(n.add("ShaderNodeBackground", Color=light["world"]), kind="ShaderNodeOutputWorld")
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
    table = bpy.context.object
    table.name = "Table"
    table.data.materials.append(look.stone("Stone", light["table"]["color"],
                                           light["table"]["rough"]))
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 5.5, 3), rotation=(np.pi / 2, 0, 0))
    wall = bpy.context.object
    wall.name, wall.scale = "Wall", (40, 14, 1)
    wall.data.materials.append(look.glow("Wall glow", light["wall"]))
    wall.visible_diffuse = wall.visible_shadow = False

    turner = stage.put("Turntable", None)
    stage.key(turner, "rotation_euler",
              [(f, (0, 0, motion.turn(shot, f))) for f in stage.every()])
    cap = SUBJECTS[shot["subject"]](stage, turner)
    track = []
    for f in stage.every():
        at, tilt = motion.traveller(shot, f)
        track.append((f, tuple(at), (tilt * 0.8, -tilt * 0.6, 0)))
    stage.key(cap, "location", [(f, at) for f, at, _ in track])
    stage.key(cap, "rotation_euler", [(f, r) for f, _, r in track])

    if "card" in light:
        # A warm reflector behind the bottle that only rays through the glass can see. An old
        # trick of the trade: the liquid glows and the room stays dark.
        card = light["card"]
        bpy.ops.mesh.primitive_plane_add(size=1, location=card["at"],
                                         rotation=(np.pi / 2, 0, 0))
        board = bpy.context.object
        board.name, board.scale = "Card", (*card["size"], 1)
        board.data.materials.append(look.reflector("Card", card))
        for ray in ("camera", "diffuse", "glossy", "shadow", "volume_scatter"):
            setattr(board, "visible_" + ray, False)
    for box in light["boxes"]:
        look.panel(**box)
    blade = light["blade"]
    lamp = look.panel("Blade", blade["keys"][0][1], blade["target"], blade["power"], blade["size"],
                      blade["color"], 0.6)
    places, turns = [], []
    for f in stage.every():
        at = Vector(motion.keyed(blade["keys"], f))
        places.append((f, at))
        turns.append((f, look.aim(at, Vector(blade["target"]), turns[-1][1] if turns else None)))
    stage.key(lamp, "location", places)
    stage.key(lamp, "rotation_euler", turns)

    camera(stage, Vector, Euler)
    for number, fault in enumerate(shot["faults"]):
        FAULTS[fault["kind"]](stage, fault, f"Fault {number}")
    if spray_dir and "spray" in shot:
        spray(stage, Path(spray_dir))
    settings(scene, shot)
    scene["leo_shot"] = json.dumps(shot, sort_keys=True)
    scene.frame_set(1)
    return stage


def camera(stage, Vector, Euler):
    bpy, cam = stage.bpy, stage.shot["camera"]
    data = bpy.data.cameras.new("Lens")
    data.lens, data.sensor_width, data.clip_start = cam["lens"], 36, 0.05
    data.dof.use_dof, data.dof.aperture_blades = True, 9
    eye, target = stage.put("Camera", data), stage.put("Focus", None)
    data.dof.focus_object, stage.scene.camera = target, eye
    now = {name: [] for name in ("eye", "aim", "focus", "fstop")}
    for f in stage.every():
        for name, values in now.items():
            v = motion.keyed([[k, np.atleast_1d(at[name])] for k, at in cam["keys"]], f)
            values.append((f, v))
    turns = []
    for (f, e), (_, a) in zip(now["eye"], now["aim"]):
        turns.append((f, look.aim(Vector(e), Vector(a), turns[-1][1] if turns else None)))
    stage.key(eye, "location", now["eye"])
    stage.key(eye, "rotation_euler", turns)
    stage.key(target, "location", now["focus"])
    # One unit is 100 mm and Blender takes it for a metre. This opens the iris to match.
    _iris(stage, data, now["fstop"])


def _iris(stage, data, values):
    for f, v in values:
        data.dof.aperture_fstop = float(v[0]) / 10
        data.dof.keyframe_insert("aperture_fstop", frame=f)


def spray(stage, folder):
    """The mist is a grid for each frame. Larger drops are thin streaks, one shutter long."""
    bpy, shot = stage.bpy, stage.shot
    fog = look.mist(shot["spray"]["density"])
    wet = look.solid("Drops", (0.95, 0.93, 0.90), 0.25, through=0.35)
    for path in sorted(folder.glob("mist-*.vdb")):
        frame = int(path.stem[5:])
        data = bpy.data.volumes.new(path.stem)
        data.filepath = str(path)
        data.materials.append(fog)
        stage.switch(stage.put(f"Mist {frame:03d}", data), frame, frame)
        drops = np.load(folder / f"drops-{frame:03d}.npz")
        if len(drops["faces"]):
            mesh = bpy.data.meshes.new(f"Drops {frame:03d}")
            mesh.from_pydata(drops["verts"].tolist(), [], drops["faces"].tolist())
            mesh.materials.append(wet)
            stage.switch(stage.put(f"Drops {frame:03d}", mesh), frame, frame)


def settings(scene, shot):
    render, c, want = scene.render, scene.cycles, shot["render"]
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y = shot["size"]
    render.use_motion_blur = True
    render.motion_blur_shutter, render.motion_blur_position = shot["camera"]["shutter"], "CENTER"
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode, render.image_settings.color_depth = "RGB", "16"
    render.dither_intensity = 0
    # Off, or a frame would depend on the frames rendered before it (see #229).
    render.use_persistent_data = False
    c.device, c.samples, c.seed = "CPU", want["samples"], want["seed"]
    # The same random numbers in every frame. The camera nearly rests, and noise that changes
    # makes thin glass edges shimmer after the denoiser, more than twice the samples can cure.
    c.use_animated_seed = want.get("moving_noise", False)
    c.use_adaptive_sampling, c.adaptive_threshold = True, want["threshold"]
    c.adaptive_min_samples = min(16, want["samples"])
    c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
    c.denoising_input_passes, c.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = want["bounces"], 1, 5
    c.transmission_bounces, c.transparent_max_bounces, c.volume_bounces = want["bounces"], 24, 0
    c.volume_step_rate, c.volume_max_steps = want.get("mist_step", 4.0), 128
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect, c.blur_glossy = 8.0, 0.5
    c.use_light_tree = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = shot["light"]["look"]
    scene.view_settings.exposure = shot["light"]["exposure"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shot", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--spray", type=Path)
    p.add_argument("--set", action="append", metavar="NAME=VALUE")
    a = p.parse_args()
    import bpy

    build(bpy, load(a.shot, changes(a.set)), a.spray)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.dest.resolve()), compress=True)


if __name__ == "__main__":
    main()
