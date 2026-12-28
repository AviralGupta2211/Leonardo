"""Perch, subject, practical lighting and camera moves for the four shots."""

from math import cos, radians, sin, tau

from . import flight


def mm(point):
    from mathutils import Vector

    return Vector(point) * 0.001


def look(axis, roll=0):
    from mathutils import Quaternion

    return axis.to_track_quat("Z", "Y") @ Quaternion((0, 0, 1), radians(roll))


def item(name, data=None, parent=None):
    import bpy

    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    if data is None:
        obj.empty_display_size = 0.004
    return obj


def pose(obj, f, where):
    xyz, rotation = where
    obj.location = mm(xyz)
    obj.rotation_euler = tuple(radians(a) for a in rotation)
    obj.keyframe_insert("location", frame=f)
    obj.keyframe_insert("rotation_euler", frame=f)


def specimen(atlas):
    from . import anatomy, leaf, membrane

    branch = item("Bough   /   after rain")
    root = item("Thorax   /   departure", parent=branch)
    perch = leaf.build(branch)
    from . import forest, runoff

    forest.build(branch)
    runoff.build(perch)
    markers = anatomy.build(root)
    wings = membrane.build(root, atlas)
    for f in flight.ticks():
        pose(branch, f, flight.plant(f))
        pose(root, f, flight.ascent(f))
    for key, o in markers.items():
        o.name = "Sole   /   " + key
    return branch, root, wings


def lens(i, frame):
    a, b, _ = flight.SHOTS[i - 1]
    t = (frame - a) / (b - a)
    e = flight.ramp(t, 0, 1)
    if i == 1:
        p = (-86 + 37 * t, 78 + 24 * t, 29 - 10 * e)
        at = (-2.6 + 4.4 * t, 8.2, 12.8 - 0.5 * t)
        aim = (-2.6, 8.5, 12.1)
        span = 43 - 15 * e
        roll = -9 + 7 * e
        fstop = 24
    elif i == 2:
        p = (-228, 48 - 75 * t, 37 + 41 * t)
        at = (0, -4 + 3 * t, 36)
        aim = (-8, -2, 37.2)
        span = 149 + 25 * e
        roll = -3 + 6 * e
        fstop = 6.3
    elif i == 3:
        phi = radians(-27 + 40 * t)
        tilt = radians(54 + 24 * e)
        p = (231 * cos(tilt) * sin(phi), -231 * cos(tilt) * cos(phi), 18 + 231 * sin(tilt))
        lift = 1 - flight.ramp(frame, 116, 140)
        at = (0, -3 + 5.6 * lift, 36 - 21 * e + 5.0 * lift)
        aim = (0, 0, 35 - 14 * e)
        span = 187 - 10 * e
        roll = 14 - 23 * e
        fstop = 7.7 - 2.9 * e
    else:
        follow = flight.ramp(frame, 181, 204)
        back = flight.ramp(frame, 198, 231)
        p = (-154 + 43 * t, 247 + 27 * t, 108 + 20 * t)
        at = (
            10 + 10 * follow + 8 * back,
            4 + 14 * follow + 17 * back,
            29 + 26 * follow - 50 * back,
        )
        travel = flight.ramp(frame, 182, 207) * (1 - flight.ramp(frame, 201, 215))
        rack = flight.ramp(frame, 199, 215)
        aim = (31 * travel + 3.4 * rack, 120 * travel + 35 * rack, 20 + 93 * travel - 30 * rack)
        span = 188 + 85 * e - 127 * back
        roll = -6 + 7 * e
        fstop = 5.8 - 1.4 * back
    return p, at, aim, span, roll, fstop


def cameras(scene):
    import bpy

    for i, (a, _b, name) in enumerate(flight.SHOTS, 1):
        tag = f"{i:02d}   /   {name}"
        cam = item(tag, bpy.data.cameras.new(tag))
        cam.rotation_mode = "QUATERNION"
        d = cam.data
        d.sensor_width = 36
        d.clip_start, d.clip_end = 0.001, 40
        d.dof.use_dof = True
        d.dof.aperture_blades = 9
        marker = scene.timeline_markers.new(tag, frame=a)
        marker.camera = cam
        for f in flight.frames(i):
            p, at, aim, span, roll, fstop = lens(i, f)
            cam.location = mm(p)
            back = cam.location - mm(at)
            cam.rotation_quaternion = look(back, roll)
            d.lens = 36 * back.length * 1000 / span
            d.dof.aperture_fstop = fstop
            d.dof.focus_distance = (cam.location - mm(aim)).dot(back.normalized())
            if i == 1:
                # Move gently from the coiled proboscis to the near eye. Carry
                # the focus plane with the leaf rather than leaving it in space.
                from mathutils import Euler

                base, rot = flight.plant(f)
                transform = Euler(tuple(map(radians, rot))).to_matrix()
                direction = back.normalized()
                eye = transform @ mm((-2.02, 8.38, 11.63)) + mm(base) + direction * 0.00155
                coil = transform @ mm((-0.3, 10.5, 10.12)) + mm(base)
                aim = coil.lerp(eye, flight.ramp(f, -2, 20))
                d.dof.focus_distance = (cam.location - aim).dot(direction)
            for key in ("location", "rotation_quaternion"):
                cam.keyframe_insert(key, frame=f)
            d.keyframe_insert("lens", frame=f)
            d.dof.keyframe_insert("focus_distance", frame=f)
            d.dof.keyframe_insert("aperture_fstop", frame=f)
    scene.frame_set(1)
    scene.camera = scene.timeline_markers[0].camera


def lamp(name, location, aim, power, color, size):
    import bpy

    light = item(name, bpy.data.lights.new(name, "AREA"))
    light.data.color = color
    light.data.energy = power
    light.data.shape = "DISK"
    light.data.size = size * 0.001
    light.location = mm(location)
    light.rotation_euler = look(light.location - mm(aim)).to_euler()
    return light


def light(scene):
    import bpy

    world = scene.world = bpy.data.worlds.new("Forest sky")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.12, 0.2, 0.155, 1)
    bg.inputs[1].default_value = 0.17
    aim = (0, 0, 20)
    lamp("Skylight", (-75, -40, 211), aim, 0.47, (0.59, 0.83, 1), 140)
    lamp("North gap", (-110, 103, 95), aim, 0.29, (0.91, 0.95, 1.0), 92)
    lamp("Understory", (112, -49, 34), aim, 0.20, (0.55, 0.74, 0.91), 72)
    key = lamp("Sunbreak", (182, 89, 182), aim, 2.35, (1.0, 0.67, 0.37), 24)
    shaft = item("Rift   /   leave the shadow", bpy.data.lights.new("Shaft", "SPOT"))
    shaft.location = mm((124, -165, 187))
    shaft.rotation_euler = look(shaft.location - mm((9, 47, 64))).to_euler()
    shaft.data.color = (1.0, 0.72, 0.43)
    shaft.data.spot_size = radians(15)
    shaft.data.spot_blend = 0.71
    shaft.data.shadow_soft_size = 0.006
    for f in range(166, 224):
        shaft.data.energy = 8.7 * flight.ramp(f, 174, 189) * (1 - flight.ramp(f, 201, 219))
        shaft.data.keyframe_insert("energy", frame=f)
    spot = item("Clearing   /   warm pool", bpy.data.lights.new("Dapple", "SPOT"))
    spot.data.color = (1, 0.78, 0.45)
    spot.data.spot_size = radians(25)
    spot.data.spot_blend = 0.74
    spot.data.shadow_soft_size = 0.008
    spot.location = mm((-118, 71, 192))
    for f in range(0, 245, 3):
        reveal = flight.ramp(f, 117, 149)
        settle = flight.ramp(f, 181, 216)
        at = mm((1 - 39 * reveal + 42 * settle, 9 - 7 * reveal - 10 * settle, 12 - 9 * settle))
        spot.rotation_euler = look(spot.location - at).to_euler()
        spot.keyframe_insert("rotation_euler", frame=f)
        spot.data.energy = 0.72 + reveal * 0.33 + settle * 1.33
        spot.data.keyframe_insert("energy", frame=f)
        beam = 0.49 + 0.58 * flight.ramp(f, 109, 143)
        key.data.energy = 2.35 * beam * (1 + 0.07 * sin(f / 137 * tau))
        key.data.keyframe_insert(data_path="energy", frame=f)
