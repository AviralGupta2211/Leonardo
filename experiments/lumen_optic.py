"""An unbranded 50 mm f/1.4 prime for the Lumen stage. Local +Z is the filter end."""

from math import atan2, cos, pi, radians, sin, tau

import bpy

INDEX = atan2(-5, 3)
STEPS = 160


def _finish(name, rgb, metal, rough, grain=False, glow=0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    mat.use_nodes = True
    tree = mat.node_tree
    bs = tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = mat.diffuse_color
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Emission Color"].default_value = mat.diffuse_color
    bs.inputs["Emission Strength"].default_value = glow
    if grain:
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.location = (-820, 40)
        noise.inputs["Scale"].default_value = 112
        noise.inputs["Detail"].default_value = 2
        coord = tree.nodes.new("ShaderNodeTexCoord")
        coord.location = (-1060, 40)
        tree.links.new(coord.outputs["Object"], noise.inputs["Vector"])
        bump = tree.nodes.new("ShaderNodeBump")
        bump.location = (-540, 40)
        bump.inputs["Strength"].default_value = 0.23
        bump.inputs["Distance"].default_value = 0.0018
        tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        tree.links.new(bump.outputs[0], bs.inputs["Normal"])
    return mat


def _coating(inner=False):
    # A thin coating over clear glass. Keep a direct path to the iris instead
    # of relying on refractive caustics to light the blades.
    name = "Optics | inner coating" if inner else "Optics | interference coating"
    mat = _finish(name, (0.018, 0.26, 0.23), 0.65, 0.075 if inner else 0.095)
    tree = mat.node_tree
    bs = tree.nodes.get("Principled BSDF")
    bs.location = (0, 0)
    output = tree.nodes.get("Material Output")
    output.location = (600, 150)
    layer = tree.nodes.new("ShaderNodeLayerWeight")
    layer.location = (-800, 320)
    layer.inputs["Blend"].default_value = 0.5
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-540, 100)
    colors = ramp.color_ramp.elements
    colors[0].color = (0.012, 0.037, 0.13, 1)
    colors[1].color = (0.14, 0.058, 0.29, 1)
    if inner:
        colors.new(0.32).color = (0.11, 0.14, 0.44, 1)
        colors.new(0.72).color = (0.014, 0.3, 0.42, 1)
    else:
        colors.new(0.34).color = (0.015, 0.22, 0.26, 1)
        colors.new(0.65).color = (0.034, 0.46, 0.31, 1)
    tree.links.new(layer.outputs["Facing"], ramp.inputs[0])
    for slot in ("Base Color", "Emission Color"):
        tree.links.new(ramp.outputs[0], bs.inputs[slot])
    bs.inputs["Emission Strength"].default_value = 0.065 if inner else 0.32
    weight = tree.nodes.new("ShaderNodeMath")
    weight.operation = "MULTIPLY_ADD"
    weight.location = (-500, 430)
    weight.inputs[1].default_value = 0.55 if inner else 0.68
    weight.inputs[2].default_value = 0.12 if inner else 0.19
    tree.links.new(layer.outputs["Fresnel"], weight.inputs[0])
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    clear.location = (0, 225)
    clear.inputs[0].default_value = (0.94, 1, 1, 1) if inner else (0.83, 0.98, 1, 1)
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.location = (350, 180)
    tree.links.new(weight.outputs[0], mix.inputs[0])
    tree.links.new(clear.outputs[0], mix.inputs[1])
    tree.links.new(bs.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], output.inputs["Surface"])
    return mat


def _polar(r, a, z):
    return r * cos(a), r * sin(a), z


def _mesh(parent, name, mat, vertices, faces, smooth=False):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat)
    mesh.update()
    if smooth:
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=radians(32))
    obj = bpy.data.objects.new(name, mesh)
    parent.users_collection[0].objects.link(obj)
    obj.parent = parent
    return obj


def _turn(parent, name, mat, profile, *, steps=STEPS, relief=None):
    """Turn a closed counterclockwise r,z tool path. Relief offsets the outer wall."""
    verts, faces = [], []
    for j, (r, z) in enumerate(profile):
        for i in range(steps):
            a = tau * i / steps
            dr = relief(a) if relief and 0 < j < len(profile) - 1 else 0
            verts.append(_polar(r + dr, a, z))
            k, n = j * steps, ((j + 1) % len(profile)) * steps
            b = (i + 1) % steps
            faces.append((k + i, k + b, n + b, n + i))
    return _mesh(parent, name, mat, verts, faces, True)


def _band(parent, name, mat, ri, r, lo, hi, bevel=0.005, **kwargs):
    b = bevel
    return _turn(
        parent,
        name,
        mat,
        [
            (ri, lo),
            (r - b, lo),
            (r, lo + b),
            (r, hi - b),
            (r - b, hi),
            (ri, hi),
        ],
        **kwargs,
    )


def _dome(parent, name, mat, radius, edge, sag, steps=STEPS, rings=24):
    verts, faces = [(0, 0, edge + sag)], []
    for j in range(1, rings + 1):
        t = j / rings
        for i in range(steps):
            verts.append(_polar(radius * t, tau * i / steps, edge + sag * (1 - t * t)))
            a = 1 + (j - 1) * steps
            p, q = a + i, a + (i + 1) % steps
            faces.append((0, p, q) if j == 1 else (p - steps, p, q, q - steps))
    return _mesh(parent, name, mat, verts, faces, True)


def _knurl(parent, mat):
    # Staggered diamonds with a flat land and a narrow burnished bevel on each tooth.
    verts, faces = [], []
    count = 72
    for j in range(9):
        z = 0.084 + j * 0.046
        for i in range(count):
            a = tau * (i + 0.5 * (j % 2)) / count
            for r, scale in ((1.048, 1), (1.079, 0.58), (1.084, 0.44)):
                k = len(verts)
                for u, v in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                    verts.append(_polar(r, a + u * scale * pi / count, z + v * scale * 0.046))
                if scale < 1:
                    for n in range(4):
                        p, q = k + n, k + (n + 1) % 4
                        faces.append((p - 4, q - 4, q, p))
            faces.append((k, k + 1, k + 2, k + 3))
    _mesh(parent, "Focus | cut diamond lands", mat, verts, faces)


class _Print:
    """Wrap the built-in typeface onto a cylinder or flat annulus. No font objects linked."""

    def __init__(self):
        self.glyphs = {}

    def glyph(self, ch):
        if ch not in self.glyphs:
            font = bpy.data.curves.new("Punch", "FONT")
            font.body = ch
            font.align_x = "CENTER"
            font.align_y = "CENTER"
            font.fill_mode = "FRONT"
            font.resolution_u = 4
            obj = bpy.data.objects.new("Punch", font)
            mesh = bpy.data.meshes.new_from_object(obj)
            self.glyphs[ch] = (
                [(v.co.x, v.co.y - 0.041) for v in mesh.vertices],
                [tuple(f.vertices) for f in mesh.polygons],
            )
            bpy.data.meshes.remove(mesh)
            bpy.data.objects.remove(obj)
            bpy.data.curves.remove(font)
        return self.glyphs[ch]

    def label(self, parent, name, mat, r, z, height, labels, face=0, tracking=0.1):
        verts, faces = [], []
        scale = height / 0.7
        for angle, word in labels:
            widths = []
            for ch in word:
                pts, _ = self.glyph(ch) if ch != " " else ([], [])
                widths.append((max((x for x, y in pts), default=0.15) * 2 + tracking) * scale)
            x0 = -sum(widths) / 2
            for ch, width in zip(word, widths):
                x0 += width / 2
                if ch != " ":
                    pts, polys = self.glyph(ch)
                    k = len(verts)
                    for x, y in pts:
                        u, v = x0 + x * scale, y * scale
                        if face:
                            verts.append(_polar(r + face * v, angle - face * u / r, z))
                        else:
                            verts.append(_polar(r, angle + u / r, z + v))
                    faces.extend(tuple(k + i for i in f) for f in polys)
                x0 += width / 2
        _mesh(parent, name, mat, verts, faces)


def _ticks(parent, name, mat, r, marks):
    verts, faces = [], []
    for a, z, width, height in marks:
        k = len(verts)
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            verts.append(_polar(r, a + x * width / (2 * r), z + y * height / 2))
        faces.append((k, k + 1, k + 2, k + 3))
    _mesh(parent, name, mat, verts, faces)


def _iris(parent, black, steel, pilot):
    # Nine swept leaves. The edge of each leaf follows the preceding one with a
    # small reveal over a black backing plate. The polygonal pupil stays open.
    leaf = _finish("Optics | blued vanes", (0.013, 0.062, 0.068), 0.73, 0.35)
    edge = _finish("Optics | honed edges", (0.034, 0.145, 0.145), 0.8, 0.26)
    _band(parent, "Iris | shadow plate", black, 0.289, 0.57, 0.822, 0.836)
    verts, faces = [], []
    for i in range(9):
        a = i * tau / 9
        for j in range(17):
            t = j / 16
            r = 0.31 + 0.255 * t
            sweep = 0.82 * t - 0.23 * t * t
            k = len(verts)
            for n in range(10):
                u = n / 9
                angle = a + sweep + u * (tau / 9 - 0.012)
                # Straight pupil edge transitioning into circular seats.
                rho = r * (1 - (1 - t) ** 3 * (1 - cos(pi / 9) / cos((2 * u - 1) * pi / 9)))
                verts.append(_polar(rho, angle, 0.844 + 0.009 * u))
                if n and j:
                    faces.append((k + n - 11, k + n - 1, k + n, k + n - 10))
    obj = _mesh(parent, "Iris | nine satin blades", leaf, verts, faces, True)
    obj.data.materials.append(edge)
    for p in obj.data.polygons:
        if p.index % 144 < 9:
            p.material_index = 1

    core = _finish("Optics | midnight", (0.003, 0.009, 0.022), 0.77, 0.15, glow=0.18)
    _dome(parent, "Optics | pupil", core, 0.35, 0.718, 0.092)
    lo, hi = (0.792, 0.804) if pilot else (0.736, 0.822)
    _band(parent, "Optics | pupil seat", steel, 0.28, 0.35, lo, hi, 0.003)


def _optics(parent, black, steel, gold, pilot):
    teal = _finish("Optics | petrol", (0.009, 0.17, 0.16), 0.84, 0.19, glow=0.16)
    blue = _finish("Optics | violet", (0.049, 0.06, 0.18), 0.82, 0.16, glow=0.18)
    _iris(parent, black, steel, pilot)
    _turn(
        parent,
        "Optics | rear crown",
        teal,
        [
            (0.52, 0.812),
            (0.666, 0.812),
            (0.666, 0.87),
            (0.628, 0.864),
            (0.583, 0.863),
            (0.547, 0.868),
            (0.52, 0.881),
        ],
    )
    _band(parent, "Optics | violet return", blue, 0.609, 0.634, 0.866, 0.879)
    _band(parent, "Optics | internal glint", gold, 0.635, 0.645, 0.87, 0.88, 0.002)
    _turn(
        parent,
        "Optics | deep cell",
        black,
        [
            (0.65, 0.80),
            (0.79, 0.80),
            (0.79, 0.913),
            (0.713, 0.913),
            (0.702, 0.892),
            (0.685, 0.892),
            (0.68, 0.88),
            (0.65, 0.88),
        ],
    )
    _band(parent, "Optics | edge reflection", teal, 0.68, 0.695, 0.894, 0.907)
    if pilot:
        # Reproduce the first timed subject, including its single front coating.
        front = _coating()
        front.node_tree.nodes.get("Principled BSDF").inputs[
            "Emission Strength"
        ].default_value = 0.42
        _dome(parent, "Optics | aspheric front", front, 0.732, 0.906, 0.15)
        return
    # Opposite curvatures make the two strip-light reflections travel in
    # opposite directions as the camera moves past the front element.
    _turn(
        parent,
        "Optics | meniscus seat",
        teal,
        [
            (0.537, 0.866),
            (0.581, 0.866),
            (0.581, 0.893),
            (0.567, 0.943),
            (0.558, 0.954),
            (0.544, 0.954),
            (0.537, 0.947),
        ],
    )
    _dome(parent, "Optics | negative meniscus", _coating(inner=True), 0.545, 0.949, -0.084)
    _dome(parent, "Optics | aspheric front", _coating(), 0.732, 0.906, 0.15)


def _crown(front, brass, ink, black, steel, gold, ivory, press, pilot):
    # The lower section slides inside the focus ring. Its narrow witness band
    # emerges only as the cell extends.
    _band(front, "Cell | piston", steel, 0.89, 0.965, 0.414, 0.766, 0.012)
    _band(front, "Cell | piston stripe", gold, 0.964, 0.968, 0.563, 0.578, 0.001)
    _turn(
        front,
        "Cell | skirt",
        ink,
        [
            (0.75, 0.69),
            (0.971, 0.69),
            (0.988, 0.701),
            (1.02, 0.728),
            (1.025, 0.739),
            (1.025, 0.75),
            (1.016, 0.758),
            (0.75, 0.758),
        ],
    )
    if brass:
        _band(
            front,
            "Cell | scalloped brass collar",
            gold,
            0.75,
            1.056,
            0.759,
            0.91,
            0.016,
            steps=48 * 10,
            relief=lambda a: -0.014 * (1 + cos(48 * a)),
        )
    else:
        _band(front, "Cell | enamel collar", ink, 0.75, 1.044, 0.759, 0.91, 0.015)
        _band(front, "Cell | brass pinstripe", gold, 1.04, 1.047, 0.798, 0.82, 0.002)
        _band(front, "Cell | hairline", steel, 1.04, 1.046, 0.838, 0.848, 0.002)
    _turn(
        front,
        "Filter | rolled rim",
        black,
        [
            (0.749, 0.91),
            (1.012, 0.91),
            (1.037, 0.919),
            (1.045, 0.93),
            (1.045, 1.014),
            (1.039, 1.031),
            (1.027, 1.043),
            (1.009, 1.049),
            (0.989, 1.049),
            (0.981, 1.041),
            (0.981, 1.015),
            (0.749, 1.015),
        ],
    )
    _band(front, "Filter | polished lip", steel, 0.985, 1.009, 1.048, 1.053, 0.002)
    _band(front, "Filter | engraved face", ink, 0.789, 0.978, 1.015, 1.025, 0.004)
    _band(front, "Filter | wire inlay", gold, 0.798, 0.811, 1.024, 1.029, 0.002)
    _turn(
        front,
        "Filter | light trap",
        black,
        [
            (0.72, 0.914),
            (0.785, 0.914),
            (0.785, 1.026),
            (0.768, 1.026),
            (0.761, 1.019),
            (0.761, 0.995),
            (0.745, 0.995),
            (0.738, 0.986),
            (0.738, 0.965),
            (0.72, 0.965),
            (0.712, 0.956),
            (0.712, 0.926),
        ],
    )
    _band(front, "Filter | ground edge", steel, 0.747, 0.755, 0.995, 0.998, 0.001)
    press.label(
        front,
        "Filter | specification",
        ivory,
        0.893,
        1.027,
        0.087,
        [(INDEX + pi, "50 mm   1:1.4")],
        face=1,
        tracking=0.24,
    )
    press.label(
        front,
        "Filter | construction",
        ivory,
        0.891,
        1.027,
        0.07,
        [(INDEX, "ASPHERICAL")],
        face=-1,
        tracking=0.28,
    )
    for side in (-1, 1):
        a = INDEX + side * pi / 2
        # Paired key slots with a silver rim and dark interior.
        for mat, w, h, z in ((steel, 0.041, 0.018, 1.026), (black, 0.037, 0.012, 1.027)):
            points = [
                _polar(0.895 + x * w, a + y * h, z) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ]
            _mesh(front, f"Filter | slot {side} {mat.name}", mat, points, [(0, 1, 2, 3)])
    _optics(front, black, steel, gold, pilot)


def _focus(focus, ink, black, steel, gold, ivory, paint, press):
    _turn(
        focus,
        "Focus | drum",
        ink,
        [
            (0.976, -0.184),
            (1.008, -0.184),
            (1.027, -0.165),
            (1.027, -0.002),
            (1.046, 0.011),
            (1.056, 0.026),
            (1.056, 0.041),
            (1.051, 0.053),
            (1.051, 0.483),
            (1.056, 0.495),
            (1.056, 0.511),
            (1.04, 0.532),
            (1.027, 0.538),
            (0.976, 0.538),
        ],
    )
    _knurl(focus, black)
    _band(focus, "Focus | knurl stop", steel, 1.04, 1.065, 0.018, 0.056, 0.008)
    _band(focus, "Focus | upper stop", steel, 1.04, 1.065, 0.481, 0.519, 0.008)
    _band(focus, "Focus | gilt rail", gold, 1.019, 1.034, -0.022, -0.004, 0.004)
    _band(focus, "Focus | nose", black, 0.972, 1.024, 0.538, 0.63, 0.012)
    _band(focus, "Focus | nose ring", gold, 1.018, 1.026, 0.568, 0.592, 0.003)

    distances = [
        (-84, "15"),
        (-71, "7"),
        (-59, "5"),
        (-46, "3"),
        (-31, "2"),
        (-14, "1.5"),
        (5, "1.2"),
        (23, "1"),
        (42, "0.8"),
        (62, "0.7"),
        (85, "0.6"),
    ]
    marks = [(INDEX + radians(a), label) for a, label in distances]
    press.label(focus, "Focus | distances", ivory, 1.029, -0.079, 0.076, marks)
    press.label(focus, "Focus | metric", paint, 1.029, -0.079, 0.068, [(INDEX + radians(-98), "m")])
    _ticks(
        focus, "Focus | graduations", ivory, 1.029, [(a, -0.142, 0.014, 0.036) for a, _ in marks]
    )


def _stud(parent, name, mat, r, angle, z, radius, depth, pilot):
    steps, rings = (160, 24) if pilot else (48, 8)
    obj = _dome(parent, name, mat, radius, 0, depth, steps=steps, rings=rings)
    obj.location = _polar(r, angle, z)
    obj.rotation_euler = (pi / 2, 0, angle + pi / 2)


def _barrel(body, ink, black, steel, gold, ivory, paint, press, pilot):
    _band(body, "Body | chassis", black, 0.57, 0.957, -0.9, 0.37, 0.016)
    _band(body, "Body | helicoid seat", steel, 0.953, 0.972, -0.33, 0.398)
    _band(body, "Body | waist", ink, 0.955, 1.002, -0.462, -0.199, 0.014)
    _band(body, "Body | focus race", gold, 0.964, 0.998, -0.203, -0.187, 0.003)
    _band(body, "Body | aperture race", steel, 0.951, 0.996, -0.481, -0.46)

    # Depth of field scale and the reciprocal aperture pointer.
    divisions = [(0.137, "4"), (0.286, "8"), (0.517, "16")]
    for i, (offset, text) in enumerate(divisions):
        mat = paint if i == 2 else ivory
        angles = [INDEX + sign * offset for sign in (-1, 1)]
        press.label(body, "Depth | " + text, mat, 1.004, -0.309, 0.062, [(a, text) for a in angles])
        _ticks(
            body, "Depth | lines " + text, mat, 1.004, [(a, -0.243, 0.012, 0.054) for a in angles]
        )
    _ticks(body, "Depth | datum", paint, 1.004, [(INDEX, -0.269, 0.022, 0.108)])
    _mesh(
        body,
        "Depth | pointer",
        paint,
        [_polar(1.004, INDEX + a, z) for a, z in ((-0.039, -0.374), (0, -0.441), (0.039, -0.374))],
        [(0, 1, 2)],
    )
    ruby = _finish("Enamel | registration red", (0.55, 0.019, 0.007), 0.16, 0.18)
    a = INDEX - 0.94
    _stud(body, "Body | bezel", gold, 0.998 if pilot else 1.002, a, -0.324, 0.076, 0.019, pilot)
    _stud(
        body,
        "Body | registration jewel",
        ruby,
        1.011 if pilot else 1.009,
        a,
        -0.324,
        0.057,
        0.021 if pilot else 0.024,
        pilot,
    )
    press.label(body, "Body | focal length", paint, 1.004, -0.325, 0.115, [(INDEX + 0.968, "50")])

    _band(body, "Stop | aperture dial", ink, 0.945, 0.995, -0.816, -0.481, 0.013)
    stops = ["1.4", "2", "2.8", "4", "5.6", "8", "11", "16"]
    angles = [INDEX + (j - 2) * 0.305 for j in range(len(stops))]
    press.label(body, "Stop | wide open", paint, 0.997, -0.584, 0.081, [(angles[0], "1.4")])
    press.label(body, "Stop | scale", ivory, 0.997, -0.584, 0.081, list(zip(angles[1:], stops[1:])))
    _ticks(body, "Stop | index", ivory, 0.997, [(a, -0.517, 0.014, 0.032) for a in angles])
    _band(body, "Stop | edge", steel, 0.99, 1.012, -0.68, -0.65, 0.006)
    _band(
        body,
        "Stop | straight flute",
        black,
        0.971,
        1.032,
        -0.833,
        -0.68,
        0.012,
        steps=96 * 8,
        relief=lambda a: -0.026 * (max(0, cos(96 * a))) ** 0.5,
    )
    _band(body, "Stop | heel", gold, 0.943, 1.005, -0.846, -0.832, 0.003)


def _mount(body, ink, black, steel, gold):
    nickel = _finish("Mount | brushed nickel", (0.39, 0.42, 0.46), 0.94, 0.27, True)
    _turn(
        body,
        "Mount | taper",
        ink,
        [
            (0.55, -0.998),
            (0.838, -0.998),
            (0.86, -0.987),
            (0.877, -0.919),
            (0.963, -0.879),
            (0.97, -0.863),
            (0.97, -0.846),
            (0.55, -0.846),
        ],
    )
    _band(body, "Mount | flange", nickel, 0.529, 0.854, -1.042, -0.998, 0.009)
    _band(body, "Mount | breech", steel, 0.513, 0.718, -1.141, -1.041, 0.008)
    _band(body, "Mount | light seal", black, 0.455, 0.56, -1.155, -0.888, 0.009)
    _band(body, "Mount | retaining wire", gold, 0.457, 0.473, -1.16, -1.153, 0.002)
    rear = _finish("Optics | rear glass", (0.023, 0.05, 0.091), 0.79, 0.095)
    glass = _dome(body, "Mount | field flattener", rear, 0.469, 1.05, 0.091)
    glass.rotation_euler.x = pi

    # Three bayonet lugs, each with a relieved leading corner.
    verts, faces = [], []
    for j in range(3):
        start = len(verts)
        for i in range(33):
            a = INDEX + j * tau / 3 + (i - 16) * 0.04
            r = 0.808 - (0.032 if i in (0, 32) else 0)
            k = len(verts)
            for rho, z in [
                (0.71, -1.135),
                (r - 0.008, -1.135),
                (r, -1.127),
                (r, -1.085),
                (r - 0.008, -1.077),
                (0.71, -1.077),
            ]:
                verts.append(_polar(rho, a, z))
            if i:
                for n in range(6):
                    p, q = k + n, k + (n + 1) % 6
                    faces.append((p - 6, p, q, q - 6))
        faces.extend([tuple(range(start, start + 6)), tuple(reversed(range(k, k + 6)))])
    _mesh(body, "Mount | bayonet", nickel, verts, faces, True)


def build(scene, variant="classic"):
    """Add only the lens to the supplied empty scene. Return its unanimated root."""
    pilot = variant == "pilot"
    if variant not in ("classic", "brass", "pilot"):
        raise ValueError(f"Unknown lens variant {variant!r}")

    def group(name, parent=None):
        obj = bpy.data.objects.new(name, None)
        scene.collection.objects.link(obj)
        obj.empty_display_size = 0.18
        obj.parent = parent
        return obj

    body = group("Prime | 50 mm")
    focus = group("Prime | focus ring", body)
    front = group("Prime | floating cell", body)
    ink = _finish("Barrel | graphite", (0.039, 0.044, 0.052), 0.76, 0.29, True)
    black = _finish("Barrel | black oxide", (0.016, 0.019, 0.022), 0.62, 0.37, True)
    steel = _finish("Barrel | gunmetal", (0.106, 0.12, 0.135), 0.89, 0.21)
    gold = _finish("Trim | champagne brass", (0.77, 0.441, 0.17), 0.91, 0.235, True)
    ivory = _finish("Enamel | bone", (0.86, 0.821, 0.71), 0.08, 0.38, glow=0.09)
    paint = _finish("Enamel | amber", (1, 0.46, 0.064), 0.11, 0.35, glow=0.13)
    press = _Print()
    _mount(body, ink, black, steel, gold)
    _barrel(body, ink, black, steel, gold, ivory, paint, press, pilot)
    _focus(focus, ink, black, steel, gold, ivory, paint, press)
    _crown(front, variant == "brass", ink, black, steel, gold, ivory, press, pilot)

    def rack(obj, channel, start, end):
        axis = getattr(obj, channel)
        for frame, value in ((1, start), (96, end)):
            axis.z = value
            obj.keyframe_insert(channel, index=2, frame=frame)
        # Key insertion leaves the last value active even at frame one.
        # Evaluate just this channel without moving the caller's playhead.
        curve = obj.animation_data.action.fcurves.find(channel, index=2)
        axis.z = curve.evaluate(scene.frame_current_final)

    # Non-rotating front element, mechanically coupled to the distance ring.
    rack(focus, "rotation_euler", radians(31), radians(-42))
    rack(front, "location", 0, 0.109)
    return body
