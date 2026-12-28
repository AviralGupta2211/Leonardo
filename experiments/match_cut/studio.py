"""Return to the same part of the photographed switch through a new, physical camera."""

from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from experiments.contact_film import jewel, metal
from experiments.contact_film.metal import box, object_at, surface, vec
from experiments.contact_film.plate import need

from . import direct


def aged(name, color, patina, metallic, roughness, scale, depth, wear):
    mat = surface(name, color, metallic, roughness, wear=1)
    graph = mat.node_tree
    coords = graph.nodes.new("ShaderNodeTexCoord")
    noise = graph.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Roughness"].default_value = 0.71
    noise.inputs["Detail"].default_value = depth
    ramp = graph.nodes.new("ShaderNodeValToRGB")
    dark, light = ramp.color_ramp.elements
    dark.position = 0.33
    dark.color = (*patina, 1)
    light.position = 0.59
    light.color = (*color, 1)
    graph.links.new(coords.outputs["Object"], noise.inputs["Vector"])
    graph.links.new(noise.outputs["Fac"], ramp.inputs[0])
    shader = graph.nodes["Principled BSDF"]
    graph.links.new(ramp.outputs[0], shader.inputs["Base Color"])
    bump = graph.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = wear
    bump.inputs["Distance"].default_value = 0.000023
    graph.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    graph.links.new(bump.outputs[0], shader.inputs["Normal"])
    coords.location, noise.location, ramp.location = (-950, 730), (-700, 730), (-370, 730)
    bump.location = (-325, -530)
    return mat


def shoulder():
    """The visible right strap and phenolic edge. Keep the opposing bent leaf in silhouette."""
    bridge = object_at("Contact | bent tab")
    steel = aged(
        "Pressed strap", (0.39, 0.414, 0.414), (0.082, 0.087, 0.068), 0.86, 0.405, 2930, 6, 0.61
    )
    fibre = aged("Bakelite", (0.183, 0.110, 0.075), (0.092, 0.043, 0.032), 0.07, 0.41, 2760, 5, 0.4)
    laminate = aged("Core", (0.53, 0.258, 0.084), (0.046, 0.017, 0.008), 0.04, 0.66, 1900, 6, 1)
    card = surface("Soft warm backdrop", (0.62, 0.17, 0.2), 0, 0.76, 0.21, 0)
    edge = surface("Far edge of key", (0.90, 0.82, 0.48), 0, 0.36, 0.4)
    bronze = aged("Clip", (0.51, 0.351, 0.115), (0.118, 0.082, 0.036), 0.83, 0.31, 1475, 6, 0.33)
    # One continuous folded section extruded through the height of the strip.
    profile = [
        (11.32, -2.16),
        (10.98, -1.24),
        (10.49, -0.57),
        (9.81, -0.2),
        (-5.54, -0.2),
        (-5.99, 0.04),
        (-6.19, 0.59),
        (-6.19, 7.47),
        (-6.33, 8.43),
        (-6.88, 9.08),
        (-7.81, 9.41),
        (-22, 9.41),
        (-22, 7.45),
        (-8.91, 7.45),
        (-8.33, 7.22),
        (-8.15, 6.59),
        (-8.15, -0.41),
        (-7.99, -1.07),
        (-7.46, -1.72),
        (-6.57, -2.16),
    ]
    tab = metal.prism(bridge, "Fold", steel, profile, -15.4, 6.3, 0.225)
    tab.rotation_euler.x = 1.5707963267948966
    metal.ring(bridge, "Washer", bronze, 3.28, 4.77, -0.20, 0.03, 0.007)
    for i, (z, h, mat) in enumerate(
        [(-2.59, 0.86, fibre), (-5.37, 4.7, laminate), (-8.06, 0.68, fibre)]
    ):
        box(bridge, f"Sheet {i}", mat, (-19, 4.5, z), (65.8, 25.2, h), 0.16)
    box(bridge, "Spring arm", bronze, (-21.56, 0.3, 6.72), (11.8, 5.84, 1.4), 0.11)
    box(bridge, "Return post", steel, (-16.46, -2.08, 1.93), (1.26, 1.84, 8.18), 0.15)
    back = object_at("Cold formed rivet", bridge, xyz=(-1.2, 10.44, -0.2))
    metal.ring(back, "Secondary", bronze, 0.55, 4.37, 0, 1.05, 0.28)
    metal.ring(back, "Lip", bronze, 2.8, 4.26, 1.05, 0.19, 0.086)
    metal.ring(back, "Seat", steel, 0.001, 0.55, 0, 0.48, 0.065)
    # An out-of-focus warm return behind the key. Shape and texture only
    # affect incident colour, they are never transferred from a person.
    panel = box(bridge, "Soft return", card, (-2, 26, 0), (63, 10, 72), 4.8)
    panel.rotation_euler.z = -0.048
    graph = card.node_tree
    coords = graph.nodes.new("ShaderNodeTexCoord")
    cloud = graph.nodes.new("ShaderNodeTexNoise")
    cloud.inputs["Scale"].default_value = 83
    cloud.inputs["Detail"].default_value = 3
    cloud.inputs["Roughness"].default_value = 0.57
    ramp = graph.nodes.new("ShaderNodeValToRGB")
    dark, light = ramp.color_ramp.elements
    dark.position = 0.29
    dark.color = (0.255, 0.036, 0.057, 1)
    light.position = 0.7
    light.color = (0.72, 0.25, 0.233, 1)
    graph.links.new(coords.outputs["Object"], cloud.inputs["Vector"])
    graph.links.new(cloud.outputs["Fac"], ramp.inputs[0])
    graph.links.new(ramp.outputs[0], graph.nodes["Principled BSDF"].inputs["Emission Color"])
    coords.location, cloud.location, ramp.location = (-950, 440), (-700, 440), (-370, 440)
    card.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 0.73
    cap = box(bridge, "Ivory key", edge, (-0.7, 11.46, 11.32), (22.0, 8, 7.55), 1.72)
    cap.rotation_euler.y = 0.35


def build(scene):
    p, _, wheel, pin, cam, strip = jewel.assets(scene, False)
    shoulder()
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.29
    for name, factor in [
        ("Window", 0.69),
        ("Book light", 0.55),
        ("Bounce", 0.40),
        ("Flag | white", 0.52),
    ]:
        scene.objects[name].data.energy *= factor
    scene.objects["Book light"].data.color = (0.84, 0.94, 1)
    scene.objects["Window"].data.color = (1, 0.79, 0.81)
    scene.objects["Window"].location = vec((14.2, 6.9, 5.85))
    cam.data.lens = 85
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_blades = 9
    cam.data.dof.aperture_fstop = 46
    metal.light("Top of carrier", (-8, -17, 3), (0, 0, 0.5), 18, 4.5, 0.0022, (0.98, 1, 0.96))
    metal.light("Under return", (-10, -10, 1.5), (-14, 0, -1), 3.8, 8, 0.00065, (1, 0.94, 0.88))
    for f in range(-1, direct.DETAIL + 3):
        xyz, target, drive, u = direct.movement(f)
        distance = jewel.view(cam, (0, 0, 1.38), xyz, 0)
        cam.data.dof.focus_distance = distance + 0.00028
        cam.data.shift_x = (960 - target[0]) / 1920
        cam.data.shift_y = (target[1] - 540) / 1920
        for name in ("location", "rotation_quaternion"):
            cam.keyframe_insert(name, frame=f)
        for name in ("shift_x", "shift_y"):
            cam.data.keyframe_insert(name, frame=f)
        cam.data.dof.keyframe_insert("focus_distance", frame=f)
        strip.location = vec((-14.6 + 25.7 * u, 6.82, 11.84))
        strip.rotation_euler = strip.location.to_track_quat("Z", "Y").to_euler()
        for name in ("location", "rotation_euler"):
            strip.keyframe_insert(name, frame=f)
        jewel.stroke(wheel, pin, p, f, drive)
    return cam


def survey(scene):
    """Check the actual reopened lens and drive. Measure brass and ruby at exposure centres."""
    from math import degrees, dist

    def coords(pt):
        screen = world_to_camera_view(scene, scene.camera, vec(pt))
        need(screen.z > 0, "behind camera")
        return [1920 * screen.x, 1080 * (1 - screen.y)]

    poses = []
    for frame in range(1, direct.DETAIL + 1):
        scene.frame_set(frame)
        pos, aim, stroke, _ = direct.movement(frame)
        c = scene.camera
        need((c.location - vec(pos)).length < 1e-7, "camera drift")
        jewel_xy = coords((0, 0, 1.38))
        need(dist(jewel_xy, aim) < 0.01, "eyeline drift")
        angle = degrees(scene.objects["Contact | commutator"].rotation_euler.z)
        need(abs(angle + 9 - stroke * 29) < 0.001, "cam drift")
        r = c.matrix_world.to_quaternion() @ Vector((5.038, 0, 0))
        lt, rt = [coords((d * r.x, d * r.y, 0.34)) for d in [-1, 1]]
        need(0 < lt[0] < rt[0] < 1920 and 0 < lt[1] < 1080, "cropped rim")
        poses.append(
            {
                "f": frame,
                "eye": jewel_xy,
                "angle": angle,
                "diameter": dist(lt, rt),
                "height": c.location.z,
                "base": coords((0, 0, 0.34)),
            }
        )
    return poses
